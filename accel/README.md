# `accel/` — Optional Native C23 Accelerator & Blood Architecture Spike

This directory contains two opt-in engineering artifacts exploring native execution and stronger compile-time guarantees for `smort`'s hottest read-only workloads:

1. **[`smort_accel.c`](./smort_accel.c)** — A real, zero-dependency, single-file ISO C23/C17 native accelerator (`version`, `strip-comments`, `sha256`, `entropy-scan`, `bench-scan`) built strictly on the 7 portable ISO C headers (`<stdio.h>`, `<stdlib.h>`, `<stdint.h>`, `<stdbool.h>`, `<string.h>`, `<ctype.h>`, `<math.h>`). No POSIX headers, no `dlopen`, no GNU extensions, and no external libraries.
2. **[`blood_spike.blood`](./blood_spike.blood)** — A pre-alpha **Blood** (`anomalyco/blood`) architecture reference spike illustrating why compile-time capability/effect typing (`needs { FileSystem, Clock }`) and built-in `pkg/bsqlite` (SQLite + FTS5) are a compelling long-term architecture for `smort`'s strictly read-only MCP server, code-hash verifier, and `lessons-reflect` engine.

---

## Why `accel/` Stays Optional Outside `smort.md`'s 44-Artifact Bundle

`smort.md` guarantees a **single-file → 44-artifact** zero-dependency bootstrap (`Python 3 stdlib + git` only) across developer laptops, air-gapped runners, and minimal CI containers:

- **Zero-toolchain Day-0 guarantee:** Many repositories and CI images have `python3` and `git`, but no C compiler (`clang`, `gcc`, or `ftlc`). Requiring native compilation inside `smort.md` would break Day-0 portability.
- **Plain-text supply-chain auditability:** Shipping precompiled binaries inside `smort.md` would defeat human/agent diff inspection and cross-architecture (`arm64`/`x86_64`, Linux/macOS/Windows) cleanliness.
- **Stable manifest contract:** Keeping `accel/` outside the 44-artifact bundle preserves `smort.md`'s exact manifest and 30/30 CI test surface while letting larger repositories opt in to a ~20× faster local scanner whenever a C toolchain is present.

---

## Build & Usage

Build output is placed under `verify/logs/smort-accel` (ignored/ephemeral build output) or any path of your choice.

### FTLC (Faster Than Light Compiler)
```bash
mkdir -p verify/logs
ftlc accel/smort_accel.c -o verify/logs/smort-accel
```

### Clang (macOS / Linux)
```bash
mkdir -p verify/logs
clang -std=c23 -O3 -Wall -Wextra -Werror accel/smort_accel.c -o verify/logs/smort-accel -lm

# Older Clang fallback (compiles with zero warnings under C17 as well):
clang -std=c17 -O3 -Wall -Wextra -Werror accel/smort_accel.c -o verify/logs/smort-accel -lm
```

### GCC (Linux / macOS)
```bash
mkdir -p verify/logs
gcc -std=c23 -O3 -Wall -Wextra -Werror accel/smort_accel.c -o verify/logs/smort-accel -lm

# Older GCC (< 14) fallback:
gcc -std=c17 -O3 -Wall -Wextra -Werror accel/smort_accel.c -o verify/logs/smort-accel -lm
```

*(On macOS, `-lm` is bundled into `libSystem` and optional; on Linux, include `-lm` for `log2`.)*

### Subcommands
```bash
# Engine metadata JSON
verify/logs/smort-accel version

# Comment stripping (stdin -> stdout, preserving exact '\n' line count)
verify/logs/smort-accel strip-comments .rs < src/lib.rs

# Streaming FIPS 180-4 SHA-256 (64 KB constant-memory chunks)
verify/logs/smort-accel sha256 file1.bin file2.py

# High-entropy secret scan (JSON lines; NEVER echoes raw secret tokens)
verify/logs/smort-accel entropy-scan path/to/file.py

# Single-pass SHA-256 + comment-strip + entropy-scan summary JSON
verify/logs/smort-accel bench-scan path/to/*.py path/to/*.c
```

### Verification & Benchmark Suite
```bash
python3 -B tests/test_native_accel.py
```

---

## Engineering Comparison: Python vs. FTLC / C23 vs. Blood

| Dimension | Pure Python 3 Stdlib (`smort.md` default) | Single-File C23 (`ftlc` / `clang` / `gcc`) | Blood (`anomalyco/blood`, pre-alpha spike) |
| :--- | :--- | :--- | :--- |
| **Distribution & Deps** | 0 external deps; ships directly inside 1-file `smort.md` (44 artifacts) | Requires a C compiler (`ftlc`, `clang`, or `gcc`); produces a tiny static/native binary | Pre-alpha toolchain; targets single static native binary |
| **Build Latency** | `0 ms` (interpreted directly) | Instant with `ftlc`; ~150–300 ms with `clang`/`gcc -O3` | Pre-alpha; compiler still evolving |
| **Hot-Loop Throughput** | Baseline `1.0×` (`hashlib` is C, but per-char lexing & entropy loops are Python bytecode) | **`20.0×` faster (measured median)** on 200-file combined scan, including subprocess spawn | Expected native-class speed; not benchmarked (pre-alpha) |
| **Memory & Mutation Safety** | Memory-safe; read-only MCP/verifier invariants enforced by allowlists (`ALLOWED_MCP_TOOLS`) & tests | Manual memory management — requires careful bounds checking and `-Wall -Wextra -Werror`; no compile-time effect system | Compile-time ownership (no GC) + **typed effects** (`needs { FileSystem, Clock }`) making accidental writes, shell exec, or network egress a **compile-time error** |
| **SQLite + FTS5 (`code-index`)** | Built into stdlib (`sqlite3`) | Not built in (would require vendoring SQLite amalgamation) | Built-in native **`pkg/bsqlite`** with typed `@derive(Row)` decoding and zero C-FFI glue |
| **Determinism / Time Testing (`lessons-reflect`)** | Explicit `--now` / `ref-day` threading + test discipline | Manual clock injection via function args | First-class mockable `Clock` effect (`provide { FixedClock(...) }`) preventing ambient wall-clock leaks |
| **Role in `smort` Today** | **Production default** (100% required baseline) | **Optional native accelerator** (ready to build & test today) | **Long-term architecture reference** (do not ship until compiler stabilizes) |

---

## Measured A/B Benchmark (200-File Synthetic Corpus)

Measured directly on this machine via `python3 -B tests/test_native_accel.py`:

- **Host:** Apple M3 Max · macOS (`Darwin 25.6.0`, `arm64`) · Python `3.13.2`
- **Compiler:** Apple `clang` 17.0.0 (`clang -std=c23 -O3 -Wall -Wextra -Werror`, zero warnings; also verified clean under `-std=c17`)
- **Corpus:** `200` synthetic multi-language files (`.c`, `.rs`, `.py`, `.ts`, `.sql`), `1,972,653` bytes (`1.88 MiB`), `44,780` lines, `20` planted high-entropy tokens
- **Methodology:**
  - Before timing, both engines are warmed up and asserted to produce **100% identical outputs** (`files=200`, `bytes=1972653`, `lines=44780`, `entropy_hits=20`, `digest_xor=9b2a18d7e3c0d91f...`).
  - `5` alternating A/B rounds (`C→Py`, `Py→C`, `C→Py`, `Py→C`, `C→Py`) to neutralize cache/thermal drift.
  - **Conservative comparison:** `smort-accel bench-scan` timing **includes full OS subprocess spawn + CLI argument passing + JSON parsing**, whereas the Python equivalent (`hashlib.sha256` + pure-Python comment stripper + Shannon entropy scanner) runs **in-process** with zero interpreter startup cost.

| Round | Execution Order | `smort-accel bench-scan` (incl. spawn) | Pure Python (in-process) | Speedup |
| :---: | :---: | :---: | :---: | :---: |
| 1 | `C → Py` | `23.75 ms` | `478.09 ms` | `20.1×` |
| 2 | `Py → C` | `23.87 ms` | `476.43 ms` | `20.0×` |
| 3 | `C → Py` | `23.95 ms` | `479.05 ms` | `20.0×` |
| 4 | `Py → C` | `23.93 ms` | `474.85 ms` | `19.8×` |
| 5 | `C → Py` | `23.68 ms` | `494.30 ms` | `20.9×` |
| **Median** | — | **`23.87 ms`** | **`478.09 ms`** | **`20.0×`** |
| **Mean** | — | **`23.84 ms`** | **`480.55 ms`** | **`20.2×`** |

### Why the Speedup Is ~20× Even Though Python's `hashlib` Uses C
In the combined pass, `hashlib.sha256` already runs in OpenSSL/C and takes only ~2 ms for 1.88 MiB. Nearly all of Python's `~478 ms` wall time is spent in the character-by-character comment lexer (`strip_comments_preserve_lines`) and per-line token/entropy scanner. Moving those byte-level state machines into single-pass compiled C23 collapses total latency from `478 ms` to `23.9 ms`—even after paying subprocess spawn overhead on every run.
