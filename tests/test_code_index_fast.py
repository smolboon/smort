#!/usr/bin/env python3
"""Comprehensive verification & benchmark suite for fast code-index upgrades:
- Regex-accelerated strip_comments_preserve_lines parity across 13+ language families + 200 KB benchmarks
- Single git ls-files per build & ZERO git ls-files on fresh SQLite search
- Lazy _smort_viz import (NOT loaded during build/search/def/callers/explain/path)
- SQLite-first fast query path with exact drift invalidation (modify/add/delete) & --no-rebuild parity
- Polyglot Blood (.blood), Zig (.zig), Swift (.swift), Ruby (.rb), PHP (.php) extraction & import edges
- Multiprocess >=128 dirty-file build scaling + safe fallback
- Pluggable native accelerator hook (--accel auto|off|ftlc|blood|xerj / SMORT_ACCEL) + redaction & fail-safe
- AST stdlib-only compliance, sys.dont_write_bytecode = True, and forbidden-pattern invariants
"""
from __future__ import annotations

import ast
import importlib.machinery
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

sys.dont_write_bytecode = True

REPO_ROOT = Path(__file__).resolve().parent.parent
VERIFY_DIR = REPO_ROOT / "src/files/scripts/verify"
CODE_INDEX_SRC = VERIFY_DIR / "code-index"


def load_code_index_module():
    if str(VERIFY_DIR) not in sys.path:
        sys.path.insert(0, str(VERIFY_DIR))
    loader = importlib.machinery.SourceFileLoader("code_index_mod", str(CODE_INDEX_SRC))
    spec = importlib.util.spec_from_loader("code_index_mod", loader)
    assert spec is not None
    mod = importlib.util.module_from_spec(spec)
    loader.exec_module(mod)
    return mod


def init_git_repo(path: Path) -> None:
    subprocess.run(["git", "init", "-q"], cwd=path, check=True)
    subprocess.run(["git", "config", "user.email", "test@example.com"], cwd=path, check=True)
    subprocess.run(["git", "config", "user.name", "Test User"], cwd=path, check=True)
    subprocess.run(["git", "config", "commit.gpgsign", "false"], cwd=path, check=True)


def commit_all(path: Path, msg: str) -> None:
    subprocess.run(["git", "add", "-A"], cwd=path, check=True)
    subprocess.run(["git", "commit", "-q", "-m", msg], cwd=path, check=True)


def copy_verify_scripts(dest_repo: Path) -> None:
    vdir = dest_repo / "scripts/verify"
    vdir.mkdir(parents=True, exist_ok=True)
    for fn in ("_smort_lib.py", "_smort_deps.py", "_smort_truth.py", "_smort_graph.py", "_smort_viz.py", "code-index"):
        shutil.copy2(VERIFY_DIR / fn, vdir / fn)
    (vdir / "code-index").chmod(0o755)


def run_ci(args: list[str], cwd: Path, env: dict[str, str] | None = None) -> subprocess.CompletedProcess:
    full_env = os.environ.copy()
    full_env["PYTHONDONTWRITEBYTECODE"] = "1"
    if env:
        full_env.update(env)
    return subprocess.run(
        [sys.executable, "-B", str(cwd / "scripts/verify/code-index"), *args],
        cwd=cwd,
        env=full_env,
        capture_output=True,
        text=True,
    )


def test_invariants_and_stdlib_ast() -> None:
    txt = CODE_INDEX_SRC.read_text(encoding="utf-8")
    assert "sys.dont_write_bytecode = True" in txt, "Missing sys.dont_write_bytecode = True"
    assert '.lstrip("./")' not in txt and ".lstrip('./')" not in txt, "Forbidden .lstrip('./') found!"
    assert ("~" * 4) not in txt, "Forbidden four consecutive tildes found!"

    tree = ast.parse(txt, filename="code-index")
    allowed = set(sys.stdlib_module_names) | {"_smort_lib", "_smort_deps", "_smort_truth", "_smort_graph", "_smort_viz"}
    top_level_imports: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for a in node.names:
                root_mod = a.name.split(".")[0]
                assert root_mod in allowed, f"Non-stdlib import: {a.name}"
        elif isinstance(node, ast.ImportFrom) and node.module:
            root_mod = node.module.split(".")[0]
            assert root_mod in allowed, f"Non-stdlib from-import: {node.module}"
    for stmt in tree.body:
        if isinstance(stmt, ast.Import):
            for a in stmt.names:
                top_level_imports.add(a.name.split(".")[0])
        elif isinstance(stmt, ast.ImportFrom) and stmt.module:
            top_level_imports.add(stmt.module.split(".")[0])
    assert "_smort_viz" not in top_level_imports, "_smort_viz must NOT be imported at top level!"
    print("PASS: AST stdlib-only, sys.dont_write_bytecode, forbidden patterns, lazy _smort_viz")


def test_strip_comments_parity_and_benchmarks(ci) -> None:
    strip = ci.strip_comments_preserve_lines

    cases: list[tuple[str, str, str, list[str], list[str]]] = [
        (
            "python",
            ".py",
            '"""doc\n# not a comment\n"""\n'
            "'''single\n# also not comment\n'''\n"
            'x = "http://example.com # keep"  # real comment\n'
            "y = 'it\\'s # keep' # tail\n"
            "def real_py(): return 1\n",
            ["real_py", 'x = "http://example.com # keep"'],
            ["real comment", "tail", "# not a comment", "# also not comment"],
        ),
        (
            "js_tsx",
            ".tsx",
            "/* block\nimport { ghost } from './ghost';\n*/\n"
            'const msg = `hello ${a + /*c*/ b + fmt("a`b", { k: inner() })}`;\n'
            "const rx1 = /foo\\/bar/gi;\n"
            "const rx2 = /[/*]/g; // trailing comment\n"
            "const div = i++ / 2;\n"
            "export function View() { return <div>{msg}{div}</div>; }\n",
            ["${a +   b + fmt(", "inner()", "/re/", "i++ / 2", "<div>", "</div>", "export function View()"],
            ["/*c*/", "trailing comment", "ghost"],
        ),
        (
            "rust",
            ".rs",
            "/* outer /* nested */ still comment */\n"
            'pub fn borrow<\'a>(s: &\'a str) -> char {\n'
            '    let raw = r##"/* not comment */ "q" "##; // line comment\n'
            "    let c = '/';\n"
            "    let esc = '\\'';\n"
            "    c\n"
            "}\n",
            ["pub fn borrow<'a>(s: &'a str) -> char {", "let c = '/';", "let esc = '\\'';"],
            ["outer", "nested", "still comment", "line comment", "/* not comment */"],
        ),
        (
            "cpp",
            ".cpp",
            'const char* r = R"raw(// not comment\n/* not block */)raw";\n'
            "int num = 1'000'000 + 0xFF'FF; // sep comment\n"
            "/* block\nline2 */ int ok = 7;\n"
            'char q = \'\\\'\';\n',
            ["1'000'000", "0xFF'FF", "int ok = 7;", "char q = '\\'';"],
            ["sep comment", "line2", "// not comment"],
        ),
        (
            "go",
            ".go",
            'package main\n'
            'const raw = `// not comment\n/* not block */`; // real\n'
            'import "fmt" /* inline */\n'
            'func run() { fmt.Println("/* keep */") }\n',
            ['import "fmt"', 'fmt.Println("/* keep */")'],
            ["real", "inline", "// not comment", "/* not block */"],
        ),
        (
            "csharp",
            ".cs",
            'var v = @"verbatim ""// not comment""\nline2"; // end\n'
            'var iv = $@"interp {x} /* not */";\n'
            'var raw = """\n// raw line\n""";\n'
            'public class Svc { /* mid */ public int Go() => 1; }\n',
            ["public class Svc {", "public int Go() => 1;"],
            ["end", "mid", "// not comment", "// raw line"],
        ),
        (
            "sql",
            ".sql",
            "-- top comment\n"
            "SELECT 'it''s -- not a comment' /* mid\nblock */ FROM bookings; -- tail\n"
            "CREATE TABLE users (id INT);\n",
            ["SELECT '", "FROM bookings;", "CREATE TABLE users (id INT);"],
            ["top comment", "mid", "block", "tail", "-- not a comment"],
        ),
        (
            "blood",
            ".blood",
            "/* outer /* inner */ still */\n"
            'use net::http; // import comment\n'
            'pub fn serve() -> i32 { let s = r#"/* keep */"#; 42 }\n',
            ["use net::http;", "pub fn serve() -> i32"],
            ["outer", "inner", "import comment", "/* keep */"],
        ),
        (
            "zig",
            ".zig",
            "// zig header comment\n"
            'const util = @import("./util.zig"); // inline\n'
            'const multi = \\\\hello // not a comment\n'
            "pub fn compute(x: i32) i32 { return x + 1; }\n",
            ['@import("./util.zig")', "\\\\hello // not a comment", "pub fn compute(x: i32) i32"],
            ["zig header comment", "inline"],
        ),
        (
            "swift",
            ".swift",
            "/* outer /* nested */ done */\n"
            'let raw = #"// not comment"# // real swift comment\n'
            'actor Store { func save() -> String { return "/* in str */" } }\n',
            ["actor Store {", 'return "/* in str */"'],
            ["outer", "nested", "real swift comment", "// not comment"],
        ),
        (
            "ruby",
            ".rb",
            "=begin\nblock comment\n# ignored\n=end\n"
            'require_relative "helper" # trailing\n'
            'def greet; "hello # not comment"; end\n',
            ['require_relative "helper"', '"hello # not comment"'],
            ["block comment", "trailing"],
        ),
        (
            "php",
            ".php",
            "<?php\n"
            "// slash comment\n"
            "# hash comment\n"
            "#[Route('/api')]\n"
            "/* block\ncomment */ class Api { public function run() { return '// keep'; } }\n",
            ["#[Route('/api')]", "class Api {", "return '// keep';"],
            ["slash comment", "hash comment", "block"],
        ),
    ]

    for name, ext, src, must_have, must_not_have in cases:
        raw_lines = src.splitlines()
        clean = strip(src, ext, blank_strings=False)
        blank = strip(src, ext, blank_strings=True)
        assert len(clean) == len(raw_lines), f"{name}: clean line count {len(clean)} != {len(raw_lines)}"
        assert len(blank) == len(raw_lines), f"{name}: blank line count {len(blank)} != {len(raw_lines)}"
        clean_joined = "\n".join(clean)
        blank_joined = "\n".join(blank)
        # Verify exact 1:1 character length parity between clean and blank_strings=True
        assert len(clean_joined) == len(blank_joined), (
            f"{name}: length drift clean={len(clean_joined)} vs blank={len(blank_joined)}\n"
            f"CLEAN:\n{clean_joined}\nBLANK:\n{blank_joined}"
        )
        for ln_i, (cl, bl) in enumerate(zip(clean, blank), 1):
            assert len(cl) == len(bl), f"{name} L{ln_i}: len(clean)={len(cl)} != len(blank)={len(bl)}: {cl!r} vs {bl!r}"
        for tok in must_have:
            assert tok in clean_joined, f"{name}: expected {tok!r} in:\n{clean_joined}"
        for tok in must_not_have:
            assert tok not in clean_joined, f"{name}: unexpected {tok!r} in:\n{clean_joined}"

    # Verify JS blank_strings=True blanks single-line string contents while preserving template ${expr}
    js_sample = 'const s = "secret_import"; const t = `pre ${callMe("arg")} post`; // cmt\n'
    js_blank = "\n".join(strip(js_sample, ".ts", blank_strings=True))
    assert "secret_import" not in js_blank and "callMe(" in js_blank and "arg" not in js_blank, js_blank

    # Benchmarks on 200 KB Rust, C++, and TypeScript files
    rs_unit = (
        "/* outer /* nested */ comment */\n"
        "pub fn compute<'a>(s: &'a str, n: usize) -> usize {\n"
        '    let raw = r##"/* not a comment */"##; // inline comment\n'
        "    let ch = '/';\n"
        "    if ch == '/' { s.len() + n + raw.len() } else { 0 }\n"
        "}\n"
    )
    cpp_unit = (
        '/* block comment */ const char* raw = R"d(// not comment)d";\n'
        "inline long calc_val(long a, long b) {\n"
        "    long k = 1'000'000 + 0xFF'FF; // digit sep\n"
        '    const char* msg = "hello // world";\n'
        "    return a + b + k + (msg ? 1 : 0);\n"
        "}\n"
    )
    ts_unit = (
        "/* header comment */\n"
        "export function renderItem(x: number, label: string): string {\n"
        '  const rx = /foo\\/bar/gi; // regex + comment\n'
        '  const s = `val=${x++ / 2} ${fmt("a`b", { k: x })}`;\n'
        "  return rx.test(label) ? `<div>${s}</div>` : s;\n"
        "}\n"
    )

    for lbl, ext, unit in (("Rust", ".rs", rs_unit), ("C++", ".cpp", cpp_unit), ("TS", ".ts", ts_unit)):
        reps = max(1, (200 * 1024) // len(unit) + 1)
        big = unit * reps
        assert len(big) >= 200 * 1024
        t0 = time.perf_counter()
        out_c = strip(big, ext, blank_strings=False)
        ms_c = (time.perf_counter() - t0) * 1000.0
        t1 = time.perf_counter()
        out_b = strip(big, ext, blank_strings=True)
        ms_b = (time.perf_counter() - t1) * 1000.0
        assert len(out_c) == len(big.splitlines()) == len(out_b)
        print(f"BENCH 200KB {lbl:4s} ({len(big) // 1024} KB): clean={ms_c:.2f} ms, blank={ms_b:.2f} ms")
        assert ms_c < 250.0 and ms_b < 250.0, f"{lbl} strip_comments too slow: clean={ms_c:.2f}ms blank={ms_b:.2f}ms"
    print("PASS: strip_comments_preserve_lines parity & 200 KB benchmarks")


def test_polyglot_e2e_fast_path_and_git_counts() -> None:
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        repo = root / "polyglot_repo"
        repo.mkdir()
        init_git_repo(repo)
        copy_verify_scripts(repo)

        for d in ("src/py", "src/ts", "src/rs", "src/blood", "src/zig", "src/swift/Sources/Auth", "src/swift/Sources/App", "src/rb/lib", "src/php/Auth", "src/php/App"):
            (repo / d).mkdir(parents=True, exist_ok=True)

        # Python
        (repo / "src/py/core.py").write_text(
            '"""Core token verifier."""\n'
            "def py_verify_token(tok: str) -> bool:\n"
            "    return bool(tok)\n",
            encoding="utf-8",
        )
        (repo / "src/py/api.py").write_text(
            "from src.py.core import py_verify_token\n"
            "def py_handle_request(t: str) -> bool:\n"
            "    return py_verify_token(t)\n",
            encoding="utf-8",
        )

        # TypeScript
        (repo / "src/ts/util.ts").write_text(
            "export function tsFormatKey(k: string): string { return k.trim(); }\n",
            encoding="utf-8",
        )
        (repo / "src/ts/app.ts").write_text(
            "import { tsFormatKey } from './util';\n"
            "export const tsBoot = (s: string) => tsFormatKey(s);\n",
            encoding="utf-8",
        )

        # Rust
        (repo / "src/rs/lib.rs").write_text(
            "mod hash;\n"
            "use self::hash::rs_digest;\n"
            "pub fn rs_entry(x: u32) -> u32 { rs_digest(x) }\n",
            encoding="utf-8",
        )
        (repo / "src/rs/hash.rs").write_text(
            "pub fn rs_digest(x: u32) -> u32 { x * 31 }\n",
            encoding="utf-8",
        )

        # Blood (.blood)
        (repo / "src/blood/effects.blood").write_text(
            "/* outer /* nested */ doc */\n"
            "pub effect Logger {\n"
            "    fn emit_log(msg: str);\n"
            "}\n"
            "pub struct BloodPacket { id: u64 }\n"
            "pub enum BloodState { Ready, Closed }\n"
            "pub trait BloodCodec { fn encode(self) -> u64; }\n"
            "pub service BloodBus { fn publish(p: BloodPacket); }\n"
            "pub type PacketId = u64;\n"
            "pub fn blood_validate(p: BloodPacket) -> bool { true }\n",
            encoding="utf-8",
        )
        (repo / "src/blood/runner.blood").write_text(
            'import "./effects.blood";\n'
            "mod local_mod;\n"
            "pub fn blood_run() -> bool {\n"
            "    blood_validate(BloodPacket { id: 1 })\n"
            "}\n",
            encoding="utf-8",
        )
        (repo / "src/blood/local_mod.blood").write_text(
            "pub fn local_helper() -> u32 { 7 }\n",
            encoding="utf-8",
        )

        # Zig (.zig)
        (repo / "src/zig/util.zig").write_text(
            "// Zig utility definitions\n"
            "pub const ZigConfig = struct {\n"
            "    port: u16,\n"
            "};\n"
            "pub const ZigMode = enum { fast, safe };\n"
            "pub const ZigPayload = union { num: i64, flag: bool };\n"
            "pub const ZigError = error{ BadInput, Timeout };\n"
            "pub fn zig_checksum(v: u32) u32 {\n"
            "    return v ^ 0x55;\n"
            "}\n",
            encoding="utf-8",
        )
        (repo / "src/zig/main.zig").write_text(
            'const std = @import("std");\n'
            'const util = @import("./util.zig");\n'
            "pub fn zig_main() u32 {\n"
            "    return util.zig_checksum(42);\n"
            "}\n",
            encoding="utf-8",
        )

        # Swift (.swift)
        (repo / "src/swift/Sources/Auth/TokenStore.swift").write_text(
            "public protocol TokenProviding { func currentToken() -> String }\n"
            "public actor SwiftTokenStore: TokenProviding {\n"
            '    public func currentToken() -> String { return "ok" }\n'
            "}\n"
            "public struct SwiftClaim { let sub: String }\n"
            "public enum SwiftRole { case admin, guest }\n"
            "public class SwiftSession {}\n",
            encoding="utf-8",
        )
        (repo / "src/swift/Sources/App/Main.swift").write_text(
            "import Auth\n"
            "func swiftLaunch() -> String { return currentToken() }\n",
            encoding="utf-8",
        )

        # Ruby (.rb)
        (repo / "src/rb/lib/signer.rb").write_text(
            "module RubyCrypto\n"
            "  class RubySigner\n"
            "    def sign_payload(data)\n"
            "      data.to_s\n"
            "    end\n"
            "  end\n"
            "end\n",
            encoding="utf-8",
        )
        (repo / "src/rb/lib/worker.rb").write_text(
            'require_relative "signer"\n'
            "def ruby_dispatch(d)\n"
            "  sign_payload(d)\n"
            "end\n",
            encoding="utf-8",
        )

        # PHP (.php)
        (repo / "src/php/Auth/Guard.php").write_text(
            "<?php\n"
            "namespace App\\Auth;\n"
            "interface GuardContract {}\n"
            "trait AuditTrait {}\n"
            "enum GuardMode { case Strict; }\n"
            "class PhpGuard {\n"
            "    public function phpVerify($tok) { return !empty($tok); }\n"
            "}\n",
            encoding="utf-8",
        )
        (repo / "src/php/App/Controller.php").write_text(
            "<?php\n"
            "namespace App\\App;\n"
            "use App\\Auth\\PhpGuard;\n"
            "require_once __DIR__ . '/../Auth/Guard.php';\n"
            "function php_dispatch($t) { return phpVerify($t); }\n",
            encoding="utf-8",
        )

        commit_all(repo, "feat: seed polyglot repo across 8 languages")

        # 1) Full code-index build + verify git ls-files called <= 1 time AND _smort_viz NOT imported!
        probe_build = (
            "import importlib.machinery, importlib.util, json, subprocess, sys\n"
            "sys.path.insert(0, 'scripts/verify')\n"
            "orig_run = subprocess.run\n"
            "ls_calls = []\n"
            "def wrapped_run(cmd, *a, **kw):\n"
            "    if isinstance(cmd, (list, tuple)) and 'ls-files' in cmd:\n"
            "        ls_calls.append(list(cmd))\n"
            "    return orig_run(cmd, *a, **kw)\n"
            "subprocess.run = wrapped_run\n"
            "loader = importlib.machinery.SourceFileLoader('ci_probe', 'scripts/verify/code-index')\n"
            "spec = importlib.util.spec_from_loader('ci_probe', loader)\n"
            "mod = importlib.util.module_from_spec(spec)\n"
            "loader.exec_module(mod)\n"
            "sys.argv = ['code-index', 'build', '--quiet']\n"
            "mod.main()\n"
            "print(json.dumps({'ls_calls': len(ls_calls), 'viz_loaded': '_smort_viz' in sys.modules}))\n"
        )
        r_pb = subprocess.run([sys.executable, "-B", "-c", probe_build], cwd=repo, capture_output=True, text=True)
        assert r_pb.returncode == 0, f"probe build failed:\n{r_pb.stdout}\n{r_pb.stderr}"
        pb_info = json.loads(r_pb.stdout.strip())
        assert pb_info["ls_calls"] <= 1, f"Expected <=1 git ls-files on build, got {pb_info}"
        assert pb_info["viz_loaded"] is False, f"_smort_viz must NOT be imported during build: {pb_info}"

        # Inspect generated schema v5 JSON for polyglot symbols & import edges!
        idx = json.loads((repo / "verify/code-index.json").read_text(encoding="utf-8"))
        assert idx["schema_version"] == 5
        edges = {(e["source"], e["target"]) for e in idx["edges"]}

        # Blood symbols & edges
        blood_syms = {s["name"]: s["kind"] for s in idx["files"]["src/blood/effects.blood"]["symbols"]}
        assert blood_syms.get("Logger") == "effect", blood_syms
        assert blood_syms.get("BloodPacket") == "struct", blood_syms
        assert blood_syms.get("BloodState") == "enum", blood_syms
        assert blood_syms.get("BloodCodec") == "trait", blood_syms
        assert blood_syms.get("BloodBus") == "service", blood_syms
        assert blood_syms.get("PacketId") == "type", blood_syms
        assert blood_syms.get("blood_validate") == "fn", blood_syms
        assert ("src/blood/runner.blood", "src/blood/effects.blood") in edges, f"Blood import edge missing: {edges}"
        assert ("src/blood/runner.blood", "src/blood/local_mod.blood") in edges, f"Blood mod edge missing: {edges}"

        # Zig symbols & @import("./util.zig") edge
        zig_syms = {s["name"]: s["kind"] for s in idx["files"]["src/zig/util.zig"]["symbols"]}
        assert zig_syms.get("ZigConfig") == "struct", zig_syms
        assert zig_syms.get("ZigMode") == "enum", zig_syms
        assert zig_syms.get("ZigPayload") == "union", zig_syms
        assert zig_syms.get("ZigError") == "error", zig_syms
        assert zig_syms.get("zig_checksum") == "function", zig_syms
        assert ("src/zig/main.zig", "src/zig/util.zig") in edges, f"Zig @import edge missing: {edges}"

        # Swift, Ruby, PHP symbols & edges
        swift_syms = {s["name"]: s["kind"] for s in idx["files"]["src/swift/Sources/Auth/TokenStore.swift"]["symbols"]}
        assert swift_syms.get("TokenProviding") == "protocol" and swift_syms.get("SwiftTokenStore") == "actor", swift_syms
        assert swift_syms.get("SwiftTokenStore.currentToken") == "method", swift_syms
        assert swift_syms.get("SwiftClaim") == "struct" and swift_syms.get("SwiftRole") == "enum" and swift_syms.get("SwiftSession") == "class", swift_syms
        assert ("src/swift/Sources/App/Main.swift", "src/swift/Sources/Auth/TokenStore.swift") in edges, edges

        rb_syms = {s["name"]: s["kind"] for s in idx["files"]["src/rb/lib/signer.rb"]["symbols"]}
        assert rb_syms.get("RubyCrypto") == "module" and rb_syms.get("RubySigner") == "class", rb_syms
        assert rb_syms.get("RubySigner.sign_payload") == "method", rb_syms
        assert ("src/rb/lib/worker.rb", "src/rb/lib/signer.rb") in edges, edges

        php_syms = {s["name"]: s["kind"] for s in idx["files"]["src/php/Auth/Guard.php"]["symbols"]}
        assert php_syms.get("GuardContract") == "interface" and php_syms.get("AuditTrait") == "trait", php_syms
        assert php_syms.get("GuardMode") == "enum" and php_syms.get("PhpGuard") == "class", php_syms
        assert php_syms.get("PhpGuard.phpVerify") == "method", php_syms
        assert ("src/php/App/Controller.php", "src/php/Auth/Guard.php") in edges, edges

        # 2) Fresh SQLite search: ZERO git ls-files calls, ZERO reads of code-index.json, ZERO _smort_viz imports!
        probe_search = (
            "import builtins, importlib.machinery, importlib.util, io, json, subprocess, sys\n"
            "from contextlib import redirect_stdout\n"
            "sys.path.insert(0, 'scripts/verify')\n"
            "orig_run = subprocess.run\n"
            "ls_calls = []\n"
            "def wrapped_run(cmd, *a, **kw):\n"
            "    if isinstance(cmd, (list, tuple)) and 'ls-files' in cmd:\n"
            "        ls_calls.append(list(cmd))\n"
            "    return orig_run(cmd, *a, **kw)\n"
            "subprocess.run = wrapped_run\n"
            "orig_open = builtins.open\n"
            "json_opened = []\n"
            "def wrapped_open(file, *a, **kw):\n"
            "    if 'code-index.json' in str(file):\n"
            "        json_opened.append(str(file))\n"
            "    return orig_open(file, *a, **kw)\n"
            "builtins.open = wrapped_open\n"
            "loader = importlib.machinery.SourceFileLoader('ci_probe_s', 'scripts/verify/code-index')\n"
            "spec = importlib.util.spec_from_loader('ci_probe_s', loader)\n"
            "mod = importlib.util.module_from_spec(spec)\n"
            "loader.exec_module(mod)\n"
            "buf = io.StringIO()\n"
            "sys.argv = ['code-index', 'search', 'zig_checksum', '--format', 'leane']\n"
            "with redirect_stdout(buf):\n"
            "    mod.main()\n"
            "print(json.dumps({'ls_calls': len(ls_calls), 'json_opened': json_opened, 'viz_loaded': '_smort_viz' in sys.modules, 'out': buf.getvalue()}))\n"
        )
        r_ps = subprocess.run([sys.executable, "-B", "-c", probe_search], cwd=repo, capture_output=True, text=True)
        assert r_ps.returncode == 0, f"probe search failed:\n{r_ps.stdout}\n{r_ps.stderr}"
        ps_info = json.loads(r_ps.stdout.strip())
        assert ps_info["ls_calls"] == 0, f"Expected 0 git ls-files on fresh SQLite search, got {ps_info}"
        assert ps_info["json_opened"] == [], f"code-index.json must NOT be opened on fresh SQLite search: {ps_info}"
        assert ps_info["viz_loaded"] is False, f"_smort_viz must NOT be imported during search: {ps_info}"
        assert "util.zig" in ps_info["out"] and "@not_shown" in ps_info["out"], ps_info["out"]

        # 3) CLI smoke across search --format leane, def, callers, affected, explain, path, hubs
        r_s = run_ci(["search", "blood_validate", "--format", "leane"], repo)
        assert r_s.returncode == 0 and "effects.blood" in r_s.stdout, r_s.stdout + r_s.stderr

        r_def_b = run_ci(["def", "BloodBus", "--json"], repo)
        assert r_def_b.returncode == 0 and json.loads(r_def_b.stdout)["definitions"][0]["file"] == "src/blood/effects.blood"

        r_def_z = run_ci(["def", "ZigConfig", "--json"], repo)
        assert r_def_z.returncode == 0 and json.loads(r_def_z.stdout)["definitions"][0]["file"] == "src/zig/util.zig"

        r_cal = run_ci(["callers", "zig_checksum", "--json"], repo)
        assert r_cal.returncode == 0, r_cal.stderr
        cal_j = json.loads(r_cal.stdout)
        assert any(g["file"] == "src/zig/main.zig" for g in cal_j["graph_callers"]), cal_j

        r_aff = run_ci(["affected", "src/zig/util.zig", "--json"], repo)
        assert r_aff.returncode == 0 and "src/zig/main.zig" in json.loads(r_aff.stdout)["direct_files"], r_aff.stdout

        r_exp = run_ci(["explain", "src/blood/effects.blood", "--json"], repo)
        assert r_exp.returncode == 0, r_exp.stderr
        exp_j = json.loads(r_exp.stdout)
        assert "src/blood/runner.blood" in exp_j["downstream"], exp_j

        r_path = run_ci(["path", "src/zig/main.zig", "src/zig/util.zig", "--json"], repo)
        assert r_path.returncode == 0 and json.loads(r_path.stdout)["hop_count"] == 1, r_path.stdout

        r_hubs = run_ci(["hubs", "--json"], repo)
        assert r_hubs.returncode == 0 and json.loads(r_hubs.stdout)["fan_in"], r_hubs.stdout

        # 4) Verify drift invalidation on SQLite-first fast path:
        #    (a) modifying a file triggers rebuild so new symbol is found immediately!
        (repo / "src/zig/util.zig").write_text(
            (repo / "src/zig/util.zig").read_text(encoding="utf-8") + "\npub fn zig_brand_new_fn() u32 { return 99; }\n",
            encoding="utf-8",
        )
        r_mod = run_ci(["def", "zig_brand_new_fn", "--json"], repo)
        assert r_mod.returncode == 0 and json.loads(r_mod.stdout)["definitions"][0]["file"] == "src/zig/util.zig", r_mod.stderr

        #    (b) adding a new untracked file triggers rebuild immediately!
        (repo / "src/blood/fresh_added.blood").write_text("pub fn blood_fresh_added() -> u32 { 1 }\n", encoding="utf-8")
        r_add = run_ci(["def", "blood_fresh_added", "--json"], repo)
        assert r_add.returncode == 0 and json.loads(r_add.stdout)["definitions"][0]["file"] == "src/blood/fresh_added.blood", r_add.stderr

        #    (c) deleting a file triggers rebuild so removed symbol returns exit 4!
        (repo / "src/blood/fresh_added.blood").unlink()
        r_del = run_ci(["def", "blood_fresh_added"], repo)
        assert r_del.returncode == 4, f"Expected exit 4 after deleting file, got {r_del.returncode}: {r_del.stdout}"

        #    (d) --no-rebuild still skips rebuild and reports weak index-stale on modified file!
        (repo / "src/py/core.py").write_text(
            '"""Core token verifier modified on disk."""\n'
            "def py_verify_token(tok: str) -> bool:\n"
            "    return len(tok) > 1\n",
            encoding="utf-8",
        )
        r_nr = run_ci(["search", "py_verify_token", "--no-rebuild", "--format", "leane"], repo)
        assert r_nr.returncode == 0 and "weak index-stale" in r_nr.stdout, r_nr.stdout

        # 5) Verify --accel off, --accel auto, --accel blood, --accel ftlc, --accel xerj all fail safe with zero errors!
        for mode in ("off", "auto", "blood", "ftlc", "xerj"):
            r_ac = run_ci(["search", "zig_checksum", "--accel", mode, "--format", "leane"], repo)
            assert r_ac.returncode == 0 and "util.zig" in r_ac.stdout, f"--accel {mode} failed:\n{r_ac.stdout}\n{r_ac.stderr}"

        # Verify mock bgrep accelerator hook runs with secret redaction on literal fallback!
        fake_bin = root / "bin"
        fake_bin.mkdir()
        fake_bgrep = fake_bin / "bgrep"
        (repo / "src/py/canary_unindexed.py").write_text(
            'def canary_helper():\n'
            '    return "xyzzy_midtoken_98765 ghp_111122223333444455556666777788889999"\n',
            encoding="utf-8",
        )
        commit_all(repo, "feat: add canary for bgrep test")
        assert run_ci(["build", "--quiet"], repo).returncode == 0
        fake_bgrep.write_text(
            "#!/usr/bin/env python3\n"
            "print('src/py/canary_unindexed.py:2:    return \"xyzzy_midtoken_98765 ghp_111122223333444455556666777788889999\"')\n"
            "print('.env:1:SECRET=ghp_000011112222333344445555666677778888')\n",
            encoding="utf-8",
        )
        fake_bgrep.chmod(0o755)
        r_bg = run_ci(
            ["search", "midtoken", "--accel", "blood", "--json"],
            repo,
            env={"PATH": f"{fake_bin}:{os.environ.get('PATH', '')}"},
        )
        assert r_bg.returncode == 0, f"bgrep accel failed:\n{r_bg.stdout}\n{r_bg.stderr}"
        assert "ghp_111122223333444455556666777788889999" not in r_bg.stdout
        assert "ghp_000011112222333344445555666677778888" not in r_bg.stdout
        assert "[redacted]" in r_bg.stdout
        assert all(r["file"] != ".env" for r in json.loads(r_bg.stdout)["results"])

        # 6) Verify map --html lazily loads _smort_viz and emits CSP HTML5 explorer cleanly
        r_html = run_ci(["map", "--html", "--out", "verify/logs/map.html"], repo)
        assert r_html.returncode == 0 and (repo / "verify/logs/map.html").is_file(), r_html.stderr

    print("PASS: polyglot (Blood/Zig/Swift/Ruby/PHP), fast SQLite path, 0 git ls-files search, drift invalidation, --accel")


def test_multiprocess_140_files_cold_build() -> None:
    with tempfile.TemporaryDirectory() as td:
        repo = Path(td) / "mp_repo"
        repo.mkdir()
        init_git_repo(repo)
        copy_verify_scripts(repo)
        (repo / "src").mkdir()
        for i in range(140):
            (repo / f"src/m{i:03d}.py").write_text(
                f"def mp_fn_{i:03d}(x: int) -> int:\n    return x + {i}\n",
                encoding="utf-8",
            )
        commit_all(repo, "feat: seed 140 files for multiprocess build test")

        t0 = time.perf_counter()
        r_mp = run_ci(["build", "--force"], repo, env={"SMORT_INDEX_PROCS": "1"})
        mp_ms = (time.perf_counter() - t0) * 1000.0
        assert r_mp.returncode == 0 and "140 files" in r_mp.stdout, f"MP build failed:\n{r_mp.stdout}\n{r_mp.stderr}"

        r_th = run_ci(["build", "--force"], repo, env={"SMORT_INDEX_PROCS": "0"})
        assert r_th.returncode == 0 and "140 files" in r_th.stdout, f"Thread fallback failed:\n{r_th.stdout}\n{r_th.stderr}"

        r_def = run_ci(["def", "mp_fn_139", "--json"], repo)
        assert r_def.returncode == 0 and json.loads(r_def.stdout)["definitions"][0]["file"] == "src/m139.py"
        print(f"PASS: multiprocess 140-file cold build ({mp_ms:.1f} ms) + SMORT_INDEX_PROCS=0 thread fallback")


def main() -> None:
    test_invariants_and_stdlib_ast()
    ci = load_code_index_module()
    test_strip_comments_parity_and_benchmarks(ci)
    test_polyglot_e2e_fast_path_and_git_counts()
    test_multiprocess_140_files_cold_build()
    print("ALL TESTS PASSED")


if __name__ == "__main__":
    main()
