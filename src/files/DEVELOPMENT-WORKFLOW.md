# DEVELOPMENT-WORKFLOW.md: the loop on one page

<!--
Map: PROJECT-MAP.md · Rules: AGENTS.md · Playbook: docs/PLAYBOOK.md · Operations: docs/OPERATIONS.md · Settings: PROGRAM.md · Resume: scripts/verify/smort-resume
Owner: {{OWNER}}. Map only—canonical rules live in linked files; if this disagrees, the linked file wins.
-->

## 1. Where everything lives

| Topic | Canonical home |
|---|---|
| Hot Ruleset (no byte ceiling): hard rules `1.0–1.14`, `A0`/`A1`/`A2`, budgets, commands, security, permanent known mistakes | `AGENTS.md §0–§6` |
| Hot Settings Sheet (no byte ceiling): availability slots, `A0` flow, roster/solo fast-path, freeze, usage cap, trusted authors | `PROGRAM.md §0–§1` |
| Cold Playbook (on-demand): stack presets, working method (hybrid human, Reference-Coding + License Wall), Provenance Split PoW, verifier + read coverage, anti-circularity, QA bar, slop list, DoD, PR checklist | `docs/PLAYBOOK.md §1–§6` |
| Cold Operations Manual (on-demand): loop diagram, daily rhythm, nightly audit, reconciliation, `A0` promotion, rollback, `A2` hotfix, completion mode, 3-Outcome Triage, slot brief & `slot-apply` batch reply syntax, decision-queue format | `docs/OPERATIONS.md §1–§8` |
| Bi-temporal self-healing experiential memory (no default byte ceiling; opt-in `--max-bytes`) | `verify/LESSONS.md` & `verify/lessons/` |
| Product requirements & compliance (100% owner-owned) | `PRD.md` (competitors: `docs/COMPETITORS.md`) |
| Unified Index: Features, Constituents, auto-TOC, Epistemic Dependencies, Build Order + fast incremental `code-index` | `PROJECT-MAP.md` & `scripts/verify/code-index` |
| Topology, durable/data model, contracts (`verify-docs`), zero-trust release gate, testing, budgets, ADRs, task derivation | `ARCHITECTURE-TDD.md` |
| Tasks, automated `smort-triage` 5-trigger ticket engine, atomic claims (`smort-claim`), `A0` promotion (`smort-integrate`), delegation queue, 24 zero-dep Day-1 scripts/lib + 3 configs | `TASKS.md` |
| Multi-dimensional grading (8 domains × tier/checklist + 3 completion metrics; `smort-doctor --sync-audit`) | `AUDIT.md` & `AUDIT-LOG.md` |
| Sharded resume state (`@continue`, `smort-handoff --auto`, `verify/events/`, no byte/line ceiling) | `handoffs/<agent-slug>.md` & `HANDOFF.md` (`smort.md §1`) |

## 2. Flow from idea to project completion
1. **Mode router first** (`smort.md` top): matching stamp resumes; any older stamp upgrades in place (`smort.md §4.2`, `--repair` if needed); a newer stamp stops (never downgrade). **Zero-Question Install** only with zero markers (`smort.md §3–§4`, `smort-doctor`, optional `spike/<slug>` & `install-hooks`) → auto-detect defaults (`ASSUMPTION:`), draft `PRD.md` + `PROJECT-MAP.md` + `ARCHITECTURE-TDD.md`, open `smort/install`, queue async **Spec Slot (`D-001`)**, and **immediately branch `smort/dev`** (`main` stays 100% untouched — zero chat confirmation!).
2. **1-Call Resume & Atomic Claim** → `scripts/verify/smort-resume --lane <lane> --compact` (follow `@continue` / `smort-claim --resume [--rebase]` if mid-task) → `scripts/verify/smort-claim --lane <lane> --agent <slug> --compact` (`smort/T-nnn`).
3. **Orient & Build Red → Green (+ Negative Control)** → `code-index affected --compact`/`query --compact` + `project-map --section` + Reference-Coding (`docs/PLAYBOOK.md §2.9`) → cohesive single-scope build (no arbitrary line cap) → `scripts/verify/gate --fast --red-sha <sha> [--verify-red-cmd "<cmd>"] --emit-pow [--emit-pr]` + `changes/T-nnn.md` + `lessons-reflect log` + `smort-handoff --agent <slug> --auto`.
4. **Independent Verify (2-step T2+ flow)** → run `scripts/verify/smort-verify T-nnn --verifier <id> --init-review-manifest verify/logs/review-T-nnn.json` → inspect diff & fill `lines_read` + `review_rules_checked` → run `scripts/verify/smort-verify T-nnn --verifier <id> --review-manifest verify/logs/review-T-nnn.json --red-sha <sha> --verify-red-cmd "<cmd>" [--negative-control "<proof>"] [--allow-no-red --allow-no-red-reason "<why>"] --execute --push` from an isolated standalone clone (writes schema-v2 `refs/notes/smort-verify` + optional/T3-mandatory SSH signature) obeying read-coverage & anti-circularity rules.
5. **Continuous `A0` / Pre-Built `A1`**:
   - **`A0`** integrates continuously in 1 command via `scripts/verify/smort-integrate T-nnn --execute --push` onto `smort/dev` Day 0 (or `main --allow-main` once `D-001` authorizes `auto-merge-main`; validates schema-v2 policy & cross-task `base_sha` contracts)—zero interruptions, zero waiting!
   - **`A1`** is pre-built, verified, and queued in `awaiting-slot` (never asking in chat!) so it arrives decision-ready alongside `M0` (`smort/dev → main`) at your **Availability Slot** (`scripts/verify/gate-brief --json-out verify/logs/slot-manifest.json`, plain human prose + Risk-Sliced Review Maps + counted ROI) for a 1-line batch reply (`approve M0 M1 M2; D1 A`) executed deterministically via `scripts/verify/slot-apply --execute [--push] [--bookkeeping-pr]`.
6. **Nightly Bounded Audit** (`≤ {{AUDIT_MAX_MIN}}` min) → `lessons-reflect build` + `smort-doctor --sync-audit` + `code-index verify-docs`/`bypass` + `claim-check` + `ci-guard` + `project-map --sync-status` + `tasks-index --update-live` + `smort-triage scan --execute && smort-triage promote --dry-run` + 8-domain audit → `smort/ops-audit` PR → `smort-handoff --rollup`.
7. **Project Complete** → 100% `Must` features verified + 8/8 domains at target → Release Candidate Brief → quiet `maintenance` mode.
