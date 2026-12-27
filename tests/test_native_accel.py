#!/usr/bin/env python3
"""Verification suite and alternating A/B benchmark for accel/smort_accel.c."""
from __future__ import annotations

import hashlib
import json
import math
import os
import platform
import shutil
import statistics
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC_C = ROOT / "accel" / "smort_accel.c"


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
        "ops": ["version", "strip-comments", "sha256", "entropy-scan", "bench-scan"],
    }
    assert data == expected, f"version mismatch:\n  got:      {data}\n  expected: {expected}"


def test_sha256(bin_path: Path, work_dir: Path) -> None:
    # Deterministic 200 KB binary payload covering all byte values 0x00..0xFF
    large_bin = bytes(((i * 37 + (i >> 8) * 13) & 0xFF) for i in range(200 * 1024))
    cases: list[tuple[str, bytes]] = [
        ("empty.bin", b""),
        ("one.bin", b"a"),
        ("len55.bin", b"A" * 55),
        ("len56.bin", b"B" * 56),
        ("len64.bin", b"C" * 64),
        ("len128.bin", b"D" * 128),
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
            sep = w.find("://")
            if sep > 0 and w[0].isalpha():
                auth_start = sep + 3
                auth_end = len(w)
                for stop in ("/", "?", "#"):
                    pos = w.find(stop, auth_start)
                    if pos != -1 and pos < auth_end:
                        auth_end = pos
                at_pos = w.find("@", auth_start, auth_end)
                if at_pos == -1:
                    continue
                cred = w[auth_start:at_pos]
                if ":" in cred:
                    cred = cred.split(":", 1)[1]
                if _py_check_token(cred):
                    hits += 1
                continue

            # Split on ':' and non-trailing '='
            seg_start = 0
            wlen = len(w)
            for k in range(wlen + 1):
                split_here = k == wlen
                if not split_here and w[k] == ":":
                    split_here = True
                elif not split_here and w[k] == "=":
                    if any(ch != "=" for ch in w[k + 1 :]):
                        split_here = True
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


def main() -> int:
    with tempfile.TemporaryDirectory(prefix="smort-accel-test-") as td:
        tmp = Path(td)
        bin_path, compiler_desc = compile_accel(tmp)
        print(f"[PASS] compile ({compiler_desc})")

        test_version(bin_path)
        print("[PASS] version JSON")

        test_sha256(bin_path, tmp)
        print("[PASS] sha256 (0/1/55/56/64/128 B + 200 KB binary exact match)")

        test_strip_comments(bin_path)
        print("[PASS] strip-comments (C, Rust nested/lifetimes/raw, Python triple-quotes, SQL, Go/Shell/TF)")

        test_entropy_scan(bin_path, tmp)
        print("[PASS] entropy-scan (synthetic secrets detected, zero raw secret leak, SHAs/URLs/UUIDs/placeholders ignored)")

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
