# smort

[![smort CI](https://github.com/smolboon/smort/actions/workflows/ci.yml/badge.svg)](https://github.com/smolboon/smort/actions/workflows/ci.yml)
![Release](https://img.shields.io/badge/release-v13%20%C2%B7%202026--12--13.v26-blue)
![Dependencies](https://img.shields.io/badge/runtime%20deps-0%20(Python%20stdlib%20%2B%20Bash%20%2B%20Git)-brightgreen)
![Artifacts](https://img.shields.io/badge/self--extracted-47%20artifacts-informational)
![Suites](https://img.shields.io/badge/CI%20harness-32%20suites%20(Linux%20%2B%20macOS)-success)

> **Single-file, zero-dependency Git-native control plane for autonomous multi-agent coding — SQLite FTS5 code graph, read-only MCP, signed Git Notes verification, and scheduled 1-line approval slots.**

`smort` compiles a complete engineering control plane into one portable Markdown file ([`smort.md`](./smort.md)). Drop it into any repository and hand it to any coding agent (Claude Code, Codex, Cursor, Windsurf, Gemini CLI, Antigravity) to stop babysitting *"Should I proceed?"* loops without losing code quality, security, or control over `main`: low-risk `A0` work builds, verifies, and stages autonomously on `smort/dev`, while sensitive or architectural `A1` changes pre-build and queue for 1-line batch approval at your scheduled daily timeslots.

| Footprint & Portability | Context & Runtime Speed | Zero-Trust Verification | Polyglot Graph & CI |
|---|---|---|---|
| **1 file → 47 artifacts**<br>12 templates · 31 scripts/lib · 4 configs<br>**`SMORT_PROFILE=lite\|standard\|full`** · **0 external deps** | **`12.5 KB` Day-1 Hot Set** (`~3.1K` tok; no `.md` size ceiling)<br>In-process `smort` CLI & **`0.32 ms` warm `smort mcp`**<br>`smort bench` + opt-in **C23/FTLC accelerator (`32.6×` `bench-scan`, `smort accel`)** | Isolated-clone `smort-verify` (`--init-signers`/`--inspect-note`) + schema-v2 `refs/notes/smort-verify`<br>Tier-driven `gate` (`--sarif` 2.1.0) + **Self-Fixing CI (`smort ci-heal`)** & **Self-Healing Prod (`smort prod-heal`)**<br>4-lang formal proof + Blood/C23 + anti-weakening `ci-guard` | **15+ languages** SQLite WAL+FTS5 `code-index` v5 (`smort status`, `smort impact`, Louvain, Tarjan, `path`/`explain`, `corpus`)<br>Living Appendix + 5-tab Dark/Light Canvas `smort dashboard`<br>**32/32 suites** + focused `tests/test_*.py` suites (`ubuntu` + `macos`) |

---

## Quickstart

### Option 1 — Hand `smort.md` to Any Coding Agent (Zero-Question Install)

Copy [`smort.md`](./smort.md) into your repository root and prompt your agent with:

```text
Follow smort.md for this repository.
```

What happens automatically (zero Turn-1 questionnaire, `main` stays untouched):
1. The agent hits the mode router at the top of `smort.md` before any install, and stops reading at `<!-- SMORT-STOP-READING-HERE -->`.
2. If smort markers already exist, it compares the installed stamp with this file: the same version resumes from `HANDOFF.md` / `TASKS.md` / `AUDIT-LOG.md`; an older stamp upgrades in place; a newer stamp stops (never downgrade). Existing tasks, grades, decisions, and logs are not regenerated.
3. Only a repo with zero markers bootstraps: the `§4.1` extractor materializes **47 files** (`SMORT_PROFILE=full` default, or `lite`/`standard` for low-footprint Day-0 adoption) + `verify/smort-manifest.json` + `.gitattributes` (`linguist-vendored` + `merge=union`) onto `smort/install`, then branches protected staging **`smort/dev`**.

<details>
<summary><strong>Option 2 — Self-Extract Locally via CLI (&lt; 0.2 s, Zero-Agent)</strong> (supports <code>SMORT_PROFILE=full|standard|lite</code>)</summary>

```bash
# 1. Fetch smort.md into your repo root
curl -fsSLO https://raw.githubusercontent.com/smolboon/smort/main/smort.md

# 2. Extract files (SMORT_PROFILE=full [47 files, default] | standard | lite [low-footprint Day-0]; mode-router-aware, path-safe, CRLF-safe)
SMORT_FILE="${SMORT_FILE:-smort.md}" python3 - <<'PY'
import hashlib, json, os, re, subprocess
from pathlib import Path
src = Path(os.environ["SMORT_FILE"]).read_text(encoding="utf-8").replace("\r\n", "\n")
ver_m = re.search(r"Repo template version:\s*`?([0-9A-Za-z._-]+)`?", src)
tpl = ver_m.group(1).rstrip(".") if ver_m else ""
ed_m = re.search(r"Repo edition:\s*`?(v\d+)`?", src)
edition = ed_m.group(1) if ed_m else ""
profile = (os.environ.get("SMORT_PROFILE") or "full").strip().lower()
if profile not in ("full", "standard", "lite"):
    raise SystemExit(f"ERROR: invalid SMORT_PROFILE='{profile}' (expected full|standard|lite)")
LITE_NON_SCRIPTS = {"AGENTS.md", "HANDOFF.md", "verify/budgets.json"}
STD_NON_SCRIPTS = LITE_NON_SCRIPTS | {"PROGRAM.md", "PROJECT-MAP.md", "TASKS.md", "verify/ratchet.json", "verify/claims.json", "verify/heal-policy.json"}
def _in_profile(rel):
    if profile == "full" or rel.startswith("scripts/verify/"):
        return True
    return rel in (LITE_NON_SCRIPTS if profile == "lite" else STD_NON_SCRIPTS)
def vt(s):
    m = re.fullmatch(r"(\d{4})-(\d{2})-(\d{2})\.v(\d+)", (s or "").strip().rstrip("."))
    return tuple(map(int, m.groups())) if m else None
hits, stamps = [], []
mf = Path("verify/smort-manifest.json")
if mf.is_file():
    hits.append(mf.as_posix())
    try:
        mv = str(json.loads(mf.read_text(encoding="utf-8")).get("version") or "").rstrip(".")
        if mv:
            stamps.append(mv)
    except Exception:
        pass
ag = Path("AGENTS.md")
if ag.is_file():
    sm = re.search(r"Template version:\s*`?([0-9A-Za-z._-]+)", ag.read_text(encoding="utf-8", errors="replace"))
    if sm:
        hits.append("AGENTS.md")
        sv = sm.group(1).rstrip(".")
        if sv and sv not in stamps:
            stamps.append(sv)
for rel in ("PROGRAM.md", "TASKS.md", "AUDIT-LOG.md", "HANDOFF.md"):
    if Path(rel).is_file():
        hits.append(rel)
if not hits:
    try:
        g = subprocess.run(["git","for-each-ref","--format=%(refname)","refs/heads/smort","refs/remotes"],capture_output=True,text=True)
        smort_refs = [r.strip() for r in (g.stdout or "").splitlines() if re.match(r"^refs/(?:heads|remotes/[^/]+)/smort/", r.strip()) and r.strip() != "refs/heads/smort/install"]
        if smort_refs:
            hits.append("smort/*")
    except FileNotFoundError:
        pass
fill = os.environ.get("SMORT_UPGRADE_FILL") == "1"
if hits and not fill:
    lv = vt(tpl)
    parsed = [(s, vt(s)) for s in stamps if vt(s)]
    newer = [s for s, iv in parsed if lv and iv > lv]
    if newer:
        print(f"STOP: installed={newer[0]} latest={tpl} edition={edition}; refusing to downgrade")
        raise SystemExit(1)
    stamp = stamps[0] if stamps else ""
    mode = "RESUME" if (parsed and lv and all(iv == lv for _, iv in parsed)) else "UPGRADE"
    print(f"{mode}: installed={stamp or 'none'} latest={tpl} edition={edition}; refusing to bootstrap or overwrite project state")
    raise SystemExit(0)
root = Path.cwd().resolve()
dirs = ("verify/logs","verify/events","scripts/verify") if profile == "lite" else ("tasks/archive","changes","docs/decisions","handoffs","verify/conflicts","verify/incidents","verify/logs","verify/lessons","verify/events","scripts/verify")
for d in dirs:
    Path(d).mkdir(parents=True, exist_ok=True)
gk = Path("verify/events/.gitkeep")
if not gk.exists() and not gk.is_symlink():
    gk.write_text("", encoding="utf-8", newline="\n")
fence = chr(126) * 4
pat = re.compile(rf"^### [78]\.\d+ `([^`]+)`[^\n]*\n\n{fence}[a-z]*\n(.*?)\n{fence}", re.M | re.S)
count, written, manifest = 0, 0, {}
for m in pat.finditer(src):
    rel, body = m.group(1).strip(), m.group(2) + "\n"
    parts = rel.split("/")
    if not rel or "\\" in rel or rel.startswith("/") or ":" in parts[0] or any(p in ("",".","..") or p.lower()==".git" for p in parts):
        raise SystemExit(f"SECURITY BLOCK: unsafe extraction path '{rel}'")
    count += 1
    if not _in_profile(rel):
        continue
    cur = root
    for seg in parts:
        cur = cur / seg
        if cur.is_symlink():
            raise SystemExit(f"SECURITY BLOCK: symlink component in '{rel}'")
    target = cur.resolve()
    if not target.is_relative_to(root):
        raise SystemExit(f"SECURITY BLOCK: path escapes repo root '{rel}'")
    existed = target.exists()
    if existed and fill:
        continue
    out = target if not existed else target.with_name(target.name + ".smort-new")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(body, encoding="utf-8", newline="\n")
    if rel.startswith("scripts/verify/") and not rel.endswith(".py"):
        out.chmod(0o755)
    if not existed and (not rel.startswith("scripts/verify/") or rel == "scripts/verify/project-checks.sh"):
        manifest[rel] = hashlib.sha256(body.encode()).hexdigest()
    written += 1
assert count == 47, f"expected 47 blocks, found {count}"
if manifest and (not mf.exists() or fill):
    prev_files = {}
    if mf.is_file():
        try:
            prev_files = json.loads(mf.read_text(encoding="utf-8")).get("files") or {}
        except Exception:
            prev_files = {}
    merged_files = {**prev_files, **manifest}
    mf.parent.mkdir(parents=True, exist_ok=True)
    mf.write_text(json.dumps({"edition": edition, "version": tpl, "profile": profile, "files": dict(sorted(merged_files.items()))}, indent=2) + "\n", encoding="utf-8", newline="\n")
ga = Path(".gitattributes")
if not ga.is_symlink():
    ga_txt = ga.read_text(encoding="utf-8", errors="replace") if ga.is_file() else ""
    ga_lines = set(ga_txt.splitlines())
    add_rules = [r for r in ("verify/events/*.jsonl merge=union", "scripts/verify/** linguist-vendored") if r not in ga_lines]
    if add_rules:
        sep = "" if (not ga_txt or ga_txt.endswith("\n")) else "\n"
        ga.write_text(ga_txt + sep + "\n".join(add_rules) + "\n", encoding="utf-8", newline="\n")
suffix = "" if profile == "full" else f" (profile={profile})"
print(f"OK: extracted {written} smort {edition or 'v13'} files{suffix}.")
print(f"installed={tpl} latest={tpl} edition={edition} profile={profile}")
PY

# 3. Verify immediately (must exit 0)
scripts/verify/ci-guard --self-test \
  && scripts/verify/claim-check --self-test \
  && scripts/verify/smort-doctor

# 4. Optional: install hardened mechanical Git hooks (+ non-blocking index refresh & multi-harness agent rules/MCP config)
scripts/verify/install-hooks --refresh-index && scripts/verify/install-hooks --agents --target all
# Or merge read-only smort MCP config into a harness MCP JSON (all|claude|cursor|gemini|codex|vscode):
# scripts/verify/install-hooks --agents --target claude --write-mcp .mcp.json
```

Add local ephemeral caches to `.gitignore`:

```gitignore
verify/logs/
verify/code-index*.json
```

</details>

**Upgrading an existing `smort` repository (any older `YYYY-MM-DD.vN` → this file) in 1 command:**

```bash
scripts/verify/smort-upgrade --from smort.md --dry-run
scripts/verify/smort-upgrade --from smort.md --execute --bump-version
# Review any *.smort-new created for customized owner files, then clean up:
scripts/verify/smort-upgrade --cleanup-new --execute && scripts/verify/smort-doctor --strict
```

*(Prerequisites: Python `3.10+` stdlib, POSIX `bash 3.2+`, `git 2.38+`. Optional: OpenSSH `ssh-keygen` for signed attestations, [`gh`](https://cli.github.com/) for PR integration, [`gitleaks`](https://github.com/gitleaks/gitleaks) for external deep-gate secret scanning.)*

<details>
<summary><strong>Optional: Always-On Assistant Rules Snippet &amp; Tool Allowlist</strong> (<code>CLAUDE.md</code>, <code>.cursor/rules</code>, <code>.gemini/GEMINI.md</code>)</summary>

Paste into your agent's persistent rules or session-start hook to prevent chat-confirmation relapses and ensure 1-call post-compaction recovery:

```markdown
## smort orientation & autonomous-first law (always-on)
- Start every session and post-compaction resume with 1 call: `scripts/verify/smort resume --lane <lane> --compact`.
- Use 1-command lifecycle tools (`scripts/verify/smort <verb>` or direct `scripts/verify/*`): `smort-claim`, `smort-verify`, `smort-handoff`, `smort-integrate`, `smort-triage`, `smort-upgrade`, `slot-apply`, plus optional read-only stdio MCP (`scripts/verify/smort mcp`).
- Autonomous-first: NEVER stop in chat to ask settings questions or *"Should I proceed?"*. Stage verified `A0` work on `smort/dev` (`main` untouched), pre-build and verify `A1` PRs into `awaiting-slot`, and interrupt only for `A2` emergencies.
- Before raw grepping docs or code, run `scripts/verify/smort appendix --compact`, `scripts/verify/smort search "<query>" --format leane`, `scripts/verify/smort def <sym>`, `scripts/verify/smort explain <target>`, `scripts/verify/smort path <A> <B>`, `scripts/verify/smort affected <target> --compact`, or `scripts/verify/project-map --section "<heading>"`.
- Anti-circularity: never cite maps, indexes, handoffs, or lessons as verification proof for changed code — inspect live files and run `scripts/verify/gate` / `smort-verify`.
- Fact precedence: live code & tests > `PROJECT-MAP.md` > `ARCHITECTURE-TDD.md` > `PRD.md` > `HANDOFF.md` > `verify/LESSONS.md`.
```

**Optional harness shell allowlist** (eliminates routine popups while keeping `git push origin main`, `--force`, `gh pr merge`, and deploys gated):
- `scripts/verify/*`, `python3 scripts/verify/*`
- `git status*`, `git diff*`, `git log*`, `git fetch*`, `git branch*`, `git rev-parse*`, `git cat-file*`, `git merge-tree*`, `git notes*`, `gh pr list*`, `gh pr view*`, `gh pr checks*`
- `git checkout -b smort/*`, `git switch -c smort/*`, `git add*`, `git commit*`, `git push -u origin smort/*`, `git push origin smort/*`, `gh pr create*`

</details>

---

## Explainer Video (`04:31` · 1080p)

[![Watch the smort Narrated Explainer Video](./assets/smort_explainer_poster.jpg)](https://github.com/smolboon/smort/blob/main/assets/smort_explainer.mp4)

**[Watch `assets/smort_explainer.mp4`](./assets/smort_explainer.mp4)** · **[Direct Download (`17.67 MiB`, 1080p H.264 + AAC)](https://github.com/smolboon/smort/raw/main/assets/smort_explainer.mp4)** · **[Subtitles (`SRT`)](./assets/smort_explainer.srt)**

> *The video introduces the core `smort` architecture (`v5` 26-artifact layout). `smort v13` (`2026-12-13.v26`) builds on the same mental model with **47 artifacts** (`31` scripts/lib), a Turn-1 manual whose size is reported and not capped, tier-driven `resolve_gate_policy()`, isolated standalone-clone `smort-verify` + enforced schema-v2 Git Notes & optional OpenSSH signing, scoped `verify/events/*.jsonl` telemetry, structured mid-task continuation & stale-claim parking, dynamic `TASKS.md §9`, `project-map --progress` / `--appendix [--html]` / `--bootstrap`, automated `smort-triage` (7 triggers), zero-dep Self-Fixing CI (`smort ci-heal` + anti-weakening `ci-guard --diff-base`) & Self-Healing Prod (`smort prod-heal` + immutable `verify/heal-policy.json`), zero-dep SQLite WAL+FTS5 `code-index` v5 (unified cross-artifact graph, LEANE wire format, deterministic Louvain clustering, Tarjan bridges, hub-penalized `path`, `explain`, offline Canvas 2D HTML explorer, incremental SQLite `corpus` with SPDX License Wall), thin `smort` umbrella CLI + read-only stdio `smort mcp`, formal proof anti-cheat, and a 32-suite cross-platform CI harness.*

<details>
<summary><strong>Video Chapter Index (10 Chapters)</strong></summary>

| Timestamp | Chapter | Topic |
|---|---|---|
| `00:00` | **01 · Overview** | Stop Babysitting Your Coding Agents |
| `00:17` | **02 · The Problem** | Babysitting Trap vs. Unchecked Autonomy Collapse |
| `00:41` | **03 · What It Offers** | One Portable File → Zero-Dependency Repo Control Plane |
| `01:05` | **04 · Architecture** | 4-Layer Git-Native Control Plane, Precedence & Anti-Circularity |
| `01:34` | **05 · Autonomy & Slots** | `A0` / `A1` / `A2` Routing, Scheduled Owner Slots & 1-Line Replies |
| `02:07` | **06 · Code & Map Index** | Unified `PROJECT-MAP` + Native Zero-Dep `code-index`, Hub Bypass & `not_shown` |
| `02:38` | **07 · Verification Gates** | Red→Green, Mechanical Shields, Provenance Split & Clean-Checkout Verifier |
| `03:10` | **08 · Grading & Memory** | 8-Domain `T0–T3` + `k/n` Grading & Bi-Temporal Self-Healing Memory |
| `03:41` | **09 · Scale & Sanity** | Hot-Set & Perf Budgets, Linked Worktrees, `conflict-matrix` & Counted ROI |
| `04:07` | **10 · Get Started** | One-Prompt Setup, `< 0.2 s` Self-Extractor & `github.com/smolboon/smort` |

</details>

---

## Why `smort`?

Teams adopting coding agents typically hit one of two walls: **constant babysitting** (answering *"Continue?"* all day, untangling agent merge conflicts, re-explaining rules after compaction) or **unchecked autonomy collapse** (self-approved PRs, silently weakened tests/linters, leaked secrets in commit history, bloated instruction files, and unverified slop).

| Failure Mode | How `smort` Eliminates It Mechanically |
|---|---|
| **Interrupt fatigue (*"Proceed?"*)** | Risk-based **`A0` / `A1` / `A2` routing** + scheduled daily owner timeslots. `A0` work flows onto protected `smort/dev` continuously (`main` untouched); `A1` pre-builds into `awaiting-slot` for 1-line batch approval via `slot-apply`; `A2` interrupts only for real incidents. |
| **Honor-system self-approval & tampering** | Independent **`smort-verify`** pre-blocks control-plane/symlink tampering, scrubs sensitive env vars, runs verifier-owned `SCRIPT_DIR/gate` in a detached worktree, and writes **out-of-band Git Notes** (`refs/notes/smort-verify`, optionally OpenSSH-signed via `verify/allowed_signers`) enforced fail-closed by `smort-integrate` & `slot-apply`. |
| **Green test theater, proof cheats & slop** | Tier-driven `resolve_gate_policy()` (`T1`/`T2`/`T3` from `PROGRAM.md` `MATURITY_TARGET`), executable `AC-*` checks, `$SMORT_METRICS_OUT` → `ratchet-check`, strict `BASE..HEAD` Red→Green SHAs + detached-worktree `--verify-red-cmd`, single-pass formal proof anti-cheat (Dafny, Lean 4, Coq, Verus, Kani) + Blood/C23 anti-cheat, LF-only nonce-framed diff & commit-history secret scanning, protected suppression guards, tightening `max_debt` ratchets, and `claim-check` / `ci-guard`. |
| **Context cliffs & startup token burn** | **Read-first `STOP-READING` manual** (size reported, not capped; `§7–§8` stay unread), Dual Hot/Cold split (JIT-lean `AGENTS.md` `7.9 KB` + `PROGRAM.md` `3.3 KB` + `HANDOFF.md` `1.3 KB` = **`12.5 KB` Day-1 Hot Set** + Cold `docs/PLAYBOOK.md` & `docs/OPERATIONS.md`; sizes reported, no `.md` size ceiling), fast 1-call `smort-resume` (with `@continue` mid-task Continuation Packets), and structured `smort-handoff --auto` checkpoints. |
| **Blind grepping, onboarding lag & scaling cliffs** | **`PROJECT-MAP.md` + SQLite FTS5 `code-index` v5 + `_smort_graph.py` + `_smort_viz.py`**: unified cross-artifact knowledge graph across **15+ languages** (Code ↔ Tests ↔ Constituents ↔ Tasks ↔ ADRs ↔ Findings ↔ Lessons), batched SQLite WAL+FTS5 BM25F `search` (0-git fresh fast-path, ID/C++-safe, phrase/bool, LEANE wire grammar, `bytes/4` locator-degrading budget, live on-disk literal floor, pluggable `--accel` / `--backend xerj`), `def`, `[lexical-only]` `callers`, deterministic Louvain clustering, Tarjan bridges & surprises, hub-penalized `path`, `explain`, Day-0 `project-map --bootstrap`, zero-CDN CSP-hardened Canvas 2D HTML explorer & `smort dashboard`, and warm persistent-SQLite stdio `smort mcp` (`0.32 ms` queries). |
| **Arbitrary line caps, stalls & multi-agent races** | Cohesive single-scope tickets (**no 400-line cap**) paired with **Risk-Sliced Review Maps** and exact 40-char `head_sha` TOCTOU pinning; atomic Git CAS claiming (`smort-claim`, `--resume`, `--park-stale`), `base:tasks/` authority, `D-nnn` ADR & new-dep `A1` guards, sharded `verify/events/*.jsonl` telemetry, dynamic `TASKS.md §9`, automated `smort-triage` (`scan` + `promote`), parallel `conflict-matrix`, and sharded `smort-handoff` / `lessons-reflect` (no byte or line ceiling). |

---

## How It Works

### Continuous `A0` / `A1` / `A2` Delivery & Timeslot Flow

![Continuous A0 / A1 / A2 Delivery & Timeslot Flow](./assets/smort-delivery-workflow.svg)

*Dual-theme Archify workflow diagram: `smort-resume` and `smort-claim` (CAS) route tickets by approval class — `A0` work flows through Red→Green builds, `gate --fast`, env-scrubbed `smort-verify` (`refs/notes/smort-verify`), and fail-closed `smort-integrate` (`smort/dev` by default or `main` per `D-001`), `A1` work pre-builds into `awaiting-slot` for `T-45` `conflict-matrix` → `T-15` freeze → `T-10` SHA-pinned `gate-brief` and one-line `slot-apply --execute --push`, and `A2` incidents escalate immediately to the owner.*

### 4-Layer Git-Native Architecture

![smort 4-Layer Git-Native Control Plane Architecture](./assets/smort-architecture.svg)

*Dual-theme Archify architecture diagram: four layers separate Owner Specs & Timeslots (`PRD.md`, `PROGRAM.md`, `gate-brief` → `slot-apply`), Knowledge Graph & Memory (`PROJECT-MAP.md`, `ARCHITECTURE-TDD.md`, `code-index` v5 FTS5/Louvain/Canvas, `TASKS.md`), Execution Lanes (`smort` CLI / warm `smort mcp`, parallel `smort/T-nnn` builders, serialized `smort-integrate`), and the Zero-Trust Verification Boundary (`_smort_lib.py`, env-scrubbed `smort-verify` + OpenSSH-signed Git Notes, in-process `gate`, anti-cheat guards, and `conflict-matrix` / `lessons-reflect`).*

### The 6-Step Lifecycle

1. **Zero-Question Install (`smort/install` → `smort/dev`):** Agents read `§0–§6` only, apply `ASSUMPTION:` defaults, extract all 47 files (`SMORT_PROFILE=full`, or `lite`/`standard`) + `verify/smort-manifest.json`, map specs/code, queue async `D-001`, and immediately branch green-only `smort/dev` (`main` untouched).
2. **1-Call Resume, Mid-Task Continuation & Atomic Claim:** Every session runs `smort-resume --lane <lane> --compact` (live `@health`, `@progress`, `@dnt`, `@continue` Continuation Packet when on `smort/T-nnn`, hot docs, and ready queue in one parallel call), then claims off authoritative `base:tasks/` via `smort-claim` (enforcing `D-nnn` ADR prerequisites, create-only Git CAS push + rollback/retry; `--resume` to pick up an in-flight branch; `--park-stale` to salvage abandoned claims safely).
3. **Orient & Build Red→Green:** Builders orient with `code-index query`/`affected` and `project-map --section`, commit failing checks first (`Red` SHA strictly inside `BASE..HEAD`), build cohesively inside `base`-authoritative `touch_set` (no 400-line cap; new runtime deps automatically require `A1`), run a SINE subtraction pass, write structured `smort-handoff --auto` checkpoints, and log discoveries via `lessons-reflect log`.
4. **Parallel Gate & Env-Scrubbed Verification:** `gate --fast --emit-pow` resolves `resolve_gate_policy()` from `PROGRAM.md`, aborts immediately on immutable tampering, runs static checks concurrently with inline failure snippets, executes `auto` `AC-*` checks, runs trusted `$SCRIPT_DIR/project-checks.sh` (piping emitted `$SMORT_METRICS_OUT` directly into `ratchet-check`), and ends with `smort-done`. An independent verifier runs `smort-verify T-nnn --verifier <id> --review-manifest <json> --execute --push` (scaffolding manifests with `--init-review-manifest`) in an env-scrubbed detached worktree, writing schema-v2 `refs/notes/smort-verify` (policy tier, AC results, metrics, red/green, review rules, negative control) + `verify/events/T-nnn.jsonl` + `## Log` before updating the branch.
5. **Continuous `A0` Promotion & Scheduled Owner Timeslots:** Attested `A0` tasks promote via `smort-integrate` onto `smort/dev` (or `main --allow-main` per `D-001`), auto-updating `## Log`, dynamic `TASKS.md §9`, and `verify/events/`; `A1` PRs wait in `awaiting-slot`. Before each timeslot, Integration reconciles (`conflict-matrix` + `smort-handoff --rollup` + `project-map --sync-status`) and emits a 1-screen `gate-brief` (`M0` + up to 5 Risk-Sliced `A1` PRs + `D1..` decisions + pinned 40-char `head_sha` + event-backed ROI). You reply once:
   ```text
   approve M0 M1 M2; hold M3 M4 (needs load test); D1 A; D2 defer
   ```
   `slot-apply --manifest verify/logs/slot.json --reply "<reply>" --execute --push` enforces `M0` + `A1` security guards, Git Notes / SSH signature & `head_sha` pins, merges exact `pinned_sha`, writes sequential `D-nnn` ADRs, `## Log`, `verify/events/`, and `TASKS.md` updates on `main` before push, and logs a receipt.
6. **Nightly Deep Audit, Automated Triage & Completion Mode:** A timeboxed nightly pass runs `gate --full --lane integration`, updates 8-domain `AUDIT.md` + `AUDIT-LOG.md`, synthesizes `verify/LESSONS.md`, rolls up `HANDOFF.md`, runs `smort-triage scan` & `promote` to turn unbuilt features, open findings, regressions, stale flags, and CVEs into deduped, 3-Outcome-Triaged ready tickets, refreshes `project-map --sync-status`, and switches automatically to quiet **`maintenance` mode** once all `Must` features and target tiers pass.

---

## Core Pillars

### 1. Tiered Context Architecture & Precedence

Startup context stays lean by splitting Hot state from on-demand Cold manuals and reporting sizes via `ratchet-check --verify-config --budgets verify/budgets.json --check-hot-set` (no byte or line ceiling is enforced on `.md` files):

| Tier | Loaded When | Files / Commands | Measured Footprint (`smort v13`) |
|---|---|---|---|
| **Tier 0: Turn-1 Guard** | Initial read of `smort.md` only | Top-of-file directive + `<!-- SMORT-STOP-READING-HERE -->` | **Reported, not capped.** `smort-doctor` and `tests/verify_smort.py` print the UTF-8 size; nothing fails on it. `§7–§8` stay unread. |
| **Tier 1: Hot Set** | Every session start / resume (`smort resume --compact`) | `AGENTS.md` (**`7,894 B`**), `PROGRAM.md` (**`3,261 B`**), `HANDOFF.md` (**`1,331 B`**) + `handoffs/*.md`, `verify/LESSONS.md`, `AUDIT.md §1`, latest `AUDIT-LOG.md` | **Reported, not capped.** Starter Day-1 Hot Set: **`12,486 B`** (`~3,122` tok); JIT-lean `AGENTS.md` with no `.md` byte/line ceiling |
| **Tier 2: Cold Manuals & Specs** | On demand per task / event | `project-map --appendix [--html]` (New-Hire Truth Appendix + Mermaid/Canvas) & `project-map --section "<heading>"` (`docs/PLAYBOOK.md::§3.4`, live redacted read + `not_shown`) | Keeps `docs/PLAYBOOK.md` (`27.6 KB`), `docs/OPERATIONS.md` (`21.3 KB`), `PRD.md`, `ARCHITECTURE-TDD.md`, and `tasks/archive/` out of startup context |
| **Tier 3: SQLite FTS5 Knowledge Graph & Read-Only MCP** | Before grepping or editing | `smort search --format leane`, `def`, `callers`, `explain`, `path`, `affected`, `map --html`, `dashboard`, `corpus`, `bench`, or stdio `smort mcp` (`<=8` tools, `<5 KB` schema) | Batched SQLite WAL+FTS5 store (`verify/logs/code-index*.db`) across **15+ languages** + docs/ADRs/tasks/findings/lessons (`0.32 ms` warm MCP query) |

- **Rule Precedence:** `Owner Hard Rules (AGENTS.md §1.0)` **>** `AGENTS.md §1` **>** `smort.md` **>** `task prompt`
- **Fact Precedence:** `live code & tests` **>** `PROJECT-MAP.md` **>** `ARCHITECTURE-TDD.md` **>** `PRD.md` **>** `HANDOFF.md` **>** `verify/LESSONS.md`
- **Anti-Circularity:** Indexes, maps, handoffs, and lessons accelerate navigation only — never verification proof for freshly edited code or gates.

### 2. Zero-Trust Verification, Security & Anti-Slop

- **Tier-Driven Gate Policy & Out-of-Band Cryptographic Attestation:** `resolve_gate_policy()` maps `PROGRAM.md`'s `MATURITY_TARGET` (`mvp`→`T1`, `production`→`T2`, `hardened`→`T3`) plus task attributes (`approval`, `contract_only`, `depends_on` `D-nnn` ADRs, `AC-*`, 17+-manifest `new_runtime_deps`, matched `verify/review-rules.json`) into concrete gate requirements: `T2+` enforces Red→Green + `review_rules_checked` + `code-index verify-docs`; `T3` forces `--full`, external secret scanning, and OpenSSH-signed notes. `smort-verify` pre-blocks tampering & multi-hop symlink/gitlink escapes, scrubs sensitive/hijack env vars, runs verifier-owned `SCRIPT_DIR/gate` + base-authoritative `AC-*` checks inside an **isolated standalone clone** (`--no-local --no-shared`), verifies `--review-manifest` (100% reviewable coverage), anchors `--findings` verbatim against the review diff, and writes schema-v2 `refs/notes/smort-verify` (`verified_code_hash`, `policy_tier`, `ac_results`, `red_green`, `metrics`, `review_rules_checked`, `negative_control`, `coverage_rate`, `findings`) enforced end-to-end by `verify_attestation()` in `smort-integrate` & `slot-apply` (plus cross-task `base_sha` contract invalidation and committed `verify/events/<tid>.jsonl` & `## Log`).
- **`base`-Authoritative Policies, Dep Escalation & Unconditional `M0` Guards:** `touch-set-check`, `smort-verify`, `smort-integrate`, and `slot-apply` read `touch_set`, `approval`, `AC-*`, `depends_on` (`T-nnn` and fail-closed `D-nnn` ADRs), `DO_NOT_TOUCH`, additive `A1_SENSITIVE_PATHS`, `verify/review-rules.json`, and `PROGRAM.md` freezes from the base ref — blocking branch `A1 → A0` downgrades, branch-only `A0` self-minting, `A0` new direct runtime deps without a dep-scoped accepted ADR, unmet `D-nnn` prerequisites, `touch_set` widening, unscoped `verify/events/` edits, and unauthorized `M0` control-plane/sensitive edits.
- **Anti-Bypass Diff & Formal Proof Defense:** LF-only nonce-framed `iter_unified_diff` defeats commit-msg spoofing, `\r`/`\u2028` desync, spaced paths, `diff.noprefix`, and `.gitattributes -diff`; streaming `-m`/`%B`/`.env`/entropy scans catch buried secrets; single-pass multiline-aware lexers catch formal proof cheats (`assume`/`sorry`/`sorryAx`/`admit`/`{:verify false}`/`decreases *`) across Dafny, Lean 4, Coq, Verus, and Kani with accepted-ADR `D-nnn` validation, plus C23/FTLC (`[[assume(false)]]`, `assert(true)`/`assert(1)`) and Blood (`@skip`, `#[ignore]`, `todo!()`, deleted `@test`/`property` blocks) anti-cheat guards.
- **Immutable Control Plane & Zero-Pollution Hygiene:** Locks `scripts/verify/*` (exempting untouched Day-1 `project-checks.sh` stub during bootstrap), `.githooks/*`, all top-level `verify/*.json` (incl. `heal-policy.json`, `baseline.json`, `flaky.json`, `review-rules.json`), `verify/allowed_signers`, `verify/lessons/human.jsonl`, `AGENTS.md`, `PROGRAM.md`, `PRD.md`, `docs/decisions/**`, `.gitattributes` (any depth), `.gitmodules`, `160000` gitlinks, `120000` symlinks, and build-runner configs (`conftest.py`, `Makefile`, `setup.py`, `build.rs`, `.cargo/config*`, `.npmrc`, `vite.config.*`, `CMakeLists.txt`, `build.gradle*`, `pom.xml`, `deno.json*`, `bunfig.toml`, `requirements*.txt`, `Gemfile`, `composer.json`, `*.csproj`, `workspace.blood`, `blood.toml`, `package.blood`, `build.zig*`, `ftlc.toml`, `vcpkg.json`). All 30 Python files set `sys.dont_write_bytecode = True` and use atomic writes (with optional `SMORT_PYCACHE=1` ephemeral bytecode caching isolated inside gitignored `verify/logs/pycache`).

### 3. Polyglot Code Graph & Native BM25 Autoindex (`code-index` v5), Living Appendix & Memory

- **Incremental Polyglot Graph & Multi-Format Okapi BM25:** Indexes **15+ languages** — Python (`ast`), TypeScript/JavaScript (`.ts/.tsx/.js/.jsx/.mjs/.cjs/.mts/.cts`), Rust, Go, Java/Kotlin, C/C++, C#, **Blood (`.blood`), Zig (`.zig`), Swift (`.swift`), Ruby (`.rb`), PHP (`.php`)**, Terraform/HCL, SQL, and Shell — plus nested manifests (depth 3), `tsconfig.json` `paths`/`"extends"`/barrels, and a stat-cached secret-redacted multi-format corpus (code, Markdown docs, `D-nnn` ADRs, `T-nnn` tasks, `verify/events/*.jsonl`, `verify/lessons/*.jsonl`, configs). `code-index search` ranks across all formats with SQLite FTS5 BM25F + redacted `file:start-end` snippets (`--kind`, `--file`, `--context`, optional `--accel auto|off|ftlc|blood|xerj` / `--backend xerj`); `code-index map` generates a Day-0 zero-config structural TOC before `PROJECT-MAP.md` exists; `code-index corpus` indexes local reference repos with an automatic SPDX License Wall.
- **Living New-Hire Codebase Appendix (`project-map --appendix`):** Binds every constituent to observed commit freshness against `refs/notes/smort-verify` attestations, open P0–P2 findings, `verify/flaky.json`, `AUDIT.md §2` domain gaps, active ADRs, and `code-index` symbols — immediately showing any newly onboarded developer or agent **What Works (`WORKING`)**, **What Isn't Working / Needs Attention (`STALE` / `DEGRADED`)**, and **What Is Lacking (`IN-PROGRESS` / `LACKING`)**, with live rollups surfaced in `smort-resume` (`@appendix`) and `smort-doctor` (`codebase_freshness`).
- **Fast & Sound Analysis:** Single `git ls-files -z -t` pass + `os.lstat()`, 0-git SQLite query fast-path on fresh DBs, batched `executemany` WAL+FTS5 ingestion, compiled regex comment-stripping (`6.76 ms` on 200 KB Rust), `ProcessPoolExecutor` large-build scaling (`>= 128` dirty files), `O(1)` Go/Java import resolution, JS `${...}` templates & TSX `</div>`/`++` handling, Python decorators/default-args, iterative cycle DFS, exact `affected`, multi-hop runtime-only hub `bypass`, and strict 9-col `verify-docs`.
- **Objective 8-Domain Grading (`AUDIT.md`):** Binary `T0–T3` tiers + `k/n` ratios across Correctness, Architecture, Security, Performance, Code Quality, Verifiability, Operational Readiness, and Delivery — paired with tightening `max_debt` ratchets and boundary-matched `D-nnn` ADR overrides.
- **Bi-Temporal Self-Healing Memory (`lessons-reflect`):** Sharded `O_APPEND` logging, isolated immutable `verify/lessons/human.jsonl` 3× overrides, SHA-256 dedup & file-fingerprint staleness retirement, `ref-day=YYYY-MM-DD` immunity to midnight `00:00 UTC` CI drift, no default byte ceiling (optional opt-in `O(log K)` `--max-bytes` compaction), and batched `--as-of` time travel.

---

## Day-to-Day CLI Reference

```bash
# 1. Start session (or continue active smort/T-nnn), inspect 1-screen status, check health & claim atomically
scripts/verify/smort status                                             # 1-screen fleet, staged M0, awaiting-slot, Living Appendix & Self-Healing snapshot + next command
scripts/verify/smort-resume --lane backend --agent codex --compact
scripts/verify/smort-doctor --strict                                    # or --fix-safe (dry-run default; add --execute for safe local hygiene repair)
scripts/verify/smort-claim --lane backend --agent codex --compact       # or --resume / --park-stale

# 2. Orient in code, blast radius, unified cross-artifact graph & cold manuals (or connect read-only `scripts/verify/smort mcp`)
scripts/verify/smort impact --compact                                   # Transitive Git-diff blast radius (tests, ADRs/tasks/findings/incidents, Tarjan bridges & A1 risk)
scripts/verify/smort appendix --html --write verify/logs/appendix.html  # Zero-CDN Canvas 2D truth explorer
scripts/verify/smort search "D-001 token rotation" --format leane       # SQLite FTS5 BM25F + locator-degrading budget
scripts/verify/smort def verify_bearer_token && scripts/verify/smort callers verify_bearer_token
scripts/verify/smort explain src/auth/guard.py && scripts/verify/smort path src/api/routes.py src/auth/guard.py
scripts/verify/smort affected src/auth/guard.py --compact               # importers + tests + ADRs + tasks + findings + lessons
scripts/verify/smort map --html --out verify/logs/map.html              # Day-0 zero-config structural map + Louvain clusters
scripts/verify/smort dashboard --out verify/logs/dashboard.html         # Unified 5-tab offline cockpit (Dark/Light toggle + directional upstream/downstream blast-radius graph)
scripts/verify/smort accel status && scripts/verify/smort accel build   # Inspect/build optional C23/FTLC native accelerator (`batch-strip` in `code-index build --accel auto|ftlc`)
scripts/verify/smort bench --iterations 3                               # PLAYBOOK §4.4 A/B latency & accelerator check
scripts/verify/project-map --bootstrap --write PROJECT-MAP.draft.md     # Non-destructive Day-0 Path B draft
scripts/verify/code-index corpus index ref-lib ../ref-repo && scripts/verify/code-index corpus search ref-lib "retry" --format leane
scripts/verify/project-map --section "docs/PLAYBOOK.md::§3.4"           # live cold read

# 3. Run parallel gate (w/ base AC-*, --metrics-file & optional redacted SARIF 2.1.0), handoff & verify in isolated clone
scripts/verify/gate --fast --red-sha <red-sha> --verify-red-cmd "pytest tests/test_auth.py" --sarif verify/logs/gate.sarif --emit-pow --emit-pr
scripts/verify/fake-work-scan --sarif verify/logs/scan.sarif            # Zero-dep redacted SARIF 2.1.0 security scan export
scripts/verify/smort-handoff --agent codex --auto --state "in-review" --next "verifier check" --compact
scripts/verify/smort-verify T-014 --init-review-manifest verify/logs/review.json
scripts/verify/smort-verify T-014 --verifier reviewer-2 --review-manifest verify/logs/review.json --red-sha <red-sha> --verify-red-cmd "pytest tests/test_auth.py" --negative-control "Missing authz fails" --execute --push --compact
# 1-command OpenSSH signer setup, signed verification & cryptographic attestation inspection:
scripts/verify/smort-verify --init-signers --verifier reviewer-2 --pubkey <pubkey-path> --dry-run
scripts/verify/smort-verify T-014 --verifier reviewer-2 --review-manifest verify/logs/review.json --red-sha <red-sha> --verify-red-cmd "pytest tests/test_auth.py" --findings verify/logs/findings.jsonl --sign-key ~/.ssh/smort_ed25519 --execute --push --compact
scripts/verify/smort-verify --inspect-note HEAD

# 4. Promote attested A0 work, sync progress/audit, triage continuous backlog & record memory
scripts/verify/smort-integrate T-014 --execute --push --delete-source --compact
scripts/verify/project-map --progress --compact && scripts/verify/project-map --sync-status --dry-run
scripts/verify/smort-doctor --sync-audit
scripts/verify/smort-triage scan --execute && scripts/verify/smort-triage promote --dry-run
scripts/verify/code-index --check-map --cycles && scripts/verify/code-index verify-docs --strict
scripts/verify/code-index bypass src/auth/guard.py --pattern "jwt\.decode"
scripts/verify/ratchet-check --verify-config --budgets verify/budgets.json --check-hot-set
scripts/verify/lessons-reflect log --task T-014 --topic auth.guard --outcome useful --note "Check authz before existence" --files src/auth/guard.py
scripts/verify/lessons-reflect build --if-stale

# 5. Pre-slot reconciliation, brief & deterministic owner-reply execution
scripts/verify/conflict-matrix --worktree isolated
scripts/verify/smort-handoff --rollup --prune-hours 24 --compact
scripts/verify/gate-brief --slot "Evening 18:30" --max-prs 5 --json-out verify/logs/slot-manifest.json
scripts/verify/slot-apply --manifest verify/logs/slot-manifest.json --reply "approve M0 M1; hold M2 (load test); D1 A" --dry-run --push
scripts/verify/slot-apply --manifest verify/logs/slot-manifest.json --reply "approve M0 M1; hold M2 (load test); D1 A" --execute --push   # add --bookkeeping-pr for branch-protected main

# 6. Self-Fixing CI & Self-Healing Prod (governed by immutable verify/heal-policy.json)
scripts/verify/smort ci-heal ingest --dir verify/logs/ci-artifacts --json   # Ingest JUnit XML, logs & GitHub workflow_run JSON artifacts
scripts/verify/smort ci-heal init-workflow --dry-run                        # Scaffold hardened workflow_run CI-healing workflow (ci-guard compliant)
scripts/verify/smort prod-heal drill --json                                 # Offline GameDay readiness checks (policy, probes, rollback & allowlist guards)
scripts/verify/smort prod-heal init-workflow --dry-run                      # Scaffold hardened scheduled/dispatch prod-healing workflow
```

### Owner Settings & Exit-Code Contract

| Setting (`PROGRAM.md §0` / `AGENTS.md §0`) | Default (`ASSUMPTION:` until first slot) | Purpose |
|---|---|---|
| `{{AVAILABILITY_SLOTS}}` | `Morning 08:30–08:45`, `Evening 18:30–18:45` | Scheduled review windows; zero non-`A2` pings between slots |
| `{{A0_FLOW}}` | `stage-smort-dev` (optional `auto-merge-main` per `D-001`) | Stages verified `A0` work on green-only `smort/dev` (`main` untouched) |
| `{{A1_SENSITIVE_PATHS}}` | `auth,oauth,rbac,billing,payment,migration,schema,infra,terraform,.github,security,crypto,secret` | Strictly additive patterns forced to `A1` by `touch-set-check` & `smort-integrate` |
| `{{MATURITY_TARGET}}` | `production` (`mvp` / `production` / `hardened`) | Target tier (`T1` / `T2` / `T3`) across all 8 domains in `AUDIT.md` |
| `{{MAX_OPEN_PRS}}` / `{{MAX_SLOT_PRS}}` | `5` concurrent `A1` PRs / `5` per slot (always admits `≥ 1`) | Anti-rubber-stamp slot pacing; **no per-ticket line cap** + Risk-Sliced Maps (`≥ 300 L`) |
| `{{USAGE_CAP}}` | `70%` | Scales back to morning slot and pauses nightly audit near plan limits |

| Exit | Meaning |
|---:|---|
| **`0`** | Pass / clean / succeeded (including idempotent already-merged no-ops) |
| **`1`** | Gate, security, scope, attestation/signature, TOCTOU `HEAD MOVED`, tamper, conflict, or health failure |
| **`2`** | Usage/flag error, invalid `--base`/`--agent`/`MAX_PR_LINES`, forbidden lane/base, missing `--sign-key`, or `UNVERIFIABLE` (unwired `project-checks.sh` / missing external scanner in `--full`) |
| **`3`** | Ambiguous match (`project-map --section`, `code-index`) |
| **`4`** | Not found, empty queue, release freeze / maintenance pause, or `NEEDS_DECISION` confirmation / shrink-guard |

---

## Detailed Reference & Release Notes

<details>
<summary><strong>All 47 Self-Extracted Artifacts &amp; Script Flags Reference</strong> (12 Templates · 31 Scripts/Lib · 4 Configs)</summary>

#### Templates (12)

| Path | Tier | Purpose |
|---|---|---|
| `AGENTS.md` | **Hot (`7.9 KB`, uncapped)** | Project facts, hard rules `1.0–1.8`, active budgets, daily commands, security boundaries (`verify/allowed_signers` format), cold manual pointers, starter Known Mistakes (`M1–M3`) |
| `PROGRAM.md` | **Hot (`3.3 KB`, uncapped)** | `§0` availability slots, `A0` flow, roster/solo fast-path, freezes, caps, trusted authors + compact `A0`/`A1`/`A2` rules |
| `HANDOFF.md` | **Hot (`1.3 KB`, uncapped)** | Crash-safe 3-section resume rollup written/pruned by `smort-handoff` alongside per-agent `handoffs/<slug>.md` (with `## Checkpoint` blocks & 7d gate health) |
| `docs/PLAYBOOK.md` | Cold (`27.6 KB`) | Stack presets, Reference-Coding + License Wall, SINE discipline, isolated-clone `smort-verify` & schema-v2 `refs/notes/smort-verify` protocol, review manifests/findings/rules, 7-Question Benchmark Check, QA bar, slop list, DoD, PR checklist |
| `docs/OPERATIONS.md` | Cold (`21.3 KB`) | Loop diagram, daily/nightly rhythm, reconciliation, `A0` promotion, rollback, `A2` hotfix, completion mode, 3-Outcome Triage, slot brief & `slot-apply` (`--bookkeeping-pr`) syntax |
| `DEVELOPMENT-WORKFLOW.md` | Cold (`5.5 KB`) | One-page canonical map of artifacts and flow from idea to completion |
| `PRD.md` | Cold (`3.5 KB`) | Owner-owned requirements, personas, JTBD, metrics, FR/NFR, MoSCoW, non-goals, compliance |
| `PROJECT-MAP.md` | Cold (`10.9 KB`) | Feature Index (`F-nnn`), Constituents (`S*.C*`), generated TOC, Epistemic Dependencies, External Deps/Licenses, generated Build Order & Critical Path |
| `ARCHITECTURE-TDD.md` | Cold (`9.5 KB`) | Topology, durable vs. invocation state, API contracts (`verify-docs`), Auth/Hub Bypass boundaries, STRIDE + abuse modeling, ADRs (standalone `- Status:`), `$SMORT_METRICS_OUT` / `verify/flaky.json`, task derivation |
| `TASKS.md` | Cold (`23.2 KB`) | Task YAML schema (incl. `## Findings`, `## Log`, `D-nnn` deps, `claimed_at`, `source_fingerprint`, `AC-*`), atomic `smort-claim` (`--resume`/`--park-stale`), §5 delegation algorithm, 7 triggers (`smort-triage`), dynamic 13-col §9 dashboard + colored Mermaid DAG |
| `AUDIT.md` | `§1` Hot (`13.8 KB`) | Completion dashboard (`smort-doctor --sync-audit`), 8-domain scorecard (`T0–T3` + `k/n`), `## 3. Findings` (`smort-triage`), binary tier checklists |
| `AUDIT-LOG.md` | Latest Hot (`1.6 KB`) | Append-only nightly audit history |

#### Shared Core & Executable Scripts (31)

| Path | Key Flags / Subcommands | Role |
|---|---|---|
| `scripts/verify/smort` | `<verb> [...]`, `status`, `impact`, `mcp`, `dashboard`, `bench`, `accel status\|build\|bench` | Thin in-process umbrella CLI (`SMORT_SUBPROCESS=1` fallback; `status\|impact\|resume\|search\|def\|callers\|affected\|explain\|path\|hubs\|bypass\|map\|appendix\|bootstrap\|dashboard\|bench\|accel\|corpus\|ci-heal\|prod-heal\|verify\|gate\|claim\|doctor\|...`): `status` renders a 1-screen fleet, staged `M0`, `awaiting-slot`, Living Appendix & Self-Healing snapshot + next-command recommendation; `impact` computes transitive Git-diff blast radius (covering tests, ADRs/tasks/findings/incidents, Tarjan bridges & `A1_SENSITIVE_PATHS` risk level); plus persistent-SQLite warm strictly read-only stdio JSON-RPC MCP server (`smort mcp`, `WarmDbHandle` + warm `smort_appendix`, ≤8 tools, `<5 KB` schema, mandatory `S.redact_secrets()`) |
| `scripts/verify/_smort_graph.py` | *(internal non-exec module)* | Batched `executemany` SQLite WAL+FTS5 store (`verify/logs/code-index*.db`, `ENABLE_FTS5` fallback), `is_db_fresh_fast()`, persistent read-only `WarmDbHandle`, entity-ID/`C++`-safe tokenizer, weighted BM25F, zero-dep glossary synonym expansion, phrase/bool/`NEAR`/`prefix*`, pre-insert secret redaction, FTS5-prefiltered `query_callers`, unified cross-artifact detectors (Code ↔ Tests ↔ Constituents ↔ Tasks ↔ ADRs ↔ Findings ↔ Lessons ↔ Docs), deterministic pure-Python Louvain clustering, Tarjan articulation/bridges, surprising edges, hub-penalized Dijkstra `path`, `explain`, LEANE formatter + `bytes/4` locator budget, live literal floor, incremental SQLite `corpus` |
| `scripts/verify/_smort_viz.py` | *(internal non-exec module)* | Zero-CDN CSP-hardened offline HTML5 Canvas 2D explorer (`map --html`, `appendix --html`), unified 5-tab `smort dashboard` cockpit with Dark/Light theme toggle + directional upstream/downstream blast-radius graph highlighting (Living Appendix + interactive pan/zoom Architecture Graph + Task Board + Findings & Lessons + **Self-Healing CI & Prod** cockpit), Mermaid `flowchart TD` generator, and topological "Start Here" onboarding reading order |
| `scripts/verify/_smort_deps.py` | *(internal non-exec module)* | Circular-import-safe zero-dep 17+-manifest runtime dependency parser (incl. Blood `workspace.blood`/`blood.toml`/`package.blood`, Zig `build.zig.zon`, FTLC `ftlc.toml`, `vcpkg.json`) & `detect_new_runtime_deps()` (lazily re-exported via `_smort_lib.py`) |
| `scripts/verify/_smort_truth.py` | *(internal non-exec module)* | Dynamic progress rollup, O(1) batched `compute_constituent_freshness()`, Living Codebase Appendix builder/renderer, flaky quarantine, contract invalidation & SPDX License Wall (lazily re-exported via `_smort_lib.py`) |
| `scripts/verify/_smort_lib.py` | `--gate-meta`, `--gate-policy`, `--run-ac [--base]`, `--check-flaky`, `--log-event`, `--progress`, `--appendix`, `--resolve-base`, `--resolve-main`, `--a1-sensitive`, `--code-hash`, `--check-immutable [--head]`, `--code-lines`, `--review-files`, `--review-diff` | Shared zero-dep core facade (non-exec, `dont_write_bytecode = True`, PEP 562 lazy re-exports of `_smort_deps` & `_smort_truth`, opt-in `configure_ephemeral_pycache()`): thread-safe read-only Git memoization (`.git` state-signature auto-invalidation), single-call `git_repo_snapshot()`, `resolve_gate_policy()` (T1/T2/T3 tier matrix, fail-closed `D-nnn` ADR & new-dep guards), base-auth `AC-*` runner, full schema-v2 `verify_attestation()`, sharded `verify/events/*.jsonl` + usage telemetry + `## Log` appender, streaming history secret scan, multi-hop symlink/gitlink guard, review/findings/rules engines, concurrent retry-merged Git Notes + OpenSSH `ssh-keygen -Y` |
| `scripts/verify/smort-resume` | `--lane`, `--agent`, `--topic`, `--max-chars`, `--compact`, `--json`, `--offline` | 1-call parallel startup + mid-task continuation packet (`@health`, `@progress`, `@appendix` codebase truth, `@dnt`, `@continue` on `smort/T-nnn` & detached HEAD, checkpoint-aware handoff highlights, `USAGE_CAP`/`SPEND_CAP` alerts, `base:verify/review-rules.json` for verifier lane, `code-index` peek, `base:PROGRAM.md`, defanged `<untrusted_source>` PR framing, `not_shown`) |
| `scripts/verify/smort-claim` | `[T-nnn]`, `--lane`, `--approval`, `--agent`, `--base`, `--resume`, `--rebase`, `--park-stale`, `--stale-hours`, `--retries 3`, `--ignore-lifecycle`, `--dry-run`, `--execute`, `--push`, `--offline`, `--compact`, `--json` | Atomic task claimer reading `base:tasks/` + `tasks/archive/`, enforcing `ready`/task+`D-nnn`+constituent deps/freeze/`DO_NOT_TOUCH`, create-only CAS push, `--resume` (dry-run safe, divergence-checked), `--park-stale` WIP-preserving stale-claim recovery (pushes `refs/smort/parked/`, `--force-with-lease` delete, refreshes `TASKS.md`), `## Log` + `verify/events/` logging, rollback & retry |
| `scripts/verify/smort-verify` | `<T-nnn>`, `--verifier`, `--review-manifest`, `--init-review-manifest`, `--init-signers`, `--inspect-note`, `--findings`, `--mode`, `--lane`, `--sign-key`, `--notes-only`, `--red-sha`, `--verify-red-cmd`, `--allow-no-red`, `--allow-no-red-reason`, `--record-blocked`, `--negative-control`, `--full`, `--dry-run`, `--execute`, `--push`, `--compact`, `--json` | Zero-trust isolated-clone verifier (`git clone --no-local --no-shared`, safe Git config): tier-driven `resolve_gate_policy()`, `--init-review-manifest` scaffolding, 1-command OpenSSH `verify/allowed_signers` setup (`--init-signers`) & cryptographic attestation inspection (`--inspect-note`), upfront `--sign-key` fail-fast, pre-clone tamper/symlink block, 100%-coverage manifest verification, anchored findings (blocks `verified` on open P0/P1), `O_NOFOLLOW` out-of-tree `SMORT_METRICS_OUT`, base-authoritative `AC-*` runner, schema-v2 `refs/notes/smort-verify`, `## Log` + `verify/events/` recording |
| `scripts/verify/smort-handoff` | `--agent`, `--rollup`, `--auto`, `--mode`, `--task`, `--state`, `--next`, `--blocker`, `--note`, `--red-sha`, `--resume-cmd`, `--prune-hours`, `--dry-run`, `--compact`, `--json` | Crash-safe, secret-redacted shard writer (with `--auto` structured `## Checkpoint`: base delta, stale-aware last gate, backward red SHA, AC count, open findings, dirty files, resume cmd) & 3-section `HANDOFF.md` rollup (dynamic progress, 7d gate health, ISO-8601 pruning, event logging; no byte or line ceiling) |
| `scripts/verify/smort-integrate` | `<T-nnn>`, `--branch`, `--target`, `--dry-run`, `--execute`, `--push`, `--bookkeeping-pr`, `--allow-stale-base`, `--delete-source`, `--allow-main`, `--allow-unverified`, `--offline`, `--ignore-freeze`, `--compact`, `--json` | Serialized `A0` promoter: fetches `origin --prune`, `base`-auth `approval == A0` + new-dep & met `D-nnn` ADRs, full schema-v2 `verify_attestation()` + cross-task `base_sha` contract invalidation, non-overridable security invariants, `git merge-tree` conflict check, `--notes-only` sync, `--bookkeeping-pr` for protected `main`, atomic `## Log` + `verify/events/` + `TASKS.md` commit |
| `scripts/verify/smort-triage` | `scan [--base --lane --max-drafts --flag-max-days --verify-code-flags --audit-json --dry-run --execute]`, `promote [--base --allow-branch --commit --push --dry-run --execute]`, `--compact`, `--json` | Automated `TASKS.md §8` continuous ticket engine: scans all 7 triggers (unbuilt Must/Should features, `AUDIT.md §2` below-target domains & `§3` Findings + `tasks/T-*.md` JSONL findings, base regressions, stale flags w/ `git grep`, `cargo`/`npm` v2/`pip-audit`/`govulncheck` CVEs, CI healing events, prod incidents), fingerprint+scope dedup, YAML/Markdown-escaped drafts, hardened `promote` (`DO_NOT_TOUCH`/immutables/branch/clean-tree/DAG/rollback guards) |
| `scripts/verify/smort-ci-heal` | `ingest` (`--dir`, `--gh-run`, `--junit`, `--log`, GitHub `workflow_run` JSON), `classify`, `plan`, `execute`, `revert`, `init-workflow`, `status` (`--base`, `--runner-cmd`, `--rerun-cmd`, `--dry-run`, `--execute`, `--compact`, `--json`) | Zero-dep Self-Fixing CI engine governed by immutable `verify/heal-policy.json`: `<untrusted_source>` log/JUnit/directory/GitHub `workflow_run` JSON sanitization, deterministic 5-category failure classifier (`CI_INFRA_TRANSIENT` / `CI_FLAKY_TEST` / `CI_BASE_DRIFT` / `CI_CODE_REGRESSION` / `CI_WORKFLOW_OR_POLICY`), per-fingerprint/per-PR caps & sliding-window circuit breakers, bounded infra reruns, repair packets, isolated worktree rebases, anti-oscillation `smort/dev` auto-revert, and hardened `init-workflow` scaffolding |
| `scripts/verify/smort-prod-heal` | `probe`, `ingest`, `correlate`, `mitigate`, `close-loop`, `drill`, `init-workflow`, `status` (`--alert-json`, `--incident`, `--action`, `--base`, `--dry-run`, `--execute`, `--compact`, `--json`) | Zero-dep Self-Healing Prod engine governed by immutable `verify/heal-policy.json`: SSRF-hardened synthetic quorum probes, Alertmanager/Sentry/Datadog/CloudWatch/GH-Deploy alert normalizers, Git + `code-index` culprit-commit correlation, migration-safety rollback guard, strict `H0`/`H1`/`H2` webhook/`argv` allowlist (zero `shell=True`), post-mitigation SLO verification, offline GameDay readiness `drill`, hardened `init-workflow` scaffolding, and automatic `P0` close-loop (`verify/incidents/INC-*.md` + `smort-triage` + `lessons-reflect`) |
| `scripts/verify/smort-upgrade` | `--from`, `--dry-run`, `--execute`, `--repair`, `--force`, `--bump-version`, `--cleanup-new`, `--compact`, `--json` | CRLF-safe, canonical path-safe in-place upgrader: atomically upgrades 30 engine scripts/lib & SHA-256-tracked unmodified templates, `--repair` bypasses `mode=noop`, auto-refreshes `TASKS.md` & `.githooks`, ensures `verify/events/.gitkeep` & `.gitattributes` `merge=union`, preserves `project-checks.sh` & customized owner files (`*.smort-new`), syncs `.gitignore` |
| `scripts/verify/smort-doctor` | `--strict`, `--sync-audit`, `--fix-safe`, `--compact`, `--json` | Health diagnostic, `AUDIT.md §1` metric sync & dry-run-default safe local hygiene repair (`--fix-safe`): toolchain, `search_backend` (builtin BM25 + optional `xerj`), `accel_backends` (`ftlc`/`blood`/`bgrep`/`xerj`/`tree_sitter`/`smort-accel`/`clang`/`gcc`), 31 scripts/lib + 4 configs, read-first `§0–§6` size, manifest integrity, `{{MATURITY_TARGET}}`/`{{A0_FLOW}}` placeholders, T3 prereqs (`allowed_signers`/`ssh-keygen`/`gitleaks`), `verify/events/` + `.gitattributes`, `refs/smort/parked/*`, draft backlog, `verify/claims.json` & `review-rules.json` & `flaky.json` & `heal-policy.json` schemas + circuit breakers, `TASKS.md §9` drift, SHA-256 `.githooks`, hot-set budgets, `code-index` v5 corpus status & `codebase_freshness` |
| `scripts/verify/gate` | `-h\|--help`, `--fast`, `--full`, `--lane`, `--allow-dirty`, `--dry-run`, `--fail-fast`, `--sequential`, `--subprocess-checks`, `--task`, `--no-task`, `--skip-ac`, `--record-event`, `--red-sha`, `--verify-red-cmd`, `--require-gitleaks`, `--max-lines`, `--allow-large`, `--sarif <path>`, `--emit-pow`, `--emit-pr`, `--base` | Single-pass `git_repo_snapshot()` + fail-closed `resolve_gate_policy()` `SCRIPT_DIR`-pinned in-process static gate (`--subprocess-checks` escape hatch): immediate immutable/policy abort, fail-closed `rc=2` security guard, base-auth `auto` `AC-*` checks, `verify/flaky.json` expiry guard + 3× retry, subprocess-isolated `$SCRIPT_DIR/project-checks.sh` → `ratchet-check --metrics-file` (`--tighten` in `--full`/`T3`), `code-index verify-docs`, `$RED_FULL` immutable check + timed red→green proof, allowlisted `SECRET_SCANNER_CMD`, zero-dep redacted SARIF 2.1.0 export (`--sarif <path>`), `--emit-pow`, `--emit-pr`, `gate_run` telemetry & `smort-done` |
| `scripts/verify/touch-set-check` | `<T-nnn>`, `--base`, `--do-not-touch`, `--sensitive` | `--no-renames -z`, multi-hop symlink `120000` & gitlink `160000` guard, `base`-auth `touch_set`/`approval`/`AC-*`/`depends_on`/`contract_only` (blocks branch-only `A0` & AC weakening), scoped append-only `verify/events/{tid}.jsonl` & `verify/lessons/{tid}.jsonl`, `A0` new direct runtime dependency escalation (dep-scoped accepted ADR required), unmet `D-nnn` ADR block, additive `DO_NOT_TOUCH` & `A1_SENSITIVE_PATHS` |
| `scripts/verify/fake-work-scan` | `--staged`, `--base`, `--lane`, `--task`, `--no-history`, `--sarif <path>`, `--redact` | LF-only nonce-framed diff (`--no-textconv`) + streaming `-m`/`%B` history secret scan (with optional C23 `smort-accel entropy-scan` acceleration), `.env`/`.gitmodules`/`160000`/policy+immutable/build-runner guards (incl. Blood/Zig/FTLC manifests), multiline-aware 4-lang formal proof anti-cheat & accepted-ADR `D-nnn` waiver validation, Blood (`@skip`/`#[ignore]`/`todo!()` + deleted `@test`/`property`) & C23/FTLC (`[[assume(false)]]`/`assert(true)`) anti-cheat, `test_*.py` + Rust inline test checks, blanket/protected suppressions (`nosemgrep`, `pylint: disable`), `except:`+comment+`pass`, slop, TS `any`, test deletions, zero-dep redacted SARIF 2.1.0 security export (`--sarif <path>`) & `--redact` |
| `scripts/verify/ratchet-check` | `--verify-config`, `--metrics-file`, `--budgets`, `--check-hot-set`, `--debt k=N`, `--tighten`, `--measure k=v`, `--baseline`, `--base`, `--update`, `--allow-lower --decision D-nnn`, `--json` | Strict-JSON (no `NaN`/`Infinity`) config/schema validation, symlink-safe `--metrics-file`, monotonic quality ratchets, tightening `max_debt` ceilings, hot-set size reporting & path safety (no `.md` byte or line ceiling), perf + baseline validation, fail-closed base-ADR `--allow-lower` |
| `scripts/verify/tasks-index` | `--live`, `--update-live`, `--next`, `--lane`, `--approval`, `--do-not-touch`, `--ignore-lifecycle`, `--claim-check`, `--validate`, `--check`, `--offline`, `--compact`, `--json`, `--force` | Authoritative `base:tasks/` & `base:PROJECT-MAP.md` loader, Tarjan SCC cycle + `D-nnn` ADR + constituent-dep validation, `--no-merged` parallel live branch overlay, sound overlap check, full §5 ranking, shrink-guarded dynamic 13-col `TASKS.md §9` dashboard (live summary + `Blockers` column + edge-scoped colored Mermaid DAG) |
| `scripts/verify/project-map` | `--check`, `--dry-run`, `--base`, `--impact`, `--section`, `--progress`, `--sync-status`, `--appendix`, `--bootstrap`, `--html`, `--write`, `--update-appendix`, `--max-symbols`, `--offline`, `--file`, `--max-chars`, `--compact`, `--json`, `--force` | Strict table validation (no bare `INFERRED`/`0.5`), natural sorting, atomic TOC/build order with ID-set shrink-guard, bottom-up `--progress` & monotonic `--sync-status`, `--appendix [--html]` New-Hire Living Truth Appendix + Mermaid/Canvas explorer, non-destructive Day-0 Path B `--bootstrap`, CommonMark §4.5 live repo-confined redacted `--section` reader |
| `scripts/verify/code-index` | `build`, `search`, `query`, `def`, `callers`, `affected`, `path`, `explain`, `map`, `corpus`, `hubs`, `bypass`, `verify-docs`, `--kind`, `--file`, `--context`, `--backend`, `--accel`, `--parser`, `--out`, `--format`, `--html`, `--allow-license`, `--check-map`, `--cycles`, `--worktree`, `--no-rebuild`, `--max-age-days`, `--compact`, `--json` | Schema v5 SQLite WAL+FTS5 polyglot/monorepo code graph (**15+ langs** incl. Blood, Zig, Swift, Ruby, PHP, `.sh`, optional `--parser tree-sitter` & `--accel auto\|off\|ftlc\|blood\|xerj` wiring C23 `smort-accel batch-strip` into `code-index build --accel auto\|ftlc` and `literal-search`) + 0-git SQLite query fast-path + regex-accelerated lexer + `ProcessPoolExecutor` large-build scaling + unified cross-artifact knowledge graph (`search --format leane` w/ literal floor + hardened `--backend xerj`, `def`, `[lexical-only]` `callers`, cross-artifact `affected`, multi-axis `hubs` w/ Louvain/Tarjan bridges/surprises, `path`, `explain`, Day-0 `map --html`, incremental SQLite `corpus index\|refresh\|list\|search\|remove` w/ SPDX License Wall & `SHA256SUMS`) |
| `scripts/verify/conflict-matrix` | `--base`, `--branches`, `--offline`, `--worktree`, `--all-pairs`, `--report-only`, `--no-write`, `--fail-on-semantic`, `--compact`, `--json` | Parallel `--no-merged` (filtering merged/staged/archived tasks) disjoint-filtered NUL-exact `git merge-tree --name-only -z` textual + constituent/edge/distinct-importer-hub semantic conflict matrix (base-auth `PROJECT-MAP.md`, atomic reports) |
| `scripts/verify/gate-brief` | `--slot`, `--base`, `--offline`, `--max-prs 5`, `--max-lines 0`, `--slice-lines 300`, `--json`, `--json-out` | Secret-redacted 1-screen plain-prose owner brief from `base:tasks/` with `M0`, Risk-Sliced `A1` PRs (`--notes-only` escalation aware, unattested/`D-nnn`/open P0–P1 blocker surfacing excluded from reply hint), schema-v2 note metadata, SHA-pinned JSON manifest, `draft_inbox`, weighted Must progress, 7d usage & event-backed ROI |
| `scripts/verify/slot-apply` | `--manifest`, `--reply`, `--dry-run`, `--execute`, `--push`, `--bookkeeping-pr`, `--allow-stale-base`, `--offline`, `--allow-unverified`, `--allow-head-moved`, `--allow-immutable`, `--merge-mode`, `--receipt`, `--compact`, `--json` | Deterministic TOCTOU-pinned reply executor: pre-flight `merge-tree` + rollback, unconditional `M0`+`A1` security/dep/attestation/`base_sha` checks, full schema-v2 `verify_attestation()`, sequential `D-nnn` ADRs with explicit `- Status: accepted|rejected`, `M0` `staged→merged` & held/rejected/decided task sync, `--bookkeeping-pr` for protected `main`, receipt logging |
| `scripts/verify/install-hooks` | `--protected`, `--refresh-index`, `--agents`, `--target all\|claude\|cursor\|gemini\|codex\|vscode`, `--write-mcp <path>`, `--write-agents`, `--check`, `--uninstall`, `--remove-files` | Opt-in `.githooks/pre-commit` & `pre-push`, non-blocking `--refresh-index` (`post-commit`/`post-checkout` local DB refresh), `--agents` orientation + multi-harness read-only `smort mcp` config merger (`--target all\|claude\|cursor\|gemini\|codex\|vscode --write-mcp <path>`, zero Read/Grep blocking), and SHA-256 `--check` |
| `scripts/verify/lessons-reflect` | `log (--human --files --ts)`, `build (--now --as-of --if-stale --max-bytes N --json)`, `--check`, `--worktree` | Bi-temporal memory with `flock`-guarded `O_APPEND` logging, repo-confined fingerprints, immutable `human.jsonl` 3× overrides, `ref-day` midnight-safe `--check` (respecting `.lessons_overlay.json` `build_params` & parity), strict `<` same-day `--valid-until`, `(shard, task)` corroboration, opt-in `--max-bytes` compaction, batched `--as-of` |
| `scripts/verify/ci-guard` | `--max-timeout`, `--allow-expr-timeout`, `--require-workflows`, `--diff-base`, `--head`, `--allow-adr`, `--self-test` | GitHub Actions job-level `timeout-minutes` & `--diff-base` anti-weakening linter (blocks newly added `continue-on-error: true`, `|| true`/`set +e`, dropped jobs/workflows without accepted ADR; strict YAML 1.2 checks) |
| `scripts/verify/claim-check` | `[files...]`, `--rules`, `--allow-dirty`, `--self-test`, `--json` | Precompiled-regex CommonMark §4.5 `step_fence` & backtick-aware HTML-comment doc-claim linter (`git ls-files -z`, strict bool `code` validation) |
| `scripts/verify/project-checks.sh` | `--fast`, `--full` | Project-specific lint/type/unit/integration/build hook (invoked via trusted `$SCRIPT_DIR/project-checks.sh`; optionally writes `$SMORT_METRICS_OUT` JSON fed into `ratchet-check --metrics-file`; bootstrap-exempt while stub, preserved across `smort-upgrade`) |

#### Starter & Optional Configs (4 Starter + 4 Optional)

| Path | Role |
|---|---|
| `verify/ratchet.json` | Monotonic quality floors (`test_count`, `coverage_pct`, `mutation_pct`) & tightening `max_debt` ceilings |
| `verify/claims.json` | Declarative doc-truth lint rules (`SMORT-NO-LOCAL-EVIDENCE`, `SMORT-NO-FALSE-CI-GREEN`) |
| `verify/budgets.json` | Hot-set tracked file list (no `.md` byte or line ceilings) & perf regression ceilings |
| `verify/heal-policy.json` | Immutable Self-Fixing CI & Self-Healing Prod policy (`observe` Day-0 default, attempt caps, sliding-window circuit breakers, migration-safety paths, and `H0`/`H1`/`H2` action allowlists) |
| `verify/review-rules.json` *(optional)* | Immutable path-glob review checklists (optional `id`, string or list `checklist`, `merge_default: block|review`) loaded authoritatively from `base` |
| `verify/allowed_signers` *(optional)* | Immutable OpenSSH verifier public keys (`<verifier-id> namespaces="smort-verify" <ssh-pubkey>`) enforced on `refs/notes/smort-verify` |
| `verify/baseline.json` *(optional)* | Immutable measured performance baseline auto-loaded by `gate` into `ratchet-check --metrics-file` |
| `verify/flaky.json` *(optional)* | Immutable time-boxed `T-nnn`-linked flaky-test quarantine validated by `gate` (3× retry while active; fails closed on expiry) |

</details>

<details>
<summary><strong>Install Paths (New Repo, Spike, Existing Repo, Upgrade) &amp; Inside <code>smort.md</code></strong></summary>

- **Path A — New Project (`smort.md §4.3`):** Auto-detects `§3` defaults, extracts all 47 files (`SMORT_PROFILE=full`, or `lite`/`standard`) + `verify/smort-manifest.json` onto `smort/install`, runs `smort-doctor`, fills `PRD.md`/`PROJECT-MAP.md`/`ARCHITECTURE-TDD.md`, derives initial tasks (`project-checks.sh` + `smoke.sh` + contracts as `A0`; CI as `A1` into `awaiting-slot`), opens `smort/install` + queues `D-001`, and immediately branches `smort/dev` to start building.
- **Spike Escape Hatch (`spike/<slug>`):** Timeboxed, **strictly non-mergeable** branch exempt from `PROJECT-MAP.md` and ratchets for validating high-uncertainty product/technical feasibility, then deleted cleanly before Path A.
- **Path B — Existing Codebase (`smort.md §4.4`, non-destructive):** Preserves all existing files verbatim (collisions write to `*.smort-new`), runs `code-index build && code-index map --html --out verify/logs/map.html && project-map --bootstrap` to map real dependencies and communities with zero LLM tokens, reverse-engineers `PROJECT-MAP.md` and `ARCHITECTURE-TDD.md` read-only, opens `smort/install`, and immediately branches `smort/dev`.
- **Inside [`smort.md`](./smort.md):** `§0` Turn-1 Token Guard & Execution Law · `§1` Resume Protocol · `§2` Core Invariants Map · `§3` Owner Settings & Thresholds · `§4` Install, Upgrade & Spikes · `§5` Execution Loop & Solo Fast-Path · `§6` 8-Domain Grading · `<!-- SMORT-STOP-READING-HERE -->` · `§7` 12 Repo Templates (`~~~~`) · `§8` 31 Scripts/Lib & 4 Configs (`~~~~`).

</details>

<details>
<summary><strong>What's New in <code>smort v13</code> (<code>2026-12-13.v26</code>) &amp; Measured Benchmarks</strong></summary>

- **Closed-Loop SDLC, Review Stack & Holistic v26 Hardening (`v18–v26`):** Removed byte and handoff-line ceilings on all generated `.md` files (`AGENTS.md`, `PROGRAM.md`, `HANDOFF.md`, `handoffs/*.md`, `verify/LESSONS.md`, etc. — sizes reported, not enforced); unified `resolve_gate_policy()` tying `PROGRAM.md` `MATURITY_TARGET` (`T1`/`T2`/`T3`) + `D-nnn` ADR & new-dep `A1` escalation into `gate`, `touch-set-check`, `smort-verify`, `smort-claim`, `smort-integrate`, and `tasks-index`; executable `auto` `AC-*` checks & `$SMORT_METRICS_OUT` → `ratchet-check`; `--init-review-manifest` scaffolding & schema-v2 `refs/notes/smort-verify`; sharded `verify/events/*.jsonl` lifecycle telemetry + auto-synced `## Log` + event-backed `gate-brief` ROI; structured `smort-handoff --auto` checkpoints, `smort-resume` `@continue` Continuation Packets & `smort-claim --resume` / `--park-stale`; dynamic 13-col `TASKS.md §9` + color-coded Mermaid DAG & bottom-up `project-map --progress` / `--sync-status`; new `scripts/verify/smort-triage` (`scan` + `promote`) implementing all 7 `TASKS.md §8` triggers (incl. CI healing & prod incidents) with `source_fingerprint` dedup & 3-Outcome Triage; plus mode router, `--no-textconv` review diffs, blob-line manifests, verbatim-anchored findings, multi-hop symlink checks, ReDoS-safe globs, and SHA-256 `install-hooks --check`.

- **Day-1 Reliability Fixes:** YAML 1.2 apostrophe-safe `ci-guard`; `ref-day`-pinned `lessons-reflect` (immune to midnight `00:00 UTC` CI drift) + atomic `O_APPEND` logging; concurrent retry-merged `refs/notes/smort-verify`, solo checkout FF, `--notes-only` integration support, upfront `--sign-key` fail-fast, wildcard `*` signer ban, and `.githooks/pre-push` notes protection; `slot-apply` unconditional `M0` + `A1` security guards (`--allow-immutable` opt-in), fixed `gh` + `M0` bookkeeping, and sequential `D-nnn` ADRs; authoritative `base:tasks/` loading, offline/local-only fallback, CRLF `smort.md` normalization, and `Updated:` header-timestamp pruning.
- **Zero-Trust & Ergonomics:** LF-only random-nonce-framed `iter_unified_diff`; single-pass 4-lang formal proof anti-cheat; `smort-verify` env scrubbing + trusted `$SCRIPT_DIR/project-checks.sh` + immediate `gate` immutable abort + 15-line inline failure snippets + `--help`; `.gitmodules`, `160000` gitlinks, build-runner configs, `HEAD`-diff `pre-commit`, allowlisted `SECRET_SCANNER_CMD`; acronym/digit `A1_SENSITIVE_PATHS` (`RBACPolicy.ts`, `AUTHService.ts`, `oauth2.py`); `project-map --section docs/PLAYBOOK.md::§3.4`; `smort-resume --compact` `@dnt` & freeze-safe `--lane integration`.
- **Native Zero-Dep `code-index` v5 & Living Codebase Appendix:** Multi-format Okapi BM25 autoindex (`code-index search` across code, Markdown docs, `D-nnn` ADRs, `T-nnn` tasks, `verify/events/*.jsonl`, `verify/lessons/*.jsonl`, configs with redacted `file:start-end` snippets & optional `--backend xerj`), Day-0 zero-config structural map (`code-index map`), local Reference-Coding corpora with automatic SPDX License Wall (`code-index corpus index|list|search|remove`), and commit-freshness Living Codebase Appendix (`project-map --appendix`, `smort-resume` `@appendix`, `smort-doctor` `codebase_freshness`) exposing `WORKING`, `STALE`, `DEGRADED`, `IN-PROGRESS`, and `LACKING` constituents alongside `O(1)` Go/Java resolution, zero-copy Rust/C++ lexers, and 9-col `verify-docs`.

*Latest runtime & optional C23/FTLC accelerator benchmarks (measured on `Darwin 25.6.0 arm64` Apple M3 Max, Python `3.13.2`, 500-file synthetic Python+TS repo & 200-file / `44.8K`-line C23 `bench-scan` A/B):*

| Operation | Baseline | Current | Speedup / Reduction |
|---|---:|---:|---:|
| `smort-resume --offline --compact` | `782.7 ms` (`40` spawns) | **`388.4 ms` (`9` spawns)** | **`2.02×` faster (`-77.5%` spawns)** |
| `smort-doctor` | `602.8 ms` (`26` spawns) | **`437.9 ms` (`10` spawns)** | **`1.38×` faster (`-61.5%` spawns)** |
| `gate --fast --dry-run` | `226.4 ms` (`8` spawns) | **`157.9 ms` (`3` spawns)** | **`1.43×` faster (`-62.5%` spawns)** |
| `gate --fast --task T-001` (in-proc vs `--subprocess-checks`) | `2,249.9 ms` median | **`1,695.8 ms` median** | **`1.33×` faster** |
| `code-index build` (500 files cold) | `1,090.2 ms` (`2` spawns) | **`855.2 ms` (`1` spawn)** | **`1.27×` faster (`-50%` spawns)** |
| `code-index search --format leane` (fresh DB) | `190.9 ms` (`2` spawns) | **`145.5 ms` (`0` spawns)** | **`1.31×` faster (0 `git` spawns)** |
| `code-index` 200 KB Rust `strip_comments` | `189.6 ms` | **`6.76 ms`** | **`~28×` faster (pure Python)** |
| Warm `smort mcp` SQLite `search_db` vs cold CLI | `152.3 ms` cold CLI | **`0.32 ms` warm MCP** | **`~473×` faster** |
| Optional C23/FTLC `accel/smort_accel.c` (`bench-scan`, 200 files; plus `literal-search` & `entropy-scan` wiring) | Pure Python (in-process) | **C23 `smort-accel`** *(incl. spawn)* | **`32.6×` faster** (`smort accel bench`) |

*Historical `smort v12` → `smort v13` baseline (measured on `Linux 6.18.57 x86_64`, Python `3.12.16`, `git 2.56.1`, idle CPU):*

| Metric | `smort v12` | `smort v13` | Delta / Speedup |
|---|---:|---:|---:|
| **Turn-1 `§0–§6` Manual** (`smort.md`) | `28,932 B` (`5.1%`) | **`25,076 B` (`4.1%` · `95.9%` skipped)** | **`-13.3%`** |
| **Hot `AGENTS.md`** | `16,938 B` (`154 L`) | **`14,931 B` (`138 L`)** | **`-11.8%`** |
| **Day-1 Hot Set** (`AGENTS + PROGRAM + HANDOFF`) | `23,558 B` (`~5,890` tok) | **`21,551 B` (`~5,388` tok)** | **`-8.5%`** |
| `code-index build` (500-file Go stdlib-miss) | `27,607.2 ms` | **`597.2 ms`** | **`46.23×` faster** |
| `code-index build` (500-file Java stdlib-miss) | `40,160.0 ms` | **`524.1 ms`** | **`76.62×` faster** |
| `code-index` Rust 200 KB lexer | `283.3 ms` | **`189.6 ms`** | **`1.49×` faster** |
| `smort-resume --offline --compact` (200-file repo) | `408.3 ms` | **`398.7 ms`** | **`1.02×` faster** |
| `gate --fast` / `smort-verify --dry-run` (200-file repo) | `1,043.4` / `1,369.3 ms` | `1,052.1` / `1,453.0 ms` | Parity (+env-scrub, symlink/gitlink & proof guards) |

The Turn-1 and Hot Set rows are historical v13 baseline measurements. Neither the read-first section (`§0–§6`) nor any generated `.md` file (`AGENTS.md`, `PROGRAM.md`, `HANDOFF.md`, `handoffs/*.md`, `verify/LESSONS.md`, etc.) has a byte or line ceiling; sizes are reported informatively.

</details>

---

## Verification, Fit & Repository Contents

### Running the Verification Suite Locally

This repository ships a zero-dependency **32-suite** end-to-end & adversarial harness ([`tests/verify_smort.py`](./tests/verify_smort.py)) that extracts all 47 artifacts into isolated temporary Git repos and exercises every script, negative control, context budget, OpenSSH-signed Git Note, concurrent push-merge, isolated verifier clone, fail-closed schema-v2 attestation, parser edge case, closed-loop SDLC flow, Self-Fixing CI (`smort ci-heal` + anti-weakening `ci-guard --diff-base`) & Self-Healing Prod (`smort prod-heal` + SSRF/migration guards + `P0` close-loop), SQLite WAL+FTS5 cross-artifact knowledge graph, glossary synonym expansion, FTS5-prefiltered `callers`, deterministic Louvain clustering, Tarjan bridges, hub-penalized `path`/`explain`, Day-0 `--bootstrap`, `SMORT_PROFILE=lite|standard|full`, pure-Python `gate`, zero-CDN CSP-hardened HTML5 Canvas explorer & `smort dashboard`, warm in-process read-only stdio `smort mcp`, `install-hooks --refresh-index`/`--agents`, 1,000-file scale benchmark, and security PoC:

```bash
python3 -B scripts/build_smort.py --check && python3 -B tests/verify_smort.py
```

[`.github/workflows/ci.yml`](./.github/workflows/ci.yml) runs BOTH the 32-suite `tests/verify_smort.py` harness (plus `scripts/build_smort.py --check` and dogfooding extracted `ci-guard` on `.github/workflows/ci.yml` and `claim-check` on this `README.md`) AND a serialized `focused-tests` job (`needs: [verify]`, capping peak concurrent `macos-latest` runners to 1 to prevent runner-queue starvation) executing all focused `tests/test_*.py` suites (including C23 native accelerator compilation/benchmarks, `ci-guard --self-test`, `claim-check --self-test`, and a zero-`__pycache__` check) on `ubuntu-latest` and `macos-latest`.

<details>
<summary><strong>Execution Runtime &amp; Optional Native Accelerators</strong> (Zero-Dep Python 3 Baseline · FTLC / C23 · Blood · <code>xerj</code> · <code>tree-sitter</code>)</summary>

- **Why Python 3 stdlib is the portable baseline:** `smort.md` targets **Python 3.10+ stdlib** (plus `git` and POSIX `bash`) so any repository can self-extract and run on Day 0 with zero package installs, zero compiler toolchains, and zero opaque binaries. Python 3 is universally preinstalled across Linux, macOS, and Windows CI runners, ships **built-in SQLite with FTS5/WAL** (`sqlite3`) for local full-text and graph indexing, and keeps every extracted script plain-text and human-auditable (hash-pinned in `verify/smort-manifest.json`).
- **Low-latency pure-Python architecture:** Runtime overhead stays minimal across large repositories without leaving the standard library:
  - **Lazy module loading** defers heavy/optional imports (`_smort_deps`, `_smort_truth`, `_smort_graph`, `_smort_viz`, `sqlite3`) until a command actually exercises them.
  - **Process-local Git memoization** caches repeated read-only Git queries (`rev-parse`, `for-each-ref`, `show`, `ls-files`, base-ref resolution) within a single invocation instead of re-forking `git`.
  - **In-process `smort` CLI & `gate` static checks** execute subcommands and parallel static gates inside the active Python process rather than spawning a fresh interpreter per check.
  - **Persistent warm SQLite `smort mcp`** reuses a single live WAL + FTS5 connection across stdio JSON-RPC tool calls, eliminating per-query cold startup and database reopen cost.
  - **Batched FTS5 `executemany`** writes index and corpus updates inside bulk SQLite transactions rather than per-row commits.
  - **Regex-accelerated lexing** relies on precompiled single-pass regexes for multi-language symbol/import extraction, comment/string stripping, and formal proof anti-cheat scans.
- **Optional native accelerators (zero-dep fallback guaranteed):** Native backends are strictly opt-in via `--accel` / `SMORT_ACCEL` (falling back transparently to pure Python whenever absent or disabled), managed via `scripts/verify/smort accel status|build|bench`, and benchmarked side-by-side with `scripts/verify/smort bench` without breaking `smort.md`'s zero-dependency portability:
  - **FTLC / C23 ([`accel/smort_accel.c`](./accel/smort_accel.c)):** Single-file, zero-dependency ISO C23/C17 native accelerator (compiles cleanly with `ftlc`, `clang`, or `gcc` using `-Wall -Wextra -Werror`) implementing `version`, `strip-comments`, `batch-strip`, streaming FIPS 180-4 `sha256`, `entropy-scan`, `literal-search`, and `bench-scan` (**`32.6×` faster** measured on `smort-accel bench-scan` vs. in-process Python on 200 files / `44.8K` lines), wired directly into `code-index build --accel auto|ftlc` (`batch-strip`), `code-index` (`literal-search`), and `fake-work-scan` (`entropy-scan`) when enabled.
  - **Blood ([`accel/blood_spike.blood`](./accel/blood_spike.blood) & polyglot support):** Polyglot `.blood` symbol/import indexing in `code-index`, `workspace.blood` / `blood.toml` / `package.blood` runtime dependency manifest detection in `_smort_deps.py`, and Blood `@skip`/`#[ignore]`/`todo!()` + deleted `@test`/`property` anti-cheat coverage in `fake-work-scan` — paired with the `accel/blood_spike.blood` design spike exploring Blood's typed effects (`needs { FileSystem, Clock }`) and `pkg/bsqlite` FTS5 for compile-time read-only isolation.
  - **`xerj` (`--backend xerj`) & `tree-sitter` (`--parser tree-sitter`):** Optional external search and AST parser hooks that integrate into `code-index` (with mandatory pre-output secret redaction) while keeping the shipped `smort.md` baseline 100% dependency-free.

</details>

### When NOT to Use `smort`

`smort` is built for real software repositories evolving across days, weeks, or months. Skip it for one-off throwaway scripts or single-commit hotfixes on repos you don't maintain (inside an existing `smort` repo, use a non-mergeable `spike/<slug>` branch for quick experiments).

### Repository Contents

- [`smort.md`](./smort.md) — Compiled single-file drop-in `smort v13` (`2026-12-13.v26`) control plane (Turn-1 manual + 47 self-extracted artifacts; always usable standalone).
- [`src/`](./src) & [`scripts/build_smort.py`](./scripts/build_smort.py) — Canonical editable source tree (`src/preamble.md`, `src/manifest.json`, `src/files/**`) and zero-dep compiler (`--check` enforced in CI) so maintainers edit real files with full IDE/diff/blame ergonomics while `smort.md` remains a 1-file drop-in artifact.
- [`accel/`](./accel) — Optional zero-dependency ISO C23/FTLC native accelerator ([`smort_accel.c`](./accel/smort_accel.c)), Blood typed-effects + `pkg/bsqlite` design spike ([`blood_spike.blood`](./accel/blood_spike.blood)), and build/benchmark docs ([`accel/README.md`](./accel/README.md)).
- [`README.md`](./README.md) — Overview, quickstart, architecture, CLI reference, and benchmarks.
- [`tests/verify_smort.py`](./tests/verify_smort.py) — Zero-dependency 32-suite end-to-end, scale & adversarial security verification harness, plus focused module/perf/security/parity suites (`tests/test_*.py`).
- [`.github/workflows/ci.yml`](./.github/workflows/ci.yml) — Cross-platform CI (`ubuntu-latest` + `macos-latest`, `timeout-minutes: 10`): `verify` (32-suite harness + compiler/dogfood checks) followed by `focused-tests` (`needs: [verify]` to cap peak concurrent `macos-latest` runners at 1; runs all `tests/test_*.py` suites incl. C23 native accelerator + self-tests + zero-`__pycache__` check).
- [`assets/`](./assets) — Dual-theme Archify diagrams ([`smort-delivery-workflow.svg`](./assets/smort-delivery-workflow.svg), [`smort-architecture.svg`](./assets/smort-architecture.svg)) plus the 1080p (`04:31`) narrated explainer video ([`smort_explainer.mp4`](./assets/smort_explainer.mp4), [`smort_explainer.srt`](./assets/smort_explainer.srt), [`smort_explainer_poster.jpg`](./assets/smort_explainer_poster.jpg)).
