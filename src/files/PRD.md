# PRD.md: {{PROJECT_NAME}} product requirements

<!--
Owner: {{OWNER}} ONLY. Agents draft v1 during install and propose edits via decision queue.
Agents MUST NOT edit approved PRD.md content directly (mechanically enforced; AGENTS.md §1.8).
Competitor tracking lives in `docs/COMPETITORS.md`. All dates are local {{OWNER_TZ}} time.
-->

Status: {{draft / approved v1.0 on YYYY-MM-DD (D-001)}}
Linked docs: `PROJECT-MAP.md` · `ARCHITECTURE-TDD.md` · `docs/COMPETITORS.md`

## 1. Problem
Who has the problem, current workaround, cost (time/money/risk), and cited evidence. Do not name solutions or technologies here.

## 2. Personas
| ID | Persona | Context | Top goals | Top frustrations | Share |
|---|---|---|---|---|---|
| P1 | {{role}} | {{context}} | {{goals}} | {{frustrations}} | {{%}} |

## 3. Jobs to be done
| ID | Persona | When… | I want to… | So I can… | Frequency | Current workaround |
|---|---|---|---|---|---|---|
| J1 | P1 | {{situation}} | {{motivation}} | {{outcome}} | {{cadence}} | {{workaround}} |

## 4. Success & guardrail metrics
| ID | Metric | Exact formula | Baseline | Target | Deadline | Instrument (`ARCHITECTURE-TDD §11`) |
|---|---|---|---|---|---|---|
| SM-1 | {{metric}} | {{formula}} | {{baseline}} | {{numeric target}} | {{date}} | {{event/query}} |

MUST: include ≥ 1 guardrail metric (error rate, p95 latency, support load).

## 5. Requirements

### 5.1 Functional requirements
| ID | Requirement | Feature (`PROJECT-MAP §1.0`) | Persona/Job | MoSCoW | Testable acceptance criteria (Given/When/Then) | Constituents | Status |
|---|---|---|---|---|---|---|---|
| FR-001 | {{requirement}} | F-001 | P1 / J1 | Must | {{Given… When… Then…}} | {{S1.C1, S2.C1}} | {{proposed/approved/built/verified}} |

### 5.2 Non-functional requirements
| ID | Category | Requirement | Measure | Target | Priority | Constituents |
|---|---|---|---|---|---|---|
| NFR-001 | Performance | {{requirement}} | {{metric}} | {{target}} | Must | {{S2.C1}} |

MUST: IDs are permanent (retire as `retired (YYYY-MM-DD, reason)`). Every requirement traces to a Feature and ≥ 1 constituent once `PROJECT-MAP.md` is approved.

## 6. MoSCoW summary
| Must (≤ 60% effort; defines Project Complete) | Should | Could | Won't (this version) |
|---|---|---|---|
| {{F-001 / FR-001, NFR-001}} | {{…}} | {{…}} | {{…}} |

## 7. Non-goals (≥ 3)
| Non-goal | Why not now | Revisit when |
|---|---|---|
| {{non-goal}} | {{reason}} | {{trigger}} |

## 8. Assumptions
| ID | Assumption | Risk if wrong | How we validate | Owner |
|---|---|---|---|---|
| A1 | {{assumption}} | {{risk}} | {{check}} | {{owner}} |

## 9. Privacy & compliance (keep only rows that apply)
| Topic | Applies? | Requirement | How we comply | Evidence | Owner sign-off |
|---|---|---|---|---|---|
| Personal data inventory & retention | {{Y/N}} | {{data, stores, retention}} | {{controls}} | {{link}} | {{date / pending}} |
| Regional / domain laws (GDPR, CCPA, HIPAA, EAA/WCAG, SOC2) | {{Y/N}} | {{rules}} | {{controls}} | {{link}} | {{date / pending}} |

## 10. Open questions & change requests
| ID | Question / proposed change | Raised by / date | Affects | Options | Default | Status |
|---|---|---|---|---|---|---|
| Q-01 | {{question}} | {{who, date}} | {{IDs}} | {{A / B}} | {{option}} | {{open / queued / decided D-nnn}} |

## 11. Approval and change log
| Version | Date | Change | Requirement IDs | Decision ID | Approved by |
|---|---|---|---|---|---|
| 1.0 | {{YYYY-MM-DD}} | Initial approval | all | D-001 | {{OWNER}} |
