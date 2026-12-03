# smort

[![smort CI](https://github.com/smolboon/smort/actions/workflows/ci.yml/badge.svg)](https://github.com/smolboon/smort/actions/workflows/ci.yml)

> **Single-file, zero-dependency operating system for autonomous, gated multi-agent software engineering — built to give developers their lives back.**

`smort v13` · Repo template version `2026-12-03.v17` · **38 self-extracted artifacts** (12 templates, 23 scripts/lib, 3 starter configs) · **0 third-party runtime dependencies** (Python 3 stdlib + POSIX Bash + `git` + optional OpenSSH `ssh-keygen`) · **No per-ticket 400-line cap** · Verified by 23-suite CI (`ubuntu-latest` + `macos-latest`) · LLM-agnostic & IDE-agnostic

Instead of babysitting coding agents all day typing *"Yes, continue development"*, agents read only `§0–§6` (**`24.5 KB` / `4.1%`** — skipping **`95.9%`** of `smort.md` on Turn 1), auto-bootstrap with safe `ASSUMPTION:` defaults onto protected staging (`smort/dev`), verify repo health, manifest & `__pycache__` hygiene in **1 command** (`smort-doctor`), resume every session in **1 command** (`smort-resume` with live `@health`, `@progress`, `@dnt` & verifier hard rules), claim tasks atomically off authoritative `base:tasks/` with CAS race rollback, `status == ready`, `depends_on`, freeze/`DO_NOT_TOUCH` guards & retry in **1 command** (`smort-claim`), index polyglot/monorepo code incrementally (schema v4: single-pass `git ls-files -z`, `O(1)` Go/Java resolution — **`46×–76×` faster** on 500-file repos — zero-copy Rust/C++ raw-string lexer, JS `${...}` templates & TSX `</div>`/`++` regex fix, Python decorators/default-args, multi-hop runtime-only hub `bypass`, strict 9-col `verify-docs`), build red→green with SINE subtraction discipline, `base`-authoritative task-scope & symlink/gitlink escape enforcement, detached-worktree red→green proof, single-pass 4-lang formal proof anti-cheat (Dafny/Lean 4/Coq/Verus/Kani), tightening `max_debt` ratchets & LF-only nonce-framed diff/commit-message/history/suppression/anti-bypass defense, verify cleanly via env-scrubbed trusted verifier `gate` + concurrent retry-merged out-of-band Git Notes (`refs/notes/smort-verify`) + optional wildcard-rejecting OpenSSH signing (`verify/allowed_signers`) in **1 command** (`smort-verify`), write crash-safe whole-block secret-redacted bounded handoffs in **1 command** (`smort-handoff`), promote out-of-band attested `A0` work in **1 command** (`smort-integrate`), upgrade engine & unmodified templates safely via CRLF-safe SHA-256 manifest in **1 command** (`smort-upgrade`), grade quality across 8 engineering domains, maintain bi-temporal `ref-day`-pinned self-healing work memory (isolated `verify/lessons/human.jsonl` overrides), and **continuously advance toward project completion** — leaving `main` 100% untouched and surfacing `M0` (`smort/dev → main`) + Risk-Sliced `A1` PRs with exact 40-char `head_sha` TOCTOU pinning & unconditional `M0`+`A1` security guards at your **scheduled daily approval timeslots** for deterministic, idempotent 1-line execution via `slot-apply --execute --push`.

<details>
<summary><strong>What's New in <code>smort v13</code> (<code>2026-12-03.v17</code>) — Elegance, Speed &amp; Zero-Trust Polish (0 New Scripts · 46×–76× Faster Go/Java <code>code-index</code> · -13.3% Turn-1 · -11.8% Hot <code>AGENTS.md</code>)</strong></summary>

- **Day-1 Workflow Fixes & Reliability (P0):**
  1. **YAML 1.2 Apostrophe-Safe `ci-guard`:** Unquoted apostrophes in workflow titles/step names (e.g. `Don't break main`, `Check user's config`) no longer crash with false `unclosed multiline quoted scalar` errors; block scalars before `jobs:` are tracked cleanly.
  2. **`ref-day`-Pinned `lessons-reflect` (No Midnight `00:00 UTC` CI Breakage):** Embeds `ref-day=YYYY-MM-DD` in `LESSONS.md` so `--check` stays deterministic across UTC midnight (failing only on shard/fingerprint drift or `> 7d` staleness), checks overlay JSON / dir mtime / UTC date in `--if-stale`, and uses atomic single `os.write(O_APPEND)` in `log`.
  3. **Concurrency-Safe `refs/notes/smort-verify`, Solo Checkout FF & `--notes-only` Compatibility:** `fetch_verify_notes` merges via staging ref (`-s theirs`); `push_verify_notes` retries non-FF races via fetch + `-s ours` merge **before** `--force-with-lease` branch push; `.githooks/pre-push` blocks deletion/force-push of `refs/notes/smort-verify`; clean solo checkouts fast-forward automatically; `smort-integrate` & `gate-brief` accept validated `--notes-only` attestations; `smort-verify` fails fast upfront if `base:verify/allowed_signers` exists without `--sign-key` and rejects wildcard `*` signer principals.
  4. **Hardened `slot-apply` (`M0` Guard, Mixed `gh` Mode & Sequential `D-nnn` ADRs):** Fetches `origin --prune`, enforces unconditional immutable/`.env`/`DO_NOT_TOUCH`/symlink/gitlink/history-secret checks on **both** `M0` (`smort/dev → main`) and `A1` PRs (opt-in `--allow-immutable` for intentional owner upgrades), properly updates `status: merged` & `TASKS.md` in default `gh` + `M0` mode on `main` before push, and allocates sequential `docs/decisions/D-nnn-*.md` ADRs.
  5. **Authoritative `base:tasks/` Loading & Offline/Local-Only Parity:** `tasks-index --live` & `gate-brief` read `base:tasks/` via `ls-tree` + `batch_git_cat_files` (preventing stale checkouts from re-claiming `staged`/`merged` tasks); `smort-claim` checks `tasks/archive/` in `depends_on`; `smort-integrate` fetches `origin --prune`, guards diverged targets, and rolls back on bookkeeping failure; local-only repos without `origin` fall back cleanly to `refs/heads/smort/T-*`; `smort-handoff --prune-hours` parses `Updated:` UTC headers; `§4.1` & `smort-upgrade` normalize CRLF `smort.md`.
- **Zero-Trust & Parser Hardening (P0/P1):**
  6. **LF-Only Nonce-Framed `iter_unified_diff` & Single-Pass Formal Proof Anti-Cheat:** Per-run random nonce framing (`SMORT_COMMIT_<nonce>:` / `SMORT_DIFF_<nonce>`) defeats commit-message `diff --git` + `@@` spoofing; raw-byte LF splitting eliminates `\r`/`\u2028` hunk desync; midpoint `" b/"` parsing catches spaced `.env` paths; single-pass left-to-right regex lexers defeat `/* " */ assume false; // "` bypasses across Dafny, Lean 4, Coq, and Verus.
  7. **Verifier Trust Boundary, Submodules & Pre-Commit Hardening:** `smort-verify` scrubs sensitive env vars (`SMORT_SIGN_KEY`, `SSH_AUTH_SOCK`, `GH_TOKEN`, `AWS_*`, `GIT_*`) before running `gate`; `gate` executes trusted `$SCRIPT_DIR/project-checks.sh`, aborts immediately on immutable tampering, prints bounded 15-line inline failure snippets, adds `-h|--help`, and allowlists `SECRET_SCANNER_CMD` (banning `/bin/true` and `gitleaks --version`); `fake-work-scan` guards build-runner configs (`conftest.py`, `Makefile`, `setup.py`, `build.rs`, `.npmrc`, `vite.config.*`, `CMakeLists.txt`), `.gitmodules`, and `160000` gitlinks; `.githooks/pre-commit` diffs against `HEAD` (blocking staged scanner tamper) and `install-hooks --check` verifies hook SHA-256; `read_task_on_ref` fixes `.md` resolution and `hits_sensitive_path` catches acronyms/digits (`RBACPolicy.ts`, `AUTHService.ts`, `oauth2.py`); `project-map --section` resolves `docs/PLAYBOOK.md::§3.4` prefixes; `smort-resume --compact` emits `@dnt`, preserves `--lane integration` under freeze, and reports clipped counts.
- **`code-index` Schema v4 Scaling & Lexer Upgrades (P2) + SINE Subtraction & DRY Consolidation (P3):**
  8. **Eliminated Quadratic Cliffs & Fixed Lexer/Extraction Edge Cases:** Precomputed `O(1)` `go_pkgs` (with `go.mod` stdlib non-collision) & `java_suffixes` (with `import static`), zero-copy Rust/C++ `.match(text, i)` lexers, single `git ls-files -z` + single `os.stat()`, iterative cycle DFS, JS `${...}` nested template stack & TSX `</div>`/`++` regex fix, blanked Go raw & triple-quoted strings, C++14 digit separators & C# `@$""`, SQL multiline `'...'`, Python decorators/bases/default-arg calls, multiline TS class & `enum`, Rust `use as/*`/`self::`, Go generics/dot imports, nested `tsconfig` `"extends"`, exact `affected` priority, multi-hop barrel `bypass`, and 9-col `verify-docs`.
  9. **SINE Subtraction, `max_agents_bytes` Budget & Exact Measured Gains** *(measured on `Linux 6.18.57 x86_64`, Python `3.12.16`, `git 2.56.1`)*:

| Metric | `smort v12` | `smort v13` | Delta / Speedup |
|---|---:|---:|---:|
| **Turn-1 `§0–§6` Manual** (`smort.md`) | `28,932 B` (`5.1%`) | **`25,076 B` (`4.1%` · `95.9%` skipped)** | **`-13.3%`** |
| **Hot `AGENTS.md`** (`max_agents_bytes: 20480`) | `16,938 B` (154 L) | **`14,931 B` (138 L)** | **`-11.8%`** |
| **Day-1 Hot Set** (`AGENTS + PROGRAM + HANDOFF`) | `23,558 B` (`~5,890` tok) | **`21,551 B` (`~5,388` tok)** | **`-8.5%`** |
| **Week-2 Hot-Set Headroom** (of `65,536 B`) | `49.2%` (`33,300 B`) | **`51.9%` (`31,512 B`)** | **`+2.7 pp`** |
| `code-index build` (500-file Go stdlib-miss) | `27,607.2 ms` | **`597.2 ms`** | **`46.23×` faster** |
| `code-index build` (500-file Java stdlib-miss) | `40,160.0 ms` | **`524.1 ms`** | **`76.62×` faster** |
| `code-index` Rust 200 KB lexer | `283.3 ms` | **`189.6 ms`** | **`1.49×` faster** |
| `smort-resume --offline --compact` (200-file repo) | `408.3 ms` | **`398.7 ms`** | **`1.02×` faster** |
| `gate --fast` / `smort-verify --dry-run` (200-file repo) | `1,043.4` / `1,369.3 ms` | `1,052.1` / `1,453.0 ms` | Parity (+env-scrub, symlink/gitlink & proof guards) |

</details>

---

## Explainer Video (`04:31` · 1080p Narrated Walkthrough)

[![Watch the smort Narrated Explainer Video](./assets/smort_explainer_poster.jpg)](https://github.com/smolboon/smort/blob/main/assets/smort_explainer.mp4)

**[Watch / Open `assets/smort_explainer.mp4`](./assets/smort_explainer.mp4)** · **[Direct Download (`17.67 MiB`, 1080p H.264 + AAC)](https://github.com/smolboon/smort/raw/main/assets/smort_explainer.mp4)** · **[Subtitles (`SRT`)](./assets/smort_explainer.srt)**

> *Note: The explainer video walks through the core `smort` architecture (`v5` 26-artifact layout). `smort v13` (`2026-12-03.v17`) expands this to **38 artifacts** with a `24.5 KB` (`4.1%`) Turn-1 `STOP-READING` manual (`95.9%` skipped), slim Hot `AGENTS.md` (`14.6 KB`, gated `≤ 20 KB`) + `PROGRAM.md` (`4.2 KB`, gated `≤ 5 KB`) + Cold `docs/PLAYBOOK.md` & `docs/OPERATIONS.md` (`51.9%` Week-2 headroom), full 1-command zero-trust lifecycle primitives (`smort-resume`, `smort-claim`, env-scrubbed `smort-verify` with concurrent retry-merged Git Notes `refs/notes/smort-verify` + optional OpenSSH signing, `smort-handoff`, fail-closed `smort-integrate`, CRLF-safe SHA-256-manifest `smort-upgrade`, `smort-doctor`, `M0`+`A1` guarded TOCTOU-pinned `slot-apply --push`, `install-hooks`), single-pass 4-lang formal proof anti-cheat (Dafny/Lean 4/Coq/Verus/Kani), LF-only nonce-framed diff & symlink/gitlink/build-runner defense, tightening `max_debt` ratchets, `ref-day`-pinned `lessons-reflect`, YAML 1.2 apostrophe-safe `ci-guard`, SINE subtraction discipline, `O(1)` Go/Java & zero-copy Rust `code-index` schema v4, no 400-line per-ticket cap, and a 23-suite cross-platform adversarial CI harness (`tests/verify_smort.py`).*

<details>
<summary><strong>Chapter Index (10 Chapters)</strong></summary>

| Timestamp | Chapter | Topic |
|---|---|---|
| `00:00` | **01 · Overview** | Stop Babysitting Your Coding Agents |
| `00:17` | **02 · The Problem** | Babysitting Trap vs. Unchecked Autonomy Collapse |
| `00:41` | **03 · What It Offers** | One Portable File → Zero-Dependency Repo Control Plane |
| `01:05` | **04 · Architecture** | 4-Layer Git-Native Control Plane, Source-of-Truth Precedence & Anti-Circularity |
| `01:34` | **05 · Autonomy & Slots** | `A0` / `A1` / `A2` Routing, Scheduled Owner Slots & 1-Line Batch Replies |
| `02:07` | **06 · Code & Map Index** | Unified `PROJECT-MAP` + Native Zero-Dep `code-index`, Hub Bypass & `not_shown` |
| `02:38` | **07 · Verification Gates** | Red→Green, Mechanical Shields, 3-Part Provenance Split & Clean-Checkout Verifier |
| `03:10` | **08 · Grading & Memory** | 8-Domain `T0–T3` + `k/n` Grading & Bi-Temporal Self-Healing `lessons-reflect` |
| `03:41` | **09 · Scale & Sanity** | Hot-Set & Perf Sanity Budgets, Linked Git Worktrees, `conflict-matrix` & Counted ROI |
| `04:07` | **10 · Get Started** | One-Prompt Agent Setup, `< 0.2 s` Local Self-Extractor & `github.com/smolboon/smort` |

</details>

---

## Table of Contents

- [Explainer Video (`04:31` · 1080p Narrated Walkthrough)](#explainer-video-0431--1080p-narrated-walkthrough)
1. [What Problem `smort` Solves](#1-what-problem-smort-solves)
2. [What `smort` Offers](#2-what-smort-offers)
   - [Inside `smort.md`: Complete File Map](#inside-smortmd-complete-file-map)
   - [Self-Extracted Repository Payload (38 Artifacts)](#self-extracted-repository-payload-38-artifacts)
3. [How `smort` Is Architected](#3-how-smort-is-architected)
   - [System Architecture Overview](#system-architecture-overview)
   - [Continuous `A0` / `A1` / `A2` Delivery & Timeslot Topology](#continuous-a0--a1--a2-delivery--timeslot-topology)
   - [Tiered Context Architecture (Turn-1 Guard + Dual Hot/Cold Split)](#tiered-context-architecture-turn-1-guard--dual-hotcold-split)
   - [Source-of-Truth & Rule Precedence](#source-of-truth--rule-precedence)
   - [Multi-Agent Concurrency, Solo Fast-Path & Worktree Isolation](#multi-agent-concurrency-solo-fast-path--worktree-isolation)
   - [Standardized CLI, Output & Exit-Code Contract](#standardized-cli-output--exit-code-contract)
4. [Why `smort` Is Architected the Way It Is](#4-why-smort-is-architected-the-way-it-is)
5. [How `smort` Works (End-to-End Lifecycle)](#5-how-smort-works-end-to-end-lifecycle)
6. [Features & Capabilities](#6-features--capabilities)
   - [6.1 Unified Project, Feature & Native Polyglot Code Graph Indexing](#61-unified-project-feature--native-polyglot-code-graph-indexing)
   - [6.2 Continuous Autonomy, Timeslot Governance & Attention Protection](#62-continuous-autonomy-timeslot-governance--attention-protection)
   - [6.3 Automated Task Creation, Delegation, Upgrades & Overlap Protection](#63-automated-task-creation-delegation-upgrades--overlap-protection)
   - [6.4 Multi-Dimensional, Multi-Domain Grading (`AUDIT.md`)](#64-multi-dimensional-multi-domain-grading-auditmd)
   - [6.5 Epistemic Verification, Security, Hooks & Anti-Slop Gates](#65-epistemic-verification-security-hooks--anti-slop-gates)
   - [6.6 Hot-Set Context-Tax & Performance Budgets](#66-hot-set-context-tax--performance-budgets)
   - [6.7 Bi-Temporal Self-Healing Experiential Memory](#67-bi-temporal-self-healing-experiential-memory)
   - [6.8 Shipped Scripts & Configs Reference](#68-shipped-scripts--configs-reference)
7. [How to Use `smort`](#7-how-to-use-smort)
   - [Prerequisites](#prerequisites)
   - [Quickstart: Hand `smort.md` to Any Agent](#quickstart-hand-smortmd-to-any-agent)
   - [Quickstart: Self-Extract Locally (< 0.2 s)](#quickstart-self-extract-locally--02-s)
   - [Install Paths (New Repo, Spike Branch, Existing Repo, Upgrade)](#install-paths-new-repo-spike-branch-existing-repo-upgrade)
   - [Owner Settings & Thresholds](#owner-settings--thresholds)
   - [Always-On Assistant Rules Snippet](#always-on-assistant-rules-snippet)
   - [Day-to-Day CLI Cheat Sheet](#day-to-day-cli-cheat-sheet)
   - [Owner Batch Reply Syntax](#owner-batch-reply-syntax)
   - [Running the Verification Suite Locally](#running-the-verification-suite-locally)
   - [When NOT to Use `smort`](#when-not-to-use-smort)

---

## 1. What Problem `smort` Solves

Modern AI coding agents can write thousands of lines of code per hour, yet developers routinely end up **trapped in one of two broken failure modes**:

1. **The Babysitting Loop:** Constantly answering *"Should I proceed?"*, *"Yes, continue development"*, manually resolving merge conflicts between parallel sessions, artificially chopping cohesive features into awkward 400-line fragments, repeating architecture constraints after every context compaction, manually upgrading engine files, and reviewing sprawling unverified diffs on ad-hoc interrupts all day.
2. **Unchecked Autonomy Collapse:** Letting agents merge freely without structural guardrails leads to honor-system self-approval, forged in-band `status: verified` YAML, post-verification code tampering, TOCTOU branch swaps before merge, silent security regressions, secrets buried in intermediate branch commits or commit messages, verifier-script or `.githooks/` deletion/renaming/`chmod -x` tampering, symlink or rename touch-set escapes, unguarded nested monorepo manifest edits, circular dependencies, stale documentation, "green test theater", silent `200 OK` no-op stubs, runaway CI bills from hung workflows, bloated instruction files that exhaust startup context budgets, and LLM self-grading jitter.

| Failure Mode in Ad-Hoc Agent Workflows | How `smort` Eliminates It |
|---|---|
| Constant interrupts (*"Yes, continue?"*) | **Zero-Question Install + Approval Classes (`A0` / `A1` / `A2`) + 1-Command `smort-integrate` + Scheduled Timeslots + TOCTOU-Pinned `slot-apply --push`:** `A0` flows continuously onto `smort/dev` from Day 0 (`main` untouched); `A1` is pre-built & cryptographically attested via out-of-band Git Notes into `awaiting-slot` and batched alongside `M0` (`smort/dev → main`) for 1-line replies executed deterministically by `slot-apply`; `A2` interrupts only for real incidents. |
| Arbitrary line-count caps splitting cohesive features (or unreadable huge PRs) | **Scope-Bounded, Unbounded-Line Tickets (`MAX_PR_LINES = 0`) + Risk-Sliced Review Maps:** Tickets are bounded by single cohesive scope and minimal `touch_set` rather than a 400-line ceiling; `gate-brief --max-prs 5` always admits ≥ 1 `A1` PR (even when run from `smort/dev`), pins exact 40-char `head_sha`, and slices large PRs into `sensitive`, `contracts/api`, `core`, `tests/docs`, and top 3 hotspots. |
| Agents guessing codebase structure or burning tokens re-indexing | **Unified Project Map + Incremental Polyglot Code Graph (`PROJECT-MAP.md` + `code-index` schema v4):** Deterministic Feature → Requirement → Constituent → Code TOC tree plus `(mtime_ns, size)` stat-cached, parallel-extracted AST/symbol/manifest graph across 9+ languages, JS regex/template-literal & Rust lifetime/raw-string/nested-comment/`super::` lexer, Go `*_test.go` skipping, `tsconfig.json` `paths` & barrels, runtime-only hub `bypass`, scoped `affected`, and strict `verify-docs`. |
| Multi-agent claim races, malformed-branch fleet DoS & manual handoff bloat | **Full 1-Command Coordination (`smort-claim` + `smort-handoff` + `smort-integrate`):** Atomic create-only Git CAS claiming (`--force-with-lease`) with `reset --hard` race-loss auto-rollback/retry & explicit-ID `ready`/`depends_on`/freeze/`DO_NOT_TOUCH` guards, fault-tolerant `tasks-index --live` (ignoring stale merged branches & isolating malformed remote YAML), sound wildcard overlap detection, exact `T-10` vs `T-100` task matching, crash-safe whole-block redacted `≤ 4 KB / 60 lines` sharded handoffs & rollups, serialized `A0` promotion with read-only `git merge-tree` conflict pre-check, linked worktree safety, and parallel disjoint-filtered textual + semantic `conflict-matrix`. |
| Same-session self-approval, forged YAML, post-verify tampering, TOCTOU swaps & gate/hook evasion | **Trusted `smort-verify` + Out-of-Band Git Notes (`refs/notes/smort-verify`) + Optional OpenSSH Signing (`verify/allowed_signers`) + TOCTOU `head_sha` Pinning:** Pre-blocks builder control-plane tampering before executing verifier-owned `SCRIPT_DIR/gate` in a detached worktree, writes out-of-band Git Notes (optionally signed via `ssh-keygen -Y sign`), enforces fail-closed attestation & `base`-authoritative policies in both `smort-integrate` & `slot-apply`, pins `head_sha` against post-brief swaps, and blocks modifications/deletions/renames/`chmod -x` on `scripts/verify/*`, `.githooks/*`, `verify/*.json`, `verify/allowed_signers`, `verify/lessons/human.jsonl` & `.gitattributes`. |
| Turn-1 context cliffs & Week-2 instruction-file bloat | **`24.5 KB` Turn-1 `STOP-READING` Manual (`95.9%` skipped!) + Dual Hot/Cold Split (`AGENTS.md` `14.6 KB` gated `≤ 20 KB` + `PROGRAM.md` `4.2 KB` gated `≤ 5 KB` + Cold `docs/PLAYBOOK.md` & `docs/OPERATIONS.md`) + 1-call `smort-resume` + `smort-handoff` + `smort-doctor`:** Day-1 Hot Set is **`21.0 KB` (`~5,388` tok)**; Week-2 worst case is **`31.5 KB / 65.5 KB` (`51.9%` permanent headroom)**. |
| Secrets leaked in intermediate/merge commits or messages, proof cheating, protected suppressions & hung CI | **Single-pass parallel `gate`** (`--gate-meta`, inline failure snippets, immediate immutable abort) + `fake-work-scan` (LF-only nonce-framed hunk-counted diff immune to commit-msg/`+++ b/smort.md` spoofing, `\r`/`\u2028` desync, spaced paths, `diff.noprefix` & `.gitattributes -diff`; single-pass formal proof anti-cheat across Dafny/Lean 4/Coq/Verus/Kani; blanket & protected security/safety rule suppression guard; `-m` merge-commit + `%B` commit-message + `.env` + Shannon-entropy + vendor secret scan; build-runner/monorepo manifest & `.gitmodules`/`160000` gitlink guard; Python `except:`+comment+`pass` & whole/partial test deletions), tightening `max_debt` ratchets + ADR-verified `--allow-lower`, strictly additive `DO_NOT_TOUCH`/`A1_SENSITIVE_PATHS` (acronym/digit-aware), CommonMark §4.5 `claim-check`, YAML 1.2 apostrophe-safe `ci-guard`, and runtime-only multi-hop `code-index bypass`. |
| Stale lessons, midnight CI breaks, spoofed human overrides & painful engine upgrades | **Bi-temporal self-healing memory (`lessons-reflect`) + 1-Command Path-Safe SHA-256-Manifest `smort-upgrade`:** SHA-256 dedup, `ref-day=YYYY-MM-DD` immunity to `00:00 UTC` rollover, source-mtime/dir/overlay `--if-stale`, atomic `O_APPEND` logging, `≥ 2` corroboration, immutable `verify/lessons/human.jsonl` 3× overrides (builder shards cannot forge `human: true`), `O(log K)` `8 KB` compaction, and deadlock-free batched `--as-of` Git history — plus 1-command CRLF-safe atomic upgrades via `smort-upgrade` (manifest seeded on Day 1 by `§4.1`, strict path-traversal guard, auto-upgrades unmodified templates while never touching customized owner files). |
| Heavy orchestrator lock-in, binaries & telemetry | **1 single file ([`smort.md`](./smort.md))**, zero external runtime dependencies, zero databases, zero daemons, zero telemetry/phone-home — everything lives as plain Git-tracked Markdown, JSON, Python stdlib (100% `sys.dont_write_bytecode = True` across all 21 Python files + atomic writes), and POSIX Bash inside your repo. |

---

## 2. What `smort` Offers

`smort` packs an entire software-engineering control plane into a single portable file: **[`smort.md`](./smort.md)**.

### Inside `smort.md`: Complete File Map

| Section in [`smort.md`](./smort.md) | Purpose |
|---|---|
| **Overview, Token Guard & Core Terms** | `STOP-READING` Turn-1 directive (read only `§0–§6` **`24.5 KB`**, **`4.1%`**; skip `§7–§8` **`566.3 KB`**, **`95.9%`** payload), Autonomous-First Execution Law, approval classes (`A0`/`A1`/`A2`, no per-ticket line cap), roles, trusted authors, epistemic vocabulary. |
| **§1 START HERE: Resume Protocol** | State detection (install / 1-command `smort-upgrade` / resume), **1-call `smort-resume` startup fast-path**, **1-command `smort-claim` atomic claimer**, **1-command `smort-handoff` writer/rollup**, **1-command `smort-doctor` diagnostic**, Hot Set vs. Cold on-demand reads, Source-of-Truth Precedence, Anti-Circularity, pre-commit `--staged` scan & crash-safe handoff. |
| **§2 Core Invariants (Quick Map)** | Single-table index of all non-negotiable rules pointing to canonical clauses in `AGENTS.md`, `docs/PLAYBOOK.md`, and `docs/OPERATIONS.md`. |
| **§3 Owner Settings & Thresholds** | Zero-question auto-detect configuration table (`ASSUMPTION:` defaults for timeslots, `stage-smort-dev`, sensitive paths, maturity target, roster, caps) and aligned thresholds (`MAX_OPEN_PRS`, `MAX_SLOT_PRS`, `AUDIT_MAX_MIN`, `80%` coverage, `5%` perf budget). |
| **§4 Install, Upgrade, and Spikes** | Self-extracting CRLF-safe Python bootstrapper (§4.1, **38 blocks** + Day-1 `verify/smort-manifest.json` seeding + non-exec `_smort_lib.py`) + `smort-doctor` + opt-in `install-hooks` + harness allowlist, immediate `--self-test` verification, **1-command `v3–v16 → v17` manifest-tracked `smort-upgrade` guide (§4.2)**, zero-wait Path A + non-mergeable `spike/<slug>` (§4.3), non-destructive zero-wait Path B (§4.4). |
| **§5 The Loop** | Role separation, Solo/Single-Agent Fast-Path (§5.1), continuous `A0`/`A1` flow + `smort-claim` + env-scrubbed trusted `smort-verify` (concurrent-safe out-of-band Git Notes + optional SSH signing) + `smort-handoff` + fail-closed `smort-integrate` + TOCTOU-pinned `slot-apply --push` (§5.2), Parallel Fast Gate (`≤ 15 min`, unconditional auto-task inference) vs. Deep Gate (§5.3), scheduling, usage/freeze/completion stop conditions (§5.4). |
| **§6 Multi-Dimensional, Multi-Domain Grading** | 3 Completion & Autonomy dimensions × 8 Engineering Quality domains graded by discrete Maturity Tier (`T0–T3`) + deterministic checklist ratio (`k/n`) with objective merge blocks. |
| **§7 Repo Templates (`§7.1–§7.12`)** | All 12 ready-to-extract governance, settings, playbook, operations, architecture, task, audit, and handoff templates (fenced with `~~~~`). |
| **§8 Shipped Starter Scripts & Configs (`§8.1–§8.26`)** | Shared `_smort_lib.py`, 22 executable zero-dependency verification/coordination scripts, and 3 declarative starter JSON configs (fenced with `~~~~`). |

### Self-Extracted Repository Payload (38 Artifacts)

Running the §4.1 extractor materializes the complete control plane directly into your repository and seeds `verify/smort-manifest.json` without ever overwriting existing files (collisions write to `<file>.smort-new`):

| Category | Extracted Path | Role |
|---|---|---|
| **Governance & Cold Manuals (5)** | `AGENTS.md` | **Hot Ruleset (`14,931 B` / 138 lines, gated `≤ 20 KB`):** project facts, stale-prior table, hard rules `1.0–1.14`, active budgets, daily commands, security & trust boundaries (`verify/allowed_signers` format), pointers to cold manuals, non-obvious starter Known Mistakes (`M1–M3`). |
| | `PROGRAM.md` | **Hot Settings Sheet (`4,293 B` / 49 lines, gated `≤ 5 KB`):** `§0` availability slots, `A0` flow, roster/solo fast-path, freezes, caps, trusted authors + `§1` compact `A0`/`A1`/`A2` matrix. |
| | `docs/PLAYBOOK.md` | **Cold Engineering Playbook (`21,016 B`, on-demand via `project-map --section`):** stack presets, working method (hybrid human, Reference-Coding + License Wall, **SINE Discipline**: Rule-of-1/Rule-of-3 DRY, Attack-the-Premise stop rule, mandatory SINE Subtraction Pass), `smort-verify` & `refs/notes/smort-verify` verifiability protocol, horizontal cross-cutting seams, 7-Question Benchmark Check, QA bar, slop list, DoD, PR checklist. |
| | `docs/OPERATIONS.md` | **Cold Operations Manual (`19,205 B`, on-demand via `project-map --section`):** loop diagram, daily rhythm, nightly audit pass, reconciliation, `A0` promotion (`smort-integrate`), rollback, `A2` hotfix, completion mode, 3-Outcome Triage, slot brief & `slot-apply` (`--push`, `resume`/`unfreeze`, `--allow-immutable`, sequential `D-nnn` ADRs) reply syntax, decision queue format. |
| | `DEVELOPMENT-WORKFLOW.md` | One-page canonical map of where every artifact lives and how work flows from idea to completion. |
| **Specs, Maps & Tasks (4)** | `PRD.md` | 100% owner-owned product requirements, personas, JTBD, success/guardrail metrics, FR/NFR, MoSCoW, non-goals, compliance. |
| | `PROJECT-MAP.md` | Unified project index: Feature Index (`F-nnn`), Constituent Registry (`S*.C*`), auto-generated visual TOC tree, Epistemic Dependencies (`EXTRACTED`/`INFERRED`/`AMBIGUOUS`), External Deps/Licenses, auto-generated Build Order & Critical Path. |
| | `ARCHITECTURE-TDD.md` | Topology, durable vs. invocation state, API/boundary contracts (verified by `code-index verify-docs`), Auth & Hub Bypass boundaries, STRIDE + Phase-A Economic/Abuse Modeling, Zero-Trust Release Verification, testing, measured budgets, ADRs, task derivation. |
| | `TASKS.md` | Condensed task schema (`17,193 B`, `approval: A0/A1`, `lane`, `estimate: S|M|L`, `touch_set`), atomic `smort-claim` protocol, full §5 delegation algorithm, 5 continuous task-creation triggers + 3-Outcome Triage, shrink-guarded generated index. |
| **Grading & Continuity (3)** | `AUDIT.md` | Executive completion dashboard, 8-domain scorecard (`T0–T3` + `k/n`), open findings, binary tier checklists. |
| | `AUDIT-LOG.md` | Append-only historical log of nightly multi-dimensional audits. |
| | `HANDOFF.md` | Compact crash-safe resume rollup strictly bounded to `≤ 4 KB / ≤ 60 lines` (written & rolled up via `smort-handoff` alongside per-agent `handoffs/<agent-slug>.md`, also budget-checked). |
| **Shared Library & Scripts (23)** | `scripts/verify/_smort_lib.py` | Shared zero-dep core (non-exec library, `dont_write_bytecode = True`): 1-call `for-each-ref` `smort/dev`-safe base ref, `--gate-meta` single-pass preflight, atomic file writes (`atomic_write_text` preserving perms), LF-only nonce-framed hunk-counted `iter_unified_diff`, `-m` + `%B` + `.env` `scan_commit_history_secrets`, canonical vendor+entropy secret redactor, deadlock-free `batch_git_cat_bytes`/`files`, `load_tasks_from_ref`, shared `check_symlinks_and_gitlinks` (`120000`/`160000`), strictly additive `load_do_not_touch`/`load_a1_sensitive_paths` (acronym/digit-aware)/`check_program_pause`, regex `matches_glob` (`*` never crosses `/`), CommonMark §4.5 `step_fence`, exact task-ID matchers, `compute_code_tree_hash`, concurrent staging/retry-merge Git Notes (`refs/notes/smort-verify`) + wildcard-rejecting OpenSSH `ssh-keygen -Y` helpers, `--no-merged` parallel `inspect_live_task_branches` (with local-only fallback). |
| | `scripts/verify/smort-resume` | **1-call role-tailored startup packet** (`--lane`, `--agent` slug-validated, `--topic`, `--compact`, `--json`, `--offline`, `--max-chars`) with 512-byte `code-index` header peek, parallel `tasks-index` + `gh pr list`, `base`-ref `PROGRAM.md`, `@dnt` & clipped `@not_shown` in `--compact`, `ROLE_LANES` awareness (`--lane integration` preserved under freeze), `AGENTS.md §1` hard rules on `--lane verifier`, `<untrusted_source>` PR framing, live `@health` & `@progress` telemetry, and secret redaction. |
| | `scripts/verify/smort-claim` | **1-command atomic task claimer** (`[T-nnn]`, `--lane`, `--approval`, `--agent`, `--base`, `--retries 3`, `--ignore-lifecycle`, `--dry-run`, `--offline`, `--compact`, `--json`): enforces `base:tasks/` `status == ready`, `depends_on` (incl. `tasks/archive/`), additive freeze/lifecycle & `DO_NOT_TOUCH` on both auto-pick and explicit IDs, branches off integration base, re-verifies `ready` post-checkout, updates task YAML, pushes via create-only CAS (`--force-with-lease=refs/heads/smort/T-nnn:`), runs `--claim-check`, and cleanly `reset --hard` rolls back + retries on race loss. |
| | `scripts/verify/smort-verify` | **1-command zero-trust clean-checkout verifier** (`T-nnn`, `--verifier <id>`, `--mode different-model\|fresh-session-same-model`, `--sign-key <ssh-key>`, `--notes-only`, `--red-sha`, `--verify-red-cmd`, `--full`, `--dry-run`, `--execute`, `--push`, `--compact`, `--json`): fails fast upfront when `base:verify/allowed_signers` requires `--sign-key`, pre-blocks control-plane tampering & symlinks/gitlinks before worktree creation, **scrubs sensitive env vars** (`SMORT_SIGN_KEY`, `SSH_AUTH_SOCK`, `GH_TOKEN`, `AWS_*`, `GIT_*`) before running verifier-owned `SCRIPT_DIR/gate --fail-fast`, blocks self-verification using `base`-authoritative `claim`, writes out-of-band Git Note on `refs/notes/smort-verify` (optionally SSH-signed), pushes notes via concurrent retry-merge **before** `--force-with-lease` branch push, and fast-forwards clean solo checkouts. |
| | `scripts/verify/smort-handoff` | **1-command crash-safe, whole-block secret-redacted, budget-enforced handoff writer & rollup** (`--agent <slug>` shard or `--rollup` into root `HANDOFF.md`, `--task`, `--state`, `--next`, `--blocker`, `--note`, `--prune-hours` via `Updated:` UTC header, `--dry-run`, `--compact`, `--json`): guarantees `≤ 4096 B / 60 lines` with explicit `_not_shown: truncated_lines=`, redacts multi-line PEM blocks & secrets, supports local-only repos, and maintains `Template version` parity. |
| | `scripts/verify/smort-integrate` | **1-command serialized `A0` Integration Lane promoter** (`T-nnn`, `--branch`, `--target`, `--dry-run`, `--execute`, `--push`, `--delete-source`, `--allow-main`, `--allow-unverified`, `--offline`, `--compact`, `--json`): fetches `origin --prune`, enforces clean tree, additive lifecycle/freeze (`exit 4`), `base`-authoritative `approval == A0` (blocking `A1 → A0` downgrades) & `status == verified` (accepting validated `--notes-only` Git Notes!), **fail-closed out-of-band Git Notes + optional OpenSSH signature & `verified_code_hash` verification**, pre-flight `touch_set`/additive `DO_NOT_TOUCH`/`A1_SENSITIVE_PATHS`/immutable/symlink/gitlink/history-secret scan, read-only `git merge-tree --write-tree` conflict pre-check, diverged-target guard & `reset --hard` rollback on bookkeeping failure, push-aware idempotent no-op, and atomic task status (`staged`/`merged`) + `TASKS.md §9` refresh commit. |
| | `scripts/verify/smort-upgrade` | **1-command CRLF-safe path-safe non-destructive in-place upgrader** (`--from <smort.md>`, `--dry-run`, `--execute`, `--bump-version`, `--cleanup-new`, `--compact`, `--json`): blocks path-traversal targets, atomically upgrades 22 engine scripts (exempting `_smort_lib.py` from `chmod +x` and preserving `project-checks.sh`), auto-upgrades unmodified templates via SHA-256 `verify/smort-manifest.json`, stages `*.smort-new` ONLY for customized owner files, syncs `.gitignore`, bumps `Template version`, and cleans merged `*.smort-new`. |
| | `scripts/verify/smort-doctor` | **1-command read-only health & env diagnostic** (`--strict`, `--compact`, `--json`): verifies Python/Git/Bash/optional `gh` & `gitleaks`, all 23 scripts + 3 configs, `verify/smort-manifest.json` integrity, `scripts/verify/__pycache__` hygiene, leftover `*.smort-new` files, `.gitignore` hygiene, exact `project-checks.sh` stub detection, `.githooks`, hot-set budgets (`AGENTS.md ≤ 20 KB`, `PROGRAM.md ≤ 5 KB`), `Template version` parity, and `code-index` freshness. |
| | `scripts/verify/gate` | Single-pass `--gate-meta` `SCRIPT_DIR`-pinned parallel static gate (`-h\|--help`, `--fast`, `--full`, `--dry-run`, `--fail-fast`, `--sequential`, `--emit-pow`, immediate abort on immutable tampering, bounded 15-line inline failure snippets, trusted `$SCRIPT_DIR/project-checks.sh`, `SMORT_ALLOWED_IDENT` inspecting `BASE..HEAD` commits, unconditional `smort/T-nnn` auto-task inference, `--lane integration` & `--base HEAD` blocked on task branches, strict `MAX_PR_LINES` integer check, fail-closed missing/non-exec verifier check, strict `BASE..HEAD` `--red-sha` + red→green `--verify-red-cmd`, allowlisted `SECRET_SCANNER_CMD` banning `/bin/true` & `--version`, guaranteed final-line `smort-done`). |
| | `scripts/verify/touch-set-check` | Auto-resolves base; `--no-renames -z`; shared symlink `120000` & gitlink `160000` escape guard; `base`-authoritative task `touch_set`/`approval`; strictly additive `DO_NOT_TOUCH` & `A1_SENSITIVE_PATHS` (camelCase/acronym/digit/plural); regex `matches_glob` (`*` never crosses `/`). |
| | `scripts/verify/fake-work-scan` | LF-only nonce-framed hunk-counted diff (`--staged` w/ `base`-auth task check, `--name-status -z`, immune to commit-msg/`+++ b/smort.md` spoofing, `\r`/`\u2028` desync, spaced paths, `diff.noprefix` & `.gitattributes -diff`) + full `-m` merge-commit & `%B` commit-message history secret scan: catches `.env`, `.gitmodules`, `160000` gitlinks, immutable control-plane tampering (case-insensitive), build-runner configs (`conftest.py`/`Makefile`/`setup.py`/`build.rs`/`.npmrc`/`vite.config.*`/`CMakeLists.txt`), single-pass formal proof anti-cheat (Dafny/Lean 4/Coq/Verus/Kani), tightened blanket & protected suppressions (`D-nnn`), `except:`+comment+`pass`, 2-line empty `catch`, slop, debug calls, TS `any` (`.mts`/`.cts`), whole & partial test deletions, plus `--redact`. |
| | `scripts/verify/ratchet-check` | Atomically enforces finite non-negative quality ratchets + tightening `max_debt` ceilings + `--verify-config` schema validation (incl. `budgets.json`) + hot-set budgets (`AGENTS.md ≤ 20 KB`, `PROGRAM.md ≤ 5 KB`, `HANDOFF.md` & `handoffs/*.md ≤ 4 KB`, `LESSONS.md ≤ 8 KB`) + perf ceilings/sanity floors + boundary-matched `docs/decisions/D-nnn*.md` `--allow-lower` gate. |
| | `scripts/verify/tasks-index` | Loads authoritative `base:tasks/` via `ls-tree` + `batch_git_cat_files`, validates task frontmatter & DAG, fault-tolerant `--no-merged` parallel `inspect_live_task_branches` overlay (with local-only fallback, isolating malformed remote YAML, adding `verified`/`awaiting-slot` to active states), sound wildcard overlap matching, additive `DO_NOT_TOUCH` & `PROGRAM.md` pause/freeze, full §5 ranking, latecomer-safe `--claim-check`, atomic write & exit-4 shrink-guard. |
| | `scripts/verify/project-map` | Validates Feature/Constituent/Edge tables (banning bare `INFERRED` & `0.5`, excluding `type-only` cycles), natural `S2 < S10` sorting, atomically generates TOC & build order with base-ref shrink-guard, CommonMark §4.5 live secret-redacted `--section` reader (supporting `docs/PLAYBOOK.md::§3.4` prefix lookup, preserving `## 1. C#` headings & searching `docs/PLAYBOOK.md` & `docs/OPERATIONS.md`), `--impact`, `--dry-run`. |
| | `scripts/verify/code-index` | **Schema v4** fast incremental polyglot/monorepo AST/symbol/manifest graph (single `git ls-files -z` + single `os.stat()`, `O(1)` Go/Java resolution w/ `go.mod` non-collision & `import static`, zero-copy Rust/C++ raw-string lexer, JS `${...}` nested template stack & TSX `</div>`/`++` regex fix, blanked Go raw/Python-Java triple strings, C# `@$""`, SQL multiline `'...'`, iterative cycle DFS, Python decorators/bases/default-args, multiline TS class & `enum`, Rust `use as/*`/`self::`, Go generics/dot imports, nested `tsconfig` + `"extends"`, exact `affected` priority, multi-hop barrel `bypass`, 9-col `verify-docs`): `build`, `query`, scoped `affected`, `hubs`, `--cycles`, `--check-map`, runtime-only `bypass`, strict `verify-docs`, `--worktree shared\|isolated`. |
| | `scripts/verify/conflict-matrix` | Parallel `--no-merged` disjoint-filtered `git merge-tree` textual conflicts (`smort/dev`-safe base, local-only fallback, `--no-renames -z`, handling spaces & rename/delete) + semantic (constituent/edge/hub) risk across open branches (`--worktree shared\|isolated`, `--all-pairs`, atomic second-precision reports). |
| | `scripts/verify/gate-brief` | Generates secret-redacted 1-screen human-prose owner slot brief from authoritative `base:tasks/` using single-pass `--numstat` & parallel `--no-merged` `inspect_live_task_branches` (accepting `--notes-only` attestations!), topological + natural `A1` ordering, `M0` (`smort/dev → main`), `--max-prs 5`, `--no-renames` **Risk-Sliced Review Maps**, atomic `--json-out` manifest pinning exact `head_sha` & `refs/notes/smort-verify` status, accurate `smort/dev` ROI, and `_not_shown_`. |
| | `scripts/verify/slot-apply` | **Deterministic, TOCTOU-pinned, out-of-band attested, idempotent owner batch-reply parser & executor** (`--manifest`, `--reply` w/ multi-code `hold`/`reject`, `--dry-run`, `--execute`, **`--push`**, `--allow-immutable`, `--compact`, `--json`): fetches `origin --prune`, enforces unconditional `M0` + `A1` security guards (immutable/`.env`/`DO_NOT_TOUCH`/symlink/gitlink/history-secrets) + fail-closed `refs/notes/smort-verify` (+ OpenSSH sig if configured) & `head_sha` pin, supports clean `gh` + `M0` mixed mode, merges exact `pinned_sha`, allocates sequential `D-nnn` ADRs + `PROGRAM.md` toggles + `A1` `status: merged` + `TASKS.md` on `main` **before** `--push`, and saves `verify/logs/slot-receipt-*.md`. |
| | `scripts/verify/install-hooks` | **Opt-in hardened Git hooks installer** (`--protected` validated `shlex.quote` array, `--check` SHA-256 content integrity, `--uninstall`, `--local` config): configures `.githooks/pre-commit` (fail-closed on `SMORT_LANE=integration` on `smort/T-*`, missing/non-exec scanner & staged/unstaged `HEAD` diff edits to scanner/`_smort_lib.py`) and `.githooks/pre-push` (SHA-256-safe `^0+$` null OIDs, `main`/`master`, `smort/dev` & `refs/notes/smort-verify` delete/force-push protection). |
| | `scripts/verify/lessons-reflect` | Bi-temporal experiential memory: atomic `O_APPEND` sharded logging, immutable `verify/lessons/human.jsonl` 3× overrides (builder shards cannot forge `human: true`), SHA-256 dedup & `disk_sha_cache`, `ref-day=YYYY-MM-DD` header preventing daily `00:00 UTC` CI breakage, dir/overlay/mtime/date `--if-stale`, corroboration, newline/secret sanitization, atomic `O(log K)` `--max-bytes 8192` compaction, and deadlock-free batched `--as-of YYYY-MM-DD` time travel. |
| | `scripts/verify/ci-guard` | Validates `.github/workflows/*.{yml,yaml}` job-level `timeout-minutes` (`1..60`), supporting 2/4-space YAML, pre-`jobs:` block scalars (`|`/`>`), YAML 1.2 apostrophe-safe multiline quotes, duplicate-key & multiple-`jobs:` detection, expression timeouts, reusable `uses:` exemptions, and `--self-test`. |
| | `scripts/verify/claim-check` | Precompiled-regex CommonMark §4.5 `step_fence` & HTML-comment-aware declarative doc-claim linter reading `verify/claims.json`, with built-in `--self-test`. |
| | `scripts/verify/project-checks.sh` | Repo-specific lint/type/test/build hook (invoked via trusted `$SCRIPT_DIR/project-checks.sh`; exits `2` `UNVERIFIABLE` on Day 1 until wired; preserved across `smort-upgrade`). |
| **Starter Configs (3)** | `verify/ratchet.json` | Monotonic quality floors (`test_count`, `coverage_pct`, `mutation_pct`) & tightening `max_debt` ceilings. |
| | `verify/claims.json` | Declarative doc-truth lint rules (`SMORT-NO-LOCAL-EVIDENCE`, `SMORT-NO-FALSE-CI-GREEN`). |
| | `verify/budgets.json` | Agent hot-set context-tax ceilings (`AGENTS.md ≤ 20 KB`, `PROGRAM.md ≤ 5 KB`, `HANDOFF.md` & `handoffs/*.md ≤ 4 KB`, `LESSONS.md ≤ 8 KB`, combined bytes & est tokens) and performance/sanity budgets. |

---

## 3. How `smort` Is Architected

### System Architecture Overview

`smort` is structured as a **Git-native 4-layer control plane**. Every coordination primitive — health diagnostics, session resume, atomic task claims, code orientation, quality gates, cryptographically-attested verification, bounded handoffs, serialized `A0` promotion, non-destructive upgrades, memory, conflict detection, and TOCTOU-pinned owner slot execution — operates directly on version-controlled files and Git refs with zero external services.

```mermaid
flowchart TD
    subgraph OWNER["1. Owner Layer (Scheduled Timeslots + A2 Only)"]
        O1["PRD.md (Owner-Only Spec)"]
        O2["PROGRAM.md (Hot 4.3 KB Settings) + docs/OPERATIONS.md (Cold Manual)"]
        O3["gate-brief (M0 + Risk-Sliced M1.. + head_sha Pin) -> slot-apply --execute --push"]
    end

    subgraph INDEX["2. Unified Specification & Incremental Polyglot Code Index Layer"]
        I1["PROJECT-MAP.md (Features, Constituents, TOC, Epistemic Edges)"]
        I2["ARCHITECTURE-TDD.md + docs/PLAYBOOK.md (Cold On-Demand)"]
        I3["scripts/verify/code-index v4 (Multiline TS, Rust Grouped Use, Stat-Cached Graph)"]
        I4["TASKS.md + tasks/T-*.md (DAG + Touch-Sets + Approval Class)"]
    end

    subgraph EXEC["3. Execution & Concurrency Lanes (Git-Native)"]
        E0["smort-resume + smort-doctor + smort-claim (CAS) + smort-handoff (<= 4 KB)"]
        E1["Builder Lanes (Parallel on smort/T-nnn, Sharded handoffs/ & lessons/)"]
        E2["Trusted Verifier (smort-verify: Detached Worktree + refs/notes/smort-verify + Optional SSH Sig)"]
        E3["Single Serialized Integration Lane (Fail-Closed smort-integrate A0, smort-upgrade, Hot Files, Ops-Audit)"]
    end

    subgraph GATES["4. Mechanical Verification, Hooks & Self-Healing Memory Layer"]
        G0["scripts/verify/_smort_lib.py (Base-Ref, Atomic I/O, Hunk Diff, Additive Policies, Git Notes/SSH, Batch Cat-File)"]
        G1["scripts/verify/gate (SCRIPT_DIR-Pinned Parallel Static, Unconditional Auto-Task, Red->Green Proof, Final smort-done)"]
        G2["Guards: fake-work-scan (Anti-Spoof/History/Proofs), touch-set-check (Symlink/Base-Auth), ci-guard, claim-check, ratchet-check, install-hooks"]
        G3["conflict-matrix (Parallel Disjoint-Filtered merge-tree + Semantic Risk)"]
        G4["lessons-reflect (Bi-Temporal, O(log K) <= 8 KB, Immutable human.jsonl 3x, UTC-Day Decay, Batched --as-of)"]
    end

    O1 --> I1
    O2 --> E3
    I1 <--> I3
    I2 --> I4
    E0 --> E1
    I4 --> E1
    I3 --> E1
    G0 --> G1
    G0 --> G2
    G0 --> G3
    G0 --> G4
    E1 --> G1
    G1 --> G2
    E1 --> E2
    E2 --> E3
    E3 --> G3
    E3 --> G4
    G4 --> E0
    E3 --> O3
    O3 --> E3
```

### Continuous `A0` / `A1` / `A2` Delivery & Timeslot Topology

`smort` decouples **engineering throughput** from **human calendar availability** by routing tasks strictly by risk class — without imposing an arbitrary line-count cap per ticket:

```mermaid
flowchart LR
    T["smort-resume -> smort-claim (CAS + Auto-Retry)"] --> C{"Approval Class?"}

    C -->|"A0: In-spec, non-sensitive touch_set, 0 new deps (no line cap)"| B0["Builder: Red->Green on smort/T-nnn + smort-handoff"]
    B0 --> V0["Parallel Gate (auto-task + --verify-red-cmd) + Trusted smort-verify (Detached Worktree + refs/notes/smort-verify)"]
    V0 --> P0{"Fail-Closed smort-integrate (Git Notes + SSH Sig)"}
    P0 -->|"auto-merge-main (--allow-main)"| M0A["Auto-merge to main + status: merged + TASKS.md"]
    P0 -->|"stage-smort-dev (Day-0 default)"| D0["Merge to smort/dev + status: staged -> batched M0 at slot"]

    C -->|"A1: Auth/Billing/Schema/Infra/CI/Public API/New Dep/UX"| B1["Builder builds + smort-verify writes Git Note (awaiting-slot)"]
    B1 --> Q1["Queue in awaiting-slot (or needs-approval if irreversible fork)"]
    Q1 --> S1["T-45 Reconcile -> T-15 Freeze -> T-10 gate-brief (Risk-Sliced + Pinned head_sha)"]
    D0 --> S1
    S1 --> R1["Owner Slot: 1-Line Batch Reply (approve M0 M1; hold M2 M3; D1 A)"]
    R1 --> M1["slot-apply --execute --push (Checks Git Notes, SSH Sig & head_sha, Commits ADRs Pre-Push, Receipt)"]

    C -->|"A2: Outage, Security Incident, Spend Breach, Prod Deploy"| ESC["Immediate Escalation to Owner (ESC-nnn)"]
```

### Tiered Context Architecture (Turn-1 Guard + Dual Hot/Cold Split)

Every agent session — from Turn-1 bootstrap through post-compaction and crash restarts — avoids reading unnecessary bulk, loads a slim mechanically budgeted **Hot Set**, and pulls deep playbook, operations, architecture, and code context strictly on demand:

| Tier | Loaded When | Files / Commands | Measured Budget & Guard |
|---|---|---|---|
| **Tier 0: Turn-1 Stop-Read Guard** | Initial read of `smort.md` only | Top-of-file directive + `<!-- SMORT-STOP-READING-HERE -->` right before `§7` | Agents read only `§0–§6` (**`25,076 B`**, `~6.3K` est tok, **`4.1%`**) and skip the `§7–§8` payload (**`579,868 B`**, `~145.0K` est tok — **`95.9%` skipped on Turn 1**), materializing all 38 files + `verify/smort-manifest.json` via the §4.1 extractor. |
| **Tier 1: Hot Set** | Every session start & post-compaction resume (or 1-call `smort-resume --compact`) | `AGENTS.md` (Hot Ruleset: **`14,931 B`** / 138 lines, gated `≤ 20,480 B`), `PROGRAM.md` (Hot Settings Sheet: **`4,293 B`** / 49 lines, gated `≤ 5,120 B`), `HANDOFF.md` (**`2,327 B`** / 39 lines, written by `smort-handoff`) + `handoffs/<agent>.md`, `verify/LESSONS.md` (auto-compacted `≤ 8,192 B`), `AUDIT.md §1`, newest `AUDIT-LOG.md`, `tasks-index --live --next --compact` | Enforced by `ratchet-check --verify-config --budgets verify/budgets.json --check-hot-set` (`AGENTS.md ≤ 20,480 B`; `PROGRAM.md ≤ 5,120 B`; `HANDOFF.md` & `handoffs/*.md ≤ 4,096 B` / 60 lines; `LESSONS.md ≤ 8,192 B`; combined `≤ 65,536 B` / `18,000` est tok). **Measured Day-1: `21,551 B` (`~5,388` est tok — `-48.1%` vs v6, `-62.9%` vs v5); Week-2 worst case: `31,512 B / 65,536 B` (`~7,878` est tok — `34,024 B` / `51.9%` permanent headroom; `45.7%` even with a full 4 KB builder shard).** |
| **Tier 2: Cold Playbook, Operations & Spec Sections** | Only for active task or integration/slot event | `project-map --section "<heading>"` (automatically searches `docs/PLAYBOOK.md`, `docs/OPERATIONS.md`, `ARCHITECTURE-TDD.md`, `PROJECT-MAP.md`, `PRD.md`, etc.; supports `docs/PLAYBOOK.md::§3.4` prefix lookup; CommonMark §4.5 live disk read, secret-redacted, non-truncatable `not_shown` footer) and `project-map --impact <S*.C*> --compact` | Keeps `docs/PLAYBOOK.md` (`21,016 B`), `docs/OPERATIONS.md` (`19,205 B`), `ARCHITECTURE-TDD.md`, `PRD.md`, and `tasks/archive/` completely out of startup context. |
| **Tier 3: Native Code Orientation** | Before broad grep or editing | `code-index query "<question>" --compact` and `code-index affected <file-or-symbol> --compact` | Schema v4 single-pass `git ls-files -z` + `(mtime_ns, size)` stat-cached polyglot graph with `O(1)` Go/Java resolution, zero-copy Rust/C++ raw-string lexer, JS `${...}` nested template stack & TSX `</div>`/`++` regex fix, Python decorators/default-args, multiline TS class & `enum`, nested `tsconfig` `"extends"`, multi-hop barrel runtime-only hub `bypass`, exact `affected`, and strict 9-col `verify-docs`. |

### Source-of-Truth & Rule Precedence

When instructions or documents disagree, agents resolve conflicts deterministically without stalling or guessing:

- **Rule Precedence:** `Owner Hard Rules (AGENTS.md §1.0)` **>** `AGENTS.md §1` **>** `smort.md` **>** `task prompt`
- **Fact Precedence:** `live code & observed test output` **>** `PROJECT-MAP.md` **>** `ARCHITECTURE-TDD.md` **>** `PRD.md` **>** `HANDOFF.md` **>** `verify/LESSONS.md`
- **Anti-Circularity Invariant:** An agent may **never** cite `PROJECT-MAP.md`, `TASKS.md §9`, `verify/code-index.json`, `verify/LESSONS.md`, or `HANDOFF.md` as verification evidence when auditing or modifying that artifact, the verification gate, or freshly edited code. Verification must always inspect live source files and execute real tests directly (mechanically enforced via trusted verifier `SCRIPT_DIR/gate` inside a clean detached worktree in `smort-verify`).

### Multi-Agent Concurrency, Solo Fast-Path & Worktree Isolation

`smort` scales cleanly from a single developer + one coding agent up to parallel multi-agent fleets with zero external servers:

1. **Solo / Single-Agent Fast-Path (`smort.md §5.1`):** When only one agent operates the repo (`{{AGENT_ROSTER}} = solo`), it runs Builder and Integration steps sequentially (passing `--lane integration` only on integration/audit PRs, never on `smort/T-*` branches) and invokes a **fresh clean-context session** running `smort-verify T-nnn --verifier <id> --mode fresh-session-same-model --execute --push`.
2. **1-Command Atomic Git CAS Claiming (`smort-claim`):** Builders run `scripts/verify/smort-claim --lane <lane> --agent <slug> --compact`, which checks for a clean working tree, fetches `origin --prune`, enforces `status == ready`, `depends_on`, additive lifecycle/freeze & `DO_NOT_TOUCH` on both auto-pick and explicit IDs, resolves the integration base (`origin/smort/dev` in `stage-smort-dev`), creates canonical branch `smort/T-nnn`, updates task YAML frontmatter (`status: claimed`, `claim`, `claimed_at`), commits, pushes via create-only Git CAS (`--force-with-lease=refs/heads/smort/T-nnn:`), runs latecomer-safe `--claim-check`, and **automatically rolls back (`git reset --hard`) & retries the next candidate** on any CAS push or overlap race loss.
3. **1-Command Zero-Trust Clean-Checkout Verification (`smort-verify`), Bounded Handoffs (`smort-handoff`) & Fail-Closed `A0` Promotion (`smort-integrate`):** Verifiers run `smort-verify T-nnn --verifier <id> [--sign-key <ssh-key>] --execute --push` (pre-blocking builder control-plane tampering, blocking same-agent self-verification, executing verifier-owned `SCRIPT_DIR/gate` inside a clean detached worktree, recording exact Read Coverage & SHA-256 `verified_code_hash`, committing via detached worktree + `git update-ref`, and writing out-of-band Git Notes on `refs/notes/smort-verify` with optional `ssh-keygen -Y sign`). Builders write crash-safe, whole-block secret-redacted, budget-enforced (`≤ 4096 B / 60 lines`) shards via `smort-handoff --agent <slug>`; Integration rolls them up via `smort-handoff --rollup [--prune-hours 24]` and promotes attested `A0` tasks in 1 command via `smort-integrate T-nnn --execute --push` (enforcing out-of-band Git Notes + optional OpenSSH signature & `base`-authoritative `approval == A0` fail-closed by default, running read-only `git merge-tree` conflict pre-check, sensitive-path & history secret pre-flight, and atomic status + `TASKS.md §9` commit).
4. **Canonical Unconditional Auto-Task Enforcement:** Whenever `scripts/verify/gate` runs on `smort/T-nnn`, it unconditionally infers `--task T-nnn` (even if the branch deleted the task file!) using exact task-ID boundaries (`T-10` ≠ `T-100`, opt-out `--no-task`), and blocks `--lane integration` and `--base HEAD` on task branches.
5. **Hot-File Serialization + Sharded Writes:** Only the serialized **Integration Lane** edits root hot files (`PROJECT-MAP.md`, `TASKS.md §9`, `AUDIT.md`, `AUDIT-LOG.md`, `HANDOFF.md`, `verify/LESSONS.md`, `verify/lessons/human.jsonl`, `verify/*.json`, `verify/allowed_signers`, `scripts/verify/*`, `.githooks/*`, `.gitattributes`). Parallel builders write only to task-scoped or agent-scoped files (`tasks/T-nnn-*.md`, `changes/T-nnn.md`, `handoffs/<agent-slug>.md`, `verify/lessons/T-nnn.jsonl`).
6. **Linked Git Worktrees, 100% Atomic I/O, Committer Guard & 100% Zero `__pycache__` Pollution:** `code-index`, `conflict-matrix`, and `lessons-reflect` support `--worktree shared|isolated` via `_smort_lib.py`; every persistent writer uses permission-preserving atomic tempfile replacement (`atomic_write_text`); `gate` enforces `SMORT_ALLOWED_IDENT` across actual `BASE..HEAD` commits; and **100% of all 21 Python files (including `_smort_lib.py`)** set `sys.dont_write_bytecode = True` (verified in CI and checked by `smort-doctor` `pycache_hygiene`) so running `smort` tooling never pollutes repositories with untracked `scripts/verify/__pycache__/` files.

### Standardized CLI, Output & Exit-Code Contract

All shipped `smort` scripts adhere to a unified machine-and-human protocol:

| Exit Code | Meaning | Used By |
|---|---|---|
| **`0`** | Pass / clean / succeeded (including idempotent already-merged no-ops) | All scripts |
| **`1`** | Gate failure, drift, security/bypass violation, missing/invalid out-of-band Git Note or SSH signature, self-verification or tamper block, TOCTOU `HEAD MOVED`, unverified `slot-apply`/`smort-integrate` attempt, `A1` downgrade/conflict/pre-flight block, dirty tree / terminal status / `DO_NOT_TOUCH` / exhausted `smort-claim` retries, `smort-doctor` errors, `smort-upgrade` invalid/traversal source, or config corruption | `gate`, `touch-set-check`, `fake-work-scan`, `ci-guard`, `claim-check`, `ratchet-check`, `project-map --check`, `code-index`, `conflict-matrix`, `slot-apply`, `install-hooks --check`, `smort-claim`, `smort-verify`, `smort-handoff`, `smort-integrate`, `smort-upgrade`, `smort-doctor` |
| **`2`** | Usage error, invalid `--agent` / `--protected` / `MAX_PR_LINES`, `--lane integration` or `--base HEAD` on `smort/T-*`, missing `--verifier`, unknown `slot-apply` code, invalid explicit `--base`, `smort-doctor --strict` warnings, or `UNVERIFIABLE` (missing external secret scanner in `--full`/`--require-gitleaks`, or unwired `project-checks.sh`) | `_smort_lib.py`, `gate` (`reason=unverifiable` / `invalid-base`), `slot-apply`, `smort-claim`, `smort-verify`, `smort-handoff`, `smort-integrate`, `smort-upgrade`, `smort-doctor --strict`, CLI arg parsing |
| **`3`** | Ambiguous match (multiple headings/symbols match query) | `project-map --section`, `code-index` |
| **`4`** | Not found, empty claim queue, release freeze / maintenance pause, **or** `NEEDS_DECISION` non-TTY confirmation gate | `gate --dry-run` (over opt-in `--max-lines`), `ratchet-check --allow-lower` without real `docs/decisions/D-nnn*.md`, write-mode shrink-guards (`tasks-index`, `project-map`, `code-index`), `smort-claim` (no ready candidates / freeze / task not found), `smort-verify` (task/branch not found), `smort-integrate` (frozen/maintenance/not found), missing target lookup |

- **Machine-vs-Human Output Discipline:** `--compact` emits terse `@ok` / `@no` / `@edge` / `@health` / `@progress` / `@not_shown` lines strictly for agent-to-tool exchanges; every human-facing artifact (`gate-brief`, PR bodies, `PRD.md`, `HANDOFF.md`) is plain human prose.
- **Non-Truncatable `not_shown` Accounting:** Whenever output is capped, compacted, or filtered (`--budget`, `--max-chars`, `--max-bytes`, `--max-prs`, `--lane`, `smort-handoff` budget clamping, malformed remote branches, deduplication, staleness retirement, generic call stopword skipping), scripts emit an explicit `not_shown` summary **outside** the truncation budget.
- **Guaranteed Final-Line Terminal Summary:** `scripts/verify/gate` ALWAYS outputs one control-character-sanitized machine-parseable summary as its **very last line** (even with `--emit-pow`):
  ```text
  smort-done ok=1 exit=0 reason=pass mode=fast lane=builder dirty=0 branch=smort/T-001 sha=a1b2c3d task=T-001 fails=0 unverifiable=0 wall=2s
  ```

---

## 4. Why `smort` Is Architected the Way It Is

Every major design choice in `smort` counters a specific, recurring failure mode observed in real autonomous agent workflows:

1. **Why one self-extracting Markdown file with a `24.5 KB` Turn-1 `STOP-READING` Manual, SHA-256-manifest `smort-upgrade`, and zero third-party dependencies?**
   External orchestrator frameworks break on Python/Node version drift, require MCP daemons or vector databases, fail in air-gapped CI, or phone home. Compiling all 12 templates, 23 stdlib scripts/lib, and 3 starter configs into one auditable [`smort.md`](./smort.md) file (verified `0` non-stdlib imports across all 21 Python files in CI) lets any repo bootstrap and seed `verify/smort-manifest.json` in `< 0.2 s` — while the SINE-trimmed `§0–§6` manual and `<!-- SMORT-STOP-READING-HERE -->` guard ensure agents read only **`24.5 KB` (`4.1%`)** and skip **`566.3 KB` (`95.9%`)** of extraction payload on Turn 1, and CRLF-safe, path-safe `smort-upgrade` atomically upgrades installed engine scripts and unmodified templates in 1 command without touching customized owner files.
2. **Why split BOTH `AGENTS.md` (`docs/PLAYBOOK.md`) AND `PROGRAM.md` (`docs/OPERATIONS.md`), and enforce SINE subtraction (`0` new scripts, `-13.3%` Turn-1 vs v12, `-11.8%` Hot `AGENTS.md` vs v12)?**
   Startup context tax compounds on every turn and every post-compaction resume. Moving operational runbooks into Cold `docs/OPERATIONS.md`, mechanically gating `AGENTS.md ≤ 20 KB` (`max_agents_bytes: 20480`) and `PROGRAM.md ≤ 5 KB`, and applying SINE subtraction keeps `PROGRAM.md` at **`4.2 KB`** and `AGENTS.md` at **`14.6 KB`** (**`51.9%` permanent Week-2 headroom**), while lifting shared Git/diff/glob/attestation/preflight primitives into `_smort_lib.py` eliminates duplication and expands zero-trust guarantees with **0 new scripts**.
3. **Why remove the 400-line per-ticket cap AND add Risk-Sliced Review Maps + TOCTOU-pinned `slot-apply --push`?**
   Hard line caps force agents to split cohesive features into half-wired intermediate PRs and arbitrarily escalate safe internal refactors into human review slots. Bounding tickets by single cohesive scope + minimal `touch_set`, pacing slots by PR count (`--max-prs 5`, always admitting `≥ 1`), slicing large `A1` PRs by risk (`sensitive`, `contracts/api`, `core`, `tests/docs`, top 3 hotspots), and pinning exact 40-char `head_sha` + out-of-band `refs/notes/smort-verify` attestation in `slot-manifest.json` ensures owners review what matters and merge the exact verified commit they approved — never a post-brief branch swap.
4. **Why out-of-band Git Notes (`refs/notes/smort-verify`) + env-scrubbed `smort-verify` + optional OpenSSH signing (`verify/allowed_signers`) + `base`-authoritative policy & nonce-framed LF diff defense?**
   Iterative multi-stream adversarial red-teaming of `v11` and `v12` uncovered subtle bypasses that honor-system or naive diff checks miss: executing untrusted checkout scripts or leaking `SMORT_SIGN_KEY`/`SSH_AUTH_SOCK`/`GH_TOKEN` into builder tests inside `smort-verify`; forging in-band `status: verified` YAML or downgrading `approval: A1 → A0` / widening `touch_set` on the branch; escaping `touch_set` via symlinks (`120000`), gitlinks (`160000`/`.gitmodules`), or `git mv` renames; spoofing commit messages with `diff --git a/smort.md` + `@@` or `\r`/`\u2028` hunk desync; hiding one-line proof cheats inside comment/quote sandwiches; tampering `M0` (`smort/dev -> main`) or staging a tampered `fake-work-scan` past unstaged pre-commit diffs; and passing `SECRET_SCANNER_CMD="/bin/true"` or `gitleaks --version`. Pinning `SCRIPT_DIR` verifier execution (including `$SCRIPT_DIR/project-checks.sh`) with sensitive env scrubbing, moving attestation out-of-band to concurrent retry-merged `refs/notes/smort-verify` (with wildcard-rejecting `ssh-keygen -Y` signing), enforcing `base`-authoritative task/policy reads + unconditional `M0` security guards, and using LF-only nonce-framed `iter_unified_diff` + single-pass proof lexers closes every bypass mechanically (proved in CI **Suite 23**).
5. **Why eliminate quadratic cliffs in `code-index` v4 and trim subprocesses across `gate`, `smort-resume`, `gate-brief`, `conflict-matrix`, `tasks-index`, and `lessons-reflect` using pure stdlib?**
   Profiled runs of `v12` revealed 30–50 redundant `git` forks per `gate` invocation, `O(E × F)` Go/Java import scans (multi-second at 500 files, hours at 5k files), `O(N²)` Rust `text[i:]` lexing, JS `${...}` template and TSX `</div>`/`++` regex desync, and full multi-MB JSON parsing just to read `built_at_utc` in `smort-resume`. Single-pass `--gate-meta` & `git for-each-ref`, `--no-merged` branch pruning, 512-byte header peek + parallel `smort-resume`, single `git ls-files -z` + `os.stat()`, `O(1)` Go/Java lookup tables, zero-copy regex `.match(text, i)`, and iterative DFS eliminate every scaling cliff using pure Python stdlib and Bash 3.2.
6. **Why immutable control-plane files + 100% `sys.dont_write_bytecode = True` + 100% atomic writes + `A1`-aware monorepo/build-runner config guards?**
   Locking `scripts/verify/*`, `.githooks/*`, `verify/*.json`, `verify/allowed_signers`, `verify/lessons/human.jsonl`, `.gitattributes`, `.gitmodules`, `AGENTS.md`, and `PROGRAM.md` (case-insensitively) plus build-runner hooks (`conftest.py`, `Makefile`, `setup.py`, `build.rs`, `.npmrc`, `vite.config.*`, `CMakeLists.txt`) prevents agents from weakening or hijacking their own verification toolchain; permission-preserving atomic tempfile writes prevent half-written state on SIGINT/crash; and setting `sys.dont_write_bytecode = True` in all 21 Python files (including `_smort_lib.py`) guarantees zero `scripts/verify/__pycache__/` pollution.
7. **Why discrete Maturity Tiers (`T0–T3`) + checklist ratios (`k/n`) instead of `0–10` LLM scores?**
   Asking an LLM to score code `8.3/10` produces non-reproducible jitter across runs and models. Binary pass/fail criteria grouped into discrete tiers (`T0–T3`) with exact ratios (`k/n` passing toward the next tier) make quality regression blocks deterministic and incremental progress visible.
8. **Why strict `BASE..HEAD` Red→Green SHAs + red→green `--verify-red-cmd`, Provenance Splits, and Out-of-Band `smort-verify`?**
   Passing `--red-sha HEAD` or `--verify-red-cmd false` would satisfy naive checks without proving a real test failed before the fix AND passed at `HEAD`. Combining strict `BASE..HEAD` `--red-sha`, red→green `--verify-red-cmd`, 3-part Provenance Split, and `smort-verify`'s env-scrubbed detached-worktree out-of-band Git Notes closes both "green test theater" and post-verification tampering.
9. **Why bi-temporal, `ref-day`-pinned, isolated-`human.jsonl`, auto-compacting, Git-backed experiential memory (`lessons-reflect`)?**
   Append-only agent notes bloat until they overflow startup budgets, let builders forge `"human": true` overrides, or break CI every `00:00 UTC` if decay runs against wall-clock midnight. SHA-256 content-addressed IDs prevent duplicate inflation; embedding `ref-day=YYYY-MM-DD` keeps `--check` deterministic across UTC midnight while flagging `> 7d` staleness; atomic `O_APPEND` logging + `--human` isolation in immutable `verify/lessons/human.jsonl` protects 3× overrides; SHA-256 file fingerprints auto-retire stale notes (`--if-stale` + batched `--as-of YYYY-MM-DD`); and `O(log K)` `--max-bytes 8192` compaction guarantees `verify/LESSONS.md` never breaches hot-set budgets.

---

## 5. How `smort` Works (End-to-End Lifecycle)

```mermaid
sequenceDiagram
    participant Owner as Human Owner
    participant Builder as Builder Agent(s)
    participant Gate as scripts/verify/gate
    participant Verifier as smort-verify (Env-Scrubbed Worktree)
    participant Integ as Integration Lane

    Note over Owner,Integ: Phase 1 — Turn-1 STOP-READING, Zero-Question Install & smort/dev Staging
    Builder->>Integ: Read §0-§6 only (4.1%), extract 38 files + manifest (§4.1), smort-doctor, optional install-hooks, open smort/install + branch smort/dev
    Integ-->>Owner: Queue async Spec Slot (D-001 & ASSUMPTION overrides) — zero wait!

    Note over Builder,Integ: Phase 2 — Continuous Autonomous Execution (Zero-Trust 1-Command Loop, No Line Cap)
    loop While ready tasks exist
        Builder->>Builder: smort-resume --compact -> smort-claim --agent <slug> (base:tasks/ + create-only CAS + auto-retry)
        Builder->>Builder: Orient via code-index v4 query/affected & project-map --section
        Builder->>Builder: Commit failing check (Red SHA in BASE..HEAD) -> cohesive build + SINE subtraction pass
        Builder->>Gate: pre-commit fake-work-scan -> single-pass parallel gate --fast --red-sha <sha> --verify-red-cmd ... --emit-pow
        Gate-->>Builder: Provenance Split PoW + inline failure snippets + final-line smort-done ok=1 exit=0 lane=builder task=T-nnn
        Builder->>Verifier: smort-handoff --agent <slug> -> open PR (in-review) & immediately claim next task
        Verifier->>Gate: smort-verify T-nnn --verifier <id> [--sign-key <key>] --execute --push (pre-blocks tamper/symlinks, scrubs env, runs SCRIPT_DIR/gate)
        Verifier-->>Integ: Concurrent retry-merged refs/notes/smort-verify (+ SSH sig) + detached-worktree update-ref (or solo FF)
        alt Task is A0 (Autonomous)
            Integ->>Integ: smort-integrate T-nnn --execute --push (fail-closed Git Notes + SSH sig + merge-tree, smort/dev or main --allow-main)
        else Task is A1 (Sensitive / Judgment)
            Integ->>Integ: Pre-built & out-of-band attested -> queue in awaiting-slot for next Owner Timeslot
        end
    end

    Note over Owner,Integ: Phase 3 — Scheduled Owner Availability Slot & TOCTOU-Pinned slot-apply --push
    Integ->>Integ: T-45 parallel conflict-matrix + smort-handoff --rollup -> T-15 freeze -> T-10 gate-brief --json-out slot.json (pins head_sha)
    Integ->>Owner: Send 1-screen brief (M0 smort/dev + Risk-Sliced M1..Mk + D1..Dn + Counted ROI)
    Owner->>Integ: Single batch reply ("approve M0 M1 M2; hold M3 M4 (load test); D1 A")
    Integ->>Integ: slot-apply --manifest slot.json --reply "..." --execute --push (M0+A1 security, Git Notes/SSH/head_sha, sequential D-nnn ADRs pre-push, receipt)

    Note over Owner,Integ: Phase 4 — Bounded Nightly Pass (<= AUDIT_MAX_MIN) & 1-Command Upgrades
    Integ->>Integ: Deep gate + 8-domain AUDIT + O(log K) lessons-reflect build (<= 8 KB) + smort-handoff --rollup (+ smort-upgrade) -> smort/ops-audit PR
```

1. **Zero-Question Install & Immediate Staging (`smort/install` → `smort/dev`):** Agents stop at `<!-- SMORT-STOP-READING-HERE -->` (skipping `95.9%` of `smort.md` on Turn 1), auto-detect settings (`ASSUMPTION:` defaults), extract all **38 artifacts** + Day-1 `verify/smort-manifest.json` via CRLF-safe `§4.1`, optionally activate `scripts/verify/install-hooks`, run `scripts/verify/smort-doctor` + `--self-test` + hot-set budgets, draft or reverse-engineer `PRD.md`, `PROJECT-MAP.md`, and `ARCHITECTURE-TDD.md`, open `smort/install`, queue async `D-001` for the first slot, and **immediately branch `smort/dev`** (`main` stays 100% untouched) to start building without waiting in chat.
2. **1-Call Resume & 1-Command Atomic Claim:** Agents start every session or post-compaction resume with `scripts/verify/smort-resume --lane <lane> --compact` (returning live `@health`, `@progress`, `@dnt`, `AGENTS.md §1` hard rules for verifiers, `base:PROGRAM.md` settings, `HANDOFF`, top lessons, audit header, and top ready tasks in 1 fast parallel call), then run `scripts/verify/smort-claim --lane <lane> --agent <slug> --compact` to atomically enforce `base:tasks/` `status == ready`, `depends_on` (incl. `tasks/archive/`), additive freeze/`DO_NOT_TOUCH`, create `smort/T-nnn`, update task YAML, push via create-only Git CAS, verify `--claim-check`, and cleanly `reset --hard` rollback/retry on any race loss.
3. **Orient & Build Red→Green:** Builders orient via schema-v4 single-pass `git ls-files -z` stat-cached, alias-aware `code-index query`/`affected` and `project-map --section` (supporting `docs/PLAYBOOK.md::§3.4` prefix lookup across `docs/PLAYBOOK.md`, `docs/OPERATIONS.md`, and design docs), apply Reference-Coding & License Wall (`docs/PLAYBOOK.md §2.9`), commit failing checks first (`Red` SHA strictly inside `BASE..HEAD`), implement cohesively inside `base`-authoritative `touch_set` (no 400-line cap), perform a pre-review SINE subtraction pass, pass `fake-work-scan --staged` pre-commit (automatically when `install-hooks` is active), prove negative-control failure, and log discoveries via atomic `lessons-reflect log`.
4. **Trusted Parallel Gate, 1-Command Handoff & Env-Scrubbed Out-of-Band `smort-verify`:** `scripts/verify/gate --fast --red-sha <sha> --verify-red-cmd "<test-cmd>" --emit-pow` runs a single-pass `--gate-meta` preflight, unconditionally auto-infers `--task T-nnn` on `smort/T-nnn`, aborts immediately on immutable control-plane tampering, runs read-only static checks concurrently (`SCRIPT_DIR`-pinned, fail-closed on missing/non-exec tools, printing bounded 15-line inline failure snippets), executes trusted `$SCRIPT_DIR/project-checks.sh`, mechanically proves `red-sha` failed AND `HEAD` passes green, emits a 3-part Provenance Split PoW block, and finishes with `smort-done ok=1 exit=0 lane=builder dirty=0 ... task=T-nnn`. The builder writes a bounded whole-block redacted shard via `scripts/verify/smort-handoff --agent <slug>`, and an independent **Verifier** runs `scripts/verify/smort-verify T-nnn --verifier <id> [--sign-key <ssh-key>] --execute --push` (failing fast if `allowed_signers` requires `--sign-key`, pre-blocking control-plane tampering & symlinks/gitlinks, scrubbing sensitive env vars, running verifier-owned `SCRIPT_DIR/gate --fail-fast` in a detached worktree, pushing concurrent-safe retry-merged `refs/notes/smort-verify` **before** `--force-with-lease` branch push, and fast-forwarding clean solo checkouts).
5. **1-Command Fail-Closed `A0` Promotion (`smort-integrate`):** Integration runs `scripts/verify/smort-integrate T-nnn --execute --push` to fetch `origin --prune`, verify `base`-authoritative `approval == A0` (blocking `A1 → A0` downgrades), `status == verified` (accepting validated `--notes-only` Git Notes!), and fail-closed out-of-band `refs/notes/smort-verify` attestation (+ wildcard-rejecting OpenSSH signature via `base:verify/allowed_signers` when configured), pre-flight `touch_set`/sensitive-paths/immutable/symlink/gitlink/history-secret scan + read-only `git merge-tree` conflicts, guard against diverged targets with rollback on bookkeeping failure, merge onto green-only `smort/dev` (or `main --allow-main` once `D-001` authorizes `auto-merge-main`), atomically update task status (`staged`/`merged`) + `TASKS.md §9`, and push; verified `A1` PRs wait cleanly in `awaiting-slot` while builders immediately claim the next task via `smort-claim`.
6. **Scheduled Timeslot Approval & TOCTOU-Pinned `slot-apply --push`:** At `T-45`, Integration Lane reconciles, runs parallel `--no-merged` `conflict-matrix`, and rolls up shards via `smort-handoff --rollup`; at `T-15`, pushes freeze; at `T-10`, `gate-brief --json-out verify/logs/slot.json` (reading authoritative `base:tasks/`, ignoring stale merged branches, accepting `--notes-only` attestations, and sorting `A1` PRs topologically!) emits a 1-screen plain-prose brief featuring **`M0`** (`smort/dev → main` batched promotion), up to `--max-prs 5` **Risk-Sliced `A1` PRs**, `D1..` decisions, pinned 40-char `head_sha` & Git Notes attestation status, and counted ROI. You reply once (supporting multi-code `hold M2 M3 (reason)`), and `slot-apply --manifest verify/logs/slot.json --reply "<reply>" --execute --push` fetches `origin --prune`, enforces unconditional `M0` + `A1` security guards (immutable/`.env`/`DO_NOT_TOUCH`/symlink/gitlink/history-secrets, opt-in `--allow-immutable` for intentional owner upgrades), `head_sha` & out-of-band Git Notes (+ optional OpenSSH signature), cleanly supports `gh` + `M0` mixed mode, merges exact `pinned_sha` idempotently, allocates sequential `docs/decisions/D-nnn-*.md` ADRs + `PROGRAM.md` toggles + `A1` `status: merged` + `TASKS.md` on `main` **before** pushing through `.githooks/pre-push` (`SMORT_ALLOW_MAIN_PUSH=1`), and logs a slot receipt.
7. **Nightly Deep Audit, 1-Command Upgrades & Project Completion:** A timeboxed nightly pass (`≤ {{AUDIT_MAX_MIN}}` min) runs `gate --full --lane integration` (strict external secret scanner), compacts `verify/LESSONS.md` (`≤ 8 KB` in `O(log K)` with `ref-day=YYYY-MM-DD`), rolls up `HANDOFF.md` (`smort-handoff --rollup --prune-hours 24` via `Updated:` header timestamps), updates `AUDIT.md` + `AUDIT-LOG.md`, archives merged tasks, and updates `smort/ops-audit`. Updating `smort` itself takes 1 command via `scripts/verify/smort-upgrade --from smort.md --execute --bump-version`. Once 100% of `Must` features are verified and all 8 domains meet `{{MATURITY_TARGET}}`, the repo automatically switches to quiet **`maintenance` mode**.

---

## 6. Features & Capabilities

### 6.1 Unified Project, Feature & Native Polyglot Code Graph Indexing
- **Single Structural Map (`PROJECT-MAP.md` + `project-map`):** Connects Features (`F-nnn`) ↔ Requirements (`FR-nnn`) ↔ Constituents (`S*.C*`) ↔ Source/Test Paths ↔ Epistemic Dependencies (`EXTRACTED`, `INFERRED (conf)` with `0.5` banned, `AMBIGUOUS`) ↔ External Deps & Licenses. Atomically auto-generates the visual Table of Contents tree, topological build order, and critical path while excluding `type-only`/`deferred` edges from cycle errors.
- **Fast Incremental Polyglot/Monorepo Code Graph (`code-index`, schema v4):** Zero-dependency indexer supporting **Python (`ast`), TypeScript/JavaScript, Rust, Go, Java/Kotlin, C/C++, C#, Terraform/HCL, SQL**, user `scripts/` (excluding only `scripts/verify/*`), **comment- & multiline-string-stripped parsing** (preserving JS/TS/Go multiline backtick template literals and Python triple-quoted strings), **multiline TS/JS `import [type] { ... } from '...'`, multiline `export [type] { ... } from '...'` & arrow-function symbol extraction**, **Rust grouped `use crate::foo::{a, b};` expansion**, **`tsconfig.json` / `jsconfig.json` `paths` + `baseUrl` aliases & `index.ts`/barrel exports**, `core.quotepath=false` UTF-8/space path safety, and **nested monorepo workspace manifests** (`pyproject.toml`, `package.json`, `Cargo.toml`, `go.mod` up to depth 3):
  - `(mtime_ns, size)` stat fast-path + zero-read/zero-write no-op cache skip + parallel `ThreadPoolExecutor` extraction (`≥ 32` dirty files) + atomic compact single-line JSON cache
  - `query "<question>"` (exact full-identifier priority ranking, `--vocab` constrained vocabulary, `--hops`, `--budget`, `--compact`)
  - `affected <file-or-symbol>` (scoped reverse blast-radius separating `direct_import_callers` from `name_only_callers` with generic call-name stopword filtering and explicit `name_only_generic_skipped` accounting in `not_shown`, mapped back to Constituents and Features)
  - `hubs` (god-node in-degree ranking excluding test-only edges)
  - `--check-map --cycles` (detects real runtime import cycles, undeclared cross-constituent edges, and unlisted manifest dependencies)
  - `bypass <hub-file> --pattern <regex>` (**comment- & multiline-string-aware** executable security scan stripping `//`, `#`, `--`, and `/* */` comments while preserving exact line numbers)
  - `verify-docs --strict` (verifies backticked symbols — including qualified `Class.method` & `file::Symbol` references — and paths documented in `PROJECT-MAP.md` and `ARCHITECTURE-TDD.md` exist in live code)
  - `--worktree shared|isolated` + `built_at_utc` / `--no-rebuild` / `--max-age-days` staleness warnings.
- **Live Section Reader (`project-map --section`):** CommonMark-fence-aware Markdown reader automatically searching `docs/PLAYBOOK.md`, `docs/OPERATIONS.md`, and all repo docs from disk, rejecting `../` path traversal, redacting accidental secret literals, and appending a non-truncatable `not_shown` footer.

### 6.2 Continuous Autonomy, Timeslot Governance & Attention Protection
- **3-Tier Approval Model (`A0` / `A1` / `A2`):** Mechanically enforces `A1` escalation whenever an `A0` branch touches sensitive paths (`auth,billing,payment,migration,schema,infra,terraform,.github,security` — auto-loaded from `AGENTS.md`/`PROGRAM.md` `A1_SENSITIVE_PATHS` by `touch-set-check`, `smort-integrate`, and `gate-brief` without CLI flags). No arbitrary line-count threshold triggers `A1`.
- **1-Command Cryptographically-Attested Clean-Checkout Verifier (`smort-verify`):** Closes the last honor-system loophole in autonomous software engineering by mechanically blocking same-agent self-verification (`claim == --verifier` refused unless explicit `--mode fresh-session-same-model`), running `scripts/verify/gate` inside a fresh detached Git worktree (guaranteed cleanup on error/SIGINT), computing exact per-file Read Coverage and a tamper-evident SHA-256 `verified_code_hash` over all non-metadata tree blobs & file modes (`tasks/`, `handoffs/`, `changes/` excluded), and atomically committing `status` (`verified` for `A0`, `awaiting-slot` for `A1`), `verified_by`, `verified_mode`, `verified_code_hash`, and `## Verifier report` onto `smort/T-nnn`.
- **1-Command Serialized `A0` Promoter (`smort-integrate`):** Eliminates manual multi-step `A0` merges by verifying clean tree, lifecycle/freeze guards (`exit 4`), `approval == A0` & `status == verified`, **cryptographic `verified_code_hash` tamper detection** (plus opt-in `--require-attestation`), full pre-flight `touch_set`/additive `DO_NOT_TOUCH`/`A1_SENSITIVE_PATHS`/immutable (incl. deletes/renames/chmod)/commit-history secret scan, read-only `git merge-tree --write-tree` conflict pre-check, idempotent no-op detection, atomic task status (`staged`/`merged`) + `TASKS.md §9` refresh commit, and optional `--push` / `--delete-source` (refusing `main` unless `--allow-main` is explicitly passed under `auto-merge-main`).
- **Batched `M0` Promotion, Risk-Sliced Review Maps & TOCTOU-Pinned Manifests:** `gate-brief` (`smort/dev`-safe!) automatically detects commits staged on `smort/dev` ahead of `main` and surfaces **`M0: smort/dev -> main`** alongside up to `--max-prs 5` `A1` PRs (always admitting `≥ 1` `A1` PR regardless of size), pinning exact 40-char `head_sha` and `verified_code_hash` into `slot-manifest.json`. Large PRs (`≥ --slice-lines 300` lines) automatically receive a **Risk-Sliced Review Map** breaking changes into `sensitive`, `contracts/api`, `core`, `tests/docs`, and top 3 hotspot files.
- **Deterministic, TOCTOU-Pinned, Tamper-Checked Slot Execution (`slot-apply --push`):** Consumes `gate-brief --json-out`, validates every code (`exit 2` on typos), refuses unverified merges, **blocks TOCTOU branch swaps (`HEAD MOVED since slot brief`)** & **post-verification code tampering (`verified_code_hash`)**, passes `--match-head-commit` to `gh pr merge`, fast-forwards stale local target branches, skips already-merged refs idempotently, merges `M0`/`M1..` in topological order, pushes merged targets cleanly through `.githooks/pre-push` (`SMORT_ALLOW_MAIN_PUSH=1`), atomically writes `docs/decisions/D-nnn-*.md` ADRs, toggles freeze/lifecycle in `PROGRAM.md`, and saves `verify/logs/slot-receipt-*.md`.
- **3-Outcome Attention-Protection Triage:** Every candidate issue must resolve to (1) reproducible defect → one deduplicated task, (2) patched & verified fail→pass → one PR, or (3) unrun suspicion / cosmetic sweep → create nothing and never disturb the owner.
- **Counted Autonomous ROI:** Every slot brief reports real commits integrated/staged on `smort/dev`, real `gate-*.log` failures caught pre-slot, semantic overlap alerts, dead-end/contested lessons, and live hot-set budget utilization.

### 6.3 Automated Task Creation, Delegation, Upgrades & Overlap Protection
- **1-Call Startup Packet (`smort-resume`):** Replaces ~7 startup tool calls with a single secret-redacted command (`scripts/verify/smort-resume --lane <lane> --agent <slug> --compact`) with `smort/dev`-safe base resolution, live `@health` (`dirty`, `dev_ahead`, `hooks`, `code_index`), `@progress` (`features`, `awaiting_slot_local`), Hot `PROGRAM.md` settings, `HANDOFF.md` + per-agent shard, top relevant lessons (`--topic`), `AUDIT.md §1` scorecard, and top ready tasks from `tasks-index --live --next` (with `ROLE_LANES` awareness so `--lane integration` sees all lanes), with `--json`, `--offline`, `--max-chars`, and explicit `not_shown`.
- **1-Command Atomic Task Claimer (`smort-claim`):** Collapses branch creation, YAML frontmatter claim (`status: claimed`, `claim`, `claimed_at`), Git CAS push, `--claim-check`, and automatic race-loss rollback + next-candidate retry into a single command (`scripts/verify/smort-claim --lane <lane> --agent <slug> --compact`), enforcing lifecycle/release-freeze (`exit 4`), non-terminal status (`staged`/`merged`/`rejected` → `exit 1`), exact task-ID matching, and additive `DO_NOT_TOUCH` guards on both auto-pick and explicit task IDs.
- **1-Command Crash-Safe Bounded Handoff Writer & Rollup (`smort-handoff`):** Collapses builder shard updates (`--agent <slug>`) and Integration/Solo rollups (`--rollup` into `HANDOFF.md` with optional `--prune-hours`) into one secret-redacted atomic command strictly enforcing `≤ 4096 B / 60 lines` (with explicit `_not_shown: truncated_lines=`) and `Template version` parity with `AGENTS.md`.
- **1-Command Non-Destructive In-Place Upgrader (`smort-upgrade`):** Upgrades installed repos from a newer `smort.md` (`--from smort.md --dry-run` then `--execute --bump-version`): atomically updates all 22 engine scripts in-place (`chmod +x`), preserves project-owned `project-checks.sh` & all customized owner templates/configs (creating missing files, skipping byte-identical files, staging `*.smort-new` ONLY when differing), syncs `.gitignore` caches, bumps `Template version` in `AGENTS.md` & `HANDOFF.md`, and cleans merged `*.smort-new` via `--cleanup-new --execute`.
- **1-Command Health Diagnostic (`smort-doctor`):** Read-only diagnostic (`--strict`, `--compact`, `--json`) validating Python/Git/Bash/optional `gh` & `gitleaks`, all 23 scripts & 3 JSON configs, `scripts/verify/__pycache__` hygiene, leftover `*.smort-new` upgrade files, `.gitignore` cache hygiene, `project-checks.sh` wiring, `.githooks`, hot-set budgets, `Template version` parity, and `code-index` freshness.
- **5 Continuous Task-Creation Triggers:** Unbuilt approved features, below-target audit findings, regressions/reverts, CVEs/license drift, and stale feature flags — all filtered through 3-Outcome Triage.
- **Fault-Tolerant Full `§5` Delegation (`tasks-index --live --next`):** Overlays live remote `origin/smort/T-*` branches onto the `smort/dev`-safe integration base via parallel `inspect_live_task_branches` + deadlock-free `git cat-file --batch` (`proc.communicate`), gracefully isolates malformed remote task YAML (never DoS-crashing `--next`, reporting `malformed_branches` in `not_shown`), uses sound wildcard `glob_prefix` overlap matching, checks `PROGRAM.md` lifecycle/release-freeze, enforces required `PROJECT-MAP.md §2.1` constituent dependencies and strictly additive Owner `DO_NOT_TOUCH` exclusions, and ranks candidates by `(priority, approval, PROJECT-MAP §3 build order, -dependents_unblocked, estimate S<M<L, ID)` with explicit `not_shown` counts.
- **Parallel Predictive Textual + Semantic Conflict Matrix (`conflict-matrix`):** Runs parallel `ThreadPoolExecutor` `git merge-tree --write-tree` dry merges (`smort/dev`-safe base, accurately parsing paths containing spaces and rename/delete conflicts) with a sound disjoint-path & disjoint-parent-directory pre-filter (`disjoint_pairs_skipped`, override via `--all-pairs`), loads `--worktree shared|isolated` `code-index` caches for `SEMANTIC-RISK` overlap detection, and atomically writes second-precision reports (`YYYY-MM-DD-HHMMSS.md`).
- **Shrink-Guards Everywhere:** `tasks-index`, `project-map`, and `code-index` refuse silent deletions (exiting `4` `NEEDS_DECISION` on writes unless archived/forced).

### 6.4 Multi-Dimensional, Multi-Domain Grading (`AUDIT.md`)
Tracks **3 Completion & Autonomy Dimensions** (Feature Completion `Must`/`Should`, Verification Confidence `%`, Autonomy Health) alongside **8 Orthogonal Quality Domains**, each scored by **Maturity Tier (`T0–T3`) + deterministic checklist ratio (`k/n`)**:

| # | Domain | What It Grades |
|---|---|---|
| 1 | **Correctness & Soundness** | Red→green + `--verify-red-cmd` / negative-control tests, durable vs. invocation state, deterministic tie-breaking, `NEVER_MOCK` boundaries, E2E journeys, flake rate |
| 2 | **Architecture & Dependencies** | `PROJECT-MAP.md` TOC/leaf-ownership/cycles/layers/epistemic edges, `code-index` v4 `--check-map` & `verify-docs` (incl. `Class.method`, `file::Symbol`, multiline TS/JS, Rust grouped `use`, TS aliases/barrels), contracts, Reference-Coding license wall, unused deps |
| 3 | **Security & Safety** | Cryptographic `verified_code_hash` tamper guard & TOCTOU `head_sha` pinning, immutable `scripts/verify/*` & `.githooks/*` (incl. deletes, pure renames & `chmod -x`), strictly additive Owner `DO_NOT_TOUCH`, nested monorepo config guard, `--staged` & `BASE..HEAD` commit-history + vendor + Shannon-entropy secret scans, opt-in `.githooks`, authz allow+deny & authz-before-existence, credential-origin separation, async spawn guard audit, comment-aware `code-index bypass`, fail-closed stubs, CVEs, STRIDE, `<untrusted_source>` framing |
| 4 | **Performance & Footprint** | `verify/budgets.json` ceilings + paired correctness sanity floors, hot-set context-tax budget (`PROGRAM.md ≤ 5 KB`, `smort-handoff` shards, auto-compacted `LESSONS.md`), RAM/heap/leak soak, bundle/binary size, cold start |
| 5 | **Code Quality & Anti-Slop** | Lint, strict types, format, clones/dead code, `fake-work-scan` (incl. Python `except: pass` & whole deleted test files), prose-for-humans copy discipline, doc & symbol accuracy |
| 6 | **Verifiability & Rigor** | Strict `BASE..HEAD` Red SHA + mechanical `--verify-red-cmd`, auto-task `gate`, Provenance Split PoW + Evidence Table + mutation proof, `claim-check`, `ci-guard`, clean-checkout `smort-verify` (anti-self-verify, full read coverage, cryptographic `verified_code_hash`), anti-circularity, ratchets (`--verify-config`), telemetry correctness |
| 7 | **Operational Readiness & UX** | Clean-clone `smoke.sh`, `smort-doctor --strict`, `smort-upgrade`, Zero-Trust Release Verification (declared matrix, non-zero on skip), operational recipe negative controls, exit-4 confirmations, observability, timeouts/fuzzing, UI states & WCAG 2.2 AA |
| 8 | **Delivery & Coordination** | Cohesive single-scope PRs (no arbitrary line cap) + Risk-Sliced Review Maps + TOCTOU-pinned idempotent `slot-apply --push`, 1-command `smort-claim`/`smort-verify`/`smort-handoff`/`smort-integrate`/`smort-upgrade`, fault-tolerant `tasks-index`, touch-set compliance, linked worktree safety (`--worktree`, `SMORT_ALLOWED_IDENT`, 100% atomic writes, 100% zero `__pycache__`), 3-Outcome Triage, parallel textual + semantic conflict rate, bi-temporal `LESSONS.md` |

### 6.5 Epistemic Verification, Security, Hooks & Anti-Slop Gates
- **Prompt-Injection Trust Boundary:** External PR comments, issues, and web fetches outside `{{TRUSTED_AUTHORS}}` are strictly untrusted data wrapped in `<untrusted_source sha256=...>` blocks with sentinel neutralization; bot messages never count as owner approval.
- **Cryptographic Clean-Checkout Attestation (`smort-verify`) & Closed-Loop Tamper Guards:** `smort-verify` blocks same-agent self-verification, runs `gate` in a detached worktree, computes exact Read Coverage and SHA-256 `verified_code_hash` (over all non-metadata blobs & modes), and commits the attestation onto `smort/T-nnn`; both `smort-integrate` and `slot-apply` verify `verified_code_hash` before merging, while `gate-brief` + `slot-apply` additionally enforce exact 40-char `head_sha` TOCTOU pinning (including `gh pr merge --match-head-commit`).
- **Parallel Gate, Exact Auto-Task Inference & Mechanical Red Proof (`gate`):** Automatically infers `--task T-nnn` from canonical `smort/T-nnn` branches using exact task-ID boundaries (`T-10` ≠ `T-100`, opt-out `--no-task`), enriches `--dry-run` with `dirty_files` & `sensitive_touched`, runs read-only static checks concurrently in a Bash 3.2-safe (Linux + macOS) parallel worker pool (`--sequential`, `--fail-fast`), supports optional detached-worktree `--verify-red-cmd "<cmd>"` (proving `red-sha` genuinely exits non-zero before the fix), applies a smart `gitleaks` policy (`--fast` logs `[INFO]` covered by built-in history+vendor+entropy scan when `gitleaks` is absent; `--full` and `--require-gitleaks` enforce exit `2`), and guarantees a final-line `smort-done` summary including `task=<id>`.
- **Hardened Anti-Bypass `fake-work-scan`:** Runs a `--name-status` path-level pass (with `core.quotepath=false`) PLUS hunk + full `BASE..HEAD` commit-history scan (`--no-history` opt-out); blocks modifications, **deletions**, **pure renames**, and **`chmod -x` mode changes** on immutable `scripts/verify/*`, `.githooks/*`, and `verify/*.json` outside `--lane integration`; blocks unauthorized CI/linter/manifest edits **at any monorepo subdirectory depth** (permitting authorized `A1` builder tasks when listed in `touch_set`); catches **whole deleted test files** (`+++ /dev/null`) as well as partial net test deletions across Python, JS/TS, Rust, Go, and Java/Kotlin; catches `.env` commits, expanded vendor API keys, PEM keys, JWTs, credentialed URLs, high-Shannon-entropy secret assignments, empty JS/TS `catch {}` and single/multi-line Python `except: pass`, debug prints, slop placeholders, and TypeScript `any`. Includes `--redact` stream filter.
- **Opt-In Mechanical Git Hooks (`install-hooks`):** Atomically configures `git config core.hooksPath .githooks` with `.githooks/pre-commit` (auto-detecting `smort/T-nnn` task ID and `smort/install`/`smort/ops-audit` lane for `fake-work-scan --staged`) and `.githooks/pre-push` (blocking accidental direct or force pushes to `main`/`master` unless `SMORT_ALLOW_MAIN_PUSH=1`, and blocking force-pushes or deletion of `smort/dev`).
- **Executable Doc-Claim Guard (`claim-check`):** Verifies prose against declarative rules in `verify/claims.json` (ignoring fenced code blocks), blocking machine-local paths (`/tmp/`, `/Users/`, `C:\`) cited as evidence and fabricated passing-CI claims when CI did not execute.
- **Hardened CI Hung-Job Guard (`ci-guard`):** Guarantees every non-reusable job in `.github/workflows/*.{yml,yaml}` declares `timeout-minutes` within `1..60`, supporting 2-space and 4-space YAML, block scalars (`|`/`>` heredocs), and optional `--allow-expr-timeout` for `${{ ... }}` expressions.

### 6.6 Hot-Set Context-Tax & Performance Budgets
- `ratchet-check --verify-config --budgets verify/budgets.json --check-hot-set` validates `verify/ratchet.json` and `verify/budgets.json` schemas and gates exact UTF-8 byte sizes, line counts, and estimated token budgets for `PROGRAM.md` (`≤ 5,120 B`), `HANDOFF.md`, **every sharded `handoffs/*.md` file** (written within budget by `smort-handoff`), `verify/LESSONS.md`, combined hot-set files, and an optional `tool_catalog_path`.
- `ratchet-check --budgets verify/budgets.json --measure key=val --baseline base.json` enforces upper ceilings (`max_*`), lower correctness sanity floors (`min_*`), and max percentage regressions (`max_regression_pct`).
- Lowering any ratchet baseline via `--allow-lower` without an explicit ADR (`--decision D-nnn`) exits **`4` (`NEEDS_DECISION`)**.

### 6.7 Bi-Temporal Self-Healing Experiential Memory
- **Sharded Capture (`lessons-reflect log`):** Builders append secret-redacted observations (`useful` / `dead_end` / `corrected`) to `verify/lessons/T-nnn.jsonl` with SHA-256 content-addressed IDs and SHA-256 fingerprints of referenced files.
- **Deterministic Synthesis, Source-Mtime `--if-stale` & `O(log K)` Auto-Compaction (`lessons-reflect build`):** Collapses exact duplicates (`duplicates_collapsed`), checks fingerprinted source-file mtimes during `--if-stale`, applies 30-day exponential decay, requires `≥ 2` corroborating observations for `preferred` promotion, grants `--human` owner entries 3× override authority (`human_override:<outcome>`), retires entries whose fingerprinted files changed (`retired_stale`), and atomically compacts output to `--max-bytes 8192` via `O(log K)` binary search (`trimmed_for_budget` recorded in `not_shown`).
- **Deadlock-Free Batched Git-Backed Two-Clock Time Travel (`--as-of YYYY-MM-DD`):** Records `created_at`, `valid_from`, and `valid_until` without deleting history, pre-fetching historical file blobs at `--as-of` in a single deadlock-free `git cat-file --batch` call (`proc.communicate` + `io.BytesIO`) instead of N separate `git show` calls.

### 6.8 Shipped Scripts & Configs Reference

| Script / Config | Key Subcommands & Flags | Primary Purpose |
|---|---|---|
| `scripts/verify/_smort_lib.py` | `--resolve-base [ref]`, `--resolve-main`, `--a1-sensitive`, `--code-hash [ref]`, `--gate-meta [ref]`, `--check-immutable <ref>`, `--code-lines <ref>` | Shared zero-dep core (non-exec, `dont_write_bytecode = True`): 1-call `for-each-ref` base-ref, single-pass `--gate-meta`, permission-preserving `atomic_write_text`, LF-only nonce-framed hunk-counted `iter_unified_diff`, `-m` + `%B` history secrets, vendor+entropy redactor, deadlock-free `batch_git_cat_bytes`, `load_tasks_from_ref`, shared `check_symlinks_and_gitlinks`, strictly additive policies (acronym/digit-aware), regex `matches_glob`, CommonMark §4.5 `step_fence`, concurrent retry-merged `refs/notes/smort-verify` + wildcard-rejecting OpenSSH `ssh-keygen -Y` helpers |
| `scripts/verify/smort-resume` | `--lane`, `--agent`, `--topic`, `--max-chars`, `--compact`, `--json`, `--offline` | 1-call role-tailored startup packet (512-byte `code-index` header peek, parallel `tasks-index` + `gh pr list`, `base:PROGRAM.md`, `@dnt` & clipped `@not_shown` in `--compact`, `--lane integration` under freeze, `AGENTS.md §1` hard rules for verifiers, `<untrusted_source>` PR framing, live `@health` & `@progress`, secret redaction) |
| `scripts/verify/smort-claim` | `[T-nnn]`, `--lane`, `--approval`, `--agent`, `--base`, `--retries 3`, `--ignore-lifecycle`, `--dry-run`, `--offline`, `--compact`, `--json` | 1-command atomic task claimer: enforces `base:tasks/` `status == ready`, `depends_on` (incl. `tasks/archive/`), additive freeze & `DO_NOT_TOUCH`, create-only Git CAS (`--force-with-lease`), latecomer-safe `--claim-check`, `reset --hard` rollback + retry |
| `scripts/verify/smort-verify` | `<T-nnn>`, `--verifier <id>`, `--mode different-model\|fresh-session-same-model`, `--sign-key <key>`, `--notes-only`, `--red-sha`, `--verify-red-cmd`, `--full`, `--offline`, `--dry-run`, `--execute`, `--push`, `--compact`, `--json` | 1-command zero-trust verifier: upfront `--sign-key` fail-fast, pre-blocks control-plane tampering & symlinks/gitlinks, scrubs sensitive env vars, runs verifier-owned `SCRIPT_DIR/gate --fail-fast` in detached worktree, `base`-auth anti-self-verify, concurrent retry-merged `refs/notes/smort-verify` (+ optional SSH sig) pushed before `--force-with-lease` branch push, solo checkout FF |
| `scripts/verify/smort-handoff` | `--agent <slug>`, `--rollup`, `--task`, `--state`, `--next`, `--blocker`, `--note`, `--prune-hours`, `--dry-run`, `--compact`, `--json` | 1-command crash-safe, whole-block secret-redacted (incl. multi-line PEM), budget-enforced (`≤ 4096 B / 60 lines`) shard writer & `HANDOFF.md` rollup (`Updated:` UTC header pruning, local-only fallback, `Template version` parity & `_not_shown`) |
| `scripts/verify/smort-integrate` | `<T-nnn>`, `--branch`, `--target`, `--dry-run`, `--execute`, `--push`, `--delete-source`, `--allow-main`, `--allow-unverified`, `--offline`, `--ignore-freeze`, `--compact`, `--json` | 1-command serialized `A0` promoter: fetches `origin --prune`, `base`-authoritative `approval == A0`, accepts validated `--notes-only` attestations, fail-closed Git Notes (+ OpenSSH sig), additive freeze (`exit 4`), pre-flight scope/sensitive/immutable/symlink/gitlink/history-secret scan, `git merge-tree` conflict check, diverged-target & bookkeeping-rollback guards, push-aware idempotency, atomic status + `TASKS.md §9` commit |
| `scripts/verify/smort-upgrade` | `--from <smort.md>`, `--dry-run`, `--execute`, `--bump-version`, `--cleanup-new`, `--compact`, `--json` | 1-command CRLF-safe path-safe non-destructive upgrader: blocks path traversal, atomically upgrades 22 engine scripts & SHA-256-tracked unmodified templates (`verify/smort-manifest.json`), preserves `project-checks.sh` & customized owner files, syncs `.gitignore`, bumps `Template version` & cleans `*.smort-new` |
| `scripts/verify/smort-doctor` | `--strict`, `--compact`, `--json` | 1-command read-only health & env diagnostic: toolchain, 23 scripts + 3 configs, `verify/smort-manifest.json` validation, `pycache_hygiene`, leftover `*.smort-new`, `.gitignore`, exact `project-checks.sh` stub check, `.githooks`, hot-set budgets (`AGENTS.md ≤ 20 KB`, `PROGRAM.md ≤ 5 KB`), `Template version` parity, `code-index` freshness |
| `scripts/verify/gate` | `-h\|--help`, `--fast`, `--full`, `--dry-run`, `--fail-fast`, `--sequential`, `--task T-nnn`, `--no-task`, `--red-sha <sha>`, `--verify-red-cmd "<cmd>"`, `--require-gitleaks`, `--max-lines N` (opt-in), `--allow-large`, `--emit-pow`, `--base <ref>` | Single-pass `--gate-meta` `SCRIPT_DIR`-pinned parallel static gate (immediate immutable abort, bounded 15-line inline failure snippets, trusted `$SCRIPT_DIR/project-checks.sh`, unconditional `smort/T-nnn` auto-task, `--lane integration` & `--base HEAD` blocked on task branches, strict `MAX_PR_LINES`, red→green `--verify-red-cmd`, allowlisted `SECRET_SCANNER_CMD`, Provenance Split PoW & final-line `smort-done`) |
| `scripts/verify/touch-set-check` | `<T-nnn>`, `--base`, `--do-not-touch`, `--sensitive` | `--no-renames -z`, shared symlink `120000` & gitlink `160000` escape guard, `base`-authoritative `touch_set`/`approval`, strictly additive `DO_NOT_TOUCH` & acronym/digit/camelCase/plural `A1_SENSITIVE_PATHS`, regex `matches_glob` |
| `scripts/verify/fake-work-scan` | `--staged`, `--base`, `--lane`, `--task`, `--no-history`, `--redact` | LF-only nonce-framed hunk-counted diff (anti-spoof, `\r`/`\u2028`/spaced-path/`diff.noprefix`/`.gitattributes -diff` immune) + `-m` merge-commit & `%B` commit-message history secret scan, `.gitmodules`/`160000`/build-runner config guards, single-pass 4-lang formal proof anti-cheat, tightened blanket/protected suppressions, `except:`+comment+`pass`, slop, TS `any` (`.mts`/`.cts`), whole & partial test deletions, plus `--redact` |
| `scripts/verify/ratchet-check` | `--verify-config`, `--budgets`, `--check-hot-set`, `--debt k=N`, `--tighten`, `--measure k=v`, `--baseline`, `--update`, `--allow-lower --decision D-nnn`, `--json` | Atomic config integrity (incl. `budgets.json`), finite non-negative ratchets, tightening `max_debt` ceilings, hot-set (`AGENTS.md ≤ 20 KB` + `PROGRAM.md ≤ 5 KB` + `handoffs/*.md`) budgets, perf + sanity floors, boundary-matched `docs/decisions/D-nnn*.md` `--allow-lower` |
| `scripts/verify/tasks-index` | `--live`, `--next`, `--lane`, `--approval`, `--do-not-touch`, `--ignore-lifecycle`, `--claim-check T-nnn`, `--validate`, `--check`, `--compact`, `--json`, `--force` | Authoritative `base:tasks/` loader, task validation, fault-tolerant `--no-merged` parallel `inspect_live_task_branches` overlay (local-only fallback, isolates malformed YAML, includes `verified`/`awaiting-slot`), sound overlap matching, additive `DO_NOT_TOUCH`/freeze, full §5 ranking, atomic shrink-guarded index |
| `scripts/verify/project-map` | `--check`, `--dry-run`, `--impact <ID>`, `--section "<h>" --file <f> --max-chars N`, `--compact`, `--force` | Map validation (bans bare `INFERRED` & `0.5`), natural `S2 < S10` sorting, atomic TOC/build-order with base-ref shrink-guard, blast radius, CommonMark §4.5 live redacted `--section` reader (`docs/PLAYBOOK.md::§3.4` prefix lookup, preserves `## 1. C#`, reads `docs/PLAYBOOK.md` & `docs/OPERATIONS.md`) |
| `scripts/verify/code-index` | `build`, `query`, `affected`, `hubs`, `bypass`, `verify-docs`, `--check-map`, `--cycles`, `--worktree shared\|isolated`, `--no-rebuild`, `--max-age-days`, `--compact`, `--json` | Schema v4 single-pass `git ls-files -z` stat-cached polyglot/monorepo graph (`O(1)` Go/Java resolution, zero-copy Rust/C++ lexer, JS `${...}` templates & TSX `</div>`/`++` fix, Python decorators/default-args, multiline TS class/`enum`, nested `tsconfig` `"extends"`, iterative DFS, exact `affected`, multi-hop runtime-only `bypass`, strict 9-col `verify-docs`) |
| `scripts/verify/conflict-matrix` | `--base`, `--branches`, `--worktree shared\|isolated`, `--all-pairs`, `--report-only`, `--fail-on-semantic` | Parallel `--no-merged` disjoint-filtered `git merge-tree` textual (local-only fallback, `--no-renames -z`, space/rename-safe) + constituent/edge/hub semantic matrix (atomic reports) |
| `scripts/verify/gate-brief` | `--slot`, `--base`, `--max-prs 5`, `--max-lines 0`, `--slice-lines 300`, `--json`, `--json-out <file>` | Secret-redacted plain-prose slot brief from `base:tasks/` with single-pass `--numstat`, `--notes-only` support, `M0` (`smort/dev → main`), topological + natural `A1` ordering, `--no-renames` Risk-Sliced Review Maps, atomic JSON manifest pinning exact `head_sha` & Git Notes status, and counted ROI |
| `scripts/verify/slot-apply` | `--manifest <file>`, `--reply "<str>"`, `--dry-run`, `--execute`, `--push`, `--allow-unverified`, `--allow-head-moved`, `--allow-immutable`, `--merge-mode auto\|git\|gh`, `--receipt <file>`, `--compact`, `--json` | Deterministic, TOCTOU `head_sha`-pinned, fail-closed Git Notes (+ OpenSSH sig), idempotent batch-reply parser & executor: fetches `origin --prune`, unconditional `M0` + `A1` security guards, multi-code `hold`/`reject`, mixed `gh` + `M0` mode, merges exact `pinned_sha`, allocates sequential `D-nnn` ADRs + `PROGRAM.md` toggles + `A1` `status: merged` + `TASKS.md` on `main` **before** `--push`, logs receipt |
| `scripts/verify/install-hooks` | `--protected main,master`, `--check`, `--uninstall`, `--remove-files` | Opt-in hardened `.githooks/pre-commit` (blocks `SMORT_LANE=integration` on `smort/T-*`, missing/non-exec scanner, staged/unstaged `HEAD` diff edits to scanner/`_smort_lib.py`) & `.githooks/pre-push` (validated `shlex.quote` array, SHA-256 `^0+$` null OIDs, `main`/`master`, `smort/dev` & `refs/notes/smort-verify` protection) + SHA-256 `--check` |
| `scripts/verify/lessons-reflect` | `log (--human --files --ts)`, `build (--now --as-of --if-stale --max-bytes 8192 --json)`, `--check`, `--worktree shared\|isolated` | Bi-temporal memory with atomic `O_APPEND` logging, immutable `verify/lessons/human.jsonl` 3× overrides, `ref-day=YYYY-MM-DD` immunity to `00:00 UTC` rollover, dir/overlay/mtime/date `--if-stale`, `disk_sha_cache`, atomic `O(log K)` compaction, and deadlock-free batched `--as-of` |
| `scripts/verify/ci-guard` | `--max-timeout N`, `--allow-expr-timeout`, `--require-workflows`, `--self-test` | GitHub Actions job-level `timeout-minutes` linter (2/4-space, pre-`jobs:` block scalars, YAML 1.2 apostrophe-safe multiline quotes, duplicate-key & multi-`jobs:` detection, expressions) |
| `scripts/verify/claim-check` | `[files...]`, `--rules`, `--self-test`, `--json` | Precompiled-regex CommonMark §4.5 `step_fence` & HTML-comment-aware declarative doc-claim truth linter |
| `scripts/verify/project-checks.sh` | `--fast`, `--full` | Project-specific lint/type/unit/integration/build hook (executed via trusted `$SCRIPT_DIR/project-checks.sh`; wired in Task 1; preserved across `smort-upgrade`) |
| `verify/ratchet.json` | — | Monotonic baseline counts & tightening `max_debt` ceilings |
| `verify/claims.json` | — | Declarative claim lint rules (`SMORT-NO-LOCAL-EVIDENCE`, `SMORT-NO-FALSE-CI-GREEN`) |
| `verify/budgets.json` | — | Hot-set byte/line/token ceilings (`AGENTS.md ≤ 20 KB`, `PROGRAM.md ≤ 5 KB`, `HANDOFF` ≤ 4 KB, `LESSONS` ≤ 8 KB) and performance/sanity budgets |

---

## 7. How to Use `smort`

### Prerequisites
- **Required:** Python `3.10+` (stdlib only), POSIX `bash` (`3.2+` — verified on both Linux and macOS), `git` (`2.38+` recommended for `git merge-tree --write-tree` in `conflict-matrix` and `smort-integrate`).
- **Recommended (optional):** OpenSSH `ssh-keygen` (for optional cryptographic signing/verification of `refs/notes/smort-verify` via `verify/allowed_signers`), [`gh`](https://cli.github.com/) (PR discovery & `slot-apply` GitHub merges), and [`gitleaks`](https://github.com/gitleaks/gitleaks) (external secret scanning; `--fast` relies on built-in `BASE..HEAD` commit-history + commit-message + vendor + Shannon-entropy scanning without exit-2 alarm fatigue, while `--full` and `--require-gitleaks` require `gitleaks`).

### Quickstart: Hand `smort.md` to Any Agent

Copy [`smort.md`](./smort.md) into your repository root (or reference its path) and prompt any coding agent (Claude Code, Codex, Cursor, Windsurf, Antigravity, Gemini CLI, etc.) with:

```text
Follow smort.md for this repository.
```

The agent stops reading at `<!-- SMORT-STOP-READING-HERE -->` (reading only `§0–§6` = `24.5 KB`, skipping `95.9%` of the file on Turn 1), starts at **`smort.md §1`**, detects whether the repository needs a fresh install, an upgrade (`smort-upgrade`), or a clean resume, **auto-detects settings with labeled `ASSUMPTION:` defaults (zero Turn-1 questionnaire)**, extracts all **38 files** + `verify/smort-manifest.json` via CRLF-safe `§4.1`, verifies health via `scripts/verify/smort-doctor`, opens `smort/install`, queues `D-001` asynchronously for your first slot, **immediately branches green-only `smort/dev`** (`main` stays 100% untouched), and starts executing ready tasks via `smort-claim` / `smort-verify` / `smort-handoff` / `smort-integrate` without asking in chat to continue.

### Quickstart: Self-Extract Locally (< 0.2 s)

You can also bootstrap any repository yourself directly from the terminal:

```bash
# 1. Fetch smort.md into your repo root (or copy from this repo)
curl -fsSLO https://raw.githubusercontent.com/smolboon/smort/main/smort.md

# 2. Run the zero-dependency CRLF-safe §4.1 self-extractor (never overwrites existing files; seeds verify/smort-manifest.json)
SMORT_FILE="${SMORT_FILE:-smort.md}" python3 - <<'PY'
import hashlib, json, os, re
from pathlib import Path
src = Path(os.environ["SMORT_FILE"]).read_text(encoding="utf-8").replace("\r\n", "\n")
for d in ("tasks/archive", "changes", "docs/decisions", "handoffs", "verify/conflicts", "verify/logs", "verify/lessons", "scripts/verify"):
    Path(d).mkdir(parents=True, exist_ok=True)
ver_m = re.search(r"Repo template version:\s*`?([0-9A-Za-z._-]+)`?", src)
tpl_ver = ver_m.group(1).rstrip(".") if ver_m else ""
fence = chr(126) * 4
pat = re.compile(rf"^### [78]\.\d+ `([^`]+)`[^\n]*\n\n{fence}[a-z]*\n(.*?)\n{fence}", re.M | re.S)
count, manifest = 0, {}
for m in pat.finditer(src):
    rel, body = m.group(1), m.group(2) + "\n"
    target = Path(rel)
    existed = target.exists()
    out = target if not existed else Path(f"{target}.smort-new")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(body, encoding="utf-8")
    if rel.startswith("scripts/verify/") and rel != "scripts/verify/_smort_lib.py":
        out.chmod(0o755)
    if not existed and (not rel.startswith("scripts/verify/") or rel == "scripts/verify/project-checks.sh"):
        manifest[rel] = hashlib.sha256(body.encode("utf-8")).hexdigest()
    count += 1
    print(f"wrote {out}")
assert count == 38, f"expected 38 blocks, wrote {count}"
mf = Path("verify/smort-manifest.json")
if manifest and not mf.exists():
    mf.write_text(json.dumps({"version": tpl_ver, "files": dict(sorted(manifest.items()))}, indent=2) + "\n", encoding="utf-8")
print(f"OK: extracted {count} smort v13 files.")
PY

# 3. Verify the bootstrap & environment health immediately (must exit 0)
scripts/verify/ci-guard --self-test \
  && scripts/verify/claim-check --self-test \
  && scripts/verify/smort-doctor

# 4. Optional: activate hardened mechanical .githooks (pre-commit secret scan + pre-push main/notes guard)
scripts/verify/install-hooks
```

Expected output: `self-test: PASS` from both `ci-guard` and `claim-check`, plus `smort-doctor: HEALTHY (errors=0, ...)`, exit `0`.

Add ephemeral local caches to `.gitignore`:

```gitignore
verify/logs/
verify/code-index*.json
```

### Install Paths (New Repo, Spike Branch, Existing Repo, Upgrade)

- **Path A — New Project (`smort.md §4.3`, zero-wait):** Auto-detect §3 settings (`ASSUMPTION:` defaults), extract all **38 files** + `verify/smort-manifest.json` onto `smort/install` (optionally run `scripts/verify/install-hooks`), verify `smort-doctor`, fill `PRD.md`, `PROJECT-MAP.md`, and `ARCHITECTURE-TDD.md`, derive initial cohesive tasks (`scripts/verify/project-checks.sh` + `smoke.sh` + contracts as `A0`; `.github/workflows/` CI pre-built as `A1` into `awaiting-slot`), open `smort/install` + queue async `D-001` for the first slot, and **immediately branch `smort/dev`** to start executing (`main` stays 100% untouched).
- **Spike Escape Hatch (`spike/<slug>`):** When product feel or technical feasibility is uncertain, open a timeboxed, **strictly non-mergeable** `spike/<slug>` branch exempt from `PROJECT-MAP.md` and ratchets. Prove or falsify the assumption, record lessons via `lessons-reflect log`, delete the spike branch, and start Path A cleanly.
- **Path B — Existing Codebase (`smort.md §4.4`, zero-wait, non-destructive):** Auto-detect §3 settings, extract onto `smort/install` (existing files are preserved verbatim and collisions write to `*.smort-new` for merging), run `code-index build && code-index hubs --cycles` immediately to map real imports/hubs/manifests/cycles with zero LLM tokens, reverse-engineer `PROJECT-MAP.md` and `ARCHITECTURE-TDD.md` read-only, open `smort/install`, queue async `D-001`, and **immediately branch `smort/dev`** to execute initial ready tasks.
- **1-Command Upgrade (`v3–v16 → v17`, `smort.md §4.2`):** Run `scripts/verify/smort-upgrade --from <path-to-smort.md> --dry-run` then `--execute --bump-version` (for older `v3–v13` repos without `smort-upgrade` yet, run the §4.1 extractor once first). `smort-upgrade` enforces strict path-traversal guards and CRLF normalization, atomically upgrades all 22 smort engine scripts AND unmodified templates (tracked via SHA-256 `verify/smort-manifest.json`, preserving project-owned `project-checks.sh` and keeping `_smort_lib.py` non-exec!), never overwrites customized owner files (stages `*.smort-new` ONLY when locally modified), syncs `.gitignore`, and bumps `Template version: 2026-12-03.v17` in `AGENTS.md` & `HANDOFF.md`. Review/merge any `*.smort-new`, run `scripts/verify/smort-upgrade --cleanup-new --execute`, verify `scripts/verify/smort-doctor --strict`, and resume immediately without waiting for chat approval.

### Owner Settings & Thresholds

Auto-detected at install into `AGENTS.md §0` and `PROGRAM.md §0` (inferred values tagged `ASSUMPTION:` and ratifiable/overridable at your first slot):

| Setting | Default | Purpose |
|---|---|---|
| `{{AVAILABILITY_SLOTS}}` | `Morning 08:30–08:45`, `Evening 18:30–18:45` (weekends async-only) | Your scheduled review windows; zero non-`A2` pings outside these slots |
| `{{A0_FLOW}}` | `stage-smort-dev` (active Day 0; `auto-merge-main` optional once `T2` trust earned) | Stages verified `A0` PRs onto green-only `smort/dev` via `smort-integrate` from Day 0 while keeping `main` untouched until slots |
| `{{A1_SENSITIVE_PATHS}}` | `auth,oauth,rbac,billing,payment,migration,schema,infra,terraform,.github,security,crypto,secret` | Strictly additive path rules (acronym/digit/camelCase/plural-aware) auto-loaded from `base:AGENTS.md`/`PROGRAM.md` and mechanically forced to `A1` by `touch-set-check` & `smort-integrate` (pre-built into `awaiting-slot`; never auto-merged to `main`) |
| `{{MATURITY_TARGET}}` | `production` (`mvp` / `production` / `hardened`) | Target tier (`T1` / `T2` / `T3`) across all 8 domains in `AUDIT.md` |
| `{{TRUSTED_AUTHORS}}` | Auto-detected owner handle + configured agent handles | Allowlist for trusted PR comments; all other external text is `<untrusted_source>` |
| `{{MAX_OPEN_PRS}}` / `{{MAX_SLOT_PRS}}` | `5` concurrent `A1` PRs / `5` `A1` PRs per slot (always admits `≥ 1`) | Anti-rubber-stamp slot batch pacing with **no per-ticket line-count cap** (opt-in `--max-lines N` available) + Risk-Sliced Review Maps (`--slice-lines 300`) |
| `{{USAGE_CAP}}` | `70%` | Automatically scales back to morning slot only and pauses nightly audit near plan limits |

### Always-On Assistant Rules Snippet

Paste into `CLAUDE.md`, `.cursor/rules`, `.gemini/GEMINI.md`, or your agent's session-start hook so agents never relapse into chat-confirmation loops and resume cleanly in 1 call after context compaction:

```markdown
## smort orientation & autonomous-first law (always-on)
- Start every session AND post-compaction resume with 1 call: `scripts/verify/smort-resume --lane <lane> --compact` (plus `AGENTS.md` if not yet in context).
- Claim (`smort-claim --lane <lane> --agent <slug> --compact`), verify (`smort-verify T-nnn --verifier <id> --execute --push`), hand off (`smort-handoff --agent <slug> --state "..." --next "..."`), integrate verified `A0` (`smort-integrate T-nnn --execute --push`), and upgrade (`smort-upgrade --from smort.md --execute --bump-version`) in 1 call each.
- Autonomous-first: NEVER stop in chat to ask settings questions, *"Should I proceed?"*, or *"Approve to continue?"*. Auto-detect defaults (`ASSUMPTION:`), stage verified work on `smort/dev` (keeping `main` untouched), pre-build & verify `A1` PRs into `awaiting-slot`, and queue `D-001`/`A1` merges asynchronously for scheduled timeslots. Interrupt only for `A2` incidents.
- Before raw grepping docs or code, run `scripts/verify/project-map --section "<heading>"` (searches `docs/PLAYBOOK.md`, `docs/OPERATIONS.md`, and design docs), `scripts/verify/code-index query "<question>" --compact`, or `scripts/verify/code-index affected <file-or-symbol> --compact`.
- Anti-circularity: never cite an index, map, lessons summary, or code graph as verification proof for the code or gate you just changed—inspect live files and run `scripts/verify/gate` / `smort-verify`.
- Precedence on conflict: live code & tests > `PROJECT-MAP.md` > `ARCHITECTURE-TDD.md` > `PRD.md` > `HANDOFF.md` > `verify/LESSONS.md`.
```

**Optional agent-harness tool allowlist (stop IDE/CLI shell popups without weakening `main` protection):**
If your host harness (Claude Code, Cursor, Codex, Antigravity, etc.) prompts to approve every shell command, allowlist these safe non-destructive, branch-scoped commands while keeping `git push origin main`, `--force`, `gh pr merge`, and deploys gated:
- `scripts/verify/*`, `python3 scripts/verify/*`
- `git status*`, `git diff*`, `git log*`, `git fetch*`, `git branch*`, `git rev-parse*`, `git cat-file*`, `git merge-tree*`, `git notes*`, `gh pr list*`, `gh pr view*`, `gh pr checks*`
- `git checkout -b smort/*`, `git switch -c smort/*`, `git add*`, `git commit*`, `git push -u origin smort/*`, `git push origin smort/*`, `gh pr create*`

### Day-to-Day CLI Cheat Sheet

```bash
# 1-call session startup, health diagnostic, atomic task claim & non-destructive upgrade
scripts/verify/smort-resume --lane backend --agent codex --compact
scripts/verify/smort-doctor --strict
scripts/verify/smort-claim --lane backend --agent codex --compact
scripts/verify/smort-upgrade --from smort.md --dry-run
scripts/verify/smort-upgrade --from smort.md --execute --bump-version && scripts/verify/smort-upgrade --cleanup-new --execute

# Queue inspection & cold doc/code orientation (smort/dev-safe auto base ref)
scripts/verify/tasks-index --live --next --lane backend --compact
scripts/verify/project-map --section "docs/PLAYBOOK.md::§3.4"          # reads docs/PLAYBOOK.md §3.4 live
scripts/verify/project-map --section "2. Daily Rhythm"                 # reads docs/OPERATIONS.md live
scripts/verify/code-index query "verify_token" --compact
scripts/verify/code-index affected src/auth/guard.py --compact

# Hardened Git hooks (opt-in), parallel gates, zero-trust clean-checkout verify (+ optional SSH signing) & bounded handoffs
scripts/verify/install-hooks
scripts/verify/fake-work-scan --staged
scripts/verify/gate --dry-run
scripts/verify/gate --fast --red-sha <red-sha> --verify-red-cmd "pytest tests/test_auth.py" --emit-pow
scripts/verify/gate --full
scripts/verify/smort-handoff --agent codex --state "in-review" --next "verifier clean-checkout" --compact
scripts/verify/smort-verify T-014 --verifier reviewer-2 --red-sha <red-sha> --verify-red-cmd "pytest tests/test_auth.py" --execute --push --compact
# Optional cryptographic signing (enforced automatically when base:verify/allowed_signers exists):
scripts/verify/smort-verify T-014 --verifier reviewer-2 --sign-key ~/.ssh/smort_verifier_ed25519 --execute --push --compact

# 1-command serialized A0 promotion (Integration Lane, fail-closed Git Notes + optional SSH sig) & shard rollup
scripts/verify/smort-integrate T-014 --dry-run --json
scripts/verify/smort-integrate T-014 --execute --push --delete-source --compact
scripts/verify/smort-handoff --rollup --prune-hours 24 --compact

# Static architecture, security, doc-claim & budget checks
scripts/verify/code-index --check-map --cycles
scripts/verify/code-index verify-docs --strict
scripts/verify/code-index bypass src/auth/guard.py --pattern "jwt\.decode"
scripts/verify/claim-check
scripts/verify/ci-guard
scripts/verify/ratchet-check --verify-config --budgets verify/budgets.json --check-hot-set
scripts/verify/ratchet-check --debt legacy_any=2 --tighten          # fail on debt increase OR stale slack

# Experiential memory (builder shards + immutable verify/lessons/human.jsonl overrides + O(log K) + batched --as-of)
scripts/verify/lessons-reflect log --task T-014 --topic auth.guard --outcome useful --note "Check authz before existence lookup" --files src/auth/guard.py
scripts/verify/lessons-reflect log --topic retry.policy --outcome useful --human --note "Use jittered exponential backoff"
scripts/verify/lessons-reflect build --if-stale --max-bytes 8192
scripts/verify/lessons-reflect build --as-of 2026-11-01 --json

# Pre-slot reconciliation, Risk-Sliced brief + SHA-pinned JSON manifest, and deterministic idempotent slot-apply
scripts/verify/conflict-matrix --worktree isolated
scripts/verify/gate-brief --slot "Evening 18:30" --max-prs 5 --json-out verify/logs/slot.json
scripts/verify/slot-apply --manifest verify/logs/slot.json --reply "approve M0 M1; hold M2 M3 (load test); D1 A" --dry-run --push
scripts/verify/slot-apply --manifest verify/logs/slot.json --reply "approve M0 M1; hold M2 M3 (load test); D1 A" --execute --push
```

### Owner Batch Reply Syntax

During your scheduled availability slot, answer the entire 1-screen `gate-brief` in a single line:

```text
approve M0 M1 M2; hold M3 M4 (needs load test); D1 A; D2 defer
```

The Integration Lane runs `scripts/verify/slot-apply --manifest verify/logs/slot.json --reply "<reply>" --execute --push` to fetch `origin --prune`, deterministically verify every code, `verified` label, unconditional `M0` + `A1` security guards (immutable/`.env`/`DO_NOT_TOUCH`/symlink/gitlink/history-secrets, opt-in `--allow-immutable`), TOCTOU `head_sha` pin, and fail-closed out-of-band Git Note (`refs/notes/smort-verify` + optional OpenSSH signature), idempotently promote `smort/dev → main` (`M0`), fast-forward stale local targets, merge every approved `A1` PR at its exact `pinned_sha`, allocate sequential `docs/decisions/D-nnn-*.md` ADRs + `PROGRAM.md` freeze/lifecycle toggles + `A1` `status: merged` + `TASKS.md §9` on `main` **before** pushing through active `.githooks/pre-push` (`SMORT_ALLOW_MAIN_PUSH=1`), save `verify/logs/slot-receipt-*.md`, and resume autonomous execution until your next slot.

### Running the Verification Suite Locally

This repository ships a zero-dependency **23-suite** end-to-end & adversarial test harness ([`tests/verify_smort.py`](./tests/verify_smort.py)) that extracts all **38 artifacts** into isolated temporary Git repositories and verifies every script, negative control, `< 26 KB` Turn-1 & `< 23 KB` Day-1 Hot/Cold context budgets (`AGENTS.md ≤ 15.5 KB`, `max_agents_bytes: 20480`), tightening `max_debt` ratchets & boundary-matched ADR `--allow-lower`, single-pass `SCRIPT_DIR`-pinned parallel auto-task `gate`, non-bypassable additive `DO_NOT_TOUCH` & acronym/digit `A1_SENSITIVE_PATHS`, LF-only nonce-framed diff spoofing, `\r`/`\u2028` desync, spaced `.env`, `.gitmodules`/`160000` gitlinks, build-runner configs, single-pass 4-lang formal proof anti-cheat & protected suppression guards, `O(1)` Go/Java + zero-copy Rust + JS `${...}`/TSX + Python decorator/default-arg + multi-hop barrel `code-index` schema v4, `smort-resume` (`@dnt`, `--lane integration` under freeze), `smort-claim` (`base:tasks/`), env-scrubbed `smort-verify` + concurrent retry-merged `refs/notes/smort-verify` + wildcard-rejecting OpenSSH `ssh-keygen -Y` signing (`verify/allowed_signers`) + `--notes-only` + solo checkout FF, `smort-handoff` multi-line PEM redaction & `Updated:` pruning, fail-closed `smort-integrate`, CRLF-safe path-safe SHA-256-manifest `smort-upgrade`, `smort-doctor` (`23/23` scripts + manifest + `pycache_hygiene`), malformed-branch & stale-merged-branch resilience in `tasks-index`, TOCTOU `head_sha`-pinned `M0`-guarded `slot-apply --push`, hardened `HEAD`-diff `install-hooks` (incl. `refs/notes/smort-verify` guard), `ref-day`-pinned `lessons-reflect` & immutable `verify/lessons/human.jsonl` isolation, YAML 1.2 apostrophe-safe `ci-guard`, full end-to-end v13 lifecycle, offline/local-only repos, and **Suite 23 adversarial security PoCs**:

```bash
python3 tests/verify_smort.py
```

The same suite — plus dogfooding extracted `ci-guard` on [`.github/workflows/ci.yml`](./.github/workflows/ci.yml) and `claim-check` on this `README.md` — runs automatically on every push and pull request across `ubuntu-latest` and `macos-latest`.

### When NOT to Use `smort`

`smort` is engineered for real software repositories that evolve over days, weeks, or months with multiple features, quality standards, and autonomous or hybrid contributors. **Do not install `smort`** for:
- One-off throwaway scripts or quick exploratory prototypes (use a non-mergeable `spike/<slug>` branch if experimenting inside an existing `smort` repo).
- Single-commit hotfixes on repos you do not maintain long-term.

---

### Repository Contents

- [`smort.md`](./smort.md) — The complete self-extracting `smort v13` (`2026-12-03.v17`) specification with `24.5 KB` Turn-1 `STOP-READING` manual (`95.9%` skipped), 12 repo templates (slim `14.6 KB` Hot `AGENTS.md` + Cold `docs/PLAYBOOK.md`, `4.2 KB` Hot `PROGRAM.md` + Cold `docs/OPERATIONS.md`), 23 zero-dependency scripts/lib (`_smort_lib.py` + 22 tools with env-scrubbed `smort-verify`, concurrent retry-merged Git Notes + optional OpenSSH signing, and `O(1)` polyglot `code-index` v4), and 3 starter configs.
- [`README.md`](./README.md) — This architectural, capability, and usage guide.
- [`tests/verify_smort.py`](./tests/verify_smort.py) — Zero-dependency 23-suite end-to-end & adversarial security verification harness testing all 38 self-extracted artifacts.
- [`.github/workflows/ci.yml`](./.github/workflows/ci.yml) — Cross-platform GitHub Actions CI (`ubuntu-latest` + `macos-latest`, `actions/checkout@v7` + `actions/setup-python@v7`, `timeout-minutes: 10`).
- [`assets/smort_explainer.mp4`](./assets/smort_explainer.mp4) — 1080p Full HD (`04:31`, `17.67 MiB`) narrated motion-graphics explainer video covering the `smort` architecture.
- [`assets/smort_explainer.srt`](./assets/smort_explainer.srt) — Standalone English subtitle track for the explainer video.
- [`assets/smort_explainer_poster.jpg`](./assets/smort_explainer_poster.jpg) — Video preview poster rendered in this README.
