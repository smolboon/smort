#!/usr/bin/env python3
"""Unit + git-integration tests for src/files/scripts/verify/fake-work-scan:
- Static invariants: AST stdlib-only imports (+ _smort_lib), sys.dont_write_bytecode = True,
  no dotfile .lstrip('./'), no raw 4-tilde fence marker, executable bit preserved.
- Blood, Zig, FTLC & vcpkg build/dependency manifests protected on builder lane
  (workspace.blood, blood.toml, package.blood, package.lock, build.zig, build.zig.zon,
  ftlc.toml, vcpkg.json) and allowed on integration lane or authorized base A1 touch_set.
- C23/C++23/FTLC anti-cheat: [[assume(false)]], [[assume(0)]], scoped/multiline assume,
  #define NDEBUG, and tautological assert(1)/assert(true) in C/C++ test files.
- Blood (.blood) anti-cheat: @skip, #[skip], #[ignore], todo!(), multiline #[ignore],
  assert(true) in test files, binary-diff guard, and test-deletion guard for
  @test, @property, test "...", property "..." (without breaking Python/TS @property).
- Zero false positives on clean Blood & C23/C++23 code, real assertions, valid [[assume(n > 0)]],
  and cheat-like tokens inside // comments, /* ... */ single/multiline comments, strings & raw strings.
- Regression suite: Python/TS/Rust/Dafny/Lean/Coq secrets, entropy, suppressions,
  except:pass, empty catch, TS any, and formal proof anti-cheat.
- Hot-path scanning speed & equivalence check on a large clean polyglot diff.
"""
from __future__ import annotations

import ast
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

sys.dont_write_bytecode = True

REPO_ROOT = Path(__file__).resolve().parent.parent
VERIFY_DIR = REPO_ROOT / "src" / "files" / "scripts" / "verify"
FWS_FILE = VERIFY_DIR / "fake-work-scan"
LIB_FILE = VERIFY_DIR / "_smort_lib.py"


def _run(cmd: list[str], cwd: Path, env: dict[str, str] | None = None, check: bool = False) -> subprocess.CompletedProcess[str]:
    merged = os.environ.copy()
    merged.setdefault("GIT_AUTHOR_NAME", "Smort Tester")
    merged.setdefault("GIT_AUTHOR_EMAIL", "tester@example.com")
    merged.setdefault("GIT_COMMITTER_NAME", "Smort Tester")
    merged.setdefault("GIT_COMMITTER_EMAIL", "tester@example.com")
    merged["PYTHONDONTWRITEBYTECODE"] = "1"
    if env:
        merged.update(env)
    res = subprocess.run(cmd, cwd=str(cwd), env=merged, capture_output=True, text=True)
    if check and res.returncode != 0:
        raise AssertionError(
            f"Command failed (rc={res.returncode}): {cmd}\nSTDOUT:\n{res.stdout}\nSTDERR:\n{res.stderr}"
        )
    return res


def _init_repo(repo: Path) -> None:
    _run(["git", "init", "-b", "main"], repo, check=True)
    _run(["git", "config", "user.name", "Smort Tester"], repo, check=True)
    _run(["git", "config", "user.email", "tester@example.com"], repo, check=True)
    _run(["git", "config", "commit.gpgsign", "false"], repo, check=True)
    sv = repo / "scripts" / "verify"
    sv.mkdir(parents=True, exist_ok=True)
    shutil.copy2(LIB_FILE, sv / "_smort_lib.py")
    shutil.copy2(FWS_FILE, sv / "fake-work-scan")
    (sv / "fake-work-scan").chmod(0o755)
    (repo / "docs" / "decisions").mkdir(parents=True, exist_ok=True)
    (repo / "tasks").mkdir(parents=True, exist_ok=True)
    (repo / ".gitignore").write_text("verify/logs/\n.env\n", encoding="utf-8")


def _commit_all(repo: Path, msg: str) -> str:
    _run(["git", "add", "-A"], repo, check=True)
    _run(["git", "commit", "-m", msg], repo, check=True)
    return _run(["git", "rev-parse", "HEAD"], repo, check=True).stdout.strip()


def _scan(repo: Path, *extra_args: str) -> subprocess.CompletedProcess[str]:
    return _run([sys.executable, "-B", "scripts/verify/fake-work-scan", "--base", "main", *extra_args], repo)


def _make_task(tid: str, approval: str, touch_set: list[str]) -> str:
    ts = "\n".join(f"  - {p}" for p in touch_set)
    return (
        f"---\n"
        f"id: {tid}\n"
        f"title: Task {tid}\n"
        f"approval: {approval}\n"
        f"status: ready\n"
        f"touch_set:\n"
        f"{ts}\n"
        f"---\n"
        f"\n## Context\nTask {tid}.\n"
    )


def test_static_invariants_and_ast_stdlib() -> None:
    src = FWS_FILE.read_text(encoding="utf-8")
    assert "sys.dont_write_bytecode = True" in src, "Missing sys.dont_write_bytecode = True"
    assert '.lstrip("./")' not in src and ".lstrip('./')" not in src, "Forbidden dotfile .lstrip('./') found"
    assert ("~" * 4) not in src, "Forbidden raw four consecutive tildes found"
    assert os.access(FWS_FILE, os.X_OK), "fake-work-scan must remain executable"

    tree = ast.parse(src, filename=FWS_FILE.name)
    allowed = set(sys.stdlib_module_names) | {"_smort_lib"}
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                top = alias.name.split(".")[0]
                assert top in allowed, f"Non-stdlib import: {alias.name}"
        elif isinstance(node, ast.ImportFrom) and node.module:
            top = node.module.split(".")[0]
            assert top in allowed, f"Non-stdlib from-import: {node.module}"


def test_sensitive_manifests_blood_zig_ftlc() -> None:
    with tempfile.TemporaryDirectory(prefix="smort-fws-manifests-") as td:
        repo = Path(td)
        _init_repo(repo)
        (repo / "tasks/T-010-build.md").write_text(
            _make_task(
                "T-010",
                "A1",
                [
                    "workspace.blood",
                    "blood.toml",
                    "packages/**/package.blood",
                    "package.lock",
                    "build.zig",
                    "build.zig.zon",
                    "native/ftlc.toml",
                    "cpp/vcpkg.json",
                ],
            ),
            encoding="utf-8",
        )
        _commit_all(repo, "chore: base")

        manifests = [
            ("workspace.blood", 'workspace "acme" { version = "0.1.0" }\n'),
            ("blood.toml", '[package]\nname = "acme"\n'),
            ("packages/core/package.blood", 'package "core" { version = "0.1.0" }\n'),
            ("package.lock", 'version = 1\n'),
            ("build.zig", 'const std = @import("std");\n'),
            ("build.zig.zon", '.{ .name = .acme, .version = "0.1.0" }\n'),
            ("native/ftlc.toml", '[package]\nname = "native"\n'),
            ("cpp/vcpkg.json", '{"name": "cpp", "dependencies": []}\n'),
        ]

        # Each manifest individually triggers the sensitive build-config guard on builder lane
        for idx, (rel, body) in enumerate(manifests):
            _run(["git", "checkout", "-b", f"smort/mf-{idx}", "main"], repo, check=True)
            p = repo / rel
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(body, encoding="utf-8")
            _commit_all(repo, f"feat: edit {rel}")
            r_blk = _scan(repo, "--lane", "builder")
            assert r_blk.returncode == 1, f"Expected builder block for {rel}, got rc={r_blk.returncode}:\n{r_blk.stdout}"
            assert rel in r_blk.stdout and "protected CI/linter/manifest/policy config" in r_blk.stdout, (
                f"Unexpected output for {rel}:\n{r_blk.stdout}"
            )
            # Authorized base A1 task covering the file is permitted
            r_a1 = _scan(repo, "--lane", "builder", "--task", "T-010")
            assert r_a1.returncode == 0, f"Authorized A1 blocked for {rel}:\n{r_a1.stdout}\n{r_a1.stderr}"
            # Integration lane is permitted
            r_int = _scan(repo, "--lane", "integration")
            assert r_int.returncode == 0, f"Integration lane blocked for {rel}:\n{r_int.stdout}\n{r_int.stderr}"


def test_c23_cpp23_ftlc_anti_cheat() -> None:
    with tempfile.TemporaryDirectory(prefix="smort-fws-c23-") as td:
        repo = Path(td)
        _init_repo(repo)
        (repo / "docs/decisions/D-007-c-assume.md").write_text(
            "# D-007: Approved compiler assumption\n\n- Status: accepted\n",
            encoding="utf-8",
        )
        (repo / "docs/decisions/D-008-proposed.md").write_text(
            "# D-008: Proposed only\n\n- Status: proposed\n",
            encoding="utf-8",
        )
        _commit_all(repo, "chore: base with D-007 accepted and D-008 proposed")

        # 1. Vacuous [[assume(false)]] / [[assume(0)]] / scoped / builtin / multiline / #define NDEBUG in .c and .cpp
        _run(["git", "checkout", "-b", "smort/c23-bad", "main"], repo, check=True)
        (repo / "src").mkdir(exist_ok=True)
        (repo / "src/kernel.c").write_text(
            "int f(int x) {\n"
            "    [[assume(false)]];\n"
            "    [[ assume( 0 ) ]]; // T-001 cannot waive\n"
            "    [[gnu::assume(0u)]]; // D-999 nonexistent\n"
            "    [[maybe_unused, assume(false)]]; // D-008 proposed only\n"
            '    /* " */ [[assume(false)]]; // "\n'
            "    return x;\n"
            "}\n",
            encoding="utf-8",
        )
        (repo / "src/engine.cpp").write_text(
            "#define NDEBUG\n"
            "int g(int x) {\n"
            "    int sep = 1'000; [[assume(false)]]; int sep2 = 2'000;\n"
            "    __builtin_assume(0);\n"
            "    [[\n"
            "        assume(\n"
            "            false\n"
            "        )\n"
            "    ]];\n"
            "    return x + sep + sep2;\n"
            "}\n",
            encoding="utf-8",
        )
        (repo / "tests").mkdir(exist_ok=True)
        (repo / "tests/test_math.c").write_text(
            "#include <assert.h>\n"
            "#include <stdbool.h>\n"
            "void test_fake(void) {\n"
            "    assert(true);\n"
            "    assert(1);\n"
            "    assert( (1) );\n"
            "    assert/* sneaky */(true);\n"
            "}\n",
            encoding="utf-8",
        )
        # Also verify root/non-tests-dir test_*.c is recognized as a C test file
        (repo / "src/test_vec.cpp").write_text(
            "#include <cassert>\n"
            "void check() { assert(1); }\n",
            encoding="utf-8",
        )
        _commit_all(repo, "feat: c23/cpp23 cheats")
        r_bad = _scan(repo)
        assert r_bad.returncode == 1, f"Expected C23 cheats to fail, got rc=0:\n{r_bad.stdout}"
        out = r_bad.stdout
        assert out.count("src/kernel.c:") >= 5, f"Expected 5 findings in src/kernel.c:\n{out}"
        assert "C23/C++23 vacuous assumption cheat" in out, f"Missing vacuous assumption message:\n{out}"
        assert "src/engine.cpp:1: C/C++ disabled assertions cheat ('#define NDEBUG'" in out, f"Missing NDEBUG hit:\n{out}"
        assert "src/engine.cpp:3: C23/C++23 vacuous assumption cheat" in out, f"Digit-sep line missed:\n{out}"
        assert "src/engine.cpp:4: C23/C++23 vacuous assumption cheat" in out, f"__builtin_assume(0) missed:\n{out}"
        assert "src/engine.cpp:5: C23/C++23 vacuous assumption cheat" in out, f"Multiline [[assume(false)]] missed:\n{out}"
        assert out.count("tests/test_math.c:") == 4 and out.count("tautological assert") >= 5, (
            f"Expected 4 tautological asserts in tests/test_math.c + 1 in src/test_vec.cpp:\n{out}"
        )
        assert "src/test_vec.cpp:2: tautological assert" in out, f"src/test_vec.cpp missed:\n{out}"

        # 2. Accepted base ADR D-007 waives [[assume(false)]] when explicitly approved by owner
        _run(["git", "checkout", "-b", "smort/c23-adr-ok", "main"], repo, check=True)
        (repo / "src").mkdir(exist_ok=True)
        (repo / "src/waived.c").write_text("void trap(void) { [[assume(false)]]; // D-007\n}\n", encoding="utf-8")
        _commit_all(repo, "feat: ADR-waived assume")
        r_waived = _scan(repo)
        assert r_waived.returncode == 0, f"Accepted D-007 ADR should allow waived assume:\n{r_waived.stdout}"


def test_blood_anti_cheat_and_test_deletion() -> None:
    with tempfile.TemporaryDirectory(prefix="smort-fws-blood-") as td:
        repo = Path(td)
        _init_repo(repo)
        (repo / "tests").mkdir(exist_ok=True)
        (repo / "tests/math_test.blood").write_text(
            "@test\n"
            "fn test_add() {\n"
            "    assert(add(1, 2) == 3);\n"
            "}\n\n"
            "@property\n"
            "fn prop_comm(a: i32, b: i32) {\n"
            "    assert(add(a, b) == add(b, a));\n"
            "}\n\n"
            'test "sub works" {\n'
            "    assert(sub(5, 2) == 3);\n"
            "}\n\n"
            'property "mul associative" (a: i32, b: i32, c: i32) {\n'
            "    assert((a * b) * c == a * (b * c));\n"
            "}\n",
            encoding="utf-8",
        )
        (repo / "src").mkdir(exist_ok=True)
        (repo / "src/model.py").write_text(
            "class User:\n"
            "    @property\n"
            "    def full_name(self) -> str:\n"
            '        return "alice"\n',
            encoding="utf-8",
        )
        (repo / "src/math.zig").write_text(
            'test "zig add" {\n'
            "    const x: i32 = 1 + 1;\n"
            "    _ = x;\n"
            "}\n",
            encoding="utf-8",
        )
        _commit_all(repo, "chore: base with Blood, Python @property, and Zig tests")

        # 1. Blood @skip, #[skip], #[ignore], todo!(), multiline #[ignore], assert(true) in test & non-test .blood
        _run(["git", "checkout", "-b", "smort/blood-cheats", "main"], repo, check=True)
        (repo / "src/parser.blood").write_text(
            "@skip\n"
            "fn skipped_inline() {}\n"
            "#[skip]\n"
            "fn skipped_attr() {}\n"
            "#[ignore]\n"
            "fn ignored_inline() {}\n"
            "fn stub_fn() -> i32 { todo!() } // T-001 cannot waive todo!()\n"
            '/* " */ @skip // "\n'
            "#[\n"
            "    ignore\n"
            "]\n"
            "fn split_ignore() {}\n",
            encoding="utf-8",
        )
        (repo / "tests/fake_test.blood").write_text(
            "@test\n"
            "fn test_taut() {\n"
            "    assert(true);\n"
            "    assert!(true);\n"
            "}\n",
            encoding="utf-8",
        )
        _commit_all(repo, "feat: blood anti-cheat probes")
        r_bl = _scan(repo)
        assert r_bl.returncode == 1, f"Blood cheats were NOT caught:\n{r_bl.stdout}"
        out_bl = r_bl.stdout
        for ln in (1, 3, 5, 7, 8, 9):
            assert f"src/parser.blood:{ln}: skipped/focused test" in out_bl, (
                f"Missing Blood cheat finding at src/parser.blood:{ln}:\n{out_bl}"
            )
        assert out_bl.count("tests/fake_test.blood:") == 2, f"Expected 2 tautological assert hits in tests/fake_test.blood:\n{out_bl}"
        assert out_bl.count("tautological assert") == 2, f"Expected exact 2 tautological asserts (no dupes):\n{out_bl}"

        # 2. Deleting @test and property "..." blocks in .blood test file is caught!
        _run(["git", "checkout", "-b", "smort/blood-del-tests", "main"], repo, check=True)
        (repo / "tests/math_test.blood").write_text(
            "@property\n"
            "fn prop_comm(a: i32, b: i32) {\n"
            "    assert(add(a, b) == add(b, a));\n"
            "}\n\n"
            'test "sub works" {\n'
            "    assert(sub(5, 2) == 3);\n"
            "}\n",
            encoding="utf-8",
        )
        _commit_all(repo, "refactor: delete @test and property blocks")
        r_del = _scan(repo)
        assert r_del.returncode == 1, f"Deleted Blood tests were NOT caught:\n{r_del.stdout}"
        assert "tests/math_test.blood: net test count decreased by 2" in r_del.stdout, f"Wrong delta:\n{r_del.stdout}"

        # 3. Deleting @property and test "..." blocks in .blood AND deleting Zig test "..." are caught!
        _run(["git", "checkout", "-b", "smort/blood-del-prop", "main"], repo, check=True)
        (repo / "tests/math_test.blood").write_text(
            "@test\n"
            "fn test_add() {\n"
            "    assert(add(1, 2) == 3);\n"
            "}\n",
            encoding="utf-8",
        )
        (repo / "src/math.zig").write_text("pub fn add(a: i32, b: i32) i32 { return a + b; }\n", encoding="utf-8")
        _commit_all(repo, "refactor: delete @property, test, property and zig test")
        r_del2 = _scan(repo)
        assert r_del2.returncode == 1
        assert "tests/math_test.blood: net test count decreased by 3" in r_del2.stdout, r_del2.stdout
        assert "src/math.zig: net test count decreased by 1" in r_del2.stdout, r_del2.stdout

        # 4. Removing Python @property getter MUST NOT falsely trigger test-deletion guard!
        _run(["git", "checkout", "-b", "smort/py-prop-ok", "main"], repo, check=True)
        (repo / "src/model.py").write_text("class User:\n    name: str = 'alice'\n", encoding="utf-8")
        _commit_all(repo, "refactor: replace Python @property with attribute")
        r_pyp = _scan(repo)
        assert r_pyp.returncode == 0, f"Removing Python @property falsely flagged:\n{r_pyp.stdout}"

        # 5. Binary diff evasion on .blood via .gitattributes is caught!
        _run(["git", "checkout", "-b", "smort/blood-bin", "main"], repo, check=True)
        (repo / ".gitattributes").write_text("*.blood -diff\n", encoding="utf-8")
        (repo / "src/opaque.blood").write_text("fn hidden() { todo!() }\n", encoding="utf-8")
        _commit_all(repo, "evil: hide blood file as binary")
        r_bin = _scan(repo)
        assert r_bin.returncode == 1
        assert "src/opaque.blood:0: binary diff on code file" in r_bin.stdout, r_bin.stdout


def test_clean_blood_and_c23_zero_false_positives() -> None:
    with tempfile.TemporaryDirectory(prefix="smort-fws-clean-") as td:
        repo = Path(td)
        _init_repo(repo)
        _commit_all(repo, "chore: base")

        _run(["git", "checkout", "-b", "smort/clean-polyglot", "main"], repo, check=True)
        (repo / "src").mkdir(exist_ok=True)
        (repo / "tests").mkdir(exist_ok=True)

        # Clean C23 source + test with real assertions, valid [[assume(n > 0)]], #ifdef/#undef NDEBUG,
        # static_assert, and cheat-like tokens strictly inside comments & strings (single + multiline + raw).
        (repo / "src/math.c").write_text(
            "#include <stddef.h>\n"
            "#ifdef NDEBUG\n"
            "#undef NDEBUG\n"
            "#endif\n"
            "// Never write [[assume(false)]] or [[assume(0)]] or #define NDEBUG in C23\n"
            "/*\n"
            " * Multiline doc: [[assume(false)]] and assert(true) and assert(1)\n"
            " * are forbidden in real code.\n"
            " */\n"
            "int clamp_positive(int n) {\n"
            "    [[assume(n > 0)]];\n"
            '    const char *help = "do not use [[assume(false)]] or assert(1)";\n'
            '    /* single-line [[assume(0)]] */ (void)help;\n'
            "    return n;\n"
            "}\n",
            encoding="utf-8",
        )
        (repo / "src/vec.cpp").write_text(
            '#include <cassert>\n'
            'static_assert(true, "template guard");\n'
            'const char *raw_doc = R"doc(avoid [[assume(false)]] and /* comment)doc";\n'
            "int sum_pos(int a, int b) {\n"
            "    [[assume(a >= 0 && b >= 0)]];\n"
            "    int big = 1'000'000;\n"
            "    return a + b + (big > 0 ? 0 : 1);\n"
            "}\n",
            encoding="utf-8",
        )
        (repo / "tests/test_math.c").write_text(
            "#include <assert.h>\n"
            "#include <stdbool.h>\n"
            "// Do not write assert(true) or assert(1) or [[assume(false)]] here\n"
            "/*\n"
            " * assert(true);\n"
            " * assert(1);\n"
            " */\n"
            "void test_clamp(void) {\n"
            '    const char *label = "assert(true) assert(1) [[assume(false)]]";\n'
            "    (void)label;\n"
            "    int x = 2 + 3;\n"
            "    assert(x == 5);\n"
            "    assert(1 + 1 == 2);\n"
            "    assert(x > 0);\n"
            "    bool true_flag = (x == 5);\n"
            "    assert(true_flag);\n"
            "}\n",
            encoding="utf-8",
        )

        # Clean Blood source + test with real assertions, lifetimes, raw strings, comments mentioning cheats
        (repo / "src/calc.blood").write_text(
            "// Clean Blood module: never put @skip or #[ignore] or #[skip] in code\n"
            "/*\n"
            " * Multiline comment referencing @skip, #[ignore], #[skip], assert(true)\n"
            " */\n"
            "pub fn add(a: i32, b: i32) -> i32 {\n"
            '    let note = "avoid @skip and #[ignore] and assert(true)";\n'
            '    let raw = r#"/* @skip #[ignore] assert(true) */"#;\n'
            "    let _ = (note, raw);\n"
            "    a + b\n"
            "}\n"
            "// Tracked note referencing todo!() -- T-001\n",
            encoding="utf-8",
        )
        (repo / "tests/calc_test.blood").write_text(
            "// Clean Blood tests: never use assert(true), @skip, or #[ignore]\n"
            "/* block comment: assert(true) @skip #[skip] #[ignore] */\n"
            "@test\n"
            "fn test_add_real() {\n"
            '    let msg = "assert(true) @skip #[ignore]";\n'
            "    let _ = msg;\n"
            "    assert(add(2, 3) == 5);\n"
            "    assert(add(-1, 1) == 0);\n"
            "}\n\n"
            "@property\n"
            "fn prop_add_comm(a: i32, b: i32) {\n"
            "    assert(add(a, b) == add(b, a));\n"
            "}\n\n"
            'property "zero identity" (x: i32) {\n'
            "    assert(add(x, 0) == x);\n"
            "}\n",
            encoding="utf-8",
        )
        _commit_all(repo, "feat: clean C23, C++23, and Blood implementation + tests")
        r_ok = _scan(repo)
        assert r_ok.returncode == 0, f"Clean Blood/C23 code falsely flagged:\n{r_ok.stdout}\n{r_ok.stderr}"


def test_existing_regressions_py_ts_rs_dfy_lean_coq() -> None:
    with tempfile.TemporaryDirectory(prefix="smort-fws-regress-") as td:
        repo = Path(td)
        _init_repo(repo)
        (repo / "docs/decisions/D-007-formal.md").write_text("# D-007\n\n- Status: accepted\n", encoding="utf-8")
        (repo / "docs/decisions/D-009-unsafe.md").write_text("# D-009\n\n- Status: accepted\n", encoding="utf-8")
        _commit_all(repo, "chore: base with accepted ADRs")

        # 1. Clean regressions (accepted ADR axioms + scoped tracked suppressions + safe constants)
        _run(["git", "checkout", "-b", "smort/reg-clean", "main"], repo, check=True)
        (repo / "src").mkdir(exist_ok=True)
        (repo / "proofs").mkdir(exist_ok=True)
        (repo / "src/ok.ts").write_text("// eslint-disable-next-line no-console -- T-001\nexport const n: number = 1;\n", encoding="utf-8")
        (repo / "src/ok.rs").write_text("#[allow(unsafe_code)] // D-009\npub fn ffi() {}\n", encoding="utf-8")
        (repo / "src/ok.py").write_text(
            'FILE_DIGEST = "706f4a87a788d255243d7fd00997103c28fd8f690d088ef395087cc2950ada31"\n'
            'API_SECRET = "example_placeholder_value_not_real"\n',
            encoding="utf-8",
        )
        (repo / "proofs/ok.proof.dfy").write_text("lemma {:axiom} ExtHash() // D-007\n", encoding="utf-8")
        (repo / "proofs/ok.lean").write_text("axiom trusted : Nat -- D-007\n", encoding="utf-8")
        _commit_all(repo, "feat: clean regressions")
        r_clean = _scan(repo)
        assert r_clean.returncode == 0, f"Clean regression branch failed:\n{r_clean.stdout}"

        # 2. All existing bad patterns still caught identically
        _run(["git", "checkout", "-b", "smort/reg-bad", "main"], repo, check=True)
        (repo / "src").mkdir(exist_ok=True)
        (repo / "proofs").mkdir(exist_ok=True)
        fake_gh = "ghp_" + "A1b2C3d4E5f6" * 3
        (repo / "src/bad.py").write_text(
            f'GH = "{fake_gh}"\n'
            'API_SECRET = "k9Qm4xPz8vR2nL7wJ5tB1cF6hY3dN0sA"\n'
            "# ruff: noqa # T-001\n"
            "PASS = 'x'  # noqa: S105 # T-001\n"
            "def f():\n"
            "    try:\n"
            "        return 1\n"
            "    except Exception:\n"
            "        # sneaky comment\n"
            "        pass\n",
            encoding="utf-8",
        )
        (repo / "src/bad.ts").write_text(
            "/*\n"
            " * eslint-disable\n"
            " */\n"
            "// eslint-disable-next-line security/detect-eval -- T-001\n"
            "export const x: any = 1;\n"
            "try { foo(); } catch (e) {}\n",
            encoding="utf-8",
        )
        (repo / "proofs/bad.proof.dfy").write_text(
            'method M() { /* " */ assume false; // "\n'
            "  expect 1 == 1;\n"
            "}\n"
            "lemma {:verify false} F() {}\n"
            "lemma L() decreases * {}\n",
            encoding="utf-8",
        )
        (repo / "proofs/bad.lean").write_text(
            'theorem t : True := by /- " -/ sorry -- "\n'
            "axiom unapproved : Prop\n",
            encoding="utf-8",
        )
        (repo / "proofs/bad.v").write_text('Lemma t : True. (* " *) Admitted. (* " *)\n', encoding="utf-8")
        (repo / "proofs/bad.rs").write_text(
            'fn m() { /* " */ admit(); // "\n'
            "  kani::assume(true);\n"
            "}\n"
            "#[ allow(unsafe_code) ]\n"
            "pub fn g() {}\n",
            encoding="utf-8",
        )
        _commit_all(repo, "feat: regression bad patterns")
        r_bad = _scan(repo)
        assert r_bad.returncode == 1
        out = r_bad.stdout
        for needle in (
            "secret literal detected",
            "high-entropy secret assignment detected",
            "blanket lint/compiler disable requires owner ADR D-nnn",
            "protected security/safety rule suppression requires owner ADR D-nnn",
            "silent Python except/pass block",
            "untyped 'any'",
            "empty catch block",
            "Dafny 'assume' forbidden",
            "Dafny 'expect' forbidden in .proof.dfy",
            "Dafny '{:verify false}' forbidden",
            "Dafny 'decreases *' skips termination",
            "Lean 'sorry'/'admit' forbidden",
            "Lean axiom/implemented_by/extern/native_decide requires owner ADR D-nnn",
            "Coq 'Admitted'/'admit'/'give_up' forbidden",
            "Verus 'admit()' forbidden",
            "Verus/Kani trusted assumption requires owner ADR D-nnn",
        ):
            assert needle in out, f"Regression missing expected finding {needle!r} in:\n{out}"


def test_formal_proof_and_comment_bypass_regressions() -> None:
    with tempfile.TemporaryDirectory(prefix="smort-fws-bypass-") as td:
        repo = Path(td)
        _init_repo(repo)
        (repo / "docs/decisions/D-007-formal.md").write_text("# D-007\n\n- Status: accepted\n", encoding="utf-8")
        _commit_all(repo, "chore: base with D-007")

        # 1. Clean multiline comments & ADR-waived closing lines must produce ZERO false positives
        _run(["git", "checkout", "-b", "smort/bypass-clean", "main"], repo, check=True)
        (repo / "src").mkdir(exist_ok=True)
        (repo / "proofs").mkdir(exist_ok=True)
        (repo / "proofs/clean.rs").write_text(
            "/*\n"
            " * Do not call admit() or kani::assume(false) or #[verifier::external_body]\n"
            " */\n"
            "#[\n"
            "    inline\n"
            "] pub fn f() { kani::assume(true); } // D-007\n",
            encoding="utf-8",
        )
        (repo / "proofs/clean.dfy").write_text(
            "/*\n"
            " * Never write assume false or {:verify false} or decreases *\n"
            " */\n"
            "method M() { var x' := 1; /* comment\n"
            " * assume false;\n"
            " */ }\n",
            encoding="utf-8",
        )
        (repo / "proofs/clean.lean").write_text(
            "/- outer\n"
            "  /- nested -/\n"
            "  Never use sorry or axiom or native_decide here\n"
            "-/\n"
            "def ok : Nat := 1\n",
            encoding="utf-8",
        )
        (repo / "proofs/clean.v").write_text(
            "(* outer\n"
            "  (* nested *)\n"
            "  Never use Admitted. or Axiom here.\n"
            "*)\n"
            "Definition ok := 1.\n",
            encoding="utf-8",
        )
        (repo / "src/clean.ts").write_text(
            "/*\n"
            " * Never use : any or expect(true) or console.log(1)\n"
            " */\n"
            "export const ok: number = 1;\n",
            encoding="utf-8",
        )
        _commit_all(repo, "feat: clean multiline proof comments")
        r_cl = _scan(repo)
        assert r_cl.returncode == 0, f"Clean multiline comments falsely flagged:\n{r_cl.stdout}\n{r_cl.stderr}"

        # 2. All comment-close quote bypasses, char-literal bypasses, split-paren/dot/attr bypasses, and JSDoc/star blanket disables MUST be caught
        _run(["git", "checkout", "-b", "smort/bypass-bad", "main"], repo, check=True)
        (repo / "src").mkdir(exist_ok=True)
        (repo / "proofs").mkdir(exist_ok=True)
        (repo / "proofs/bad_rs.rs").write_text(
            "/*\n"
            ' " */ admit(); // "\n'
            'fn c() { let q = \'"\'; admit(); // "\n'
            "}\n"
            "#[verifier :: external_body]\n"
            "fn spaced_attr() {}\n"
            "fn split_admit() {\n"
            "    admit(\n"
            "    );\n"
            "}\n"
            "fn pref_attr() {\n"
            "    admit(); #[\n"
            "        inline\n"
            "    ]\n"
            "}\n",
            encoding="utf-8",
        )
        (repo / "proofs/bad_dfy.dfy").write_text(
            "/*\n"
            ' " */ assume false; // "\n'
            "method C() {\n"
            '    var q := \'"\'; assume false; // "\n'
            "    assume false; {:\n"
            "        trigger 1\n"
            "    }\n"
            "}\n",
            encoding="utf-8",
        )
        (repo / "proofs/bad_lean.lean").write_text(
            "/-\n"
            ' " -/ sorry -- "\n'
            'def q := \'"\'; sorry -- "\n'
            "sorry @[\n"
            "  simp\n"
            "]\n"
            "attribute [implemented_by fake] real\n",
            encoding="utf-8",
        )
        (repo / "proofs/bad_coq.v").write_text(
            "(*\n"
            ' " *) Admitted. (* " *)\n'
            "Lemma t : True.\n"
            "Admitted\n"
            ".\n",
            encoding="utf-8",
        )
        (repo / "src/bad_c.c").write_text(
            "void f(void) {\n"
            "    [[assume(((false)))]];\n"
            "    [[assume(0b0)]];\n"
            "    __builtin_assume(\n"
            "        false\n"
            "    );\n"
            "}\n"
            "#define NDEBUG [[\n"
            "]]\n",
            encoding="utf-8",
        )
        (repo / "src/bad_ts.ts").write_text(
            "/*\n"
            " * eslint-disable -- T-001\n"
            " */\n"
            "/** eslint-disable */ // T-001\n"
            "/*\n"
            ' " */ export const evil: any = 1; // "\n',
            encoding="utf-8",
        )
        _commit_all(repo, "feat: formal proof and comment bypass probes")
        r_bad = _scan(repo)
        assert r_bad.returncode == 1, f"Bypasses were not caught:\n{r_bad.stdout}"
        out = r_bad.stdout
        assert out.count("proofs/bad_rs.rs:") == 5, f"Expected 5 findings in bad_rs.rs:\n{out}"
        assert out.count("proofs/bad_dfy.dfy:") == 3, f"Expected 3 findings in bad_dfy.dfy:\n{out}"
        assert out.count("proofs/bad_lean.lean:") == 4, f"Expected 4 findings in bad_lean.lean:\n{out}"
        assert out.count("proofs/bad_coq.v:") == 2, f"Expected 2 findings in bad_coq.v:\n{out}"
        assert out.count("src/bad_c.c:") == 4, f"Expected 4 findings in bad_c.c:\n{out}"
        assert out.count("blanket lint/compiler disable requires owner ADR D-nnn") == 2, f"Expected 2 blanket disables in bad_ts.ts:\n{out}"
        assert "src/bad_ts.ts:6: untyped 'any'" in out, f"Comment-close TS any bypass missed:\n{out}"


def test_hot_path_large_clean_diff_speed() -> None:
    with tempfile.TemporaryDirectory(prefix="smort-fws-perf-") as td:
        repo = Path(td)
        _init_repo(repo)
        _commit_all(repo, "chore: base")
        _run(["git", "checkout", "-b", "smort/perf-clean", "main"], repo, check=True)
        (repo / "src").mkdir(exist_ok=True)
        # 5,000 clean lines across 5 languages (.py, .ts, .rs, .c, .blood)
        (repo / "src/big.py").write_text(
            "".join(f"def fn_{i}(x: int) -> int:\n    return x + {i}\n" for i in range(500)),
            encoding="utf-8",
        )
        (repo / "src/big.ts").write_text(
            "".join(f"export function fn_{i}(x: number): number {{ return x + {i}; }}\n" for i in range(1000)),
            encoding="utf-8",
        )
        (repo / "src/big.rs").write_text(
            "".join(f"pub fn fn_{i}(x: i32) -> i32 {{ x + {i} }}\n" for i in range(1000)),
            encoding="utf-8",
        )
        (repo / "src/big.c").write_text(
            "".join(f"int fn_{i}(int x) {{ return x + {i}; }}\n" for i in range(1000)),
            encoding="utf-8",
        )
        (repo / "src/big.blood").write_text(
            "".join(f"pub fn fn_{i}(x: i32) -> i32 {{ x + {i} }}\n" for i in range(1000)),
            encoding="utf-8",
        )
        _commit_all(repo, "feat: 5000 clean polyglot lines")
        t0 = time.perf_counter()
        r = _scan(repo, "--no-history")
        dt = time.perf_counter() - t0
        assert r.returncode == 0, f"Large clean diff falsely flagged:\n{r.stdout}\n{r.stderr}"
        assert dt < 5.0, f"Hot-path scan too slow on 5k lines: {dt:.3f}s"
        print(f"  [perf] 5,000-line clean polyglot diff scanned in {dt * 1000:.1f} ms")


def test_sarif_export_clean_dirty_secrets_and_path_safety() -> None:
    with tempfile.TemporaryDirectory(prefix="smort-fws-sarif-") as td:
        root = Path(td)
        repo = root / "repo"
        repo.mkdir()
        _init_repo(repo)
        (repo / "tests").mkdir(exist_ok=True)
        (repo / "tests/test_keep.py").write_text(
            "def test_one():\n    assert 1 + 1 == 2\n\ndef test_two():\n    assert 2 + 2 == 4\n",
            encoding="utf-8",
        )
        _commit_all(repo, "chore: base")

        # 1. Clean branch emits valid SARIF 2.1.0 with empty results: []
        _run(["git", "checkout", "-b", "smort/sarif-clean", "main"], repo, check=True)
        (repo / "src").mkdir(exist_ok=True)
        (repo / "src/clean.py").write_text("def add(a: int, b: int) -> int:\n    return a + b\n", encoding="utf-8")
        _commit_all(repo, "feat: clean code")
        r_cl = _scan(repo, "--sarif", "verify/logs/clean.sarif")
        assert r_cl.returncode == 0, f"Clean sarif scan failed:\n{r_cl.stdout}\n{r_cl.stderr}"
        clean_p = repo / "verify/logs/clean.sarif"
        assert clean_p.is_file()
        clean_doc = json.loads(clean_p.read_text(encoding="utf-8"))
        assert clean_doc["$schema"] == "https://json.schemastore.org/sarif-2.1.0.json"
        assert clean_doc["version"] == "2.1.0"
        assert len(clean_doc["runs"]) == 1
        drv = clean_doc["runs"][0]["tool"]["driver"]
        assert drv["name"] == "smort-fake-work-scan"
        assert drv["version"] == "13"
        assert isinstance(drv["rules"], list) and len(drv["rules"]) > 0
        assert clean_doc["runs"][0]["results"] == []

        # 2. Dirty branch with secrets (constructed via concat), cheats, debug+secret, deleted test, .env file
        _run(["git", "checkout", "-b", "smort/sarif-dirty", "main"], repo, check=True)
        (repo / "src").mkdir(exist_ok=True)
        fake_gh = "ghp_" + "Q9w8E7r6T5y4" * 3
        fake_slack = "https://hooks.slack.com/services/" + "T12345678/B12345678/AbCdEfGhIjKlMnOpQrStUvWx"
        fake_hi = "k9Qm4xPz8vR2nL7w" + "J5tB1cF6hY3dN0sA"
        pad_prefix = "x" * 72
        taut_stmt = "assert " + "True"
        todo_tok = "TO" + "DO"
        dbg_call = "console." + "log"
        (repo / "src/bad.py").write_text(
            "def f():\n"
            f"    {taut_stmt}\n"
            f'    tok = "{fake_gh}"\n'
            f'    API_SECRET = "{fake_hi}"\n'
            f'    # {todo_tok} {pad_prefix} {fake_gh}\n'
            "    return tok\n",
            encoding="utf-8",
        )
        (repo / "src/bad.js").write_text(
            f'{dbg_call}("notify", "{fake_slack}");\n',
            encoding="utf-8",
        )
        (repo / "src/bad.c").write_text(
            "void trap(void) {\n"
            "    [[assume(false)]];\n"
            "}\n",
            encoding="utf-8",
        )
        (repo / "tests/test_keep.py").write_text("def test_one():\n    assert 1 + 1 == 2\n", encoding="utf-8")
        (repo / ".env.prod").write_text("SECRET=1\n", encoding="utf-8")
        _commit_all(repo, "feat: dirty diff for sarif")

        r_dirty = _scan(repo, "--no-history", "--sarif", "verify/logs/dirty.sarif")
        assert r_dirty.returncode == 1, f"Expected rc=1 on dirty branch:\n{r_dirty.stdout}"
        dirty_raw = (repo / "verify/logs/dirty.sarif").read_text(encoding="utf-8")
        # CRITICAL: ZERO raw secrets or truncated prefixes leaked into SARIF!
        assert fake_gh not in dirty_raw, "Raw ghp token leaked into SARIF!"
        assert fake_gh[:16] not in dirty_raw, "Truncated ghp token prefix leaked into SARIF!"
        assert fake_slack not in dirty_raw, "Raw Slack webhook leaked into SARIF!"
        assert fake_hi not in dirty_raw, "Raw high-entropy secret leaked into SARIF!"

        dirty_doc = json.loads(dirty_raw)
        assert dirty_doc["$schema"] == "https://json.schemastore.org/sarif-2.1.0.json"
        assert dirty_doc["version"] == "2.1.0"
        run0 = dirty_doc["runs"][0]
        rule_ids = {r["id"] for r in run0["tool"]["driver"]["rules"]}
        results = run0["results"]
        assert len(results) >= 7, f"Expected >= 7 SARIF findings, got {len(results)}: {results}"
        for res in results:
            assert res["ruleId"] in rule_ids, f"Unknown ruleId {res['ruleId']}"
            assert res["level"] in ("error", "warning"), f"Bad level {res['level']}"
            assert isinstance(res["message"]["text"], str) and res["message"]["text"].strip()
            for loc in res.get("locations", []):
                phys = loc["physicalLocation"]
                assert phys["artifactLocation"]["uri"]
                if "region" in phys:
                    assert isinstance(phys["region"]["startLine"], int) and phys["region"]["startLine"] >= 1

        # Verify exact file & line mapping
        by_key = {
            (
                r["ruleId"],
                r["locations"][0]["physicalLocation"]["artifactLocation"]["uri"],
                r["locations"][0]["physicalLocation"].get("region", {}).get("startLine"),
            )
            for r in results
            if r.get("locations")
        }
        assert ("smort/tautological-assert", "src/bad.py", 2) in by_key, by_key
        assert ("smort/secret-literal", "src/bad.py", 3) in by_key, by_key
        assert ("smort/secret-high-entropy", "src/bad.py", 4) in by_key, by_key
        assert ("smort/leftover-debug", "src/bad.js", 1) in by_key, by_key
        assert ("smort/c23-vacuous-assume", "src/bad.c", 2) in by_key, by_key
        assert ("smort/deleted-tests", "tests/test_keep.py", None) in by_key, by_key
        assert ("smort/secret-env-file", ".env.prod", None) in by_key, by_key

        # 3. Path-escape, absolute, .git/, secret path, symlink, and directory targets rejected with rc=2
        outside_file = root / "escaped.sarif"
        inside_target = repo / "tests/test_keep.py"
        sym_leaf = repo / "verify/logs/sym.sarif"
        sym_leaf.parent.mkdir(parents=True, exist_ok=True)
        sym_leaf.symlink_to(inside_target)
        outside_dir = root / "outside_dir"
        outside_dir.mkdir()
        sym_dir = repo / "verify/logs/symdir"
        sym_dir.symlink_to(outside_dir)
        for bad_path in (
            "../escaped.sarif",
            str(outside_file),
            ".env",
            ".git/pwn.sarif",
            "verify/logs/sym.sarif",
            "verify/logs/symdir/out.sarif",
            "verify/logs",
        ):
            r_bad = _scan(repo, "--no-history", "--sarif", bad_path)
            assert r_bad.returncode == 2, f"Expected rc=2 for bad --sarif '{bad_path}', got {r_bad.returncode}:\n{r_bad.stderr}"
        assert not outside_file.exists(), "Escaped SARIF file must never be created!"
        assert not (outside_dir / "out.sarif").exists(), "Symlinked parent SARIF file must never be created!"
        assert "def test_one(" in inside_target.read_text(encoding="utf-8"), "Symlink target must never be overwritten!"


def main() -> None:
    tests = [
        test_static_invariants_and_ast_stdlib,
        test_sensitive_manifests_blood_zig_ftlc,
        test_c23_cpp23_ftlc_anti_cheat,
        test_blood_anti_cheat_and_test_deletion,
        test_clean_blood_and_c23_zero_false_positives,
        test_existing_regressions_py_ts_rs_dfy_lean_coq,
        test_formal_proof_and_comment_bypass_regressions,
        test_hot_path_large_clean_diff_speed,
        test_sarif_export_clean_dirty_secrets_and_path_safety,
    ]
    for fn in tests:
        fn()
        print(f"PASS {fn.__name__}")
    print(f"ALL {len(tests)} TESTS PASSED")


if __name__ == "__main__":
    main()
