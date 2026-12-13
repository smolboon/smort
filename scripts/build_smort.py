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
import sys
from pathlib import Path

sys.dont_write_bytecode = True

REPO_ROOT = Path(__file__).resolve().parent.parent
SMORT_MD = REPO_ROOT / "smort.md"
SRC_DIR = REPO_ROOT / "src"
PREAMBLE_PATH = SRC_DIR / "preamble.md"
MANIFEST_PATH = SRC_DIR / "manifest.json"
FILES_DIR = SRC_DIR / "files"

FENCE = "~" * 4
BLOCK_RE = re.compile(
    rf"(^### [78]\.\d+ `([^`]+)`[^\n]*)\n\n{FENCE}([a-z]*)\n(.*?)\n{FENCE}",
    re.M | re.S,
)


def atomic_write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.tmp.{os.getpid()}")
    tmp.write_text(text, encoding="utf-8", newline="\n")
    os.replace(tmp, path)


def extract_to_src(smort_path: Path = SMORT_MD) -> dict:
    raw = smort_path.read_text(encoding="utf-8").replace("\r\n", "\n")
    matches = list(BLOCK_RE.finditer(raw))
    if not matches:
        raise SystemExit(f"ERROR: no §7/§8 artifact blocks found in {smort_path}")

    SRC_DIR.mkdir(parents=True, exist_ok=True)
    FILES_DIR.mkdir(parents=True, exist_ok=True)

    preamble = raw[: matches[0].start()]
    atomic_write(PREAMBLE_PATH, preamble)

    entries: list[dict] = []
    for idx, m in enumerate(matches):
        heading, rel, lang, body = m.group(1), m.group(2).strip(), m.group(3), m.group(4)
        after = raw[m.end() : matches[idx + 1].start()] if idx + 1 < len(matches) else raw[m.end() :]
        dest = FILES_DIR / rel
        atomic_write(dest, body + "\n")
        if rel.startswith("scripts/verify/") and not rel.endswith(".py"):
            dest.chmod(0o755)
        elif dest.exists():
            dest.chmod(0o644)
        entry: dict = {"heading": heading, "path": rel, "lang": lang}
        if after != "\n\n":
            entry["after"] = after
        entries.append(entry)

    manifest = {
        "schema_version": 1,
        "artifact_count": len(entries),
        "default_after": "\n\n",
        "blocks": entries,
    }
    atomic_write(MANIFEST_PATH, json.dumps(manifest, indent=2) + "\n")
    return manifest


def compile_from_src() -> tuple[str, int]:
    if not PREAMBLE_PATH.is_file() or not MANIFEST_PATH.is_file():
        raise SystemExit("ERROR: missing src/preamble.md or src/manifest.json; run --extract first.")

    preamble = PREAMBLE_PATH.read_text(encoding="utf-8").replace("\r\n", "\n")
    manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    default_after = manifest.get("default_after", "\n\n")
    blocks = manifest.get("blocks") or []

    parts: list[str] = [preamble]
    seen_paths: set[str] = set()
    for blk in blocks:
        rel = str(blk["path"]).strip()
        if rel in seen_paths:
            raise SystemExit(f"ERROR: duplicate manifest path '{rel}'")
        seen_paths.add(rel)
        fp = FILES_DIR / rel
        if not fp.is_file():
            raise SystemExit(f"ERROR: missing source file {fp}")
        body = fp.read_text(encoding="utf-8").replace("\r\n", "\n")
        if body.endswith("\n"):
            body = body[:-1]
        if FENCE in body:
            raise SystemExit(f"ERROR: {rel} contains raw '{FENCE}' fence marker that would corrupt smort.md")
        heading = str(blk["heading"])
        lang = str(blk.get("lang") or "")
        after = blk["after"] if "after" in blk else default_after
        parts.append(f"{heading}\n\n{FENCE}{lang}\n{body}\n{FENCE}{after}")

    compiled = "".join(parts)
    # Sanity check: re-parse compiled artifact to ensure exact block count parity
    reparsed = list(BLOCK_RE.finditer(compiled))
    if len(reparsed) != len(blocks):
        raise SystemExit(
            f"ERROR: compiled smort.md re-parsed {len(reparsed)} block(s), expected {len(blocks)}"
        )
    return compiled, len(blocks)


def main() -> int:
    ap = argparse.ArgumentParser(description="Compile canonical src/ tree into drop-in smort.md")
    ap.add_argument("--check", action="store_true", help="Exit 0 iff smort.md matches src/ byte-for-byte")
    ap.add_argument("--extract", action="store_true", help="Extract smort.md into canonical src/ tree")
    args = ap.parse_args()

    if args.extract:
        mf = extract_to_src(SMORT_MD)
        compiled, cnt = compile_from_src()
        orig = SMORT_MD.read_text(encoding="utf-8").replace("\r\n", "\n")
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
        cur = SMORT_MD.read_text(encoding="utf-8").replace("\r\n", "\n")
        if cur != compiled:
            cur_sha = hashlib.sha256(cur.encode("utf-8")).hexdigest()[:12]
            print(
                f"DRIFT: smort.md ({len(cur.encode('utf-8')):,} B, sha={cur_sha}) is out of sync with src/ "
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
