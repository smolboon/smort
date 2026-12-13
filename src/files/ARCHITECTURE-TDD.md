# ARCHITECTURE-TDD.md: {{PROJECT_NAME}} architecture and TDD

<!--
Map: PROJECT-MAP.md · Rules: AGENTS.md · Loop: PROGRAM.md · Resume: scripts/verify/smort-resume
Owner: agents. Owner approves v1 at Spec Slot and owner-only ADRs.
Update §1–§13 in the same PR as behavior/contract/schema changes. §14 and §15 index are hot (integration lane only).
Link PRD IDs and PROJECT-MAP Feature/Constituent IDs—never duplicate tables or edit PRD.md.
-->

Status: {{draft / approved YYYY-MM-DD (D-001)}} · Profile/Preset: {{PROFILE}} / {{STACK_PRESET}}
Observed toolchain versions: {{e.g. Node x.y, Rust x.y, Python x.y; never assumed}}

## 1. Overview
| Field | Value |
|---|---|
| Summary | {{2–3 sentences}} |
| PRD / Project Map | `PRD.md` ({{version}}) · `PROJECT-MAP.md` ({{D-001}}) |
| Covered / deferred features | {{F-001…}} / {{deferred + reason}} |

## 2. Runtime topology
```
{{ASCII or Mermaid runtime topology diagram; update in same commit as runtime changes}}
```

## 3. Constituents
Canonical Feature Index, Constituent Registry, visual TOC, edges, and build order live in `PROJECT-MAP.md`. Each piece of state has one owning constituent.

## 4. Core / Backend design
{{Key modules, services, jobs, concurrency model, and error-handling conventions for `{{STACK_PRESET}}`.}}

## 5. Data model (durable vs. invocation state)
| Table / store | Engine | Public / sensitive | Primary key & indexes | Personal data (`PRD §9`) | Retention | Owner constituent / writer |
|---|---|---|---|---|---|---|
| {{bookings}} | {{store}} | {{private}} | {{pk, idx}} | {{yes/no}} | {{period}} | {{S1.C2}} |

MUST: schema migrations are `approval: A1`, ship a migration + rollback plan tested against real prior schema generations, and distinguish **durable committed state** from **invocation-local counters/caches** so zero-work resumes preserve every sibling durable field.

## 6. API & boundary contracts
| Kind | Name / path | Provider → consumers (`PROJECT-MAP` edge) | Auth / caller check | Request / args | Response / side effects | Errors | Limits | Req ID |
|---|---|---|---|---|---|---|---|---|
| {{HTTP POST}} | {{/api/v1/bookings}} | S2.C1 → clients (E-002) | {{session + role}} | {{CreateBookingReq}} | {{201 Booking}} | {{400,401,403,409}} | {{rate limit}} | FR-001 |

| Shared type | Single source of truth | Generator / validation | Consumer location |
|---|---|---|---|
| `{{Booking}}` | `{{path}}` | `{{tool or schema}}` | `{{path}}` |

MUST (T2+): Keep every documented symbol & source path in sync with live code (`scripts/verify/code-index verify-docs`). Define explicit deterministic tie-breaking for equal-best matches (never hash-map iteration order), separate operational errors from factual `empty`/`UNKNOWN` answers, and return explicit `not_shown` counts whenever results are capped or filtered.

## 7. Frontend / UI (omit if non-UI profile)
Framework, routing, state, design tokens (`AGENTS.md §1.0`), WCAG 2.2 AA & keyboard paths, i18n, and mandatory loading/empty/error states (`NEVER_MOCK` on real views).

## 8. Auth & trust boundaries
Identity provider, session model, authorization enforcement points (authz-before-existence, credential-origin separation, async/thread spawn guard audit), `{{A1_SENSITIVE_PATHS}}`, and untrusted-input boundaries (`AGENTS.md §1.5, §4`).

| Role / caller | Allowed | Denied | Enforced at (hub checked by `code-index bypass`) |
|---|---|---|---|
| {{role}} | {{actions}} | {{denied actions}} | {{middleware + domain check}} |

## 9. Security (STRIDE & Phase-A Economic/Abuse Modeling)
| Threat / abuse vector | Asset / cost surface | Mitigation (invariant / cap) | Proving test | Status |
|---|---|---|---|---|
| {{Spoofing / Tampering / Injection / Privilege escalation / Cost amplification / Quota evasion / Replay / Griefing}} | {{asset or spend surface}} | {{control}} | {{test path}} | {{planned / done}} |

## 10. Infra and release (Zero-Trust Release Verification)
| Environment | URL / channel | Built from | Data | Who deploys |
|---|---|---|---|---|
| local | localhost | working tree | local/seeded | agent |
| preview (if web) | {{PREVIEW_URL}} | `smort/T-nnn` or `smort/dev` (labelled branch + SHA) | seeded | agent |
| production | {{PROD_URL}} | `main` after merge | real | owner (`A2`) |

**Zero-trust release gate (T2+):** Statically declare the expected target/artifact matrix (never trust the release page's own listing); verify checksums, actual binary/package version banner matching the tag, and a clean-data live smoke run—exiting non-zero on **any** uncheckable skip (a partially checked release is not verified). Every GitHub Actions job declares job-level `timeout-minutes` (`scripts/verify/ci-guard`). Feature flags: {{mechanism or "none"}}. Rollback: `docs/OPERATIONS.md §4.6`. Emergency hotfix: `docs/OPERATIONS.md §4.7`.

## 11. Observability
| Signal | Tool | Captured (no PII/secrets) | Escalation threshold |
|---|---|---|---|
| Logs / Errors / Uptime / Analytics | {{tools}} | {{events covering PRD §4 metrics}} | {{>1% errors 5m / 2 health fails}} |

Telemetry is a correctness surface: every counter increments only at the named event, and deleting an increment must fail a test.

## 12. Testing (TDD — Fast vs. Deep)
| Layer | Gate mode | Tool | Command (`project-checks.sh`) |
|---|---|---|---|
| Lint, format, types, unit, integration, contract | **Fast** (push & reconciliation) | {{tools}} | `{{command}}` |
| Doc-claim & symbol sync, Hub Bypass, CI timeout, E2E, visual/a11y, perf budgets | **Fast** (touched) / **Deep** (full) | `code-index` + `claim-check` + `ci-guard` + {{tools}} | `{{command}}` |
| 5× flake, mutation (`{{CRITICAL_MODULES}}`), fuzzing, leak soak | **Deep** (nightly / `hardened`) | {{tools}} | `{{command}}` |

- **Metrics & Quarantine:** Have `scripts/verify/project-checks.sh` write strict numeric JSON (`{"test_count": N, "coverage_pct": F, "mutation_pct": F, "debt": {...}, "perf": {...}}`) to `$SMORT_METRICS_OUT` so `gate` feeds `ratchet-check --metrics-file` automatically (symlinks & non-numeric values fail closed). Authoritative `base` `Type: auto` rows in `## Acceptance checks` are executed as shell commands by `gate` and `smort-verify`. Optional immutable `verify/flaky.json` tracks expiry-bounded flaky test quarantines (expired entries fail closed; active unexpired entries allow bounded retries on `project-checks.sh`).

| Critical journey | Feature / Req IDs | Test file | Last result |
|---|---|---|---|
| {{journey}} | {{F-001 / FR-001}} | `{{tests/e2e/...}}` | {{pass, date}} |

## 13. Performance & footprint budgets (measured on `release`)
| Component | Metric | Budget / baseline (`verify/budgets.json`) | Sanity floor | Measured | Measured on (hardware, OS, backend) | Date | Command | Status |
|---|---|---|---|---|---|---|---|---|
| {{component}} | {{metric}} | {{budget}} | {{e.g. ≥ 90% hits}} | {{value}} | {{machine/runner}} | {{date}} | `{{cmd}}` | {{ok / over}} |

Optional immutable `verify/baseline.json` (numeric map of metric → positive baseline, e.g. `{"p95_ms": 20.0, "hit_rate": 0.95}`) is auto-detected by `gate` and passed to `ratchet-check --baseline` against `$SMORT_METRICS_OUT` `perf` measurements (`≤ {{5%}}` max regression).

## 14. Development progress (hot: integration lane only)
| ID | Milestone | Features | Machine-checkable exit criteria | Planned | Actual | Status |
|---|---|---|---|---|---|---|
| MS-1 | {{Walking skeleton}} | F-001 | {{command passes gate}} | {{date}} | | {{planned}} |

| Date | Features verified | Lowest domain (tier + k/n) | A0 auto / A1 slot merges | Tasks done / ready / parked | Note |
|---|---|---|---|---|---|

## 15. Decision records (ADRs)
One file per decision: `docs/decisions/D-{{nnn}}-{{slug}}.md` (drafts: `docs/decisions/draft-{{slug}}.md`). Never edit accepted records except to mark `superseded by D-nnn`. Keep `- Status:` on its own line—`decision_status()` and `ratchet-check` fail closed to `proposed` when `Status:` is missing or still a `{{...}}` placeholder (`slot-apply` writes `- Status: accepted` automatically).

```markdown
# D-{{nnn}}: {{title}}
- Date: {{YYYY-MM-DD HH:MM}} · Slot: {{slot / agent / auto-default}}
- Status: {{proposed | accepted | superseded by D-nnn}}
- Needs owner: {{yes/no}} · Context: {{problem, IDs}} · Options: {{A / B}} · Decision: {{choice}}
- Consequences: {{trade-offs, follow-up tasks}} · Evidence: {{links}}
```

| ID | Title | Date | Slot | Status | File |
|---|---|---|---|---|---|

## 16. Task derivation & touch-sets
Derive tasks in `PROJECT-MAP.md §3` topological order (contracts first, then cohesive single-scope vertical slices `S`/`M`/`L` inside minimal `touch_set` — no arbitrary line-count cap):
- Label `approval: A0` for in-scope implementation/tests/refactors touching non-sensitive paths with `0` new direct runtime deps (unless a dep-scoped accepted `D-nnn` is listed in `depends_on:`); `contract_only: true` is allowed on non-sensitive `A0` tasks and triggers `code-index verify-docs`. Label `approval: A1` for `{{A1_SENSITIVE_PATHS}}`, schema migrations, unapproved new external deps, public API breaks, UX changes, or scope choices.
- Structural map changes or §6 contracts → `lane: integration` (`contract_only: true` for pure contracts/types).
- Run `scripts/verify/project-map --impact <constituent> --compact` AND `scripts/verify/code-index affected <file-or-symbol> --compact` before refactoring shared components so downstream callers, overrides, and tests are included in `touch_set` and approval class.
