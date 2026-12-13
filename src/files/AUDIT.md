# AUDIT.md: {{PROJECT_NAME}} multi-dimensional grading (snapshot)

<!--
Map: PROJECT-MAP.md · Rules: AGENTS.md · Playbook: docs/PLAYBOOK.md · Loop: PROGRAM.md · Resume: scripts/verify/smort-resume
Owner: integration lane (rebuilt nightly on `smort/ops-audit`, ≤ {{AUDIT_MAX_MIN}} min).
History lives in `AUDIT-LOG.md`. Builders attach domain evidence in `changes/T-nnn.md`.
-->

Audit date: {{YYYY-MM-DD}} · Main SHA: {{sha}} · Auditor: {{full ID}} · Verifier: {{full ID}}
Profile: {{PROFILE}} · Maturity target: `{{MATURITY_TARGET}}` (`mvp` / `production` / `hardened`)

## 0. Multi-dimensional grading rules (canonical)

1. **Two orthogonal axes:**
   - **Completion & Autonomy (§1):** Feature Completion (`Must` verified / total), Verification Confidence, and Counted Autonomy Health (`A0` shipped without interrupts, pre-slot catches, hot-set budget usage).
   - **8 Engineering Domains (§2 & §4):** Each graded by **Discrete Maturity Tier (`T0`–`T3`) + Exact Checklist Ratio (`k/n` criteria passing toward the next tier)**—eliminating both subjective 0.1-point LLM jitter and coarse flatline blindness!
2. **Tier definitions:**
   - **`T0` (Broken / Unverified)** — failing core checks, active P0/P1 flaw, or missing baseline proof.
   - **`T1` (Baseline / MVP)** — all T1 checklist items pass.
   - **`T2` (Production-Ready)** — all T1 + T2 checklist items pass.
   - **`T3` (Hardened)** — all T1 + T2 + T3 checklist items pass.
   - **`unscored`** (no fresh evidence) · **`n/a (reason, D-nnn)`** (owner-approved).
3. **Target by Maturity:** `mvp` = `T1` all (`T2` on Domains 1 & 3); `production` = `T2` all; `hardened` = `T3` all.
4. **Evidence & Verifier authority:** Every checked criterion cites tool output, gate log, `file:line`, `"Measured on:"`, or screenshot (never private local workstation paths). Unevidenced = unchecked / `unscored`. Verifier recomputes from linked evidence obeying anti-circularity (`docs/PLAYBOOK.md §3.5`).
5. **Objective merge blocks:** Tier regression, `k/n` checklist drop on a touched domain, ratchet/budget regression, perf regression > `{{5%}}` or broken sanity floor, failed gate/`claim-check`/`ci-guard`/QA item, or new P0/P1 finding.
6. **Rotation:** Nightly pass audits 2–3 rotating domains (oldest first) + every domain touched today, within `{{AUDIT_MAX_MIN}}` min; Sunday audits all 8.

## 1. Executive & completion dashboard

<!-- Run `scripts/verify/smort-doctor --sync-audit` on integration/nightly pass to auto-populate Feature completion, Verification confidence (attestation %, findings precision, review coverage rate), and Autonomy health (A0 shipped, gate catches, hot-set bytes) from _smort_lib, refs/notes/smort-verify, and verify/events/. -->

| Dimension | Metric | Current | Target |
|---|---|---|---|
| **Feature completion** | `Must` / `Should` features (`PROJECT-MAP §1.0`) verified | {{0/0 Must (0%) · 0/0 Should}} | 100% `Must` |
| **Engineering quality** | Lowest domain tier · Domains at `{{MATURITY_TARGET}}` | {{unscored}} · {{0/8}} | 8/8 at target |
| **Verification confidence** | Independently verified PRs w/ full read coverage + negative control (7d) · findings precision (confirmed/(confirmed+dismissed)) · coverage rate · Ratchets · Claim/Fake hits | {{100%}} · {{n/a}} · {{n/a}} · {{held}} · {{0}} | 100% · ≥ 0.80 · 1.00 · held · 0 |
| **Autonomy health (counted)** | `A0` tasks shipped (0 interrupts) · Gate catches pre-slot · Hot set bytes · Reverts | {{0}} · {{0}} · {{0 B}} · {{0}} | ≥ 70% `A0` · sizes reported · 0 reverts |

Active merge blocks: {{none / PR #n: objective reason}} · Domains audited tonight: {{list}}

## 2. Domain scorecard

<!-- `scripts/verify/smort-triage scan` scans `## 2. Domain scorecard` for rows where Verified tier < Target, Missing criteria is non-empty, and Task is unassigned, drafting deduplicated `audit_gap` tasks. -->

| # | Domain | Target | Verified tier | Next-tier checklist (`k/n`) | Missing criteria | Last audited | Task |
|---|---|---|---|---|---|---|---|
| 1 | Correctness & Soundness | {{target tier}} | {{unscored}} | {{0/4}} | {{list}} | {{date}} | {{T-xxx}} |
| 2 | Architecture & Dependencies | {{target tier}} | | | | | |
| 3 | Security & Safety | {{target tier}} | | | | | |
| 4 | Performance & Footprint | {{target tier}} | | | | | |
| 5 | Code Quality & Anti-Slop | {{target tier}} | | | | | |
| 6 | Verifiability & Rigor | {{target tier}} | | | | | |
| 7 | Operational Readiness & UX | {{target tier}} | | | | | |
| 8 | Delivery & Coordination | {{target tier}} | | | | | |

## 3. Findings

<!-- `scripts/verify/smort-triage scan` parses `## 3. Findings` (columns resolved dynamically from header: `Finding`, `Evidence`, `Domain`, skipping rows with an assigned `T-nnn` in `Task` or closed `Status` like `resolved`/`fixed`/`closed`/`dismissed`/`done`). Keep this heading & column contract intact. -->

| ID | Severity (P0–P3) | Domain | Finding | Evidence (`file:line` / log) | Recommendation | Task | Status |
|---|---|---|---|---|---|---|---|

## 4. Domains (binary checklist criteria per tier)

A domain earns tier `Tx` when **100% of criteria up to `Tx` pass with linked evidence**; `k/n` reports progress on the next tier's checklist.

### 4.1 Correctness & Soundness
- **T1 (4 checks):** (1) Unit/integration suite passes; (2) every built `Must` requirement has happy + failure-case test; (3) zero false/unproved PR claims & `NEVER_MOCK` held on real data views; (4) bug fixes have red→green + negative-control regression tests.
- **T2 (4 checks):** (1) Critical user journeys pass E2E; (2) edge/invalid/boundary (`cap-1`/`cap`/`cap+1`) inputs, durable zero-work resumes (preserving sibling fields), and explicit equal-best tie-breaking tested; (3) zero skipped tests; (4) coverage ≥ `{{80%}}` per module & 100% on `{{CRITICAL_PATHS}}`.
- **T3 (3 checks):** (1) 0% E2E flake across 5 reruns (≤ 10 min); (2) property tests on input-heavy logic; (3) runtime invariant & legacy-schema upgrade tests clean.

### 4.2 Architecture & Dependencies
- **T1 (4 checks):** (1) `scripts/verify/project-map --check` & `code-index --check-map --cycles` clean (TOC, leaf ownership, status monotonicity, acyclic); (2) zero upward layer edges without `D-nnn`; (3) all direct external deps listed & license-allowed (Reference-Coding License Wall obeyed); (4) cross-boundary contracts in `ARCHITECTURE-TDD.md §6`.
- **T2 (4 checks):** (1) Zero `AMBIGUOUS` edges on `Must` features & ecosystem extractors (`PROJECT-MAP §2.3`) show zero undeclared imports; (2) `scripts/verify/code-index verify-docs` clean (documented symbols/types exist in live code); (3) zero unused deps; (4) Wiring Q&A table covers core flows with proving tests.
- **T3 (2 checks):** (1) Measured component scaling limits & god-node coupling (`code-index hubs`) reviewed; (2) Wiring Q&A covers 100% of `ARCHITECTURE-TDD.md §6` contracts.

*Wiring Q&A trace sample:*
| Q# | Contract / flow question | Answer | Code path (`file:line`) | Proving test |
|---|---|---|---|---|

### 4.3 Security & Safety
- **T1 (4 checks):** (1) `fake-work-scan` (`--staged` + gate) & `gitleaks` clean (zero secrets/`.env`, `scripts/verify/*` immutable, persisted outputs redacted); (2) every protected entry point authz-tested allow + deny with authz-before-existence (no enumeration oracle); (3) inputs validated, webhook signatures verified first, and unimplemented surfaces fail closed (zero silent `200`/`201` stubs); (4) `A0→A1` sensitive-path guard + `{{TRUSTED_AUTHORS}}` `<untrusted_source>` trust boundary enforced.
- **T2 (5 checks):** (1) Zero high/critical CVEs; (2) all STRIDE threats mitigated with tests & credential-origin separation enforced; (3) Wiring-over-allow grant table exact (zero unused/ungranted permissions); (4) `scripts/verify/code-index bypass` Hub Bypass Check clean + async/thread spawn guard-propagation audit clean; (5) strict security headers/CSP (web) or loopback-default bind (services).
- **T3 (3 checks):** (1) Zero safety/owner-boundary incidents for 30 days; (2) adversarial/red-team review clean; (3) automated grant-divergence gate active.

*Wiring-over-allow grant inventory:*
| Grant (scope / env / flag / CORS / public table) | Declared in | Used at (`file:line`) | Verdict (`match`/`unused`/`ungranted`) |
|---|---|---|---|

### 4.4 Performance & Footprint
- **T1 (2 checks):** (1) Core paths benchmarked on `release` with `"Measured on:"` + paired correctness sanity floor; (2) zero obvious O(n²) / > `{{5%}}` regressions.
- **T2 (3 checks):** (1) `verify/budgets.json` (incl. `ratchet-check --check-hot-set`) & `AGENTS.md §2.2` perf budgets held; (2) cold start & steady RSS/bundle size measured & logged; (3) web Lighthouse perf ≥ `{{90}}` & LCP ≤ 2.5 s (web profile).
- **T3 (3 checks):** (1) ≥ 10% headroom on RAM/size budgets; (2) flat 30-min memory leak soak test; (3) flat/falling size trend over 14 days.

### 4.5 Code Quality & Anti-Slop
- **T1 (4 checks):** (1) Zero lint/format/strict-type warnings; (2) `fake-work-scan` clean (zero debug prints, `: any`, empty `catch`/`except: pass`, slop copy, untracked TODOs); (3) conventional commits; (4) docs updated alongside code & human briefs/PRs written in plain prose (`docs/PLAYBOOK.md §4.7`).
- **T2 (4 checks):** (1) Zero unused exports/deps (`knip`/`cargo machete`); (2) zero clones ≥ `{{30}}` tokens; (3) spell check & banned-name scan clean; (4) public interfaces documented.
- **T3 (2 checks):** (1) Zero waivers & zero slop hits for 30 days; (2) clean owner spot check.

### 4.6 Verifiability & Rigor
- **T1 (4 checks):** (1) 100% of merged/staged PRs verified from clean checkouts with full read-coverage logged (`docs/PLAYBOOK.md §3.4`); (2) strict `BASE..HEAD` red→green + negative-control/mutation PoW blocks with 3-part Provenance Split & zero machine-local evidence paths; (3) zero fake-work/`claim-check`/`ci-guard` hits & anti-circularity obeyed (`docs/PLAYBOOK.md §3.5`); (4) `verify/ratchet.json` held.
- **T2 (4 checks):** (1) Evidence table (`claim → diff → negative control`) verified on all PRs & telemetry increments tested; (2) Review Rigor 4 tables completed with tested risk checks; (3) bi-temporal `verify/LESSONS.md` synthesized cleanly (no default byte ceiling) & recurring mistakes promoted to `AGENTS.md §6`; (4) `AUDIT.md` §1 reports findings precision (confirmed/(confirmed+dismissed)) and the review coverage rate.
- **T3 (3 checks):** (1) Mutation score ≥ `{{80%}}` on `{{CRITICAL_MODULES}}`; (2) cross-model verifier confirmed; (3) owner spot check matched this week.

*Review Rigor tables (completed during nightly audit):*
| Claim / decision reviewed | Kept / changed | Reason & evidence | Promoted to `AGENTS.md §6`? |
|---|---|---|---|

| Proposed change | Strongest steelman for current design | Evidence | Verdict (`proceed`/`modify`/`drop`) |
|---|---|---|---|

| Rank | Top weak point / risky assumption | Likelihood × Impact | Concrete check / task |
|---|---|---|---|

| Rank | Improvement idea | Target domain / metric | Impact / Effort (1–5) | Next step |
|---|---|---|---|---|

### 4.7 Operational Readiness & UX
- **T1 (4 checks):** (1) Reproducible local setup with verified expected outputs; (2) actionable fail-closed error handling (names cause, state change, tested recovery; exit `4` non-TTY confirmation on destructive ops); (3) loading, empty, and error states (`NEVER_MOCK`) on all data views; (4) before/after screenshots on UI PRs.
- **T2 (4 checks):** (1) Clean-clone `scripts/smoke.sh` passes with zero warnings (≤ 5 min) & zero-trust release check verifies declared matrix + exits non-zero on uncheckable skip; (2) observability instruments all `PRD §4` metrics without PII; (3) external calls have tested timeouts/retries & operational recipes pass negative-control compositions (`AGENTS.md §4`); (4) web WCAG 2.2 AA 0 axe errors + keyboard-complete + responsive snapshots.
- **T3 (3 checks):** (1) Nightly ≥ `{{10}}` min fuzzing on parsers/reducers with zero crashes; (2) fault-injection tests pass; (3) multi-platform / real-user ergonomics check passed.

### 4.8 Delivery & Coordination
- **T1 (4 checks):** (1) Zero stacked feature PRs; (2) `touch-set-check`, `tasks-index --live`, `ci-guard`, and `gate` clean; (3) sharded `handoffs/` & `verify/lessons/` current (no `.md` byte or line ceiling); (4) PRs are cohesive single-scope inside minimal `touch_set` & within `{{MAX_OPEN_PRS}}`.
- **T2 (4 checks):** (1) `conflict-matrix` (textual + constituent/hub semantic overlap) current & combined-branch semantic check green; (2) zero dropped behaviors on rebase & multi-worktree safety (`--worktree`, `SMORT_ALLOWED_IDENT`) clean; (3) zero `AGENTS.md §6` Known Mistake repeats in 14 days & 3-Outcome Triage obeyed; (4) ≤ 1 slot deferral/week & `A0` flow unblocked.
- **T3 (3 checks):** (1) Zero textual conflicts for 7 days; (2) reconciliation consistently ≤ 15 min; (3) automated enforcement across all lanes & A/B experiments tracked where traffic permits.

## 5. Migration map from v3 (25 domains → 8 domains)
- **1 Correctness & Soundness** ← v3 #4 Soundness, #11 Capabilities, #12 Features, #13 Functionality, #16 E2E
- **2 Architecture & Dependencies** ← v3 #1 Architecture, #15 Wiring Q&A, #21 Holistic
- **3 Security & Safety** ← v3 #5 Security, #6 Safety, #14 Wiring over allow
- **4 Performance & Footprint** ← v3 #9 RAM usage, #10 Lightweightedness
- **5 Code Quality & Anti-Slop** ← v3 #19 Hygiene, #24 QA / output quality
- **6 Verifiability & Rigor** ← v3 #17 Review rigor, #23 Verifiability
- **7 Operational Readiness & UX** ← v3 #7 Skills/tools, #8 Ergonomics, #18 Sanity, #20 Hardness
- **8 Delivery & Coordination** ← v3 #2 Memory, #3 Swarm, #22 A/B testing, #25 Merge readiness
