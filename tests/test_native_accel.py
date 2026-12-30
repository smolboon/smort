#!/usr/bin/env python3
"""Verification suite and alternating A/B benchmark for accel/smort_accel.c."""
from __future__ import annotations

import ast
import hashlib
import importlib.machinery
import importlib.util
import json
import math
import os
import platform
import re
import shutil
import sqlite3
import stat
import statistics
import subprocess
import sys
import tempfile
import time
from pathlib import Path

sys.dont_write_bytecode = True

ROOT = Path(__file__).resolve().parent.parent
SRC_C = ROOT / "accel" / "smort_accel.c"
BLOOD_SPIKE = ROOT / "accel" / "blood_spike.blood"
BUILD_SMORT_PY = ROOT / "scripts" / "build_smort.py"


# =============================================================================
# Compiler discovery & zero-warning build
# =============================================================================

def compile_accel(build_dir: Path) -> tuple[Path, str]:
    """Compile accel/smort_accel.c with ftlc, clang, or gcc (-Wall -Wextra -Werror -O3)."""
    assert SRC_C.is_file(), f"Missing source file: {SRC_C}"
    out_bin = build_dir / "smort-accel"

    ftlc = shutil.which("ftlc")
    if ftlc:
        cmd = [ftlc, str(SRC_C), "-o", str(out_bin)]
        res = subprocess.run(cmd, capture_output=True, text=True)
        assert res.returncode == 0, f"ftlc build failed:\n{res.stderr}\n{res.stdout}"
        return out_bin, "ftlc"

    cc = shutil.which("clang") or shutil.which("gcc")
    assert cc is not None, "No C compiler found (tried ftlc, clang, gcc)"
    cc_name = Path(cc).name

    # Try -std=c23 first, fall back to -std=c17 on older toolchains.
    need_lm = sys.platform.startswith("linux")
    chosen_std = None
    last_err = ""
    for std in ("c23", "c17"):
        lm_options = [["-lm"]] if need_lm else [[], ["-lm"]]
        for extra_libs in lm_options:
            cmd = [
                cc, f"-std={std}", "-O3", "-Wall", "-Wextra", "-Werror",
                str(SRC_C), "-o", str(out_bin), *extra_libs,
            ]
            res = subprocess.run(cmd, capture_output=True, text=True)
            if res.returncode == 0:
                assert res.stderr.strip() == "", f"Unexpected compiler warnings:\n{res.stderr}"
                chosen_std = std
                used_cmd = f"{cc_name} -std={std} -O3 -Wall -Wextra -Werror" + (
                    " -lm" if extra_libs else ""
                )
                break
            last_err = res.stderr
        if chosen_std is not None:
            break

    assert chosen_std is not None, f"Failed to compile {SRC_C}:\n{last_err}"

    # If C23 succeeded, also verify C17 compiles with zero warnings for strict portability.
    if chosen_std == "c23":
        c17_bin = build_dir / "smort-accel-c17"
        c17_libs = ["-lm"] if need_lm else []
        res17 = subprocess.run(
            [cc, "-std=c17", "-O3", "-Wall", "-Wextra", "-Werror", str(SRC_C), "-o", str(c17_bin), *c17_libs],
            capture_output=True,
            text=True,
        )
        assert res17.returncode == 0 and res17.stderr.strip() == "", (
            f"C17 fallback compatibility check failed:\n{res17.stderr}"
        )

    return out_bin, used_cmd


# =============================================================================
# Functional verification tests
# =============================================================================

def test_version(bin_path: Path) -> None:
    res = subprocess.run([str(bin_path), "version"], capture_output=True, text=True, check=True)
    data = json.loads(res.stdout)
    expected = {
        "engine": "smort-accel",
        "lang": "c23",
        "ops": ["version", "strip-comments", "sha256", "entropy-scan", "bench-scan", "literal-search", "batch-strip"],
    }
    assert data == expected, f"version mismatch:\n  got:      {data}\n  expected: {expected}"


def test_sha256(bin_path: Path, work_dir: Path) -> None:
    # Deterministic 200 KB binary payload covering all byte values 0x00..0xFF
    large_bin = bytes(((i * 37 + (i >> 8) * 13) & 0xFF) for i in range(200 * 1024))
    chunk_m1 = bytes((i * 19 + 7) & 0xFF for i in range(65535))
    chunk_eq = bytes((i * 23 + 11) & 0xFF for i in range(65536))
    chunk_p1 = bytes((i * 29 + 13) & 0xFF for i in range(65537))
    cases: list[tuple[str, bytes]] = [
        ("empty.bin", b""),
        ("one.bin", b"a"),
        ("len55.bin", b"A" * 55),
        ("len56.bin", b"B" * 56),
        ("len63.bin", b"X" * 63),
        ("len64.bin", b"C" * 64),
        ("len65.bin", b"Y" * 65),
        ("len119.bin", b"Z" * 119),
        ("len120.bin", b"W" * 120),
        ("len128.bin", b"D" * 128),
        ("chunk_65535.bin", chunk_m1),
        ("chunk_65536.bin", chunk_eq),
        ("chunk_65537.bin", chunk_p1),
        ("bin200k.bin", large_bin),
    ]
    paths: list[Path] = []
    expected_hashes: dict[str, str] = {}
    for name, payload in cases:
        p = work_dir / name
        p.write_bytes(payload)
        paths.append(p)
        expected_hashes[str(p)] = hashlib.sha256(payload).hexdigest()

    res = subprocess.run(
        [str(bin_path), "sha256", *(str(p) for p in paths)],
        capture_output=True,
        text=True,
        check=True,
    )
    lines = res.stdout.splitlines()
    assert len(lines) == len(paths), f"Expected {len(paths)} lines, got {len(lines)}"
    for line, p in zip(lines, paths):
        parts = line.split("  ", 1)
        assert len(parts) == 2, f"Bad sha256 output format: {line!r}"
        got_hex, got_path = parts
        assert got_path == str(p), f"Path mismatch: {got_path!r} != {str(p)!r}"
        exp_hex = expected_hashes[str(p)]
        assert got_hex == exp_hex, f"SHA-256 mismatch for {p.name}: {got_hex} != {exp_hex}"

    # Streaming stdin ("-") with embedded NUL bytes and empty stdin
    for stdin_payload in (b"", b"\x00\xff\x00hello\x00" * 1024):
        r_stdin = subprocess.run(
            [str(bin_path), "sha256", "-"],
            input=stdin_payload,
            capture_output=True,
            check=True,
        )
        got = r_stdin.stdout.decode("utf-8").strip()
        exp = f"{hashlib.sha256(stdin_payload).hexdigest()}  -"
        assert got == exp, f"stdin sha256 mismatch: {got!r} != {exp!r}"

    # Directory & missing file must fail cleanly (rc=1) while still hashing valid siblings
    missing_p = work_dir / "does_not_exist.bin"
    r_err = subprocess.run(
        [str(bin_path), "sha256", str(work_dir), str(missing_p), str(paths[1])],
        capture_output=True,
        text=True,
    )
    assert r_err.returncode == 1, f"Expected rc=1 on dir/missing, got {r_err.returncode}"
    assert expected_hashes[str(paths[1])] in r_err.stdout, "Valid file after error should still hash"


def run_strip(bin_path: Path, ext: str, source: str) -> str:
    res = subprocess.run(
        [str(bin_path), "strip-comments", ext],
        input=source.encode("utf-8"),
        capture_output=True,
        check=True,
    )
    return res.stdout.decode("utf-8")


def test_strip_comments(bin_path: Path) -> None:
    # 1. C: //, /* */, escaped quotes in strings & char literals, non-nested /* /* */
    c_src = (
        'int main(void) { // line comment\n'
        '    int/*mid*/x = 1;\n'
        '    /* multi\n'
        '       line */\n'
        '    const char *s = "escaped \\" // /* keep */"; // trailing\n'
        "    char q = '\\''; // after char literal\n"
        '    /* /* c does not nest */ return x;\n'
        '}\n'
    )
    c_expected = (
        'int main(void) { \n'
        '    int x = 1;\n'
        '    \n'
        ' \n'
        '    const char *s = "escaped \\" // /* keep */"; \n'
        "    char q = '\\''; \n"
        '      return x;\n'
        '}\n'
    )
    c_out = run_strip(bin_path, ".c", c_src)
    assert c_out.count("\n") == c_src.count("\n"), "C newline count changed"
    assert c_out == c_expected, f"C strip mismatch:\nGOT:\n{c_out!r}\nEXP:\n{c_expected!r}"

    # 2. Rust: nested /* /* */ */, lifetimes 'a, raw strings r#"..."#, char literals
    rs_src = (
        "fn borrow<'a>(s: &'a str) -> &'a str { // strip after lifetime\n"
        "    /* outer /* nested */ still outer\n"
        "       end outer */\n"
        '    let raw = r#"/* keep raw */ // keep raw"#;\n'
        '    let esc = "quote \\" // keep";\n'
        "    let ch = '\\''; // strip after char\n"
        "    s\n"
        "}\n"
    )
    rs_expected = (
        "fn borrow<'a>(s: &'a str) -> &'a str { \n"
        "    \n"
        " \n"
        '    let raw = r#"/* keep raw */ // keep raw"#;\n'
        '    let esc = "quote \\" // keep";\n'
        "    let ch = '\\''; \n"
        "    s\n"
        "}\n"
    )
    rs_out = run_strip(bin_path, ".rs", rs_src)
    assert rs_out.count("\n") == rs_src.count("\n"), "Rust newline count changed"
    assert rs_out == rs_expected, f"Rust strip mismatch:\nGOT:\n{rs_out!r}\nEXP:\n{rs_expected!r}"

    # 3. Python: triple-quoted strings (""" and '''), # inside strings, # comments
    py_src = (
        'DOC = """\n'
        '# inside triple double\n'
        'escaped \\""" still inside\n'
        '""" # outer comment\n'
        "ALT = '''# inside triple single''' # trailing\n"
        'MSG = "hello # world \\" # still" # strip me\n'
        "# full line comment\n"
        "x = 42\n"
    )
    py_expected = (
        'DOC = """\n'
        '# inside triple double\n'
        'escaped \\""" still inside\n'
        '""" \n'
        "ALT = '''# inside triple single''' \n"
        'MSG = "hello # world \\" # still" \n'
        "\n"
        "x = 42\n"
    )
    py_out = run_strip(bin_path, ".py", py_src)
    assert py_out.count("\n") == py_src.count("\n"), "Python newline count changed"
    assert py_out == py_expected, f"Python strip mismatch:\nGOT:\n{py_out!r}\nEXP:\n{py_expected!r}"

    # 4. SQL: --, /* */, 'it''s -- safe', double-quoted identifier
    sql_src = (
        "-- leading header comment\n"
        "SELECT 'it''s -- safe', \"col--1\" -- trailing comment\n"
        "/* multi\n"
        "   line block */\n"
        "FROM events;\n"
    )
    sql_expected = (
        "\n"
        "SELECT 'it''s -- safe', \"col--1\" \n"
        "\n"
        " \n"
        "FROM events;\n"
    )
    sql_out = run_strip(bin_path, ".sql", sql_src)
    assert sql_out.count("\n") == sql_src.count("\n"), "SQL newline count changed"
    assert sql_out == sql_expected, f"SQL strip mismatch:\nGOT:\n{sql_out!r}\nEXP:\n{sql_expected!r}"

    # 5. Extra sanity checks: Go raw string, Shell quotes, Terraform/HCL mixed comments
    go_src = 's := `// keep\n/* keep */`\nx := 1 // drop\n'
    go_out = run_strip(bin_path, ".go", go_src)
    assert go_out == 's := `// keep\n/* keep */`\nx := 1 \n'

    sh_src = "echo '# keep' \\#keep # drop\n"
    sh_out = run_strip(bin_path, ".sh", sh_src)
    assert sh_out == "echo '# keep' \\#keep \n"

    tf_src = 'a = "http://ok" # drop1\nb = 2 // drop2\n/* drop3 */\nc = 3\n'
    tf_out = run_strip(bin_path, ".tf", tf_src)
    assert tf_out == 'a = "http://ok" \nb = 2 \n \nc = 3\n'


def test_strip_comments_regressions(bin_path: Path, work_dir: Path) -> None:
    # 1. C++ / C23 character literal prefixes (L'x', u'x', U'x', u8'x') vs digit separators (1'000'000)
    cpp_src = (
        "wchar_t w = L'x'; // strip after L-char\n"
        "char16_t u16 = u'y'; /* strip after u-char */\n"
        "char32_t u32 = U'z'; // strip after U-char\n"
        "auto c8 = u8'a'; /* strip after u8-char */\n"
        "uint64_t n = 1'000'000 + 0xDEAD'BEEF; // strip after digit sep\n"
        'const char *raw = R"(// keep\n/* keep */)"; // strip after raw\n'
        'const char *tag = u8R"tag(") // keep)tag"; // strip after tagged raw\n'
    )
    cpp_expected = (
        "wchar_t w = L'x'; \n"
        "char16_t u16 = u'y';  \n"
        "char32_t u32 = U'z'; \n"
        "auto c8 = u8'a';  \n"
        "uint64_t n = 1'000'000 + 0xDEAD'BEEF; \n"
        'const char *raw = R"(// keep\n/* keep */)"; \n'
        'const char *tag = u8R"tag(") // keep)tag"; \n'
    )
    assert run_strip(bin_path, ".cpp", cpp_src) == cpp_expected
    # C23 digit separator + wide char literal on .c as well
    assert run_strip(bin_path, ".c", "int x = 1'000; wchar_t w = L'a'; // drop\n") == "int x = 1'000; wchar_t w = L'a'; \n"

    # 2. Rust: unclosed/malformed '\ across newline, UTF-8 & escaped char literals, invalid UTF-8 bytes
    rs_src = (
        "let bad = '\\\n"
        "// must still be stripped\n"
        "let utf = '🦀'; // strip after 4-byte utf8 char\n"
        "let hex = '\\x7f'; // strip after hex escape\n"
        "let uni = '\\u{1F600}'; // strip after unicode escape\n"
        'let br = br##"/* keep "# */"##; // strip after br##\n'
    )
    rs_expected = (
        "let bad = '\\\n"
        "\n"
        "let utf = '🦀'; \n"
        "let hex = '\\x7f'; \n"
        "let uni = '\\u{1F600}'; \n"
        'let br = br##"/* keep "# */"##; \n'
    )
    assert run_strip(bin_path, ".rs", rs_src) == rs_expected
    # Invalid UTF-8 lead byte after quote + embedded NUL bytes + truncated EOF inputs must not crash or read OOB
    for raw_bytes, ext in (
        (b"let x = '\xc0\n'; // drop\n", ".rs"),
        (b"int a = 0;\x00 // drop\nint b = 1;\n", ".c"),
        (b"/* unclosed block\nline2", ".c"),
        (b'const char *s = "trailing\\', ".c"),
        (b"let r = r###\"unclosed", ".rs"),
        (b'"""unclosed triple\\', ".py"),
    ):
        res = subprocess.run([str(bin_path), "strip-comments", ext], input=raw_bytes, capture_output=True, check=True)
        assert res.stdout.count(b"\n") == raw_bytes.count(b"\n"), f"Newline drift on {ext}: {raw_bytes!r}"
    # Embedded NUL byte preserved intact
    nul_out = subprocess.run(
        [str(bin_path), "strip-comments", ".c"],
        input=b"a\x00b // drop\nc\n",
        capture_output=True,
        check=True,
    ).stdout
    assert nul_out == b"a\x00b \nc\n", f"NUL handling mismatch: {nul_out!r}"

    # 3. JS/TS: regex literals (with [//] and "), division vs regex, .mts/.cts extensions, nested templates
    ts_src = (
        "const r1 = /http:[/][/]example\\.com/gi; // drop\n"
        'const r2 = /"not a string/; // drop\n'
        "const d1 = a / b / c; // drop\n"
        "const d2 = x++ / 2; // drop\n"
        'const tpl = `a ${ { k: "}" } /* } */ } // keep`; // drop\n'
    )
    ts_expected = (
        "const r1 = /http:[/][/]example\\.com/gi; \n"
        'const r2 = /"not a string/; \n'
        "const d1 = a / b / c; \n"
        "const d2 = x++ / 2; \n"
        'const tpl = `a ${ { k: "}" }   } // keep`; \n'
    )
    for ext in (".ts", ".mts", ".cts", ".js"):
        got = run_strip(bin_path, ext, ts_src)
        assert got == ts_expected, f"{ext} mismatch:\nGOT: {got!r}\nEXP: {ts_expected!r}"

    # 4. Shell: $# / ${#arr[@]} / mid-word # preserved; word-start # stripped
    sh_src = "echo $# ${#arr[@]} https://a.b/#frag # drop\necho '# keep\n# still' # drop2\n"
    sh_exp = "echo $# ${#arr[@]} https://a.b/#frag \necho '# keep\n# still' \n"
    assert run_strip(bin_path, ".sh", sh_src) == sh_exp

    # 5. PHP 8 #[Attribute] preserved while # line comments stripped
    php_src = '#[Route("/api")] # drop\n$x = 1; // drop2\n'
    assert run_strip(bin_path, ".php", php_src) == '#[Route("/api")] \n$x = 1; \n'

    # 6. SQL backtick identifiers with -- and doubled backticks
    sql_src = "SELECT `col--1`, `a``--b` -- drop\nFROM t;\n"
    assert run_strip(bin_path, ".sql", sql_src) == "SELECT `col--1`, `a``--b` \nFROM t;\n"

    # 7. Ruby =begin ... =end block comments preserving exact newline count
    rb_src = "=begin\n# hidden\nfoo = 1\n=end trailing\nx = 2 # drop\n"
    rb_out = run_strip(bin_path, ".rb", rb_src)
    assert rb_out.count("\n") == rb_src.count("\n") and rb_out == "\n\n\n\nx = 2 \n", repr(rb_out)

    # 8. Extensionless file named "go" & dotfile ".rs" in bench-scan must match Path.suffix == ""
    noext_dir = work_dir / "noext"
    noext_dir.mkdir(exist_ok=True)
    f_go = noext_dir / "go"
    f_dot = noext_dir / ".rs"
    f_go.write_text("/* not a go file\nline2\n", encoding="utf-8")
    f_dot.write_text("line1\nline2\n", encoding="utf-8")
    r_bench = subprocess.run(
        [str(bin_path), "bench-scan", str(f_go), str(f_dot)],
        capture_output=True,
        text=True,
        check=True,
    )
    assert json.loads(r_bench.stdout) == py_bench_scan([f_go, f_dot])

    # 9. Self-contained multi-language parity cases matching code-index strip_comments_preserve_lines
    parity_cases = [
        (".c", 'int a = 1; // drop\n/* multi\nline */ int b = 2;\n', ['int a = 1; ', '', '  int b = 2;']),
        (".rs", "fn f<'a>(x: &'a str) -> usize { /* a /* b */ c */ x.len() } // drop\n", ["fn f<'a>(x: &'a str) -> usize {   x.len() } "]),
        (".py", 's = "a # b" # drop\n# full\nx = 1\n', ['s = "a # b" ', '', 'x = 1']),
        (".sql", "SELECT 1 /* blk */ -- drop\nFROM t;\n", ["SELECT 1   ", "FROM t;"]),
        (".go", 'x := 1 // drop\n/* blk */ y := 2\n', ['x := 1 ', '  y := 2']),
        (".sh", 'echo "a # b" # drop\nx=1\n', ['echo "a # b" ', 'x=1']),
        (".tf", 'a = "http://x" # d1\nb = 2 // d2\n/* d3 */\n', ['a = "http://x" ', 'b = 2 ', ' ']),
        (".php", '#[Route("/x")] # drop\n$a = 1; // drop\n', ['#[Route("/x")] ', '$a = 1; ']),
    ]
    for ext, sample, exp_lines in parity_cases:
        c_lines = run_strip(bin_path, ext, sample).splitlines()
        assert c_lines == exp_lines, f"code-index parity mismatch for {ext}:\n  C:   {c_lines!r}\n  Exp: {exp_lines!r}"


def test_entropy_scan(bin_path: Path, work_dir: Path) -> None:
    secret_a = "k9M2pV7nQ4wR8zT1yU5bC3aD6fG0hJ2x"
    secret_b = "mQ7vR2xK9pN4wL8zT1yU5bC3aD6fG0hJ"
    sample_file = work_dir / "entropy_cases.cfg"
    sample_file.write_text(
        "\n".join([
            "# Synthetic entropy-scan fixture",
            f'SERVICE_TOKEN = "{secret_a}"',
            'GIT_COMMIT_LOWER = "a1b2c3d4e5f60718293a4b5c6d7e8f9012345678"',
            'GIT_COMMIT_MIXED = "a1B2c3D4e5F60718293a4B5c6D7e8F9012345678"',
            'SHA256_DIGEST = "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855"',
            'DOCS_URL = "https://api.service.internal/v2/AbCdEfGhIjKlMnOpQrStUvWxYz012345"',
            'REQUEST_UUID = "550e8400-e29b-41d4-a716-446655440000"',
            'PLACEHOLDER_1 = "example_k9M2pV7nQ4wR8zT1yU5bC3aD6fG0h"',
            'PLACEHOLDER_2 = "placeholder_k9M2pV7nQ4wR8zT1yU5bC3aD"',
            'PLACEHOLDER_3 = "dummy_k9M2pV7nQ4wR8zT1yU5bC3aD6fG0hJ"',
            'PLACEHOLDER_4 = "redacted_k9M2pV7nQ4wR8zT1yU5bC3aD6fG"',
            f'DB_DSN = "postgres://svc:{secret_b}@db.internal:5432/prod"',
        ]) + "\n",
        encoding="utf-8",
    )

    res = subprocess.run(
        [str(bin_path), "entropy-scan", str(sample_file)],
        capture_output=True,
        text=True,
        check=True,
    )
    # Must NEVER echo raw secret tokens!
    assert secret_a not in res.stdout and secret_a not in res.stderr, "Raw secret_a leaked!"
    assert secret_b not in res.stdout and secret_b not in res.stderr, "Raw secret_b leaked!"

    hits = [json.loads(line) for line in res.stdout.splitlines() if line.strip()]
    assert len(hits) == 2, f"Expected exactly 2 hits, got {len(hits)}: {hits}"
    assert hits[0]["file"] == str(sample_file)
    assert hits[0]["line"] == 2
    assert hits[0]["len"] == len(secret_a)
    assert hits[0]["entropy"] >= 4.2
    assert hits[1]["line"] == 12
    assert hits[1]["len"] == len(secret_b)
    assert hits[1]["entropy"] >= 4.2


def test_entropy_scan_regressions(bin_path: Path, work_dir: Path) -> None:
    sec1 = "k9M2pV7nQ4wR8zT1yU5bC3aD6fG0hJ2x"
    sec2 = "mQ7vR2xK9pN4wL8zT1yU5bC3aD6fG0hJ"
    sec_b64 = "k9M2pV7nQ4wR8zT1yU5bC3aD6fG0hJ=="
    # Long (>256 byte) high-entropy token & placeholder-containing long token
    long_secret = "".join(
        "aAbBcCdDeEfFgGhHiIjJkKlLmMnNoOpPqQrRsStTuUvVwWxXyYzZ0123456789-_"[((i * 17 + 5) % 64)]
        for i in range(300)
    )
    long_placeholder = long_secret[:140] + "REDACTED" + long_secret[148:]

    reg_file = work_dir / "entropy_regressions.env"
    reg_file.write_text(
        "\n".join([
            "DOCS_URL=https://api.service.internal/v2/AbCdEfGhIjKlMnOpQrStUvWxYz012345",
            "url:https://api.service.internal/v2/AbCdEfGhIjKlMnOpQrStUvWxYz012345",
            f"DB_URL=postgres://admin@corp.com:{sec1}@db.internal:5432/prod",
            f"DB_EX=postgres://svc:{sec2}@db.example.com:5432/prod",
            f'EMAIL_URL = "https://admin@corp.com:{sec1}@api.internal/v1"',
            f'STRIPE_URL = "https://{sec2}:@api.stripe.com/v1/charges"',
            f'GH_URL = "https://{sec1}:x-oauth-basic@github.com/org/repo.git"',
            f"B64_TOK={sec_b64}",
            f"LONG_TOK={long_secret}",
            f"LONG_SAFE={long_placeholder}",
        ]) + "\n",
        encoding="utf-8",
    )

    res = subprocess.run(
        [str(bin_path), "entropy-scan", str(reg_file)],
        capture_output=True,
        text=True,
        check=True,
    )
    for secret in (sec1, sec2, sec_b64, long_secret):
        assert secret not in res.stdout and secret not in res.stderr, "Raw secret leaked!"

    hits = [json.loads(line) for line in res.stdout.splitlines() if line.strip()]
    got_pairs = [(h["line"], h["len"]) for h in hits]
    exp_pairs = [
        (3, len(sec1)),
        (4, len(sec2)),
        (5, len(sec1)),
        (6, len(sec2)),
        (7, len(sec1)),
        (8, len(sec_b64)),
        (9, len(long_secret)),
    ]
    assert got_pairs == exp_pairs, f"Entropy regression mismatch:\n  got: {got_pairs}\n  exp: {exp_pairs}\n  hits: {hits}"
    assert py_entropy_scan_text(reg_file.read_text(encoding="utf-8")) == len(exp_pairs)

    # Adversarial 50,000 '=' banner must run in O(L) (< 200 ms even under load, vs >340 ms O(L^2) bug)
    banner = work_dir / "eq_banner.txt"
    banner.write_text("=" * 50_000 + "\n", encoding="utf-8")
    t0 = time.perf_counter()
    r_eq = subprocess.run([str(bin_path), "entropy-scan", str(banner)], capture_output=True, text=True, check=True)
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    assert r_eq.stdout.strip() == "", f"Expected 0 hits on '=' banner, got {r_eq.stdout!r}"
    assert elapsed_ms < 200.0, f"50k '=' banner regressed to O(L^2): {elapsed_ms:.1f} ms"

    # Directory passed to entropy-scan must fail cleanly (rc=1)
    r_dir = subprocess.run([str(bin_path), "entropy-scan", str(work_dir)], capture_output=True, text=True)
    assert r_dir.returncode == 1 and "read error" in r_dir.stderr


def test_build_smort_regressions(work_dir: Path) -> None:
    # Syntax check via ast.parse (never creates __pycache__)
    source = BUILD_SMORT_PY.read_text(encoding="utf-8")
    ast.parse(source, filename=str(BUILD_SMORT_PY))
    assert "sys.dont_write_bytecode = True" in source

    spec = importlib.util.spec_from_file_location("_build_smort_test", str(BUILD_SMORT_PY))
    assert spec is not None and spec.loader is not None
    bs = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(bs)

    # 1. atomic_write cleans up temp files on write failure AND os.replace failure, and preserves/sets modes
    aw_dir = work_dir / "aw"
    aw_dir.mkdir()
    target = aw_dir / "out.txt"
    bs.atomic_write(target, "hello\n")
    assert target.read_bytes() == b"hello\n"
    assert stat.S_IMODE(target.stat().st_mode) == 0o644

    target.chmod(0o755)
    bs.atomic_write(target, "updated\n")
    assert stat.S_IMODE(target.stat().st_mode) == 0o755

    # Write failure (lone surrogate cannot encode to UTF-8) -> zero leaked temp files
    try:
        bs.atomic_write(target, "\ud800")
        raise AssertionError("Expected UnicodeEncodeError")
    except UnicodeEncodeError:
        pass
    assert list(aw_dir.glob("*.tmp.*")) == [], f"Leaked temp file after write error: {list(aw_dir.iterdir())}"
    assert target.read_bytes() == b"updated\n", "Original file must remain intact on failed write"

    # os.replace failure (target is a directory) -> zero leaked temp files
    dir_target = aw_dir / "dir_target"
    dir_target.mkdir()
    try:
        bs.atomic_write(dir_target, "x\n")
        raise AssertionError("Expected OSError replacing directory")
    except OSError:
        pass
    assert list(aw_dir.glob("*.tmp.*")) == [], f"Leaked temp file after replace error: {list(aw_dir.iterdir())}"

    # 2. Path validation rejects traversal, abs paths, backslashes, NULs, double slashes, and symlinks
    files_dir = work_dir / "val_files"
    files_dir.mkdir()
    for bad in ("", "../evil.py", "/etc/passwd", "a\\b.py", "a//b.py", "./a.py", "a/", "a/\x00b"):
        try:
            bs.validate_rel_path(bad, files_dir)
            raise AssertionError(f"Unsafe path was not rejected: {bad!r}")
        except SystemExit:
            pass
    # Benign filename containing '..' inside a segment is accepted
    assert bs.validate_rel_path("src/foo..bar.py", files_dir) == (files_dir / "src/foo..bar.py").resolve()
    # Symlink inside files_dir is rejected
    outside = work_dir / "outside.txt"
    outside.write_text("secret\n", encoding="utf-8")
    sym = files_dir / "link.txt"
    sym.symlink_to(outside)
    try:
        bs.validate_rel_path("link.txt", files_dir)
        raise AssertionError("Symlink artifact path was not rejected")
    except SystemExit:
        pass

    # 3. CRLF normalization, fence collision, manifest integrity & deterministic roundtrip (in temp dir!)
    rt_dir = work_dir / "rt"
    rt_dir.mkdir()
    fence = "~" * 4
    sample_md = (
        "# Preamble\r\n\r\n"
        f"### 7.1 `AGENTS.md`\r\n\r\n{fence}markdown\r\nhello world\r\n{fence}\r\n\r\n"
        f"### 8.1 `scripts/verify/tool`\r\n\r\n{fence}python\r\n#!/usr/bin/env python3\r\nprint('ok')\r\n{fence}\r\n\r\n"
        f"### 8.2 `scripts/verify/_lib.py`\r\n\r\n{fence}python\r\nVAL = 1\r\n{fence}\r\n"
    )
    fake_smort = rt_dir / "smort.md"
    fake_smort.write_bytes(sample_md.encode("utf-8"))
    src_a = rt_dir / "src_a"
    mf = bs.extract_to_src(fake_smort, src_dir=src_a)
    assert mf["artifact_count"] == 3
    assert stat.S_IMODE((src_a / "files/scripts/verify/tool").stat().st_mode) == 0o755
    assert stat.S_IMODE((src_a / "files/scripts/verify/_lib.py").stat().st_mode) == 0o644

    compiled1, cnt1 = bs.compile_from_src(src_dir=src_a)
    assert cnt1 == 3 and "\r\n" not in compiled1
    assert compiled1 == sample_md.replace("\r\n", "\n")

    # Byte-for-byte check catches CRLF drift (raw bytes != compiled LF bytes)
    assert fake_smort.read_bytes() != compiled1.encode("utf-8")

    # Re-extract LF compiled output into src_b and recompile -> byte-identical determinism
    lf_smort = rt_dir / "smort_lf.md"
    bs.atomic_write(lf_smort, compiled1)
    src_b = rt_dir / "src_b"
    bs.extract_to_src(lf_smort, src_dir=src_b)
    compiled2, cnt2 = bs.compile_from_src(src_dir=src_b)
    assert cnt2 == 3 and compiled2 == compiled1

    # Fence collision inside source file rejected
    (src_b / "files/AGENTS.md").write_text(f"bad\n{fence}\nline\n", encoding="utf-8")
    try:
        bs.compile_from_src(src_dir=src_b)
        raise AssertionError("Fence collision was not rejected")
    except SystemExit as exc:
        assert fence in str(exc)

    # Restore clean AGENTS.md, then inject a rogue §7 block into preamble -> roundtrip check rejects it
    (src_b / "files/AGENTS.md").write_text("hello world\n", encoding="utf-8")
    (src_b / "preamble.md").write_text(
        f"# Pre\n\n### 7.99 `ROGUE.md`\n\n{fence}markdown\nrogue\n{fence}\n\n",
        encoding="utf-8",
    )
    try:
        bs.compile_from_src(src_dir=src_b)
        raise AssertionError("Rogue preamble block was not caught by roundtrip check")
    except SystemExit:
        pass

    # Path traversal inside smort.md rejected by extract_to_src before writing
    evil_md = rt_dir / "evil.md"
    evil_md.write_text(f"# Pre\n\n### 7.1 `../../pwn.txt`\n\n{fence}text\npwn\n{fence}\n", encoding="utf-8")
    try:
        bs.extract_to_src(evil_md, src_dir=rt_dir / "src_evil")
        raise AssertionError("Traversal in extract_to_src was not rejected")
    except SystemExit:
        pass
    assert not (rt_dir / "pwn.txt").exists()


def test_blood_spike_invariants() -> None:
    text = BLOOD_SPIKE.read_text(encoding="utf-8")
    # 1. Read-only effect surface: FileSystem + Clock only, no mutating/exec/net effects
    assert "effect FileSystem {" in text and "effect Clock {" in text
    for forbidden in ("fn write(", "fn unlink(", "fn exec(", "effect Process", "effect Net"):
        assert forbidden not in text, f"Mutating effect leaked into read-only blood spike: {forbidden}"
    # 2. Matches code-index v5 chunks_fts / chunks schema and error propagation
    assert "FROM chunks_fts" in text and "JOIN chunks c ON c.id = chunks_fts.rowid" in text
    assert "snippet(chunks_fts, 4," in text
    assert "-bm25(chunks_fts, 10.0, 5.0, 5.0, 3.0, 1.0)" in text
    assert ".map_err(|e| IndexError.SqlFailure(e.message()))?" in text
    # 3. Path safety & deterministic float sorting
    assert "fn is_safe_rel_path(" in text
    assert "total_cmp" in text and ".then_with(" in text
    # 4. Verify FixedClock test epoch arithmetic mathematically matches the asserted (0.49, 0.51) band
    m_rec = re.search(r"recorded_epoch:\s*(\d+)", text)
    m_clk = re.search(r'FixedClock\.utc\((\d+),\s*"(\d{4}-\d{2}-\d{2})"\)', text)
    assert m_rec and m_clk, "Missing recorded_epoch or FixedClock.utc in blood_spike.blood"
    rec_epoch = int(m_rec.group(1))
    now_epoch = int(m_clk.group(1))
    age_days = (now_epoch - rec_epoch) / 86400.0
    weight = math.pow(0.5, age_days / 14.0)
    assert 0.49 < weight < 0.51, f"blood_spike.blood test math broken: age_days={age_days:.6f}, weight={weight:.6f}"


# =============================================================================
# Pure-Python equivalent for apples-to-apples A/B benchmark
# =============================================================================

_WORD_DELIMS = set(' \t\r\n"\'`()[]{}<>,;')
_HEX_CHARS = set("0123456789abcdefABCDEF")
_PLACEHOLDERS = (
    "example", "placeholder", "dummy", "redacted", "changeme",
    "your_", "your-", "sample", "not_a_secret", "not-a-secret",
    "xxxx", "0000",
)


def py_strip_comments(text: str, ext: str) -> str:
    ext = ext.lower()
    slash_line = ext in {".c", ".h", ".cc", ".cpp", ".hpp", ".rs", ".go", ".java", ".kt", ".cs", ".js", ".ts", ".tsx", ".blood", ".zig", ".swift", ".php", ".tf", ".hcl"}
    slash_block = slash_line or ext == ".sql"
    nested_block = ext in {".rs", ".swift", ".blood", ".kt"}
    hash_line = ext in {".py", ".sh", ".rb", ".tf", ".hcl", ".php"}
    sql_dash = ext == ".sql"
    sql_quotes = ext == ".sql"
    py_triple = ext == ".py"
    rs_syntax = ext in {".rs", ".blood"}
    backtick_tpl = ext in {".js", ".ts", ".tsx"}
    c_strings = not sql_quotes

    out: list[str] = []
    i, n = 0, len(text)
    block_depth = 0
    str_delim = ""
    str_triple = False
    while i < n:
        ch = text[i]
        nxt = text[i + 1] if i + 1 < n else ""
        if block_depth > 0:
            if nested_block and ch == "/" and nxt == "*":
                block_depth += 1
                i += 2
            elif ch == "*" and nxt == "/":
                block_depth -= 1
                if block_depth == 0:
                    out.append(" ")
                i += 2
            else:
                if ch == "\n":
                    out.append("\n")
                i += 1
            continue
        if str_triple:
            if ch == "\\" and nxt:
                out.append(ch)
                out.append(nxt)
                i += 2
                continue
            if ch == str_delim and text[i : i + 3] == str_delim * 3:
                out.append(str_delim * 3)
                str_triple = False
                str_delim = ""
                i += 3
                continue
            out.append(ch)
            i += 1
            continue
        if str_delim:
            if sql_quotes:
                if ch == str_delim and nxt == str_delim:
                    out.append(ch)
                    out.append(nxt)
                    i += 2
                    continue
                out.append(ch)
                if ch == str_delim:
                    str_delim = ""
                i += 1
                continue
            if ch == "\\" and nxt:
                out.append(ch)
                out.append(nxt)
                i += 2
                continue
            out.append(ch)
            if ch == str_delim or (ch == "\n" and str_delim != "`"):
                str_delim = ""
            i += 1
            continue

        if slash_line and ch == "/" and nxt == "/":
            i += 2
            while i < n and text[i] != "\n":
                i += 1
            continue
        if slash_block and ch == "/" and nxt == "*":
            block_depth = 1
            i += 2
            continue
        if hash_line and ch == "#":
            i += 1
            while i < n and text[i] != "\n":
                i += 1
            continue
        if sql_dash and ch == "-" and nxt == "-":
            i += 2
            while i < n and text[i] != "\n":
                i += 1
            continue

        if py_triple and ch in ('"', "'") and text[i : i + 3] == ch * 3:
            out.append(ch * 3)
            str_delim = ch
            str_triple = True
            i += 3
            continue
        if sql_quotes and ch in ("'", '"'):
            out.append(ch)
            str_delim = ch
            i += 1
            continue
        if backtick_tpl and ch == "`":
            out.append(ch)
            str_delim = "`"
            i += 1
            continue
        if c_strings and ch == '"':
            out.append(ch)
            str_delim = '"'
            i += 1
            continue
        if c_strings and ch == "'":
            enter = True
            if rs_syntax:
                enter = (nxt == "\\") or (i + 2 < n and text[i + 2] == "'")
            out.append(ch)
            if enter:
                str_delim = "'"
            i += 1
            continue

        out.append(ch)
        i += 1
    return "".join(out)


def _py_shannon_entropy(s: str) -> float:
    freq: dict[str, int] = {}
    for ch in s:
        freq[ch] = freq.get(ch, 0) + 1
    inv_n = 1.0 / len(s)
    return -sum((c * inv_n) * math.log2(c * inv_n) for c in freq.values())


def _py_is_uuid(s: str) -> bool:
    if len(s) != 36:
        return False
    for idx, ch in enumerate(s):
        if idx in (8, 13, 18, 23):
            if ch != "-":
                return False
        elif ch not in _HEX_CHARS:
            return False
    return True


def _py_check_token(tok: str) -> bool:
    tok = tok.rstrip(".:").lstrip(":")
    if len(tok) < 20:
        return False
    hex_body = tok[2:] if tok.startswith(("0x", "0X")) else tok
    if hex_body and all(c in _HEX_CHARS for c in hex_body):
        return False
    if _py_is_uuid(tok):
        return False
    low = tok.lower()
    if any(p in low for p in _PLACEHOLDERS):
        return False
    classes = (
        any("a" <= c <= "z" for c in tok)
        + any("A" <= c <= "Z" for c in tok)
        + any("0" <= c <= "9" for c in tok)
        + any(not (("a" <= c <= "z") or ("A" <= c <= "Z") or ("0" <= c <= "9")) for c in tok)
    )
    if classes < 2:
        return False
    return _py_shannon_entropy(tok) >= 4.2


def _py_find_url_scheme_sep(w: str) -> int:
    if len(w) < 4 or not (("a" <= w[0] <= "z") or ("A" <= w[0] <= "Z")):
        return -1
    for idx in range(1, len(w) - 2):
        ch = w[idx]
        if ch == ":":
            return idx if w[idx + 1 : idx + 3] == "//" else -1
        if not (
            ("a" <= ch <= "z")
            or ("A" <= ch <= "Z")
            or ("0" <= ch <= "9")
            or ch in "+-."
        ):
            return -1
    return -1


def _py_scan_url_word(w: str, sep: int) -> int:
    auth_start = sep + 3
    auth_end = len(w)
    for stop in ("/", "?", "#"):
        pos = w.find(stop, auth_start)
        if pos != -1 and pos < auth_end:
            auth_end = pos
    at_pos = w.rfind("@", auth_start, auth_end)
    if at_pos == -1:
        return 0
    userinfo = w[auth_start:at_pos]
    if ":" not in userinfo:
        return 1 if _py_check_token(userinfo) else 0
    user, pwd = userinfo.split(":", 1)
    hits = 0
    if user and _py_check_token(user):
        hits += 1
    if pwd and _py_check_token(pwd):
        hits += 1
    return hits


def py_entropy_scan_text(text: str) -> int:
    hits = 0
    for line in text.split("\n"):
        n = len(line)
        i = 0
        while i < n:
            while i < n and (line[i] in _WORD_DELIMS or ord(line[i]) <= 32):
                i += 1
            start = i
            while i < n and not (line[i] in _WORD_DELIMS or ord(line[i]) <= 32):
                i += 1
            if i - start < 20:
                continue
            w = line[start:i]
            sep = _py_find_url_scheme_sep(w)
            if sep != -1:
                hits += _py_scan_url_word(w, sep)
                continue

            eq_pos = w.find("=")
            colon_pos = w.find(":")
            first_sep = -1
            if eq_pos != -1 and (colon_pos == -1 or eq_pos < colon_pos):
                first_sep = eq_pos
            elif colon_pos != -1:
                first_sep = colon_pos
            if first_sep > 0 and first_sep + 4 < len(w):
                rhs = w[first_sep + 1 :]
                rhs_sep = _py_find_url_scheme_sep(rhs)
                if rhs_sep != -1:
                    if _py_check_token(w[:first_sep]):
                        hits += 1
                    hits += _py_scan_url_word(rhs, rhs_sep)
                    continue

            # Split on ':' and non-trailing '=' in O(len)
            wlen = len(w)
            non_eq_end = wlen
            while non_eq_end > 0 and w[non_eq_end - 1] == "=":
                non_eq_end -= 1
            seg_start = 0
            for k in range(wlen + 1):
                split_here = (k == wlen) or (w[k] == ":") or (w[k] == "=" and k < non_eq_end)
                if split_here:
                    if k > seg_start and _py_check_token(w[seg_start:k]):
                        hits += 1
                    seg_start = k + 1
    return hits


def py_bench_scan(files: list[Path]) -> dict:
    total_bytes = 0
    total_lines = 0
    total_hits = 0
    xor_acc = bytearray(32)
    for fp in files:
        raw = fp.read_bytes()
        total_bytes += len(raw)
        digest = hashlib.sha256(raw).digest()
        for k in range(32):
            xor_acc[k] ^= digest[k]
        text = raw.decode("utf-8")
        stripped = py_strip_comments(text, fp.suffix)
        nl = stripped.count("\n")
        if raw and raw[-1] != 10:
            nl += 1
        total_lines += nl
        total_hits += py_entropy_scan_text(text)
    return {
        "files": len(files),
        "bytes": total_bytes,
        "lines": total_lines,
        "entropy_hits": total_hits,
        "digest_xor": xor_acc.hex(),
    }


def generate_synthetic_corpus(corpus_dir: Path, num_files: int = 200) -> list[Path]:
    """Create a realistic 200-file multi-language corpus (~1.5 MB total)."""
    exts = (".c", ".rs", ".py", ".ts", ".sql")
    files: list[Path] = []
    for idx in range(num_files):
        ext = exts[idx % len(exts)]
        fp = corpus_dir / f"mod_{idx:03d}{ext}"
        plant_secret = (idx % 10 == 0)
        secret_tok = f"k9M2pV7nQ4wR8zT1yU5bC3aD6fG{idx:03d}hJ"
        sha_hex = hashlib.sha1(f"commit-{idx}".encode()).hexdigest()

        lines: list[str] = []
        if ext == ".c":
            lines.append(f"/* Synthetic module {idx} header comment\n   auto-generated for benchmark */")
            lines.append('#include <stdint.h>')
            lines.append(f'static const char *COMMIT_{idx} = "{sha_hex}"; // git sha')
            lines.append(f'static const char *DOC_{idx} = "https://docs.smort.dev/modules/mod_{idx:03d}/overview";')
            if plant_secret:
                lines.append(f'static const char *TOKEN_{idx} = "{secret_tok}";')
            for j in range(55):
                lines.append(f"/* block {j} */ uint64_t fn_{idx}_{j}(uint64_t a, uint64_t b) {{ // inline")
                lines.append(f'    const char *tag = "example_placeholder_mod_{idx:03d}_item_{j:02d}";')
                lines.append(f"    return (a ^ b) + {j}u + (uint64_t)tag[0]; /* end */")
                lines.append("}")
        elif ext == ".rs":
            lines.append(f"/* outer /* nested {idx} */ still outer */")
            lines.append(f'pub const COMMIT_{idx}: &str = "{sha_hex}"; // sha1')
            if plant_secret:
                lines.append(f'pub const TOKEN_{idx}: &str = "{secret_tok}";')
            for j in range(55):
                lines.append(f"pub fn compute_{idx}_{j}<'a>(s: &'a str, v: u64) -> u64 {{ // lifetime")
                lines.append(f'    let url = "https://crates.io/crates/smort-mod-{idx:03d}/item-{j:02d}";')
                lines.append(f"    /* nested /* depth 2 */ done */ v.wrapping_add(s.len() as u64 + url.len() as u64)")
                lines.append("}")
        elif ext == ".py":
            lines.append(f'"""Module {idx}\n# docstring hash preserved\n""" # trailing')
            lines.append(f'COMMIT = "{sha_hex}"  # git sha')
            lines.append('UUID = "550e8400-e29b-41d4-a716-446655440000"')
            if plant_secret:
                lines.append(f'API_KEY = "{secret_tok}"')
            for j in range(55):
                lines.append(f"def step_{idx}_{j}(val: int) -> int:  # step {j}")
                lines.append(f'    msg = "dummy_k9M2pV7nQ4wR8zT1yU5bC3aD6f # not comment"')
                lines.append(f"    return (val * 31 + {j} + len(msg)) & 0xFFFF  # mask")
                lines.append("")
        elif ext == ".ts":
            lines.append(f"// TypeScript module {idx}\n/* multiline\n   header */")
            lines.append(f'export const COMMIT = "{sha_hex}";')
            if plant_secret:
                lines.append(f'export const SECRET = "{secret_tok}";')
            for j in range(55):
                lines.append(f"export function eval_{idx}_{j}(x: number): number {{ // fn {j}")
                lines.append(f'  const note = "redacted_k9M2pV7nQ4wR8zT1yU5bC3aD6 // keep";')
                lines.append(f"  return (x + {j} + note.length) | 0; /* done */")
                lines.append("}")
        else:  # .sql
            lines.append(f"-- SQL fixture {idx}\n/* schema block\n   comment */")
            if plant_secret:
                lines.append(f"-- planted token: {secret_tok}")
            for j in range(55):
                lines.append(f"SELECT 'it''s -- safe {idx}_{j}', '{sha_hex}' -- row {j}")
                lines.append(f"/* filter {j} */ FROM audit_events WHERE id = {idx * 100 + j};")
                lines.append(f"-- separator {j}")
                lines.append("")

        fp.write_text("\n".join(lines) + "\n", encoding="utf-8")
        files.append(fp)
    return files


def run_ab_benchmark(bin_path: Path, work_dir: Path, rounds: int = 5) -> dict:
    corpus_dir = work_dir / "corpus_200"
    corpus_dir.mkdir(parents=True, exist_ok=True)
    files = generate_synthetic_corpus(corpus_dir, num_files=200)
    cli_args = [str(bin_path), "bench-scan", *(str(p) for p in files)]

    # Warmup & strict parity verification between native C and pure Python
    res_c = subprocess.run(cli_args, capture_output=True, text=True, check=True)
    c_summary = json.loads(res_c.stdout)
    py_summary = py_bench_scan(files)
    assert c_summary == py_summary, (
        f"Parity mismatch between C bench-scan and Python equivalent!\n"
        f"  C:  {c_summary}\n"
        f"  Py: {py_summary}"
    )

    c_times_ms: list[float] = []
    py_times_ms: list[float] = []

    for r in range(rounds):
        def _run_c() -> float:
            t0 = time.perf_counter()
            out = subprocess.run(cli_args, capture_output=True, text=True, check=True)
            t1 = time.perf_counter()
            assert json.loads(out.stdout)["digest_xor"] == c_summary["digest_xor"]
            return (t1 - t0) * 1000.0

        def _run_py() -> float:
            t0 = time.perf_counter()
            out = py_bench_scan(files)
            t1 = time.perf_counter()
            assert out["digest_xor"] == py_summary["digest_xor"]
            return (t1 - t0) * 1000.0

        # Alternate A/B order each round to neutralize cache/thermal bias
        if r % 2 == 0:
            c_ms = _run_c()
            py_ms = _run_py()
        else:
            py_ms = _run_py()
            c_ms = _run_c()

        c_times_ms.append(c_ms)
        py_times_ms.append(py_ms)

    c_med = statistics.median(c_times_ms)
    py_med = statistics.median(py_times_ms)
    c_mean = statistics.mean(c_times_ms)
    py_mean = statistics.mean(py_times_ms)
    speedup_med = py_med / c_med
    speedup_mean = py_mean / c_mean

    assert speedup_med > 1.0, f"Expected native C to beat Python, got {speedup_med:.2f}x"
    return {
        "summary": c_summary,
        "c_times_ms": c_times_ms,
        "py_times_ms": py_times_ms,
        "c_median_ms": c_med,
        "py_median_ms": py_med,
        "c_mean_ms": c_mean,
        "py_mean_ms": py_mean,
        "speedup_median": speedup_med,
        "speedup_mean": speedup_mean,
    }


def test_literal_search(bin_path: Path, work_dir: Path) -> None:
    ls_dir = work_dir / "literal_search_cases"
    ls_dir.mkdir(exist_ok=True)

    file_a = ls_dir / "a_first.py"
    file_a.write_text(
        "\n".join([
            "line1 has alphaToken only",
            "line2 unrelated",
            "line3 unrelated",
            "line4 unrelated",
            "line5 has ALPHATOKEN and BetaToken together",
            "line6 alphatoken again",
            "line7 alphatoken again",
            "line8 alphatoken again",
        ]) + "\n",
        encoding="utf-8",
    )
    file_b = ls_dir / "b_second.py"
    file_b.write_text(
        "\n".join([
            "top unrelated",
            "second has alphatoken",
            "third unrelated",
            "fourth has BETATOKEN plus AlphaToken",
        ]) + "\n",
        encoding="utf-8",
    )
    bin_file = ls_dir / "binary.dat"
    bin_file.write_bytes(b"ALPHATOKEN\x00BETATOKEN\n")
    bin_edge = ls_dir / "binary_edge.dat"
    bin_edge.write_bytes((b"A" * 8191) + b"\x00ALPHATOKEN\n")
    huge_file = ls_dir / "huge.txt"
    huge_file.write_bytes(b"ALPHATOKEN BETATOKEN\n" + (b"x" * (8 * 1024 * 1024 + 64)))
    missing_file = ls_dir / "does_not_exist.py"

    # 1. Multi-term case-insensitive matching, case-insensitive term dedup, multi-term scoring & caps
    res = subprocess.run(
        [
            str(bin_path), "literal-search",
            "--max-hits", "3",
            "--max-per-file", "2",
            "--term", "AlphaToken",
            "--term", "betatoken",
            "--term", "ALPHATOKEN",
            "--",
            str(bin_file), str(bin_edge), str(huge_file), str(missing_file), str(file_a), str(file_b),
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    data = json.loads(res.stdout)
    hits = data["hits"]
    assert len(hits) == 3, f"Expected 3 hits, got {hits}"
    assert [(h["file"], h["line"], h["score"]) for h in hits] == [
        (str(file_a), 5, 2),
        (str(file_b), 4, 2),
        (str(file_a), 1, 1),
    ], f"Unexpected literal-search ranking: {hits}"

    # 2. --max-per-file 1 selects highest-scoring line per file (even if later in file!)
    res_mpf = subprocess.run(
        [
            str(bin_path), "literal-search",
            "--max-hits", "50",
            "--max-per-file", "1",
            "--term", "alphatoken",
            "--term", "betatoken",
            "--",
            str(file_a), str(file_b),
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    hits_mpf = json.loads(res_mpf.stdout)["hits"]
    assert [(h["file"], h["line"], h["score"]) for h in hits_mpf] == [
        (str(file_a), 5, 2),
        (str(file_b), 4, 2),
    ], f"Unexpected --max-per-file 1 hits: {hits_mpf}"

    # 3. Mandatory secret redaction in snippets (high-entropy, vendor prefix, DSN, assignment, 200-char boundary, JSON escaping)
    hi_sec = "k9M2pV7nQ4wR8zT1yU5bC3aD6fG0hJ2x"
    gh_tok = "ghp" + "_" + "111122223333444455556666777788889999"
    slack_hook = "https://hooks." + "slack.com/services/T12345678/B12345678/AbCdEfGhIjKlMnOpQrStUvWx"
    db_pw = "mQ7vR2xK9pN4wL8zT1yU5bC3aD6fG0hJ"
    assign_pw = "SuperSecretVal99"
    sec_file = ls_dir / "secrets_snip.py"
    sec_file.write_bytes(
        (
            f'AlphaToken API_KEY = "{hi_sec}"\n'
            f'AlphaToken GH = "{gh_tok}"\n'
            f'AlphaToken DSN = "postgres://svc:{db_pw}@db.internal:5432/prod"\n'
            f'AlphaToken HOOK = "{slack_hook}"\n'
            f'AlphaToken password = "{assign_pw}"\n'
            f'AlphaToken {"x" * 183} {hi_sec} tail\n'
            'AlphaToken "quoted\\" \\\\ path"\r\n'
        ).encode("utf-8")
    )
    r_sec = subprocess.run(
        [
            str(bin_path), "literal-search",
            "--max-hits", "20",
            "--max-per-file", "10",
            "--term", "alphatoken",
            "--",
            str(sec_file),
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    for leaked in (hi_sec, hi_sec[:12], gh_tok, slack_hook, db_pw, assign_pw):
        assert leaked not in r_sec.stdout and leaked not in r_sec.stderr, f"Secret leaked in literal-search: {leaked!r}\n{r_sec.stdout}"
    sec_hits = json.loads(r_sec.stdout)["hits"]
    assert len(sec_hits) == 7, f"Expected 7 hits in sec_file, got {sec_hits}"
    for idx_h in range(5):
        assert "[REDACTED]" in sec_hits[idx_h]["snippet"], f"Expected [REDACTED] on line {idx_h + 1}: {sec_hits[idx_h]}"
    for h in sec_hits:
        assert len(h["snippet"]) <= 200, f"Snippet exceeded 200 chars: {len(h['snippet'])}"
        assert "\n" not in h["snippet"] and "\r" not in h["snippet"], f"Raw newline in snippet: {h['snippet']!r}"
    assert '"quoted\\" \\\\ path"' in sec_hits[6]["snippet"], sec_hits[6]

    # 4. Usage errors return exit 2; 0 files after '--' returns empty hits cleanly
    r_empty = subprocess.run(
        [str(bin_path), "literal-search", "--term", "foo", "--"],
        capture_output=True,
        text=True,
        check=True,
    )
    assert json.loads(r_empty.stdout) == {"hits": []}
    for bad_args in (
        ["literal-search"],
        ["literal-search", "--", str(file_a)],
        ["literal-search", "--term", "foo", str(file_a)],
        ["literal-search", "--max-hits", "0", "--term", "foo", "--", str(file_a)],
        ["literal-search", "--max-per-file", "abc", "--term", "foo", "--", str(file_a)],
    ):
        r_bad = subprocess.run([str(bin_path), *bad_args], capture_output=True, text=True)
        assert r_bad.returncode == 2, f"Expected rc=2 for {bad_args}, got {r_bad.returncode}"


def test_entropy_scan_broad_mode(bin_path: Path, work_dir: Path) -> None:
    med_sec = "AbCdEfGh98765432AbCdEf"  # entropy ~3.91 in [3.8, 4.2)
    paren_sec = "Ab9(Cd8)Ef7(Gh6)Ij5(Kl4)Mn3"
    hi_sec = "k9Qm4xPz8vR2nL7wJ5tB1cF6hY3dN0sA"
    f = work_dir / "broad_entropy.txt"
    f.write_text(
        "\n".join([
            f'AUTH_TOKEN = "{med_sec}"',
            f'SECRET_KEY = "{paren_sec}"',
            f"api_key={hi_sec}",
            'FILE_DIGEST = "706f4a87a788d255243d7fd00997103c28fd8f690d088ef395087cc2950ada31"',
            'DOCS_URL = "https://api.service.internal/v2/AbCdEfGhIjKlMnOpQrStUvWxYz012345"',
            'SHORT_VAL = "ok123"',
        ]) + "\n",
        encoding="utf-8",
    )
    res = subprocess.run(
        [str(bin_path), "entropy-scan", "--min-entropy", "3.79", "--broad", str(f)],
        capture_output=True,
        text=True,
        check=True,
    )
    for sec in (med_sec, paren_sec, hi_sec):
        assert sec not in res.stdout and sec not in res.stderr, "Raw secret leaked in broad mode!"
    lines = [json.loads(ln)["line"] for ln in res.stdout.splitlines() if ln.strip()]
    assert lines == [1, 2, 3], f"Unexpected broad entropy lines: {lines}"


def test_ubsan_bounds_clean(work_dir: Path) -> str:
    """Compile smort_accel.c with -fsanitize=undefined,bounds -fno-sanitize-recover=all and exercise all subcommands."""
    cc = shutil.which("clang") or shutil.which("gcc")
    assert cc is not None, "No clang/gcc available for UBSan verification"
    need_lm = sys.platform.startswith("linux")
    extra_libs = ["-lm"] if need_lm else []
    ub_bin = work_dir / "smort-accel-ubsan"

    built_std = ""
    last_err = ""
    for std in ("c23", "c17"):
        cmd = [
            cc, f"-std={std}", "-O1", "-g", "-Wall", "-Wextra", "-Werror",
            "-fsanitize=undefined,bounds", "-fno-sanitize-recover=all",
            str(SRC_C), "-o", str(ub_bin), *extra_libs,
        ]
        res = subprocess.run(cmd, capture_output=True, text=True)
        if res.returncode == 0:
            assert res.stderr.strip() == "", f"UBSan build warnings:\n{res.stderr}"
            built_std = std
            break
        last_err = res.stderr
    assert built_std, f"UBSan build failed:\n{last_err}"

    ub_dir = work_dir / "ubsan_corpus"
    ub_dir.mkdir(exist_ok=True)
    empty_f = ub_dir / "empty.c"
    empty_f.write_bytes(b"")
    utf8_f = ub_dir / "utf8_long.py"
    hi_sec = "k9M2pV7nQ4wR8zT1yU5bC3aD6fG0hJ2x"
    utf8_f.write_text(
        f'needle {"é" * 120} {hi_sec}\n'
        f'needle {"a" * 195} {hi_sec}\n'
        "/* unclosed comment\n",
        encoding="utf-8",
    )
    bin_f = ub_dir / "bin.dat"
    bin_f.write_bytes(b"needle\x00binary\n")
    bad_utf8_f = ub_dir / "bad_utf8.ts"
    bad_utf8_f.write_bytes(b'const rx = /a//b/;\nconst s = "caf\xc3\xa9\xff\xfe\xe0\xa0\xed\xa0\x80"; // drop\n')
    rs_ub = ub_dir / "nested.rs"
    rs_ub.write_text("/* a /* b */ c */\nlet ch = '🦀'; let raw = r##\"/* keep */\"##; // drop\n", encoding="utf-8")
    cs_ub = ub_dir / "verb.cs"
    cs_ub.write_text('var a = @"x ""// y""\nz"; var b = """\n// raw\n"""; // drop\n', encoding="utf-8")
    swift_ub = ub_dir / "ext.swift"
    swift_ub.write_text('/* outer /* inner */ */ let s = #"// keep"#; let m = ##"""\n// multi\n"""## // drop\n', encoding="utf-8")
    zig_ub = ub_dir / "multi.zig"
    zig_ub.write_text('const s = \\\\hello // keep\n// drop\n', encoding="utf-8")
    rb_ub = ub_dir / "pod.rb"
    rb_ub.write_text("=begin\nhidden\n=end\nx = 1 # drop\n", encoding="utf-8")

    for argv, stdin_b in (
        (["version"], None),
        (["sha256", str(empty_f), str(utf8_f)], None),
        (["strip-comments", ".rs"], "let x = '🦀'; /* /* nested */ */ // drop\n".encode("utf-8")),
        (["entropy-scan", str(empty_f), str(utf8_f)], None),
        (["entropy-scan", "--min-entropy", "3.79", "--broad", str(empty_f), str(utf8_f)], None),
        (["bench-scan", str(empty_f), str(utf8_f)], None),
        (["literal-search", "--max-hits", "10", "--max-per-file", "3", "--term", "NEEDLE", "--", str(empty_f), str(bin_f), str(utf8_f), str(ub_dir / "missing.py")], None),
        (["batch-strip", "--max-bytes", "128", "--", str(empty_f), str(bin_f), str(utf8_f), str(bad_utf8_f), str(rs_ub), str(ub_dir / "missing.rs"), str(ub_dir)], None),
        (["batch-strip", "--both", "--", str(empty_f), str(bin_f), str(bad_utf8_f), str(rs_ub), str(cs_ub), str(swift_ub), str(zig_ub), str(rb_ub), str(ub_dir / "missing.rs")], None),
    ):
        r = subprocess.run([str(ub_bin), *argv], input=stdin_b, capture_output=True)
        assert r.returncode == 0, f"UBSan run failed for {argv} (rc={r.returncode}):\n{r.stderr.decode('utf-8', errors='replace')}"
        err_txt = r.stderr.decode("utf-8", errors="replace")
        assert "runtime error" not in err_txt.lower() and "sanitizer" not in err_txt.lower(), (
            f"UBSan diagnostic triggered on {argv}:\n{err_txt}"
        )
    return f"{Path(cc).name} -std={built_std} -fsanitize=undefined,bounds"


def _init_temp_git_repo(repo: Path) -> None:
    subprocess.run(["git", "init", "-q", "-b", "main"], cwd=repo, check=True)
    subprocess.run(["git", "config", "user.email", "test@example.com"], cwd=repo, check=True)
    subprocess.run(["git", "config", "user.name", "Test User"], cwd=repo, check=True)
    subprocess.run(["git", "config", "commit.gpgsign", "false"], cwd=repo, check=True)


def _install_accel_logging_wrapper(dest_path: Path, real_bin: Path, log_path: Path) -> None:
    dest_path.parent.mkdir(parents=True, exist_ok=True)
    dest_path.write_text(
        "#!/usr/bin/env python3\n"
        "import json, os, sys\n"
        f"with open({str(log_path)!r}, 'a', encoding='utf-8') as fh:\n"
        "    fh.write(json.dumps(sys.argv[1:]) + '\\n')\n"
        f"os.execv({str(real_bin)!r}, [{str(real_bin)!r}] + sys.argv[1:])\n",
        encoding="utf-8",
    )
    dest_path.chmod(0o755)


def test_code_index_accel_e2e(bin_path: Path, work_dir: Path) -> None:
    verify_src = ROOT / "src" / "files" / "scripts" / "verify"
    repo = work_dir / "ci_accel_repo"
    repo.mkdir()
    _init_temp_git_repo(repo)
    vdir = repo / "scripts" / "verify"
    vdir.mkdir(parents=True, exist_ok=True)
    for fn in ("_smort_lib.py", "_smort_deps.py", "_smort_truth.py", "_smort_graph.py", "_smort_viz.py", "code-index"):
        shutil.copy2(verify_src / fn, vdir / fn)
    (vdir / "code-index").chmod(0o755)

    log_path = work_dir / "ci_accel_calls.jsonl"
    wrapper = repo / "verify" / "logs" / "smort-accel"
    _install_accel_logging_wrapper(wrapper, bin_path, log_path)

    gh_tok = "ghp" + "_" + "111122223333444455556666777788889999"
    hi_sec = "k9M2pV7nQ4wR8zT1yU5bC3aD6fG0hJ2x"
    env_sec = "mQ7vR2xK9pN4wL8zT1yU5bC3aD6fG0hJ"
    outside_f = work_dir / "outside_secret.py"
    outside_f.write_text('OUTSIDE = "xyzzymidtoken77441 prequuxneedlesuf"\n', encoding="utf-8")

    (repo / ".gitignore").write_text("verify/logs/\nverify/code-index*\n.env\n", encoding="utf-8")
    (repo / "src").mkdir()
    (repo / "src" / "canary.py").write_text(
        "def canary_fn():\n"
        f'    token = "xyzzymidtoken77441 {gh_tok}"\n'
        f'    api_key = "{hi_sec}"\n'
        "    return token, api_key\n",
        encoding="utf-8",
    )
    (repo / "src" / "multi.py").write_text(
        "def multi_fn():\n"
        '    return "xyzzymidtoken77441 with prequuxneedlesuf"\n',
        encoding="utf-8",
    )
    (repo / ".env").write_text(
        f'MIDTOKEN_KEY="xyzzymidtoken77441 prequuxneedlesuf {env_sec}"\n',
        encoding="utf-8",
    )
    (repo / "src" / "escape_link.py").symlink_to(outside_f)

    subprocess.run(["git", "add", ".gitignore", "scripts", "src/canary.py", "src/multi.py"], cwd=repo, check=True)
    subprocess.run(["git", "commit", "-q", "-m", "feat: seed accel code-index test"], cwd=repo, check=True)

    env = os.environ.copy()
    env["PYTHONDONTWRITEBYTECODE"] = "1"

    r_build = subprocess.run(
        [sys.executable, "-B", "scripts/verify/code-index", "build", "--quiet"],
        cwd=repo, env=env, capture_output=True, text=True,
    )
    assert r_build.returncode == 0, f"code-index build failed:\n{r_build.stdout}\n{r_build.stderr}"

    for query in ("midtoken", "midtoken quuxneedle"):
        if log_path.exists():
            log_path.unlink()
        r_ftlc = subprocess.run(
            [sys.executable, "-B", "scripts/verify/code-index", "search", query, "--accel", "ftlc", "--json"],
            cwd=repo, env=env, capture_output=True, text=True,
        )
        r_off = subprocess.run(
            [sys.executable, "-B", "scripts/verify/code-index", "search", query, "--accel", "off", "--json"],
            cwd=repo, env=env, capture_output=True, text=True,
        )
        assert r_ftlc.returncode == 0, f"--accel ftlc failed for {query!r}:\n{r_ftlc.stdout}\n{r_ftlc.stderr}"
        assert r_off.returncode == 0, f"--accel off failed for {query!r}:\n{r_off.stdout}\n{r_off.stderr}"

        j_ftlc = json.loads(r_ftlc.stdout)
        j_off = json.loads(r_off.stdout)
        key_fields = lambda rows: [(r["rank"], r["file"], r["score"], r["kind"], r["title"], r["source"]) for r in rows]
        assert key_fields(j_ftlc["results"]) == key_fields(j_off["results"]), (
            f"Parity mismatch for query {query!r}:\n  ftlc={j_ftlc['results']}\n  off={j_off['results']}"
        )
        for rf, ro in zip(j_ftlc["results"], j_off["results"]):
            assert rf["start_line"] <= rf["end_line"] and ro["start_line"] <= ro["end_line"]
            assert "xyzzymidtoken77441" in rf["snippet"] and "xyzzymidtoken77441" in ro["snippet"]
            if query == "midtoken quuxneedle" and rf["file"] == "src/multi.py":
                assert "prequuxneedlesuf" in rf["snippet"] and "prequuxneedlesuf" in ro["snippet"]
        # Verify smort-accel literal-search was genuinely invoked without .env or symlinks
        assert log_path.is_file(), f"smort-accel was NOT invoked for query {query!r}"
        calls = [json.loads(ln) for ln in log_path.read_text(encoding="utf-8").splitlines() if ln.strip()]
        assert any(c and c[0] == "literal-search" for c in calls), f"No literal-search call recorded: {calls}"
        for call in calls:
            assert ".env" not in call and "src/escape_link.py" not in call, f"Forbidden path passed to smort-accel: {call}"

        # Verify zero secret leakage & secret-path exclusion
        for sec in (gh_tok, hi_sec, env_sec):
            assert sec not in r_ftlc.stdout and sec not in r_ftlc.stderr, f"Secret leaked in code-index: {sec!r}"
        files_returned = [r["file"] for r in j_ftlc["results"]]
        assert ".env" not in files_returned and "src/escape_link.py" not in files_returned, files_returned
        if query == "midtoken":
            assert "[redacted]" in r_ftlc.stdout, f"Expected [redacted] in canary snippet:\n{r_ftlc.stdout}"

    # Verify fail-safe fallback when smort-accel simulates an older binary without literal-search (rc=2) or invalid JSON
    for stub_body in (
        "#!/usr/bin/env python3\nimport sys\nsys.exit(2)\n",
        "#!/usr/bin/env python3\nprint('not-json')\n",
    ):
        wrapper.write_text(stub_body, encoding="utf-8")
        wrapper.chmod(0o755)
        r_fb = subprocess.run(
            [sys.executable, "-B", "scripts/verify/code-index", "search", "midtoken", "--accel", "ftlc", "--json"],
            cwd=repo, env=env, capture_output=True, text=True,
        )
        assert r_fb.returncode == 0 and any(r["file"] == "src/canary.py" for r in json.loads(r_fb.stdout)["results"]), (
            f"code-index fail-safe fallback failed:\n{r_fb.stdout}\n{r_fb.stderr}"
        )


def test_fake_work_scan_accel_e2e(bin_path: Path, work_dir: Path) -> None:
    verify_src = ROOT / "src" / "files" / "scripts" / "verify"
    repo = work_dir / "fws_accel_repo"
    repo.mkdir()
    _init_temp_git_repo(repo)
    vdir = repo / "scripts" / "verify"
    vdir.mkdir(parents=True, exist_ok=True)
    for fn in ("_smort_lib.py", "fake-work-scan"):
        shutil.copy2(verify_src / fn, vdir / fn)
    (vdir / "fake-work-scan").chmod(0o755)
    (repo / ".gitignore").write_text("verify/logs/\n.env\n", encoding="utf-8")
    subprocess.run(["git", "add", "-A"], cwd=repo, check=True)
    subprocess.run(["git", "commit", "-q", "-m", "chore: base"], cwd=repo, check=True)

    log_path = work_dir / "fws_accel_calls.jsonl"
    wrapper = repo / "verify" / "logs" / "smort-accel"
    _install_accel_logging_wrapper(wrapper, bin_path, log_path)

    env = os.environ.copy()
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env.pop("SMORT_ACCEL", None)

    def _run_fws(*extra: str, extra_env: dict[str, str] | None = None) -> subprocess.CompletedProcess[str]:
        e = env.copy()
        if extra_env:
            e.update(extra_env)
        return subprocess.run(
            [sys.executable, "-B", "scripts/verify/fake-work-scan", "--base", "main", *extra],
            cwd=repo, env=e, capture_output=True, text=True,
        )

    # 1. Clean branch parity (placeholders, 64-hex SHA256, URLs -> 0 findings in both modes)
    subprocess.run(["git", "checkout", "-q", "-b", "smort/fws-clean", "main"], cwd=repo, check=True)
    (repo / "src").mkdir(exist_ok=True)
    (repo / "src" / "clean.py").write_text(
        'API_KEY = "example_placeholder_value_not_real"\n'
        'SIGNING_KEY = "706f4a87a788d255243d7fd00997103c28fd8f690d088ef395087cc2950ada31"\n'
        'AUTH_TOKEN = "https://api.service.internal/v2/AbCdEfGhIjKlMnOpQrStUvWxYz012345"\n',
        encoding="utf-8",
    )
    subprocess.run(["git", "add", "-A"], cwd=repo, check=True)
    subprocess.run(["git", "commit", "-q", "-m", "feat: clean assignments"], cwd=repo, check=True)
    r_cl_ftlc = _run_fws("--accel", "ftlc")
    r_cl_off = _run_fws("--accel", "off")
    assert r_cl_ftlc.returncode == 0 and r_cl_off.returncode == 0, (r_cl_ftlc.stdout, r_cl_off.stdout)
    assert r_cl_ftlc.stdout == r_cl_off.stdout

    # 2. Dirty branch parity across high-entropy (>=4.2), medium-entropy (3.8..4.2), parens, vendor prefix, and placeholders
    subprocess.run(["git", "checkout", "-q", "-b", "smort/fws-dirty", "main"], cwd=repo, check=True)
    (repo / "src").mkdir(exist_ok=True)
    gh_tok = "ghp" + "_" + "A1b2C3d4E5f6" * 3
    (repo / "src" / "secrets.py").write_text(
        f'GH = "{gh_tok}"\n'
        'API_SECRET = "k9Qm4xPz8vR2nL7wJ5tB1cF6hY3dN0sA"\n'
        'AUTH_TOKEN = "AbCdEfGh98765432AbCdEf"\n'
        'SECRET_KEY = "Ab9(Cd8)Ef7(Gh6)Ij5(Kl4)Mn3"\n'
        'PASSWD = "dummy_k9Qm4xPz8vR2nL7wJ5tB1cF6hY3dN0"\n'
        'SIGNING_KEY = "706f4a87a788d255243d7fd00997103c28fd8f690d088ef395087cc2950ada31"\n',
        encoding="utf-8",
    )
    subprocess.run(["git", "add", "-A"], cwd=repo, check=True)
    subprocess.run(["git", "commit", "-q", "-m", "feat: dirty secret edge cases"], cwd=repo, check=True)

    if log_path.exists():
        log_path.unlink()
    r_ftlc = _run_fws("--accel", "ftlc", "--no-history")
    r_off = _run_fws("--accel", "off", "--no-history")
    assert r_ftlc.returncode == 1 and r_off.returncode == 1, (r_ftlc.returncode, r_off.returncode)
    assert r_ftlc.stdout == r_off.stdout, f"fake-work-scan parity mismatch!\nFTLC:\n{r_ftlc.stdout}\nOFF:\n{r_off.stdout}"
    for expected_ln in ("src/secrets.py:1:", "src/secrets.py:2:", "src/secrets.py:3:", "src/secrets.py:4:"):
        assert expected_ln in r_ftlc.stdout, f"Missing expected hit {expected_ln}:\n{r_ftlc.stdout}"
    assert "src/secrets.py:5:" not in r_ftlc.stdout and "src/secrets.py:6:" not in r_ftlc.stdout, r_ftlc.stdout

    # Confirm smort-accel entropy-scan was genuinely invoked
    assert log_path.is_file(), "smort-accel was NOT invoked by fake-work-scan --accel ftlc"
    calls = [json.loads(ln) for ln in log_path.read_text(encoding="utf-8").splitlines() if ln.strip()]
    assert any(c and c[0] == "entropy-scan" for c in calls), f"No entropy-scan call recorded: {calls}"

    # 3. Fail-safe fallback when smort-accel exits non-zero (older binary) or is absent (zero extra subprocesses)
    wrapper.write_text("#!/usr/bin/env python3\nimport sys\nsys.exit(2)\n", encoding="utf-8")
    wrapper.chmod(0o755)
    r_fb = _run_fws("--accel", "ftlc", "--no-history")
    assert r_fb.returncode == 1 and r_fb.stdout == r_off.stdout, f"Fail-safe fallback mismatch:\n{r_fb.stdout}"

    # Verify SMORT_ACCEL=off honors environment default and absent binary spawns zero smort-accel subprocesses
    wrapper.unlink()
    r_env_off = _run_fws("--no-history", extra_env={"SMORT_ACCEL": "off"})
    assert r_env_off.returncode == 1 and r_env_off.stdout == r_off.stdout
    probe_no_sub = (
        "import importlib.machinery, importlib.util, io, json, os, subprocess, sys\n"
        "from contextlib import redirect_stdout\n"
        "sys.path.insert(0, 'scripts/verify')\n"
        "orig_run = subprocess.run\n"
        "cmds = []\n"
        "def w(cmd, *a, **kw):\n"
        "    cmds.append(list(cmd) if isinstance(cmd, (list, tuple)) else [str(cmd)])\n"
        "    return orig_run(cmd, *a, **kw)\n"
        "subprocess.run = w\n"
        "ld = importlib.machinery.SourceFileLoader('fws_p', 'scripts/verify/fake-work-scan')\n"
        "m = importlib.util.module_from_spec(importlib.util.spec_from_loader('fws_p', ld))\n"
        "ld.exec_module(m)\n"
        "sys.argv = ['fake-work-scan', '--base', 'main', '--no-history']\n"
        "buf = io.StringIO()\n"
        "rc = 0\n"
        "try:\n"
        "    with redirect_stdout(buf):\n"
        "        m.main()\n"
        "except SystemExit as exc:\n"
        "    rc = int(exc.code or 0)\n"
        "non_git = [c for c in cmds if not c or c[0] != 'git']\n"
        "print(json.dumps({'rc': rc, 'non_git': non_git}))\n"
    )
    r_probe = subprocess.run([sys.executable, "-B", "-c", probe_no_sub], cwd=repo, env=env, capture_output=True, text=True)
    assert r_probe.returncode == 0, f"Zero-subprocess probe failed:\n{r_probe.stderr}"
    p_info = json.loads(r_probe.stdout.strip())
    assert p_info == {"rc": 1, "non_git": []}, f"Unexpected subprocesses when smort-accel absent: {p_info}"


def test_batch_strip(bin_path: Path, work_dir: Path) -> None:
    bs_dir = work_dir / "batch_strip_cases"
    bs_dir.mkdir(exist_ok=True)

    # Multi-language text files (including UTF-8, nested comments, control chars, no trailing newline, empty)
    samples: list[tuple[str, bytes]] = [
        ("empty.rs", b""),
        ("no_nl.c", b"int x = 1;\n// trailing comment without newline"),
        ("ctrl.ts", b'const s = "tab:\tquote:\\"bs:\\\\bell:\x07";\r\n// drop\r\nexport const ok = 1;\r\n'),
        (
            "mod.rs",
            (
                "/* outer /* nested */ still outer */\n"
                "pub fn greet<'a>(s: &'a str) -> char {\n"
                '    let raw = r##"/* keep raw */ // keep"##; // strip\n'
                '    let ml = "line1\n    /* keep multiline */\n    "; // strip2\n'
                "    let c = '🦀';\n"
                "    c\n"
                "}\n"
            ).encode("utf-8"),
        ),
        (
            "svc.blood",
            (
                "/* outer /* inner */ doc */\n"
                'import "./util.blood"; // strip\n'
                "pub effect Clock { fn now() -> u64; }\n"
                'pub fn serve() -> u64 { let r = r#"/* keep */"#; 42 }\n'
            ).encode("utf-8"),
        ),
        (
            "app.tsx",
            (
                "/* block\nimport { ghost } from './ghost';\n*/\n"
                'const msg = `hi ${a + /*c*/ b + fmt("café`x", { k: 1 })}`;\n'
                "const rx = /foo\\/bar/gi; // drop\n"
                "export default /^https?:\\/\\//; // drop2\n"
                "export function View() { return <div>{msg}</div>; }\n"
            ).encode("utf-8"),
        ),
        (
            "main.go",
            (
                "package main\n"
                "const raw = `// keep\n/* keep */`; // drop\n"
                'import "fmt" /* inline */\n'
                'func Run() { fmt.Println("ok") }\n'
            ).encode("utf-8"),
        ),
        (
            "engine.cpp",
            (
                '#include "engine.h" // drop\n'
                'const char* r = R"tag(// keep\n/* keep */)tag";\n'
                "long n = 1'000'000 + 0xFF'FF; // digit sep\n"
                "int step(int x) { return x + (int)n; }\n"
            ).encode("utf-8"),
        ),
        (
            "store.swift",
            (
                "/* outer /* nested */ done */\n"
                'let s = #"// keep"# // drop\n'
                'actor Store { func save() -> String { return "ok" } }\n'
            ).encode("utf-8"),
        ),
        (
            "svc.cs",
            (
                'var v = @"verbatim ""// keep""\nline2"; // drop\n'
                'var raw = """\n// raw\n""";\n'
                "public class Svc { public int Go() => 1; }\n"
            ).encode("utf-8"),
        ),
        (
            "util.zig",
            (
                "// header\n"
                'const u = @import("./dep.zig"); // drop\n'
                "const m = \\\\hello // keep\n"
                "pub fn compute(x: i32) i32 { return x + 1; }\n"
            ).encode("utf-8"),
        ),
        (
            "query.sql",
            (
                "-- header\n"
                "SELECT 'it''s -- keep' /* mid\nblock */ FROM bookings; -- tail\n"
                "CREATE TABLE users (id INT);\n"
            ).encode("utf-8"),
        ),
        (
            "worker.rb",
            (
                "=begin\nhidden\n=end_not\nstill\n=end\n"
                'require_relative "helper" # drop\n'
                'def run; "hello # keep"; end\n'
            ).encode("utf-8"),
        ),
        (
            "guard.php",
            (
                "<?php\n// slash\n# hash\n#[Route('/api')]\n"
                "/* blk */ class Api { public function run() { return '// keep'; } }\n"
            ).encode("utf-8"),
        ),
        (
            "deploy.sh",
            (
                "#!/usr/bin/env bash\n"
                "source ./lib.sh\n"
                'echo $# ${#items[@]} "ok # keep" # drop\n'
            ).encode("utf-8"),
        ),
        (
            "bad_utf8.ts",
            b'const s = "caf\xc3\xa9\xff\xfe\xe0\xa0\xed\xa0\x80\x80"; // drop \xff\nexport function ok() { return 1; }\n',
        ),
    ]

    valid_paths: list[Path] = []
    raw_by_path: dict[str, bytes] = {}
    for name, payload in samples:
        fp = bs_dir / name
        fp.write_bytes(payload)
        valid_paths.append(fp)
        raw_by_path[str(fp)] = payload

    # Exact max-bytes boundary (2048 passes; 2049 is skipped as oversized)
    exact_p = bs_dir / "exact_2048.c"
    exact_payload = b"int ok = 1;\n" + b"a" * (2048 - 13) + b"\n"
    assert len(exact_payload) == 2048
    exact_p.write_bytes(exact_payload)
    valid_paths.append(exact_p)
    raw_by_path[str(exact_p)] = exact_payload

    oversized_p = bs_dir / "over_2049.c"
    oversized_p.write_bytes(b"int x = 1;\n" + b"b" * (2049 - 11))

    # Binary files: NUL at start AND NUL past 8192 bytes (when under max-bytes)
    bin_early = bs_dir / "bin_early.rs"
    bin_early.write_bytes(b"fn main() {\x00}\n")
    bin_late = bs_dir / "bin_late.rs"
    bin_late.write_bytes((b"a" * 9000) + b"\x00fn tail() {}\n")

    missing_p = bs_dir / "does_not_exist.rs"

    # 1. Default batch-strip with --max-bytes 2048 -- <files...>
    all_args = [
        *(str(p) for p in valid_paths),
        str(oversized_p),
        str(bin_early),
        str(missing_p),
        str(bs_dir),
    ]
    res = subprocess.run(
        [str(bin_path), "batch-strip", "--max-bytes", "2048", "--", *all_args],
        capture_output=True,
        text=True,
        check=True,
    )
    lines = res.stdout.splitlines()
    assert len(lines) == len(all_args), f"Expected {len(all_args)} NDJSON lines, got {len(lines)}"
    recs = [json.loads(ln) for ln in lines]
    by_file = {r["file"]: r for r in recs}

    ok_keys = {"file", "ok", "skipped", "bytes", "lines", "sha256", "code"}
    skip_keys = {"file", "ok", "skipped", "reason", "bytes", "lines", "sha256", "code"}

    for fp in valid_paths:
        rec = by_file[str(fp)]
        raw = raw_by_path[str(fp)]
        assert set(rec.keys()) == ok_keys, f"Unexpected keys for {fp.name}: {rec.keys()}"
        assert rec["ok"] is True and rec["skipped"] is False, rec
        assert rec["bytes"] == len(raw), f"bytes mismatch for {fp.name}: {rec['bytes']} != {len(raw)}"
        exp_lines = raw.count(b"\n") + (1 if raw and raw[-1] != 10 else 0)
        assert rec["lines"] == exp_lines, f"lines mismatch for {fp.name}: {rec['lines']} != {exp_lines}"
        exp_sha = hashlib.sha256(raw).hexdigest()
        assert rec["sha256"] == exp_sha, f"sha256 mismatch for {fp.name}: {rec['sha256']} != {exp_sha}"
        assert rec["code"].count("\n") == raw.count(b"\n"), f"newline count drift on {fp.name}"
        if fp.name != "bad_utf8.ts":
            single_out = run_strip(bin_path, fp.suffix, raw.decode("utf-8"))
            assert rec["code"] == single_out, f"batch-strip vs strip-comments mismatch on {fp.name}"
        else:
            assert "\ufffd" in rec["code"] and "drop" not in rec["code"] and "export function ok()" in rec["code"], rec

    # Check skip reasons for oversized, binary, missing, and directory
    for sp, exp_reason in (
        (oversized_p, "oversized"),
        (bin_early, "binary"),
        (missing_p, "io_error"),
        (bs_dir, "io_error"),
    ):
        rec = by_file[str(sp)]
        assert set(rec.keys()) == skip_keys, f"Unexpected skip keys for {sp.name}: {rec.keys()}"
        assert rec["ok"] is False and rec["skipped"] is True and rec["reason"] == exp_reason, rec
        assert rec["bytes"] == 0 and rec["lines"] == 0 and rec["sha256"] == "" and rec["code"] == "", rec

    # Late NUL byte (>8192 bytes) under default 2 MiB max_bytes is also detected as binary
    r_late = subprocess.run(
        [str(bin_path), "batch-strip", str(bin_late), str(valid_paths[3])],
        capture_output=True,
        text=True,
        check=True,
    )
    late_recs = [json.loads(ln) for ln in r_late.stdout.splitlines()]
    assert len(late_recs) == 2
    assert late_recs[0]["ok"] is False and late_recs[0]["reason"] == "binary", late_recs[0]
    assert late_recs[1]["ok"] is True and late_recs[1]["sha256"] == hashlib.sha256(raw_by_path[str(valid_paths[3])]).hexdigest()

    # 2. Verify batch-strip --both exact parity against code-index::strip_comments_both across all languages
    ci_path = ROOT / "src" / "files" / "scripts" / "verify" / "code-index"
    if str(ci_path.parent) not in sys.path:
        sys.path.insert(0, str(ci_path.parent))
    ld = importlib.machinery.SourceFileLoader("_ci_bs_parity", str(ci_path))
    ci_mod = importlib.util.module_from_spec(importlib.util.spec_from_loader("_ci_bs_parity", ld))
    ld.exec_module(ci_mod)

    r_both = subprocess.run(
        [str(bin_path), "batch-strip", "--both", "--", *(str(p) for p in valid_paths)],
        capture_output=True,
        text=True,
        check=True,
    )
    both_recs = [json.loads(ln) for ln in r_both.stdout.splitlines()]
    assert len(both_recs) == len(valid_paths)
    for rec, fp in zip(both_recs, valid_paths):
        raw = raw_by_path[str(fp)]
        txt = raw.decode("utf-8", errors="replace")
        py_clean, py_blank = ci_mod.strip_comments_both(txt, fp.suffix.lower())
        c_clean = rec["code"].splitlines()
        c_blank = rec["blank"].splitlines()
        assert c_clean == py_clean, f"batch-strip --both clean mismatch on {fp.name}:\nC:  {c_clean}\nPy: {py_clean}"
        assert c_blank == py_blank, f"batch-strip --both blank mismatch on {fp.name}:\nC:  {c_blank}\nPy: {py_blank}"

    # 3. Empty file list after '--' exits 0 with 0 lines; invalid CLI args exit 2
    r_empty = subprocess.run([str(bin_path), "batch-strip", "--"], capture_output=True, text=True, check=True)
    assert r_empty.stdout == ""
    for bad_args in (
        ["batch-strip"],
        ["batch-strip", "--max-bytes"],
        ["batch-strip", "--max-bytes", "0", "--", str(valid_paths[0])],
        ["batch-strip", "--max-bytes", "abc", "--", str(valid_paths[0])],
        ["batch-strip", "--bogus-flag", "--", str(valid_paths[0])],
    ):
        r_bad = subprocess.run([str(bin_path), *bad_args], capture_output=True, text=True)
        assert r_bad.returncode == 2, f"Expected rc=2 for {bad_args}, got {r_bad.returncode}"


def test_code_index_build_accel_e2e(bin_path: Path, work_dir: Path) -> None:
    verify_src = ROOT / "src" / "files" / "scripts" / "verify"
    repo = work_dir / "ci_build_accel_repo"
    repo.mkdir()
    _init_temp_git_repo(repo)
    vdir = repo / "scripts" / "verify"
    vdir.mkdir(parents=True, exist_ok=True)
    for fn in ("_smort_lib.py", "_smort_deps.py", "_smort_truth.py", "_smort_graph.py", "_smort_viz.py", "code-index"):
        shutil.copy2(verify_src / fn, vdir / fn)
    (vdir / "code-index").chmod(0o755)

    log_path = work_dir / "ci_build_accel_calls.jsonl"
    wrapper = repo / "verify" / "logs" / "smort-accel"
    _install_accel_logging_wrapper(wrapper, bin_path, log_path)

    (repo / ".gitignore").write_text("verify/logs/\nverify/code-index*\n.env\n", encoding="utf-8")
    for sub in ("src/rs", "src/ts", "src/go", "src/c", "src/blood", "src/py"):
        (repo / sub).mkdir(parents=True, exist_ok=True)

    # Seed >= 8 non-Python files across .rs, .ts, .go, .c/.cpp, .blood PLUS .py (stays on ast)
    (repo / "src/rs/hash.rs").write_text(
        "/* outer /* nested */ doc */\n"
        "pub fn rs_digest<'a>(s: &'a str) -> usize {\n"
        '    let raw = r#"/* keep */ // keep"#;\n'
        "    s.len() + raw.len()\n"
        "}\n",
        encoding="utf-8",
    )
    (repo / "src/rs/lib.rs").write_text(
        "mod hash; // module import\n"
        "use self::hash::rs_digest;\n"
        'pub fn rs_entry(s: &str) -> usize {\n'
        '    let fake = "rs_fake_call() /* } */";\n'
        "    rs_digest(s) + fake.len()\n"
        "}\n",
        encoding="utf-8",
    )
    (repo / "src/ts/util.ts").write_text(
        "/* TS helper */\n"
        "export function tsFormatKey(k: string): string {\n"
        "  const rx = /^auth\\/v1/gi; // regex + comment\n"
        '  return rx.test(k) ? `ok:${k.trim()}` : k;\n'
        "}\n",
        encoding="utf-8",
    )
    (repo / "src/ts/app.ts").write_text(
        "import { tsFormatKey } from './util';\n"
        "export class TsRunner {\n"
        "  run(input: string): string {\n"
        '    const note = "} fakeTsCall()"; // }\n'
        "    return tsFormatKey(input + note);\n"
        "  }\n"
        "}\n",
        encoding="utf-8",
    )
    (repo / "src/go/helper.go").write_text(
        "package app\n"
        "const banner = `// keep\nfunc FakeGo() {}`; // drop\n"
        "func GoHelper(x int) int {\n"
        "    return x + len(banner)\n"
        "}\n",
        encoding="utf-8",
    )
    (repo / "src/go/main.go").write_text(
        'package app\nimport (\n  "fmt"\n)\n'
        "func GoMain(v int) int {\n"
        "    fmt.Println(v)\n"
        "    return GoHelper(v)\n"
        "}\n",
        encoding="utf-8",
    )
    (repo / "src/c/math_ops.h").write_text(
        "/* header */\n"
        "static inline int c_add(int a, int b) { return a + b; }\n",
        encoding="utf-8",
    )
    (repo / "src/c/engine.c").write_text(
        '#include "math_ops.h" // local include\n'
        "int c_compute(int x)\n"
        "{\n"
        "    int big = 1'000; // C23 digit sep\n"
        "    return c_add(x, big);\n"
        "}\n",
        encoding="utf-8",
    )
    (repo / "src/blood/effects.blood").write_text(
        "/* nested /* effect */ doc */\n"
        "pub effect Audit { fn log(msg: str); }\n"
        "pub struct Token { id: u64 }\n"
        "pub fn blood_verify(t: Token) -> bool { true }\n",
        encoding="utf-8",
    )
    (repo / "src/blood/runner.blood").write_text(
        'import "./effects.blood";\n'
        "pub fn blood_dispatch() -> bool {\n"
        "    blood_verify(Token { id: 1 })\n"
        "}\n",
        encoding="utf-8",
    )
    (repo / "src/py/core.py").write_text(
        '"""Python module stays on ast."""\n'
        "def py_core_fn(x: int) -> int:\n"
        "    return x + 1\n",
        encoding="utf-8",
    )
    (repo / "src/py/api.py").write_text(
        "from src.py.core import py_core_fn\n"
        "def py_api_fn(x: int) -> int:\n"
        "    return py_core_fn(x)\n",
        encoding="utf-8",
    )

    # Secret file and escaping symlink MUST never be passed to smort-accel batch-strip
    outside_rs = work_dir / "outside_escape.rs"
    outside_rs.write_text("pub fn leaked_outside() {}\n", encoding="utf-8")
    (repo / ".env").write_text('API_SECRET="k9M2pV7nQ4wR8zT1yU5bC3aD6fG0hJ2x"\n', encoding="utf-8")
    (repo / "src/rs/escape_link.rs").symlink_to(outside_rs)

    subprocess.run(
        ["git", "add", ".gitignore", "scripts", "src/rs/hash.rs", "src/rs/lib.rs", "src/ts", "src/go", "src/c", "src/blood", "src/py"],
        cwd=repo,
        check=True,
    )
    subprocess.run(["git", "commit", "-q", "-m", "feat: seed multi-lang build accel test"], cwd=repo, check=True)

    env = os.environ.copy()
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env.pop("SMORT_ACCEL", None)

    def _snapshot_db(db_p: Path) -> tuple[list, list]:
        conn = sqlite3.connect(str(db_p))
        try:
            syms = conn.execute(
                "SELECT file, name, qualname, kind, line, end_line, signature, doc, callees_json, bases_json "
                "FROM symbols ORDER BY file, line, qualname"
            ).fetchall()
            edges = conn.execute(
                "SELECT src, dst, rel, confidence, source_file, line FROM edges ORDER BY src, dst, rel, line"
            ).fetchall()
            return syms, edges
        finally:
            conn.close()

    # 1. Build with --accel ftlc
    if log_path.exists():
        log_path.unlink()
    r_ftlc = subprocess.run(
        [sys.executable, "-B", "scripts/verify/code-index", "build", "--force", "--quiet", "--accel", "ftlc"],
        cwd=repo, env=env, capture_output=True, text=True,
    )
    assert r_ftlc.returncode == 0, f"build --accel ftlc failed:\n{r_ftlc.stdout}\n{r_ftlc.stderr}"
    idx_ftlc = json.loads((repo / "verify/code-index.json").read_text(encoding="utf-8"))
    db_rel = idx_ftlc["corpus_summary"]["db"]
    db_ftlc = _snapshot_db(repo / db_rel)

    # Prove smort-accel batch-strip WAS actually invoked without .py, .env, or symlinks!
    assert log_path.is_file(), "smort-accel was NOT invoked during code-index build --accel ftlc"
    calls = [json.loads(ln) for ln in log_path.read_text(encoding="utf-8").splitlines() if ln.strip()]
    bs_calls = [c for c in calls if c and c[0] == "batch-strip"]
    assert bs_calls, f"No batch-strip call recorded: {calls}"
    passed_files = [arg for c in bs_calls for arg in c[c.index("--") + 1 :] if "--" in c]
    assert len(passed_files) == 10, f"Expected 10 non-Python files in batch-strip, got {passed_files}"
    assert all(not p.endswith(".py") for p in passed_files), f"Python file passed to batch-strip: {passed_files}"
    assert ".env" not in passed_files and "src/rs/escape_link.rs" not in passed_files, passed_files

    # 2. Build with --accel off and assert 100% identical files/symbols/edges/SHAs + DB!
    log_path.unlink()
    r_off = subprocess.run(
        [sys.executable, "-B", "scripts/verify/code-index", "build", "--force", "--quiet", "--accel", "off"],
        cwd=repo, env=env, capture_output=True, text=True,
    )
    assert r_off.returncode == 0, f"build --accel off failed:\n{r_off.stdout}\n{r_off.stderr}"
    assert not log_path.exists(), "smort-accel must NOT be invoked when --accel off"
    idx_off = json.loads((repo / "verify/code-index.json").read_text(encoding="utf-8"))
    db_off = _snapshot_db(repo / idx_off["corpus_summary"]["db"])

    assert idx_ftlc["files"] == idx_off["files"], "code-index.json files mismatch between --accel ftlc and --accel off!"
    assert idx_ftlc["edges"] == idx_off["edges"], "code-index.json edges mismatch between --accel ftlc and --accel off!"
    assert db_ftlc == db_off, "SQLite DB symbols/edges mismatch between --accel ftlc and --accel off!"

    # Sanity-check extracted cross-language edges & symbols
    edge_pairs = {(e["source"], e["target"]) for e in idx_ftlc["edges"]}
    assert ("src/rs/lib.rs", "src/rs/hash.rs") in edge_pairs, edge_pairs
    assert ("src/ts/app.ts", "src/ts/util.ts") in edge_pairs, edge_pairs
    assert ("src/c/engine.c", "src/c/math_ops.h") in edge_pairs, edge_pairs
    assert ("src/blood/runner.blood", "src/blood/effects.blood") in edge_pairs, edge_pairs
    assert ("src/py/api.py", "src/py/core.py") in edge_pairs, edge_pairs
    assert idx_ftlc["files"]["src/ts/app.ts"]["symbols"][0]["end_line"] == 7, idx_ftlc["files"]["src/ts/app.ts"]["symbols"]

    # 3. Verify SMORT_ACCEL=off honors environment variable
    env_off = {**env, "SMORT_ACCEL": "off"}
    r_env_off = subprocess.run(
        [sys.executable, "-B", "scripts/verify/code-index", "build", "--force", "--quiet"],
        cwd=repo, env=env_off, capture_output=True, text=True,
    )
    assert r_env_off.returncode == 0 and not log_path.exists()

    # 4. Fail-safe fallback when smort-accel simulates an older binary (rc=2) or emits corrupt JSON/lines
    for stub_body in (
        "#!/usr/bin/env python3\nimport sys\nsys.exit(2)\n",
        "#!/usr/bin/env python3\nprint('not-json')\n",
        '#!/usr/bin/env python3\nimport json, sys\nfor f in sys.argv[sys.argv.index("--")+1:]:\n    print(json.dumps({"file": f, "ok": True, "skipped": False, "bytes": 1, "lines": 999, "sha256": "0"*64, "code": "bad", "blank": "bad"}))\n',
    ):
        wrapper.write_text(stub_body, encoding="utf-8")
        wrapper.chmod(0o755)
        r_fb = subprocess.run(
            [sys.executable, "-B", "scripts/verify/code-index", "build", "--force", "--quiet", "--accel", "ftlc"],
            cwd=repo, env=env, capture_output=True, text=True,
        )
        assert r_fb.returncode == 0, f"build fail-safe fallback failed:\n{r_fb.stdout}\n{r_fb.stderr}"
        idx_fb = json.loads((repo / "verify/code-index.json").read_text(encoding="utf-8"))
        assert idx_fb["files"] == idx_off["files"] and idx_fb["edges"] == idx_off["edges"]

    # 5. Absent binary spawns ZERO non-git subprocesses during build!
    wrapper.unlink()
    probe_no_sub = (
        "import importlib.machinery, importlib.util, json, subprocess, sys\n"
        "sys.path.insert(0, 'scripts/verify')\n"
        "orig_run = subprocess.run\n"
        "cmds = []\n"
        "def w(cmd, *a, **kw):\n"
        "    cmds.append(list(cmd) if isinstance(cmd, (list, tuple)) else [str(cmd)])\n"
        "    return orig_run(cmd, *a, **kw)\n"
        "subprocess.run = w\n"
        "ld = importlib.machinery.SourceFileLoader('ci_b_p', 'scripts/verify/code-index')\n"
        "m = importlib.util.module_from_spec(importlib.util.spec_from_loader('ci_b_p', ld))\n"
        "ld.exec_module(m)\n"
        "sys.argv = ['code-index', 'build', '--force', '--quiet']\n"
        "m.main()\n"
        "non_git = [c for c in cmds if not c or c[0] != 'git']\n"
        "print(json.dumps({'non_git': non_git}))\n"
    )
    r_probe = subprocess.run([sys.executable, "-B", "-c", probe_no_sub], cwd=repo, env=env, capture_output=True, text=True)
    assert r_probe.returncode == 0, f"Zero-subprocess build probe failed:\n{r_probe.stderr}"
    assert json.loads(r_probe.stdout.strip()) == {"non_git": []}, r_probe.stdout


def main() -> int:
    with tempfile.TemporaryDirectory(prefix="smort-accel-test-") as td:
        tmp = Path(td)
        bin_path, compiler_desc = compile_accel(tmp)
        print(f"[PASS] compile ({compiler_desc})")

        test_version(bin_path)
        print("[PASS] version JSON")

        test_sha256(bin_path, tmp)
        print("[PASS] sha256 (0/1/55/56/63/64/65/119/120/128/65535/65536/65537 B + 200 KB + stdin + error paths)")

        test_strip_comments(bin_path)
        print("[PASS] strip-comments (C, Rust nested/lifetimes/raw, Python triple-quotes, SQL, Go/Shell/TF)")

        test_strip_comments_regressions(bin_path, tmp)
        print("[PASS] strip-comments regressions & code-index parity (C++ L'x'/raw, Rust escapes/UTF-8/NUL, JS regex/.mts, Shell $#, PHP #[, SQL backticks, Ruby =begin)")

        test_entropy_scan(bin_path, tmp)
        print("[PASS] entropy-scan (synthetic secrets detected, zero raw secret leak, SHAs/URLs/UUIDs/placeholders ignored)")

        test_entropy_scan_regressions(bin_path, tmp)
        print("[PASS] entropy-scan regressions (KEY=URL, email@host creds, user:@host, base64 ==, >256 B tokens, O(L) 50k '=' banner)")

        test_entropy_scan_broad_mode(bin_path, tmp)
        print("[PASS] entropy-scan broad mode (--min-entropy 3.79 --broad, parens/medium-entropy/hex64/URLs)")

        test_literal_search(bin_path, tmp)
        print("[PASS] literal-search (multi-term CI, scoring, --max-hits/--max-per-file, binary/8MiB/missing skip, secret redaction & boundary safety)")

        test_batch_strip(bin_path, tmp)
        print("[PASS] batch-strip (16 langs NDJSON, exact SHA-256 & line parity, binary/oversized/missing skip, invalid UTF-8, --both code-index parity)")

        ub_desc = test_ubsan_bounds_clean(tmp)
        print(f"[PASS] UBSan+bounds clean ({ub_desc})")

        test_code_index_accel_e2e(bin_path, tmp)
        print("[PASS] code-index search --accel ftlc vs --accel off E2E parity (secret-path exclusion, redaction, fail-safe)")

        test_code_index_build_accel_e2e(bin_path, tmp)
        print("[PASS] code-index build --accel ftlc vs --accel off E2E parity (batch-strip invoked, exact symbols/edges/SHAs/DB, fail-safe, zero-subproc)")

        test_fake_work_scan_accel_e2e(bin_path, tmp)
        print("[PASS] fake-work-scan --accel ftlc vs --accel off E2E parity (exact findings, fail-safe, zero-subproc when absent)")

        test_build_smort_regressions(tmp)
        print("[PASS] build_smort.py regressions (atomic_write cleanup/modes, path traversal/symlinks, CRLF drift, fence collisions, roundtrip)")

        test_blood_spike_invariants()
        print("[PASS] blood_spike.blood invariants (read-only effects, code-index v5 chunks_fts schema, FixedClock math)")

        bench = run_ab_benchmark(bin_path, tmp, rounds=5)
        s = bench["summary"]
        print(
            f"[PASS] bench-scan parity "
            f"(files={s['files']}, bytes={s['bytes']}, lines={s['lines']}, "
            f"entropy_hits={s['entropy_hits']}, digest_xor={s['digest_xor'][:16]}...)"
        )
        print("\n=== Alternating A/B Benchmark (5 rounds, 200 synthetic files) ===")
        print(f"Host:     {platform.system()} {platform.release()} ({platform.machine()}), Python {platform.python_version()}")
        print(f"Compiler: {compiler_desc}")
        print(f"Corpus:   {s['files']} files, {s['bytes']:,} bytes ({s['bytes'] / (1024 * 1024):.2f} MiB), {s['lines']:,} lines, {s['entropy_hits']} planted entropy hits")
        for idx, (cm, pm) in enumerate(zip(bench["c_times_ms"], bench["py_times_ms"]), 1):
            order = "C->Py" if idx % 2 == 1 else "Py->C"
            print(f"  Round {idx} ({order}): smort-accel={cm:6.2f} ms | Python={pm:7.2f} ms | ratio={pm / cm:5.1f}x")
        print(
            f"Median:   smort-accel={bench['c_median_ms']:.2f} ms (incl. subprocess spawn) vs "
            f"Python={bench['py_median_ms']:.2f} ms (in-process) -> {bench['speedup_median']:.1f}x faster"
        )
        print(
            f"Mean:     smort-accel={bench['c_mean_ms']:.2f} ms vs "
            f"Python={bench['py_mean_ms']:.2f} ms -> {bench['speedup_mean']:.1f}x faster"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
