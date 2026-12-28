#!/usr/bin/env python3
"""Unit + git-integration tests for _smort_deps.py:
- Zero circular import hazard regardless of import order (_smort_deps first vs _smort_lib first)
- Blood (workspace.blood, blood.toml, package.blood), Zig (build.zig.zon), FTLC (ftlc.toml), vcpkg (vcpkg.json)
- Regression parity across existing 13 manifest ecosystems
- AST stdlib-only compliance and critical invariants
"""
from __future__ import annotations

import ast
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

sys.dont_write_bytecode = True

REPO_ROOT = Path(__file__).resolve().parent.parent
VERIFY_DIR = REPO_ROOT / "src" / "files" / "scripts" / "verify"
DEPS_FILE = VERIFY_DIR / "_smort_deps.py"

if str(VERIFY_DIR) not in sys.path:
    sys.path.insert(0, str(VERIFY_DIR))

import _smort_deps as D


def _run(cmd: list[str], cwd: Path, check: bool = True) -> subprocess.CompletedProcess[str]:
    res = subprocess.run(cmd, cwd=str(cwd), capture_output=True, text=True)
    if check and res.returncode != 0:
        raise AssertionError(
            f"Command failed (rc={res.returncode}): {cmd}\nSTDOUT:\n{res.stdout}\nSTDERR:\n{res.stderr}"
        )
    return res


def _init_git_repo(repo: Path) -> None:
    _run(["git", "init", "-b", "main"], repo)
    _run(["git", "config", "user.name", "Test Bot"], repo)
    _run(["git", "config", "user.email", "test@example.com"], repo)
    _run(["git", "config", "commit.gpgsign", "false"], repo)


def _commit_all(repo: Path, msg: str) -> None:
    _run(["git", "add", "-A"], repo)
    _run(["git", "commit", "-m", msg], repo)


def test_import_order_no_circular_import() -> None:
    # 1. Exact required fresh-subprocess circular-import probe
    r1 = _run(
        [
            sys.executable,
            "-B",
            "-c",
            "import sys; sys.path.insert(0, 'src/files/scripts/verify'); import _smort_deps; print('OK')",
        ],
        REPO_ROOT,
    )
    assert r1.stdout.strip() == "OK", f"Unexpected stdout: {r1.stdout!r}"

    # 2. _smort_deps import does not eagerly import _smort_lib; importing _smort_lib afterward also works
    r2 = _run(
        [
            sys.executable,
            "-B",
            "-c",
            (
                "import sys; sys.path.insert(0, 'src/files/scripts/verify'); "
                "import _smort_deps; "
                "assert '_smort_lib' not in sys.modules, 'expected lazy _smort_lib import'; "
                "import _smort_lib; "
                "assert _smort_lib._is_dep_manifest is _smort_deps._is_dep_manifest; "
                "assert _smort_lib.detect_new_runtime_deps is _smort_deps.detect_new_runtime_deps; "
                "print('BOTH_OK')"
            ),
        ],
        REPO_ROOT,
    )
    assert r2.stdout.strip() == "BOTH_OK", f"Unexpected stdout: {r2.stdout!r}"

    # 3. Importing _smort_lib first then _smort_deps also works cleanly
    r3 = _run(
        [
            sys.executable,
            "-B",
            "-c",
            (
                "import sys; sys.path.insert(0, 'src/files/scripts/verify'); "
                "import _smort_lib; import _smort_deps; "
                "assert _smort_lib._is_dep_manifest('build.zig.zon'); "
                "assert _smort_lib._is_dep_manifest('workspace.blood'); "
                "print('LIB_FIRST_OK')"
            ),
        ],
        REPO_ROOT,
    )
    assert r3.stdout.strip() == "LIB_FIRST_OK", f"Unexpected stdout: {r3.stdout!r}"


def test_static_invariants_and_ast_stdlib() -> None:
    src = DEPS_FILE.read_text(encoding="utf-8")
    assert "sys.dont_write_bytecode = True" in src, "Missing sys.dont_write_bytecode = True"
    assert '.lstrip("./")' not in src and ".lstrip('./')" not in src, "Forbidden dotfile .lstrip('./') found"
    assert ("~" * 4) not in src, "Forbidden raw four consecutive tildes found"
    assert not os.access(DEPS_FILE, os.X_OK), "_smort_deps.py must remain non-executable library file"

    tree = ast.parse(src, filename=DEPS_FILE.name)
    allowed = set(sys.stdlib_module_names) | {"_smort_lib"}
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                top = alias.name.split(".")[0]
                assert top in allowed, f"Non-stdlib import: {alias.name}"
        elif isinstance(node, ast.ImportFrom) and node.module:
            top = node.module.split(".")[0]
            assert top in allowed, f"Non-stdlib from-import: {node.module}"

    # Verify NO top-level import of _smort_lib exists in module body
    for stmt in tree.body:
        if isinstance(stmt, ast.Import):
            for alias in stmt.names:
                assert alias.name.split(".")[0] != "_smort_lib", "Top-level `import _smort_lib` forbidden"
        elif isinstance(stmt, ast.ImportFrom) and stmt.module:
            assert stmt.module.split(".")[0] != "_smort_lib", "Top-level `from _smort_lib import ...` forbidden"


def test_is_dep_manifest_recognition() -> None:
    should_match = [
        "workspace.blood",
        "WORKSPACE.BLOOD",
        "apps/core/blood.toml",
        "./pkg/package.blood",
        "build.zig.zon",
        "vendor/sub/build.zig.zon",
        "ftlc.toml",
        "native/c/ftlc.toml",
        "vcpkg.json",
        "cpp/vcpkg.json",
        # Existing 13 manifest ecosystems
        "package.json",
        "pyproject.toml",
        "requirements.txt",
        "requirements-prod.txt",
        "requirements.in",
        "requirements/base.txt",
        "requirements/prod.in",
        "Cargo.toml",
        "go.mod",
        "pom.xml",
        "build.gradle",
        "build.gradle.kts",
        "Gemfile",
        "composer.json",
        "deno.json",
        "deno.jsonc",
        "src/MyApp.csproj",
        "Directory.Packages.props",
    ]
    for path in should_match:
        assert D._is_dep_manifest(path), f"Expected manifest recognition for {path!r}"

    should_not_match = [
        "",
        "README.md",
        "src/main.blood",
        "build.zig",
        "src/main.zig",
        "vcpkg-configuration.json",
        "Cargo.lock",
        "package-lock.json",
        "ftlc.lock",
        ".env",
        "blood.lock",
    ]
    for path in should_not_match:
        assert not D._is_dep_manifest(path), f"Did not expect manifest recognition for {path!r}"


def test_blood_manifests() -> None:
    # 1. workspace.blood with brace blocks, nested tables, dep "...", comments, and dev/test sections
    ws_old = """
    // Blood workspace manifest
    workspace "acme" {
        name = "acme"
        version = "0.1.0"
        members = ["apps/api", "libs/core"]

        deps {
            std_http = "0.4.0"
            "old-removed" = {
                version = "0.2.0",
                path = "../old-removed",
            }
            // commented_dep = "9.9.9"
            /* block_commented = "8.8.8"
               dep "nested_commented" "1.0"
            */
            # hash_commented = "7.7.7"
        }

        dev_dependencies {
            test_runner = "1.0.0"
            dep "mock_clock" "0.1.0"
        }

        test_dependencies {
            quickcheck = "0.3.0"
        }
    }
    """
    ws_new = """
    // Blood workspace manifest
    workspace "acme" {
        name = "acme"
        version = "0.2.0"
        members = ["apps/api", "libs/core"]

        deps {
            std_http = "0.5.0"
            "blood-json" = {
                version = "1.1.0",
                git = "https://github.com/acme/blood-json#main",
                features = ["strict"]
            }
            dep "effect_io" "0.3.0"
            dep("telemetry_sdk", "1.0")
            // still_commented = "1.0"
            /* also_commented = "2.0" */
            # hash_still_commented = "3.0"
        }

        dependencies = {
            sql_core = { version = "0.9", optional = false }
        }

        dev-dependencies = {
            bench_kit = "0.2.0"
        }

        dev_dependencies {
            test_runner = "1.0.0"
            new_dev_only = "2.0.0"
            dep "mock_db" "0.5.0"
        }

        test_dependencies {
            quickcheck = "0.3.0"
            fuzz_harness = "0.4.0"
        }
    }
    """
    old_ws_deps = D._extract_manifest_deps("workspace.blood", ws_old)
    new_ws_deps = D._extract_manifest_deps("workspace.blood", ws_new)
    assert old_ws_deps == {"std_http", "old-removed"}, f"Unexpected old workspace.blood deps: {old_ws_deps}"
    assert new_ws_deps == {"std_http", "blood-json", "effect_io", "telemetry_sdk", "sql_core"}, (
        f"Unexpected new workspace.blood deps: {new_ws_deps}"
    )
    added_ws = new_ws_deps - old_ws_deps
    assert added_ws == {"blood-json", "effect_io", "telemetry_sdk", "sql_core"}, f"Unexpected diff: {added_ws}"
    assert "old-removed" not in added_ws

    # 2. blood.toml (standard TOML + subtable + workspace.dependencies + dev/test ignored)
    bt_old = """
    [package]
    name = "blood_srv"
    version = "0.1.0"

    [dependencies]
    core_eff = "0.1"
    deprecated_pkg = "0.2"
    # commented_toml = "1.0"

    [dev-dependencies]
    unit_kit = "0.1"
    """
    bt_new = """
    [package]
    name = "blood_srv"
    version = "0.2.0"

    [dependencies]
    core_eff = "0.2"
    "net-tls" = { version = "1.3", git = "https://example.com/net-tls" }

    [dependencies.async_rt]
    version = "0.8"

    [workspace.dependencies]
    shared_types = "1.0"

    [dev-dependencies]
    unit_kit = "0.2"
    extra_dev = "1.0"

    [dev_dependencies]
    extra_dev_under = "1.0"

    [test_dependencies]
    extra_test = "1.0"
    """
    old_bt = D._extract_manifest_deps("blood.toml", bt_old)
    new_bt = D._extract_manifest_deps("blood.toml", bt_new)
    assert old_bt == {"core_eff", "deprecated_pkg"}, old_bt
    assert new_bt == {"core_eff", "net-tls", "async_rt", "shared_types"}, new_bt
    assert (new_bt - old_bt) == {"net-tls", "async_rt", "shared_types"}
    # Verify DSL fallback parser produces exact parity for blood.toml (Python 3.10 fallback safety)
    assert D._parse_blood_dsl(bt_new) == new_bt

    # blood.toml with // and /* */ comments
    bt_c_comments = """
    // Top comment
    [dependencies]
    /* block_ignored = "1.0" */
    alpha = "1.0" // trailing comment
    url_pkg = { git = "https://example.com/repo" }
    [test_dependencies]
    ignored_test = "0.1"
    """
    assert D._extract_manifest_deps("blood.toml", bt_c_comments) == {"alpha", "url_pkg"}

    # 3. package.blood (array syntax + top-level dep + dev/test ignored)
    pkg_blood = """
    package "billing" {
        version = "1.0.0"
        dep "ledger_core" { path = "../ledger" }
        deps = [
            "decimal>=0.9",
            { name = "iso_currency", version = "1.0" },
            // "commented_arr_dep",
        ]
        dev_dependencies = ["faker"]
    }
    """
    assert D._extract_manifest_deps("services/package.blood", pkg_blood) == {
        "ledger_core",
        "decimal",
        "iso_currency",
    }


def test_zig_build_zig_zon() -> None:
    zon_old = r"""
    // Zig package manifest
    .{
        .name = .demo_zig,
        .version = "0.1.0",
        .fingerprint = 0x1234567890abcdef,
        .minimum_zig_version = "0.14.0",
        .description = ".dependencies = .{ .spoofed_in_string = .{} }",

        .dependencies = .{
            .zap = .{
                .url = "https://github.com/zigzap/zap/archive/v0.8.0.tar.gz",
                .hash = "1220aaaa",
            },
            .removed_dep = .{
                .path = "../removed_dep",
            },
            // .commented_dep = .{
            //     .url = "https://example.com/commented.tar.gz",
            // },
        },

        .paths = .{
            "build.zig",
            "build.zig.zon",
            "src",
        },
    }
    """
    zon_new = r"""
    .{
        .name = .demo_zig,
        .version = "0.2.0",
        .fingerprint = 0x1234567890abcdef,

        .dependencies = .{
            .zap = .{ // inline comment with } and .fake_inline = .{}
                .url = "https://github.com/zigzap/zap/archive/v0.9.0.tar.gz",
                .hash = "1220bbbb",
                .lazy = true,
                .nested = .{ .inner_key = "not-a-dep" },
            },
            .@"zig-clap" = .{
                .url = "git+https://github.com/Hejsil/zig-clap#deadbeef",
                .hash = "clap-0.9.0-abc",
            },
            .multi_line_pkg = .{
                .url =
                    \\https://example.com/pkg.tar.gz } .injected_ml = .{}
                ,
                .hash = "1220cccc",
            },
            // .still_commented = .{ .path = "../nope" },
        },

        .paths = .{
            "build.zig",
            "src",
            ".not_a_dep = .{}",
        },
    }
    """
    old_d = D._extract_manifest_deps("build.zig.zon", zon_old)
    new_d = D._extract_manifest_deps("build.zig.zon", zon_new)
    assert old_d == {"zap", "removed_dep"}, f"Unexpected old ZON deps: {old_d}"
    assert new_d == {"zap", "zig-clap", "multi_line_pkg"}, f"Unexpected new ZON deps: {new_d}"
    added = new_d - old_d
    assert added == {"zig-clap", "multi_line_pkg"}, f"Unexpected ZON diff: {added}"
    assert "removed_dep" not in added
    assert "zap" not in added

    # Empty / absent dependencies
    assert D._extract_manifest_deps("build.zig.zon", ".{ .name = .empty, .dependencies = .{} }") == set()
    assert D._extract_manifest_deps("build.zig.zon", ".{ .name = .no_deps, .version = \"0.1.0\" }") == set()


def test_ftlc_and_vcpkg_manifests() -> None:
    # 1. ftlc.toml
    ftlc_old = """
    [package]
    name = "c_engine"
    version = "0.1.0"

    [dependencies]
    zlib = "1.3.0"
    legacy_crc = "0.1.0"
    # commented_c_dep = "9.0"

    [dev-dependencies]
    unity = "2.5.0"
    """
    ftlc_new = """
    [package]
    name = "c_engine"
    version = "0.2.0"

    [dependencies]
    zlib = "1.3.1"
    "openssl-core" = { version = "3.2", path = "../openssl" }

    [dependencies.ringbuf]
    version = "0.4.0"

    [workspace.dependencies]
    simd_math = "1.0"

    [dev-dependencies]
    unity = "2.6.0"
    cmocka = "1.1.7"

    [dev_dependencies]
    bench_c = "0.1"

    [test_dependencies]
    minunit = "0.2"
    """
    old_f = D._extract_manifest_deps("ftlc.toml", ftlc_old)
    new_f = D._extract_manifest_deps("ftlc.toml", ftlc_new)
    assert old_f == {"zlib", "legacy_crc"}, old_f
    assert new_f == {"zlib", "openssl-core", "ringbuf", "simd_math"}, new_f
    assert (new_f - old_f) == {"openssl-core", "ringbuf", "simd_math"}
    assert D._parse_ftlc_fallback(ftlc_new) == new_f
    assert D._extract_manifest_deps("ftlc.toml", "[dependencies\nbroken = ") == {"<parse-error>"}

    # 2. vcpkg.json
    vcpkg_old = json.dumps(
        {
            "name": "my-cpp-app",
            "version-semver": "1.0.0",
            "dependencies": [
                "zlib",
                {"name": "old-port", "version>=": "1.0.0"},
            ],
            "overrides": [
                {"name": "override-only", "version": "1.2.3"},
            ],
        }
    )
    vcpkg_new = json.dumps(
        {
            "name": "my-cpp-app",
            "version-semver": "1.1.0",
            "builtin-baseline": "0123456789abcdef",
            "dependencies": [
                "zlib",
                "fmt",
                {"name": "Boost-Asio", "version>=": "1.84.0", "features": ["ssl"]},
            ],
            "overrides": [
                {"name": "override-only", "version": "1.2.3"},
                {"name": "new-override-ignored", "version": "9.9.9"},
            ],
            "features": {
                "tests": {
                    "description": "Unit test deps",
                    "dependencies": ["catch2"],
                }
            },
            "vcpkg-configuration": {"default-registry": {"kind": "git"}},
        }
    )
    old_v = D._extract_manifest_deps("vcpkg.json", vcpkg_old)
    new_v = D._extract_manifest_deps("vcpkg.json", vcpkg_new)
    assert old_v == {"zlib", "old-port"}, old_v
    assert new_v == {"zlib", "fmt", "boost-asio"}, new_v
    assert (new_v - old_v) == {"fmt", "boost-asio"}
    assert "old-port" not in (new_v - old_v)
    assert "new-override-ignored" not in new_v
    assert "catch2" not in new_v
    assert D._extract_manifest_deps("vcpkg.json", "{invalid json") == {"<parse-error>"}


def test_existing_13_manifests_parity() -> None:
    assert D._extract_manifest_deps(
        "package.json",
        json.dumps({"dependencies": {"zod": "^3"}, "devDependencies": {"vitest": "^2"}, "optionalDependencies": {"fsevents": "^2"}}),
    ) == {"zod", "fsevents"}
    assert D._extract_manifest_deps(
        "pyproject.toml",
        '[project]\nname = "a"\ndependencies = ["fastapi[standard]>=0.115", "httpx>=0.27"]\n',
    ) == {"fastapi", "httpx"}
    assert D._extract_manifest_deps(
        "requirements.txt",
        "# comment\nrequests>=2.31\n-r base.txt\n",
    ) == {"requests", "include:base.txt"}
    assert D._extract_manifest_deps(
        "Cargo.toml",
        '[dependencies]\nserde = "1"\n[dev-dependencies]\ncriterion = "0.5"\n',
    ) == {"serde"}
    assert D._extract_manifest_deps(
        "go.mod",
        "module ex.com/a\ngo 1.22\nrequire (\n\tgolang.org/x/sync v0.7.0\n)\n",
    ) == {"golang.org/x/sync"}
    assert D._extract_manifest_deps(
        "pom.xml",
        "<project><dependencies><dependency><groupId>org.slf4j</groupId><artifactId>slf4j-api</artifactId></dependency>"
        "<dependency><groupId>junit</groupId><artifactId>junit</artifactId><scope>test</scope></dependency></dependencies></project>",
    ) == {"org.slf4j:slf4j-api"}
    assert D._extract_manifest_deps(
        "build.gradle.kts",
        'dependencies {\n  implementation("io.ktor:ktor-client-core:2.3.0")\n  testImplementation("junit:junit:4.13")\n}\n',
    ) == {"io.ktor:ktor-client-core"}
    assert D._extract_manifest_deps(
        "Gemfile",
        'gem "rack"\ngroup :development, :test do\n  gem "rspec"\nend\n',
    ) == {"rack"}
    assert D._extract_manifest_deps(
        "composer.json",
        json.dumps({"require": {"php": "^8.3", "monolog/monolog": "^3.0"}, "require-dev": {"phpunit/phpunit": "^11"}}),
    ) == {"monolog/monolog"}
    assert D._extract_manifest_deps(
        "deno.jsonc",
        '// deno config\n{ "imports": { "@std/path": "jsr:@std/path@^1.0", } }\n',
    ) == {"@std/path"}
    assert D._extract_manifest_deps(
        "App.csproj",
        '<Project><ItemGroup><PackageReference Include="Newtonsoft.Json" Version="13.0.3" /></ItemGroup></Project>',
    ) == {"newtonsoft.json"}
    assert D._extract_manifest_deps(
        "Directory.Packages.props",
        '<Project><ItemGroup><PackageVersion Include="Serilog" Version="4.0.0" /></ItemGroup></Project>',
    ) == {"serilog"}


def test_git_integration_detect_new_runtime_deps() -> None:
    with tempfile.TemporaryDirectory(prefix="smort-deps-blood-zig-") as tmp:
        repo = Path(tmp)
        _init_git_repo(repo)

        # Baseline commit on main
        (repo / "workspace.blood").write_text(
            'workspace "app" {\n'
            '    deps {\n'
            '        blood_core = "0.1.0"\n'
            '        removed_blood = "0.1.0"\n'
            '    }\n'
            '}\n',
            encoding="utf-8",
        )
        (repo / "blood.toml").write_text(
            '[package]\nname = "app"\n[dependencies]\nblood_io = "0.1.0"\n',
            encoding="utf-8",
        )
        (repo / "build.zig.zon").write_text(
            '.{\n'
            '    .name = .demo,\n'
            '    .version = "0.1.0",\n'
            '    .dependencies = .{\n'
            '        .zap = .{ .url = "https://example.com/zap-1.tar.gz", .hash = "1220aaa" },\n'
            '        .old_zig_dep = .{ .path = "../old" },\n'
            '    },\n'
            '}\n',
            encoding="utf-8",
        )
        (repo / "native").mkdir()
        (repo / "native/ftlc.toml").write_text(
            '[package]\nname = "native"\n[dependencies]\nzlib = "1.3.0"\n',
            encoding="utf-8",
        )
        (repo / "cpp").mkdir()
        (repo / "cpp/vcpkg.json").write_text(
            json.dumps({"name": "cpp-mod", "dependencies": ["zlib"]}) + "\n",
            encoding="utf-8",
        )
        # Regression baselines: package.json, pyproject.toml, Cargo.toml, go.mod
        (repo / "package.json").write_text(
            json.dumps({"name": "demo", "dependencies": {"zod": "^3"}}) + "\n",
            encoding="utf-8",
        )
        (repo / "pyproject.toml").write_text(
            '[project]\nname = "demo"\ndependencies = ["pydantic>=2"]\n',
            encoding="utf-8",
        )
        (repo / "Cargo.toml").write_text(
            '[package]\nname = "demo"\nversion = "0.1.0"\n[dependencies]\nserde = "1"\n',
            encoding="utf-8",
        )
        (repo / "go.mod").write_text(
            "module example.com/demo\ngo 1.22\nrequire (\n\tgolang.org/x/sync v0.7.0\n)\n",
            encoding="utf-8",
        )
        _commit_all(repo, "chore: baseline manifests")

        # Feature branch modifying manifests
        _run(["git", "checkout", "-b", "feat/add-deps", "main"], repo)

        (repo / "workspace.blood").write_text(
            'workspace "app" {\n'
            '    deps {\n'
            '        blood_core = "0.2.0"\n'
            '        blood_net = { version = "0.5.0", features = ["tls"] }\n'
            '        dep "blood_log" "1.0.0"\n'
            '        // commented_out = "9.9.9"\n'
            '    }\n'
            '    dev_dependencies {\n'
            '        blood_mock = "0.1.0"\n'
            '    }\n'
            '}\n',
            encoding="utf-8",
        )
        (repo / "blood.toml").write_text(
            '[package]\nname = "app"\n'
            '[dependencies]\nblood_io = "0.2.0"\nblood_crypto = "0.3.0"\n'
            '[test_dependencies]\nblood_test = "0.1.0"\n',
            encoding="utf-8",
        )
        (repo / "build.zig.zon").write_text(
            '.{\n'
            '    .name = .demo,\n'
            '    .version = "0.2.0",\n'
            '    .dependencies = .{\n'
            '        .zap = .{ .url = "https://example.com/zap-2.tar.gz", .hash = "1220bbb" },\n'
            '        .@"zig-http" = .{ .url = "https://example.com/http.tar.gz", .hash = "1220ccc" },\n'
            '        // .ignored_zig = .{ .path = "../ignored" },\n'
            '    },\n'
            '}\n',
            encoding="utf-8",
        )
        (repo / "native/ftlc.toml").write_text(
            '[package]\nname = "native"\n'
            '[dependencies]\nzlib = "1.3.1"\nsqlite3 = "3.45"\n'
            '[dev-dependencies]\nunity = "2.6"\n',
            encoding="utf-8",
        )
        (repo / "cpp/vcpkg.json").write_text(
            json.dumps(
                {
                    "name": "cpp-mod",
                    "dependencies": ["zlib", {"name": "fmt", "version>=": "10.2"}],
                    "overrides": [{"name": "override-ignored", "version": "1.0"}],
                }
            )
            + "\n",
            encoding="utf-8",
        )
        (repo / "package.json").write_text(
            json.dumps({"name": "demo", "dependencies": {"zod": "^3", "hono": "^4"}, "devDependencies": {"vitest": "^2"}})
            + "\n",
            encoding="utf-8",
        )
        (repo / "pyproject.toml").write_text(
            '[project]\nname = "demo"\ndependencies = ["pydantic>=2", "httpx>=0.27"]\n',
            encoding="utf-8",
        )
        (repo / "Cargo.toml").write_text(
            '[package]\nname = "demo"\nversion = "0.1.0"\n'
            '[dependencies]\nserde = "1"\ntokio = "1"\n'
            '[dev-dependencies]\ncriterion = "0.5"\n',
            encoding="utf-8",
        )
        (repo / "go.mod").write_text(
            "module example.com/demo\ngo 1.22\nrequire (\n\tgolang.org/x/sync v0.7.0\n\tgithub.com/pkg/errors v0.9.1\n)\n",
            encoding="utf-8",
        )
        (repo / "README.md").write_text("# non-manifest change\n", encoding="utf-8")
        _commit_all(repo, "feat: update multi-ecosystem manifests")

        expected = {
            "workspace.blood:blood_net",
            "workspace.blood:blood_log",
            "blood.toml:blood_crypto",
            "build.zig.zon:zig-http",
            "native/ftlc.toml:sqlite3",
            "cpp/vcpkg.json:fmt",
            "package.json:hono",
            "pyproject.toml:httpx",
            "Cargo.toml:tokio",
            "go.mod:github.com/pkg/errors",
        }

        # Run inside temp git repo via fresh subprocess importing _smort_deps FIRST (no _smort_lib pre-import)
        probe_deps = (
            f"import json, sys; sys.path.insert(0, {str(VERIFY_DIR)!r}); "
            "import _smort_deps as D; "
            "print(json.dumps(D.detect_new_runtime_deps('main', 'HEAD')))"
        )
        r_d = _run([sys.executable, "-B", "-c", probe_deps], repo)
        got_d = set(json.loads(r_d.stdout))
        assert got_d == expected, f"Mismatch via _smort_deps:\n  got:      {sorted(got_d)}\n  expected: {sorted(expected)}"

        # Also verify via _smort_lib re-export
        probe_lib = (
            f"import json, sys; sys.path.insert(0, {str(VERIFY_DIR)!r}); "
            "import _smort_lib as S; "
            "print(json.dumps(S.detect_new_runtime_deps('main', 'HEAD')))"
        )
        r_l = _run([sys.executable, "-B", "-c", probe_lib], repo)
        got_l = set(json.loads(r_l.stdout))
        assert got_l == expected, f"Mismatch via _smort_lib:\n  got:      {sorted(got_l)}\n  expected: {sorted(expected)}"

        # Non-manifest changed_files returns []
        probe_empty = (
            f"import json, sys; sys.path.insert(0, {str(VERIFY_DIR)!r}); "
            "import _smort_deps as D; "
            "print(json.dumps(D.detect_new_runtime_deps('main', 'HEAD', changed_files=['README.md'])))"
        )
        r_e = _run([sys.executable, "-B", "-c", probe_empty], repo)
        assert json.loads(r_e.stdout) == []

        # Leading './' and duplicate paths in changed_files are normalized and deduplicated
        probe_dot = (
            f"import json, sys; sys.path.insert(0, {str(VERIFY_DIR)!r}); "
            "import _smort_deps as D; "
            "print(json.dumps(D.detect_new_runtime_deps('main', 'HEAD', changed_files=['./package.json', 'package.json'])))"
        )
        r_dot = _run([sys.executable, "-B", "-c", probe_dot], repo)
        assert json.loads(r_dot.stdout) == ["package.json:hono"], r_dot.stdout


def test_parser_edge_cases_and_redos_regression() -> None:
    import time

    # 1. _strip_jsonc must NOT corrupt ',}' or ',]' inside JSON string values
    raw_jsonc = '// hdr\n{"imports": {"a": "https://x.com/foo,}", "b": "[1,]"}, /* block */}\n'
    parsed = json.loads(D._strip_jsonc(raw_jsonc))
    assert parsed == {"imports": {"a": "https://x.com/foo,}", "b": "[1,]"}}, parsed

    # 2. UTF-8 BOM handled across ZON, JSON, and TOML manifests
    assert D._extract_manifest_deps("build.zig.zon", "\ufeff.{ .name = .a, .dependencies = .{ .zap = .{} } }") == {"zap"}
    assert D._extract_manifest_deps("package.json", '\ufeff{"dependencies": {"zod": "^3"}}') == {"zod"}
    assert D._extract_manifest_deps("vcpkg.json", '\ufeff{"dependencies": ["fmt"]}') == {"fmt"}
    assert D._extract_manifest_deps("Cargo.toml", '\ufeff[dependencies]\nserde = "1"\n') == {"serde"}
    assert D._extract_manifest_deps("ftlc.toml", '\ufeff[dependencies]\nzlib = "1"\n') == {"zlib"}

    # 3. .csproj & Directory.Packages.props ignore commented-out XML blocks
    assert D._extract_manifest_deps(
        "App.csproj",
        '<!-- <PackageReference Include="Commented.Out" Version="1.0" /> --><PackageReference Include="Real.Pkg" Version="2.0" />',
    ) == {"real.pkg"}
    assert D._extract_manifest_deps(
        "Directory.Packages.props",
        '<!-- <PackageVersion Include="Commented.Ver" Version="1.0" /> -->',
    ) == set()

    # 4. pom.xml ignores <exclusions> coordinates placed before <groupId>/<artifactId>
    pom = (
        "<project><dependencies><dependency>"
        "<exclusions><exclusion><groupId>bad.grp</groupId><artifactId>bad-art</artifactId></exclusion></exclusions>"
        "<groupId>good.grp</groupId><artifactId>good-art</artifactId>"
        "</dependency></dependencies></project>"
    )
    assert D._extract_manifest_deps("pom.xml", pom) == {"good.grp:good-art"}

    # 5. go.mod handles single-line parenthesized require/replace/tool and quoted module paths
    gomod = (
        'module example.com/app\n'
        'require ( "example.com/one" v1.0.0 )\n'
        'replace ( example.com/a => example.com/b v1.2.0 )\n'
        'tool ( example.com/cli )\n'
    )
    assert D._extract_manifest_deps("go.mod", gomod) == {
        "example.com/one",
        "replace:example.com/a->example.com/b",
        "tool:example.com/cli",
    }

    # 6. Gemfile ignores inline dev/test groups and tracks nested Ruby blocks inside dev group
    gemfile = (
        'gem "rspec", group: :test\n'
        'gem "pry", groups: [:development, :test]\n'
        'gem "rubocop", :group => :development\n'
        'gem "sentry-ruby", groups: [:development, :production]\n'
        'group :development do\n'
        '  if ENV["CI"]\n'
        '    gem "ci_only"\n'
        '  end\n'
        '  gem "still_dev"\n'
        'end\n'
        'gem "rails"\n'
    )
    assert D._extract_manifest_deps("Gemfile", gemfile) == {"sentry-ruby", "rails"}

    # 7. Cargo & pyproject fallback parsers: dotted keys, multiline inline tables, and target cfg with dots
    cargo_txt = (
        '[dependencies]\n'
        'serde.version = "1"\n'
        'foo = {\n'
        '  version = "2",\n'
        '  features = ["a"]\n'
        '}\n'
        '[target.\'cfg(version("1.70"))\'.dependencies]\n'
        'bar = "1"\n'
    )
    assert D._parse_cargo_fallback(cargo_txt) == {"serde", "foo", "bar"}
    pyproj_txt = (
        '[tool.poetry.dependencies]\n'
        'python = "^3.11"\n'
        'requests.version = "^2.32"\n'
        'httpx = {\n'
        '  version = "^0.27"\n'
        '}\n'
    )
    assert D._parse_pyproject_fallback(pyproj_txt) == {"requests", "httpx"}

    # 8. Blood Allman-style brace on next line & triple-quoted string ending with 4 quotes
    blood_allman = 'workspace "acme"\n{\n    desc = """ends with quote""""\n    deps {\n        foo = "1.0"\n    }\n}\n'
    assert D._extract_manifest_deps("workspace.blood", blood_allman) == {"foo"}

    # 9. build.gradle reversed map notation + linear-time ReDoS regression guard
    assert D._extract_manifest_deps(
        "build.gradle.kts",
        'dependencies {\n  implementation(name = "my-lib", group = "com.example", version = "1.0")\n}\n',
    ) == {"com.example:my-lib"}
    adversarial_gradle = "implementation " * 400 + 'group: "a" ' * 200
    t0 = time.perf_counter()
    D._extract_manifest_deps("build.gradle", adversarial_gradle)
    dt_ms = (time.perf_counter() - t0) * 1000.0
    assert dt_ms < 50.0, f"build.gradle map parser regressed to slow backtracking: {dt_ms:.1f} ms"


def main() -> None:
    tests = [
        test_import_order_no_circular_import,
        test_static_invariants_and_ast_stdlib,
        test_is_dep_manifest_recognition,
        test_blood_manifests,
        test_zig_build_zig_zon,
        test_ftlc_and_vcpkg_manifests,
        test_existing_13_manifests_parity,
        test_git_integration_detect_new_runtime_deps,
        test_parser_edge_cases_and_redos_regression,
    ]
    for fn in tests:
        fn()
        print(f"PASS {fn.__name__}")
    print(f"ALL {len(tests)} TESTS PASSED")


if __name__ == "__main__":
    main()
