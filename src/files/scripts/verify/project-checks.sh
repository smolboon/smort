#!/usr/bin/env bash
# Wire observed build, lint, format, typecheck, unit/integration (--fast) and deep (--full) checks here.
# Optional metric envelope: write JSON to ${SMORT_METRICS_OUT:-verify/logs/project-metrics.json} so `gate`
# automatically enforces `ratchet-check` floors, tightening `max_debt`, and `perf` budgets:
#   {"test_count": 42, "coverage_pct": 85.0, "mutation_pct": 0.0, "debt": {"legacy_any": 0}, "perf": {"p95_ms": 12.4}}
# Exits 2 (UNVERIFIABLE) until wired to the project's real commands.
set -euo pipefail
MODE="${1:---fast}"
echo "UNVERIFIABLE: scripts/verify/project-checks.sh is not wired yet (mode=$MODE)" >&2
exit 2
