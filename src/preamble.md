# smort.md

smort v13 · single-file edition · 2026-12-13
Repo edition: v13
Repo template version: 2026-12-13.v26

> **MODE ROUTER — FIRST ACTION** (`use smort`, `develop with smort`, `Follow smort.md`). Compare installed stamp (`verify/smort-manifest.json` `version`, else `AGENTS.md`) to `Repo template version`. Any marker (`AGENTS.md` with `Template version:`, `PROGRAM.md`, `TASKS.md`, `AUDIT-LOG.md`, `HANDOFF.md`, `verify/smort-manifest.json`, or `smort/*` branch) means work is in progress:
> - **RESUME** — stamps match: run `scripts/verify/smort-resume --lane <lane> --compact` (§1); never overwrite state.
> - **UPGRADE** — installed stamp is older (any `YYYY-MM-DD.vN`): §4.2 in place, then resume. Never bootstrap.
> - **STOP** — installed stamp is newer: print both versions; never downgrade.
> - **BOOTSTRAP** — zero markers: §3 → §4.1 (optional non-mergeable `spike/<slug>`, §4.3).

> **TOKEN-BUDGET DIRECTIVE — STOP READING AT `## 7. Repo templates`:**
> Read `§0–§6` only (**never** load `§7–§8`). Stop at `<!-- SMORT-STOP-READING-HERE -->`. The read-first manual has no byte ceiling (reported, not capped). BOOTSTRAP runs §4.1 from disk (`assert count == 47`); RESUME/UPGRADE use `scripts/verify/smort-resume`.

Single-file, zero-dependency OS (47 artifacts, 31 scripts/lib) for gated multi-agent engineering. `main` stays untouched between slots.

> **EXECUTION LAW — AUTONOMOUS-FIRST, ZERO-WAIT:**
> 1. **Never pause in chat** to ask for approval, settings, or *"Should I proceed?"*.
> 2. **Zero-Question / Zero-Wait:** BOOTSTRAP auto-detects §3 (`ASSUMPTION:`, `stage-smort-dev`), opens `smort/install`, branches `smort/dev` (`main` untouched), queues `D-001`, and executes.
> 3. **`A1` gates MERGING TO `main` ONLY** — always pre-build, verify, and open `A1` PRs into `awaiting-slot`, then claim next.
> 4. **Interrupt between slots ONLY for `A2` emergencies** (outage, security incident, spend breach, prod deploy, destructive op) or if all tasks are blocked on a missing external credential.

---

## 1. START HERE: resume protocol

Run at every session start (incl. compaction, crash, timeout). Never re-read `smort.md` after install; run `scripts/verify/smort-resume --lane <lane> --compact` and pull cold docs on demand.

### 1.1 Detect & 1.2 Read state (1-call Hot Set + `@continue`)
Follow the mode router (one marker suffices; a missing doc never triggers bootstrap). `git fetch --all --prune` when remote exists; if PR host is unreachable, note once and mark remote PR facts `unknown`. Hot-set `.md` files (`AGENTS.md`, `PROGRAM.md`, `HANDOFF.md`, `handoffs/*.md`, `verify/LESSONS.md`) have no byte/line cap (`ratchet-check --check-hot-set` reports sizes).
- **1-call fast-path:** `scripts/verify/smort-resume --lane <builder|integration|verifier|solo> [--agent <slug>] [--topic <kw>] [--offline] [--compact]`. Emits **`@appendix`** (live codebase truth) and, mid-task, **`@continue`** (task, base delta, last gate, red SHA, AC progress, open findings, next cmd).
- **Manual / cold reads (never read `tasks/archive/`):** Hot Set + `AUDIT.md §1` + latest `AUDIT-LOG.md` + `tasks-index --live --next --lane <lane> --compact`; active `tasks/T-*.md`, `smort appendix|section|search|def|explain|path|affected|map` (or read-only stdio `smort mcp`).

### 1.3 Reconcile
1. **Precedence:** `live code & test output` > `PROJECT-MAP.md` > `ARCHITECTURE-TDD.md` > `PRD.md` > `HANDOFF.md` > `verify/LESSONS.md`. Git & tasks beat handoffs.
2. **Anti-circularity (`docs/PLAYBOOK.md §3.5`):** Never cite indexes, maps, handoffs, or lessons as proof for that artifact, the gate, or freshly edited code.
3. **Never redo evidenced work:** Verify via `git cat-file -e <sha>`, PR state, or gate logs; unevidenced ≠ done (`AGENTS.md §1.7`).
4. **Claims (`tasks-index --live`):** Resume your claim (`smort-claim --resume [--rebase]`); leave fresh peer claims (`≤ {{2 h}}` sprint / `{{4 h}}` night) alone; integration parks stale claims via `smort-claim --park-stale --execute --push` (`refs/smort/parked/<tid>/<sha>` + reset to `ready`); return `in-review` without PoW to `in-progress`.
5. **Async & stops:** Queue `needs-approval`/`awaiting-slot`/`D-001` for slot (never stall `smort/dev`). Honor push freeze (`docs/OPERATIONS.md §4.2`), release freeze (`docs/OPERATIONS.md §6.6`), maintenance/completed (`docs/OPERATIONS.md §5.1`), pause (`docs/OPERATIONS.md §6.4`), usage cap (`docs/OPERATIONS.md §6.7`).

### 1.4 Continue & 1.5 Hand off
1. Resume in-flight claim (`@continue` / `smort-claim --resume [--rebase]`), else `smort-claim --lane <lane> --agent <slug> --compact` + `smort-handoff --agent <slug> --auto --state "claimed" --compact`.
2. Build red→green (`docs/PLAYBOOK.md §2–§5`: Reference-Coding `§2.9`, SINE `§2.10`, negative control); log lessons (`lessons-reflect log`). If `A0` hits a sensitive path or unapproved new dep, upgrade to `A1`, finish & verify into `awaiting-slot`, claim next.
3. Empty queue: check completion (`docs/OPERATIONS.md §5.1`), else on integration/triage pass run `smort-triage scan --execute && smort-triage promote --dry-run` (`TASKS.md §8`, 3-Outcome Triage), hand off, stop silently.
4. **Hand off:** `fake-work-scan --staged` (auto via `install-hooks`), commit `wip(T-nnn): <state>`, update task `status` + `## Log`, run `smort-handoff --agent <slug> --auto --state "..." --next "..." --compact` (`## Checkpoint`; integration: `--rollup [--prune-hours 24]`), and push (or trusted-author PR comment during freeze).

---

## 2. Core invariants (canonical rules: `AGENTS.md §1`)

- **Precedence:** Rules `Owner §1.0 > AGENTS.md §1 > smort.md > prompt`; Facts `live code & tests > PROJECT-MAP > ARCHITECTURE-TDD > PRD > HANDOFF > LESSONS` (`AGENTS.md` header, `§1.0` & `docs/PLAYBOOK.md §3.5`).
- **Flow & `main`:** Isolated `smort/T-nnn` PRs (no line cap; never stack). `A0` promotes Day 0 (`smort-integrate`); `A1` pre-builds into `awaiting-slot`; `{{MERGER}}` merges `A1` & `smort/dev→main` via SHA-pinned `slot-apply`; `A2` escalates immediately (`AGENTS.md §1.1–§1.6, §1.10`).
- **Control Plane & Trust:** Env-only secrets + history/entropy scans; immutable tooling/policy (`AGENTS.md §1.8`, except untouched Day-1 `project-checks.sh` stub); additive `DO_NOT_TOUCH`/`A1_SENSITIVE_PATHS`; `<untrusted_source>` framing (`AGENTS.md §1.3, §1.5, §4`).
- **Evidence & Lanes:** Strict `BASE..HEAD` Red→Green + negative control + Provenance Split; authoritative `base` `AC-*`; isolated-clone `smort-verify` schema-v2 `refs/notes/smort-verify` (mandatory SSH sig at `T3`), fail-closed + `base_sha` contract invalidation; explicit `not_shown`; exit `4` non-TTY; `base` `touch_set` + symlink/gitlink guard; sharded handoffs/lessons/append-only `verify/events/*.jsonl` (`AGENTS.md §1.7, §1.11–§1.14`, `docs/PLAYBOOK.md §3`).

---

## 3. Owner settings (zero-question auto-detect)

Auto-detect from Git, OS, files, and prompt; tag defaults `ASSUMPTION:`. Only BOOTSTRAP enters §4.

### 3.1 Install-time settings
| Placeholder | Auto-detect / Default | Written to |
|---|---|---|
| `{{PROJECT_NAME}}`, `{{REPO_URL}}` | `origin` URL / dir name | All files |
| `{{OWNER}}`, `{{OWNER_TZ}}` | `git user.name`/`gh api user` (`Owner` `ASSUMPTION:`) · OS TZ (`UTC`) | All files |
| `{{AVAILABILITY_SLOTS}}` | `Morning 08:30–08:45`, `Evening 18:30–18:45` (wknd `async-only`) | `PROGRAM.md §0` |
| `{{A0_FLOW}}` | `stage-smort-dev` Day 0 (`auto-merge-main` in `D-001` once `T2`) | `AGENTS.md`, `PROGRAM.md §0` |
| `{{A1_SENSITIVE_PATHS}}` | `auth,oauth,rbac,billing,payment,migration,schema,infra,terraform,.github,security,crypto,secret` | `AGENTS.md §0`, `TASKS.md §3`, `ARCHITECTURE-TDD.md §8`, `PLAYBOOK §5–§6` |
| `{{TRUSTED_AUTHORS}}` | Owner + configured agent GitHub handles (`ASSUMPTION:`) | `AGENTS.md §0`, `PROGRAM.md §0` |
| `{{MATURITY_TARGET}}`, `{{MERGER}}` | `production` (`mvp` greenfield, `ASSUMPTION:`) · `owner` | `AGENTS.md §0`, `PROGRAM.md §0`, `AUDIT.md` |
| `{{PROFILE}}`, `{{STACK_PRESET}}` | Auto-detect (`existing` Path B; prompt Path A) | `AGENTS.md §0, §2`, `PLAYBOOK §1` |
| `{{HARD_RULES}}`, `{{DO_NOT_TOUCH}}` | Prompt / repo rules; else `none` (additive) | `AGENTS.md §1.0` |
| `{{AGENT_ROSTER}}`, `{{USAGE_CAP}}`, `{{SPEND_CAP}}` | `solo` + fresh-session verifier · `70%` / \$0 | `PROGRAM.md §0`, `OPERATIONS §6.7` |
| `{{LICENSE_POLICY}}`, `{{SCHEDULER}}` | `MIT, Apache-2.0, BSD-2/3-Clause, ISC, MPL-2.0` · `manual` | `PROJECT-MAP §2.2`, `PROGRAM.md §0` |
| `{{BRIEF_CHANNEL}}`, `{{ESCALATION_CHANNEL}}`, `{{QUIET_HOURS}}` | `PR / gate-brief` · `PR/issue [ESCALATION]` · `22:00–08:00` | `PROGRAM.md §0` |
| `{{PREVIEW_URL}}`, `{{PROD_URL}}`, `{{ENV_VAR_NAMES}}` | Observed from repo/CI, else `n/a` (names only) | `AGENTS.md §0`, `ARCHITECTURE-TDD.md §10` |
| `{{CRITICAL_MODULES}}`, `{{CRITICAL_PATHS}}`, `{{BANNED_NAMES}}` | `PROJECT-MAP.md` critical path / `none` | `ARCHITECTURE-TDD.md §12`, `PLAYBOOK §4.2, §4.7`, `AUDIT.md §4.1, §4.6` |

### 3.2 Thresholds
| Placeholder | Default | Where |
|---|---|---|
| `{{MAX_OPEN_PRS}}` / `{{MAX_SLOT_PRS}}` | `5` concurrent `A1` / `5` per slot (`≥ 1`; Risk-Sliced Maps `≥ 300` L) | `PROGRAM.md §0`, `gate-brief` |
| `{{AUDIT_MAX_MIN}}` / `{{2 h}}`, `{{4 h}}` | `45` min audit · `2 h` sprint / `4 h` night stale-claim windows | `PROGRAM.md §0`, `TASKS.md §4` |
| `{{5%}}` / `{{80%}}` / `{{30}}` / `{{10}}` | `5%` perf reg · `80%` cov/mut · `30`-tok clones · `10`m fuzz (T3) | `AGENTS.md §2.2`, `PLAYBOOK §4`, `AUDIT.md` |
| `{{360, 768, 1280, 1920}}` · `{{90}}`/`{{95}}` | Web snapshot widths (px) & Lighthouse perf/a11y floors (T2+) | `PLAYBOOK §4.3–§4.4` |

Replace per-entry `{{…}}` once real rows exist; delete inapplicable preset prose.

---

## 4. Install, upgrade, and spikes

### 4.1 Self-extracting bootstrap & file layout
**BOOTSTRAP only.** Extracts 47 files (`SMORT_PROFILE=full` default; or `SMORT_PROFILE=lite` for low-footprint Day-0 intelligence + gate + MCP with only `AGENTS.md`/`HANDOFF.md` at root, or `standard` for solo/small teams) + `verify/smort-manifest.json`, `verify/events/.gitkeep`, and `.gitattributes` (`verify/events/*.jsonl merge=union` + `scripts/verify/** linguist-vendored`). Exits cleanly on existing markers (`RESUME`/`UPGRADE`, or `STOP` exit 1 if newer). Collisions write `<file>.smort-new`. `SMORT_UPGRADE_FILL=1` creates only missing paths (including promoting `lite`/`standard` → `full`).

```bash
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
```

**Verify immediately:** `ci-guard --self-test && claim-check --self-test && smort-doctor` (under `scripts/verify/`). Add `verify/logs/` & `verify/code-index*.json` to `.gitignore`; optionally run `install-hooks [--refresh-index] [--agents]`. Remove or `.cursorignore`/`.claudeignore` `smort.md` after extraction (`verify/smort-manifest.json` present) so IDEs never index embedded payload.
- **Layout:** **Hot** (`AGENTS.md`, `PROGRAM.md`, `HANDOFF.md` + `handoffs/`, `verify/lessons/` + `LESSONS.md`) · **Cold/Owner** (`docs/PLAYBOOK.md`, `docs/OPERATIONS.md`, `DEVELOPMENT-WORKFLOW.md`, `PRD.md`) · **Cold/Integration** (`PROJECT-MAP.md`, `ARCHITECTURE-TDD.md`, `TASKS.md`, `AUDIT*.md` [`§1` hot]) · **Immutable Tooling** (`scripts/verify/*`, `verify/*.json` [incl. optional `baseline.json`, `flaky.json`, `review-rules.json`], `verify/allowed_signers`, `verify/events/`, `.gitattributes`).

### 4.2 Upgrade (older `YYYY-MM-DD.vN` → current)
Run `smort-upgrade --from <smort.md> --dry-run` then `--execute --bump-version` (updates scripts, auto-upgrades unmodified templates matching manifest hash, stages customized templates as `*.smort-new`, refreshes `TASKS.md` + active `.githooks`, seeds `verify/events/.gitkeep` & `.gitattributes`). Use `--repair` to restore missing scripts/dirs after a `noop` (`--force` to bump with `*.smort-new` pending). Newer install → stop; never downgrade. Missing `smort-upgrade`: §4.1 `SMORT_UPGRADE_FILL=1`, upgrade, `--cleanup-new --execute`, `smort-doctor`.

**Upgrade notes** (`YYYY-MM-DD.vN`; `v18–v25` in `README.md`):
- **2026-12-13.v26** — Closed-loop SDLC + native zero-dep codebase intelligence + Self-Fixing CI & Self-Healing Prod (47 artifacts / 31 scripts/lib): uncapped `.md` files; `SMORT_PROFILE=lite|standard|full` + `scripts/verify/** linguist-vendored`; pure-Python cross-platform `gate`; modular `_smort_lib.py` + `_smort_deps.py` + `_smort_truth.py`; `resolve_gate_policy()` (T1–T3, 13-manifest new-dep `A1`, dep-scoped `D-nnn`, fail-closed `decision_status()`, base `AC-*`, `$SMORT_METRICS_OUT` → `ratchet-check --metrics-file`, `baseline.json`, `flaky.json`, `gate --emit-pr`); isolated-clone `smort-verify` (schema-v2 Git Notes) + `base_sha` contract invalidation; union-merged `verify/events/*.jsonl`; `@continue`, `@appendix`, `@heal`, O(1) batched `compute_constituent_freshness()`, `project-map --progress`/`--sync-status`/`--appendix [--html]`/`--bootstrap`; SQLite WAL + FTS5 `_smort_graph.py` & `code-index` v5 (`search --format leane [--graph]`, glossary synonym expansion, `def`, FTS5-prefiltered `callers [lexical-only]`, cross-artifact `affected`, Louvain clustering, Tarjan bridges/surprises, hub-penalized `path`, `explain`, Day-0 `map --html`, incremental SQLite `corpus` w/ SPDX License Wall, active optional `--parser tree-sitter`, hardened `--backend xerj`); `_smort_viz.py` (zero-CDN CSP-hardened Canvas 2D explorer, unified `smort dashboard` & Mermaid); thin `scripts/verify/smort` facade + warm in-process read-only zero-dep stdio `smort mcp` (≤8 tools); `install-hooks --refresh-index`/`--agents` (+ wildcard Git Notes fetch); `smort-doctor --sync-audit` + `codebase_freshness` + `heal_policy`/`heal_breakers`; `smort-triage` (7 triggers); `verify/heal-policy.json` + `smort-ci-heal` + `ci-guard --diff-base` + `smort-prod-heal`.

### 4.3 Path A (new + Spike) & 4.4 Path B (existing, zero markers)
- *Spike:* Timeboxed non-mergeable `spike/<slug>` → prove/falsify → delete → Path A/B.
- **Path A:** Apply §3 defaults (`stage-smort-dev`) → §4.1 extract on `smort/install` → `ci-guard`/`claim-check`/`smort-doctor` → fill `PRD.md`, `PROJECT-MAP.md`, `ARCHITECTURE-TDD.md` → derive tasks (`project-checks.sh` + `smoke.sh` `A0` Task 1; lowest-layer `contract_only: true` `A0` Task 2; CI `A1` into `awaiting-slot`) → `project-map` & `tasks-index` → open `smort/install` + queue `D-001` → **branch `smort/dev` & execute**.
- **Path B:** Read-only survey → §3 defaults → extract on `smort/install` → `code-index build && code-index map --html --out verify/logs/map.html && project-map --bootstrap` → merge `*.smort-new` (stricter wins) & `--cleanup-new --execute` → reverse-engineer docs + Day-0 `AUDIT-LOG.md` → wire `project-checks.sh` & `verify/claims.json` → open `smort/install` + queue `D-001` → **branch `smort/dev` & execute**.
- **Day-1 `project-checks.sh` & metrics:** Untouched stub (`"project-checks.sh is not wired yet"`) causes `gate` `exit=2 reason=unverifiable` and may be wired on `smort/install` or bootstrap Task 1 (immutable to builders once wired). Emit numeric JSON (`test_count`, `coverage_pct`, `mutation_pct`, `debt`, `perf`) to `$SMORT_METRICS_OUT` so `gate` runs `ratchet-check --metrics-file` (+ optional `verify/baseline.json`, `verify/flaky.json`). Record install in `HANDOFF.md` (`smort-handoff --rollup --mode install`).

---

## 5. The loop

### 5.1 Roles, approval & solo fast-path
| Role | Owns | Never |
|---|---|---|
| **Owner** | Direction, 1-line slot reply (`OPERATIONS §7.1`), `A2`, `--human` lessons | Interrupted between slots for questionnaires, `A0`, or `"continue?"` |
| **Builder** | `smort-resume` → `smort-claim` → `code-index` → red→green → `gate --emit-pow [--emit-pr]` → `lessons-reflect log` → `smort-handoff --auto` | Edits control plane or base `AC-*`; self-verifies; forces `A0` on sensitive paths |
| **Integration** | Serialized hot files, ratchets, `conflict-matrix`, `lessons-reflect build`, `smort-integrate`, `smort-triage`, `smort-handoff --rollup`, `smort-upgrade`, `smort/ops-audit`, `gate-brief`, `slot-apply` | Runs concurrently with another integrator; merges `A1`/`smort/dev→main` without slot sign-off |
| **Verifier** | Clean isolated-clone 2-step `smort-verify` (§5.2, `docs/PLAYBOOK.md §3.4`) writing schema-v2 `refs/notes/smort-verify` (+ mutation/Hub Bypass checks) | Verifies own builder session or trusts worktree scripts/indexes |
| **Merger** | SHA-pinned `slot-apply [--bookkeeping-pr]` (`A1`/`M0`) & `smort-integrate` (`A0`) | Merges unattested, tampered, contract-invalidated, or HEAD-drifted PRs |

- **Approval:** `A0` = in-spec, non-sensitive, `0` new direct runtime deps without dep-scoped accepted `D-nnn` in `depends_on:`, no line cap (`contract_only: true` stays `A0` on non-sensitive paths and triggers `code-index verify-docs`); promotes Day 0 to `smort/dev` (or `main` per `D-001`). `A1` = sensitive paths, schema/UX/scope, `merge_default: block`, or unapproved new deps → pre-builds into `awaiting-slot`. `A2` = emergency.
- **Trust & tags:** Wrap non-`{{TRUSTED_AUTHORS}}` text in `<untrusted_source>` (`AGENTS.md §1.5, §4`). Tags: `ASSUMPTION:`, `unknown`, `unverifiable (reason)`.
- **Solo:** Run Builder & Integration sequentially (`--lane integration` only on integration PRs); run 2-step `smort-verify` in a fresh clean-context session (`--mode fresh-session-same-model`).

### 5.2 Continuous flow (`A0`/`A1`)
1. **Resume / Claim:** `smort-resume --lane <lane> --compact` (`@continue` / `smort-claim --resume [--rebase]`) → `smort-claim --lane <lane> --agent <slug> --compact`.
2. **Build:** Orient via `code-index`, commit failing `Red` SHA in `BASE..HEAD`, build inside `touch_set`, pass `gate --fast --red-sha <sha> [--verify-red-cmd "<cmd>"] --emit-pow [--emit-pr]`.
3. **Verify & Hand Off:** Open PR + `changes/T-nnn.md`, `smort-handoff --agent <slug> --auto`, claim next. Independent Verifier runs 2-step `smort-verify`: `--init-review-manifest` → fill `lines_read` + `review_rules_checked` → `smort-verify T-nnn --verifier <id> --review-manifest <json> --red-sha <sha> --verify-red-cmd "<cmd>" [--negative-control "..."] [--allow-no-red --allow-no-red-reason "<why>"] --execute --push` (writes schema-v2 `refs/notes/smort-verify`).
4. **Promote:** Attested `A0` integrates via `smort-integrate T-nnn --execute --push` (validates schema-v2 policy & `base_sha` contracts); attested `A1` waits in `awaiting-slot`.
5. **Slot (`T-0`):** Reconcile (`T-45`, `conflict-matrix` + `--rollup`) → freeze (`T-15`) → `gate-brief --json-out verify/logs/slot-manifest.json` (`T-10`) → owner 1-line reply → `slot-apply --dry-run` then `--execute [--push] [--bookkeeping-pr]`.

### 5.3 Tier-driven gates (`resolve_gate_policy`) & 5.4 Limits
- **Fast Gate (`gate --fast`, `≤ 15 min`):** `SCRIPT_DIR`-pinned parallel static checks driven by `{{MATURITY_TARGET}}` (`T1`/`T2`/`T3`): clean tree, `SMORT_ALLOWED_IDENT`, `--verify-red-cmd` (immutable-checked at HEAD & Red SHA), `touch-set-check`, `fake-work-scan`, `tasks-index`, `project-map --base`, `claim-check`, `ratchet-check`, `ci-guard`, `code-index --check-map --cycles` (+ `verify-docs` at `T2+`/`contract_only`), `T3` `--tighten` & mandatory `gitleaks`, authoritative `base` `Type: auto` `## Acceptance checks` (**shell commands, never prose, immutable to builders**; `--skip-ac` internal to `smort-verify`), `verify/flaky.json` expiry + bounded retry, `project-checks.sh --fast` → `$SMORT_METRICS_OUT` → `ratchet-check --metrics-file` (+ `verify/baseline.json`), `--emit-pr`, and final `smort-done`. Logs `gate_run` locally (`verify/logs/events.jsonl`) by default; `--record-event` appends to committed `verify/events/<tid>.jsonl` (union-merged via `.gitattributes`).
- **Deep Gate (`gate --full`):** Adds mandatory `gitleaks`, unconditional `ci-guard`, `--tighten`, `code-index verify-docs` & `bypass`, 5× flake, mutation/fuzz/soak/Lighthouse/CVE-license/zero-trust release checks.
- **Limits:** `{{USAGE_CAP}}`, release freeze, 2-day pause, `A2`-only between slots, 3-Outcome Triage, completion → `maintenance` (`docs/OPERATIONS.md §5.1`), silent no-op slots.

---

## 6. Multi-dimensional, multi-domain grading

Nightly pass (`≤ {{AUDIT_MAX_MIN}}` min, `docs/OPERATIONS.md §2.1`) updates `smort/ops-audit` via `lessons-reflect build`, `smort-doctor --sync-audit`, `project-map --sync-status`, `tasks-index --update-live`, and `smort-triage scan --execute && smort-triage promote --dry-run`.
- **3 Dimensions (`AUDIT.md §1`, synced via `smort-doctor --sync-audit`):** Feature Completion (`Must`/`Should`), Verification Confidence (attestation %, findings precision, review coverage rate, mutation), Autonomy Health (`A0` shipped, pre-slot catches, hot-set size, reverts).
- **8 Quality Domains (`AUDIT.md §0, §2, §4`) — Tier (`T0–T3`) + `k/n`:** (1) Correctness, (2) Architecture & Deps, (3) Security & Safety, (4) Performance & Footprint, (5) Code Quality & Anti-Slop, (6) Verifiability & Rigor, (7) Ops Readiness & UX, (8) Delivery & Coordination. Targets: `mvp` (`T1`, `T2` on 1 & 3) · `production` (`T2` all) · `hardened` (`T3` all). **Merge blocks:** tier/`k/n`/ratchet/budget/perf (`> {{5%}}`) drop, failed gate/`claim-check`/`ci-guard`, or open P0/P1 finding.

---

<!-- SMORT-STOP-READING-HERE -->
> **AGENTS: STOP READING HERE.** Everything below (`§7` templates & `§8` scripts/configs) is mechanical extraction payload. Run the `§4.1` Python extractor directly on disk — do **not** read `§7–§8` into your context window.

## 7. Repo templates

Extract automatically via §4.1 (outer fence `~~~~`). On Path B, merge `*.smort-new` instead of overwriting.
