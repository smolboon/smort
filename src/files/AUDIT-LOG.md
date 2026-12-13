# AUDIT-LOG.md: {{PROJECT_NAME}} audit history (append-only)

<!--
Map: PROJECT-MAP.md · Rules: AGENTS.md · Loop: PROGRAM.md · Resume: scripts/verify/smort-resume
Owner: integration lane only (committed on `smort/ops-audit`). Append-only; newest entry at bottom.
Corrections append a new line: `Correction to YYYY-MM-DD: <what> (<evidence>)`. All times in {{OWNER_TZ}}.
-->

## Entry template

```markdown
## {{YYYY-MM-DD}}

Audit: {{HH:MM–HH:MM}} · Base SHA: {{sha}} · Auditor: {{full ID}} · Verifier: {{full ID}}
Features: {{x/y Must}} · Lowest domain: {{T1 3/4 Domain}} · At target: {{n/8}} · Autonomy: {{a0_n}} `A0` / {{a1_n}} `A1` · Pre-slot catches: {{n}}

### Domain changes (changed only)
| # | Domain | Before | After (verified) | Cause (PR / task) | Evidence |
|---|---|---|---|---|---|

### Availability slots & continuous A0 promotions
- Continuous `A0` promoted (`{{A0_FLOW}}`): {{T-nnn (#n), ... or "none"}}
- Slot `{{Name HH:MM}}`: Merged `{{M0, M1 (#n)}}` · Decisions `{{D-nnn}}` · Conflicts `{{x/y}}` · Reconcile `{{n}}` min · Usage `{{u}}%`

### Verifier outcomes & ratchets
- Verifier: {{n}} verified / {{n}} failed / {{n}} unverifiable · Ratchets & budgets held: {{yes/no}} (tests {{before→after}}, cov {{before→after}}, hot-set {{bytes}} B)
- Tasks auto-created (`smort-triage`) / archived / parked: {{summary}} · `AUDIT.md §1` synced (`smort-doctor --sync-audit`) · Lessons reflected: {{active/retired_stale/human_overrides}} · Known mistakes promoted: {{M-n or none}}
```

## Log

<!-- Append entries below this line. -->
