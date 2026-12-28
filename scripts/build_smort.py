#!/usr/bin/env python3
"""Zero-dependency compiler between the canonical editable source tree (`src/`)
and the single-file drop-in distribution artifact (`smort.md`).

Usage:
  python3 -B scripts/build_smort.py            # compile src/ -> smort.md
  python3 -B scripts/build_smort.py --check    # verify smort.md matches src/ byte-for-byte (CI guard)
  python3 -B scripts/build_smort.py --extract  # extract smort.md -> src/ (initial bootstrap / sync)
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import stat
import sys
import tempfile
from pathlib import Path

sys.dont_write_bytecode = True

REPO_ROOT = Path(__file__).resolve().parent.parent
SMORT_MD = REPO_ROOT / "smort.md"
SRC_DIR = REPO_ROOT / "src"
PREAMBLE_PATH = SRC_DIR / "preamble.md"
MANIFEST_PATH = SRC_DIR / "manifest.json"
FILES_DIR = SRC_DIR / "files"

FENCE = "~" * 4
LANG_RE = re.compile(r"^[a-z]*$")
BLOCK_RE = re.compile(
    rf"(^### [78]\.\d+ `([^`]+)`[^\n]*)\n\n{FENCE}([a-z]*)\n(.*?)\n{FENCE}",
    re.M | re.S,
)


def _read_utf8_norm_crlf(path: Path) -> str:
    """Read raw UTF-8 bytes and normalize CRLF -> LF without mangling bare CR."""
    return path.read_bytes().decode("utf-8").replace("\r\n", "\n")


def validate_rel_path(rel: str, files_dir: Path) -> Path:
    """Validate an artifact relative path against traversal, absolute paths, backslashes, NULs, and symlinks."""
    if not rel or "\x00" in rel or "\\" in rel:
        raise SystemExit(f"ERROR: unsafe artifact path '{rel}'")
    if rel.startswith("/") or rel.endswith("/"):
        raise SystemExit(f"ERROR: artifact path must be relative without leading/trailing '/': '{rel}'")
    parts = rel.split("/")
    if any(p in ("", ".", "..") for p in parts):
        raise SystemExit(f"ERROR: unsafe path segment in artifact path '{rel}'")
    root = files_dir.resolve()
    cur = root
    for seg in parts:
        cur = cur / seg
        if cur.is_symlink():
            raise SystemExit(f"ERROR: symlink forbidden in artifact path '{rel}'")
    dest = (root / rel).resolve()
    if dest == root or not dest.is_relative_to(root):
        raise SystemExit(f"ERROR: artifact path escapes files directory: '{rel}'")
    return dest


def atomic_write(path: Path, text: str, *, mode: int | None = None) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if mode is None and path.exists() and not path.is_symlink():
        mode = stat.S_IMODE(path.stat().st_mode)
    target_mode = 0o644 if mode is None else mode

    fd, tmp_name = tempfile.mkstemp(prefix=f".{path.name}.tmp.", dir=str(path.parent))
    tmp = Path(tmp_name)
    fd_closed = False
    try:
        fh = os.fdopen(fd, "w", encoding="utf-8", newline="\n")
        fd_closed = True
        with fh:
            fh.write(text)
            fh.flush()
            os.fsync(fh.fileno())
        os.chmod(tmp, target_mode)
        os.replace(tmp, path)
    except BaseException:
        if not fd_closed:
            try:
                os.close(fd)
            except OSError:
                pass
        try:
            tmp.unlink()
        except OSError:
            pass
        raise


def _resolve_src_paths(src_dir: Path | None) -> tuple[Path, Path, Path, Path]:
    base = SRC_DIR if src_dir is None else Path(src_dir)
    return base, base / "preamble.md", base / "manifest.json", base / "files"


def extract_to_src(smort_path: Path = SMORT_MD, *, src_dir: Path | None = None) -> dict:
    raw = _read_utf8_norm_crlf(smort_path)
    matches = list(BLOCK_RE.finditer(raw))
    if not matches:
        raise SystemExit(f"ERROR: no §7/§8 artifact blocks found in {smort_path}")

    s_dir, preamble_path, manifest_path, files_dir = _resolve_src_paths(src_dir)
    s_dir.mkdir(parents=True, exist_ok=True)
    files_dir.mkdir(parents=True, exist_ok=True)

    # Validate every extracted block path & uniqueness before writing any files.
    planned: list[tuple[Path, str, int, dict]] = []
    seen_paths: set[str] = set()
    for idx, m in enumerate(matches):
        heading, rel, lang, body = m.group(1), m.group(2).strip(), m.group(3), m.group(4)
        if rel in seen_paths:
            raise SystemExit(f"ERROR: duplicate artifact path '{rel}' in {smort_path}")
        seen_paths.add(rel)
        dest = validate_rel_path(rel, files_dir)
        after = raw[m.end() : matches[idx + 1].start()] if idx + 1 < len(matches) else raw[m.end() :]
        mode = 0o755 if (rel.startswith("scripts/verify/") and not rel.endswith(".py")) else 0o644
        entry: dict = {"heading": heading, "path": rel, "lang": lang}
        if after != "\n\n":
            entry["after"] = after
        planned.append((dest, body + "\n", mode, entry))

    preamble = raw[: matches[0].start()]
    atomic_write(preamble_path, preamble, mode=0o644)

    entries: list[dict] = []
    for dest, content, mode, entry in planned:
        atomic_write(dest, content, mode=mode)
        entries.append(entry)

    manifest = {
        "schema_version": 1,
        "artifact_count": len(entries),
        "default_after": "\n\n",
        "blocks": entries,
    }
    atomic_write(manifest_path, json.dumps(manifest, indent=2) + "\n", mode=0o644)
    return manifest


def compile_from_src(*, src_dir: Path | None = None) -> tuple[str, int]:
    _, preamble_path, manifest_path, files_dir = _resolve_src_paths(src_dir)
    if not preamble_path.is_file() or not manifest_path.is_file():
        raise SystemExit("ERROR: missing src/preamble.md or src/manifest.json; run --extract first.")

    preamble = _read_utf8_norm_crlf(preamble_path)
    manifest = json.loads(_read_utf8_norm_crlf(manifest_path))
    if not isinstance(manifest, dict):
        raise SystemExit("ERROR: src/manifest.json must be a JSON object")
    default_after = str(manifest.get("default_after", "\n\n")).replace("\r\n", "\n")
    blocks = manifest.get("blocks")
    if not isinstance(blocks, list) or not blocks:
        raise SystemExit("ERROR: src/manifest.json has no artifact blocks")
    if "artifact_count" in manifest and manifest["artifact_count"] != len(blocks):
        raise SystemExit(
            f"ERROR: manifest artifact_count ({manifest['artifact_count']}) != len(blocks) ({len(blocks)})"
        )

    parts: list[str] = [preamble]
    expected_blocks: list[tuple[str, str, str, str, str]] = []
    seen_paths: set[str] = set()
    for blk in blocks:
        if not isinstance(blk, dict) or "path" not in blk or "heading" not in blk:
            raise SystemExit("ERROR: malformed block entry in src/manifest.json")
        rel = str(blk["path"]).strip()
        if rel in seen_paths:
            raise SystemExit(f"ERROR: duplicate manifest path '{rel}'")
        seen_paths.add(rel)
        fp = validate_rel_path(rel, files_dir)
        if not fp.is_file():
            raise SystemExit(f"ERROR: missing source file {fp}")
        body = _read_utf8_norm_crlf(fp)
        if body.endswith("\n"):
            body = body[:-1]
        if FENCE in body:
            raise SystemExit(f"ERROR: {rel} contains raw '{FENCE}' fence marker that would corrupt smort.md")
        heading = str(blk["heading"]).replace("\r\n", "\n")
        if "\n" in heading or "\r" in heading:
            raise SystemExit(f"ERROR: heading for '{rel}' must be single-line")
        lang = str(blk.get("lang") or "")
        if not LANG_RE.fullmatch(lang):
            raise SystemExit(f"ERROR: invalid fence lang '{lang}' for '{rel}' (expected lowercase ASCII letters)")
        after = str(blk["after"] if "after" in blk else default_after).replace("\r\n", "\n")
        parts.append(f"{heading}\n\n{FENCE}{lang}\n{body}\n{FENCE}{after}")
        expected_blocks.append((heading, rel, lang, body, after))

    compiled = "".join(parts)

    # Full lossless roundtrip verification: re-parse compiled artifact and verify preamble,
    # every block's heading/path/lang/body, and every inter-block `after` delimiter.
    reparsed = list(BLOCK_RE.finditer(compiled))
    if len(reparsed) != len(expected_blocks):
        raise SystemExit(
            f"ERROR: compiled smort.md re-parsed {len(reparsed)} block(s), expected {len(expected_blocks)}"
        )
    if compiled[: reparsed[0].start()] != preamble:
        raise SystemExit("ERROR: compiled smort.md preamble failed lossless roundtrip check")
    for idx, (m, (exp_heading, exp_rel, exp_lang, exp_body, exp_after)) in enumerate(
        zip(reparsed, expected_blocks)
    ):
        got_after = (
            compiled[m.end() : reparsed[idx + 1].start()]
            if idx + 1 < len(reparsed)
            else compiled[m.end() :]
        )
        if (
            m.group(1) != exp_heading
            or m.group(2).strip() != exp_rel
            or m.group(3) != exp_lang
            or m.group(4) != exp_body
            or got_after != exp_after
        ):
            raise SystemExit(f"ERROR: block '{exp_rel}' failed lossless roundtrip verification")
    return compiled, len(expected_blocks)


def main() -> int:
    ap = argparse.ArgumentParser(description="Compile canonical src/ tree into drop-in smort.md")
    ap.add_argument("--check", action="store_true", help="Exit 0 iff smort.md matches src/ byte-for-byte")
    ap.add_argument("--extract", action="store_true", help="Extract smort.md into canonical src/ tree")
    args = ap.parse_args()

    if args.extract:
        extract_to_src(SMORT_MD)
        compiled, cnt = compile_from_src()
        orig = _read_utf8_norm_crlf(SMORT_MD)
        if compiled != orig:
            print("ERROR: roundtrip mismatch after --extract!", file=sys.stderr)
            return 1
        print(f"OK: extracted {cnt} artifacts into src/ (100% lossless roundtrip verified, {len(compiled.encode('utf-8')):,} B).")
        return 0

    compiled, cnt = compile_from_src()
    c_bytes = compiled.encode("utf-8")
    c_sha = hashlib.sha256(c_bytes).hexdigest()[:12]

    if args.check:
        if not SMORT_MD.is_file():
            print("DRIFT: smort.md does not exist; run: python3 -B scripts/build_smort.py", file=sys.stderr)
            return 1
        cur_bytes = SMORT_MD.read_bytes()
        if cur_bytes != c_bytes:
            cur_sha = hashlib.sha256(cur_bytes).hexdigest()[:12]
            print(
                f"DRIFT: smort.md ({len(cur_bytes):,} B, sha={cur_sha}) is out of sync with src/ "
                f"({len(c_bytes):,} B, sha={c_sha}).\n"
                "  fix: python3 -B scripts/build_smort.py",
                file=sys.stderr,
            )
            return 1
        print(f"OK: smort.md matches src/ byte-for-byte ({cnt} artifacts, {len(c_bytes):,} B, sha={c_sha}).")
        return 0

    atomic_write(SMORT_MD, compiled)
    print(f"OK: compiled {cnt} artifacts from src/ -> smort.md ({len(c_bytes):,} B, sha={c_sha}).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
