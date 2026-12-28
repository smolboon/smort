# PROGRAM.md: hot loop settings for {{PROJECT_NAME}}

<!--
Hot Settings Sheet (no byte ceiling). Ops manual: docs/OPERATIONS.md · Rules: AGENTS.md · Map: PROJECT-MAP.md · Playbook: docs/PLAYBOOK.md · Resume: scripts/verify/smort-resume
Owner: {{OWNER}} (settings change only with owner approval). All times in {{OWNER_TZ}}.
-->

## 0. Loop settings & availability slots

### 0.1 Core settings
| Field | Value |
|---|---|
| Owner, time zone | {{OWNER}}, {{OWNER_TZ}} |
| Availability slots | {{AVAILABILITY_SLOTS}} (e.g. `Morning 08:30–08:45`, `Evening 18:30–18:45`; wknd `async-only`) |
| `A0` continuous flow | `{{A0_FLOW}}` (`stage-smort-dev` → `smort/dev` Day 0, slot `M0` to `main`; OR `auto-merge-main` per `D-001`) |
| `A1` Merger (`main`) | {{MERGER}} (`owner` default; or integration under `D-nnn`) |
| Trusted authors | {{TRUSTED_AUTHORS}} (owner + configured agent handles) |
| Maturity target | {{MATURITY_TARGET}} (`mvp` / `production` / `hardened`) |
| Lifecycle mode | `{{active / maintenance / completed}}` (`docs/OPERATIONS.md §5.1`) |
| Max concurrent `A1`/in-flight PRs | `{{MAX_OPEN_PRS}}` (default `5`, excl. `smort/ops-audit` & merged/staged `A0`) |
| Slot `A1` batch cap | `{{MAX_SLOT_PRS}}` `A1` PRs/slot (default `5`; ≥ 1; no line cap; Risk-Sliced `≥ 300` L) |
| Nightly audit budget | `{{AUDIT_MAX_MIN}}` min (default `45`) |
| Channels | Briefs: {{BRIEF_CHANNEL}} · `A2`: {{ESCALATION_CHANNEL}} (quiet {{QUIET_HOURS}}) |
| Usage cap / Weekly spend cap | {{USAGE_CAP}} (70%; `docs/OPERATIONS.md §6.7`) / {{SPEND_CAP}} (\$0 until Mon plan) |
| Release freeze | {{off / on since YYYY-MM-DD HH:MM}} (`docs/OPERATIONS.md §6.6`) |
| Self-healing policy | `verify/heal-policy.json` (immutable CI/prod modes, breakers, allowlists; `docs/OPERATIONS.md §4.8–§4.9`) |
| Scheduled jobs | {{SCHEDULER}} (`manual` or cron/CI; `docs/OPERATIONS.md §2`) |

### 0.2 Agent roster & delegation matrix
Roster: `{{AGENT_ROSTER}}`. Delegate via `scripts/verify/tasks-index --live --next --lane <lane> --compact`. In `solo`, run Builder & Integration sequentially and verify in a fresh clean-context session (`smort.md §5.1`).

| Agent full ID | Role | Lanes | Capabilities | Verifies |
|---|---|---|---|---|
| `{{integration-agent-id}}` | Integration | `integration`, `infra`, `ops` | `smort-integrate`, `smort-triage`, `lessons-reflect`, `gate-brief`, `slot-apply`, human-PR bookkeeping | Never own |
| `{{builder-backend-id}}` | Builder | `backend`, `data`, `auth` | Toolchain, DB/contract tests | Never own |
| `{{builder-frontend-id}}` | Builder | `frontend`, `ux` | Playwright screenshots, a11y | Never own |
| `{{verifier-agent-id}}` | Verifier | All (isolated clone) | Cross-model preferred (or fresh session) | Every PR |
| `{{OWNER}}` | Owner | `A1` slots, `A2`, optional PRs (`docs/PLAYBOOK.md §2.8`) | Product & risk decisions | Spot checks |

## 1. Approval & operations pointers
- **`A0`:** Build red→green (no line cap), verify, promote continuously via `smort-integrate` (`docs/OPERATIONS.md §1, §4.3`).
- **`A1`:** Always pre-build, verify, and open PR into `awaiting-slot` (never ask in chat); merge at slot via `gate-brief` + `slot-apply` (`docs/OPERATIONS.md §3, §4.2, §7`).
- **`A2` & Triage:** Interrupt between slots ONLY for `A2` emergencies; obey 3-Outcome Triage & nightly `smort/ops-audit` (`docs/OPERATIONS.md §2, §4.7, §5–§6`).
