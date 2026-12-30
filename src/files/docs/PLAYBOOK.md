# docs/PLAYBOOK.md: {{PROJECT_NAME}} engineering playbook (on-demand)

<!--
Cold reference manual (kept outside the Hot Set to preserve startup context budget).
Hot Ruleset: AGENTS.md · Map: PROJECT-MAP.md · Loop: PROGRAM.md · Resume: scripts/verify/smort-resume
Read targeted sections on demand via: `scripts/verify/project-map --section "<heading>" --file docs/PLAYBOOK.md`
Owner: {{OWNER}}. Owner hard rules (AGENTS.md §1.0) override everything here.
-->

## 1. Stack presets & discouraged

### 1.1 Stack presets (choose one in `AGENTS.md §0`; delete unused presets)
- **`existing` / `custom`**: Keep observed stack; record exact tool versions in `ARCHITECTURE-TDD.md`.
- **`standard-ts` (default greenfield web)**: Strict TS, Vite/Next/Hono (pick in `D-001`), Postgres/SQLite via Drizzle/Prisma, Vitest + Playwright, Biome or Oxlint/Oxc, pinned lockfiles.
- **`rust-cli` / core library**: Stable Rust (`rust-toolchain.toml`), `cargo fmt`, `cargo clippy -D warnings`, `cargo test`, `cargo audit`, `cargo deny`.
- **`python-ml` (FastAPI service)**: `uv` + `uv.lock` (`uv sync --frozen`), Pydantic v2 at boundaries, `ruff`, `mypy --strict`/pyright strict, `pytest`, `pip-audit`, bounded uvicorn workers.
- **`void-spacetime` (opt-in preset)**: Void (pinned exact version, Vite + Hono + Better Auth + D1/KV/R2 on Cloudflare Workers) + SpacetimeDB Rust modules (`spacetime generate` SDKs) + `ts-rs` (`bindings/`) + optional Zig/WASM and Oxlint/Oxc (`vp fmt`). Keep Better Auth ↔ SpacetimeDB identity mapping explicit in `ARCHITECTURE-TDD.md §8`.

### 1.2 Discouraged (needs an ADR and owner approval)
Unpinned dependencies (`^`, `~`, `latest`, floating git refs); heavy runtimes where a lighter option fits; hand-written duplicates of generated types; extra databases/frameworks outside the preset. Forbidden without an owner ADR (`D-nnn`): any dependency with a disallowed or unknown license (`PROJECT-MAP.md §2.2`).

## 2. Working method
2.1 Start with `scripts/verify/smort resume --lane <lane> [--agent <slug>] --compact` (or `smort.md §1`, incl. `@appendix` codebase truth) and `scripts/verify/smort status` (1-screen fleet, staged `M0`, `awaiting-slot`, Living Appendix & Self-Healing snapshot + next-command recommendation). Follow `@continue` + `scripts/verify/smort-claim --resume [--rebase]` if resuming an active claim; otherwise claim via `smort-claim` (`TASKS.md §5`) and orient via `smort impact` (transitive Git-diff blast radius: covering tests, ADRs/tasks/findings/incidents, Tarjan bridges & `A1_SENSITIVE_PATHS` risk level), `smort appendix --compact`, `smort dashboard --out verify/logs/dashboard.html` (5-tab offline cockpit with Dark/Light theme toggle + directional upstream/downstream blast-radius graph highlighting: Living Appendix, Architecture Graph, Task Board, Findings & Lessons, Self-Healing CI & Prod), `smort search "<q>" --format leane`, `smort def <sym>`, `smort explain <target>`, `smort path <A> <B>`, `smort affected --compact`, and `project-map --section` (or read-only `smort mcp`, wired across harnesses via `scripts/verify/install-hooks --agents --target all|claude|cursor|gemini|codex|vscode --write-mcp <path>`) before broad grepping. Run `scripts/verify/smort-doctor --fix-safe` (dry-run default) for safe local hygiene repairs, and checkpoint before stopping with `scripts/verify/smort-handoff --agent <slug> --auto`.
2.2 Commit failing checks first at the lowest layer owning the behavior (`§3.1`).
2.3 Small conventional commits (`feat(scope):`, `fix(scope):`, `test(T-nnn):`, `docs:`, `chore:`).
2.4 Reconcile in `T-45→T-15` using the **fast gate**; never push after `T-15` freeze.
2.5 Re-read your own diff (`base...HEAD`, not only tip commit) and claims before `in-review`; record self-caught fixes in `changes/T-nnn.md` and non-obvious dead ends/wins via `scripts/verify/lessons-reflect log`.
2.6 Refer to other agents by full ID (`AGENTS.md §6, M1`).
2.7 UI/copy: zero generic AI-template slop (`§4.8`), and plain prose for human briefs/PRs (`§4.7`).

### 2.8 Hybrid human collaborators
Human engineers may open normal PRs without authoring smort files; PRs still pass CI/`project-checks.sh` + secret scan, and the **integration lane** handles task files, `changes/T-nnn.md`, `PROJECT-MAP.md` updates, and `HANDOFF.md` bookkeeping on their behalf.

### 2.9 Reference-Coding & License Wall
Before implementing non-trivial algorithms, parsers, or protocol integrations, inspect pinned peer/reference implementations with exact `file:line` citations as **evidence, not authority**. Index any local reference directory natively (zero external deps, stored gitignored in incremental SQLite FTS5 under `verify/logs/code-index-corpus-<name>.db` with SHA-256 tree provenance) via `scripts/verify/code-index corpus index <name> <dir>`, `corpus refresh <name>`, `corpus list`, `corpus search <name> "<query>" [--kind ...] [--file ...] [--format leane]`, and `corpus remove <name>`. `code-index corpus index` enforces an automatic **SPDX License Wall** (`PROJECT-MAP.md §2.2`): permissive licenses pass, weak-copyleft warns (approach-only), and copyleft/unknown licenses (e.g., GPL/AGPL/SSPL into a permissive repo) exit `1` unless explicitly approved (`--allow-license`) — **never copy copyleft code**. Reject reference indexes older than 30 days (warned automatically on `corpus search`), and **never index the working repository into a shared reference corpus** (mixing your own buggy code in returns your own mistakes as precedent).

### 2.10 SINE Discipline (DRY · YAGNI · KISS · Simple Is Not Easy)
- **Rule of 1 for truth; Rule of 3 for utilities (DRY):** Deduplicate *invariants, schemas, auth/capability boundaries, and runtime shells* on occurrence #1 (never maintain a second diverging deploy shell); wait for **3 concrete callers** before extracting utility abstractions so agents don't invent premature wrapper slop.
- **Right-sized YAGNI (incl. formal verification):** Zero speculative config flags, dead exports, or unused files. When a repo uses formal verification, verify only the high-consequence core (~5–15%: state machines, auth, money, parsers, concurrency) directly in a native prover (Direct Dafny, Rust+Verus/Kani, Lean 4) — no multi-language translation hoppers.
- **Attack-the-Premise Stop Rule (KISS):** When **2 failed fixes share the same premise**, STOP patching, write the premise down, and test/falsify it directly before editing again.
- **Mandatory SINE Subtraction Pass (before `in-review`):** Once checks are green, do a dedicated simplification pass: delete dead branches/flags, collapse single-caller wrappers, tighten `verify/ratchet.json` `max_debt` ceilings (`ratchet-check --debt <k>=<n> --tighten --update`), and treat negative-LOC simplifications that preserve all invariants as first-class wins.

## 3. Work verifiability

### 3.1 Acceptance checks come first (red → green + negative control)
- Every task lists machine-checkable acceptance checks before `ready` (`TASKS.md §3`), including ≥ 1 failure/negative case.
- **Authoritative `base` execution:** `gate` and `smort-verify` execute every `Type: auto` row in `## Acceptance checks` from authoritative **`base`** as a real shell command (never write prose in the Check column; use `Type: manual` for non-automated checks). Builders MUST NOT weaken, modify, or delete base `AC-*` rows (`touch-set-check` blocks tampering).
- Commit checks first and capture the **Red** SHA and failing log; pass `--red-sha <sha>` (and `--verify-red-cmd "<cmd>"` at `T2+`) to `scripts/verify/gate` and `smort-verify` to prove `<sha>` is strictly inside `BASE..HEAD` (an ancestor of `HEAD`, distinct from `HEAD`, strictly after `merge-base(BASE, HEAD)`) and fails before the fix.
- **Tests must fail for the defect:** For every important behavioral claim, confirm via red-SHA failure or targeted mutation/source-hunk revert that the regression test fails for the *intended* reason (asserting the specific diagnostic or state transition, not an incidental non-zero exit).
- Unautomatable criteria use scripted manual checks with evidence (screenshot/trace/video), marked `manual`.
- MUST NOT: weaken, delete, or rewrite a failing check after implementation just to pass.

### 3.2 Proof-of-work block (required on every PR and `in-review` / `verified` transition)

Generate automatically via `scripts/verify/gate --fast --task T-nnn --red-sha <sha> --emit-pow`, then complete the **3-part Provenance Split**, negative-control proof, and measurements:

```markdown
### Proof of work: T-{{nnn}} (Approval: {{A0/A1}})
- Commit SHA: {{full sha}}   Branch: {{branch}}   Code diff: {{n}} lines
- Gate run: {{CI url → conclusion}} or `ci: unavailable (reason); local log verify/logs/... → exit 0` (`smort-done ok=1 exit=0`)
- Red run (strict BASE..HEAD verified): {{red sha}} → {{CI url or local log}}
- Negative control / mutation proof: {{what revert/mutation was tested → exact failure observed}}
- **Verified (commands run → observed output):** `{{command}}` → {{exit 0 + key output}}
- **Assumed — NOT tested (with falsifier):** {{item + what check would falsify it, or "none"}}
- **Not run / N/A (reason):** {{skipped gate/section + why, or "none"}}
- Tests: before {{n/n}} → after {{n/n}}; skipped {{0}} (must not increase)
- Coverage / mutation (per tier): {{before → after}} / {{% or "n/a (tier)"}}
- Measurements: {{metric: before → after (budget + sanity floor)}} · Measured on: {{hardware, OS, backend}}
- UI evidence: {{before/after screenshots or trace}}, or "no UI change"
- Preview/build: {{url or artifact}} (branch {{branch}}, sha {{short sha}}), or "n/a"
- Acceptance checks: {{AC-1 pass (log link)}}
```

### 3.3 CI and the local gate (fail-open change scope)
- CI is source of truth when available. When unavailable, verifier runs `scripts/verify/smort-verify` in a clean checkout at PR head, attaches the log, and writes `ci: unavailable (reason)`. Never write "CI green".
- **Fail-open scope rule:** Prose is **not** inert when `claim-check`, `project-map`, or `code-index verify-docs` inspect it. Any unknown path or touched contract/doc file read by a verification test runs the full fast gate—never skip checks on doubt.
- A flaky check (fails any of 5 reruns in deep verification) is `unverifiable` until stabilized.

### 3.4 Independent verifier & read-coverage check
- **Canonical 2-step command (default `T2` `production` & `T3` `hardened`):**
  1. **Initialize review manifest:** `scripts/verify/smort-verify T-nnn --verifier <full-id> --init-review-manifest verify/logs/review-T-nnn.json` (fails immediately if immutable control-plane files were touched). Inspect the diff (`--no-textconv --no-ext-diff --no-color`), then record `lines_read` for every reviewable file and `review_rules_checked` for every matched `verify/review-rules.json` rule.
  2. **Execute trusted gate & attest:** `scripts/verify/smort-verify T-nnn --verifier <full-id> --review-manifest verify/logs/review-T-nnn.json --red-sha <sha> --verify-red-cmd "<cmd>" [--negative-control "<proof>"] [--allow-no-red --allow-no-red-reason "<why>"] [--findings <jsonl>] [--record-blocked] [--sign-key <path>] [--notes-only] --execute --push`.
  - At `T2+`, code changes require BOTH `--red-sha` + `--verify-red-cmd` (or `--allow-no-red --allow-no-red-reason "<why>"`; at `T3` `hardened`, `--allow-no-red` is rejected unless an accepted `D-nnn` is cited) AND `review_rules_checked` acknowledging all matched `verify/review-rules.json` rules.
  - `smort-verify` inspects the PR from an **isolated standalone clone** at PR head against current upstream base (`base...HEAD`, hooks disabled), pre-blocks control-plane/symlink tampering, executes authoritative `base` `Type: auto` `AC-*` checks once while passing `--skip-ac` to its trusted env-scrubbed `gate --fast --fail-fast`, collects strict numeric `$SMORT_METRICS_OUT` outside the clone (symlink-rejected & redacted), and writes a **schema-v2 Git Note** on `refs/notes/smort-verify` pinning `source_sha`, `verified_code_hash`, `base_sha`, `policy_tier`, `ac_results`, `red_green`, `metrics`, `review_rules_checked`, `negative_control`, `coverage_rate`, and evaluated `findings` (validated fail-closed by `smort-integrate` and `slot-apply`; running `gate --fast` manually does **not** create an attestation). When `verify/allowed_signers` exists on `base`/`main` (or at `T3` `hardened`), `--sign-key` / `SMORT_SIGN_KEY` is mandatory; bootstrap signers in 1 command via `smort-verify --init-signers` and inspect cryptographic attestations via `smort-verify --inspect-note <ref>`. Open `P0`/`P1` findings fail exit `1` (pass `--record-blocked` to record `status: blocked` and exit `1`).
- **Manual review checklist alongside `smort-verify`:** verify acceptance checks, negative-control/mutation proof, diff-vs-claim, approval class accuracy (`A0` vs `A1`), Hub Bypass Check (when touching security/auth/validation paths), **horizontal cross-cutting seams** (shared caches/state, auth/capability boundaries, cross-package contracts, dev↔deploy recovery parity, absence of speculative bloat), and touched domain criteria.
- **Files in scope:** `smort-verify --review-manifest <json>` takes one entry per changed file outside `tasks/`, `handoffs/`, `changes/`, and `verify/events/*.jsonl` (`path`, `status` [`reviewed` or `skipped`], `reason`, `lines_read`, `total`) plus top-level `review_rules_checked` (or manifest object `{"files": [...], "review_rules_checked": [...]}`). `smort-verify` cross-checks `lines_read`/`total` against tree-measured blob line counts, rejects `status: skipped` on non-excluded reviewable code files, lists files in scope, and states `coverage_rate` (`reviewed / reviewable`). A missing file, incomplete read, 0% coverage, or unacknowledged matched rule is `unverifiable (partial review)`, never `verified`. Chunk a file longer than 2,000 lines so a silent truncation cannot stand in for a full review.
- **Findings:** `smort-verify --findings <jsonl>` appends a `## Findings` block (and persists evaluated findings in `refs/notes/smort-verify` for `--notes-only`). Each line has `path`, `existing_code`, `severity` (`P0`–`P3`), `domain` (1–8), `evidence`, and `status` (`open`, `fixed`, or `dismissed`). `existing_code` must appear verbatim in that file's review diff; if it does not, the finding is `unanchored` and stays on the report. A dismissal stands only on ground A (the quoted code is absent from the diff) or ground B (a cited `file:line` exists, and the evidence quotes that line, which is not the quoted code). Protected categories (memory safety, concurrency, security, auth, injection, data-loss, crypto, privilege, declaration consistency, behaviour/compatibility change, unused parameters) close only by a fix or an accepted owner ADR waiver (`D-nnn` with `- Status: accepted` on `base:docs/decisions/`). Open `P0`/`P1` findings block `smort-integrate` and `slot-apply`.
- **Review diff:** Build the diff with `--no-textconv --no-ext-diff --no-color`, so a textconv filter or external driver cannot rewrite the bytes under review. The file list records an exclusion reason: `binary`, `vendored`, `generated`, `too-large`, or `secret-path`. Paths under `.ssh/`, SSH key files (`id_rsa`, `id_ed25519`, `id_ecdsa`, `id_dsa`, `id_xmss`), private key files (`.pem`, `.key`, `.p12`, `.pfx`), `.env*`, and credential files (`.netrc`, `.npmrc`, `.pypirc`, `.dockercfg`, `.git-credentials`, `.pgpass`, `.htpasswd`) are never opened. This check reimplements ideas from Alibaba open-code-review (`https://github.com/alibaba/open-code-review`, Apache-2.0). The wording and the code are original; their prompts and rule documents are not copied.
- **Independence rule:** Prefer a different model from the builder. Single-model setups may use a **fresh clean-context session** (zero builder chat history), explicitly labelled `verified (fresh-session, same-model)`. Same-session self-verification is strictly `unverifiable`.
- **Verdict:** `verified` (or `verified (fresh-session, same-model)`), `failed (reason)`, or `unverifiable (reason)`. Only `verified` with a matching `refs/notes/smort-verify` attestation may integrate or merge.
- **Owner spot checks:** Random re-verification at any slot; mismatch opens a P0 Domain 6 task.

### 3.5 No hallucinated facts & anti-circularity
- Never cite a file, function, command, URL, version, or number not observed in tool output this session. Never cite private machine-local paths (`/tmp/`, `/Users/`, `/home/...`) as PR evidence—commit fixtures or cite CI/repo paths. Keep `ASSUMPTION:` out of proof lines. Unknowns stay `unknown`.
- **Anti-circularity rule:** Never use an index, map, handoff, lessons summary, or code graph (`PROJECT-MAP.md`, `TASKS.md §9`, `verify/code-index.json`, `verify/LESSONS.md`, `HANDOFF.md`) as evidence when the task concerns the correctness of that artifact, the verification gate, or the code you just edited. Always verify directly against live source files and real command output. Static code indexes cannot resolve dynamic dispatch, reflection, or runtime DI—treat `code-index` as a navigation accelerator, never a substitute for running tests.

### 3.6 Change brief and large-diff risk list
`changes/T-nnn.md` records the behaviour the diff changes and the decisions still open:

```markdown
## Behaviour changes
- **Workflow:** {{who does what}}
- **Before:** {{previous behaviour}}
- **After:** {{new behaviour}}
- **Location:** {{file:line}}

## Pre-merge decisions
- **Required fix:** {{must land before merge, or "none"}}
- **Acceptance check:** {{command or test that must pass, or "none"}}
- **Owner choice:** {{decision only the owner can make, or "none"}}
```

`gate-brief` prints one line per `M0` (bounded to `main...base`) and each `A1` from that file (`git show` of the branch). A missing brief is `none recorded` and does not fail the brief. When one file changes by 50 lines or more, or one directory changes by 100 lines or more, `smort-verify` writes a risk list ordered high to low before the files-in-scope read. Sensitive paths come first, then larger diffs. Optional `verify/review-rules.json` (immutable; loaded authoritatively from `base`) uses schema `{"rules": [{"id": "auth-1", "glob": "src/auth/**", "checklist": ["item 1", "item 2"], "merge_default": "block|review|merge"}]}` (`"id"` optional; `"checklist"` may be a string or list of strings; first matching glob wins; `merge_default: "block"` escalates `A0 → A1`; at `T2+`, `--review-manifest` must acknowledge matched rule IDs/globs in `review_rules_checked`). Unmatched files use the default checklist opening with "favor precision; stay silent when context is unclear" and naming the 8 domains. `smort-resume --lane verifier` prints the rule for each changed file.

## 4. Output acceptance criteria (QA bar)

Applicable items follow `{{PROFILE}}` and `{{MATURITY_TARGET}}` (`T1`=`mvp`, `T2`=`production`, `T3`=`hardened`). Failed item = not `merge-ready`. Waivers require an owner ADR (`D-nnn`) with expiry.

### 4.1 Code
| Item | Threshold | Min Tier | Check |
|---|---|---|---|
| Lint & format | 0 warnings; format clean; strict types | T1 | Repo linter/formatter/typechecker |
| Suppressions, proofs & config tamper | No untracked `@ts-ignore`/`eslint-disable`/`#[allow]`/`TODO`/`FIXME`, blanket disables or security/safety suppressions without `D-nnn`, formal proof cheats (`assume`/`sorry`/`admit`/`{:verify false}`/`decreases *`/diagnostic spoofing), empty `catch` or `except: pass`, leftover debug prints, `: any`, or unauthorized `scripts/verify/*` / CI / manifest / linter weakening | T1 | `scripts/verify/fake-work-scan` |
| Durable vs. invocation state & ties | Zero-work reruns preserve all sibling durable fields; equal-best matches use explicit deterministic tie-breaks (never map iteration order); telemetry counters tested (deleting an increment fails a test) | T1 | Integration tests + verifier |
| Fail-closed & `NEVER_MOCK` | Unimplemented features refuse loudly (never `200`/`201` no-op stubs); real data views never silently fall back to mock/sample data on error | T1 | Negative-control tests + verifier |
| Dead code, clones & debt ratchets | 0 unused exports/deps; 0 new clones ≥ `{{30}}` tokens; tightening `max_debt` ratchets hold with 0 stale slack | T2 | `knip` / `cargo machete` / `jscpd` + `ratchet-check --tighten` |
| Boundaries | Routes/webhooks/handlers validate input once at the edge into typed capabilities and return typed errors; operational errors never masquerade as factual empty/`UNKNOWN` | T1 | Review + tests |

### 4.2 Tests
| Item | Threshold | Min Tier | Check |
|---|---|---|---|
| Unit + integration | Every changed behavior has a unit test; boundaries have integration tests; bug fixes have red→green + negative-control regression tests | T1 | Verifier maps hunks → tests |
| No skips / fake tests | 0 new skips, tautological asserts, or unexplained test deletions; boundary fixtures tested (`cap-1`, `cap`, `cap+1`) where caps apply | T1 | `scripts/verify/fake-work-scan` |
| E2E journeys | Touched critical user journeys pass E2E (isolated per-test state, deterministic clocks/IDs) | T2 | Profile E2E suite |
| Coverage & ratchets | Ratchet holds (`verify/ratchet.json`); ≥ `{{80%}}` lines per module, 100% on `{{CRITICAL_PATHS}}` | T2 | Coverage + `scripts/verify/ratchet-check` |
| Deep hardening | 0% flake over 5 E2E reruns; mutation ≥ `{{80%}}` on `{{CRITICAL_MODULES}}`; ≥ `{{10}}` min/night fuzzing | T3 | Nightly deep gate |

### 4.3 UI / UX (profiles with UI)
- **T1:** Before/after screenshot of changed screens; loading, empty, and error states on data views (`NEVER_MOCK` on live views); real copy (zero `§4.8` slop).
- **T2+ (`web`):** Snapshots at `{{360, 768, 1280, 1920}}` px; WCAG 2.2 AA with 0 axe errors; keyboard-only completion; no horizontal overflow.

### 4.4 Performance
- **T1:** No obvious O(n²)/blocking regressions; critical metrics measured on `release` (never `quick`) with `"Measured on:"` + paired correctness sanity floor.
- **T2+:** `verify/budgets.json` & `AGENTS.md §2.2` budgets hold (`.md` sizes reported without byte ceiling); ≤ `{{5%}}` regression vs. baseline; `web` Lighthouse perf ≥ `{{90}}`, a11y ≥ `{{95}}`, LCP ≤ 2.5 s, INP ≤ 200 ms, CLS ≤ 0.1.
- **Native accelerator & A/B benchmarking (opt-in):** Run `scripts/verify/smort bench --iterations 3` for latency baselines and `scripts/verify/smort accel status|build|bench` to inspect, compile, and A/B-benchmark the optional C23/FTLC native accelerator (`smort-accel batch-strip` wired into `code-index build --accel auto|ftlc`, `literal-search` in `code-index`, and `entropy-scan` in `fake-work-scan`, with transparent pure-Python fallback).
- **7-Question Benchmark Sanity Check (before claiming any perf win):** *(1) Why not 2× faster? (2) Was the baseline fairly configured/warmed? (3) Did it violate memory/safety/accuracy limits? (4) Did all error paths stay clean? (5) Does alternating A/B ≥ 5× reproduce? (6) Does it matter end-to-end? (7) Did the measured work actually execute (not dead-code eliminated or cache-only)?*

### 4.5 Security
| Item | Threshold | Min Tier | Check |
|---|---|---|---|
| Secrets & `.env` | 0 findings; persisted briefs/lessons/handoffs redacted; optional zero-dep SARIF 2.1.0 export (`--sarif <path>`, redacted) | T1 | `fake-work-scan` (`--staged` + `--sarif` + `gate --sarif`) + `gitleaks detect` |
| Authz, anti-enum & origin | Protected endpoints tested allow **and** deny; authz-before-existence (no enumeration oracle); credential-origin separation; webhook signatures verified first | T1 | Integration tests + verifier |
| Hub Bypass & spawn audit | 0 non-test files bypassing central auth/validation/policy hubs; async/thread spawns propagate authz context | T2 | `scripts/verify/code-index bypass` + verifier |
| Advisories & licenses | 0 high/critical CVEs; all licenses allowed (Reference-Coding License Wall obeyed); zero runtime import cycles or undeclared map edges | T2 | `npm/cargo/pip audit` + `project-map` + `code-index` |

### 4.6 Docs
`ARCHITECTURE-TDD.md §1–§13` updated for behavior/contract/schema changes; documented symbols/types verified live via `scripts/verify/code-index verify-docs` (T2+); capability claims verified via `scripts/verify/claim-check`; ADRs in `docs/decisions/D-nnn-slug.md`; `changes/T-nnn.md` present; generated bindings fresh; clean-clone `scripts/smoke.sh` passes (T2+).

### 4.7 Copy & human-vs-machine output discipline
Zero banned names (`{{BANNED_NAMES}}`) or `§4.8` buzzwords; every factual claim observed (`§3.5`); spell check clean (`cspell`, T2+). **Dual-format rule:** `--compact` single-line machine records (`@ok ...`) are strictly for agent-to-tool exchanges—**never** compress human-facing slot briefs, PR descriptions, or owner messages into cryptic arrow-chain shorthand.

### 4.8 Slop list: auto-reject
| Category | Pattern |
|---|---|
| Design | Glow blobs / gradient orbs; generic icon-title-text card grids; cliché "Get started" hero; emoji as UI icons; centered everything |
| Copy | "seamless", "revolutionize", "unlock", "supercharge", "elevate", "cutting-edge", "game-changer", "empower", "next-level", "in today's fast-paced world"; lorem ipsum; "Feature 1/2/3"; fake testimonials/logos; cryptic machine arrow-chains in human prose |
| Code | Commented-out code; leftover debug prints (`console.log`/`dbg!`/`breakpoint()`); `: any`/`as any`; empty `catch` or `except: pass`; `unwrap()` on external input; silent `200`/`201` unimplemented stubs; silent mock fallback on real views; copy-paste blocks; dead files; unused deps |
| Tests | Assertion-free tests; `expect(true)`/`assert!(true)`; asserting a mock's return; unexplained snapshot updates; new skips; lowered thresholds; tests that still pass when the fix is reverted |
| Claims | "should work", "probably fixed", "tested locally" without a gate log; machine-local paths (`/tmp/`, `/Users/`, `/home/...`) as evidence; numbers without tool output or `"Measured on:"`; claiming `CI green` when unavailable; citing index/graph instead of live code/tests |
| Docs | Restating code line-by-line; filler intros; empty headings; stale commands, unverified capability claims failing `claim-check`, or renamed symbols failing `code-index verify-docs` |

## 5. Definition of done (per task)

Done only when evidenced in the Proof-of-Work block and attested `verified` via `smort-verify`:
- [ ] Acceptance checks committed first (Red), now passing (Green) with strict `BASE..HEAD` `--red-sha` & negative-control/mutation failure verified.
- [ ] Fast gate (`scripts/verify/gate --fast --task T-nnn --red-sha <sha>`) clean on committed tree (`smort-done ok=1 exit=0`: cohesive single-scope `touch_set`, `A0` sensitive-path check clean, zero fake-work/secret/claim hits, hot-set budgets, ratchets, map & `code-index --check-map --cycles` green).
- [ ] Applicable `§4` QA items for `{{MATURITY_TARGET}}` pass with zero `§4.8` slop hits.
- [ ] `ARCHITECTURE-TDD.md` and `PROJECT-MAP.md` feature/constituent notes updated if contracts/behavior changed (`code-index verify-docs` clean at T2+); `changes/T-nnn.md` written.
- [ ] UI changes include before/after screenshots (preview URL with branch+SHA where applicable; incomplete UX behind a flag).
- [ ] Verifier attested `verified` on the exact final head via `scripts/verify/smort-verify` (`refs/notes/smort-verify` + optional SSH signature) with full read-coverage logged.

## 6. PR checklist (paste into every PR body — or generate via `scripts/verify/gate --fast --emit-pr`)

```markdown
## What and why
{{2–3 sentences; task ID (T-nnn), feature ID (F-nnn), requirement IDs (FR/NFR), approval class (A0/A1)}}
Touch-set: {{paths}} · Code diff: {{non-generated changed lines}} lines · Merge order / prereqs: {{independent or after PR #n}}

## Risky changes / owner review focus
{{Explicitly flag behavioral, schema, auth, dependency, or UX risk—or "none (A0 internal implementation/test)"}}

## Proof of work
{{Output of `scripts/verify/gate --fast --task T-nnn --red-sha <sha> --emit-pow`, plus Provenance Split & measurements/UI links}}

## Evidence table (claim → diff → negative control)
| Claim / invariant | Authoritative source | Test / check | Mutation / negative control | Result on head | Known gap |
|---|---|---|---|---|---|

## Touched domain impact
| Domain | Before | After | Evidence |
|---|---|---|---|

## Checklist
- [ ] Canonical branch `smort/T-nnn`; targets integration base; effective `base...HEAD` inspected; nothing in `{{DO_NOT_TOUCH}}` touched
- [ ] Cohesive single-scope PR inside `touch_set`; `A0` touches zero `{{A1_SENSITIVE_PATHS}}`; generated files regenerated
- [ ] Red→green + negative-control PoW & gate log linked; no machine-local paths; verifier verdict + read coverage linked; no secrets
- [ ] `ARCHITECTURE-TDD.md` / `PROJECT-MAP.md` updated (or "no change needed"); `claim-check` clean; `PRD.md` untouched

## Needs the owner (for next availability slot)
{{decision items (`docs/OPERATIONS.md §8`), or "none"}}
```
