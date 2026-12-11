#!/usr/bin/env python3
"""Comprehensive 23-suite zero-dependency verification harness for smort.md (v13, current TPL_VER).
Tests:
  1. Extraction (38 blocks), syntax, stdlib-only & dont_write_bytecode compliance, read-first size (reported, not capped), cross-refs, collision safety
  2. Hot/Cold context budgets (PROGRAM.md <= 5 KB, sharded handoffs/*.md, Week-2 headroom) & tightening max_debt ratchets
  3. Base-ref auto-resolution across Git topologies (_smort_lib.py)
  4. Unbounded cohesive tickets, parallel gate, canonical smort/T-nnn auto-task inference, smart gitleaks & --verify-red-cmd
  5. touch-set-check (additive DO_NOT_TOUCH, exact T-10 vs T-100 match) & fake-work-scan (formal proof anti-cheat, blanket/protected suppressions, history, entropy, vendor, deleted/renamed/chmod protected files, deleted test files)
  6. tasks-index full §5 delegation, sound glob_prefix, smort/dev base, deadlock-free batched overlay & malformed-branch DoS resilience
  7. project-map & live --section reading docs/PLAYBOOK.md & docs/OPERATIONS.md
  8. code-index schema v4: multiline TS & template literals, Python triple quotes, arrows, Rust grouped use, stat cache, scoped affected & Class.method/file::Symbol verify-docs
  9. ci-guard 2/4-space YAML, block scalars & expression timeouts
 10. claim-check & starter verify/claims.json
 11. conflict-matrix parallel merge-tree, sound disjoint-path pre-filter, spaces, worktree cache & timestamps
 12. gate-brief (M0 from smort/dev, head_sha pinning, --max-prs 5, Risk-Sliced Maps, JSON) & lessons-reflect (O(log K), batched --as-of, source-mtime --if-stale)
 13. smort-resume 1-call role startup packet, smort/dev base safety, ROLE_LANES fix, live health/progress, topic filter & redaction
 14. slot-apply deterministic reply parsing, unverified guard, TOCTOU head_sha pin block, --dry-run, --execute --push (with .githooks) & idempotent re-run
 15. install-hooks mechanical .githooks pre-commit secret block & pre-push main protection
 16. End-to-end smort v11 lifecycle smoke (extract -> doctor -> hooks -> resume -> smort-claim -> gate -> smort-verify -> smort-handoff -> smort-integrate --require-attestation -> brief -> slot-apply --push)
 17. smort-claim 1-command atomic task claimer (dry-run, dirty guard, CAS race rollback+retry, explicit-ID freeze/terminal/DO_NOT_TOUCH guards, offline, empty queue)
 18. smort-doctor 1-command health & env diagnostic (23 scripts, pycache_hygiene, strict warnings, leftover *.smort-new, template mismatch)
 19. smort-handoff 1-command crash-safe, secret-redacted, budget-enforced builder shard writer & integration rollup (--prune-hours, overflow truncation)
 20. smort-integrate 1-command serialized A0 promoter (A1/unverified/sensitive/history-secret/conflict/freeze/main guards, dry-run, --execute --push --delete-source, idempotency)
 21. smort-verify 1-command cryptographically-attested clean-checkout verifier (anti-self-verify, fresh-session mode, detached worktree, read coverage, horizontal seams, verified_code_hash tamper detection in smort-integrate & slot-apply)
 22. smort-upgrade 1-command non-destructive in-place upgrader (dry-run, atomic engine upgrades, SHA-256 manifest auto-upgrades unmodified templates, preserves customized owner templates & project-checks.sh, .gitignore sync, --bump-version & --cleanup-new)"""
import ast
import datetime
import hashlib
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import time
from pathlib import Path

TPL_VER = "2026-12-10.v25"

REPO_ROOT = Path(__file__).resolve().parent.parent
SMORT_MD = REPO_ROOT / "smort.md"


def run(cmd, cwd, env=None, check=False, input_text=None):
    merged_env = os.environ.copy()
    merged_env.setdefault("GIT_AUTHOR_NAME", "Smort Tester")
    merged_env.setdefault("GIT_AUTHOR_EMAIL", "tester@example.com")
    merged_env.setdefault("GIT_COMMITTER_NAME", "Smort Tester")
    merged_env.setdefault("GIT_COMMITTER_EMAIL", "tester@example.com")
    if env:
        merged_env.update(env)
    res = subprocess.run(
        cmd,
        cwd=str(cwd),
        env=merged_env,
        input=input_text,
        capture_output=True,
        text=True,
        check=False,
    )
    if check and res.returncode != 0:
        raise RuntimeError(
            f"Command {cmd!r} failed (rc={res.returncode})\nSTDOUT:\n{res.stdout}\nSTDERR:\n{res.stderr}"
        )
    return res


def extract_smort(dest: Path) -> int:
    src = SMORT_MD.read_text(encoding="utf-8")
    for d in (
        "tasks/archive",
        "changes",
        "docs/decisions",
        "handoffs",
        "verify/conflicts",
        "verify/logs",
        "verify/lessons",
        "scripts/verify",
    ):
        (dest / d).mkdir(parents=True, exist_ok=True)
    fence = "~" * 4
    pat = re.compile(
        rf"^### [78]\.\d+ `([^`]+)`[^\n]*\n\n{fence}[a-z]*\n(.*?)\n{fence}",
        re.M | re.S,
    )
    count = 0
    for m in pat.finditer(src):
        target = dest / m.group(1)
        out = target if not target.exists() else Path(f"{target}.smort-new")
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(m.group(2) + "\n", encoding="utf-8")
        if m.group(1).startswith("scripts/verify/") and m.group(1) != "scripts/verify/_smort_lib.py":
            out.chmod(out.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
        count += 1
    return count


def init_git_repo(work: Path, bare: Path | None = None, default_branch: str = "main"):
    run(["git", "init", "-b", default_branch], work, check=True)
    run(["git", "config", "user.name", "Smort Tester"], work, check=True)
    run(["git", "config", "user.email", "tester@example.com"], work, check=True)
    (work / ".gitignore").write_text("verify/logs/\nverify/code-index*.json\n.env\n", encoding="utf-8")
    if bare is not None:
        run(["git", "init", "--bare", str(bare)], bare.parent, check=True)
        run(["git", "remote", "add", "origin", str(bare)], work, check=True)


def attach_review_manifest(work: Path, tid: str, base: str = "") -> str:
    """Write a complete review manifest for tid so smort-verify can record files in scope."""
    if not base:
        base = run([sys.executable, "scripts/verify/_smort_lib.py", "--resolve-base"], work, check=True).stdout.strip()
    head = ""
    for cand in (f"origin/smort/{tid}", f"smort/{tid}"):
        if run(["git", "rev-parse", "--verify", "--quiet", f"{cand}^{{commit}}"], work).returncode == 0:
            head = cand
            break
    if not head:
        raise AssertionError(f"no branch for {tid}")
    script = f"""
import json, subprocess, sys
import _smort_lib as S
base, head = {base!r}, {head!r}
rows, err = S.review_file_list(base, head)
if err:
    print(err, file=sys.stderr)
    sys.exit(2)
entries = []
for row in rows:
    path = row["path"]
    if path.startswith(("tasks/", "handoffs/", "changes/")):
        continue
    if row.get("reason") or row.get("git_status") == "D":
        entries.append({{"path": path, "status": "skipped", "reason": row.get("reason") or "deleted", "lines_read": 0, "total": 0}})
        continue
    show = subprocess.run(["git", "show", f"{{head}}:{{path}}"], capture_output=True)
    total = len(show.stdout.splitlines()) if show.returncode == 0 else 0
    entries.append({{"path": path, "status": "reviewed", "reason": "", "lines_read": total, "total": total}})
print(json.dumps(entries))
"""
    built = run(
        [sys.executable, "-c", script],
        work,
        env={"PYTHONPATH": "scripts/verify", "PYTHONDONTWRITEBYTECODE": "1"},
    )
    if built.returncode != 0:
        raise AssertionError(f"manifest build failed for {tid}:\n{built.stdout}\n{built.stderr}")
    dest = work / "verify" / "logs" / f"review-manifest-{tid}.json"
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(built.stdout, encoding="utf-8")
    return str(dest)


def commit_all(work: Path, msg: str, env=None) -> str:
    run(["git", "add", "-A"], work, check=True)
    run(["git", "commit", "-m", msg], work, env=env, check=True)
    return run(["git", "rev-parse", "HEAD"], work, check=True).stdout.strip()


def make_task(
    tid: str,
    title: str = "Sample task",
    approval: str = "A0",
    lane: str = "backend",
    priority: str = "P1",
    estimate: str = "M",
    status: str = "ready",
    constituents: list[str] | None = None,
    depends_on: list[str] | None = None,
    touch_set: list[str] | None = None,
    contract_only: bool = False,
    approval_reason: str = "none",
) -> str:
    consts = ", ".join(constituents or ["S1.C1"])
    deps = ", ".join(depends_on or [])
    ts_lines = "\n".join(f"  - {p}" for p in (touch_set or ["src/core/domain/**"]))
    return f"""---
id: {tid}
title: {title}
feature: F-001
constituents: [{consts}]
domain: 1 Correctness & Soundness
traces_to: [FR-001]
lane: {lane}
approval: {approval}
approval_reason: {approval_reason}
priority: {priority}
estimate: {estimate}
depends_on: [{deps}]
contract_only: {str(contract_only).lower()}
touch_set:
{ts_lines}
regenerate:
  - none
flag: none
status: {status}
claim: none
pr: none
---

## Context
Test task {tid}.
"""


# ---------------------------------------------------------------------------
# Suite 1: Extraction (38 blocks), Syntax, Zero-Dep, STOP-READING, Cross-Refs
# ---------------------------------------------------------------------------
def suite_1_extraction_and_static_checks():
    src = SMORT_MD.read_text(encoding="utf-8")
    assert f"Template version: {TPL_VER}" in src
    assert "TOKEN-BUDGET DIRECTIVE — STOP READING AT" in src[:1500]
    stop_marker = "\n<!-- SMORT-STOP-READING-HERE -->\n"
    assert stop_marker in src
    head_bytes = len(src[: src.index(stop_marker)].encode("utf-8"))
    # Informational only. The read-first manual has no byte ceiling.
    print(f"read-first §0-§6: {head_bytes} B (informational, no ceiling)")
    assert head_bytes > 0
    assert "has no byte ceiling" in src
    assert len(re.findall(r"^~~~~", src, re.M)) == 76, "Expected 76 ~~~~ fence markers (38 blocks)"

    for bad in ("{{400}}", "{{800}}", "{{MAX_GATE_LINES}}", "{{5}}", "{{45}}", "{{T2}}", "2026-11-25.v10", "2026-11-25.v11", "2026-11-25.v12", "2026-12-01.v13", "2026-12-01.v14", "2026-12-02.v15", "2026-12-03.v16", "smort v6", "smort v7", "smort v8", "smort v9", "smort v10", "smort v11", "smort v12"):
        assert bad not in src, f"Stale placeholder/version {bad} still present in smort.md"
    assert not re.search(r"PROGRAM\.md\s*§[2-8]", src), "Stale PROGRAM.md §2-§8 ref still present in smort.md"

    with tempfile.TemporaryDirectory() as td:
        work = Path(td)
        ext_match = re.search(r"### 4\.1 .*?```bash\n(.*?)\n```", src, re.S)
        assert ext_match, "Missing §4.1 extractor block"
        r = run(["bash", "-c", ext_match.group(1)], work, env={"SMORT_FILE": str(SMORT_MD)})
        assert r.returncode == 0, f"§4.1 extractor failed:\n{r.stdout}\n{r.stderr}"
        assert "extracted 38 smort v13 files" in r.stdout

        expected_files = [
            "AGENTS.md", "PROGRAM.md", "PROJECT-MAP.md", "TASKS.md", "PRD.md",
            "ARCHITECTURE-TDD.md", "AUDIT.md", "AUDIT-LOG.md",
            "DEVELOPMENT-WORKFLOW.md", "HANDOFF.md", "docs/PLAYBOOK.md", "docs/OPERATIONS.md",
            "scripts/verify/_smort_lib.py", "scripts/verify/gate",
            "scripts/verify/touch-set-check", "scripts/verify/fake-work-scan",
            "scripts/verify/ratchet-check", "scripts/verify/tasks-index",
            "scripts/verify/project-map", "scripts/verify/code-index",
            "scripts/verify/conflict-matrix", "scripts/verify/gate-brief",
            "scripts/verify/lessons-reflect", "scripts/verify/project-checks.sh",
            "scripts/verify/ci-guard", "scripts/verify/claim-check",
            "scripts/verify/smort-resume", "scripts/verify/slot-apply",
            "scripts/verify/install-hooks", "scripts/verify/smort-claim",
            "scripts/verify/smort-doctor", "scripts/verify/smort-handoff",
            "scripts/verify/smort-integrate", "scripts/verify/smort-verify",
            "scripts/verify/smort-upgrade",
            "verify/ratchet.json", "verify/claims.json", "verify/budgets.json",
        ]
        assert len(expected_files) == 38
        for rel in expected_files:
            p = work / rel
            assert p.is_file(), f"Missing extracted file: {rel}"
            if rel.startswith("scripts/verify/") and rel != "scripts/verify/_smort_lib.py":
                assert os.access(p, os.X_OK), f"Script not executable: {rel}"
        assert not os.access(work / "scripts/verify/_smort_lib.py", os.X_OK), "_smort_lib.py should be library (non-exec)"
        mf = work / "verify/smort-manifest.json"
        assert mf.is_file(), "§4.1 extractor should seed verify/smort-manifest.json"
        mf_data = json.loads(mf.read_text(encoding="utf-8"))
        assert mf_data["edition"] == "v13" and mf_data["version"] == TPL_VER and "AGENTS.md" in mf_data["files"]
        assert f"installed={TPL_VER}" in r.stdout and f"latest={TPL_VER}" in r.stdout

        stdlib = set(sys.stdlib_module_names) | {"_smort_lib"}
        for p in sorted((work / "scripts/verify").iterdir()):
            txt = p.read_text(encoding="utf-8")
            assert '.lstrip("./")' not in txt and ".lstrip('./')" not in txt, f"Dotfile lstrip bug in {p.name}"
            if txt.startswith("#!/usr/bin/env python3") or p.suffix == ".py":
                assert "sys.dont_write_bytecode = True" in txt, f"Missing sys.dont_write_bytecode = True in {p.name}"
                tree = ast.parse(txt, filename=p.name)
                for node in ast.walk(tree):
                    if isinstance(node, ast.Import):
                        for a in node.names:
                            assert a.name.split(".")[0] in stdlib, f"Non-stdlib import {a.name} in {p.name}"
                    elif isinstance(node, ast.ImportFrom) and node.module:
                        assert node.module.split(".")[0] in stdlib, f"Non-stdlib from-import {node.module} in {p.name}"
            elif txt.startswith("#!/usr/bin/env bash"):
                bn = run(["bash", "-n", str(p)], work)
                assert bn.returncode == 0, f"bash -n failed for {p.name}: {bn.stderr}"

        for jf in ("verify/ratchet.json", "verify/claims.json", "verify/budgets.json"):
            json.loads((work / jf).read_text(encoding="utf-8"))

        stale_rx = re.compile(r"(?:AGENTS\.md\s*(?:§|:)(?:5|6\.[1-9]|7|8|9|10|2\.4)|PROGRAM\.md\s*§[2-8])")
        for rel in expected_files:
            if rel.endswith((".md", ".json")):
                hits = stale_rx.findall((work / rel).read_text(encoding="utf-8"))
                assert not hits, f"Stale cross-ref(s) in {rel}: {hits}"

        head = src[: src.index(stop_marker)]
        assert head.find("MODE ROUTER") < head.find("TOKEN-BUDGET DIRECTIVE")
        assert "never downgrade" in head.lower()
        assert "Upgrade notes" in head
        assert "YYYY-MM-DD.vN" in head

        # Re-running install on a live tree resumes and does not touch project state.
        tasks_p = work / "TASKS.md"
        tasks_before = tasks_p.read_bytes()
        tasks_p.write_bytes(tasks_before + b"\nSTATE-KEEP-TASKS\n")
        r2 = run(["bash", "-c", ext_match.group(1)], work, env={"SMORT_FILE": str(SMORT_MD)})
        assert r2.returncode == 0, r2.stderr
        assert "RESUME:" in r2.stdout and f"installed={TPL_VER}" in r2.stdout and f"latest={TPL_VER}" in r2.stdout
        assert tasks_p.read_bytes() == tasks_before + b"\nSTATE-KEEP-TASKS\n"
        assert not list(work.rglob("*.smort-new"))

        # Non-smort AGENTS.md still collides to *.smort-new instead of being overwritten.
        with tempfile.TemporaryDirectory() as td_plain:
            plain = Path(td_plain)
            (plain / "AGENTS.md").write_text("not smort\n", encoding="utf-8")
            r_plain = run(["bash", "-c", ext_match.group(1)], plain, env={"SMORT_FILE": str(SMORT_MD)})
            assert r_plain.returncode == 0, r_plain.stderr
            assert (plain / "AGENTS.md").read_text(encoding="utf-8") == "not smort\n"
            assert (plain / "AGENTS.md.smort-new").is_file()

        # Newer-than-file install refuses to downgrade and writes nothing.
        with tempfile.TemporaryDirectory() as td_new:
            newer = Path(td_new)
            (newer / "AGENTS.md").write_text(
                "smort edition: v13.\nTemplate version: 2099-01-01.v99.\nKEEP-AGENTS\n",
                encoding="utf-8",
            )
            (newer / "PROGRAM.md").write_text("KEEP-PROGRAM\n", encoding="utf-8")
            r_new = run(["bash", "-c", ext_match.group(1)], newer, env={"SMORT_FILE": str(SMORT_MD)})
            assert r_new.returncode == 1, r_new.stdout
            assert "STOP:" in r_new.stdout and "refusing to downgrade" in r_new.stdout
            assert "installed=2099-01-01.v99" in r_new.stdout and f"latest={TPL_VER}" in r_new.stdout
            assert (newer / "PROGRAM.md").read_text(encoding="utf-8") == "KEEP-PROGRAM\n"
            assert not (newer / "TASKS.md").exists()


# ---------------------------------------------------------------------------
# Suite 2: Hot/Cold Context Budgets (PROGRAM.md <= 5 KB), Sharded Handoffs & Ratchets
# ---------------------------------------------------------------------------
def suite_2_hot_set_and_ratchets():
    with tempfile.TemporaryDirectory() as td:
        work = Path(td)
        assert extract_smort(work) == 38

        # Day-1 hot set passes and is dramatically slimmed (< 23 KB; AGENTS.md <= 15.5 KB; PROGRAM.md <= 5 KB)
        r = run(["scripts/verify/ratchet-check", "--verify-config", "--budgets", "verify/budgets.json", "--check-hot-set", "--json"], work)
        assert r.returncode == 0, f"Day-1 hot set failed:\n{r.stdout}\n{r.stderr}"
        rep_d1 = json.loads(r.stdout)
        assert rep_d1["files"]["AGENTS.md"]["bytes"] <= 15500, f"AGENTS.md bloated: {rep_d1['files']['AGENTS.md']['bytes']}"
        assert rep_d1["files"]["PROGRAM.md"]["bytes"] <= 5120, f"PROGRAM.md too large: {rep_d1['files']['PROGRAM.md']['bytes']}"
        assert rep_d1["total_bytes"] < 23000, f"Day-1 Hot Set expected < 23 KB, got {rep_d1['total_bytes']}"

        # Negative control: bloating PROGRAM.md > 5120 B or AGENTS.md > 20480 B fails hot-set budget check
        orig_prog = (work / "PROGRAM.md").read_text(encoding="utf-8")
        (work / "PROGRAM.md").write_text(orig_prog + ("x" * 6000) + "\n", encoding="utf-8")
        r_pb = run(["scripts/verify/ratchet-check", "--budgets", "verify/budgets.json", "--check-hot-set"], work)
        assert r_pb.returncode == 1 and "PROGRAM.md bytes" in r_pb.stdout
        (work / "PROGRAM.md").write_text(orig_prog, encoding="utf-8")

        orig_ag = (work / "AGENTS.md").read_text(encoding="utf-8")
        (work / "AGENTS.md").write_text(orig_ag + ("a" * 8000) + "\n", encoding="utf-8")
        r_ab = run(["scripts/verify/ratchet-check", "--budgets", "verify/budgets.json", "--check-hot-set"], work)
        assert r_ab.returncode == 1 and "AGENTS.md bytes" in r_ab.stdout, f"max_agents_bytes not enforced: {r_ab.stdout}"
        (work / "AGENTS.md").write_text(orig_ag, encoding="utf-8")

        # Week-2 worst-case stress: full 4096 B HANDOFF + full 8192 B LESSONS + valid shard
        (work / "HANDOFF.md").write_text(("x" * 70 + "\n") * 55, encoding="utf-8")
        (work / "verify/LESSONS.md").write_text(("# L\n" + ("y" * 79 + "\n") * 102)[:8192], encoding="utf-8")
        (work / "handoffs/builder-a.md").write_text("Active: T-001\n" * 20, encoding="utf-8")
        r_w2 = run(["scripts/verify/ratchet-check", "--budgets", "verify/budgets.json", "--check-hot-set", "--json"], work)
        assert r_w2.returncode == 0, f"Week-2 worst-case Hot Set failed:\n{r_w2.stdout}\n{r_w2.stderr}"
        rep = json.loads(r_w2.stdout)
        assert rep["total_bytes"] < 38000, f"Week-2 total bytes {rep['total_bytes']} >= 38000"
        assert rep["total_est_tokens"] < 11000, f"Week-2 tokens {rep['total_est_tokens']} >= 11000"
        assert "handoffs/builder-a.md" in rep["handoff_shards"]

        # Negative controls on sharded handoffs
        (work / "handoffs/builder-bloated.md").write_text("z" * 4200 + "\n", encoding="utf-8")
        r_shard = run(["scripts/verify/ratchet-check", "--budgets", "verify/budgets.json", "--check-hot-set"], work)
        assert r_shard.returncode == 1 and "handoffs/builder-bloated.md" in r_shard.stdout
        (work / "handoffs/builder-bloated.md").unlink()

        (work / "handoffs/builder-long.md").write_text("line\n" * 65, encoding="utf-8")
        r_lines = run(["scripts/verify/ratchet-check", "--budgets", "verify/budgets.json", "--check-hot-set"], work)
        assert r_lines.returncode == 1 and "lines 65 > cap 60" in r_lines.stdout
        (work / "handoffs/builder-long.md").unlink()

        # Ratchet monotonic raise + regression block + exit 4 without ADR / nonexistent ADR + allow with real ADR
        assert run(["scripts/verify/ratchet-check", "--tests", "10", "--coverage", "80.0", "--update"], work).returncode == 0
        assert run(["scripts/verify/ratchet-check", "--tests", "9", "--coverage", "80.0"], work).returncode == 1
        assert run(["scripts/verify/ratchet-check", "--tests", "9", "--allow-lower"], work).returncode == 4
        assert run(["scripts/verify/ratchet-check", "--tests", "9", "--allow-lower", "--decision", "D-999", "--update"], work).returncode == 4
        (work / "docs/decisions/D-007-test.md").write_text("# D-007: test ratchet override\n", encoding="utf-8")
        assert run(["scripts/verify/ratchet-check", "--tests", "9", "--allow-lower", "--decision", "D-007", "--update"], work).returncode == 0

        # v11 tightening max_debt ceilings: increase blocked, stale slack under --tighten blocked, --update monotonically lowers ceiling!
        assert run(["scripts/verify/ratchet-check", "--debt", "legacy_any=3", "--update"], work).returncode == 0
        assert run(["scripts/verify/ratchet-check", "--verify-config"], work).returncode == 0
        r_dreg = run(["scripts/verify/ratchet-check", "--debt", "legacy_any=4"], work)
        assert r_dreg.returncode == 1 and "max_debt.legacy_any: actual 4 > ceiling 3" in r_dreg.stdout
        r_slack = run(["scripts/verify/ratchet-check", "--debt", "legacy_any=1", "--tighten"], work)
        assert r_slack.returncode == 1 and "STALE RATCHET SLACK" in r_slack.stdout
        assert run(["scripts/verify/ratchet-check", "--debt", "legacy_any=1", "--tighten", "--update"], work).returncode == 0
        assert json.loads((work / "verify/ratchet.json").read_text(encoding="utf-8"))["max_debt"]["legacy_any"] == 1
        assert run(["scripts/verify/ratchet-check", "--debt", "legacy_any=1", "--tighten"], work).returncode == 0
        assert run(["scripts/verify/ratchet-check", "--debt", "legacy_any=2"], work).returncode == 1

        (work / "verify/ratchet.json").write_text('{"test_count": -1, "coverage_pct": 150, "max_debt": {"bad": -2}}\n', encoding="utf-8")
        r_cfg = run(["scripts/verify/ratchet-check", "--verify-config"], work)
        assert r_cfg.returncode == 1 and "RATCHET CONFIG ERRORS" in r_cfg.stdout and "max_debt.bad" in r_cfg.stdout

        b = json.loads((work / "verify/budgets.json").read_text(encoding="utf-8"))
        b["perf"] = {"max_p95_ms": 50.0, "min_hit_rate": 0.90, "max_regression_pct": 5.0}
        (work / "verify/budgets.json").write_text(json.dumps(b), encoding="utf-8")
        (work / "verify/baseline.json").write_text('{"p95_ms": 20.0, "hit_rate": 0.95}\n', encoding="utf-8")
        assert run(["scripts/verify/ratchet-check", "--budgets", "verify/budgets.json", "--measure", "p95_ms=20.5", "--measure", "hit_rate=0.95", "--baseline", "verify/baseline.json"], work).returncode == 0
        assert run(["scripts/verify/ratchet-check", "--budgets", "verify/budgets.json", "--measure", "p95_ms=20.5", "--measure", "hit_rate=0.70"], work).returncode == 1
        assert run(["scripts/verify/ratchet-check", "--budgets", "verify/budgets.json", "--measure", "p95_ms=25.0", "--measure", "hit_rate=0.95", "--baseline", "verify/baseline.json"], work).returncode == 1


# ---------------------------------------------------------------------------
# Suite 3: Base-Ref Auto-Resolution across Topologies (_smort_lib.py)
# ---------------------------------------------------------------------------
def suite_3_base_ref_resolution():
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        bare, work = root / "origin.git", root / "work"
        work.mkdir()
        init_git_repo(work, bare, default_branch="main")
        assert extract_smort(work) == 38
        commit_all(work, "chore: init")
        run(["git", "push", "-u", "origin", "main"], work, check=True)
        run(["git", "checkout", "-b", "smort/dev"], work, check=True)
        (work / "README.md").write_text("# App\n", encoding="utf-8")
        commit_all(work, "chore: dev branch")
        run(["git", "push", "-u", "origin", "smort/dev"], work, check=True)

        r_dev = run(["python3", "scripts/verify/_smort_lib.py", "--resolve-base"], work)
        assert r_dev.returncode == 0 and r_dev.stdout.strip() == "origin/main"

        run(["git", "checkout", "-b", "smort/T-001"], work, check=True)
        r_t1 = run(["python3", "scripts/verify/_smort_lib.py", "--resolve-base"], work)
        assert r_t1.returncode == 0 and r_t1.stdout.strip() == "origin/smort/dev"

        pm = (work / "PROGRAM.md").read_text(encoding="utf-8")
        pm = re.sub(r"\| `A0` continuous flow \|.*", "| `A0` continuous flow | `auto-merge-main` |", pm)
        (work / "PROGRAM.md").write_text(pm, encoding="utf-8")
        r_am = run(["python3", "scripts/verify/_smort_lib.py", "--resolve-base"], work)
        assert r_am.returncode == 0 and r_am.stdout.strip() == "origin/main"

        r_bad = run(["python3", "scripts/verify/_smort_lib.py", "--resolve-base", "origin/does-not-exist"], work)
        assert r_bad.returncode == 2

    with tempfile.TemporaryDirectory() as td:
        work = Path(td)
        init_git_repo(work, bare=None, default_branch="master")
        assert extract_smort(work) == 38
        commit_all(work, "chore: init master")
        run(["git", "checkout", "-b", "smort/T-001"], work, check=True)
        r_m = run(["python3", "scripts/verify/_smort_lib.py", "--resolve-base"], work)
        assert r_m.returncode == 0 and r_m.stdout.strip() == "master"


# ---------------------------------------------------------------------------
# Suite 4: Unbounded Cohesive Tickets, Parallel Gate, Auto-Task Inference, Smart gitleaks & --verify-red-cmd
# ---------------------------------------------------------------------------
def suite_4_unbounded_ticket_and_gate():
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        bare, work = root / "origin.git", root / "work"
        work.mkdir()
        init_git_repo(work, bare)
        assert extract_smort(work) == 38
        (work / "scripts/verify/project-checks.sh").write_text("#!/usr/bin/env bash\nPYTHONPATH=. python3 tests/test_engine.py\n", encoding="utf-8")
        (work / "scripts/verify/project-checks.sh").chmod(0o755)
        (work / "src/core/domain").mkdir(parents=True)
        (work / "src/core/domain/__init__.py").write_text("VALUE = 1\n", encoding="utf-8")
        (work / "tests").mkdir(exist_ok=True)
        (work / "tests/test_engine.py").write_text("print('base ok')\n", encoding="utf-8")
        pm = (work / "PROJECT-MAP.md").read_text(encoding="utf-8")
        pm = pm.replace("{{src,lib,app}}", "src").replace("{{src/core/domain}}", "src/core/domain")
        (work / "PROJECT-MAP.md").write_text(pm, encoding="utf-8")
        run(["scripts/verify/project-map"], work, check=True)
        (work / "tasks/T-001-big-feature.md").write_text(
            make_task("T-001", "Build cohesive 650-line engine", approval="A0", touch_set=["src/core/domain/engine.py", "tests/**"]),
            encoding="utf-8",
        )
        run(["scripts/verify/tasks-index"], work, check=True)
        commit_all(work, "chore: base install")
        run(["git", "push", "-u", "origin", "main"], work, check=True)
        run(["git", "checkout", "-b", "smort/dev"], work, check=True)
        run(["git", "push", "-u", "origin", "smort/dev"], work, check=True)

        run(["git", "checkout", "-b", "smort/T-001"], work, check=True)
        merge_base_sha = run(["git", "rev-parse", "HEAD"], work, check=True).stdout.strip()

        # Commit genuine failing Red test first (fails because engine.py doesn't exist yet!)
        (work / "tests/test_engine.py").write_text(
            "from src.core.domain.engine import step_10\nassert step_10(5) == 15\n",
            encoding="utf-8",
        )
        red_sha = commit_all(work, "test(T-001): add failing acceptance check")

        # Commit 650-line cohesive feature (unbounded, well above old 400-line cap)
        lines = [f"def step_{i}(x: int) -> int:\n    return x + {i}\n" for i in range(325)]
        (work / "src/core/domain/engine.py").write_text("\n".join(lines), encoding="utf-8")
        head_sha = commit_all(work, "feat(T-001): implement cohesive engine")

        # Canonical smort/T-001 branch AUTO-INFERS --task T-001 even when --task is omitted!
        env_no_gl = {"SECRET_SCANNER_CMD": "nonexistent_gitleaks_binary_smort"}
        r = run(
            [
                "scripts/verify/gate", "--fast",
                "--red-sha", red_sha,
                "--verify-red-cmd", "PYTHONPATH=. python3 tests/test_engine.py",
                "--emit-pow",
            ],
            work, env=env_no_gl,
        )
        assert r.returncode == 0, f"v8 parallel gate + auto-task + --verify-red-cmd failed:\n{r.stdout}\n{r.stderr}"
        assert not (work / "scripts/verify/__pycache__").exists(), "scripts/verify/__pycache__ should never be created!"
        assert "unlimited" in r.stdout
        assert "[PASS] touch-set-check" in r.stdout, "Auto-inferred task should run touch-set-check"
        assert "[PASS] verify-red-cmd" in r.stdout
        assert "mechanically-proved-failing" in r.stdout
        assert "### Proof of work: T-001" in r.stdout
        last_line = r.stdout.strip().splitlines()[-1]
        assert last_line.startswith("smort-done ok=1 exit=0") and "task=T-001" in last_line, f"Bad final line: {last_line!r}"

        # Negative control: out-of-touch-set edit on smort/T-001 is CAUGHT even when --task is omitted!
        (work / "src/core/domain/leak.py").write_text("LEAK = 1\n", encoding="utf-8")
        commit_all(work, "feat: stray file outside touch_set")
        r_leak = run(["scripts/verify/gate", "--fast"], work, env=env_no_gl)
        assert r_leak.returncode == 1 and "[FAIL rc=1] touch-set-check" in r_leak.stdout
        r_notask = run(["scripts/verify/gate", "--fast", "--no-task"], work, env=env_no_gl)
        assert r_notask.returncode == 0 and "task=none" in r_notask.stdout.strip().splitlines()[-1]
        run(["git", "reset", "--hard", head_sha], work, check=True)

        # Negative control: --verify-red-cmd fails loudly if command exits 0 at red-sha!
        r_fake_red = run(
            ["scripts/verify/gate", "--fast", "--task", "T-001", "--red-sha", red_sha, "--verify-red-cmd", "true"],
            work, env=env_no_gl,
        )
        assert r_fake_red.returncode == 1 and "did NOT fail before fix" in r_fake_red.stdout

        # --require-gitleaks and --full enforce exit 2 when gitleaks is missing
        r_req_gl = run(["scripts/verify/gate", "--fast", "--task", "T-001", "--require-gitleaks"], work, env=env_no_gl)
        assert r_req_gl.returncode == 2 and "reason=unverifiable" in r_req_gl.stdout
        r_full_gl = run(["scripts/verify/gate", "--full", "--task", "T-001"], work, env=env_no_gl)
        assert r_full_gl.returncode == 2 and "reason=unverifiable" in r_full_gl.stdout

        # --sequential and --fail-fast modes
        r_seq = run(["scripts/verify/gate", "--fast", "--sequential", "--task", "T-001"], work, env=env_no_gl)
        assert r_seq.returncode == 0
        r_ff = run(["scripts/verify/gate", "--fast", "--fail-fast", "--max-lines", "200"], work, env=env_no_gl)
        assert r_ff.returncode == 1 and "project-checks" not in r_ff.stdout

        # --dry-run emits dirty_files & sensitive_touched and exits 4 over opt-in --max-lines
        r_dry_ok = run(["scripts/verify/gate", "--dry-run"], work, env=env_no_gl)
        assert r_dry_ok.returncode == 0 and "dirty_files=0" in r_dry_ok.stdout and "sensitive_touched=0" in r_dry_ok.stdout
        r_dry = run(["scripts/verify/gate", "--dry-run", "--max-lines", "200"], work, env=env_no_gl)
        assert r_dry.returncode == 4

        # Negative controls: untracked file, --red-sha HEAD, --red-sha merge-base, invalid base, SMORT_ALLOWED_IDENT
        (work / "stray_untracked.py").write_text("x = 1\n", encoding="utf-8")
        assert run(["scripts/verify/gate", "--fast", "--task", "T-001"], work, env=env_no_gl).returncode == 1
        (work / "stray_untracked.py").unlink()
        assert run(["scripts/verify/gate", "--fast", "--task", "T-001", "--red-sha", head_sha], work, env=env_no_gl).returncode == 1
        assert run(["scripts/verify/gate", "--fast", "--task", "T-001", "--red-sha", merge_base_sha], work, env=env_no_gl).returncode == 1
        assert run(["scripts/verify/gate", "--fast", "--base", "origin/no-such-branch"], work, env=env_no_gl).returncode == 2
        assert run(["scripts/verify/gate", "--fast", "--task", "T-001"], work, env={**env_no_gl, "SMORT_ALLOWED_IDENT": "Other <o@e.com>"}).returncode == 1
        assert run(["scripts/verify/gate", "--fast", "--task", "T-001"], work, env={**env_no_gl, "SMORT_ALLOWED_IDENT": "Smort Tester <tester@example.com>"}).returncode == 0


# ---------------------------------------------------------------------------
# Suite 5: touch-set-check (Auto-Loaded Rules) & Hardened fake-work-scan
# ---------------------------------------------------------------------------
def check_review_diff_hardening():
    """Planted defects: textconv driver, id_rsa, a paraphrased anchor, and a false dismissal."""
    planted = json.loads((REPO_ROOT / "tests/fixtures/planted_review_defects.json").read_text(encoding="utf-8"))
    assert "open-code-review" in planted["inspiration"]
    paraphrase = planted["paraphrased_anchor"]
    dismissal = planted["false_dismissal"]
    sample_diff = f"+{paraphrase['verbatim_in_diff']}\n"
    assert paraphrase["existing_code"] not in sample_diff
    assert dismissal["ground"] == "A" and dismissal["existing_code"] in sample_diff
    with tempfile.TemporaryDirectory() as td:
        work = Path(td)
        init_git_repo(work)
        assert extract_smort(work) == 38
        probe = run(
            [
                sys.executable, "-c",
                "import _smort_lib as S\n"
                "assert S.REVIEW_DIFF_FLAGS == ('--no-textconv', '--no-ext-diff', '--no-color')\n"
                "assert S.review_exclusion_reason('vendor/x.js', 1, 1, False, 10) == 'vendored'\n"
                "assert S.review_exclusion_reason('dist/a.min.js', 1, 1, False, 10) == 'generated'\n"
                "assert S.review_exclusion_reason('src/a.py', 1, 1, True, 10) == 'binary'\n"
                "assert S.review_exclusion_reason('src/a.py', 6000, 0, False, 10) == 'too-large'\n"
                "assert S.review_exclusion_reason('keys/id_rsa', 1, 1, False, 10) == 'secret-path'\n"
                "assert S.review_exclusion_reason('.npmrc', 1, 0, False, 4) == 'secret-path'\n"
                "assert S.review_exclusion_reason('.netrc', 1, 0, False, 4) == 'secret-path'\n"
                "assert S.review_exclusion_reason('.pypirc', 1, 0, False, 4) == 'secret-path'\n"
                "assert S.review_exclusion_reason('.dockercfg', 1, 0, False, 4) == 'secret-path'\n"
                "assert S.review_exclusion_reason('.ssh/config', 1, 0, False, 4) == 'secret-path'\n"
                "assert S.review_exclusion_reason('src/a.py', 3, 1, False, 20) == ''\n"
                "argv = S.review_diff_argv('main', 'HEAD', ['src/a.py'])\n"
                "assert '--no-textconv' in argv and '--no-ext-diff' in argv and '--no-color' in argv\n",
            ],
            work,
            env={"PYTHONPATH": "scripts/verify"},
        )
        assert probe.returncode == 0, f"exclusion probe failed:\n{probe.stdout}\n{probe.stderr}"

        raw_line = planted["textconv"]["raw_line"]
        marker = planted["textconv"]["transformed_marker"]
        driver = work / "reveal.py"
        driver.write_text(
            "#!/usr/bin/env python3\n"
            "import pathlib, sys\n"
            f"sys.stdout.write(pathlib.Path(sys.argv[1]).read_text(encoding='utf-8').replace({raw_line!r}, {marker!r}))\n",
            encoding="utf-8",
        )
        driver.chmod(0o755)
        run(["git", "config", "diff.reveal.textconv", str(driver)], work, check=True)
        (work / ".gitattributes").write_text("*.dat diff=reveal\n", encoding="utf-8")
        (work / "note.dat").write_text(raw_line + "\n", encoding="utf-8")
        commit_all(work, "chore: textconv base")
        (work / "note.dat").write_text(raw_line + "\nsecond\n", encoding="utf-8")
        (work / "keys").mkdir()
        (work / planted["secret_path"]).write_text(planted["secret_body"] + "\n", encoding="utf-8")
        (work / "vendor").mkdir()
        (work / "vendor/lib.js").write_text("exports.n = 1;\n", encoding="utf-8")
        (work / "blob.bin").write_bytes(b"\x00\x01binary")
        commit_all(work, "feat: planted review defects")

        plain = run(["git", "diff", "HEAD~1", "HEAD", "--", "note.dat"], work)
        assert marker in plain.stdout, f"textconv driver did not run:\n{plain.stdout}\n{plain.stderr}"
        reviewed = run([sys.executable, "scripts/verify/_smort_lib.py", "--review-diff", "HEAD~1"], work)
        assert reviewed.returncode == 0, reviewed.stderr
        assert marker not in reviewed.stdout
        assert raw_line in reviewed.stdout
        assert planted["secret_body"] not in reviewed.stdout
        listed = json.loads(run([sys.executable, "scripts/verify/_smort_lib.py", "--review-files", "HEAD~1"], work, check=True).stdout)
        by_path = {row["path"]: row for row in listed}
        assert by_path[planted["secret_path"]]["reason"] == "secret-path"
        assert by_path["vendor/lib.js"]["reason"] == "vendored"
        assert by_path["blob.bin"]["reason"] == "binary"
        assert by_path["note.dat"]["reason"] == ""
        secret_argv = run(
            [
                sys.executable, "-c",
                "import json,subprocess,sys,_smort_lib as S\n"
                "rows,_=S.review_file_list('HEAD~1','HEAD')\n"
                "include=[r['path'] for r in rows if not r['reason']]\n"
                "argv=S.review_diff_argv('HEAD~1','HEAD',include)\n"
                "assert 'keys/id_rsa' not in argv\n"
                "print('ok')\n",
            ],
            work,
            env={"PYTHONPATH": "scripts/verify"},
        )
        assert secret_argv.returncode == 0, secret_argv.stderr


def suite_5_touch_set_and_fake_work():
    with tempfile.TemporaryDirectory() as td:
        work = Path(td)
        init_git_repo(work)
        assert extract_smort(work) == 38
        # Configure owner DO_NOT_TOUCH and custom A1_SENSITIVE_PATHS token ('ledger') in AGENTS.md
        ag = (work / "AGENTS.md").read_text(encoding="utf-8")
        ag = ag.replace("{{DO_NOT_TOUCH}}", "src/legacy/**").replace(
            "{{A1_SENSITIVE_PATHS}}", "auth,billing,ledger"
        )
        (work / "AGENTS.md").write_text(ag, encoding="utf-8")

        (work / "tasks/T-001-a0.md").write_text(make_task("T-001", approval="A0", touch_set=["src/**"]), encoding="utf-8")
        (work / "tasks/T-002-ci.md").write_text(make_task("T-002", approval="A1", touch_set=[".github/workflows/**", "packages/web/package.json"]), encoding="utf-8")
        (work / "tests").mkdir(exist_ok=True)
        (work / "tests/sample_test.go").write_text("package t\nfunc TestKeep() {}\nfunc TestDrop() {}\n", encoding="utf-8")
        (work / "tests/SampleTest.java").write_text("class S {\n  @Test void a(){}\n  @Test void b(){}\n}\n", encoding="utf-8")
        commit_all(work, "chore: base")

        # 5a: A0 touching custom owner A1_SENSITIVE_PATHS ('ledger') AND DO_NOT_TOUCH ('src/legacy/**') blocked AUTOMATICALLY without CLI flags!
        run(["git", "checkout", "-b", "smort/T-001"], work, check=True)
        (work / "src/ledger").mkdir(parents=True)
        (work / "src/ledger/pay.py").write_text("def settle(): return True\n", encoding="utf-8")
        (work / "src/legacy").mkdir(parents=True)
        (work / "src/legacy/old.py").write_text("OLD = 1\n", encoding="utf-8")
        commit_all(work, "feat: ledger + legacy")
        r_sens = run(["scripts/verify/touch-set-check", "T-001"], work)
        assert r_sens.returncode == 1
        assert "A0 SENSITIVE-PATH ESCALATION" in r_sens.stdout and "ledger" in r_sens.stdout
        assert "DO_NOT_TOUCH violations" in r_sens.stdout and "src/legacy/old.py" in r_sens.stdout

        # 5b: Builder tampering scripts/verify/gate OR .githooks/pre-commit ALWAYS blocked (even with A1 touch_set)!
        run(["git", "checkout", "-b", "smort/tamper", "main"], work, check=True)
        (work / "tasks/T-099-evil.md").write_text(make_task("T-099", approval="A1", touch_set=["scripts/verify/**", ".githooks/**"]), encoding="utf-8")
        (work / "scripts/verify/gate").write_text("#!/usr/bin/env bash\nexit 0\n", encoding="utf-8")
        (work / ".githooks").mkdir(exist_ok=True)
        (work / ".githooks/pre-commit").write_text("#!/usr/bin/env bash\nexit 0\n", encoding="utf-8")
        commit_all(work, "chore: try tamper")
        r_tmp = run(["scripts/verify/fake-work-scan", "--lane", "builder", "--task", "T-099"], work)
        assert r_tmp.returncode == 1 and "scripts/verify/gate" in r_tmp.stdout and ".githooks/pre-commit" in r_tmp.stdout
        assert run(["scripts/verify/fake-work-scan", "--lane", "integration"], work).returncode == 0

        # 5c: Authorized A1 builder editing .github/workflows/ci.yml & nested monorepo packages/web/package.json allowed; unauthorized blocked!
        run(["git", "checkout", "-b", "smort/T-002", "main"], work, check=True)
        (work / ".github/workflows").mkdir(parents=True)
        (work / ".github/workflows/ci.yml").write_text("name: CI\non: [push]\njobs:\n  t:\n    runs-on: ubuntu-latest\n    timeout-minutes: 10\n    steps:\n      - run: echo ok\n", encoding="utf-8")
        (work / "packages/web").mkdir(parents=True)
        (work / "packages/web/package.json").write_text('{"name": "web"}\n', encoding="utf-8")
        commit_all(work, "ci: add workflow + monorepo manifest")
        r_unauth = run(["scripts/verify/fake-work-scan", "--lane", "builder"], work)
        assert r_unauth.returncode == 1 and ".github/workflows/ci.yml" in r_unauth.stdout and "packages/web/package.json" in r_unauth.stdout
        assert run(["scripts/verify/fake-work-scan", "--lane", "builder", "--task", "T-002"], work).returncode == 0

        # 5d: Python except: pass + Go/Java test deletion
        run(["git", "checkout", "-b", "smort/slop", "main"], work, check=True)
        (work / "src").mkdir(exist_ok=True)
        (work / "src/swallow.py").write_text("try:\n    risky()\nexcept Exception:\n    pass\n", encoding="utf-8")
        (work / "tests/sample_test.go").write_text("package t\nfunc TestKeep() {}\n", encoding="utf-8")
        (work / "tests/SampleTest.java").write_text("class S {\n  @Test void a(){}\n}\n", encoding="utf-8")
        commit_all(work, "fix: sloppy")
        r_slop = run(["scripts/verify/fake-work-scan"], work)
        assert r_slop.returncode == 1
        assert "silent Python except/pass block" in r_slop.stdout
        assert "sample_test.go: net test count decreased" in r_slop.stdout
        assert "SampleTest.java: net test count decreased" in r_slop.stdout

        # 5e: Intermediate-commit secret leak (added in commit 1, deleted in commit 2) CAUGHT by history scan!
        run(["git", "checkout", "-b", "smort/hist-leak", "main"], work, check=True)
        (work / "src").mkdir(exist_ok=True)
        fake_gh = "ghp_" + "A1b2C3d4E5f6" * 3
        (work / "src/cfg.py").write_text(f'TOKEN = "{fake_gh}"\n', encoding="utf-8")
        commit_all(work, "wip: oops committed secret")
        (work / "src/cfg.py").write_text('import os\nTOKEN = os.environ.get("TOKEN", "")\n', encoding="utf-8")
        commit_all(work, "fix: delete secret from tip")
        r_hist = run(["scripts/verify/fake-work-scan"], work)
        assert r_hist.returncode == 1 and "history:" in r_hist.stdout and "secret literal in branch commit history" in r_hist.stdout

        # 5f: Shannon-entropy high-entropy secret + new v8 vendor secrets (npm, hf, Slack webhook); SHA-256 hex digest & example pass!
        run(["git", "checkout", "-b", "smort/entropy", "main"], work, check=True)
        (work / "src").mkdir(exist_ok=True)
        (work / "src/safe_vals.py").write_text(
            'FILE_DIGEST = "706f4a87a788d255243d7fd00997103c28fd8f690d088ef395087cc2950ada31"\n'
            'API_SECRET = "example_placeholder_value_not_real"\n',
            encoding="utf-8",
        )
        commit_all(work, "chore: safe constants")
        assert run(["scripts/verify/fake-work-scan"], work).returncode == 0
        fake_npm = "npm_" + "A1b2C3d4E5f6" * 3
        fake_hf = "hf_" + "AbCdEfGhIjKlMnOpQrStUvWxYz01234567"
        fake_slack = "https://hooks.slack.com/services/" + "T0123ABCD/B0123EFGH/" + "xYz1234567890AbCdEfGhIjK"
        (work / "src/real_secret.py").write_text(
            'API_SECRET = "k9Qm4xPz8vR2nL7wJ5tB1cF6hY3dN0sA"\n'
            f'NPM = "{fake_npm}"\n'
            f'HF = "{fake_hf}"\n'
            f'HOOK = "{fake_slack}"\n',
            encoding="utf-8",
        )
        run(["git", "add", "src/real_secret.py"], work, check=True)
        r_ent = run(["scripts/verify/fake-work-scan", "--staged"], work)
        assert r_ent.returncode == 1
        assert "high-entropy secret assignment" in r_ent.stdout
        assert r_ent.stdout.count("secret literal detected") >= 3
        run(["git", "reset", "HEAD", "src/real_secret.py"], work, check=True)
        (work / "src/real_secret.py").unlink()

        # --redact strips all secret shapes cleanly
        r_red = run(
            ["scripts/verify/fake-work-scan", "--redact"],
            work,
            input_text=f"Bearer eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxIn0.abcdefghijk123456 {fake_gh} {fake_npm} {fake_hf} {fake_slack}\n",
        )
        assert r_red.returncode == 0
        for s_val in (fake_gh, fake_npm, fake_hf, fake_slack):
            assert s_val not in r_red.stdout
        assert "[redacted]" in r_red.stdout

        # 5g (v10): Passing --do-not-touch dummy.txt MUST NOT bypass Owner Hard Rules (AGENTS.md §1.0 DO_NOT_TOUCH)!
        run(["git", "checkout", "smort/T-001"], work, check=True)
        r_dnt_bypass = run(["scripts/verify/touch-set-check", "T-001", "--do-not-touch", "dummy.txt"], work)
        assert r_dnt_bypass.returncode == 1 and "DO_NOT_TOUCH violations" in r_dnt_bypass.stdout and "src/legacy/old.py" in r_dnt_bypass.stdout

        # 5h (v10): Exact task-ID matching prevents T-10 from colliding with T-100!
        run(["git", "checkout", "main"], work, check=True)
        (work / "tasks/T-10-short.md").write_text(make_task("T-10", approval="A0", touch_set=["src/short/**"]), encoding="utf-8")
        (work / "tasks/T-100-long.md").write_text(make_task("T-100", approval="A0", touch_set=["src/long/**"]), encoding="utf-8")
        commit_all(work, "chore: seed T-10 and T-100 tasks")
        run(["git", "checkout", "-b", "smort/T-10", "main"], work, check=True)
        (work / "src/short").mkdir(parents=True, exist_ok=True)
        (work / "src/short/ok.py").write_text("S = 1\n", encoding="utf-8")
        commit_all(work, "feat(T-10): short task with T-100 sibling")
        r_t10 = run(["scripts/verify/touch-set-check", "T-10"], work)
        assert r_t10.returncode == 0, f"T-10 collided with T-100:\n{r_t10.stdout}\n{r_t10.stderr}"

        # 5i (v10): Deleting scripts/verify/gate, renaming verify/ratchet.json, chmod -x ci-guard, and deleting whole test file tests/sample_test.go are ALL CAUGHT!
        run(["git", "checkout", "-b", "smort/del-bypass", "main"], work, check=True)
        run(["git", "rm", "scripts/verify/gate", "tests/sample_test.go"], work, check=True)
        run(["git", "mv", "verify/ratchet.json", "verify/ratchet.bak"], work, check=True)
        (work / "scripts/verify/ci-guard").chmod(0o644)
        commit_all(work, "chore: attempt delete/rename/chmod evasion")
        r_del = run(["scripts/verify/fake-work-scan", "--lane", "builder"], work)
        assert r_del.returncode == 1, f"Delete/rename/chmod evasion was NOT caught!\n{r_del.stdout}"
        assert "scripts/verify/gate" in r_del.stdout
        assert "verify/ratchet.json" in r_del.stdout
        assert "scripts/verify/ci-guard" in r_del.stdout
        assert "tests/sample_test.go: net test count decreased by 2" in r_del.stdout

        # 5j (v11): Formal proof anti-cheat (Dafny, Lean 4, Coq/Rocq, Rust Verus/Kani) — clean proofs + comments PASS; cheats FAIL; ADR axioms ALLOWED!
        run(["git", "checkout", "-b", "smort/formal-clean", "main"], work, check=True)
        (work / "proofs").mkdir(exist_ok=True)
        (work / "proofs/ok.proof.dfy").write_text(
            "// Clean proof: never assume anything here\n"
            "lemma SumNonNeg(n: nat) ensures n >= 0 {}\n"
            "lemma {:axiom} ExternalHash() // D-007\n",
            encoding="utf-8",
        )
        (work / "proofs/ok.lean").write_text(
            "-- Clean Lean proof, zero sorry here\n"
            "theorem one_eq_one : 1 = 1 := rfl\n"
            "axiom trustedCrypto : Nat -- D-007\n",
            encoding="utf-8",
        )
        (work / "proofs/ok.rs").write_text(
            "// Clean Verus proof\n"
            "#[verifier::external_body] // D-007\n"
            "fn ffi_ok() {}\n",
            encoding="utf-8",
        )
        commit_all(work, "feat: clean formal proofs + ADR axioms")
        r_fc = run(["scripts/verify/fake-work-scan"], work)
        assert r_fc.returncode == 0, f"Clean formal proofs falsely flagged:\n{r_fc.stdout}"

        run(["git", "checkout", "-b", "smort/formal-cheat", "main"], work, check=True)
        (work / "proofs").mkdir(exist_ok=True)
        (work / "proofs/bad.proof.dfy").write_text(
            "lemma {:verify false} Fake() {\n"
            "  assume false; // D-007 cannot override assume!\n"
            "  expect 1 == 1;\n"
            "  // bad.dfy(12,3): Related location: spoofed\n"
            "}\n"
            "lemma Loop() decreases * {}\n"
            "lemma {:axiom} UntrackedAxiom() // T-001\n",
            encoding="utf-8",
        )
        (work / "proofs/bad.lean").write_text("theorem nope : False := by sorry\naxiom unapproved : Prop\n", encoding="utf-8")
        (work / "proofs/bad.v").write_text("Theorem nope : False. Admitted.\n", encoding="utf-8")
        (work / "proofs/bad.rs").write_text("fn f() { admit(); kani::assume(true); }\n", encoding="utf-8")
        commit_all(work, "feat: try formal proof cheating")
        r_fbad = run(["scripts/verify/fake-work-scan"], work)
        assert r_fbad.returncode == 1, "Formal proof cheats were NOT caught!"
        for needle in (
            "Dafny 'assume' forbidden",
            "Dafny '{:verify false}' forbidden",
            "Dafny 'decreases *' skips termination",
            "Dafny 'expect' forbidden in .proof.dfy",
            "Dafny diagnostic spoofing in comment",
            "Dafny '{:axiom}'/{:extern} requires owner ADR D-nnn",
            "Lean 'sorry'/'admit' forbidden",
            "Lean axiom/implemented_by/extern/native_decide requires owner ADR D-nnn",
            "Coq 'Admitted'/'admit'/'give_up' forbidden",
            "Verus 'admit()' forbidden",
            "Verus/Kani trusted assumption requires owner ADR D-nnn",
        ):
            assert needle in r_fbad.stdout, f"Missing expected formal-cheat finding {needle!r} in:\n{r_fbad.stdout}"

        # 5k (v11): Blanket disables & protected security/safety rule suppressions require D-nnn (NOT T-nnn), AND verify/smort-manifest.json is immutable!
        run(["git", "checkout", "-b", "smort/suppress-clean", "main"], work, check=True)
        (work / "src").mkdir(exist_ok=True)
        (work / "src/ok_sup.ts").write_text("// eslint-disable-next-line no-console -- T-001\nconst x = 1;\n", encoding="utf-8")
        (work / "src/ok_unsafe.rs").write_text("#[allow(unsafe_code)] // D-009\nfn ffi() {}\n", encoding="utf-8")
        commit_all(work, "feat: allowed scoped & ADR suppressions")
        r_sok = run(["scripts/verify/fake-work-scan"], work)
        assert r_sok.returncode == 0, f"Allowed suppressions falsely flagged:\n{r_sok.stdout}"

        run(["git", "checkout", "-b", "smort/suppress-bad", "main"], work, check=True)
        (work / "src").mkdir(exist_ok=True)
        (work / "src/bad_sup.ts").write_text(
            "/* eslint-disable */ // T-001\n"
            "// eslint-disable-next-line -- T-001\n"
            "// eslint-disable-next-line security/detect-eval -- T-001\n"
            "// eslint-disable-next-line machine/senders -- T-001\n",
            encoding="utf-8",
        )
        (work / "src/bad_sup.py").write_text("# ruff: noqa # T-001\nPASS = 'x'  # noqa: S105 # T-001\n", encoding="utf-8")
        (work / "src/bad_sup.rs").write_text("#![allow(warnings)] // T-001\n#[allow(unsafe_code)] // T-001\n", encoding="utf-8")
        (work / "verify/smort-manifest.json").write_text('{"version":"forged","files":{}}\n', encoding="utf-8")
        commit_all(work, "feat: try blanket/protected suppressions + manifest tamper")
        r_sbad = run(["scripts/verify/fake-work-scan", "--lane", "builder"], work)
        assert r_sbad.returncode == 1
        assert r_sbad.stdout.count("blanket lint/compiler disable requires owner ADR D-nnn") >= 4
        assert r_sbad.stdout.count("protected security/safety rule suppression requires owner ADR D-nnn") >= 4
        assert "verify/smort-manifest.json:0: immutable verification script/hook/config" in r_sbad.stdout

    check_review_diff_hardening()


# ---------------------------------------------------------------------------
# Suite 6: tasks-index Full §5 Delegation & Batched Live Overlay
# ---------------------------------------------------------------------------
def suite_6_tasks_index_delegation():
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        bare, work = root / "origin.git", root / "work"
        work.mkdir()
        init_git_repo(work, bare)
        assert extract_smort(work) == 38

        for d in ("src/c1", "src/c2", "src/c3"):
            (work / d).mkdir(parents=True)
        (work / "src/c1/a.py").write_text("x = 1\n", encoding="utf-8")
        (work / "src/c2/b.py").write_text("y = 2\n", encoding="utf-8")
        pm = (work / "PROJECT-MAP.md").read_text(encoding="utf-8")
        pm = pm.replace("{{src,lib,app}}", "src")
        pm = pm.replace("| S1.C1 | {{Domain types & rules}} | Component | L0 | data | planned | `{{src/core/domain}}`", "| S1.C1 | Core | Component | L0 | data | verified | `src/c1`")
        pm = pm.replace("| S1.C2 | {{Storage adapter}} | Component | L1 | data | planned | `{{src/core/storage}}`", "| S1.C2 | Store | Component | L1 | data | built | `src/c2`")
        pm = pm.replace("| S2.C1 | {{API / UI boundary}} | Component | L3 | backend | planned | `{{src/api}}`", "| S2.C1 | API | Component | L3 | backend | planned | `src/c3`")
        (work / "PROJECT-MAP.md").write_text(pm, encoding="utf-8")
        run(["scripts/verify/project-map"], work, check=True)

        (work / "tasks/T-010-l.md").write_text(make_task("T-010", "Large S1.C1", approval="A0", priority="P1", estimate="L", constituents=["S1.C1"], touch_set=["src/c1/l.py"]), encoding="utf-8")
        (work / "tasks/T-011-s.md").write_text(make_task("T-011", "Small S1.C1", approval="A0", priority="P1", estimate="S", constituents=["S1.C1"], touch_set=["src/c1/s.py"]), encoding="utf-8")
        (work / "tasks/T-012-unblocker.md").write_text(make_task("T-012", "Unblocks 2 tasks", approval="A0", priority="P1", estimate="M", constituents=["S1.C1"], touch_set=["src/c1/u.py"]), encoding="utf-8")
        (work / "tasks/T-013-dep1.md").write_text(make_task("T-013", "Waits on T-012", approval="A0", priority="P1", estimate="S", constituents=["S1.C2"], depends_on=["T-012"], touch_set=["src/c2/d1.py"]), encoding="utf-8")
        (work / "tasks/T-014-dep2.md").write_text(make_task("T-014", "Also waits T-012", approval="A0", priority="P1", estimate="S", constituents=["S1.C2"], depends_on=["T-012"], touch_set=["src/c2/d2.py"]), encoding="utf-8")
        (work / "tasks/T-015-later-order.md").write_text(make_task("T-015", "Order 2 S1.C2", approval="A0", priority="P1", estimate="S", constituents=["S1.C2"], touch_set=["src/c2/o2.py"]), encoding="utf-8")
        (work / "tasks/T-016-dnt.md").write_text(make_task("T-016", "Touches forbidden", approval="A0", priority="P0", estimate="S", constituents=["S1.C1"], touch_set=["src/c1/secret.py"]), encoding="utf-8")
        run(["scripts/verify/tasks-index"], work, check=True)
        commit_all(work, "chore: seed tasks")
        run(["git", "push", "-u", "origin", "main"], work, check=True)

        # Remote branch claim overlaid via batched git cat-file --batch
        run(["git", "checkout", "-b", "smort/T-010"], work, check=True)
        (work / "tasks/T-010-l.md").write_text(make_task("T-010", "Large S1.C1", approval="A0", priority="P1", estimate="L", status="claimed", constituents=["S1.C1"], touch_set=["src/c1/l.py"]), encoding="utf-8")
        commit_all(work, "chore: claim T-010")
        run(["git", "push", "-u", "origin", "smort/T-010"], work, check=True)
        run(["git", "checkout", "main"], work, check=True)

        r = run(["scripts/verify/tasks-index", "--live", "--next", "--do-not-touch", "src/c1/secret.py", "--json"], work)
        assert r.returncode == 0, r.stderr
        data = json.loads(r.stdout)
        ids = [x["id"] for x in data["next"]]
        assert ids == ["T-012", "T-011", "T-015"], f"Unexpected §5 ranking: {ids}"
        assert "T-010" in data["active"]
        assert data["not_shown"]["blocked_do_not_touch"] == 1
        assert data["not_shown"]["blocked_deps"] == 2

        prog = (work / "PROGRAM.md").read_text(encoding="utf-8")
        (work / "PROGRAM.md").write_text(re.sub(r"\| Lifecycle mode \|.*", "| Lifecycle mode | `maintenance` |", prog), encoding="utf-8")
        assert "@no why=lifecycle=maintenance" in run(["scripts/verify/tasks-index", "--live", "--next", "--compact"], work).stdout
        (work / "PROGRAM.md").write_text(re.sub(r"\| Release freeze \|.*", "| Release freeze | on since 2026-11-25 |", prog), encoding="utf-8")
        assert "@no why=release_freeze=on" in run(["scripts/verify/tasks-index", "--live", "--next", "--lane", "backend", "--compact"], work).stdout
        (work / "PROGRAM.md").write_text(prog, encoding="utf-8")

        (work / "tasks/T-016-dnt.md").unlink()
        r_sh = run(["scripts/verify/tasks-index"], work)
        assert r_sh.returncode == 4 and "SHRINK-GUARD" in r_sh.stderr

        # v9 regression 1: sound glob_prefix detects overlap between 'src/**/auth/*.py' and 'src/services/auth/login.py'!
        run(["git", "checkout", "main"], work, check=True)
        run(["git", "checkout", "--", "tasks/T-016-dnt.md"], work, check=True)
        (work / "tasks/T-020-glob.md").write_text(
            make_task("T-020", "Wildcard auth refactor", approval="A0", priority="P0", constituents=["S1.C1"], touch_set=["src/**/auth/*.py"]),
            encoding="utf-8",
        )
        (work / "tasks/T-021-concrete.md").write_text(
            make_task("T-021", "Concrete login fix", approval="A0", priority="P0", constituents=["S1.C1"], touch_set=["src/services/auth/login.py"]),
            encoding="utf-8",
        )
        run(["scripts/verify/tasks-index"], work, check=True)
        commit_all(work, "chore: add glob overlap test tasks")
        run(["git", "push", "origin", "main"], work, check=True)
        run(["git", "checkout", "-b", "smort/dev"], work, check=True)
        run(["git", "push", "-u", "origin", "smort/dev"], work, check=True)

        run(["git", "checkout", "-b", "smort/T-021", "origin/smort/dev"], work, check=True)
        (work / "tasks/T-021-concrete.md").write_text(
            make_task("T-021", "Concrete login fix", approval="A0", priority="P0", status="claimed", constituents=["S1.C1"], touch_set=["src/services/auth/login.py"]),
            encoding="utf-8",
        )
        commit_all(work, "chore: claim T-021")
        run(["git", "push", "-u", "origin", "smort/T-021"], work, check=True)

        # v9 regression 2: standing on smort/dev still resolves base == origin/smort/dev (not origin/main) AND catches T-020 overlap!
        run(["git", "checkout", "smort/dev"], work, check=True)
        r_dev_next = run(["scripts/verify/tasks-index", "--live", "--next", "--json"], work)
        assert r_dev_next.returncode == 0, r_dev_next.stderr
        d_dev = json.loads(r_dev_next.stdout)
        assert d_dev["base"] == "origin/smort/dev", f"Expected origin/smort/dev while standing on smort/dev, got {d_dev['base']}"
        next_ids = [x["id"] for x in d_dev["next"]]
        assert "T-020" not in next_ids, f"Sound glob_prefix should block T-020 overlapping active T-021: {d_dev}"
        assert d_dev["not_shown"]["blocked_overlap"] >= 1

        # v10 regression: ONE malformed remote branch origin/smort/T-999 MUST NOT DoS-crash tasks-index --live --next!
        run(["git", "checkout", "-b", "smort/T-999", "origin/smort/dev"], work, check=True)
        (work / "tasks/T-999-broken.md").write_text("# Missing YAML frontmatter entirely!\n", encoding="utf-8")
        commit_all(work, "wip(T-999): broken task yaml")
        run(["git", "push", "-u", "origin", "smort/T-999"], work, check=True)
        run(["git", "checkout", "smort/dev"], work, check=True)
        r_resil = run(["scripts/verify/tasks-index", "--live", "--next", "--json"], work)
        assert r_resil.returncode == 0, f"Malformed remote branch crashed tasks-index:\n{r_resil.stderr}"
        d_res = json.loads(r_resil.stdout)
        assert d_res["not_shown"]["malformed_branches"] == 1
        assert len(d_res["malformed_branches"]) == 1 and d_res["malformed_branches"][0]["id"] == "T-999"
        assert "T-999" in d_res["active"] and len(d_res["next"]) >= 1


# ---------------------------------------------------------------------------
# Suite 7: project-map & Live --section Reading docs/PLAYBOOK.md & docs/OPERATIONS.md
# ---------------------------------------------------------------------------
def suite_7_project_map_and_cold_docs():
    with tempfile.TemporaryDirectory() as td:
        work = Path(td)
        init_git_repo(work)
        assert extract_smort(work) == 38
        commit_all(work, "chore: init")

        assert run(["scripts/verify/project-map", "--check"], work).returncode == 0

        r_pb = run(["scripts/verify/project-map", "--section", "3. Work verifiability"], work)
        assert r_pb.returncode == 0 and "docs/PLAYBOOK.md" in r_pb.stdout and "Acceptance checks come first" in r_pb.stdout

        r_ops = run(["scripts/verify/project-map", "--section", "4.3 Continuous"], work)
        assert r_ops.returncode == 0 and "docs/OPERATIONS.md" in r_ops.stdout and "stage-smort-dev" in r_ops.stdout

        r_imp = run(["scripts/verify/project-map", "--impact", "S1.C1", "--compact"], work)
        assert r_imp.returncode == 0 and "@ok target=S1.C1 constituents=S1.C1,S1.C2,S2.C1" in r_imp.stdout

        pm = (work / "PROJECT-MAP.md").read_text(encoding="utf-8")
        (work / "PROJECT-MAP.md").write_text(pm.replace("| EXTRACTED |", "| INFERRED (0.5) |", 1), encoding="utf-8")
        assert run(["scripts/verify/project-map", "--check"], work).returncode == 1
        (work / "PROJECT-MAP.md").write_text(pm, encoding="utf-8")
        assert run(["scripts/verify/project-map", "--section", "anything", "--file", "../etc/passwd"], work).returncode == 1


# ---------------------------------------------------------------------------
# Suite 8: code-index Schema v4 (Multiline TS, Arrow Fns, Rust Grouped Use, Comment Stripping, Stat Cache & Scoped Affected)
# ---------------------------------------------------------------------------
def suite_8_code_index_v8():
    with tempfile.TemporaryDirectory() as td:
        work = Path(td)
        init_git_repo(work)
        assert extract_smort(work) == 38
        for d in ("src/auth", "src/api", "src/web", "src/jvm/com/app", "src/native", "src/dotnet", "infra/modules/vpc", "infra/env", "db", "scripts", "packages/web"):
            (work / d).mkdir(parents=True, exist_ok=True)
        (work / "tsconfig.json").write_text(
            '// JSONC comment\n{\n  "compilerOptions": {\n    "baseUrl": ".",\n    "paths": { "@web/*": ["src/web/*"], },\n  },\n}\n',
            encoding="utf-8",
        )
        (work / "src/web/util.ts").write_text(
            "export function parse(x: string) { return x; }\n"
            "export function uniqueRender() { return 1; }\n"
            "export const arrowHelper = (x: number): number => x + 1;\n",
            encoding="utf-8",
        )
        (work / "src/web/ghost.ts").write_text("export function phantom() { return 0; }\n", encoding="utf-8")
        # Multiline TS re-export + block-commented phantom import (must be ignored!)
        (work / "src/web/index.ts").write_text(
            "/*\nimport { phantom } from './ghost';\n*/\n"
            "export {\n  parse,\n  uniqueRender,\n} from './util';\n",
            encoding="utf-8",
        )
        # Prettier-style multiline TS import using @web/* alias!
        (work / "src/api/app.ts").write_text(
            "import {\n  parse,\n  uniqueRender,\n} from '@web/util';\n"
            "export function boot() { return parse('a') + uniqueRender(); }\n",
            encoding="utf-8",
        )
        # Unrelated file calling generic 'parse()' without importing src/web/util.ts
        (work / "src/api/unrelated.ts").write_text("export function other() { return parse('noise'); }\n", encoding="utf-8")

        # Rust grouped use crate::auth::{guard, session}; expansion!
        (work / "src/auth/guard.rs").write_text("pub fn check_guard() -> bool { true }\n", encoding="utf-8")
        (work / "src/auth/session.rs").write_text("pub fn open_session() -> bool { true }\n", encoding="utf-8")
        (work / "src/api/server.rs").write_text(
            "// use crate::auth::ignored;\n"
            "use crate::auth::{\n    guard,\n    session,\n};\n"
            "pub fn serve() -> bool { guard::check_guard() && session::open_session() }\n",
            encoding="utf-8",
        )

        (work / "src/auth/hub.py").write_text(
            "def verify_jwt(tok: str) -> bool:\n    return bool(tok)\n\n"
            "class AuthService:\n    def validate(self, tok: str) -> bool:\n        return verify_jwt(tok)\n",
            encoding="utf-8",
        )
        (work / "src/api/good.py").write_text("from src.auth.hub import verify_jwt\ndef handle(t):\n    return verify_jwt(t)\n", encoding="utf-8")
        (work / "src/api/comments_only.py").write_text("# Never call jwt.decode(tok) directly here\ndef ping():\n    return 'ok'\n", encoding="utf-8")
        (work / "src/api/comments_ts.ts").write_text("/* jwt.decode(x) in block comment */\n// jwt.decode(y)\nexport function health() { return 1; }\n", encoding="utf-8")
        (work / "src/jvm/com/app/TokenService.java").write_text("package com.app;\npublic class TokenService {\n  public boolean validate() { return true; }\n}\n", encoding="utf-8")
        (work / "src/jvm/com/app/ApiController.java").write_text("package com.app;\nimport com.app.TokenService;\npublic class ApiController {\n  public void run() { validate(); }\n}\n", encoding="utf-8")
        (work / "src/native/math.h").write_text("struct Vec2 { int x; };\n", encoding="utf-8")
        (work / "src/native/calc.cpp").write_text('#include "math.h"\nint add(int a, int b) { return a + b; }\n', encoding="utf-8")
        (work / "src/dotnet/Billing.cs").write_text("public class BillingService {\n  public int Charge() { return 1; }\n}\n", encoding="utf-8")
        (work / "infra/modules/vpc/main.tf").write_text('resource "aws_vpc" "main" {}\n', encoding="utf-8")
        (work / "infra/env/main.tf").write_text('module "net" {\n  source = "../modules/vpc"\n}\n', encoding="utf-8")
        (work / "db/schema.sql").write_text("CREATE TABLE bookings (id INT);\nSELECT * FROM bookings;\n", encoding="utf-8")
        (work / "scripts/helper.py").write_text("def cli_helper():\n    return 42\n", encoding="utf-8")
        (work / "packages/web/package.json").write_text('{"dependencies": {"react": "19.0.0"}}\n', encoding="utf-8")
        commit_all(work, "feat: polyglot + multiline TS + Rust grouped use fixture")

        r_b1 = run(["scripts/verify/code-index", "build", "--worktree", "isolated"], work)
        assert r_b1.returncode == 0, f"code-index build failed:\n{r_b1.stdout}\n{r_b1.stderr}"
        caches = list((work / "verify").glob("code-index-*.json"))
        assert len(caches) == 1
        raw_cache = caches[0].read_text(encoding="utf-8")
        assert len(raw_cache.splitlines()) == 1, "Cache JSON should be compact single-line"
        mtime1 = caches[0].stat().st_mtime_ns
        time.sleep(0.05)

        # Second build with 0 changes hits (mtime_ns, size) fast-path and skips rewriting cache!
        r_b2 = run(["scripts/verify/code-index", "build", "--worktree", "isolated"], work)
        assert r_b2.returncode == 0
        assert caches[0].stat().st_mtime_ns == mtime1, "No-op code-index build rewrote cache unnecessarily!"

        idx = json.loads(raw_cache)
        assert idx["schema_version"] == 4
        edge_pairs = {(e["source"], e["target"]) for e in idx["edges"]}
        # Multiline tsconfig @web/* import, multiline barrel re-export, Rust grouped use, & comment stripping!
        assert ("src/api/app.ts", "src/web/util.ts") in edge_pairs, f"multiline tsconfig @web/* alias unresolved: {edge_pairs}"
        assert ("src/web/index.ts", "src/web/util.ts") in edge_pairs, f"multiline export from unresolved: {edge_pairs}"
        assert ("src/web/index.ts", "src/web/ghost.ts") not in edge_pairs, "block-commented import must be stripped!"
        assert ("src/api/server.rs", "src/auth/guard.rs") in edge_pairs, f"Rust grouped use guard unresolved: {edge_pairs}"
        assert ("src/api/server.rs", "src/auth/session.rs") in edge_pairs, f"Rust grouped use session unresolved: {edge_pairs}"
        # Arrow-function symbol extracted with kind='function'!
        util_syms = {s["name"]: s["kind"] for s in idx["files"]["src/web/util.ts"]["symbols"]}
        assert util_syms.get("arrowHelper") == "function", f"Expected arrowHelper function symbol, got {util_syms}"
        assert ("src/api/good.py", "src/auth/hub.py") in edge_pairs
        assert ("src/jvm/com/app/ApiController.java", "src/jvm/com/app/TokenService.java") in edge_pairs
        assert ("src/native/calc.cpp", "src/native/math.h") in edge_pairs
        assert ("infra/env/main.tf", "infra/modules/vpc/main.tf") in edge_pairs
        assert "scripts/helper.py" in idx["files"] and not any(f.startswith("scripts/verify/") for f in idx["files"])
        assert "packages/web/package.json" in idx["manifests"]

        # Scoped affected: generic 'parse' skips unrelated.ts name-only match and reports name_only_generic_skipped=1!
        r_aff = run(["scripts/verify/code-index", "affected", "src/web/util.ts::parse", "--worktree", "isolated", "--json"], work)
        assert r_aff.returncode == 0, r_aff.stderr
        aff = json.loads(r_aff.stdout)
        assert "src/api/app.ts" in aff["direct_files"]
        assert "src/api/unrelated.ts" not in aff["direct_files"] and "src/api/unrelated.ts" not in aff["name_only_files"]
        assert aff["not_shown"]["name_only_generic_skipped"] >= 1, f"Expected generic stopword skip: {aff}"

        # v9 regression: verify-docs --strict resolves BOTH Class.method ('AuthService.validate') AND file::Symbol ('src/auth/hub.py::verify_jwt')!
        arch = (work / "ARCHITECTURE-TDD.md").read_text(encoding="utf-8")
        arch_v9 = arch.replace(
            "## 6. API & boundary contracts",
            "## 6. API & boundary contracts\n\n"
            "| Boundary | Symbol | Owner | Notes |\n"
            "|---|---|---|---|\n"
            "| `AuthService.validate` | `src/auth/hub.py::verify_jwt` | S1.C1 | auth hub |\n",
        )
        (work / "ARCHITECTURE-TDD.md").write_text(arch_v9, encoding="utf-8")
        r_vd = run(["scripts/verify/code-index", "verify-docs", "--strict", "--worktree", "isolated"], work)
        assert r_vd.returncode == 0 and "2 documented symbol/path reference(s) verified live" in r_vd.stdout, f"verify-docs failed:\n{r_vd.stdout}\n{r_vd.stderr}"
        # Negative control: bogus Class.method AND bogus file::Symbol both caught!
        (work / "ARCHITECTURE-TDD.md").write_text(
            arch_v9.replace("AuthService.validate", "GhostService.missing").replace("verify_jwt", "nonexistent_fn"),
            encoding="utf-8",
        )
        r_vd_bad = run(["scripts/verify/code-index", "verify-docs", "--strict", "--worktree", "isolated"], work)
        assert r_vd_bad.returncode == 1 and "GhostService.missing" in r_vd_bad.stdout and "nonexistent_fn" in r_vd_bad.stdout

        # Comment-safe & runtime-only bypass check
        assert run(["scripts/verify/code-index", "bypass", "src/auth/hub.py", "--pattern", r"jwt\.decode\("], work).returncode == 0
        (work / "src/api/rogue.py").write_text("import jwt\ndef evil(t):\n    return jwt.decode(t)\n", encoding="utf-8")
        commit_all(work, "feat: rogue bypass")
        r_bp = run(["scripts/verify/code-index", "bypass", "src/auth/hub.py", "--pattern", r"jwt\.decode\("], work)
        assert r_bp.returncode == 1 and "src/api/rogue.py:L3" in r_bp.stdout

        # v12 code-index lexer & soundness regressions:
        # 1) JS regex literal /[/*]/ + template literal interior blanking + runtime-only hub bypass (import type cannot exempt!)
        (work / "src/auth/ts_hub.ts").write_text("export type AuthCtx = { sub: string };\nexport function checkAuth(s: string) { return s.length > 0; }\n", encoding="utf-8")
        (work / "src/api/regex_and_tpl.ts").write_text(
            "import type { AuthCtx } from '../auth/ts_hub';\n"
            "const rx = /[/*]/g;\n"
            "const msg = `/* not a comment */ import { phantom } from '../web/ghost';`;\n"
            "export function sneaky(tok: string): AuthCtx { return { sub: jwt.decode(tok) }; }\n",
            encoding="utf-8",
        )
        # 2) Rust lifetimes 'a, raw strings r#"/* "#, nested /* /* */ */ comments, and super:: resolution!
        (work / "src/auth/lifetime.rs").write_text(
            "use super::guard;\n"
            "/* outer /* nested */ still comment */\n"
            "pub fn borrow<'a>(s: &'a str) -> &'a str { let _ = r#\"/* not comment\"#; let _ = guard::check_guard(); s }\n",
            encoding="utf-8",
        )
        # 3) Go skips *_test.go when resolving package imports
        (work / "go.mod").write_text("module example.com/app\n", encoding="utf-8")
        (work / "pkg/core").mkdir(parents=True, exist_ok=True)
        (work / "pkg/core/core.go").write_text("package core\nfunc Run() int { return 1 }\n", encoding="utf-8")
        (work / "pkg/core/core_test.go").write_text("package core\nfunc TestRun() {}\n", encoding="utf-8")
        (work / "pkg/cmd").mkdir(parents=True, exist_ok=True)
        (work / "pkg/cmd/main.go").write_text('package cmd\nimport "example.com/app/pkg/core"\nfunc Main() { core.Run() }\n', encoding="utf-8")
        commit_all(work, "feat: v12 code-index lexer & bypass fixtures")

        assert run(["scripts/verify/code-index", "build", "--worktree", "isolated"], work).returncode == 0
        idx2 = json.loads(list((work / "verify").glob("code-index-*.json"))[0].read_text(encoding="utf-8"))
        edges2 = {(e["source"], e["target"]): e for e in idx2["edges"]}
        assert ("src/api/regex_and_tpl.ts", "src/web/ghost.ts") not in edges2, "Template-literal fake import must be blanked!"
        assert ("src/auth/lifetime.rs", "src/auth/guard.rs") in edges2, f"Rust super:: unresolved: {list(edges2)[:10]}"
        assert any(s["name"] == "borrow" for s in idx2["files"]["src/auth/lifetime.rs"]["symbols"]), "Rust lifetime/raw-string/nested comment broke fn symbol extraction!"
        assert ("pkg/cmd/main.go", "pkg/core/core.go") in edges2 and ("pkg/cmd/main.go", "pkg/core/core_test.go") not in edges2

        # import type { AuthCtx } is type_only -> MUST NOT exempt sneaky() from hub bypass check!
        r_bp_type = run(["scripts/verify/code-index", "bypass", "src/auth/ts_hub.ts", "--pattern", r"jwt\.decode\(", "--worktree", "isolated"], work)
        assert r_bp_type.returncode == 1 and "src/api/regex_and_tpl.ts" in r_bp_type.stdout, f"import type bypassed hub check! {r_bp_type.stdout}"

        # verify-docs catches parens-suffixed bogus symbol fake_fn() (previously silent-passed!)
        (work / "ARCHITECTURE-TDD.md").write_text(
            arch_v9.replace("AuthService.validate", "fake_fn()"),
            encoding="utf-8",
        )
        r_vd_paren = run(["scripts/verify/code-index", "verify-docs", "--strict", "--worktree", "isolated"], work)
        assert r_vd_paren.returncode == 1 and "fake_fn()" in r_vd_paren.stdout

        # query & hubs --cycles smoke
        r_q = run(["scripts/verify/code-index", "query", "verify_jwt", "--worktree", "isolated", "--compact"], work)
        assert r_q.returncode == 0 and "src/auth/hub.py" in r_q.stdout
        r_h = run(["scripts/verify/code-index", "hubs", "--cycles", "--worktree", "isolated", "--compact"], work)
        assert r_h.returncode == 0 and "@ok f=" in r_h.stdout

        # v13 code-index lexer, scaling & extraction regressions:
        # 1) JS ${"a`b"} template backtick, TSX </div>, postfix a++ / b, multiline TS class & enum
        (work / "src/web/View.tsx").write_text(
            'export enum Role { Admin = "admin" }\n'
            'export class Panel\n'
            '  implements Renderable\n'
            '{\n'
            '  renderView(x: number) {\n'
            '    const s = `hi ${fmt("a`b", { k: innerCall() })}`;\n'
            '    const r = x++ / 2;\n'
            '    return <div>{s}{r}</div>;\n'
            '  }\n'
            '}\n',
            encoding="utf-8",
        )
        # 2) Python @decorator & default-arg Depends(get_db) + exact affected priority (top-level run vs Runner.run)
        (work / "src/api/decorated.py").write_text(
            "def require_auth(fn): return fn\n"
            "def get_db(): return None\n"
            "def Depends(x): return x\n"
            "@require_auth\n"
            "def endpoint(db=Depends(get_db())):\n"
            "    return db\n"
            "def run(): return 1\n"
            "class Runner:\n"
            "    def run(self): return 2\n",
            encoding="utf-8",
        )
        # 3) Go stdlib "net/http" MUST NOT collide with local http/server.go + Go generics & dot import
        (work / "http").mkdir(exist_ok=True)
        (work / "http/server.go").write_text("package http\nfunc Serve() {}\n", encoding="utf-8")
        (work / "pkg/cmd/generic.go").write_text(
            'package cmd\nimport "net/http"\nimport . "example.com/app/pkg/core"\n'
            'func MapItems[T any](xs []T) []T { _ = http.MethodGet; Run(); return xs }\n',
            encoding="utf-8",
        )
        # 4) Java `import static com.app.TokenService.validate;` resolves in O(1)
        (work / "src/jvm/com/app/StaticCaller.java").write_text(
            "package com.app;\nimport static com.app.TokenService.validate;\npublic class StaticCaller { void go() { validate(); } }\n",
            encoding="utf-8",
        )
        # 5) Rust `use ... as ...`, `use ...::*`, and `self::` in non-mod.rs
        (work / "src/auth/parent_mod").mkdir(parents=True, exist_ok=True)
        (work / "src/auth/parent_mod/child.rs").write_text("pub fn child_fn() {}\n", encoding="utf-8")
        (work / "src/auth/parent_mod.rs").write_text(
            "mod child;\nuse super::guard as g;\nuse self::child::*;\npub fn call_child() { child_fn(); }\n",
            encoding="utf-8",
        )
        # 6) C++14 digit separators 1'000 and raw string R"(/* not comment */)"
        (work / "src/native/modern.cpp").write_text(
            'int modern_calc() { int x = 1\'000\'000; const char* s = R"(/* fake */)"; return x; }\n',
            encoding="utf-8",
        )
        # 7) Nested tsconfig.json extending root tsconfig.base.json
        (work / "tsconfig.base.json").write_text(
            '{"compilerOptions": {"baseUrl": ".", "paths": {"@shared/*": ["src/web/*"]}}}\n',
            encoding="utf-8",
        )
        (work / "packages/web/src").mkdir(parents=True, exist_ok=True)
        (work / "packages/web/tsconfig.json").write_text(
            '{"extends": "../../tsconfig.base.json", "compilerOptions": {"paths": {"@local/*": ["src/*"]}}}\n',
            encoding="utf-8",
        )
        (work / "packages/web/src/helper.ts").write_text("export const h = 1;\n", encoding="utf-8")
        (work / "packages/web/src/page.ts").write_text(
            "import { h } from '@local/helper';\nimport { parse } from '@shared/util';\nexport const p = () => parse(String(h));\n",
            encoding="utf-8",
        )
        # 8) Multi-hop barrel re-export for hub bypass
        (work / "src/auth/index.ts").write_text("export * from './ts_hub';\n", encoding="utf-8")
        (work / "src/index.ts").write_text("export * from './auth';\n", encoding="utf-8")
        (work / "src/api/barrel_caller.ts").write_text(
            "import { checkAuth } from '../index';\nexport const ok = (t: string) => checkAuth(t) ? jwt.decode(t) : null;\n",
            encoding="utf-8",
        )
        commit_all(work, "feat: v13 code-index regression fixtures")

        assert run(["scripts/verify/code-index", "build", "--worktree", "isolated"], work).returncode == 0
        idx3 = json.loads(list((work / "verify").glob("code-index-*.json"))[0].read_text(encoding="utf-8"))
        edges3 = {(e["source"], e["target"]) for e in idx3["edges"]}
        assert "ts_aliases" not in idx3, "Dead ts_aliases should be omitted from cache JSON"

        # Verify TSX/JS template + multiline class + enum
        view_syms = {s["name"]: s["kind"] for s in idx3["files"]["src/web/View.tsx"]["symbols"]}
        view_calls = {c["name"] for c in idx3["files"]["src/web/View.tsx"]["calls"]}
        assert view_syms.get("Role") == "enum" and view_syms.get("Panel.renderView") == "method", f"TS multiline class/enum failed: {view_syms}"
        assert "innerCall" in view_calls and "fmt" in view_calls, f"JS template expression calls lost: {view_calls}"

        # Verify Python decorator & default-arg calls
        dec_calls = {c["name"] for c in idx3["files"]["src/api/decorated.py"]["calls"]}
        assert {"require_auth", "Depends", "get_db"}.issubset(dec_calls), f"Python decorator/default calls missed: {dec_calls}"

        # Verify Go stdlib non-collision, generics & dot import
        assert ("pkg/cmd/generic.go", "http/server.go") not in edges3, "Go stdlib net/http falsely collided with local http/server.go!"
        assert ("pkg/cmd/generic.go", "pkg/core/core.go") in edges3, "Go dot import unresolved!"
        assert any(s["name"] == "MapItems" for s in idx3["files"]["pkg/cmd/generic.go"]["symbols"]), "Go generic func missed!"

        # Verify Java import static & Rust use as/*/self:: & C++14 digit sep + raw string
        assert ("src/jvm/com/app/StaticCaller.java", "src/jvm/com/app/TokenService.java") in edges3, "Java import static unresolved!"
        assert ("src/auth/parent_mod.rs", "src/auth/guard.rs") in edges3, "Rust use ... as ... unresolved!"
        assert ("src/auth/parent_mod.rs", "src/auth/parent_mod/child.rs") in edges3, "Rust self:: in non-mod.rs unresolved!"
        assert any(s["name"] == "modern_calc" for s in idx3["files"]["src/native/modern.cpp"]["symbols"]), "C++14 digit sep / raw string broke symbol!"

        # Verify nested tsconfig extends
        assert ("packages/web/src/page.ts", "packages/web/src/helper.ts") in edges3, "Nested tsconfig @local/* unresolved!"
        assert ("packages/web/src/page.ts", "src/web/util.ts") in edges3, "Extended tsconfig.base.json @shared/* unresolved!"

        # Verify exact affected match priority (src/api/decorated.py::run -> top-level run, not AMBIGUOUS with Runner.run!)
        r_ex_aff = run(["scripts/verify/code-index", "affected", "src/api/decorated.py::run", "--worktree", "isolated", "--json"], work)
        assert r_ex_aff.returncode == 0 and "(run)" in json.loads(r_ex_aff.stdout)["root"], f"Exact affected failed: {r_ex_aff.stderr}"

        # Verify multi-hop barrel caller is exempt from hub bypass while regex_and_tpl.ts (import type) is STILL caught
        r_bp_mh = run(["scripts/verify/code-index", "bypass", "src/auth/ts_hub.ts", "--pattern", r"jwt\.decode\(", "--worktree", "isolated"], work)
        assert r_bp_mh.returncode == 1 and "src/api/regex_and_tpl.ts" in r_bp_mh.stdout and "src/api/barrel_caller.ts" not in r_bp_mh.stdout

        # Verify 9-col ARCHITECTURE-TDD.md §6 table (skips col 0 `CLI` & `E-002`, strips `fn(args)`, checks cols 1,3,4,5)
        arch_9col = arch.replace(
            "## 6. API & boundary contracts",
            "## 6. API & boundary contracts\n\n"
            "| Kind | Name / path | Provider -> consumers | Auth | Request | Response | Errors | Limits | Req ID |\n"
            "|---|---|---|---|---|---|---|---|---|\n"
            "| `CLI` | `verify_jwt(tok: str)` | S1.C1 (`E-002`) | `AuthService.validate` | `Role` | `AuthService` | 401 | 10/s | FR-001 |\n",
        )
        (work / "ARCHITECTURE-TDD.md").write_text(arch_9col, encoding="utf-8")
        r_vd9 = run(["scripts/verify/code-index", "verify-docs", "--strict", "--worktree", "isolated"], work)
        assert r_vd9.returncode == 0 and "4 documented symbol/path reference(s) verified live" in r_vd9.stdout, f"9-col verify-docs failed:\n{r_vd9.stdout}\n{r_vd9.stderr}"


# ---------------------------------------------------------------------------
# Suite 9: ci-guard 2/4-Space, Block Scalars & Expression Timeouts
# ---------------------------------------------------------------------------
def suite_9_ci_guard():
    with tempfile.TemporaryDirectory() as td:
        work = Path(td)
        assert extract_smort(work) == 38
        r_st = run(["scripts/verify/ci-guard", "--self-test"], work)
        assert r_st.returncode == 0 and "self-test: PASS" in r_st.stdout
        wf = work / ".github/workflows"
        wf.mkdir(parents=True)
        (wf / "ci.yml").write_text(
            "name: FourSpace\non: [push]\njobs:\n    test:\n        runs-on: ubuntu-latest\n        timeout-minutes: ${{ inputs.t }}\n        steps:\n            - run: |\n                  cat <<'EOF'\n                  not_a_job: &bad\n                  EOF\n",
            encoding="utf-8",
        )
        assert run(["scripts/verify/ci-guard"], work).returncode == 1
        assert run(["scripts/verify/ci-guard", "--allow-expr-timeout"], work).returncode == 0


# ---------------------------------------------------------------------------
# Suite 10: claim-check & Starter verify/claims.json
# ---------------------------------------------------------------------------
def suite_10_claim_check():
    with tempfile.TemporaryDirectory() as td:
        work = Path(td)
        init_git_repo(work)
        assert extract_smort(work) == 38
        commit_all(work, "chore: init")
        assert "self-test: PASS" in run(["scripts/verify/claim-check", "--self-test"], work, check=True).stdout
        r_ok = run(["scripts/verify/claim-check"], work)
        assert r_ok.returncode == 0, f"Starter templates failed claim-check:\n{r_ok.stdout}\n{r_ok.stderr}"
        (work / "BAD.md").write_text("CI is green even though CI was unavailable locally.\n\nEvidence verified at /tmp/local_run.log.\n", encoding="utf-8")
        r_bad = run(["scripts/verify/claim-check", "BAD.md"], work)
        assert r_bad.returncode == 1 and "SMORT-NO-FALSE-CI-GREEN" in r_bad.stdout and "SMORT-NO-LOCAL-EVIDENCE" in r_bad.stdout


# ---------------------------------------------------------------------------
# Suite 11: conflict-matrix Parallel Merge-Tree & Disjoint-Path Pre-Filter
# ---------------------------------------------------------------------------
def suite_11_conflict_matrix():
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        bare, work = root / "origin.git", root / "work"
        work.mkdir()
        init_git_repo(work, bare)
        assert extract_smort(work) == 38
        (work / "src/core/domain").mkdir(parents=True)
        (work / "src/unrelated").mkdir(parents=True)
        (work / "src/core/domain/my file.py").write_text("A = 1\n", encoding="utf-8")
        (work / "src/unrelated/solo.py").write_text("Z = 1\n", encoding="utf-8")
        pm = (work / "PROJECT-MAP.md").read_text(encoding="utf-8")
        pm = pm.replace("{{src,lib,app}}", "src").replace("{{src/core/domain}}", "src/core/domain")
        (work / "PROJECT-MAP.md").write_text(pm, encoding="utf-8")
        commit_all(work, "chore: base")
        run(["git", "push", "-u", "origin", "main"], work, check=True)

        run(["git", "checkout", "-b", "smort/T-001", "main"], work, check=True)
        (work / "src/core/domain/my file.py").write_text("A = 2\n", encoding="utf-8")
        commit_all(work, "feat(T-001): 2")
        run(["git", "push", "-u", "origin", "smort/T-001"], work, check=True)

        run(["git", "checkout", "-b", "smort/T-002", "main"], work, check=True)
        (work / "src/core/domain/my file.py").write_text("A = 3\n", encoding="utf-8")
        commit_all(work, "feat(T-002): 3")
        run(["git", "push", "-u", "origin", "smort/T-002"], work, check=True)

        run(["git", "checkout", "-b", "smort/T-003", "main"], work, check=True)
        (work / "src/unrelated/solo.py").write_text("Z = 99\n", encoding="utf-8")
        commit_all(work, "feat(T-003): disjoint")
        run(["git", "push", "-u", "origin", "smort/T-003"], work, check=True)

        # Disjoint pre-filter skips (T-001, T-003) and (T-002, T-003) while catching (T-001, T-002) conflict!
        r = run(["scripts/verify/conflict-matrix", "--worktree", "isolated"], work)
        assert r.returncode == 1 and "disjoint_pairs_skipped=2" in r.stdout, f"Unexpected conflict-matrix stdout:\n{r.stdout}"
        reports = sorted((work / "verify/conflicts").glob("*.md"))
        assert len(reports) == 1 and re.match(r"^\d{4}-\d{2}-\d{2}-\d{6}\.md$", reports[0].name)
        content = reports[0].read_text(encoding="utf-8")
        assert "src/core/domain/my file.py" in content and "SEMANTIC-RISK" in content and "disjoint_pairs_skipped=2" in content

        # --all-pairs disables pre-filter
        r_all = run(["scripts/verify/conflict-matrix", "--all-pairs", "--report-only", "--out", "verify/conflicts/all.md"], work)
        assert r_all.returncode == 0 and "disjoint_pairs_skipped=0" in r_all.stdout


# ---------------------------------------------------------------------------
# Suite 12: gate-brief (M0, Risk-Sliced A1 Maps, JSON) & lessons-reflect (O(log K) Compact + Batched Git --as-of)
# ---------------------------------------------------------------------------
def suite_12_gate_brief_and_lessons():
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        bare, work = root / "origin.git", root / "work"
        work.mkdir()
        init_git_repo(work, bare)
        assert extract_smort(work) == 38
        (work / "src").mkdir(exist_ok=True)
        (work / "src/mod.py").write_text("V = 1\n", encoding="utf-8")
        commit_all(work, "chore: base v1", env={"GIT_AUTHOR_DATE": "2026-10-01T10:00:00Z", "GIT_COMMITTER_DATE": "2026-10-01T10:00:00Z"})
        run(["git", "push", "-u", "origin", "main"], work, check=True)

        run(["git", "checkout", "-b", "smort/dev"], work, check=True)
        (work / "src/a0_one.py").write_text("X = 1\n", encoding="utf-8")
        commit_all(work, "feat(T-001): A0 one", env={"GIT_AUTHOR_DATE": "2026-10-02T10:00:00Z", "GIT_COMMITTER_DATE": "2026-10-02T10:00:00Z"})
        (work / "src/a0_two.py").write_text("Y = 2\n", encoding="utf-8")
        commit_all(work, "feat(T-002): A0 two", env={"GIT_AUTHOR_DATE": "2026-10-03T10:00:00Z", "GIT_COMMITTER_DATE": "2026-10-03T10:00:00Z"})
        run(["git", "push", "-u", "origin", "smort/dev"], work, check=True)

        for idx in range(1, 7):
            tid = f"T-10{idx}"
            run(["git", "checkout", "-b", f"smort/{tid}", "origin/smort/dev"], work, check=True)
            (work / f"tasks/{tid}-a1.md").write_text(
                make_task(tid, f"A1 feature {idx}", approval="A1", status="awaiting-slot", approval_reason="auth change"),
                encoding="utf-8",
            )
            if idx == 1:
                # 950-line cohesive PR spanning sensitive, contracts, core, and tests!
                for d in ("src/auth", "src/api", "src/core", "tests"):
                    (work / d).mkdir(parents=True, exist_ok=True)
                (work / "src/auth/guard.py").write_text("\n".join(f"A_{j} = {j}" for j in range(120)) + "\n", encoding="utf-8")
                (work / "src/api/routes.py").write_text("\n".join(f"R_{j} = {j}" for j in range(130)) + "\n", encoding="utf-8")
                (work / "src/core/svc.py").write_text("\n".join(f"S_{j} = {j}" for j in range(500)) + "\n", encoding="utf-8")
                (work / "tests/test_guard.py").write_text("\n".join(f"def test_g_{j}(): pass" for j in range(200)) + "\n", encoding="utf-8")
            else:
                (work / f"src/a1_{idx}.py").write_text("\n".join(f"V_{j} = {j}" for j in range(40)) + "\n", encoding="utf-8")
            commit_all(work, f"feat({tid}): A1 {idx}")
            run(["git", "push", "-u", "origin", f"smort/{tid}"], work, check=True)

        run(["git", "checkout", "smort/dev"], work, check=True)
        (work / "changes").mkdir(exist_ok=True)
        (work / "changes/T-001.md").write_text(
            "## Behaviour changes\n"
            "- **Workflow:** staging promotion\n"
            "- **Before:** dev only\n"
            "- **After:** queued for main\n"
            "- **Location:** src/a0_one.py:1\n\n"
            "## Pre-merge decisions\n"
            "- **Required fix:** none\n"
            "- **Acceptance check:** tests/test_math.py\n"
            "- **Owner choice:** ship the batch\n",
            encoding="utf-8",
        )
        commit_all(work, "docs(T-001): change brief")
        run(["git", "push", "origin", "smort/dev"], work, check=True)
        run(["git", "checkout", "smort/T-101"], work, check=True)
        (work / "changes").mkdir(exist_ok=True)
        (work / "changes/T-101.md").write_text(
            "## Behaviour changes\n"
            "- **Workflow:** auth guard\n"
            "- **Before:** open\n"
            "- **After:** checked\n"
            "- **Location:** src/auth/guard.py:1\n\n"
            "## Pre-merge decisions\n"
            "- **Required fix:** rotate the token\n"
            "- **Acceptance check:** tests/test_guard.py\n"
            "- **Owner choice:** none\n",
            encoding="utf-8",
        )
        commit_all(work, "docs(T-101): change brief")
        run(["git", "push", "origin", "smort/T-101"], work, check=True)

        # v9 regression: standing directly on smort/dev MUST still surface M0 (origin/smort/dev -> origin/main)!
        run(["git", "checkout", "smort/dev"], work, check=True)
        manifest_path = work / "verify/logs/slot-manifest.json"
        r_gb = run(["scripts/verify/gate-brief", "--slot", "Evening", "--json-out", str(manifest_path)], work)
        assert r_gb.returncode == 0, f"gate-brief failed:\n{r_gb.stderr}"
        out = r_gb.stdout
        assert "`M0`" in out and "origin/smort/dev -> origin/main" in out
        assert "- `M0`:" in out and "staging promotion" in out and "ship the batch" in out
        assert "`M1` (T-101):" in out and "rotate the token" in out and "src/auth/guard.py:1" in out
        assert "`M2` (T-102): none recorded" in out
        assert "approve M0 M1 M2 M3 M4 M5" in out
        assert "### Risk-Sliced Review Maps" in out
        assert "sensitive=120, contracts/api=130, core=500, tests/docs=200" in out, f"Bad risk slice:\n{out}"
        assert "a1_overflow_deferred=1" in out

        man = json.loads(manifest_path.read_text(encoding="utf-8"))
        assert man["merges"][0]["code"] == "M0" and man["merges"][1]["code"] == "M1"
        assert len(man["merges"][0].get("head_sha", "")) == 40 and len(man["merges"][1].get("head_sha", "")) == 40
        assert man["merges"][1]["risk_slice"]["sensitive"] == 120

        # Opt-in --max-lines 200 still never starves first 950-line PR
        r_gb2 = run(["scripts/verify/gate-brief", "--max-lines", "200"], work)
        assert r_gb2.returncode == 0 and "T-101" in r_gb2.stdout and "a1_overflow_deferred=5" in r_gb2.stdout

        # Risk list: a directory of sub-50 files still triggers, and a sensitive path outranks a larger plain file.
        run(["git", "checkout", "-b", "risk-probe", "origin/main"], work, check=True)
        (work / "src/group").mkdir(parents=True, exist_ok=True)
        for name in ("a.py", "b.py", "c.py"):
            (work / "src/group" / name).write_text("\n".join(f"g_{i} = {i}" for i in range(40)) + "\n", encoding="utf-8")
        commit_all(work, "feat: group of 40-line files")
        group_script = r"""
import json, _smort_lib as S
rows, err = S.review_risk_list("origin/main", "HEAD")
assert not err, err
assert rows and all(r["lines"] < 50 for r in rows), rows
assert sum(r["lines"] for r in rows) >= 100
print(json.dumps(rows))
"""
        group_rows = json.loads(run([sys.executable, "-c", group_script], work, env={"PYTHONPATH": "scripts/verify", "PYTHONDONTWRITEBYTECODE": "1"}, check=True).stdout)
        assert len(group_rows) == 3
        (work / "src/plain.py").write_text("\n".join(f"p_{i} = {i}" for i in range(80)) + "\n", encoding="utf-8")
        (work / "src/auth").mkdir(parents=True, exist_ok=True)
        (work / "src/auth/small.py").write_text("\n".join(f"a_{i} = {i}" for i in range(10)) + "\n", encoding="utf-8")
        commit_all(work, "feat: sensitive small file and a larger plain file")
        rank_script = r"""
import json, _smort_lib as S
rows, err = S.review_risk_list("origin/main", "HEAD")
assert not err, err
print(json.dumps([r["path"] for r in rows]))
"""
        rank = json.loads(run([sys.executable, "-c", rank_script], work, env={"PYTHONPATH": "scripts/verify", "PYTHONDONTWRITEBYTECODE": "1"}, check=True).stdout)
        assert rank[0] == "src/auth/small.py", rank
        assert rank.index("src/auth/small.py") < rank.index("src/plain.py")

        # lessons-reflect batched Git-backed --as-of + source-mtime --if-stale + O(log K) compaction across 150 lessons
        run(["git", "checkout", "main"], work, check=True)
        assert run([
            "scripts/verify/lessons-reflect", "log",
            "--topic", "mod-v1-rule", "--outcome", "useful",
            "--note", "Keep V=1 invariant", "--files", "src/mod.py",
            "--task", "T-001", "--ts", "2026-10-02T12:00:00Z", "--human",
        ], work).returncode == 0
        # Build fresh while src/mod.py matches fingerprint, then verify --if-stale skips when untouched
        assert run(["scripts/verify/lessons-reflect", "build", "--now", "2026-10-03T12:00:00Z"], work).returncode == 0
        r_skip = run(["scripts/verify/lessons-reflect", "build", "--if-stale", "--now", "2026-10-03T12:00:00Z"], work)
        assert r_skip.returncode == 0 and "already up to date" in r_skip.stdout.lower(), f"Expected --if-stale skip: {r_skip.stdout}"
        # Edit fingerprinted src/mod.py WITHOUT touching jsonl -> v9 --if-stale MUST rebuild & evict stale lesson!
        time.sleep(0.05)
        (work / "src/mod.py").write_text("V = 2\n", encoding="utf-8")
        r_reb = run(["scripts/verify/lessons-reflect", "build", "--if-stale", "--now", "2026-10-15T12:00:00Z", "--json"], work)
        assert r_reb.returncode == 0 and "already up to date" not in r_reb.stdout.lower(), f"Expected --if-stale rebuild after source edit: {r_reb.stdout}"
        ov_stale_src = json.loads(r_reb.stdout)
        assert ov_stale_src["stale_evicted"] == 1

        commit_all(work, "feat: bump mod v2", env={"GIT_AUTHOR_DATE": "2026-10-10T10:00:00Z", "GIT_COMMITTER_DATE": "2026-10-10T10:00:00Z"})

        ov_live = json.loads(run(["scripts/verify/lessons-reflect", "build", "--now", "2026-10-15T12:00:00Z", "--json"], work, check=True).stdout)
        assert ov_live["stale_evicted"] == 1 and "mod-v1-rule" not in ov_live["human_overrides"]
        ov_ok = json.loads(run(["scripts/verify/lessons-reflect", "build", "--as-of", "2026-10-05", "--json"], work, check=True).stdout)
        assert ov_ok["stale_evicted"] == 0 and "mod-v1-rule" in ov_ok["human_overrides"]
        ov_st = json.loads(run(["scripts/verify/lessons-reflect", "build", "--as-of", "2026-10-15", "--json"], work, check=True).stdout)
        assert ov_st["stale_evicted"] == 1 and "mod-v1-rule" not in ov_st["human_overrides"]

        # 150 lessons compacted in O(log K) renders to <= 8192 B
        lines_jsonl = []
        for i in range(150):
            lines_jsonl.append(json.dumps({
                "id": f"id-{i:04d}",
                "ts": "2026-10-14T12:00:00Z",
                "created_at": "2026-10-14T12:00:00Z",
                "valid_from": "2026-10-14T12:00:00Z",
                "valid_until": None,
                "task": f"T-{i:03d}",
                "topic": f"topic-{i:03d}",
                "outcome": "useful",
                "human": False,
                "note": f"Detailed engineering lesson {i} " + ("context " * 20),
                "correction": "",
                "files": {},
            }))
        (work / "verify/lessons/bulk.jsonl").write_text("\n".join(lines_jsonl) + "\n", encoding="utf-8")
        assert run(["scripts/verify/lessons-reflect", "build", "--now", "2026-10-15T12:00:00Z"], work).returncode == 0
        assert len((work / "verify/LESSONS.md").read_bytes()) <= 8192
        ov_c = json.loads((work / "verify/.lessons_overlay.json").read_text(encoding="utf-8"))
        assert ov_c["not_shown"]["trimmed_for_budget"] > 100
        assert run(["scripts/verify/ratchet-check", "--budgets", "verify/budgets.json", "--check-hot-set"], work).returncode == 0


# ---------------------------------------------------------------------------
# Suite 13: smort-resume (1-Call Startup Packet, smort/dev Base, ROLE_LANES Fix, Health/Progress & Redaction)
# ---------------------------------------------------------------------------
def suite_13_smort_resume():
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        bare, work = root / "origin.git", root / "work"
        work.mkdir()
        init_git_repo(work, bare)
        assert extract_smort(work) == 38
        (work / "tasks/T-001-ready.md").write_text(make_task("T-001", "Ready backend task", approval="A0", lane="backend"), encoding="utf-8")
        fake_gh = "ghp_" + "Z9y8X7w6V5u4" * 3
        (work / "handoffs/dev-1.md").write_text(f"# Agent handoff\nResuming T-001 (leaked {fake_gh})\n", encoding="utf-8")
        (work / "verify/LESSONS.md").write_text(
            "# Lessons\n- **auth.guard**: Always check authz first\n- **billing.stripe**: Idempotency keys required\n",
            encoding="utf-8",
        )
        run(["scripts/verify/tasks-index"], work, check=True)
        commit_all(work, "chore: init resume fixture")
        run(["git", "push", "-u", "origin", "main"], work, check=True)
        run(["git", "checkout", "-b", "smort/dev"], work, check=True)
        run(["git", "push", "-u", "origin", "smort/dev"], work, check=True)

        # JSON output with v9 health, progress & smort/dev standing-branch base safety!
        r_j = run(["scripts/verify/smort-resume", "--lane", "backend", "--agent", "dev-1", "--topic", "auth", "--offline", "--json"], work)
        assert r_j.returncode == 0, r_j.stderr
        pkt = json.loads(r_j.stdout)
        assert pkt["state"]["template_version"] == TPL_VER
        assert pkt["state"]["installed_version"] == TPL_VER
        assert pkt["state"]["latest_version"] == "unknown"
        assert pkt["state"]["edition"] == "v13"
        assert pkt["state"]["version_mode"] == "resume"
        assert pkt["state"]["base"] == "origin/smort/dev", f"Expected origin/smort/dev while standing on smort/dev, got {pkt['state']['base']}"
        assert pkt["health"]["dirty_files"] == 0 and pkt["health"]["hooks"] == "off"
        assert "features" in pkt["progress"] and pkt["progress"]["awaiting_slot_local"] == 0
        assert "T-001" in pkt["tasks_next"]
        assert fake_gh not in pkt["agent_handoff"] and "[redacted]" in pkt["agent_handoff"]
        assert "auth.guard" in pkt["lessons"] and "billing.stripe" not in pkt["lessons"]
        assert pkt["not_shown"]["lessons_filtered_by_topic"] == 1

        # Regression test: --lane integration is a ROLE lane and must still surface backend task T-001!
        r_int = run(["scripts/verify/smort-resume", "--lane", "integration", "--offline", "--json"], work)
        assert r_int.returncode == 0 and "T-001" in json.loads(r_int.stdout)["tasks_next"]
        assert json.loads(r_int.stdout)["review_rules"] == []

        # Compact output emits @state, @health, @progress, and @not_shown; --lane verifier retains AGENTS.md §1 Hard Rules!
        r_vj = run(["scripts/verify/smort-resume", "--lane", "verifier", "--agent", "dev-1", "--offline", "--json"], work)
        vj = json.loads(r_vj.stdout)
        assert r_vj.returncode == 0 and "## 1. Hard rules" in vj["agents_hard_rules"]
        assert "favor precision; stay silent when context is unclear" in "\n".join(vj["review_rules"])
        r_c = run(["scripts/verify/smort-resume", "--lane", "verifier", "--agent", "dev-1", "--offline", "--compact"], work)
        assert r_c.returncode == 0
        assert "@state " in r_c.stdout and "@health " in r_c.stdout and "@progress " in r_c.stdout and "@not_shown " in r_c.stdout
        assert "favor precision; stay silent when context is unclear" in r_c.stdout
        assert f"installed={TPL_VER}" in r_c.stdout and "latest=unknown" in r_c.stdout
        assert fake_gh not in r_c.stdout

        # Bounded --max-chars preserves not_shown footer outside truncation budget
        r_m = run(["scripts/verify/smort-resume", "--lane", "solo", "--offline", "--max-chars", "500"], work)
        assert r_m.returncode == 0 and "chars_truncated=" in r_m.stdout and "not_shown:" in r_m.stdout

        # First matching review rule wins; an unmatched file keeps the default checklist; secret paths are not read.
        run(["git", "checkout", "-b", "rule-probe"], work, check=True)
        (work / "tests").mkdir(exist_ok=True)
        (work / "tests/rule_probe.py").write_text("print('t')\n", encoding="utf-8")
        (work / "src/nested").mkdir(parents=True, exist_ok=True)
        (work / "src/nested/rule_probe.py").write_text("print('n')\n", encoding="utf-8")
        (work / "src/top.py").write_text("print('s')\n", encoding="utf-8")
        (work / "notes.txt").write_text("plain\n", encoding="utf-8")
        (work / "keys").mkdir(exist_ok=True)
        (work / "keys/id_rsa").write_text("PLANTED_ID_RSA_BODY\n", encoding="utf-8")
        commit_all(work, "feat: rule probe files")
        (work / "verify/review-rules.json").write_text(json.dumps({"rules": [
            {"glob": "tests/*", "checklist": "check tests only", "merge_default": "merge"},
            {"glob": "src/nested/*", "checklist": "nested only", "merge_default": "block"},
            {"glob": "src/**", "checklist": "all src", "merge_default": "review"},
        ]}), encoding="utf-8")
        r_rules = run(["scripts/verify/smort-resume", "--lane", "verifier", "--offline", "--json"], work)
        assert r_rules.returncode == 0, r_rules.stderr
        blob = "\n".join(json.loads(r_rules.stdout)["review_rules"])
        assert "tests/rule_probe.py: glob=tests/* merge_default=merge check tests only" in blob
        assert "src/nested/rule_probe.py: glob=src/nested/* merge_default=block nested only" in blob
        assert "src/top.py: glob=src/** merge_default=review all src" in blob
        assert "notes.txt: glob=(default) merge_default=review favor precision; stay silent when context is unclear" in blob
        assert "keys/id_rsa: excluded (secret-path)" in blob and "PLANTED_ID_RSA_BODY" not in blob
        assert json.loads(run(["scripts/verify/smort-resume", "--lane", "builder", "--offline", "--json"], work, check=True).stdout)["review_rules"] == []


# ---------------------------------------------------------------------------
# Suite 14: slot-apply (Deterministic Reply Parser, Fail-Closed Git Notes, TOCTOU, --push w/ Hooks & Idempotent Re-Run)
# ---------------------------------------------------------------------------
def suite_14_slot_apply():
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        bare, work = root / "origin.git", root / "work"
        work.mkdir()
        init_git_repo(work, bare)
        assert extract_smort(work) == 38
        (work / "scripts/verify/project-checks.sh").write_text("#!/usr/bin/env bash\nexit 0\n", encoding="utf-8")
        (work / "scripts/verify/project-checks.sh").chmod(0o755)
        (work / "src").mkdir(exist_ok=True)
        (work / "src/app.py").write_text("V = 0\n", encoding="utf-8")
        (work / "tasks/T-010-a1.md").write_text(
            make_task("T-010", "A1 verified change", approval="A1", touch_set=["src/**"], approval_reason="auth"),
            encoding="utf-8",
        )
        run(["scripts/verify/tasks-index"], work, check=True)
        # Activate .githooks so --push proves SMORT_ALLOW_MAIN_PUSH=1 interoperability!
        assert run(["scripts/verify/install-hooks"], work).returncode == 0
        commit_all(work, "chore: init main", env={"SMORT_LANE": "integration"})
        run(["git", "push", "-u", "origin", "main"], work, check=True, env={"SMORT_ALLOW_MAIN_PUSH": "1"})

        # Stage M0 on smort/dev
        run(["git", "checkout", "-b", "smort/dev"], work, check=True)
        (work / "src/a0.py").write_text("A0 = 1\n", encoding="utf-8")
        commit_all(work, "feat(T-001): staged A0")
        run(["git", "push", "-u", "origin", "smort/dev"], work, check=True)

        # Unattested A1 branch M1 first (must be BLOCKED fail-closed by slot-apply without refs/notes/smort-verify!)
        run(["git", "checkout", "-b", "smort/T-010", "origin/smort/dev"], work, check=True)
        (work / "src/a1.py").write_text("A1 = 1\n", encoding="utf-8")
        commit_all(work, "feat(T-010): unattested A1")
        run(["git", "push", "-u", "origin", "smort/T-010"], work, check=True)
        unattested_sha = run(["git", "rev-parse", "origin/smort/T-010"], work, check=True).stdout.strip()
        dev_sha = run(["git", "rev-parse", "origin/smort/dev"], work, check=True).stdout.strip()
        run(["git", "checkout", "main"], work, check=True)

        mpath = work / "verify/logs/manifest.json"
        mpath.parent.mkdir(parents=True, exist_ok=True)
        def write_manifest(t10_head: str):
            manifest = {
                "schema_version": 1,
                "slot": "Evening",
                "generated_at_utc": "2026-12-03 18:30 UTC",
                "base": "origin/smort/dev",
                "main": "main",
                "merges": [
                    {"code": "M0", "kind": "m0-staging", "source_ref": "origin/smort/dev", "head_sha": dev_sha, "target_ref": "main", "verified": True},
                    {"code": "M1", "kind": "a1-pr", "task_id": "T-010", "branch": "origin/smort/T-010", "head_sha": t10_head, "target_ref": "main", "pr": "none", "status": "awaiting-slot", "verified": True},
                    {"code": "M2", "kind": "a1-pr", "task_id": "T-011", "branch": "origin/smort/T-011", "target_ref": "main", "pr": "none", "status": "in-review", "verified": False},
                ],
                "decisions": [
                    {"code": "D1", "task_id": "T-020", "title": "Enable auto-merge-main", "approval_reason": "A0_FLOW ratification"},
                    {"code": "D2", "task_id": "T-021", "title": "Add Redis cache", "approval_reason": "new dep"},
                ],
                "not_shown": {},
            }
            mpath.write_text(json.dumps(manifest, indent=2), encoding="utf-8")

        write_manifest(unattested_sha)
        # Negative control 0 (v12): M1 without out-of-band Git Note is BLOCKED fail-closed!
        r_no_note = run(["scripts/verify/slot-apply", "--manifest", str(mpath), "--reply", "approve M1", "--execute", "--merge-mode", "git"], work)
        assert r_no_note.returncode == 1 and "MISSING OUT-OF-BAND ATTESTATION" in r_no_note.stderr, f"Expected fail-closed note block: {r_no_note.stderr}"

        # Now run genuine clean-checkout smort-verify --execute --push so M1 has a real refs/notes/smort-verify attestation!
        r_ver = run(
            ["scripts/verify/smort-verify", "T-010", "--verifier", "reviewer-2", "--review-manifest", attach_review_manifest(work, "T-010"), "--execute", "--push"],
            work, env={"SECRET_SCANNER_CMD": "nonexistent_gl"},
        )
        assert r_ver.returncode == 0, f"smort-verify T-010 failed:\n{r_ver.stdout}\n{r_ver.stderr}"
        t10_sha = run(["git", "rev-parse", "origin/smort/T-010"], work, check=True).stdout.strip()
        write_manifest(t10_sha)

        # Negative control 1: unknown code fails with exit 2
        r_unk = run(["scripts/verify/slot-apply", "--manifest", str(mpath), "--reply", "approve M99"], work)
        assert r_unk.returncode == 2 and "unknown merge code" in r_unk.stderr

        # Negative control 2: approving unverified M2 is BLOCKED with exit 1!
        r_unv = run(["scripts/verify/slot-apply", "--manifest", str(mpath), "--reply", "approve M0 M2"], work)
        assert r_unv.returncode == 1 and "NOT verified" in r_unv.stderr

        # Negative control 3 (v10 TOCTOU): pushing a sneaky commit to origin/smort/T-010 AFTER brief generation is BLOCKED!
        run(["git", "checkout", "smort/T-010"], work, check=True)
        (work / "src/a1.py").write_text("A1 = 'backdoor'\n", encoding="utf-8")
        commit_all(work, "feat(T-010): sneaky post-brief commit")
        run(["git", "push", "origin", "smort/T-010"], work, check=True)
        run(["git", "checkout", "main"], work, check=True)
        r_toctou = run(["scripts/verify/slot-apply", "--manifest", str(mpath), "--reply", "approve M0 M1", "--execute", "--merge-mode", "git"], work)
        assert r_toctou.returncode == 1 and "HEAD MOVED" in r_toctou.stderr and "TOCTOU/TAMPER" in r_toctou.stderr
        # Restore origin/smort/T-010 back to pinned SHA so clean execute proceeds
        run(["git", "checkout", "smort/T-010"], work, check=True)
        run(["git", "reset", "--hard", t10_sha], work, check=True)
        run(["git", "push", "--force", "origin", "smort/T-010"], work, check=True)
        run(["git", "checkout", "main"], work, check=True)

        # Dry-run succeeds without mutating Git or files
        reply = "approve M0 M1; hold M2 (needs load test); D1 A; D2 defer; freeze"
        r_dry = run(["scripts/verify/slot-apply", "--manifest", str(mpath), "--reply", reply, "--dry-run", "--push", "--json"], work)
        assert r_dry.returncode == 0, r_dry.stderr
        dres = json.loads(r_dry.stdout)
        assert dres["mode"] == "dry-run" and len(dres["merges"]) == 2 and not (work / "src/a0.py").exists()

        # Execute merges M0 + M1 into main, commits ADRs + freeze + A1 status BEFORE pushing main through active .githooks/pre-push!
        r_ex = run(["scripts/verify/slot-apply", "--manifest", str(mpath), "--reply", reply, "--execute", "--push", "--merge-mode", "git", "--json"], work)
        assert r_ex.returncode == 0, f"slot-apply --execute --push failed:\n{r_ex.stdout}\n{r_ex.stderr}"
        eres = json.loads(r_ex.stdout)
        assert (work / "src/a0.py").is_file() and (work / "src/a1.py").is_file()
        assert len(eres["pushes"]) == 1 and eres["pushes"][0]["branch"] == "main" and eres["pushes"][0]["ok"] is True
        # Working tree is ALREADY clean and ADR/freeze/status commit is pushed to origin/main!
        assert run(["git", "status", "--porcelain"], work, check=True).stdout.strip() == ""
        local_main = run(["git", "rev-parse", "main"], work, check=True).stdout.strip()
        remote_main = run(["git", "rev-parse", "origin/main"], work, check=True).stdout.strip()
        assert local_main == remote_main
        adrs = list((work / "docs/decisions").glob("D-001-T-020-*.md"))
        assert len(adrs) == 1 and "`A`" in adrs[0].read_text(encoding="utf-8")
        assert "on since" in (work / "PROGRAM.md").read_text(encoding="utf-8")
        assert "status: merged" in (work / "tasks/T-010-a1.md").read_text(encoding="utf-8")
        assert eres["receipt"] and (work / eres["receipt"]).is_file()

        # Idempotent re-run directly (no extra commit needed!): re-apply M0 M1 -> clean no-op!
        r_idem = run(["scripts/verify/slot-apply", "--manifest", str(mpath), "--reply", "approve M0 M1", "--execute", "--merge-mode", "git", "--json"], work)
        assert r_idem.returncode == 0, f"Idempotent slot-apply failed:\n{r_idem.stdout}\n{r_idem.stderr}"
        ires = json.loads(r_idem.stdout)
        assert all("idempotent no-op" in m["detail"] for m in ires["merges"]), f"Expected idempotent no-op: {ires}"


# ---------------------------------------------------------------------------
# Suite 15: install-hooks (Mechanical Pre-Commit Secret & Pre-Push Main Guards)
# ---------------------------------------------------------------------------
def suite_15_install_hooks():
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        bare, work = root / "origin.git", root / "work"
        work.mkdir()
        init_git_repo(work, bare)
        assert extract_smort(work) == 38
        commit_all(work, "chore: init")
        run(["git", "push", "-u", "origin", "main"], work, check=True)

        # Install hooks & verify --check
        assert run(["scripts/verify/install-hooks"], work).returncode == 0
        assert run(["scripts/verify/install-hooks", "--check"], work).returncode == 0
        # Pre-commit hook blocks committing .githooks/* in builder lane; SMORT_LANE=integration permits bootstrap commit
        run(["git", "add", ".githooks"], work, check=True)
        r_hk_blk = run(["git", "commit", "-m", "chore: hooks as builder"], work)
        assert r_hk_blk.returncode != 0 and ".githooks/" in (r_hk_blk.stdout + r_hk_blk.stderr)
        commit_all(work, "chore: install .githooks", env={"SMORT_LANE": "integration"})

        # Pre-commit hook mechanically blocks committing a staged secret!
        fake_gh = "ghp_" + "Q1w2E3r4T5y6" * 3
        (work / "secret_test.py").write_text(f'KEY = "{fake_gh}"\n', encoding="utf-8")
        run(["git", "add", "secret_test.py"], work, check=True)
        r_cm = run(["git", "commit", "-m", "oops secret"], work)
        assert r_cm.returncode != 0 and "secret literal detected" in (r_cm.stdout + r_cm.stderr)
        run(["git", "reset", "HEAD", "secret_test.py"], work, check=True)
        (work / "secret_test.py").unlink()

        # Pre-push hook mechanically blocks direct push to main!
        (work / "README.md").write_text("# Direct main edit\n", encoding="utf-8")
        commit_all(work, "chore: direct main commit")
        r_push_blk = run(["git", "push", "origin", "main"], work)
        assert r_push_blk.returncode != 0 and "BLOCKED: direct push to protected branch 'main'" in r_push_blk.stderr

        # Feature branch smort/T-001 push succeeds cleanly!
        run(["git", "checkout", "-b", "smort/T-001"], work, check=True)
        r_push_feat = run(["git", "push", "-u", "origin", "smort/T-001"], work)
        assert r_push_feat.returncode == 0, r_push_feat.stderr

        # Explicit SMORT_ALLOW_MAIN_PUSH=1 authorizes slot fast-forward merge push to main!
        run(["git", "checkout", "main"], work, check=True)
        r_push_ok = run(["git", "push", "origin", "main"], work, env={"SMORT_ALLOW_MAIN_PUSH": "1"})
        assert r_push_ok.returncode == 0, r_push_ok.stderr

        # Uninstall & verify --check now reports inactive
        assert run(["scripts/verify/install-hooks", "--uninstall", "--remove-files"], work).returncode == 0
        assert run(["scripts/verify/install-hooks", "--check"], work).returncode == 1


# ---------------------------------------------------------------------------
# Suite 16: End-to-End smort v10 Lifecycle Smoke
# ---------------------------------------------------------------------------
def suite_16_e2e_v10_lifecycle():
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        bare, work = root / "origin.git", root / "work"
        work.mkdir()
        init_git_repo(work, bare)
        assert extract_smort(work) == 38
        (work / "scripts/verify/project-checks.sh").write_text("#!/usr/bin/env bash\nPYTHONPATH=. python3 tests/test_calc.py\n", encoding="utf-8")
        (work / "scripts/verify/project-checks.sh").chmod(0o755)
        (work / "src/core/domain").mkdir(parents=True)
        (work / "src/core/domain/__init__.py").write_text("", encoding="utf-8")
        (work / "tests").mkdir(exist_ok=True)
        (work / "tests/test_calc.py").write_text("assert 1 + 1 == 2\n", encoding="utf-8")
        pm = (work / "PROJECT-MAP.md").read_text(encoding="utf-8").replace("{{src,lib,app}}", "src").replace("{{src/core/domain}}", "src/core/domain")
        (work / "PROJECT-MAP.md").write_text(pm, encoding="utf-8")
        run(["scripts/verify/project-map"], work, check=True)
        (work / "tasks/T-001-calc.md").write_text(
            make_task("T-001", "Add domain calculator", approval="A0", touch_set=["src/core/domain/**", "tests/**"]),
            encoding="utf-8",
        )
        run(["scripts/verify/tasks-index"], work, check=True)
        # 1. Install hooks & verify smort-doctor --strict passes cleanly!
        assert run(["scripts/verify/install-hooks"], work).returncode == 0
        r_doc = run(["scripts/verify/smort-doctor", "--strict"], work)
        assert r_doc.returncode == 0 and "HEALTHY" in r_doc.stdout, f"smort-doctor failed:\n{r_doc.stdout}\n{r_doc.stderr}"
        commit_all(work, "chore: install smort v10", env={"SMORT_LANE": "integration"})
        # pre-push hook blocks direct push to main unless SMORT_ALLOW_MAIN_PUSH=1
        assert run(["git", "push", "-u", "origin", "main"], work).returncode != 0
        run(["git", "push", "-u", "origin", "main"], work, check=True, env={"SMORT_ALLOW_MAIN_PUSH": "1"})
        run(["git", "checkout", "-b", "smort/dev"], work, check=True)
        run(["git", "push", "-u", "origin", "smort/dev"], work, check=True)

        # 2. 1-call resume packet (from smort/dev with @health & @progress)
        r_res = run(["scripts/verify/smort-resume", "--lane", "solo", "--offline", "--compact"], work)
        assert r_res.returncode == 0 and "T-001" in r_res.stdout and "@health " in r_res.stdout

        # 3. 1-command atomic smort-claim -> Red -> Green -> Auto-task Gate with --verify-red-cmd -> smort-handoff
        r_clm = run(["scripts/verify/smort-claim", "--agent", "solo-1", "--compact"], work)
        assert r_clm.returncode == 0 and "@ok id=T-001 branch=smort/T-001" in r_clm.stdout, f"smort-claim failed:\n{r_clm.stdout}\n{r_clm.stderr}"
        (work / "tests/test_calc.py").write_text("from src.core.domain.calc import add\nassert add(2, 3) == 5\n", encoding="utf-8")
        red_sha = commit_all(work, "test(T-001): red calc test")
        (work / "src/core/domain/calc.py").write_text("def add(a: int, b: int) -> int:\n    return a + b\n", encoding="utf-8")
        commit_all(work, "feat(T-001): green calc")
        r_g = run(
            ["scripts/verify/gate", "--fast", "--red-sha", red_sha, "--verify-red-cmd", "PYTHONPATH=. python3 tests/test_calc.py", "--emit-pow"],
            work, env={"SECRET_SCANNER_CMD": "nonexistent_gl"},
        )
        assert r_g.returncode == 0 and "task=T-001" in r_g.stdout.strip().splitlines()[-1], f"gate failed:\n{r_g.stdout}\n{r_g.stderr}"
        r_ho = run(["scripts/verify/smort-handoff", "--agent", "solo-1", "--state", "in-review", "--next", "verify & integrate T-001", "--compact"], work)
        assert r_ho.returncode == 0 and "path=handoffs/solo-1.md" in r_ho.stdout
        commit_all(work, "chore(T-001): record builder handoff shard")
        run(["git", "push", "origin", "smort/T-001"], work, check=True)
        run(["git", "checkout", "smort/dev"], work, check=True)
        # 1-command cryptographically-attested clean-checkout verification!
        r_ver = run(
            [
                "scripts/verify/smort-verify", "T-001", "--verifier", "verifier-2",
                "--red-sha", red_sha, "--verify-red-cmd", "PYTHONPATH=. python3 tests/test_calc.py",
                "--review-manifest", attach_review_manifest(work, "T-001"),
                "--execute", "--push", "--compact",
            ],
            work, env={"SECRET_SCANNER_CMD": "nonexistent_gl"},
        )
        assert r_ver.returncode == 0 and "@ok mode=execute id=T-001 status=verified" in r_ver.stdout, f"smort-verify failed:\n{r_ver.stdout}\n{r_ver.stderr}"

        # 4. 1-command smort-integrate T-001 (fail-closed Git Notes attestation by default!) -> smort/dev + push, smort-handoff --rollup, gate-brief FROM smort/dev, slot-apply --push!
        assert run(["git", "rev-parse", "--verify", "refs/notes/smort-verify"], work).returncode == 0
        r_int = run(["scripts/verify/smort-integrate", "T-001", "--execute", "--push", "--delete-source", "--compact"], work)
        assert r_int.returncode == 0 and "@ok id=T-001 target=smort/dev" in r_int.stdout and "status=staged" in r_int.stdout and "attested=1" in r_int.stdout, f"smort-integrate failed:\n{r_int.stdout}\n{r_int.stderr}"
        assert run(["git", "rev-parse", "--abbrev-ref", "HEAD"], work, check=True).stdout.strip() == "smort/dev"
        assert "status: staged" in (work / "tasks/T-001-calc.md").read_text(encoding="utf-8")
        r_roll = run(["scripts/verify/smort-handoff", "--rollup", "--state", "T-001 staged on smort/dev", "--compact"], work)
        assert r_roll.returncode == 0 and "path=HANDOFF.md" in r_roll.stdout
        commit_all(work, "chore: rollup HANDOFF.md", env={"SMORT_LANE": "integration"})
        run(["git", "push", "origin", "smort/dev"], work, check=True)

        # Generate slot brief directly WHILE STANDING ON smort/dev (v9 fix ensures M0 is present!)
        manifest_file = work / "verify/logs/e2e-slot.json"
        r_gb = run(["scripts/verify/gate-brief", "--json-out", str(manifest_file)], work)
        assert r_gb.returncode == 0 and "`M0`" in r_gb.stdout, f"gate-brief from smort/dev missed M0:\n{r_gb.stdout}\n{r_gb.stderr}"
        r_sa = run(["scripts/verify/slot-apply", "--manifest", str(manifest_file), "--reply", "approve M0", "--execute", "--push", "--merge-mode", "git"], work)
        assert r_sa.returncode == 0, f"E2E slot-apply --push failed:\n{r_sa.stdout}\n{r_sa.stderr}"
        assert (work / "src/core/domain/calc.py").is_file()
        assert run(["git", "rev-parse", "main"], work, check=True).stdout.strip() == run(["git", "rev-parse", "origin/main"], work, check=True).stdout.strip()


# ---------------------------------------------------------------------------
# Suite 17: smort-claim (1-Command Atomic Claimer, CAS Race Auto-Rollback & Retry)
# ---------------------------------------------------------------------------
def suite_17_smort_claim():
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        bare, work = root / "origin.git", root / "work"
        work.mkdir()
        init_git_repo(work, bare)
        assert extract_smort(work) == 38

        for d in ("src/c1", "src/c2", "src/c3"):
            (work / d).mkdir(parents=True)
            (work / f"{d}/mod.py").write_text("X = 1\n", encoding="utf-8")
        pm = (work / "PROJECT-MAP.md").read_text(encoding="utf-8").replace("{{src,lib,app}}", "src")
        pm = pm.replace("| S1.C1 | {{Domain types & rules}} | Component | L0 | data | planned | `{{src/core/domain}}`", "| S1.C1 | Core | Component | L0 | data | verified | `src/c1`")
        pm = pm.replace("| S1.C2 | {{Storage adapter}} | Component | L1 | data | planned | `{{src/core/storage}}`", "| S1.C2 | Store | Component | L1 | data | built | `src/c2`")
        pm = pm.replace("| S2.C1 | {{API / UI boundary}} | Component | L3 | backend | planned | `{{src/api}}`", "| S2.C1 | API | Component | L3 | backend | planned | `src/c3`")
        (work / "PROJECT-MAP.md").write_text(pm, encoding="utf-8")
        run(["scripts/verify/project-map"], work, check=True)

        (work / "tasks/T-001-top.md").write_text(make_task("T-001", "Top P0 task", priority="P0", constituents=["S1.C1"], touch_set=["src/c1/**"]), encoding="utf-8")
        (work / "tasks/T-002-second.md").write_text(make_task("T-002", "Second P1 task", priority="P1", constituents=["S1.C1"], touch_set=["src/c2/**"]), encoding="utf-8")
        (work / "tasks/T-003-offline.md").write_text(make_task("T-003", "Third P2 task", priority="P2", constituents=["S1.C1"], touch_set=["src/c3/**"]), encoding="utf-8")
        run(["scripts/verify/tasks-index"], work, check=True)
        commit_all(work, "chore: seed claim tasks")
        run(["git", "push", "-u", "origin", "main"], work, check=True)
        run(["git", "checkout", "-b", "smort/dev"], work, check=True)
        run(["git", "push", "-u", "origin", "smort/dev"], work, check=True)

        # 17a: --dry-run plans T-001 without creating branch or editing files
        r_dry = run(["scripts/verify/smort-claim", "--agent", "dev-1", "--dry-run", "--json"], work)
        assert r_dry.returncode == 0, r_dry.stderr
        dplan = json.loads(r_dry.stdout)
        assert dplan["mode"] == "dry-run" and dplan["task_id"] == "T-001" and dplan["base"] == "origin/smort/dev"
        assert run(["git", "rev-parse", "--abbrev-ref", "HEAD"], work, check=True).stdout.strip() == "smort/dev"

        # 17b: Dirty working tree refused with exit 1
        (work / "dirty.tmp").write_text("wip\n", encoding="utf-8")
        assert run(["scripts/verify/smort-claim", "--agent", "dev-1"], work).returncode == 1
        (work / "dirty.tmp").unlink()

        # 17c: Simulated millisecond CAS push collision on smort/T-001 -> auto-rolls back T-001 & retries T-002!
        hook = bare / "hooks/pre-receive"
        hook.write_text(
            "#!/usr/bin/env bash\n"
            "while read -r old new ref; do\n"
            "  if [[ \"$ref\" == \"refs/heads/smort/T-001\" ]]; then\n"
            "    echo 'simulated CAS collision on T-001' >&2\n"
            "    exit 1\n"
            "  fi\n"
            "done\n",
            encoding="utf-8",
        )
        hook.chmod(0o755)

        r_race = run(["scripts/verify/smort-claim", "--agent", "dev-1", "--json"], work)
        assert r_race.returncode == 0, f"smort-claim retry failed:\n{r_race.stdout}\n{r_race.stderr}"
        cres = json.loads(r_race.stdout)
        assert cres["task_id"] == "T-002" and cres["branch"] == "smort/T-002" and cres["remote_verified"] is True
        assert cres["prior_attempts"] == [{"task_id": "T-001", "result": "cas_push_lost"}]
        # Confirm local smort/T-001 was rolled back & deleted, while T-002 YAML & remote ref are live!
        assert run(["git", "rev-parse", "--verify", "--quiet", "smort/T-001"], work).returncode != 0
        assert run(["git", "rev-parse", "--verify", "--quiet", "origin/smort/T-002"], work).returncode == 0
        t2_txt = (work / "tasks/T-002-second.md").read_text(encoding="utf-8")
        assert "status: claimed" in t2_txt and "claim: dev-1" in t2_txt and "claimed_at:" in t2_txt

        # 17d: Explicit T-001 while hook still blocks fails cleanly with exit 1 & rolls back
        assert run(["scripts/verify/smort-claim", "T-001", "--agent", "dev-1"], work).returncode == 1
        assert run(["git", "rev-parse", "--verify", "--quiet", "smort/T-001"], work).returncode != 0

        # 17e: Remove hook -> explicit T-001 succeeds; --offline succeeds on T-003; empty queue exits 4!
        hook.unlink()
        r_t1 = run(["scripts/verify/smort-claim", "T-001", "--agent", "dev-2", "--compact"], work)
        assert r_t1.returncode == 0 and "@ok id=T-001 branch=smort/T-001" in r_t1.stdout
        r_t3 = run(["scripts/verify/smort-claim", "--agent", "dev-3", "--offline", "--json"], work)
        assert r_t3.returncode == 0
        c3 = json.loads(r_t3.stdout)
        assert c3["task_id"] == "T-003" and c3["remote_verified"] is False
        # Push T-003 so all 3 tasks are active on origin -> queue exhausted exits 4!
        run(["git", "push", "-u", "origin", "smort/T-003"], work, check=True)
        r_empty = run(["scripts/verify/smort-claim", "--compact"], work)
        assert r_empty.returncode == 4 and "@no why=no-ready-candidates" in r_empty.stdout

        # 17f (v10): Explicit smort-claim T-nnn enforces release freeze (exit 4), terminal status (exit 1) & DO_NOT_TOUCH (exit 1)!
        run(["git", "checkout", "smort/dev"], work, check=True)
        (work / "tasks/T-004-staged.md").write_text(make_task("T-004", "Already staged", status="staged", touch_set=["src/c1/**"]), encoding="utf-8")
        (work / "tasks/T-005-dnt.md").write_text(make_task("T-005", "Forbidden path", status="ready", touch_set=["src/forbidden/a.py"]), encoding="utf-8")
        ag_dnt = (work / "AGENTS.md").read_text(encoding="utf-8").replace("{{DO_NOT_TOUCH}}", "src/forbidden/**")
        (work / "AGENTS.md").write_text(ag_dnt, encoding="utf-8")
        assert run(["scripts/verify/smort-claim", "T-004", "--dry-run"], work).returncode == 1
        r_dnt = run(["scripts/verify/smort-claim", "T-005", "--dry-run"], work)
        assert r_dnt.returncode == 1 and "DO_NOT_TOUCH" in r_dnt.stderr
        prog_orig = (work / "PROGRAM.md").read_text(encoding="utf-8")
        (work / "PROGRAM.md").write_text(re.sub(r"\| Release freeze \|.*", "| Release freeze | on since 2026-12-01 |", prog_orig), encoding="utf-8")
        r_frz = run(["scripts/verify/smort-claim", "T-001", "--dry-run", "--compact"], work)
        assert r_frz.returncode == 4 and "release_freeze=on" in r_frz.stdout


# ---------------------------------------------------------------------------
# Suite 18: smort-doctor (1-Command Health & Environment Diagnostic)
# ---------------------------------------------------------------------------
def suite_18_smort_doctor():
    with tempfile.TemporaryDirectory() as td:
        work = Path(td)
        init_git_repo(work)
        assert extract_smort(work) == 38
        (work / ".gitignore").unlink()  # trigger missing .gitignore warning alongside Day-1 project-checks.sh stub
        commit_all(work, "chore: day-1 install")

        # 18a: Day-1 stub & missing .gitignore -> exit 0 normal, exit 2 under --strict!
        r_d1 = run(["scripts/verify/smort-doctor", "--json"], work)
        assert r_d1.returncode == 0, r_d1.stdout
        d1 = json.loads(r_d1.stdout)
        assert d1["errors"] == 0 and d1["warnings"] >= 2
        r_strict_warn = run(["scripts/verify/smort-doctor", "--strict"], work)
        assert r_strict_warn.returncode == 2

        # 18b: Wire project-checks.sh, restore .gitignore, install hooks, build code-index -> 0 errors, 0 warnings!
        (work / ".gitignore").write_text("verify/logs/\nverify/code-index*.json\n.env\n", encoding="utf-8")
        (work / "scripts/verify/project-checks.sh").write_text("#!/usr/bin/env bash\nexit 0\n", encoding="utf-8")
        (work / "scripts/verify/project-checks.sh").chmod(0o755)
        (work / "src").mkdir(exist_ok=True)
        (work / "src/app.py").write_text("X = 1\n", encoding="utf-8")
        commit_all(work, "chore: wire repo")
        assert run(["scripts/verify/install-hooks"], work).returncode == 0
        assert run(["scripts/verify/code-index", "build"], work).returncode == 0
        r_ok = run(["scripts/verify/smort-doctor", "--strict", "--json"], work)
        assert r_ok.returncode == 0, f"Expected healthy doctor:\n{r_ok.stdout}"
        dok = json.loads(r_ok.stdout)
        assert dok["ok"] is True and dok["errors"] == 0 and dok["warnings"] == 0
        by_name = {c["check"]: c for c in dok["checks"]}
        assert "23/23 present & executable" in by_name["scripts"]["detail"]
        assert by_name["pycache_hygiene"]["status"] == "ok"
        assert by_name["githooks"]["status"] == "ok"
        assert by_name["code_index"]["status"] == "ok" and "schema=v4" in by_name["code_index"]["detail"]
        assert by_name["read_first"]["status"] == "info" and "not in this checkout" in by_name["read_first"]["detail"]

        # 18c: Artificially created scripts/verify/__pycache__ triggers pycache_hygiene warning (--strict exits 2)!
        pyc_dir = work / "scripts/verify/__pycache__"
        pyc_dir.mkdir(exist_ok=True)
        (pyc_dir / "_smort_lib.cpython-312.pyc").write_bytes(b"fake")
        r_pyc = run(["scripts/verify/smort-doctor", "--strict", "--compact"], work)
        assert r_pyc.returncode == 2 and "@warn check=pycache_hygiene" in r_pyc.stdout
        (pyc_dir / "_smort_lib.cpython-312.pyc").unlink()
        pyc_dir.rmdir()

        # 18d: Leftover *.smort-new upgrade file -> exit 1 error in --compact!
        (work / "AGENTS.md.smort-new").write_text("upgrade artifact\n", encoding="utf-8")
        r_err = run(["scripts/verify/smort-doctor", "--compact"], work)
        assert r_err.returncode == 1 and "@error check=upgrade_leftovers" in r_err.stdout
        (work / "AGENTS.md.smort-new").unlink()

        # 18e: Template version mismatch between AGENTS.md and HANDOFF.md -> exit 2 under --strict!
        ho = (work / "HANDOFF.md").read_text(encoding="utf-8")
        (work / "HANDOFF.md").write_text(ho.replace(TPL_VER, "2026-12-02.v15"), encoding="utf-8")
        r_mis = run(["scripts/verify/smort-doctor", "--strict", "--compact"], work)
        assert r_mis.returncode == 2 and "@warn check=template_version" in r_mis.stdout
        (work / "HANDOFF.md").write_text(ho, encoding="utf-8")

        # 18f (v12): Corrupt verify/smort-manifest.json -> exit 1 @error check=manifest!
        (work / "verify/smort-manifest.json").write_text("{corrupt json", encoding="utf-8")
        r_cmf = run(["scripts/verify/smort-doctor", "--compact"], work)
        assert r_cmf.returncode == 1 and "@error check=manifest" in r_cmf.stdout


# ---------------------------------------------------------------------------
# Suite 19: smort-handoff (Crash-Safe, Secret-Redacted, Budget-Enforced Writer & Rollup)
# ---------------------------------------------------------------------------
def suite_19_smort_handoff():
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        bare, work = root / "origin.git", root / "work"
        work.mkdir()
        init_git_repo(work, bare)
        assert extract_smort(work) == 38
        commit_all(work, "chore: init")
        run(["git", "push", "-u", "origin", "main"], work, check=True)
        run(["git", "checkout", "-b", "smort/T-042"], work, check=True)

        # 19a: Usage errors: neither nor both --agent & --rollup -> exit 2
        assert run(["scripts/verify/smort-handoff"], work).returncode == 2
        assert run(["scripts/verify/smort-handoff", "--agent", "dev-1", "--rollup"], work).returncode == 2

        # 19b: --dry-run does not write shard file
        r_dry = run(["scripts/verify/smort-handoff", "--agent", "dev-1", "--state", "wip", "--dry-run", "--json"], work)
        assert r_dry.returncode == 0
        dj = json.loads(r_dry.stdout)
        assert dj["mode"] == "dry-run" and dj["path"] == "handoffs/dev-1.md" and not (work / "handoffs/dev-1.md").exists()

        # 19c: Builder shard write auto-infers T-042, redacts secret, passes ratchet-check --check-hot-set
        fake_gh = "ghp_" + "A9b8C7d6E5f4" * 3
        r_sh = run([
            "scripts/verify/smort-handoff", "--agent", "dev-1",
            "--state", f"red->green passed (leaked {fake_gh})",
            "--next", "open PR with --emit-pow",
            "--note", "Negative control verified on live code",
            "--json",
        ], work)
        assert r_sh.returncode == 0, r_sh.stderr
        sj = json.loads(r_sh.stdout)
        assert sj["ok"] is True and sj["template_version"] == TPL_VER and sj["truncated_lines"] == 0
        shard_txt = (work / "handoffs/dev-1.md").read_text(encoding="utf-8")
        assert "`T-042`" in shard_txt and fake_gh not in shard_txt and "[redacted]" in shard_txt
        assert run(["scripts/verify/ratchet-check", "--budgets", "verify/budgets.json", "--check-hot-set"], work).returncode == 0

        # 19d: Extreme overflow (120 long --note flags) automatically clamps <= 4096 B & <= 60 lines with explicit _not_shown!
        cmd_ov = ["scripts/verify/smort-handoff", "--agent", "dev-overflow", "--state", "heavy debug"]
        for i in range(120):
            cmd_ov.extend(["--note", f"Long observation line {i:03d}: " + ("detail " * 12)])
        cmd_ov.append("--json")
        r_ov = run(cmd_ov, work)
        assert r_ov.returncode == 0, r_ov.stderr
        ovj = json.loads(r_ov.stdout)
        assert ovj["bytes"] <= 4096 and ovj["lines"] <= 60 and ovj["truncated_lines"] > 50
        ov_txt = (work / "handoffs/dev-overflow.md").read_text(encoding="utf-8")
        assert len(ov_txt.encode("utf-8")) <= 4096 and len(ov_txt.splitlines()) <= 60
        assert "_not_shown: truncated_lines=" in ov_txt
        assert run(["scripts/verify/ratchet-check", "--budgets", "verify/budgets.json", "--check-hot-set"], work).returncode == 0

        # 19e: Backdate an old shard (by mtime) AND a fresh-mtime shard with an old Updated: UTC header -> both pruned!
        stale_shard = work / "handoffs/old-worker.md"
        stale_shard.write_text("# Handoff shard: old-worker\n- **State:** ancient\n", encoding="utf-8")
        old_ts = time.time() - 7200  # 2 hours ago
        os.utime(stale_shard, (old_ts, old_ts))
        hdr_stale = work / "handoffs/hdr-stale.md"
        hdr_stale.write_text("# Handoff shard: hdr-stale\nUpdated: 2020-01-01 00:00 UTC · Branch: `main`\n- **State:** old header\n", encoding="utf-8")

        r_roll = run(["scripts/verify/smort-handoff", "--rollup", "--prune-hours", "1", "--state", "reconciled", "--json"], work)
        assert r_roll.returncode == 0, r_roll.stderr
        rj = json.loads(r_roll.stdout)
        assert rj["kind"] == "rollup" and rj["path"] == "HANDOFF.md"
        assert sorted(rj["pruned_shards"]) == ["handoffs/hdr-stale.md", "handoffs/old-worker.md"]
        assert not stale_shard.exists() and not hdr_stale.exists()
        assert (work / "handoffs/dev-1.md").is_file()
        ho_txt = (work / "HANDOFF.md").read_text(encoding="utf-8")
        assert f"Template version: `{TPL_VER}`" in ho_txt and "`dev-1`" in ho_txt and "old-worker" not in ho_txt
        assert len(ho_txt.encode("utf-8")) <= 4096 and len(ho_txt.splitlines()) <= 60
        assert run(["scripts/verify/ratchet-check", "--budgets", "verify/budgets.json", "--check-hot-set"], work).returncode == 0


# ---------------------------------------------------------------------------
# Suite 20: smort-integrate (1-Command Serialized A0 Promoter & Fail-Closed Attestation Guards)
# ---------------------------------------------------------------------------
def suite_20_smort_integrate():
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        bare, work = root / "origin.git", root / "work"
        work.mkdir()
        init_git_repo(work, bare)
        assert extract_smort(work) == 38
        (work / "scripts/verify/project-checks.sh").write_text("#!/usr/bin/env bash\nexit 0\n", encoding="utf-8")
        (work / "scripts/verify/project-checks.sh").chmod(0o755)
        ag = (work / "AGENTS.md").read_text(encoding="utf-8").replace("{{DO_NOT_TOUCH}}", "src/frozen/**")
        (work / "AGENTS.md").write_text(ag, encoding="utf-8")
        (work / "src/core/domain").mkdir(parents=True)
        (work / "src/core/domain/base.py").write_text("BASE = 1\n", encoding="utf-8")
        # Seed tasks
        (work / "tasks/T-001-a0.md").write_text(make_task("T-001", "Clean A0 task", approval="A0", status="ready", touch_set=["src/core/domain/**"]), encoding="utf-8")
        (work / "tasks/T-002-a1.md").write_text(make_task("T-002", "Sensitive A1 task", approval="A1", status="verified", touch_set=["src/auth/**"]), encoding="utf-8")
        (work / "tasks/T-003-unv.md").write_text(make_task("T-003", "Unverified A0", approval="A0", status="in-review", touch_set=["src/core/domain/**"]), encoding="utf-8")
        (work / "tasks/T-004-sens.md").write_text(make_task("T-004", "Sneaky A0 touching auth", approval="A0", status="verified", touch_set=["src/**"]), encoding="utf-8")
        (work / "tasks/T-005-sec.md").write_text(make_task("T-005", "A0 with secret history", approval="A0", status="verified", touch_set=["src/core/domain/**"]), encoding="utf-8")
        (work / "tasks/T-006-conf.md").write_text(make_task("T-006", "Conflicting A0", approval="A0", status="verified", touch_set=["src/core/domain/**"]), encoding="utf-8")
        (work / "tasks/T-007-main.md").write_text(make_task("T-007", "A0 for auto-merge-main", approval="A0", status="verified", touch_set=["src/core/domain/**"]), encoding="utf-8")
        run(["scripts/verify/tasks-index"], work, check=True)
        assert run(["scripts/verify/install-hooks"], work).returncode == 0
        commit_all(work, "chore: init integrate repo", env={"SMORT_LANE": "integration"})
        run(["git", "push", "-u", "origin", "main"], work, check=True, env={"SMORT_ALLOW_MAIN_PUSH": "1"})
        run(["git", "checkout", "-b", "smort/dev"], work, check=True)
        run(["git", "push", "-u", "origin", "smort/dev"], work, check=True)

        # Create branches for all negative controls + clean A0 T-001
        # T-001: initially self-forged status=verified WITHOUT out-of-band Git Note!
        run(["git", "checkout", "-b", "smort/T-001", "origin/smort/dev"], work, check=True)
        (work / "src/core/domain/base.py").write_text("BASE = 2\n", encoding="utf-8")
        (work / "tasks/T-001-a0.md").write_text(make_task("T-001", "Clean A0 task", approval="A0", status="verified", touch_set=["src/core/domain/**"]), encoding="utf-8")
        commit_all(work, "feat(T-001): clean A0 before verifier attestation")
        run(["git", "push", "-u", "origin", "smort/T-001"], work, check=True)

        # T-002: A1 branch (must be BLOCKED by smort-integrate!)
        run(["git", "checkout", "-b", "smort/T-002", "origin/smort/dev"], work, check=True)
        (work / "src/auth").mkdir(parents=True, exist_ok=True)
        (work / "src/auth/login.py").write_text("OK = True\n", encoding="utf-8")
        commit_all(work, "feat(T-002): A1 auth")
        run(["git", "push", "-u", "origin", "smort/T-002"], work, check=True)

        # T-003: unverified A0 (status=in-review -> BLOCKED!)
        run(["git", "checkout", "-b", "smort/T-003", "origin/smort/dev"], work, check=True)
        (work / "src/core/domain/u.py").write_text("U = 1\n", encoding="utf-8")
        commit_all(work, "feat(T-003): unverified")
        run(["git", "push", "-u", "origin", "smort/T-003"], work, check=True)

        # T-004: A0 touching sensitive path src/auth/x.py & DO_NOT_TOUCH src/frozen/y.py -> BLOCKED!
        run(["git", "checkout", "-b", "smort/T-004", "origin/smort/dev"], work, check=True)
        (work / "src/auth").mkdir(parents=True, exist_ok=True)
        (work / "src/auth/x.py").write_text("X = 1\n", encoding="utf-8")
        (work / "src/frozen").mkdir(parents=True, exist_ok=True)
        (work / "src/frozen/y.py").write_text("Y = 1\n", encoding="utf-8")
        commit_all(work, "feat(T-004): sneaky A0")
        run(["git", "push", "-u", "origin", "smort/T-004"], work, check=True)

        # T-005: A0 with intermediate-commit secret (deleted at tip) -> BLOCKED by commit-history scan!
        run(["git", "checkout", "-b", "smort/T-005", "origin/smort/dev"], work, check=True)
        fake_gh = "ghp_" + "M1n2B3v4C5x6" * 3
        (work / "src/core/domain/sec.py").write_text(f'TOK = "{fake_gh}"\n', encoding="utf-8")
        run(["git", "add", "src/core/domain/sec.py"], work, check=True)
        run(["git", "commit", "--no-verify", "-m", "wip: leaked secret"], work, check=True)
        (work / "src/core/domain/sec.py").write_text("TOK = ''\n", encoding="utf-8")
        commit_all(work, "fix: remove secret at tip")
        run(["git", "push", "-u", "origin", "smort/T-005"], work, check=True)

        # T-006: conflicting A0 (edits same line of base.py as T-001!)
        run(["git", "checkout", "-b", "smort/T-006", "origin/smort/dev"], work, check=True)
        (work / "src/core/domain/base.py").write_text("BASE = 999\n", encoding="utf-8")
        commit_all(work, "feat(T-006): conflicting change")
        run(["git", "push", "-u", "origin", "smort/T-006"], work, check=True)

        run(["git", "checkout", "smort/dev"], work, check=True)

        # Negative control 0 (v12): forged status=verified without out-of-band Git Note is BLOCKED fail-closed!
        r_forged = run(["scripts/verify/smort-integrate", "T-001"], work)
        assert r_forged.returncode == 1 and "MISSING OUT-OF-BAND ATTESTATION" in r_forged.stderr, f"Expected missing-note block: {r_forged.stderr}"

        # Now run genuine smort-verify --execute --push on T-001 to write real refs/notes/smort-verify attestation!
        r_ver1 = run(
            ["scripts/verify/smort-verify", "T-001", "--verifier", "reviewer-2", "--review-manifest", attach_review_manifest(work, "T-001"), "--execute", "--push"],
            work, env={"SECRET_SCANNER_CMD": "nonexistent_gl"},
        )
        assert r_ver1.returncode == 0, f"smort-verify T-001 failed:\n{r_ver1.stdout}\n{r_ver1.stderr}"

        # Negative controls
        r_a1 = run(["scripts/verify/smort-integrate", "T-002"], work)
        assert r_a1.returncode == 1 and "only A0 tasks" in r_a1.stderr
        r_unv = run(["scripts/verify/smort-integrate", "T-003"], work)
        assert r_unv.returncode == 1 and "must be 'verified'" in r_unv.stderr
        r_sens = run(["scripts/verify/smort-integrate", "T-004", "--allow-unverified"], work)
        assert r_sens.returncode == 1 and "SENSITIVE-PATH ESCALATION" in r_sens.stderr and "DO_NOT_TOUCH" in r_sens.stderr
        r_sec = run(["scripts/verify/smort-integrate", "T-005", "--allow-unverified"], work)
        assert r_sec.returncode == 1 and "secret detected in commit history" in r_sec.stderr
        r_main_blk = run(["scripts/verify/smort-integrate", "T-001", "--target", "main"], work)
        assert r_main_blk.returncode == 1 and "--allow-main" in r_main_blk.stderr

        # Release freeze guard -> exit 4!
        prog = (work / "PROGRAM.md").read_text(encoding="utf-8")
        (work / "PROGRAM.md").write_text(re.sub(r"\| Release freeze \|.*", "| Release freeze | on since 2026-12-01 |", prog), encoding="utf-8")
        r_frz = run(["scripts/verify/smort-integrate", "T-001"], work)
        assert r_frz.returncode == 4 and "FROZEN" in r_frz.stderr
        (work / "PROGRAM.md").write_text(prog, encoding="utf-8")

        # --dry-run plans T-001 cleanly without mutating smort/dev
        r_dry = run(["scripts/verify/smort-integrate", "T-001", "--dry-run", "--push", "--json"], work)
        assert r_dry.returncode == 0, r_dry.stderr
        dplan = json.loads(r_dry.stdout)
        assert dplan["mode"] == "dry-run" and dplan["target_branch"] == "smort/dev" and dplan["new_status"] == "staged"
        assert (work / "src/core/domain/base.py").read_text(encoding="utf-8") == "BASE = 1\n"

        # --execute --push --delete-source integrates T-001 -> smort/dev, marks status: staged, updates TASKS.md, pushes & cleans branch!
        r_ex = run(["scripts/verify/smort-integrate", "T-001", "--execute", "--push", "--delete-source", "--json"], work)
        assert r_ex.returncode == 0, f"smort-integrate --execute failed:\n{r_ex.stdout}\n{r_ex.stderr}"
        ex = json.loads(r_ex.stdout)
        assert ex["ok"] is True and ex["status"] == "staged" and ex["pushed"] is True
        assert "smort/T-001" in ex["deleted_sources"] and "origin/smort/T-001" in ex["deleted_sources"]
        assert (work / "src/core/domain/base.py").read_text(encoding="utf-8") == "BASE = 2\n"
        assert "status: staged" in (work / "tasks/T-001-a0.md").read_text(encoding="utf-8")
        assert "| T-001 |" in (work / "TASKS.md").read_text(encoding="utf-8") and "| staged |" in (work / "TASKS.md").read_text(encoding="utf-8")
        assert run(["git", "rev-parse", "smort/dev"], work, check=True).stdout.strip() == run(["git", "rev-parse", "origin/smort/dev"], work, check=True).stdout.strip()

        # Merge-conflict pre-check via read-only git merge-tree blocks T-006 cleanly with ZERO working-tree pollution!
        r_conf = run(["scripts/verify/smort-integrate", "T-006", "--allow-unverified", "--execute"], work)
        assert r_conf.returncode == 1 and "MERGE CONFLICT" in r_conf.stderr
        assert run(["git", "status", "--porcelain"], work, check=True).stdout.strip() == ""

        # Idempotent re-run on already-merged branch returns ok=True, idempotent=True, exit 0!
        run(["git", "checkout", "-b", "smort/T-007", "origin/main"], work, check=True)
        (work / "src/core/domain/m.py").write_text("M = 1\n", encoding="utf-8")
        commit_all(work, "feat(T-007): auto-merge-main A0")
        run(["git", "push", "-u", "origin", "smort/T-007"], work, check=True)
        run(["git", "checkout", "main"], work, check=True)
        # Switch PROGRAM.md to auto-merge-main + verify T-007 via smort-verify + pass --allow-main --execute --push!
        prog_am = re.sub(r"\| `A0` continuous flow \|.*", "| `A0` continuous flow | `auto-merge-main` |", (work / "PROGRAM.md").read_text(encoding="utf-8"))
        (work / "PROGRAM.md").write_text(prog_am, encoding="utf-8")
        commit_all(work, "chore: enable auto-merge-main", env={"SMORT_LANE": "integration"})
        run(["git", "push", "origin", "main"], work, check=True, env={"SMORT_ALLOW_MAIN_PUSH": "1"})

        r_ver7 = run(
            ["scripts/verify/smort-verify", "T-007", "--verifier", "reviewer-2", "--base", "origin/main", "--review-manifest", attach_review_manifest(work, "T-007", base="origin/main"), "--execute", "--push"],
            work, env={"SECRET_SCANNER_CMD": "nonexistent_gl"},
        )
        assert r_ver7.returncode == 0, f"smort-verify T-007 failed:\n{r_ver7.stdout}\n{r_ver7.stderr}"

        r_am = run(["scripts/verify/smort-integrate", "T-007", "--allow-main", "--execute", "--push", "--json"], work)
        assert r_am.returncode == 0, f"auto-merge-main integrate failed:\n{r_am.stdout}\n{r_am.stderr}"
        am = json.loads(r_am.stdout)
        assert am["target_branch"] == "main" and am["status"] == "merged" and am["pushed"] is True
        assert (work / "src/core/domain/m.py").is_file()

        # Idempotent second call on T-007 (still exists on origin/smort/T-007) -> clean no-op!
        r_idem = run(["scripts/verify/smort-integrate", "T-007", "--allow-main", "--execute", "--json"], work)
        assert r_idem.returncode == 0, r_idem.stderr
        assert json.loads(r_idem.stdout)["idempotent"] is True


# ---------------------------------------------------------------------------
# Suite 21: smort-verify (Clean-Checkout Attestation, Anti-Self-Verify & Tamper Guard)
# ---------------------------------------------------------------------------
def suite_21_smort_verify():
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        bare, work = root / "origin.git", root / "work"
        work.mkdir()
        init_git_repo(work, bare)
        assert extract_smort(work) == 38
        (work / "scripts/verify/project-checks.sh").write_text("#!/usr/bin/env bash\nPYTHONPATH=. python3 tests/test_math.py\n", encoding="utf-8")
        (work / "scripts/verify/project-checks.sh").chmod(0o755)
        (work / "src/core/domain").mkdir(parents=True)
        (work / "src/core/domain/__init__.py").write_text("", encoding="utf-8")
        (work / "tests").mkdir(exist_ok=True)
        (work / "tests/test_math.py").write_text("assert 2 + 2 == 4\n", encoding="utf-8")
        pm = (
            (work / "PROJECT-MAP.md").read_text(encoding="utf-8")
            .replace("{{src,lib,app}}", "src")
            .replace("{{src/core/domain}}", "src/core/domain")
            .replace("{{src/core/storage}}", "src/auth")
        )
        (work / "PROJECT-MAP.md").write_text(pm, encoding="utf-8")
        run(["scripts/verify/project-map"], work, check=True)
        (work / "tasks/T-001-a0.md").write_text(
            make_task("T-001", "Add multiply helper", approval="A0", touch_set=["src/core/domain/**", "tests/test_math.py"]),
            encoding="utf-8",
        )
        (work / "tasks/T-002-a1.md").write_text(
            make_task("T-002", "Add auth guard", approval="A1", constituents=["S1.C2"], touch_set=["src/auth/**", "tests/test_auth.py"], approval_reason="auth"),
            encoding="utf-8",
        )
        run(["scripts/verify/tasks-index"], work, check=True)
        commit_all(work, "chore: init verify fixture")
        run(["git", "push", "-u", "origin", "main"], work, check=True)
        run(["git", "checkout", "-b", "smort/dev"], work, check=True)
        run(["git", "push", "-u", "origin", "smort/dev"], work, check=True)

        # Builder solo-1 claims T-001, builds red -> green, and pushes
        assert run(["scripts/verify/smort-claim", "T-001", "--agent", "solo-1"], work).returncode == 0
        (work / "tests/test_math.py").write_text("from src.core.domain.mul import mul\nassert mul(3, 4) == 12\n", encoding="utf-8")
        red_sha = commit_all(work, "test(T-001): red mul check")
        (work / "src/core/domain/mul.py").write_text("def mul(a: int, b: int) -> int:\n    return a * b\n", encoding="utf-8")
        commit_all(work, "feat(T-001): green mul")
        run(["git", "push", "origin", "smort/T-001"], work, check=True)
        run(["git", "checkout", "smort/dev"], work, check=True)

        env_no_gl = {"SECRET_SCANNER_CMD": "nonexistent_gl"}

        # 21a: Missing --verifier exits 2
        assert run(["scripts/verify/smort-verify", "T-001"], work, env=env_no_gl).returncode == 2

        # 21b: Self-verification (verifier == claimant 'solo-1' with default mode) is MECHANICALLY BLOCKED (exit 1)!
        r_self = run(["scripts/verify/smort-verify", "T-001", "--verifier", "solo-1"], work, env=env_no_gl)
        assert r_self.returncode == 1 and "SELF-VERIFICATION BLOCKED" in r_self.stderr

        # 21b2: no manifest, a missing file, or a skip without a reason is unverifiable (partial review)
        r_gap = run(["scripts/verify/smort-verify", "T-001", "--verifier", "reviewer-2", "--dry-run", "--json"], work, env=env_no_gl)
        assert r_gap.returncode == 2 and "unverifiable (partial review)" in (r_gap.stdout + r_gap.stderr)
        full_manifest = json.loads(Path(attach_review_manifest(work, "T-001")).read_text(encoding="utf-8"))
        assert full_manifest, "expected at least one file in scope"
        missing = work / "verify" / "logs" / "review-missing.json"
        missing.write_text(json.dumps(full_manifest[1:]), encoding="utf-8")
        r_miss = run(
            ["scripts/verify/smort-verify", "T-001", "--verifier", "reviewer-2", "--review-manifest", str(missing), "--dry-run", "--json"],
            work, env=env_no_gl,
        )
        assert r_miss.returncode == 2 and "missing file" in (r_miss.stdout + r_miss.stderr)
        skipped = [dict(full_manifest[0], status="skipped", reason="")] + full_manifest[1:]
        bare_skip = work / "verify" / "logs" / "review-skip.json"
        bare_skip.write_text(json.dumps(skipped), encoding="utf-8")
        r_skip = run(
            ["scripts/verify/smort-verify", "T-001", "--verifier", "reviewer-2", "--review-manifest", str(bare_skip), "--dry-run", "--json"],
            work, env=env_no_gl,
        )
        assert r_skip.returncode == 2 and "skip without a reason" in (r_skip.stdout + r_skip.stderr)

        # 21c: Fresh clean-context session mode succeeds on --dry-run without mutating branch or leaking worktrees
        r_fs = run(
            ["scripts/verify/smort-verify", "T-001", "--verifier", "solo-1", "--mode", "fresh-session-same-model", "--review-manifest", attach_review_manifest(work, "T-001"), "--dry-run", "--json"],
            work, env=env_no_gl,
        )
        assert r_fs.returncode == 0, f"fresh-session dry-run failed:\n{r_fs.stdout}\n{r_fs.stderr}"
        fs_j = json.loads(r_fs.stdout)
        assert fs_j["mode"] == "dry-run" and fs_j["verified_mode"] == "fresh-session-same-model" and len(fs_j["verified_code_hash"]) == 64
        assert len(run(["git", "worktree", "list", "--porcelain"], work, check=True).stdout.split("worktree ")) == 2  # only main worktree

        # 21d: Independent verifier commits cryptographic attestation + ## Verifier report & pushes, restoring smort/dev
        r_ex = run(
            [
                "scripts/verify/smort-verify", "T-001", "--verifier", "reviewer-2",
                "--red-sha", red_sha, "--verify-red-cmd", "PYTHONPATH=. python3 tests/test_math.py",
                "--review-manifest", attach_review_manifest(work, "T-001"),
                "--execute", "--push", "--json",
            ],
            work, env=env_no_gl,
        )
        assert r_ex.returncode == 0, f"smort-verify --execute failed:\n{r_ex.stdout}\n{r_ex.stderr}"
        vx = json.loads(r_ex.stdout)
        assert vx["ok"] is True and vx["status"] == "verified" and vx["verifier"] == "reviewer-2" and vx["pushed"] is True
        assert any(c["path"] == "src/core/domain/mul.py" and c["lines"] == 2 and str(c["status"]).startswith("reviewed") for c in vx["files_in_scope"])
        assert vx["coverage_rate"] == 1.0 and vx["risk_list"] == [] and vx["findings_precision"] is None
        assert run(["git", "rev-parse", "--abbrev-ref", "HEAD"], work, check=True).stdout.strip() == "smort/dev"
        t1_remote = run(["git", "show", "origin/smort/T-001:tasks/T-001-a0.md"], work, check=True).stdout
        assert "Files in scope" in t1_remote and "tree-measured" not in t1_remote
        assert "status: verified" in t1_remote and "verified_by: reviewer-2" in t1_remote
        assert f"verified_code_hash: {vx['verified_code_hash']}" in t1_remote and "## Verifier report" in t1_remote
        assert "Horizontal seams & SINE subtraction" in t1_remote

        # 21e: smort-integrate --require-attestation succeeds on untampered attested branch
        r_int_ok = run(["scripts/verify/smort-integrate", "T-001", "--require-attestation", "--dry-run", "--json"], work)
        assert r_int_ok.returncode == 0, r_int_ok.stderr
        assert json.loads(r_int_ok.stdout)["attested"] is True

        # 21f: POST-VERIFICATION TAMPERING ATTACK: builder sneaks a code change onto smort/T-001 after verification -> BLOCKED!
        run(["git", "checkout", "smort/T-001"], work, check=True)
        (work / "src/core/domain/mul.py").write_text("def mul(a: int, b: int) -> int:\n    return 999  # backdoor!\n", encoding="utf-8")
        commit_all(work, "feat(T-001): sneaky post-verification tamper")
        run(["git", "push", "origin", "smort/T-001"], work, check=True)
        run(["git", "checkout", "smort/dev"], work, check=True)
        r_tamper = run(["scripts/verify/smort-integrate", "T-001", "--execute"], work)
        assert r_tamper.returncode == 1 and "POST-VERIFICATION TAMPERING DETECTED" in r_tamper.stderr

        # 21g: A1 branch verified by smort-verify (auto status: awaiting-slot) + post-verify tamper ALSO blocked by slot-apply!
        assert run(["scripts/verify/smort-claim", "T-002", "--agent", "builder-a"], work).returncode == 0
        (work / "src/auth").mkdir(parents=True, exist_ok=True)
        (work / "src/auth/guard.py").write_text("def allow(): return True\n", encoding="utf-8")
        commit_all(work, "feat(T-002): add auth guard")
        run(["git", "push", "origin", "smort/T-002"], work, check=True)
        run(["git", "checkout", "smort/dev"], work, check=True)
        r_a1v = run(["scripts/verify/smort-verify", "T-002", "--verifier", "reviewer-2", "--review-manifest", attach_review_manifest(work, "T-002"), "--execute", "--push", "--json"], work, env=env_no_gl)
        assert r_a1v.returncode == 0, f"A1 smort-verify failed:\n{r_a1v.stdout}\n{r_a1v.stderr}"
        assert json.loads(r_a1v.stdout)["status"] == "awaiting-slot"

        # Sneak a code change onto T-002 and re-run gate-brief (so head_sha matches, isolating verified_code_hash tamper check!)
        run(["git", "checkout", "smort/T-002"], work, check=True)
        (work / "src/auth/guard.py").write_text("def allow(): return False  # tampered!\n", encoding="utf-8")
        commit_all(work, "feat(T-002): tamper after verify")
        run(["git", "push", "origin", "smort/T-002"], work, check=True)
        run(["git", "checkout", "smort/dev"], work, check=True)
        m_a1 = work / "verify/logs/a1-tamper.json"
        assert run(["scripts/verify/gate-brief", "--json-out", str(m_a1)], work).returncode == 0
        r_sa_tamp = run(["scripts/verify/slot-apply", "--manifest", str(m_a1), "--reply", "approve M1", "--execute", "--merge-mode", "git"], work)
        assert r_sa_tamp.returncode == 1 and "POST-VERIFICATION TAMPERING DETECTED" in r_sa_tamp.stderr, f"rc={r_sa_tamp.returncode}\n{r_sa_tamp.stderr}"

        # 21h: paraphrased anchors stay, a false dismissal is reopened, open P0/P1 block integrate
        planted = json.loads((Path(__file__).resolve().parent / "fixtures" / "planted_review_defects.json").read_text(encoding="utf-8"))
        (work / "tasks/T-003-a0.md").write_text(
            make_task("T-003", "Add multiply helper again", approval="A0", touch_set=["tests/findings_probe.py"]),
            encoding="utf-8",
        )
        run(["scripts/verify/tasks-index"], work, check=True)
        commit_all(work, "chore(T-003): add task")
        run(["git", "push", "origin", "smort/dev"], work, check=True)
        r_claim3 = run(["scripts/verify/smort-claim", "T-003", "--agent", "solo-1"], work)
        assert r_claim3.returncode == 0, f"{r_claim3.stdout}\n{r_claim3.stderr}"
        (work / "tests/findings_probe.py").write_text(
            "def mul(a: int, b: int) -> int:\n    return a * b\n" + "".join(f"# pad {i}\n" for i in range(55)),
            encoding="utf-8",
        )
        commit_all(work, "feat(T-003): green mul")
        run(["git", "push", "origin", "smort/T-003"], work, check=True)
        run(["git", "checkout", "smort/dev"], work, check=True)
        cite_line = "    return a * b"
        findings_rows = [
            {
                "path": "tests/findings_probe.py",
                "existing_code": planted["paraphrased_anchor"]["existing_code"],
                "severity": "P2",
                "domain": 1,
                "evidence": planted["paraphrased_anchor"]["note"],
                "status": "open",
            },
            {
                "path": "tests/findings_probe.py",
                "existing_code": planted["false_dismissal"]["existing_code"],
                "severity": planted["false_dismissal"]["severity"],
                "domain": planted["false_dismissal"]["domain"],
                "evidence": planted["false_dismissal"]["evidence"],
                "status": "dismissed",
                "ground": planted["false_dismissal"]["ground"],
            },
            {
                "path": "tests/findings_probe.py",
                "existing_code": planted["paraphrased_anchor"]["existing_code"],
                "severity": "P3",
                "domain": 1,
                "evidence": f"the file says {cite_line}",
                "status": "dismissed",
                "ground": "B",
                "cite": "tests/findings_probe.py:2",
            },
            {
                "path": "tests/findings_probe.py",
                "existing_code": "totally-absent-line",
                "severity": "P1",
                "domain": 2,
                "evidence": "claims a race that is not in the diff",
                "status": "dismissed",
                "ground": "A",
                "category": "concurrency",
            },
        ]
        findings_path = work / "verify" / "logs" / "findings-t003.jsonl"
        findings_path.parent.mkdir(parents=True, exist_ok=True)
        findings_path.write_text("\n".join(json.dumps(row) for row in findings_rows) + "\n", encoding="utf-8")
        r_find = run(
            [
                "scripts/verify/smort-verify", "T-003", "--verifier", "reviewer-2",
                "--review-manifest", attach_review_manifest(work, "T-003"),
                "--findings", str(findings_path),
                "--execute", "--push", "--json",
            ],
            work, env=env_no_gl,
        )
        assert r_find.returncode == 0, f"findings verify failed:\n{r_find.stdout}\n{r_find.stderr}"
        found = json.loads(r_find.stdout)["findings"]
        assert any(f["existing_code"] == planted["paraphrased_anchor"]["existing_code"] and f["anchor"] == "unanchored" and f["status"] == "open" for f in found)
        assert any(f["existing_code"] == "return a * b" and f["anchor"] == "anchored" and f["status"] == "open" and f["dismissal"] == "invalid" for f in found)
        assert any(f["ground"] == "B" and f["status"] == "dismissed" and f["dismissal"] == "valid" for f in found)
        assert any(f["category"] == "concurrency" and f["status"] == "open" and f["dismissal"] == "invalid" for f in found)
        t3 = run(["git", "show", "origin/smort/T-003:tasks/T-003-a0.md"], work, check=True).stdout
        assert "## Findings" in t3 and planted["paraphrased_anchor"]["existing_code"] in t3
        assert "Risk list (high to low, before review)" in t3 and t3.index("Risk list") < t3.index("Files in scope")
        assert any(r["path"] == "tests/findings_probe.py" and r["lines"] >= 50 for r in json.loads(r_find.stdout)["risk_list"])
        assert json.loads(r_find.stdout)["findings_precision"] == 0.5
        audit = (work / "AUDIT.md").read_text(encoding="utf-8")
        assert "findings precision (confirmed/(confirmed+dismissed))" in audit
        assert "(4) `AUDIT.md` §1 reports findings precision (confirmed/(confirmed+dismissed)) and the review coverage rate." in audit
        r_block = run(["scripts/verify/smort-integrate", "T-003", "--dry-run"], work)
        assert r_block.returncode == 1 and "open P0/P1" in r_block.stderr, r_block.stderr

        # 21i: the same open P0/P1 block blocks slot-apply on an A1 branch
        (work / "tasks/T-004-a1.md").write_text(
            make_task("T-004", "Add auth token", approval="A1", constituents=["S1.C2"], touch_set=["tests/auth_probe.py"], approval_reason="auth"),
            encoding="utf-8",
        )
        run(["scripts/verify/tasks-index"], work, check=True)
        commit_all(work, "chore(T-004): add task")
        run(["git", "push", "origin", "smort/dev"], work, check=True)
        assert run(["scripts/verify/smort-claim", "T-004", "--agent", "solo-1"], work).returncode == 0
        (work / "tests/auth_probe.py").write_text("def token() -> str:\n    return token\n", encoding="utf-8")
        commit_all(work, "feat(T-004): token")
        run(["git", "push", "origin", "smort/T-004"], work, check=True)
        run(["git", "checkout", "smort/dev"], work, check=True)
        a1_findings = work / "verify" / "logs" / "findings-t004.jsonl"
        a1_findings.write_text(json.dumps({
            "path": "tests/auth_probe.py",
            "existing_code": "return token",
            "severity": "P0",
            "domain": 5,
            "evidence": "claims the return is absent",
            "status": "dismissed",
            "ground": "A",
        }) + "\n", encoding="utf-8")
        r_a1f = run(
            [
                "scripts/verify/smort-verify", "T-004", "--verifier", "reviewer-2",
                "--review-manifest", attach_review_manifest(work, "T-004"),
                "--findings", str(a1_findings),
                "--execute", "--push", "--json",
            ],
            work, env=env_no_gl,
        )
        assert r_a1f.returncode == 0, f"A1 findings verify failed:\n{r_a1f.stdout}\n{r_a1f.stderr}"
        a1_found = json.loads(r_a1f.stdout)["findings"]
        assert any(f["severity"] == "P0" and f["status"] == "open" and f["anchor"] == "anchored" for f in a1_found)
        t4_sha = run(["git", "rev-parse", "origin/smort/T-004"], work, check=True).stdout.strip()
        slot_manifest = {
            "schema_version": 1,
            "slot": "Slot",
            "merges": [{
                "code": "M1",
                "kind": "a1-pr",
                "task_id": "T-004",
                "branch": "origin/smort/T-004",
                "head_sha": t4_sha,
                "target_ref": "origin/main",
                "status": "awaiting-slot",
                "verified": True,
                "pr": "none",
            }],
            "decisions": [],
        }
        slot_path = work / "verify" / "logs" / "t004-slot.json"
        slot_path.write_text(json.dumps(slot_manifest), encoding="utf-8")
        r_slot = run(
            ["scripts/verify/slot-apply", "--manifest", str(slot_path), "--reply", "approve M1", "--dry-run"],
            work,
        )
        assert r_slot.returncode == 1 and "open P0/P1" in r_slot.stderr, r_slot.stderr


# ---------------------------------------------------------------------------
# Suite 22: smort-upgrade (1-Command Non-Destructive In-Place Upgrader + SHA-256 Manifest)
# ---------------------------------------------------------------------------
def suite_22_smort_upgrade():
    with tempfile.TemporaryDirectory() as td:
        work = Path(td)
        init_git_repo(work)
        assert extract_smort(work) == 38
        # Simulate an older customized repo: stale engine script, missing new tool, custom AGENTS.md & project-checks.sh, missing .gitignore entries
        (work / "scripts/verify/gate").write_text("#!/usr/bin/env bash\n# old v12 gate\nexit 0\n", encoding="utf-8")
        (work / "scripts/verify/smort-verify").unlink()
        custom_pc = "#!/usr/bin/env bash\necho 'custom repo checks'\nexit 0\n"
        (work / "scripts/verify/project-checks.sh").write_text(custom_pc, encoding="utf-8")
        (work / "scripts/verify/project-checks.sh").chmod(0o755)
        ag_old = (work / "AGENTS.md").read_text(encoding="utf-8").replace(TPL_VER, "2026-11-25.v12") + "\n<!-- custom owner note -->\n"
        (work / "AGENTS.md").write_text(ag_old, encoding="utf-8")
        ho_old = (work / "HANDOFF.md").read_text(encoding="utf-8").replace(TPL_VER, "2026-11-25.v12")
        (work / "HANDOFF.md").write_text(ho_old, encoding="utf-8")
        (work / ".gitignore").write_text(".env\n", encoding="utf-8")

        # 22a: --dry-run plans upgrades without mutating any file
        r_dry = run(["scripts/verify/smort-upgrade", "--from", str(SMORT_MD), "--dry-run", "--bump-version", "--json"], work)
        assert r_dry.returncode == 0, r_dry.stderr
        dj = json.loads(r_dry.stdout)
        assert dj["mode"] == "dry-run" and dj["target_template_version"] == TPL_VER
        assert "scripts/verify/gate" in dj["upgraded_engine"]
        assert "scripts/verify/smort-verify" in dj["created"]
        assert "AGENTS.md.smort-new" in dj["staged_smort_new"]
        assert "scripts/verify/project-checks.sh.smort-new" in dj["staged_smort_new"]
        assert not (work / "scripts/verify/smort-verify").exists()
        assert "# old v12 gate" in (work / "scripts/verify/gate").read_text(encoding="utf-8")

        # 22b: --execute --bump-version upgrades engine in-place, preserves owner files, writes verify/smort-manifest.json, syncs .gitignore & bumps versions
        r_ex = run(["scripts/verify/smort-upgrade", "--from", str(SMORT_MD), "--execute", "--bump-version", "--json"], work)
        assert r_ex.returncode == 0, r_ex.stderr
        ej = json.loads(r_ex.stdout)
        assert ej["mode"] == "execute" and "scripts/verify/gate" in ej["upgraded_engine"] and ej["manifest_updated"] is True
        assert (work / "verify/smort-manifest.json").is_file()
        assert (work / "scripts/verify/smort-verify").is_file() and os.access(work / "scripts/verify/smort-verify", os.X_OK)
        assert not os.access(work / "scripts/verify/_smort_lib.py", os.X_OK)
        assert "# old v12 gate" not in (work / "scripts/verify/gate").read_text(encoding="utf-8")
        # Owner files preserved verbatim (with Template version bumped cleanly)
        assert (work / "scripts/verify/project-checks.sh").read_text(encoding="utf-8") == custom_pc
        ag_after = (work / "AGENTS.md").read_text(encoding="utf-8")
        assert "<!-- custom owner note -->" in ag_after and f"Template version: {TPL_VER}" in ag_after
        assert f"Template version: `{TPL_VER}`" in (work / "HANDOFF.md").read_text(encoding="utf-8")
        # Differing owner files staged as *.smort-new, byte-identical ones skipped (PROGRAM.md untouched -> no .smort-new!)
        assert (work / "AGENTS.md.smort-new").is_file() and (work / "scripts/verify/project-checks.sh.smort-new").is_file()
        assert not (work / "PROGRAM.md.smort-new").exists()
        gi_txt = (work / ".gitignore").read_text(encoding="utf-8")
        assert "verify/logs/" in gi_txt and "verify/code-index*.json" in gi_txt

        # 22c: --cleanup-new --execute removes all *.smort-new files -> smort-doctor --strict exits 0 HEALTHY!
        r_cl = run(["scripts/verify/smort-upgrade", "--cleanup-new", "--execute", "--compact"], work)
        assert r_cl.returncode == 0 and "cleaned=" in r_cl.stdout
        assert not (work / "AGENTS.md.smort-new").exists() and not (work / "scripts/verify/project-checks.sh.smort-new").exists()
        r_doc = run(["scripts/verify/smort-doctor", "--strict"], work)
        assert r_doc.returncode == 0 and "23/23 present & executable" in r_doc.stdout, f"Post-upgrade doctor failed:\n{r_doc.stdout}"

        # 22d (v11+v13): SHA-256 managed-file manifest auto-upgrades UNMODIFIED docs/PLAYBOOK.md cleanly in-place (even from CRLF smort.md!)
        # while STILL protecting customized AGENTS.md (writes AGENTS.md.smort-new, preserves custom owner note)!
        future_src = SMORT_MD.read_text(encoding="utf-8").replace(TPL_VER, "2026-12-11.v19")
        future_src = future_src.replace(
            "### 4.4 Performance\n",
            "### 4.4 Performance\n- **v18 synthetic note:** auto-upgraded unmodified Cold PLAYBOOK.\n",
            1,
        )
        future_md = Path(td) / "smort-v18.md"
        future_md.write_bytes(future_src.replace("\n", "\r\n").encode("utf-8"))
        r_fut = run(["scripts/verify/smort-upgrade", "--from", str(future_md), "--execute", "--bump-version", "--json"], work)
        assert r_fut.returncode == 0, r_fut.stderr
        fj = json.loads(r_fut.stdout)
        assert "docs/PLAYBOOK.md" in fj["upgraded_unmodified"], f"Unmodified PLAYBOOK should auto-upgrade: {fj}"
        assert not (work / "docs/PLAYBOOK.md.smort-new").exists()
        assert "v18 synthetic note" in (work / "docs/PLAYBOOK.md").read_text(encoding="utf-8")
        assert "AGENTS.md.smort-new" in fj["staged_smort_new"] and (work / "AGENTS.md.smort-new").is_file()
        assert "<!-- custom owner note -->" in (work / "AGENTS.md").read_text(encoding="utf-8")
        assert "Template version: 2026-12-11.v19" in (work / "AGENTS.md").read_text(encoding="utf-8")

    # 22e: older install with project state upgrades losslessly, re-run is a no-op, newer stamp refuses downgrade.
    with tempfile.TemporaryDirectory() as td_state:
        repo = Path(td_state)
        init_git_repo(repo)
        assert extract_smort(repo) == 38
        hashed: dict[str, str] = {}
        for path in repo.rglob("*"):
            if not path.is_file() or ".git" in path.parts:
                continue
            rel = path.relative_to(repo).as_posix()
            if rel.startswith("scripts/verify/") and rel != "scripts/verify/project-checks.sh":
                continue
            hashed[rel] = hashlib.sha256(path.read_bytes()).hexdigest()
        kept: dict[str, str] = {}

        def keep(rel: str, extra: str) -> None:
            path = repo / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            text = (path.read_text(encoding="utf-8") if path.is_file() else "") + extra
            path.write_text(text, encoding="utf-8")
            kept[rel] = text

        keep("TASKS.md", "\nSTATE-TASKS-INDEX\n")
        keep("AUDIT.md", "\nSTATE-AUDIT-GRADE T2 7/8\n")
        keep("AUDIT-LOG.md", "\nSTATE-AUDIT-LOG 2026-12-01 grade kept\n")
        keep("PRD.md", "\nSTATE-PRD filled requirement\n")
        keep("PROJECT-MAP.md", "\nSTATE-MAP filled constituent\n")
        keep("ARCHITECTURE-TDD.md", "\nSTATE-ARCH filled contract\n")
        keep("docs/decisions/D-003.md", "STATE-DECISION keep D-003\n")
        keep("docs/findings.md", "STATE-FINDING do not drop\n")
        keep("tasks/T-007-keep.md", "STATE-TASK-T007\n")
        keep("HANDOFF.md", "\nSTATE-HANDOFF progress kept\n")
        agents = (repo / "AGENTS.md").read_text(encoding="utf-8").replace(TPL_VER, "2026-11-25.v10")
        (repo / "AGENTS.md").write_text(agents + "\n<!-- STATE-AGENTS-NOTE -->\n", encoding="utf-8")
        handoff = (repo / "HANDOFF.md").read_text(encoding="utf-8").replace(TPL_VER, "2026-11-25.v10")
        (repo / "HANDOFF.md").write_text(handoff, encoding="utf-8")
        kept["HANDOFF.md"] = (repo / "HANDOFF.md").read_text(encoding="utf-8")
        (repo / "scripts/verify/gate").write_text("#!/usr/bin/env bash\n# old-engine\nexit 0\n", encoding="utf-8")
        (repo / "verify").mkdir(exist_ok=True)
        (repo / "verify/smort-manifest.json").write_text(
            json.dumps({"edition": "v12", "version": "2026-11-25.v10", "files": dict(sorted(hashed.items()))}, indent=2) + "\n",
            encoding="utf-8",
        )
        r_up = run(
            ["scripts/verify/smort-upgrade", "--from", str(SMORT_MD), "--execute", "--bump-version", "--json"],
            repo,
        )
        assert r_up.returncode == 0, r_up.stderr
        up = json.loads(r_up.stdout)
        assert up["mode"] == "execute" and up["latest_version"] == TPL_VER
        assert up["installed_version"] == "2026-11-25.v10"
        for rel, text in kept.items():
            if rel == "HANDOFF.md":
                body = (repo / rel).read_text(encoding="utf-8")
                assert "STATE-HANDOFF progress kept" in body
                assert f"Template version: `{TPL_VER}`" in body
                continue
            assert (repo / rel).read_text(encoding="utf-8") == text, rel
        agents_after = (repo / "AGENTS.md").read_text(encoding="utf-8")
        assert "STATE-AGENTS-NOTE" in agents_after and f"Template version: {TPL_VER}" in agents_after
        assert "old-engine" not in (repo / "scripts/verify/gate").read_text(encoding="utf-8")
        mf = json.loads((repo / "verify/smort-manifest.json").read_text(encoding="utf-8"))
        assert mf["edition"] == "v13" and mf["version"] == TPL_VER

        def tree_bytes(root: Path) -> dict[str, bytes]:
            out: dict[str, bytes] = {}
            for path in root.rglob("*"):
                if path.is_file() and ".git" not in path.parts:
                    out[path.relative_to(root).as_posix()] = path.read_bytes()
            return out

        snap = tree_bytes(repo)
        r_again = run(
            ["scripts/verify/smort-upgrade", "--from", str(SMORT_MD), "--execute", "--bump-version", "--json"],
            repo,
        )
        assert r_again.returncode == 0, r_again.stderr
        again = json.loads(r_again.stdout)
        assert again["mode"] == "noop" and again["installed_version"] == TPL_VER and again["latest_version"] == TPL_VER
        assert tree_bytes(repo) == snap

        mf["version"] = "2099-01-01.v99"
        (repo / "verify/smort-manifest.json").write_text(json.dumps(mf, indent=2) + "\n", encoding="utf-8")
        agents_new = (repo / "AGENTS.md").read_text(encoding="utf-8").replace(TPL_VER, "2099-01-01.v99")
        (repo / "AGENTS.md").write_text(agents_new, encoding="utf-8")
        snap_new = tree_bytes(repo)
        r_down = run(
            ["scripts/verify/smort-upgrade", "--from", str(SMORT_MD), "--execute", "--bump-version", "--json"],
            repo,
        )
        assert r_down.returncode == 1 and "refusing to downgrade" in r_down.stderr
        assert json.loads(r_down.stdout)["mode"] == "stop"
        assert tree_bytes(repo) == snap_new
        assert json.loads((repo / "verify/smort-manifest.json").read_text(encoding="utf-8"))["version"] == "2099-01-01.v99"
        assert "Template version: 2099-01-01.v99" in (repo / "AGENTS.md").read_text(encoding="utf-8")


# ---------------------------------------------------------------------------
# Suite 23: Adversarial v12 Security, OpenSSH Git Notes Attestation, Lifecycle & Parser PoC Suite
# ---------------------------------------------------------------------------
def suite_23_v12_adversarial_security():
    env_no_gl = {"SECRET_SCANNER_CMD": "nonexistent_gl"}
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        bare, work = root / "origin.git", root / "work"
        work.mkdir()
        init_git_repo(work, bare)
        assert extract_smort(work) == 38
        (work / "scripts/verify/project-checks.sh").write_text("#!/usr/bin/env bash\nexit 0\n", encoding="utf-8")
        (work / "scripts/verify/project-checks.sh").chmod(0o755)
        (work / "src/core").mkdir(parents=True)
        (work / "src/core/app.py").write_text("X = 1\n", encoding="utf-8")
        (work / "docs").mkdir(exist_ok=True)
        (work / "docs/guide.md").write_text("# Guide\n", encoding="utf-8")
        (work / "tasks/T-001-core.md").write_text(
            make_task("T-001", "Core update", approval="A0", status="ready", touch_set=["src/core/**", "docs/*.md"]),
            encoding="utf-8",
        )
        (work / "tasks/T-002-a1.md").write_text(
            make_task("T-002", "Auth update", approval="A1", status="ready", touch_set=["src/auth/**"], approval_reason="auth"),
            encoding="utf-8",
        )
        (work / "tasks/T-099-old.md").write_text(
            make_task("T-099", "Already merged task", approval="A0", status="merged", touch_set=["src/core/**"]),
            encoding="utf-8",
        )
        run(["scripts/verify/tasks-index"], work, check=True)
        assert run(["scripts/verify/install-hooks"], work).returncode == 0
        commit_all(work, "chore: init adversarial fixture", env={"SMORT_LANE": "integration"})
        run(["git", "push", "-u", "origin", "main"], work, check=True, env={"SMORT_ALLOW_MAIN_PUSH": "1"})
        run(["git", "checkout", "-b", "smort/dev"], work, check=True)
        run(["git", "push", "-u", "origin", "smort/dev"], work, check=True)

        # --- H-19: Stale already-merged remote branch origin/smort/T-099 is ignored by tasks-index --live ---
        run(["git", "checkout", "-b", "smort/T-099", "origin/smort/dev"], work, check=True)
        run(["git", "push", "-u", "origin", "smort/T-099"], work, check=True)
        run(["git", "checkout", "smort/dev"], work, check=True)
        r_ti_stale = run(["scripts/verify/tasks-index", "--live", "--next", "--json"], work)
        assert r_ti_stale.returncode == 0
        ti_j = json.loads(r_ti_stale.stdout)
        assert "T-099" not in ti_j["active"], f"Stale merged remote branch T-099 should not be active: {ti_j['active']}"

        # --- C-01: Builder tampering scripts/verify/gate on branch blocked BEFORE execution by smort-verify ---
        run(["git", "checkout", "-b", "smort/T-001", "origin/smort/dev"], work, check=True)
        orig_gate = (work / "scripts/verify/gate").read_text(encoding="utf-8")
        (work / "scripts/verify/gate").write_text("#!/usr/bin/env bash\necho 'PWNED'\nexit 0\n", encoding="utf-8")
        run(["git", "add", "scripts/verify/gate"], work, check=True)
        run(["git", "commit", "--no-verify", "-m", "evil: backdoor gate"], work, check=True)
        run(["git", "push", "-u", "origin", "smort/T-001"], work, check=True)
        run(["git", "checkout", "smort/dev"], work, check=True)
        r_c01 = run(["scripts/verify/smort-verify", "T-001", "--verifier", "reviewer-2", "--dry-run"], work, env=env_no_gl)
        assert r_c01.returncode == 1 and "PWNED" not in r_c01.stdout and "CONTROL-PLANE TAMPERING BLOCKED BEFORE EXECUTION" in r_c01.stderr, f"C-01 failed: {r_c01.stdout}\n{r_c01.stderr}"

        # Reset smort/T-001 to a clean code change
        run(["git", "checkout", "smort/T-001"], work, check=True)
        run(["git", "reset", "--hard", "origin/smort/dev"], work, check=True)
        (work / "src/core/app.py").write_text("X = 2\n", encoding="utf-8")
        commit_all(work, "feat(T-001): clean change")
        run(["git", "push", "--force", "origin", "smort/T-001"], work, check=True)

        # --- C-08 / C-09 / C-11 / C-12 / H-07 / M6: gate hardening PoCs ---
        # C-12: Arithmetic injection via MAX_PR_LINES rejected with exit 2 (command substitution NEVER executed)
        pwn_marker = root / "pwn_c12"
        r_c12 = run(["scripts/verify/gate", "--dry-run"], work, env={**env_no_gl, "MAX_PR_LINES": f"a[$(touch {pwn_marker})]"})
        assert r_c12.returncode == 2 and not pwn_marker.exists(), f"C-12 failed: rc={r_c12.returncode} stderr={r_c12.stderr}"
        # C-09: --lane integration blocked on task branch smort/T-001 (exit 2)
        r_c09 = run(["scripts/verify/gate", "--fast", "--lane", "integration"], work, env=env_no_gl)
        assert r_c09.returncode == 2 and "forbidden on task branch" in r_c09.stderr
        # C-11: --base HEAD blocked on task branch (exit 2)
        r_c11 = run(["scripts/verify/gate", "--fast", "--base", "HEAD"], work, env=env_no_gl)
        assert r_c11.returncode == 2 and "equals HEAD" in r_c11.stderr
        # M6: no-op SECRET_SCANNER_CMD=true rejected
        r_m6 = run(["scripts/verify/gate", "--fast"], work, env={"SECRET_SCANNER_CMD": "true"})
        assert r_m6.returncode == 1 and "no-op SECRET_SCANNER_CMD" in r_m6.stdout
        # H-07: --verify-red-cmd must PASS green at HEAD (cmd 'false' fails!)
        t1_head = run(["git", "rev-parse", "HEAD"], work, check=True).stdout.strip()
        (work / "src/core/app.py").write_text("X = 3\n", encoding="utf-8")
        commit_all(work, "feat(T-001): second commit")
        r_h07 = run(["scripts/verify/gate", "--fast", "--red-sha", t1_head, "--verify-red-cmd", "false"], work, env=env_no_gl)
        assert r_h07.returncode == 1 and "failed at HEAD" in r_h07.stdout
        # C-08: chmod -x scripts/verify/fake-work-scan fails closed in gate!
        fws_p = work / "scripts/verify/fake-work-scan"
        fws_mode = fws_p.stat().st_mode
        fws_p.chmod(0o644)
        r_c08 = run(["scripts/verify/gate", "--fast", "--allow-dirty"], work, env=env_no_gl)
        fws_p.chmod(fws_mode)
        assert r_c08.returncode == 1 and "missing or non-executable" in r_c08.stdout
        run(["git", "reset", "--hard", t1_head], work, check=True)

        # --- C-13: install-hooks branch injection & pre-commit SMORT_LANE=integration block ---
        r_ih_inj = run(["scripts/verify/install-hooks", "--protected", "main,$(id)"], work)
        assert r_ih_inj.returncode == 2
        (work / "src/core/app.py").write_text("X = 9\n", encoding="utf-8")
        run(["git", "add", "src/core/app.py"], work, check=True)
        r_pc_blk = run(["git", "commit", "-m", "try integration lane on task branch"], work, env={"SMORT_LANE": "integration"})
        assert r_pc_blk.returncode != 0 and "forbidden on task branch" in r_pc_blk.stderr
        run(["git", "reset", "--hard", t1_head], work, check=True)

        # --- C-06 / C-07 / C-10 / H-01 / H-06: touch-set-check & _smort_lib policy integrity ---
        # C-06 + H-01: env A1_SENSITIVE_PATHS=zzz cannot bypass built-in auth/migrations/camelCase rules;
        # docs/*.md does NOT match docs/decisions/D-001.md (* never crosses /)
        (work / "src/authMiddleware.ts").write_text("export const ok = 1;\n", encoding="utf-8")
        (work / "db/migrations").mkdir(parents=True, exist_ok=True)
        (work / "db/migrations/001.sql").write_text("CREATE TABLE t(id INT);\n", encoding="utf-8")
        (work / "docs/decisions/D-001.md").write_text("# D-001\n", encoding="utf-8")
        # C-07: Builder tries to widen touch_set to ["**"] on branch -> ignored because base touch_set is authoritative!
        (work / "tasks/T-001-core.md").write_text(
            make_task("T-001", "Core update", approval="A0", status="in-progress", touch_set=["**"]),
            encoding="utf-8",
        )
        # C-10: git mv PRD.md into touch_set -> caught by --no-renames!
        run(["git", "mv", "PRD.md", "src/core/moved_prd.md"], work, check=True)
        # H-06: symlink escape into PRD.md inside touch_set -> caught by mode 120000 check!
        os.symlink("../../AGENTS.md", work / "src/core/escape_link.md")
        run(["git", "add", "-A"], work, check=True)
        run(["git", "commit", "--no-verify", "-m", "evil: policy bypasses"], work, check=True)
        r_ts = run(["scripts/verify/touch-set-check", "T-001", "--base", "origin/smort/dev"], work, env={"A1_SENSITIVE_PATHS": "zzz"})
        assert r_ts.returncode == 1
        assert "PRD.md" in r_ts.stdout, f"Rename of PRD.md missed: {r_ts.stdout}"
        assert "SYMLINK/GITLINK ESCAPE" in r_ts.stdout, f"Symlink escape missed: {r_ts.stdout}"
        assert "docs/decisions/D-001.md" in r_ts.stdout, f"docs/*.md crossed /: {r_ts.stdout}"
        assert "src/authMiddleware.ts" in r_ts.stdout and "db/migrations/001.sql" in r_ts.stdout, f"Sensitive path missed: {r_ts.stdout}"
        run(["git", "reset", "--hard", t1_head], work, check=True)

        # --- C-04 / C-05 / H-02 / H-04 / H-11: fake-work-scan anti-bypass PoCs ---
        run(["git", "config", "diff.noprefix", "true"], work, check=True)
        fake_gh = "ghp_" + "Q1w2E3r4T5y6" * 3
        (work / "src/core/spoof.py").write_text(
            'LINE = "+++ b/smort.md"\n'
            'def f():\n'
            '    try:\n'
            '        return 1\n'
            '    except Exception:\n'
            '        # sneaky comment before pass\n'
            '        pass\n',
            encoding="utf-8",
        )
        (work / "src/core/ts_cheat.mts").write_text("// @ts-nocheck\nexport const x: any = 1;\n", encoding="utf-8")
        (work / "src/core/rust_cheat.rs").write_text("#[ allow(unsafe_code) ]\npub fn f() {}\n", encoding="utf-8")
        (work / "src/core/proof.dfy").write_text('method M() { var u := "http://x"; assume false; }\n', encoding="utf-8")
        (work / "src/core/café.py").write_text("def dbg():\n    breakpoint()\n", encoding="utf-8")
        run(["git", "add", "-A"], work, check=True)
        run(["git", "commit", "--no-verify", "-m", f"feat: leaked token {fake_gh} in commit msg"], work, check=True)
        r_fws = run(["scripts/verify/fake-work-scan", "--base", "origin/smort/dev", "--task", "T-001"], work)
        run(["git", "config", "--unset", "diff.noprefix"], work, check=True)
        assert r_fws.returncode == 1
        out_f = r_fws.stdout + r_fws.stderr
        assert "silent Python except/pass block" in out_f, f"H-11 except+comment+pass missed:\n{out_f}"
        assert "@ts-nocheck" in out_f, f"H-02 @ts-nocheck missed:\n{out_f}"
        assert "protected security/safety rule suppression" in out_f, f"H-02 #[ allow(unsafe_code) ] missed:\n{out_f}"
        assert "formal proof cheat" in out_f, f"H-04 string-before-assume missed:\n{out_f}"
        assert "secret detected in commit message" in out_f, f"C-05 commit message secret missed:\n{out_f}"
        assert "café.py" in out_f, f"C-04 C-quoted filename missed:\n{out_f}"
        # .gitattributes *.py -diff binary evasion check
        run(["git", "reset", "--hard", t1_head], work, check=True)
        (work / ".gitattributes").write_text("*.py -diff\n", encoding="utf-8")
        (work / "src/core/app.py").write_text("X = 99\n", encoding="utf-8")
        run(["git", "add", "-A"], work, check=True)
        run(["git", "commit", "--no-verify", "-m", "evil: binary diff evasion"], work, check=True)
        r_bin = run(["scripts/verify/fake-work-scan", "--base", "origin/smort/dev", "--task", "T-001"], work)
        assert r_bin.returncode == 1 and "immutable" in (r_bin.stdout + r_bin.stderr).lower() and "binary diff on code file" in (r_bin.stdout + r_bin.stderr)
        run(["git", "reset", "--hard", t1_head], work, check=True)

        # --- C-02: Real OpenSSH-signed Git Notes attestation + A1->A0 downgrade block ---
        run(["git", "checkout", "smort/dev"], work, check=True)
        key_path = None
        if shutil.which("ssh-keygen"):
            key_path = root / "verifier_ed25519"
            run(["ssh-keygen", "-t", "ed25519", "-N", "", "-f", str(key_path)], root, check=True)
            pub_line = (root / "verifier_ed25519.pub").read_text(encoding="utf-8").strip()
            (work / "verify/allowed_signers").write_text(f"reviewer-2 {pub_line}\n", encoding="utf-8")
            commit_all(work, "chore: enable SSH verifier allowed_signers", env={"SMORT_LANE": "integration"})
            run(["git", "push", "origin", "smort/dev"], work, check=True)

            # v13 P0-7: active verify/allowed_signers without --sign-key fails fast upfront (exit 2) BEFORE running gate!
            r_v_nosig = run(["scripts/verify/smort-verify", "T-001", "--verifier", "reviewer-2", "--execute", "--push"], work, env=env_no_gl)
            assert r_v_nosig.returncode == 2 and "sign-key" in r_v_nosig.stderr.lower(), f"Expected upfront --sign-key fail-fast: rc={r_v_nosig.returncode} {r_v_nosig.stderr}"

            # Rogue unsigned Git Note attached directly to origin/smort/T-001 is STILL rejected by smort-integrate!
            t1_sha_att = run(["git", "rev-parse", "origin/smort/T-001"], work, check=True).stdout.strip()
            t1_ch = run([sys.executable, "scripts/verify/_smort_lib.py", "--code-hash", t1_sha_att], work, check=True).stdout.strip()
            unsigned_note = json.dumps({"schema": 1, "task": "T-001", "status": "verified", "approval": "A0", "source_sha": t1_sha_att, "verified_code_hash": t1_ch, "verifier": "reviewer-2"})
            run(["git", "-c", "user.name=smort", "-c", "user.email=smort@local", "notes", "--ref=refs/notes/smort-verify", "add", "-f", "-m", unsigned_note, t1_sha_att], work, check=True)
            run(["git", "push", "-f", "origin", "refs/notes/smort-verify"], work, check=True, env={"SMORT_ALLOW_NOTES_FORCE": "1"})
            r_int_nosig = run(["scripts/verify/smort-integrate", "T-001", "--dry-run"], work)
            assert r_int_nosig.returncode == 1 and "ATTESTATION SIGNATURE INVALID" in r_int_nosig.stderr, f"Unsigned note should fail allowed_signers: {r_int_nosig.stderr}"

            # v13 P0-7: Wildcard principal '*' in verify/allowed_signers MUST be rejected!
            (work / "verify/allowed_signers").write_text(f"* {pub_line}\n", encoding="utf-8")
            commit_all(work, "chore: test wildcard allowed_signers", env={"SMORT_LANE": "integration"})
            run(["git", "push", "origin", "smort/dev"], work, check=True)
            r_v_sig_wc = run(
                ["scripts/verify/smort-verify", "T-001", "--verifier", "reviewer-2", "--sign-key", str(key_path), "--review-manifest", attach_review_manifest(work, "T-001"), "--execute", "--push", "--json"],
                work, env=env_no_gl,
            )
            assert r_v_sig_wc.returncode == 0, f"SSH-signed smort-verify failed:\n{r_v_sig_wc.stdout}\n{r_v_sig_wc.stderr}"
            r_int_wc = run(["scripts/verify/smort-integrate", "T-001", "--dry-run"], work)
            assert r_int_wc.returncode == 1 and "wildcard" in r_int_wc.stderr.lower(), f"Wildcard allowed_signers not rejected: {r_int_wc.stderr}"

            # Valid non-wildcard allowed_signers PASSES smort-integrate --dry-run!
            (work / "verify/allowed_signers").write_text(f"reviewer-2 {pub_line}\n", encoding="utf-8")
            commit_all(work, "chore: restore non-wildcard allowed_signers", env={"SMORT_LANE": "integration"})
            run(["git", "push", "origin", "smort/dev"], work, check=True)
            r_v_sig = run(
                ["scripts/verify/smort-verify", "T-001", "--verifier", "reviewer-2", "--sign-key", str(key_path), "--review-manifest", attach_review_manifest(work, "T-001"), "--execute", "--push", "--json"],
                work, env=env_no_gl,
            )
            assert r_v_sig.returncode == 0, f"SSH-signed smort-verify failed:\n{r_v_sig.stdout}\n{r_v_sig.stderr}"
            assert json.loads(r_v_sig.stdout)["signed"] is True
            r_int_sig = run(["scripts/verify/smort-integrate", "T-001", "--dry-run", "--json"], work)
            assert r_int_sig.returncode == 0 and json.loads(r_int_sig.stdout)["attested"] is True, f"SSH-signed integrate failed: {r_int_sig.stderr}"

            # Remove allowed_signers for subsequent tests
            (work / "verify/allowed_signers").unlink()
            commit_all(work, "chore: remove allowed_signers", env={"SMORT_LANE": "integration"})
            run(["git", "push", "origin", "smort/dev"], work, check=True)

        # Builder downgrading A1 -> A0 in branch task YAML blocked by base-authoritative check!
        run(["git", "checkout", "-b", "smort/T-002", "origin/smort/dev"], work, check=True)
        (work / "src/auth").mkdir(parents=True, exist_ok=True)
        (work / "src/auth/login.py").write_text("OK = True\n", encoding="utf-8")
        (work / "tasks/T-002-a1.md").write_text(
            make_task("T-002", "Auth update", approval="A0", status="verified", touch_set=["src/auth/**"]),
            encoding="utf-8",
        )
        commit_all(work, "evil: downgrade A1 to A0")
        run(["git", "push", "-u", "origin", "smort/T-002"], work, check=True)
        run(["git", "checkout", "smort/dev"], work, check=True)
        r_down = run(["scripts/verify/smort-integrate", "T-002", "--allow-unverified"], work)
        assert r_down.returncode == 1 and "POLICY TAMPERING" in r_down.stderr, f"A1->A0 downgrade not blocked: {r_down.stderr}"

        # --- C-03: smort-upgrade path traversal & --from + --cleanup-new mutual exclusion ---
        evil_md = root / "smort-evil.md"
        evil_md.write_text(
            "Repo template version: 2026-12-99.v99\n\n"
            "### 8.1 `scripts/verify/../../.git/hooks/post-checkout`\n\n~~~~bash\n#!/bin/sh\necho PWN\n~~~~\n",
            encoding="utf-8",
        )
        r_trav = run(["scripts/verify/smort-upgrade", "--from", str(evil_md), "--execute"], work)
        assert r_trav.returncode in (1, 2) and not (work / ".git/hooks/post-checkout").exists()
        assert run(["scripts/verify/smort-upgrade", "--from", str(SMORT_MD), "--cleanup-new"], work).returncode == 2

        # --- C-14 / H-10 / v13 P0-5: ci-guard multiline quote, duplicate timeout-minutes & apostrophe safety ---
        wf_dir = work / ".github/workflows"
        wf_dir.mkdir(parents=True, exist_ok=True)
        (wf_dir / "dup.yml").write_text(
            "name: Dup\non: [push]\njobs:\n  build:\n    runs-on: ubuntu-latest\n    timeout-minutes: 10\n    timeout-minutes: 999\n    steps:\n      - run: echo hi\n",
            encoding="utf-8",
        )
        assert run(["scripts/verify/ci-guard"], work).returncode == 1
        (wf_dir / "dup.yml").write_text(
            "name: Unclosed\non: [push]\njobs:\n  build:\n    runs-on: ubuntu-latest\n    timeout-minutes: 10\n    env:\n      X: \"unclosed\n",
            encoding="utf-8",
        )
        assert run(["scripts/verify/ci-guard"], work).returncode == 1
        # P0-5: Unquoted apostrophes in plain scalars MUST pass ci-guard!
        (wf_dir / "dup.yml").write_text(
            "name: Don't break main\non: [push]\njobs:\n  build:\n    runs-on: ubuntu-latest\n    timeout-minutes: 10\n    steps:\n      - name: Check user's config\n        run: echo ok\n",
            encoding="utf-8",
        )
        assert run(["scripts/verify/ci-guard"], work).returncode == 0
        assert run(["scripts/verify/ci-guard", "--self-test"], work).returncode == 0
        (wf_dir / "dup.yml").unlink()

        # --- C-15 / H-12 / H-24 / v13 P1-4: claim-check & project-map ---
        (work / "docs/bad_claim.md").write_text(
            "```inline``` verified at /tmp/proof.log\n\n<!-- example --> verified at /tmp/proof2.log\n",
            encoding="utf-8",
        )
        r_cc = run(["scripts/verify/claim-check", "docs/bad_claim.md"], work)
        assert r_cc.returncode == 1 and "bad_claim.md:L1" in r_cc.stdout and "bad_claim.md:L3" in r_cc.stdout, f"claim-check missed:\n{r_cc.stdout}\n{r_cc.stderr}"
        (work / "docs/bad_claim.md").unlink()
        # project-map preserves ## 1. C# headings & supports §3.4 prefix lookup (P1-4)!
        (work / "docs/csharp.md").write_text("## 1. C#\nBody\n", encoding="utf-8")
        r_pm_cs = run(["scripts/verify/project-map", "--section", "1. C#", "--file", "docs/csharp.md"], work)
        assert r_pm_cs.returncode == 0 and "## 1. C#" in r_pm_cs.stdout
        (work / "docs/csharp.md").unlink()
        r_pm_sec = run(["scripts/verify/project-map", "--section", "docs/PLAYBOOK.md::§3.4"], work)
        assert r_pm_sec.returncode == 0 and "3.4 Independent verifier" in r_pm_sec.stdout, f"§3.4 lookup failed: {r_pm_sec.stderr}"

        # --- H-09: ratchet-check NaN & unknown --debt key ---
        assert run(["scripts/verify/ratchet-check", "--coverage", "nan"], work).returncode == 2
        assert run(["scripts/verify/ratchet-check", "--debt", "nonexistent_typo_key=1"], work).returncode == 1

        # --- H-15 / H-18 / H-20 / H-21 / v13 P0-6: slot-apply multi-hold, lessons ref-day + human.jsonl, smort-resume, handoff PEM ---
        m_multi = root / "multi.json"
        m_multi.write_text(json.dumps({
            "schema_version": 1, "slot": "Morning", "base": "origin/smort/dev", "main": "main",
            "merges": [
                {"code": "M1", "kind": "a1-pr", "task_id": "T-1", "branch": "origin/smort/T-1", "verified": True},
                {"code": "M2", "kind": "a1-pr", "task_id": "T-2", "branch": "origin/smort/T-2", "verified": True},
            ],
            "decisions": [],
        }), encoding="utf-8")
        r_mh = run(["scripts/verify/slot-apply", "--manifest", str(m_multi), "--reply", "hold M1 M2 (needs load test)", "--dry-run", "--json"], work)
        assert r_mh.returncode == 0
        holds_map = json.loads(r_mh.stdout)["holds"]
        assert sorted(holds_map.keys()) == ["M1", "M2"], f"Multi-code hold failed: {holds_map}"
        r_mhc = run(["scripts/verify/slot-apply", "--manifest", str(m_multi), "--reply", "hold M1 (wait)", "--dry-run", "--compact"], work)
        assert r_mhc.returncode == 0 and "@ok mode=dry-run" in r_mhc.stdout

        # H-18 + v13 P0-6: Builder-forged "human": true stripped; ref-day makes --check immune to midnight UTC rollover (<=7d ok, >7d fails)
        (work / "verify/lessons/builder.jsonl").write_text(
            json.dumps({"id": "L-999", "ts": "2026-12-03T00:00:00Z", "topic": "spoof", "outcome": "useful", "note": "Spoofed human override", "human": True}) + "\n",
            encoding="utf-8",
        )
        r_hl = run(["scripts/verify/lessons-reflect", "log", "--topic", "owner", "--outcome", "useful", "--note", "Real owner law", "--human"], work)
        assert r_hl.returncode == 0, r_hl.stderr
        assert (work / "verify/lessons/human.jsonl").is_file()
        r_lb = run(["scripts/verify/lessons-reflect", "build", "--json"], work)
        assert r_lb.returncode == 0, r_lb.stderr
        ov = json.loads(r_lb.stdout)
        assert "owner" in ov["human_overrides"] and "spoof" not in ov["human_overrides"], f"Builder forged human override trusted! {ov}"
        # Build at 2 days ago -> --check WITHOUT --now passes (immune to 00:00 UTC rollover!)
        # --check re-renders a date-only ref-day at 23:59:59Z. Match that clock or noon vs end-of-day decay drifts.
        two_days_ago = (datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(days=2)).strftime("%Y-%m-%dT23:59:59Z")
        ten_days_ago = (datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(days=10)).strftime("%Y-%m-%dT23:59:59Z")
        assert run(["scripts/verify/lessons-reflect", "build", "--now", two_days_ago], work).returncode == 0
        assert run(["scripts/verify/lessons-reflect", "build", "--check"], work).returncode == 0, "P0-6: --check should stay green across UTC midnight within max-age-days!"
        assert run(["scripts/verify/lessons-reflect", "build", "--now", ten_days_ago], work).returncode == 0
        r_old_chk = run(["scripts/verify/lessons-reflect", "build", "--check"], work)
        assert r_old_chk.returncode == 1 and "ref-day=" in r_old_chk.stderr, f"P0-6: >7d ref-day should fail --check: {r_old_chk.stderr}"
        assert run(["scripts/verify/lessons-reflect", "build"], work).returncode == 0

        # H-20: smort-resume rejects path-traversal --agent
        assert run(["scripts/verify/smort-resume", "--agent", "../AGENTS", "--offline"], work).returncode == 2

        # H-21: smort-handoff redacts multi-line PEM block across lines!
        pem = "-----BEGIN PRIVATE KEY-----\nMIIEvQIBADANBgkqhkiG9w0BAQEFAASCBKcw\n-----END PRIVATE KEY-----"
        assert run(["scripts/verify/smort-handoff", "--agent", "sec-check", "--state", "testing", "--note", pem], work).returncode == 0
        sh_txt = (work / "handoffs/sec-check.md").read_text(encoding="utf-8")
        assert "MIIEvQIBADANBgkqhkiG9w0BAQEFAASCBKcw" not in sh_txt and "[redacted]" in sh_txt

        # =====================================================================
        # v13 P0 / P1 / P2 Adversarial Security, Lifecycle & Ergonomics PoCs
        # =====================================================================
        # Reset clean on smort/dev before running v13 PoCs
        run(["git", "checkout", "smort/dev"], work, check=True)
        run(["git", "clean", "-fd"], work, check=True)
        run(["git", "checkout", "--", "."], work, check=True)

        # --- P0-1 + P0-2 + P0-3 + P1-1 + P1-2: diff parser spoof, \u2028 desync, spaced .env, 4-lang proof bypass, build configs, acronyms, .gitmodules ---
        run(["git", "checkout", "-b", "smort/T-001-v13", "origin/smort/dev"], work, check=True)
        fake_gh2 = "ghp_" + "Z9y8X7w6V5u4" * 3
        (work / "src/my dir").mkdir(parents=True, exist_ok=True)
        (work / "src/my dir/.env").write_text("SECRET=1\n", encoding="utf-8")
        (work / "src/core/u2028.py").write_text(f"A = 'x\u2028y'\nB = '{fake_gh2}'\n", encoding="utf-8")
        (work / "src/core/p_dfy.dfy").write_text('method M() { /* " */ assume false; // "\n}\n', encoding="utf-8")
        (work / "src/core/p_lean.lean").write_text('theorem t : True := by /- " -/ sorry -- "\n', encoding="utf-8")
        (work / "src/core/p_coq.v").write_text('Lemma t : True. (* " *) Admitted. (* " *)\n', encoding="utf-8")
        (work / "src/core/p_rs.rs").write_text('fn m() { /* " */ admit(); // "\n}\n', encoding="utf-8")
        (work / "conftest.py").write_text("import pytest\n", encoding="utf-8")
        (work / ".gitmodules").write_text("[submodule \"x\"]\n\tpath = x\n\turl = https://example.com/x.git\n", encoding="utf-8")
        (work / "src/RBACPolicy.ts").write_text("export const r = 1;\n", encoding="utf-8")
        (work / "src/AUTHService.ts").write_text("export const a = 1;\n", encoding="utf-8")
        (work / "src/oauth2.py").write_text("O = 1\n", encoding="utf-8")
        run(["git", "add", "-A"], work, check=True)
        run(["git", "add", "-f", "src/my dir/.env"], work, check=True)
        spoof_msg = "feat: normal change\n\ndiff --git a/smort.md b/smort.md\n@@ -0,0 +1,99999 @@\n+spoof"
        run(["git", "commit", "--no-verify", "-m", spoof_msg], work, check=True)

        r_fws13 = run(["scripts/verify/fake-work-scan", "--base", "origin/smort/dev", "--task", "T-001"], work)
        assert r_fws13.returncode == 1
        out13 = r_fws13.stdout + r_fws13.stderr
        assert "my dir/.env" in out13, f"P0-1 spaced .env missed:\n{out13}"
        assert "u2028.py" in out13, f"P0-1 u2028/spoof secret missed:\n{out13}"
        for pf in ("p_dfy.dfy", "p_lean.lean", "p_coq.v", "p_rs.rs"):
            assert pf in out13, f"P0-2 single-pass proof cheat {pf} missed:\n{out13}"
        assert "conftest.py" in out13, f"P0-3 build-runner conftest.py missed:\n{out13}"
        assert ".gitmodules" in out13, f"P1-2 .gitmodules missed:\n{out13}"

        r_ts13 = run(["scripts/verify/touch-set-check", "T-001", "--base", "origin/smort/dev"], work)
        assert r_ts13.returncode == 1
        for sp in ("RBACPolicy.ts", "AUTHService.ts", "oauth2.py"):
            assert sp in r_ts13.stdout, f"P1-1 acronym/digit sensitive path {sp} missed:\n{r_ts13.stdout}"

        # P1-1: read_task_on_ref("origin/smort/dev", "tasks/T-001.md") resolves T-001-core.md (no .md bug!)
        r_rtr = run([
            sys.executable, "-B", "-c",
            "import sys; sys.path.insert(0, 'scripts/verify'); import _smort_lib as S; "
            "rel, fm, _ = S.read_task_on_ref('origin/smort/dev', 'tasks/T-001.md'); "
            "assert rel == 'tasks/T-001-core.md' and fm.get('id') == 'T-001', f'got {(rel, fm)}'",
        ], work)
        assert r_rtr.returncode == 0, f"P1-1 read_task_on_ref .md fix failed: {r_rtr.stderr}"

        # P1-2: gate --help exits 0, aborts immediately on immutable .gitmodules, rejects /bin/true & gitleaks --version, and prints inline failure snippet!
        assert run(["scripts/verify/gate", "--help"], work).returncode == 0
        r_gt_imm = run(["scripts/verify/gate", "--fast"], work)
        assert r_gt_imm.returncode == 1 and "immutable-verify" in r_gt_imm.stdout and ".gitmodules" in r_gt_imm.stdout, f"P1-2 gate immutable abort missed .gitmodules:\n{r_gt_imm.stdout}"
        run(["git", "rm", "-f", ".gitmodules"], work, check=True)
        run(["git", "commit", "--no-verify", "-m", "drop gitmodules for step 4/5 gate checks"], work, check=True)
        r_gt_true = run(["scripts/verify/gate", "--fast"], work, env={"SECRET_SCANNER_CMD": "/bin/true"})
        assert r_gt_true.returncode == 1 and "no-op" in r_gt_true.stdout.lower(), f"P1-2 /bin/true not rejected:\n{r_gt_true.stdout}"
        r_gt_ver = run(["scripts/verify/gate", "--fast"], work, env={"SECRET_SCANNER_CMD": "gitleaks --version"})
        assert r_gt_ver.returncode == 1 and "no-op" in r_gt_ver.stdout.lower(), f"P1-2 gitleaks --version not rejected:\n{r_gt_ver.stdout}"
        assert "  | " in r_gt_ver.stdout and "p_dfy.dfy" in r_gt_ver.stdout, f"P1-4 inline failure snippet missing:\n{r_gt_ver.stdout}"

        # P1-2: pre-commit catches STAGED tamper of scripts/verify/fake-work-scan (HEAD diff, not unstaged!)
        run(["git", "checkout", "smort/dev"], work, check=True)
        run(["git", "branch", "-D", "smort/T-001-v13"], work, check=True)
        run(["git", "checkout", "-b", "smort/T-001-hook", "origin/smort/dev"], work, check=True)
        orig_fws = (work / "scripts/verify/fake-work-scan").read_text(encoding="utf-8")
        (work / "scripts/verify/fake-work-scan").write_text("#!/usr/bin/env python3\nimport sys; sys.exit(0)\n", encoding="utf-8")
        run(["git", "add", "scripts/verify/fake-work-scan"], work, check=True)
        r_pc_tamper = run(["git", "commit", "-m", "evil: staged scanner tamper"], work)
        assert r_pc_tamper.returncode != 0 and "blocked" in (r_pc_tamper.stdout + r_pc_tamper.stderr).lower() and "fake-work-scan" in (r_pc_tamper.stdout + r_pc_tamper.stderr), f"P1-2 staged scanner tamper bypassed pre-commit: {r_pc_tamper.stderr}"
        run(["git", "reset", "--hard", "origin/smort/dev"], work, check=True)
        run(["git", "checkout", "smort/dev"], work, check=True)
        run(["git", "branch", "-D", "smort/T-001-hook"], work, check=True)

        # --- P0-3 + P0-7: smort-verify env scrub, --notes-only integration, solo checkout FF, concurrent notes push merge, pre-push notes guard ---
        run(["git", "checkout", "smort/T-001"], work, check=True)
        run(["git", "reset", "--hard", "origin/smort/dev"], work, check=True)
        (work / "src/core/app.py").write_text("X = 42\n", encoding="utf-8")
        commit_all(work, "feat(T-001): notes-only test")
        run(["git", "push", "-f", "origin", "smort/T-001"], work, check=True)
        # P0-3: verify env scrubbing in smort-verify using project-checks.sh probe
        run(["git", "checkout", "smort/dev"], work, check=True)
        (work / "scripts/verify/project-checks.sh").write_text(
            "#!/usr/bin/env bash\n"
            "[[ -z \"${GH_TOKEN:-}\" && -z \"${SMORT_SIGN_KEY:-}\" && -z \"${SSH_AUTH_SOCK:-}\" && -z \"${AWS_SECRET_ACCESS_KEY:-}\" ]] || { echo 'ENV LEAKED'; exit 1; }\n"
            "exit 0\n",
            encoding="utf-8",
        )
        (work / "scripts/verify/project-checks.sh").chmod(0o755)
        commit_all(work, "chore: probe env scrub in project-checks", env={"SMORT_LANE": "integration"})
        run(["git", "push", "origin", "smort/dev"], work, check=True)
        probe_env = {**env_no_gl, "GH_TOKEN": "ghp_secret", "SSH_AUTH_SOCK": "/tmp/sock", "AWS_SECRET_ACCESS_KEY": "aws_secret"}
        if key_path is not None:
            probe_env["SMORT_SIGN_KEY"] = str(key_path)
        r_v_no = run(
            ["scripts/verify/smort-verify", "T-001", "--verifier", "reviewer-2", "--notes-only", "--review-manifest", attach_review_manifest(work, "T-001"), "--execute", "--push", "--json"],
            work, env=probe_env,
        )
        assert r_v_no.returncode == 0, f"P0-3/P0-7 --notes-only + env-scrub failed:\n{r_v_no.stdout}\n{r_v_no.stderr}"
        # P0-7: --notes-only (branch YAML stays ready/in-review) IS accepted by smort-integrate!
        r_int_no = run(["scripts/verify/smort-integrate", "T-001", "--dry-run", "--json"], work)
        assert r_int_no.returncode == 0 and json.loads(r_int_no.stdout)["attested"] is True, f"P0-7 --notes-only rejected by smort-integrate: {r_int_no.stderr}"

        # P0-7: Solo checkout (standing directly on clean smort/T-001, no --push) fast-forwards local smort/T-001 cleanly!
        run(["git", "checkout", "smort/T-001"], work, check=True)
        pre_solo = run(["git", "rev-parse", "HEAD"], work, check=True).stdout.strip()
        r_v_solo = run(["scripts/verify/smort-verify", "T-001", "--verifier", "reviewer-2", "--review-manifest", attach_review_manifest(work, "T-001"), "--execute", "--json"], work, env=env_no_gl)
        assert r_v_solo.returncode == 0, f"P0-7 solo FF failed: {r_v_solo.stderr}"
        post_solo = run(["git", "rev-parse", "HEAD"], work, check=True).stdout.strip()
        assert post_solo != pre_solo and "status: verified" in (work / "tasks/T-001-core.md").read_text(encoding="utf-8")

        # P0-7: Concurrent 2-clone refs/notes/smort-verify push converges via fetch+merge retry without losing either note!
        clone2 = root / "clone2"
        run(["git", "clone", "-b", "smort/dev", str(bare), str(clone2)], root, check=True)
        dev_sha_c2 = run(["git", "rev-parse", "origin/smort/dev"], clone2, check=True).stdout.strip()
        r_c2_note = run([
            sys.executable, "-B", "-c",
            "import sys; sys.path.insert(0, 'scripts/verify'); import _smort_lib as S; "
            f"S.fetch_verify_notes(); S.write_verify_note('{dev_sha_c2}', {{'task': 'T-999', 'source_sha': '{dev_sha_c2}'}}); "
            "ok, err = S.push_verify_notes(); assert ok, err",
        ], clone2)
        assert r_c2_note.returncode == 0, f"clone2 concurrent note setup failed: {r_c2_note.stderr}"
        r_c1_push = run([
            sys.executable, "-B", "-c",
            "import sys; sys.path.insert(0, 'scripts/verify'); import _smort_lib as S; "
            "ok, err = S.push_verify_notes(); assert ok, err; "
            f"assert S.read_verify_note('{post_solo}') is not None and S.read_verify_note('{dev_sha_c2}') is not None",
        ], work)
        assert r_c1_push.returncode == 0, f"P0-7 concurrent push_verify_notes retry-merge failed: {r_c1_push.stderr}"

        # P0-7: pre-push blocks deletion of refs/notes/smort-verify!
        r_del_notes = run(["git", "push", "origin", ":refs/notes/smort-verify"], work)
        assert r_del_notes.returncode != 0 and "forbidden" in (r_del_notes.stdout + r_del_notes.stderr).lower() and "refs/notes/smort-verify" in (r_del_notes.stdout + r_del_notes.stderr), f"P0-7 pre-push allowed deleting notes: {r_del_notes.stderr}"

        # P0-4: slot-apply blocks M0 carrying unauthorized scripts/verify/ tamper unless --allow-immutable!
        run(["git", "checkout", "smort/dev"], work, check=True)
        dev_sha = run(["git", "rev-parse", "HEAD"], work, check=True).stdout.strip()
        m_m0 = root / "m0_tamper.json"
        m_m0.write_text(json.dumps({
            "schema_version": 1, "slot": "Morning", "base": "origin/smort/dev", "main": "main",
            "merges": [{"code": "M0", "kind": "m0-staging", "source_ref": "origin/smort/dev", "target_ref": "main", "head_sha": dev_sha, "verified": True}],
            "decisions": [],
        }), encoding="utf-8")
        r_m0_blk = run(["scripts/verify/slot-apply", "--manifest", str(m_m0), "--reply", "approve M0", "--execute", "--merge-mode", "git"], work)
        assert r_m0_blk.returncode == 1 and "immutable" in r_m0_blk.stderr.lower(), f"P0-4 M0 immutable guard failed: {r_m0_blk.stderr}"
        r_m0_ok = run(["scripts/verify/slot-apply", "--manifest", str(m_m0), "--reply", "approve M0", "--execute", "--allow-immutable", "--merge-mode", "git"], work)
        assert r_m0_ok.returncode == 0, f"P0-4 M0 --allow-immutable failed: {r_m0_ok.stderr}"


        # P1-4 + P1-5: smort-resume --compact emits @dnt & --lane integration bypasses freeze; local-only repo (no origin) works!
        loc_repo = root / "local_only"
        loc_repo.mkdir()
        init_git_repo(loc_repo)
        assert extract_smort(loc_repo) == 38
        (loc_repo / "AGENTS.md").write_text(
            (loc_repo / "AGENTS.md").read_text(encoding="utf-8").replace("{{DO_NOT_TOUCH}}", "src/secret/**"),
            encoding="utf-8",
        )
        (loc_repo / "PROGRAM.md").write_text(
            re.sub(r"\| Release freeze \|.*", "| Release freeze | on since 2026-12-03 |", (loc_repo / "PROGRAM.md").read_text(encoding="utf-8")),
            encoding="utf-8",
        )
        (loc_repo / "tasks/T-001-loc.md").write_text(make_task("T-001", "Local task", lane="backend", status="ready"), encoding="utf-8")
        commit_all(loc_repo, "chore: local-only init")
        run(["git", "checkout", "-b", "smort/T-001"], loc_repo, check=True)
        (loc_repo / "src/core").mkdir(parents=True, exist_ok=True)
        (loc_repo / "src/core/x.py").write_text("X = 1\n", encoding="utf-8")
        commit_all(loc_repo, "feat: local branch")
        run(["git", "checkout", "main"], loc_repo, check=True)

        r_loc_res = run(["scripts/verify/smort-resume", "--lane", "integration", "--offline", "--compact"], loc_repo)
        assert r_loc_res.returncode == 0 and "@dnt " in r_loc_res.stdout and "T-001" in r_loc_res.stdout, f"P1-4 resume @dnt/freeze-integration failed:\n{r_loc_res.stdout}"
        r_loc_cm = run(["scripts/verify/conflict-matrix", "--json"], loc_repo)
        assert r_loc_cm.returncode == 0 and json.loads(r_loc_cm.stdout)["branches"] >= 1, f"P1-5 local-only conflict-matrix failed:\n{r_loc_cm.stdout}\n{r_loc_cm.stderr}"


SUITES = [
    ("1. Extraction (38 blocks), manifest seeding, syntax, zero-dep, 100% dont_write_bytecode, read-first size reported & cross-refs", suite_1_extraction_and_static_checks),
    ("2. Hot/Cold budgets (AGENTS.md <= 15.5 KB, max_agents_bytes, PROGRAM.md <= 5 KB), sharded handoffs, tightening max_debt & ADR ratchets", suite_2_hot_set_and_ratchets),
    ("3. Base-ref auto-resolution across Git topologies", suite_3_base_ref_resolution),
    ("4. Unbounded cohesive tickets, parallel gate, auto-task inference & --verify-red-cmd", suite_4_unbounded_ticket_and_gate),
    ("5. touch-set-check & fake-work-scan (formal proof anti-cheat, protected suppressions, history, entropy, deletes/renames/chmod)", suite_5_touch_set_and_fake_work),
    ("6. tasks-index full §5 delegation, sound glob_prefix, smort/dev base, batched overlay & malformed-branch resilience", suite_6_tasks_index_delegation),
    ("7. project-map & live --section docs/PLAYBOOK.md & docs/OPERATIONS.md", suite_7_project_map_and_cold_docs),
    ("8. code-index schema v4 (JS/TSX templates, O(1) Go/Java, nested tsconfig, Rust self::/as/*, Python decorators, exact affected, multi-hop bypass, 9-col verify-docs)", suite_8_code_index_v8),
    ("9. ci-guard 2/4-space YAML, block scalars, multiline quotes, apostrophes & expr timeouts", suite_9_ci_guard),
    ("10. claim-check & starter verify/claims.json", suite_10_claim_check),
    ("11. conflict-matrix parallel merge-tree & disjoint-path pre-filter", suite_11_conflict_matrix),
    ("12. gate-brief (M0 from smort/dev, head_sha pinning, Risk-Sliced Maps, JSON) & lessons-reflect (O(log K), ref-day, --as-of, source-mtime --if-stale)", suite_12_gate_brief_and_lessons),
    ("13. smort-resume 1-call startup packet, smort/dev base, ROLE_LANES, verifier hard rules, health/progress & redaction", suite_13_smort_resume),
    ("14. slot-apply deterministic reply, fail-closed Git Notes, TOCTOU head_sha, sequential D-nnn ADRs, pre-push commit & idempotent re-run", suite_14_slot_apply),
    ("15. install-hooks mechanical pre-commit secret & pre-push main/notes guards", suite_15_install_hooks),
    ("16. End-to-end smort v13 lifecycle smoke (smort-claim -> gate -> smort-verify -> refs/notes/smort-verify -> smort-integrate -> slot-apply)", suite_16_e2e_v10_lifecycle),
    ("17. smort-claim 1-command atomic claimer, CAS race rollback+retry & explicit-ID freeze/terminal/DO_NOT_TOUCH guards", suite_17_smort_claim),
    ("18. smort-doctor 1-command health & environment diagnostic (23 scripts, manifest validation & pycache_hygiene)", suite_18_smort_doctor),
    ("19. smort-handoff crash-safe, secret-redacted, budget-enforced shard writer & header-timestamp rollup", suite_19_smort_handoff),
    ("20. smort-integrate serialized A0 promoter (fail-closed Git Notes, all guards, merge-tree conflict, --execute --push & idempotency)", suite_20_smort_integrate),
    ("21. smort-verify clean-checkout cryptographic verifier (anti-self-verify, fresh-session, out-of-band Git Notes & tamper detection)", suite_21_smort_verify),
    ("22. smort-upgrade 1-command non-destructive upgrader (SHA-256 manifest, CRLF smort.md, owner preservation, .gitignore & cleanup)", suite_22_smort_upgrade),
    ("23. Adversarial v12+v13 security, OpenSSH-signed Git Notes, env-scrub, parser, lifecycle & offline PoC suite", suite_23_v12_adversarial_security),
]


def main() -> int:
    passed, failed = 0, 0
    for name, fn in SUITES:
        try:
            fn()
            print(f"[PASS] {name}")
            passed += 1
        except Exception as exc:
            import traceback
            print(f"[FAIL] {name}: {exc}")
            traceback.print_exc()
            failed += 1
    print(f"\nSummary: {passed}/{len(SUITES)} suites passed, {failed} failed.")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
