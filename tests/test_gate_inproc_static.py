#!/usr/bin/env python3
"""Tests & benchmark for gate preflight git-subprocess collapse and in-process static checks."""
from __future__ import annotations

import ast
import json
import os
import re
import shutil
import statistics
import subprocess
import sys
import tempfile
import time
from pathlib import Path

sys.dont_write_bytecode = True

REPO_ROOT = Path(__file__).resolve().parent.parent
SRC_FILES_DIR = REPO_ROOT / "src" / "files"
GATE_PATH = SRC_FILES_DIR / "scripts" / "verify" / "gate"
ENV_NO_GL = {"SECRET_SCANNER_CMD": "nonexistent_gitleaks_binary_smort"}


def _run(
    cmd: list[str],
    cwd: Path,
    *,
    env: dict[str, str] | None = None,
    check: bool = False,
) -> subprocess.CompletedProcess[str]:
    full_env = dict(os.environ)
    full_env["PYTHONDONTWRITEBYTECODE"] = "1"
    full_env.pop("SMORT_GATE_SUBPROCESS", None)
    full_env.pop("SMORT_NO_GIT_CACHE", None)
    full_env.pop("SMORT_NO_EVENTS", None)
    if env:
        full_env.update(env)
    return subprocess.run(
        cmd,
        cwd=str(cwd),
        env=full_env,
        capture_output=True,
        text=True,
        check=check,
    )


def _git(args: list[str], cwd: Path) -> subprocess.CompletedProcess[str]:
    return _run(["git", *args], cwd, check=True)


def _commit_all(cwd: Path, msg: str) -> str:
    _git(["add", "-A"], cwd)
    _git(["commit", "-m", msg], cwd)
    return _git(["rev-parse", "HEAD"], cwd).stdout.strip()


def _extract_done_line(stdout: str) -> str:
    for ln in reversed(stdout.splitlines()):
        if ln.startswith("smort-done "):
            return ln.strip()
    return ""


def _norm_done_line(line: str) -> str:
    return re.sub(r"\bwall=\d+s\b", "wall=<N>s", line)


def _make_task_md(
    tid: str = "T-001",
    title: str = "Implement widget calculator",
    *,
    approval: str = "A0",
    status: str = "in-progress",
    touch_set: list[str] | None = None,
    extra_fm: str = "",
) -> str:
    ts = touch_set or ["src/core/domain/**", "tests/**"]
    ts_yaml = "\n".join(f"  - {p}" for p in ts)
    return (
        "---\n"
        f"id: {tid}\n"
        f"title: {title}\n"
        "feature: F-001\n"
        "constituents:\n"
        "  - S1.C1\n"
        "lane: backend\n"
        f"approval: {approval}\n"
        "priority: P1\n"
        "estimate: S\n"
        f"status: {status}\n"
        f"{extra_fm}"
        "touch_set:\n"
        f"{ts_yaml}\n"
        "---\n\n"
        f"# {tid}: {title}\n\n"
        "## Acceptance checks\n"
        "| ID | Criterion | Check | Expected | Type |\n"
        "|---|---|---|---|---|\n"
        "| AC-1 | widget tests pass | `PYTHONPATH=. python3 tests/test_widget.py` | exit 0 | auto |\n"
    )


def _setup_realistic_repo(root: Path) -> tuple[Path, Path]:
    bare = root / "origin.git"
    work = root / "work"
    bare.mkdir()
    work.mkdir()
    _git(["init", "--bare", "-b", "main"], bare)
    _git(["init", "-b", "main"], work)
    _git(["config", "user.name", "Smort Tester"], work)
    _git(["config", "user.email", "tester@example.com"], work)
    _git(["remote", "add", "origin", str(bare)], work)

    shutil.copytree(SRC_FILES_DIR, work, dirs_exist_ok=True)
    for script in (work / "scripts" / "verify").iterdir():
        if script.is_file() and not script.name.endswith(".py"):
            script.chmod(0o755)

    (work / ".gitignore").write_text("verify/logs/\nverify/code-index*.json\nverify/code-index*.db*\n", encoding="utf-8")

    # Wire fast project-checks.sh that also records its own PID when SMORT_PC_PID_OUT is set
    pc = work / "scripts" / "verify" / "project-checks.sh"
    pc.write_text(
        "#!/usr/bin/env bash\n"
        "set -euo pipefail\n"
        'if [[ -n "${SMORT_PC_PID_OUT:-}" ]]; then printf "%s" "$$" > "$SMORT_PC_PID_OUT"; fi\n'
        'if [[ -n "${SMORT_PC_MARKER:-}" ]]; then touch "$SMORT_PC_MARKER"; fi\n'
        "PYTHONPATH=. python3 tests/test_widget.py\n",
        encoding="utf-8",
    )
    pc.chmod(0o755)

    # Configure PROGRAM.md with real settings
    prog = (work / "PROGRAM.md").read_text(encoding="utf-8")
    prog = prog.replace("{{MATURITY_TARGET}}", "mvp").replace("{{A0_FLOW}}", "stage-smort-dev")
    (work / "PROGRAM.md").write_text(prog, encoding="utf-8")

    # Add source & tests
    (work / "src" / "core" / "domain").mkdir(parents=True, exist_ok=True)
    (work / "src" / "core" / "domain" / "__init__.py").write_text("BASE_VAL = 1\n", encoding="utf-8")
    (work / "src" / "core" / "domain" / "widget.py").write_text(
        "def compute(x: int) -> int:\n    return x + 1\n",
        encoding="utf-8",
    )
    (work / "tests").mkdir(exist_ok=True)
    (work / "tests" / "test_widget.py").write_text(
        "from src.core.domain.widget import compute\nassert compute(2) == 3\nprint('widget ok')\n",
        encoding="utf-8",
    )

    # Configure PROJECT-MAP.md cleanly
    pm = (work / "PROJECT-MAP.md").read_text(encoding="utf-8")
    pm = pm.replace("{{src,lib,app}}", "src").replace("{{src/core/domain}}", "src/core/domain")
    (work / "PROJECT-MAP.md").write_text(pm, encoding="utf-8")
    _run([sys.executable, "-B", "scripts/verify/project-map"], work, check=True)

    # Ensure verify/claims.json, verify/budgets.json, verify/ratchet.json exist and are valid
    assert (work / "verify" / "claims.json").is_file()
    assert (work / "verify" / "budgets.json").is_file()
    assert (work / "verify" / "ratchet.json").is_file()

    # Add tasks/T-001.md and build TASKS.md index
    (work / "tasks").mkdir(exist_ok=True)
    (work / "tasks" / "T-001.md").write_text(_make_task_md("T-001"), encoding="utf-8")
    _run([sys.executable, "-B", "scripts/verify/tasks-index"], work, check=True)

    _commit_all(work, "chore: base install")
    _git(["push", "-u", "origin", "main"], work)
    _git(["checkout", "-b", "smort/dev"], work)
    _git(["push", "-u", "origin", "smort/dev"], work)

    # Create task branch smort/T-001 with a clean change inside touch_set
    _git(["checkout", "-b", "smort/T-001"], work)
    (work / "src" / "core" / "domain" / "widget.py").write_text(
        "def compute(x: int) -> int:\n    return x + 2\n\n\ndef double(x: int) -> int:\n    return x * 2\n",
        encoding="utf-8",
    )
    (work / "tests" / "test_widget.py").write_text(
        "from src.core.domain.widget import compute, double\n"
        "assert compute(2) == 4\n"
        "assert double(3) == 6\n"
        "print('widget ok')\n",
        encoding="utf-8",
    )
    _commit_all(work, "feat(T-001): update widget compute and add double")
    return bare, work


def _make_git_spy(bin_dir: Path, log_file: Path) -> dict[str, str]:
    real_git = shutil.which("git")
    assert real_git, "git binary not found in PATH"
    bin_dir.mkdir(parents=True, exist_ok=True)
    spy = bin_dir / "git"
    spy.write_text(
        "#!/usr/bin/env bash\n"
        f'printf "%s\\n" "$*" >> "{log_file}"\n'
        f'exec "{real_git}" "$@"\n',
        encoding="utf-8",
    )
    spy.chmod(0o755)
    return {"PATH": f"{bin_dir}{os.pathsep}{os.environ.get('PATH', '')}"}


def test_preflight_git_subprocess_count_and_edge_cases() -> None:
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        _, work = _setup_realistic_repo(root)

        # 1. Preflight on smort/T-001 (non-empty diff -> exercises sensitive_touched too)
        log_branch = root / "git_calls_branch.log"
        spy_env = {**ENV_NO_GL, **_make_git_spy(root / "spy_bin", log_branch)}
        r1 = _run(
            [sys.executable, "-B", "scripts/verify/gate", "--fast", "--no-task", "--allow-dirty", "--dry-run"],
            work,
            env=spy_env,
        )
        assert r1.returncode == 0, f"dry-run failed:\n{r1.stdout}\n{r1.stderr}"
        calls_branch = [ln for ln in log_branch.read_text(encoding="utf-8").splitlines() if ln.strip()]
        assert len(calls_branch) <= 5, f"Expected <= 5 git calls on task branch dry-run, got {len(calls_branch)}: {calls_branch}"
        assert "dirty_files=0" in r1.stdout and "changed_files=2" in r1.stdout, r1.stdout

        # 2. Preflight on main (0 changed files) + dirty file detection parity
        _git(["checkout", "main"], work)
        (work / "scratch_dirty.txt").write_text("wip\n", encoding="utf-8")
        log_main = root / "git_calls_main.log"
        spy_env_main = {**ENV_NO_GL, **_make_git_spy(root / "spy_bin_main", log_main)}
        r2 = _run(
            [sys.executable, "-B", "scripts/verify/gate", "--fast", "--no-task", "--allow-dirty", "--dry-run"],
            work,
            env=spy_env_main,
        )
        assert r2.returncode == 0, f"main dry-run failed:\n{r2.stdout}\n{r2.stderr}"
        calls_main = [ln for ln in log_main.read_text(encoding="utf-8").splitlines() if ln.strip()]
        assert len(calls_main) <= 5, f"Expected <= 5 git calls on main dry-run, got {len(calls_main)}: {calls_main}"
        assert "dirty_files=1" in r2.stdout, r2.stdout
        (work / "scratch_dirty.txt").unlink()

        # 3. Detached HEAD preflight
        _git(["checkout", "--detach", "smort/T-001"], work)
        log_det = root / "git_calls_det.log"
        spy_env_det = {**ENV_NO_GL, **_make_git_spy(root / "spy_bin_det", log_det)}
        r3 = _run(
            [sys.executable, "-B", "scripts/verify/gate", "--fast", "--no-task", "--allow-dirty", "--dry-run"],
            work,
            env=spy_env_det,
        )
        assert r3.returncode == 0, f"detached dry-run failed:\n{r3.stdout}\n{r3.stderr}"
        calls_det = [ln for ln in log_det.read_text(encoding="utf-8").splitlines() if ln.strip()]
        assert len(calls_det) <= 5, f"Expected <= 5 git calls on detached HEAD dry-run, got {len(calls_det)}: {calls_det}"
        assert "branch=HEAD" in r3.stdout, r3.stdout

        # 4. Non-git directory fails cleanly with rc=2, branch=unknown, sha=no-git
        non_git = root / "non_git"
        non_git.mkdir()
        r_ng = _run(
            [sys.executable, "-B", str(GATE_PATH), "--fast", "--no-task", "--allow-dirty", "--dry-run"],
            non_git,
            env=ENV_NO_GL,
        )
        assert r_ng.returncode == 2, f"Expected rc=2 in non-git dir, got {r_ng.returncode}"
        done_ng = _extract_done_line(r_ng.stdout)
        assert "reason=invalid-base" in done_ng and "branch=unknown" in done_ng and "sha=no-git" in done_ng, done_ng
        print(f"  preflight git calls: task_branch={len(calls_branch)}, main={len(calls_main)}, detached={len(calls_det)} (limit <= 5)")


def test_inproc_vs_subprocess_full_parity() -> None:
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        _, work = _setup_realistic_repo(root)
        clean_sha = _git(["rev-parse", "HEAD"], work).stdout.strip()

        def run_pair(extra_args: list[str], *, env: dict[str, str] | None = None) -> tuple[subprocess.CompletedProcess[str], subprocess.CompletedProcess[str]]:
            e_base = {**ENV_NO_GL, **(env or {})}
            r_inproc = _run([sys.executable, "-B", "scripts/verify/gate", *extra_args], work, env=e_base)
            r_sub = _run([sys.executable, "-B", "scripts/verify/gate", *extra_args, "--subprocess-checks"], work, env=e_base)
            assert r_inproc.returncode == r_sub.returncode, (
                f"Exit code mismatch for {extra_args}: inproc={r_inproc.returncode} sub={r_sub.returncode}\n"
                f"--- inproc ---\n{r_inproc.stdout}\n{r_inproc.stderr}\n"
                f"--- sub ---\n{r_sub.stdout}\n{r_sub.stderr}"
            )
            d_inproc = _norm_done_line(_extract_done_line(r_inproc.stdout))
            d_sub = _norm_done_line(_extract_done_line(r_sub.stdout))
            assert d_inproc and d_inproc == d_sub, f"smort-done mismatch for {extra_args}:\n  inproc: {d_inproc}\n  sub:    {d_sub}"
            return r_inproc, r_sub

        # 1. Clean pass (rc=0) + verify project-checks.sh runs in a separate subprocess PID + verify SMORT_GATE_SUBPROCESS=1 parity
        pid_inproc = root / "pc_pid_inproc.txt"
        r_ok_in, r_ok_sub = run_pair(["--fast", "--task", "T-001"], env={"SMORT_PC_PID_OUT": str(pid_inproc)})
        assert r_ok_in.returncode == 0
        assert "[PASS] touch-set-check" in r_ok_in.stdout
        assert "[PASS] fake-work-scan" in r_ok_in.stdout
        assert "[PASS] tasks-index" in r_ok_in.stdout
        assert "[PASS] project-map" in r_ok_in.stdout
        assert "[PASS] claim-check" in r_ok_in.stdout
        assert "[PASS] ratchet-and-budgets" in r_ok_in.stdout
        assert "[PASS] code-index" in r_ok_in.stdout
        assert "[PASS] project-checks (fast)" in r_ok_in.stdout
        assert pid_inproc.is_file() and pid_inproc.read_text(encoding="utf-8").strip().isdigit()
        assert not (work / "scripts" / "verify" / "__pycache__").exists(), "Must never create scripts/verify/__pycache__"

        # Check SMORT_GATE_SUBPROCESS=1 env escape hatch parity
        r_env_sub = _run(
            [sys.executable, "-B", "scripts/verify/gate", "--fast", "--task", "T-001"],
            work,
            env={**ENV_NO_GL, "SMORT_GATE_SUBPROCESS": "1"},
        )
        assert r_env_sub.returncode == 0
        assert _norm_done_line(_extract_done_line(r_env_sub.stdout)) == _norm_done_line(_extract_done_line(r_ok_in.stdout))

        # Check --sequential and --emit-pr parity
        r_seq_in, _ = run_pair(["--fast", "--sequential", "--task", "T-001"])
        assert r_seq_in.returncode == 0
        r_pr_in, r_pr_sub = run_pair(["--fast", "--task", "T-001", "--emit-pr"])
        assert r_pr_in.returncode == 0 and "## Blast radius" in r_pr_in.stdout and "## Blast radius" in r_pr_sub.stdout

        # 2. Fake-work violation (rc=1) -> skips project-checks.sh via security_guard_failed
        (work / "src" / "core" / "domain" / "widget.py").write_text(
            "def compute(x: int) -> int:\n    assert True\n    return x + 2\n",
            encoding="utf-8",
        )
        _commit_all(work, "feat(T-001): add tautological assert")
        pc_marker = root / "pc_should_not_run.marker"
        r_fw_in, r_fw_sub = run_pair(["--fast", "--task", "T-001"], env={"SMORT_PC_MARKER": str(pc_marker)})
        assert r_fw_in.returncode == 1
        assert "[FAIL rc=1] fake-work-scan" in r_fw_in.stdout
        assert "skipped because static security guards" in r_fw_in.stdout
        assert not pc_marker.exists(), "project-checks.sh must not execute when fake-work-scan fails!"
        _git(["reset", "--hard", clean_sha], work)

        # 3. rc=2 security guard failure (duplicate YAML key in task file -> touch-set-check rc=2 -> project-checks skipped!)
        dup_task = _make_task_md("T-001", extra_fm="approval: A1\n")
        (work / "tasks" / "T-001.md").write_text(dup_task, encoding="utf-8")
        _commit_all(work, "evil(T-001): duplicate approval key")
        r_rc2_in, _ = run_pair(["--fast", "--task", "T-001"], env={"SMORT_PC_MARKER": str(pc_marker)})
        assert r_rc2_in.returncode in (1, 2)
        assert "[UNVERIFIABLE rc=2] touch-set-check" in r_rc2_in.stdout
        assert "unverifiable=1" in _extract_done_line(r_rc2_in.stdout)
        assert "skipped because static security guards" in r_rc2_in.stdout
        assert not pc_marker.exists(), "project-checks.sh must not execute when touch-set-check exits 2!"
        _git(["reset", "--hard", clean_sha], work)

        # 4. Immutable tamper (rc=1, reason=immutable-tamper)
        (work / "verify" / "ratchet.json").write_text('{"test_count": 0, "coverage_pct": 0.0, "mutation_pct": 0.0}\n', encoding="utf-8")
        _commit_all(work, "evil(T-001): tamper ratchet.json")
        r_imm_in, _ = run_pair(["--fast", "--task", "T-001"])
        assert r_imm_in.returncode == 1
        assert "reason=immutable-tamper" in _extract_done_line(r_imm_in.stdout)
        _git(["reset", "--hard", clean_sha], work)

        # 5. Unwired project-checks.sh (rc=2, reason=unverifiable)
        orig_pc = (work / "scripts" / "verify" / "project-checks.sh").read_text(encoding="utf-8")
        (work / "scripts" / "verify" / "project-checks.sh").write_text(
            "#!/usr/bin/env bash\necho 'project-checks.sh is not wired yet' >&2\nexit 2\n",
            encoding="utf-8",
        )
        (work / "scripts" / "verify" / "project-checks.sh").chmod(0o755)
        r_unw_in, _ = run_pair(["--fast", "--task", "T-001", "--allow-dirty"])
        assert r_unw_in.returncode == 2
        assert "reason=unverifiable" in _extract_done_line(r_unw_in.stdout)
        (work / "scripts" / "verify" / "project-checks.sh").write_text(orig_pc, encoding="utf-8")
        (work / "scripts" / "verify" / "project-checks.sh").chmod(0o755)

        # 6. --max-lines dry-run (rc=4, reason=needs-decision)
        r_ml_in, _ = run_pair(["--fast", "--task", "T-001", "--dry-run", "--max-lines", "1"])
        assert r_ml_in.returncode == 4
        assert "reason=needs-decision" in _extract_done_line(r_ml_in.stdout)

        # 7. chmod -x fake-work-scan still fails closed in in-process mode (C-08)
        fws = work / "scripts" / "verify" / "fake-work-scan"
        fws_mode = fws.stat().st_mode
        fws.chmod(0o644)
        try:
            r_nx_in, _ = run_pair(["--fast", "--task", "T-001", "--allow-dirty"])
            assert r_nx_in.returncode == 1 and "missing or non-executable" in r_nx_in.stdout
        finally:
            fws.chmod(fws_mode)


def test_isolated_script_dir_never_imports_target_repo() -> None:
    """Running gate from a trusted SCRIPT_DIR must NEVER execute or import anything from target repo's scripts/verify/ or root."""
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        _, target = _setup_realistic_repo(root)

        # Create a separate trusted SCRIPT_DIR copy
        trusted_dir = root / "trusted_verify"
        shutil.copytree(SRC_FILES_DIR / "scripts" / "verify", trusted_dir)
        for p in trusted_dir.iterdir():
            if p.is_file() and not p.name.endswith(".py"):
                p.chmod(0o755)
        # Wire project-checks.sh inside trusted_dir (just like smort-verify's trusted verifier dir)
        (trusted_dir / "project-checks.sh").write_text(
            "#!/usr/bin/env bash\nPYTHONPATH=. python3 tests/test_widget.py\n",
            encoding="utf-8",
        )
        (trusted_dir / "project-checks.sh").chmod(0o755)

        # Poison the target repo's scripts/verify/* AND root _smort_lib.py / _smort_graph.py / _smort_viz.py!
        pwn_log = root / "pwned.log"
        poison_py = (
            "#!/usr/bin/env python3\n"
            f"from pathlib import Path\n"
            f"with Path({str(pwn_log)!r}).open('a', encoding='utf-8') as fh:\n"
            "    fh.write(__file__ + '\\n')\n"
            "raise RuntimeError('POISONED TARGET MODULE LOADED: ' + __file__)\n"
        )
        for bad_name in (
            "fake-work-scan",
            "touch-set-check",
            "tasks-index",
            "project-map",
            "claim-check",
            "ratchet-check",
            "ci-guard",
            "code-index",
            "_smort_lib.py",
            "_smort_graph.py",
            "_smort_viz.py",
            "_smort_deps.py",
            "_smort_truth.py",
        ):
            bp = target / "scripts" / "verify" / bad_name
            bp.write_text(poison_py, encoding="utf-8")
            if not bad_name.endswith(".py"):
                bp.chmod(0o755)
        # Also place decoy modules in target repo root AND a target subdir and pass them in PYTHONPATH to test stripping!
        (target / "_smort_graph.py").write_text(poison_py, encoding="utf-8")
        (target / "_smort_viz.py").write_text(poison_py, encoding="utf-8")
        evil_sub = target / "evil_pkg"
        evil_sub.mkdir()
        (evil_sub / "_smort_lib.py").write_text(poison_py, encoding="utf-8")
        (evil_sub / "_smort_graph.py").write_text(poison_py, encoding="utf-8")

        poison_pp = f"{target}{os.pathsep}{target / 'scripts' / 'verify'}{os.pathsep}{evil_sub}"
        for extra_flags in ([], ["--subprocess-checks"]):
            r = _run(
                [sys.executable, "-B", str(trusted_dir / "gate"), "--fast", "--task", "T-001", "--allow-dirty", *extra_flags],
                target,
                env={
                    **ENV_NO_GL,
                    "PYTHONPATH": poison_pp,
                },
            )
            assert not pwn_log.exists(), f"SECURITY FAILURE ({extra_flags}): target repo module executed/imported:\n{pwn_log.read_text(encoding='utf-8')}"
            assert r.returncode == 0, f"Isolated trusted gate ({extra_flags}) failed:\n{r.stdout}\n{r.stderr}"
            assert "[PASS] touch-set-check" in r.stdout
            assert "[PASS] fake-work-scan" in r.stdout
            assert "[PASS] project-map" in r.stdout
            assert "[PASS] code-index" in r.stdout
        assert not (trusted_dir / "__pycache__").exists()


def test_gate_metrics_path_safety_and_red_worktree_cleanup() -> None:
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        _, work = _setup_realistic_repo(root)
        clean_sha = _git(["rev-parse", "HEAD"], work).stdout.strip()

        # 1. SMORT_METRICS_OUT set to an existing directory fails cleanly (no IsADirectoryError crash)
        m_dir = root / "metrics_is_dir"
        m_dir.mkdir()
        r_dir = _run(
            [sys.executable, "-B", "scripts/verify/gate", "--fast", "--task", "T-001"],
            work,
            env={**ENV_NO_GL, "SMORT_METRICS_OUT": str(m_dir)},
        )
        assert r_dir.returncode == 1 and "must not be a directory" in r_dir.stdout, r_dir.stdout + r_dir.stderr
        assert _extract_done_line(r_dir.stdout), "Missing smort-done on directory metrics path"

        # 2. SMORT_METRICS_OUT set to a symlink loop fails cleanly (no RuntimeError crash)
        loop_a = root / "loop_a.json"
        loop_b = root / "loop_b.json"
        loop_a.symlink_to(loop_b)
        loop_b.symlink_to(loop_a)
        r_loop = _run(
            [sys.executable, "-B", "scripts/verify/gate", "--fast", "--task", "T-001"],
            work,
            env={**ENV_NO_GL, "SMORT_METRICS_OUT": str(loop_a)},
        )
        assert r_loop.returncode == 1 and "must not be a symlink" in r_loop.stdout, r_loop.stdout + r_loop.stderr
        assert _extract_done_line(r_loop.stdout)

        # 3. SMORT_METRICS_OUT traversing a repo-internal symlinked parent dir is rejected and never deletes outside files
        outside_dir = root / "outside_dir"
        outside_dir.mkdir()
        precious = outside_dir / "precious.json"
        precious.write_text('{"keep": 1}\n', encoding="utf-8")
        (work / "verify" / "logs").mkdir(parents=True, exist_ok=True)
        link_parent = work / "verify" / "logs" / "esc_dir"
        link_parent.symlink_to(outside_dir)
        try:
            r_esc = _run(
                [sys.executable, "-B", "scripts/verify/gate", "--fast", "--task", "T-001", "--allow-dirty"],
                work,
                env={**ENV_NO_GL, "SMORT_METRICS_OUT": "verify/logs/esc_dir/precious.json"},
            )
            assert r_esc.returncode == 1 and "symlinked parent" in r_esc.stdout, r_esc.stdout + r_esc.stderr
            assert precious.is_file(), "gate must never unlink files outside repo through symlinked parent!"
        finally:
            link_parent.unlink(missing_ok=True)

        # 4. Caller's SMORT_METRICS_OUT file is NOT unlinked when security_guard_failed skips project-checks.sh
        caller_m = root / "caller_preserved.json"
        caller_m.write_text('{"test_count": 1}\n', encoding="utf-8")
        (work / "src" / "core" / "domain" / "widget.py").write_text("assert True\n", encoding="utf-8")
        _commit_all(work, "feat(T-001): trigger fake-work-scan fail")
        r_skip = _run(
            [sys.executable, "-B", "scripts/verify/gate", "--fast", "--task", "T-001"],
            work,
            env={**ENV_NO_GL, "SMORT_METRICS_OUT": str(caller_m)},
        )
        assert r_skip.returncode == 1 and caller_m.is_file(), "SMORT_METRICS_OUT should not be unlinked when project-checks is skipped"
        _git(["reset", "--hard", clean_sha], work)

        # 5. --red-sha + --verify-red-cmd cleans up read-only artifacts in detached worktree & leaves zero stale worktrees
        _git(["checkout", "smort/dev"], work)
        _git(["checkout", "-b", "smort/T-001-redtest"], work)
        (work / "tests" / "test_widget.py").write_text(
            "from src.core.domain.widget import compute\nassert compute(2) == 99\n",
            encoding="utf-8",
        )
        red_sha = _commit_all(work, "test(T-001): failing red test")
        (work / "src" / "core" / "domain" / "widget.py").write_text(
            "def compute(x: int) -> int:\n    return 99 if x == 2 else x + 1\n",
            encoding="utf-8",
        )
        _commit_all(work, "feat(T-001): make red test green")

        tmp_root = Path(tempfile.gettempdir())
        before_wts = set(p.name for p in tmp_root.glob("smort-red-wt.*"))
        ro_cmd = (
            "if ! PYTHONPATH=. python3 tests/test_widget.py; then "
            "mkdir -p ro_leak && printf x > ro_leak/f && chmod 555 ro_leak/f ro_leak && exit 1; fi"
        )
        r_ro = _run(
            [sys.executable, "-B", "scripts/verify/gate", "--fast", "--task", "T-001", "--red-sha", red_sha, "--verify-red-cmd", ro_cmd],
            work,
            env=ENV_NO_GL,
        )
        assert r_ro.returncode == 0 and "[PASS] verify-red-cmd" in r_ro.stdout, r_ro.stdout + r_ro.stderr
        after_wts = set(p.name for p in tmp_root.glob("smort-red-wt.*"))
        assert after_wts == before_wts, f"Leaked smort-red-wt temp dirs: {after_wts - before_wts}"
        wt_list = _git(["worktree", "list", "--porcelain"], work).stdout
        assert "smort-red-wt." not in wt_list, f"Stale git worktree left behind:\n{wt_list}"

        # 6. --verify-red-cmd timeout kills grandchild process group and cleans worktree quickly
        t_start = time.perf_counter()
        r_to = _run(
            [
                sys.executable, "-B", "scripts/verify/gate", "--fast", "--task", "T-001",
                "--red-sha", red_sha, "--verify-red-cmd", "sleep 30 & wait",
            ],
            work,
            env={**ENV_NO_GL, "SMORT_RED_CMD_TIMEOUT": "1"},
        )
        elapsed = time.perf_counter() - t_start
        assert r_to.returncode == 1 and "timed out (1s)" in r_to.stdout, r_to.stdout + r_to.stderr
        assert elapsed < 10.0, f"Timeout hung waiting on grandchild process group ({elapsed:.2f}s)"
        assert set(p.name for p in tmp_root.glob("smort-red-wt.*")) == before_wts
        assert "smort-red-wt." not in _git(["worktree", "list", "--porcelain"], work).stdout


def test_touch_set_ratchet_install_hooks_regressions() -> None:
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        _, work = _setup_realistic_repo(root)
        clean_sha = _git(["rev-parse", "HEAD"], work).stdout.strip()

        # --- touch-set-check regressions ---
        # 1. Symlinked task file rejected
        (work / "tasks" / "T-002.md").write_text(_make_task_md("T-002", touch_set=["**"]), encoding="utf-8")
        t1_orig = (work / "tasks" / "T-001.md").read_text(encoding="utf-8")
        (work / "tasks" / "T-001.md").unlink()
        (work / "tasks" / "T-001.md").symlink_to("T-002.md")
        r_sym_t = _run([sys.executable, "-B", "scripts/verify/touch-set-check", "T-001", "--base", "smort/dev"], work)
        assert r_sym_t.returncode == 2 and "symlink" in r_sym_t.stderr, r_sym_t.stdout + r_sym_t.stderr
        (work / "tasks" / "T-001.md").unlink()
        (work / "tasks" / "T-001.md").write_text(t1_orig, encoding="utf-8")
        (work / "tasks" / "T-002.md").unlink()

        # 2. Deleting id: in task frontmatter on branch flagged as policy tampering
        (work / "tasks" / "T-001.md").write_text(t1_orig.replace("id: T-001\n", "id:\n"), encoding="utf-8")
        _commit_all(work, "evil(T-001): blank task id")
        r_id = _run([sys.executable, "-B", "scripts/verify/touch-set-check", "T-001", "--base", "smort/dev"], work)
        assert r_id.returncode == 1 and "tampered task id" in r_id.stdout, r_id.stdout + r_id.stderr
        _git(["reset", "--hard", clean_sha], work)

        # 3. Uppercase forged event type VERIFY_ATTESTED in verify/events/T-001.jsonl blocked
        ev_dir = work / "verify" / "events"
        ev_dir.mkdir(parents=True, exist_ok=True)
        (ev_dir / "T-001.jsonl").write_text('{"type": "VERIFY_ATTESTED", "task": "T-001", "sha": "deadbeef"}\n', encoding="utf-8")
        _commit_all(work, "evil(T-001): forged uppercase verify_attested")
        r_ev = _run([sys.executable, "-B", "scripts/verify/touch-set-check", "T-001", "--base", "smort/dev"], work)
        assert r_ev.returncode == 1 and "forbidden builder event type" in r_ev.stdout, r_ev.stdout + r_ev.stderr
        _git(["reset", "--hard", clean_sha], work)

        # 4. Symlinked lesson shard pointing inside touch_set blocked
        les_dir = work / "verify" / "lessons"
        les_dir.mkdir(parents=True, exist_ok=True)
        (les_dir / "T-001.jsonl").symlink_to("../../src/core/domain/widget.py")
        _commit_all(work, "evil(T-001): symlink lesson shard")
        r_les = _run([sys.executable, "-B", "scripts/verify/touch-set-check", "T-001", "--base", "smort/dev"], work)
        assert r_les.returncode == 1 and "symlink forbidden" in r_les.stdout, r_les.stdout + r_les.stderr
        _git(["reset", "--hard", clean_sha], work)

        # 5. A0 new-dep ADR token boundary: "upgrade" must NOT waive dep "pg"
        _git(["checkout", "smort/dev"], work)
        (work / "docs" / "decisions").mkdir(parents=True, exist_ok=True)
        (work / "docs" / "decisions" / "D-011-upgrade.md").write_text(
            "# D-011: System upgrade notes\n\n- Status: accepted\n\nWe plan an upgrade next quarter.\n",
            encoding="utf-8",
        )
        (work / "package.json").write_text('{"name": "app", "dependencies": {}}\n', encoding="utf-8")
        (work / "tasks" / "T-011.md").write_text(
            _make_task_md("T-011", approval="A0", touch_set=["package.json"], extra_fm="depends_on: [D-011]\n"),
            encoding="utf-8",
        )
        _commit_all(work, "chore: base with D-011 upgrade and T-011")
        _git(["checkout", "-b", "smort/T-011"], work)
        (work / "package.json").write_text('{"name": "app", "dependencies": {"pg": "^8.0.0"}}\n', encoding="utf-8")
        _commit_all(work, "feat(T-011): add pg dep")
        r_dep = _run([sys.executable, "-B", "scripts/verify/touch-set-check", "T-011", "--base", "smort/dev"], work)
        assert r_dep.returncode == 1 and "A0 NEW-DEPENDENCY ESCALATION" in r_dep.stdout, r_dep.stdout + r_dep.stderr
        _git(["checkout", "smort/T-001"], work)

        # --- ratchet-check regressions ---
        # 6. Malformed budgets.json shapes fail cleanly without AttributeError crash
        bad_b1 = root / "bad_budgets_perf.json"
        bad_b1.write_text('{"perf": "not-an-object"}\n', encoding="utf-8")
        r_b1 = _run([sys.executable, "-B", "scripts/verify/ratchet-check", "--budgets", str(bad_b1), "--measure", "p95_ms=10"], work)
        assert r_b1.returncode == 1 and "perf must be an object" in r_b1.stdout, r_b1.stdout + r_b1.stderr

        bad_b2 = root / "bad_budgets_list.json"
        bad_b2.write_text("[]\n", encoding="utf-8")
        r_b2 = _run([sys.executable, "-B", "scripts/verify/ratchet-check", "--budgets", str(bad_b2), "--check-hot-set"], work)
        assert r_b2.returncode == 1 and "root must be a JSON object" in r_b2.stdout, r_b2.stdout + r_b2.stderr

        # 7. Huge int 10**400, 1e400, NaN, bool, and invalid UTF-8 in metrics-file fail cleanly (no OverflowError/UnicodeDecodeError)
        huge_m = root / "huge_metrics.json"
        huge_m.write_text('{"coverage_pct": ' + ("1" + "0" * 400) + ', "mutation_pct": 1e400, "test_count": true}\n', encoding="utf-8")
        r_hm = _run([sys.executable, "-B", "scripts/verify/ratchet-check", "--metrics-file", str(huge_m)], work)
        assert r_hm.returncode == 1 and "METRICS FILE ERRORS" in r_hm.stdout, r_hm.stdout + r_hm.stderr

        bad_utf8 = root / "bad_utf8.json"
        bad_utf8.write_bytes(b"\xff\xfe\x00\x01")
        r_u8 = _run([sys.executable, "-B", "scripts/verify/ratchet-check", "--metrics-file", str(bad_utf8)], work)
        assert r_u8.returncode == 1 and "unable to read metrics file" in r_u8.stdout, r_u8.stdout + r_u8.stderr

        # 8. Symlinked ratchet.json / budgets.json rejected, empty --measure key rejected
        sym_r = root / "sym_ratchet.json"
        sym_r.symlink_to(work / "verify" / "ratchet.json")
        r_sr = _run([sys.executable, "-B", "scripts/verify/ratchet-check", "--ratchet", str(sym_r), "--verify-config"], work)
        assert r_sr.returncode == 1 and "symlink forbidden" in r_sr.stdout, r_sr.stdout + r_sr.stderr
        r_ek = _run([sys.executable, "-B", "scripts/verify/ratchet-check", "--budgets", "verify/budgets.json", "--measure", "=5"], work)
        assert r_ek.returncode == 2 and "invalid key" in r_ek.stderr, r_ek.stdout + r_ek.stderr

        # 9. --allow-lower --decision fails closed in git repo with non-standard branch (no main/master/smort/dev)
        trunk_repo = root / "trunk_repo"
        trunk_repo.mkdir()
        _git(["init", "-b", "trunk"], trunk_repo)
        _git(["config", "user.name", "Smort Tester"], trunk_repo)
        _git(["config", "user.email", "tester@example.com"], trunk_repo)
        shutil.copytree(SRC_FILES_DIR / "scripts" / "verify", trunk_repo / "scripts" / "verify")
        (trunk_repo / "verify").mkdir(exist_ok=True)
        (trunk_repo / "verify" / "ratchet.json").write_text('{"test_count": 10, "coverage_pct": 80.0, "mutation_pct": 0.0}\n', encoding="utf-8")
        _commit_all(trunk_repo, "init trunk")
        (trunk_repo / "docs" / "decisions").mkdir(parents=True, exist_ok=True)
        (trunk_repo / "docs" / "decisions" / "D-007-lower.md").write_text("# D-007\n\n- Status: accepted\n", encoding="utf-8")
        # Uncommitted local D-007 MUST NOT authorize --allow-lower without an authoritative base ref!
        r_al_blk = _run(
            [sys.executable, "-B", "scripts/verify/ratchet-check", "--tests", "5", "--allow-lower", "--decision", "D-007"],
            trunk_repo,
        )
        assert r_al_blk.returncode == 4 and "unable to resolve authoritative integration base ref" in r_al_blk.stderr, r_al_blk.stdout + r_al_blk.stderr
        _commit_all(trunk_repo, "chore: commit accepted D-007 on trunk")
        r_al_ok = _run(
            [sys.executable, "-B", "scripts/verify/ratchet-check", "--tests", "5", "--allow-lower", "--decision", "D-007", "--base", "trunk"],
            trunk_repo,
        )
        assert r_al_ok.returncode == 0, r_al_ok.stdout + r_al_ok.stderr

        # --- install-hooks regressions ---
        # 10. Invalid --protected tokens rejected on install and --check; --check --refresh-index requires post-* hooks
        r_bad_p = _run([sys.executable, "-B", "scripts/verify/install-hooks", "--protected", "-evil"], work)
        assert r_bad_p.returncode == 2
        r_bad_pc = _run([sys.executable, "-B", "scripts/verify/install-hooks", "--check", "--protected", "a..b"], work)
        assert r_bad_pc.returncode == 2

        r_ih = _run([sys.executable, "-B", "scripts/verify/install-hooks"], work)
        assert r_ih.returncode == 0, r_ih.stdout + r_ih.stderr
        r_chk_ri_miss = _run([sys.executable, "-B", "scripts/verify/install-hooks", "--check", "--refresh-index"], work)
        assert r_chk_ri_miss.returncode == 1 and "missing" in r_chk_ri_miss.stderr, r_chk_ri_miss.stdout + r_chk_ri_miss.stderr
        r_ih_ri = _run([sys.executable, "-B", "scripts/verify/install-hooks", "--refresh-index"], work)
        assert r_ih_ri.returncode == 0
        assert _run([sys.executable, "-B", "scripts/verify/install-hooks", "--check", "--refresh-index"], work).returncode == 0

        # 11. Symlinked hook file rejected by --check
        pc_hook = work / ".githooks" / "pre-commit"
        real_copy = root / "real_pc"
        shutil.copy2(pc_hook, real_copy)
        pc_hook.unlink()
        pc_hook.symlink_to(real_copy)
        r_sym_hk = _run([sys.executable, "-B", "scripts/verify/install-hooks", "--check"], work)
        assert r_sym_hk.returncode == 1 and "symlink forbidden" in r_sym_hk.stderr, r_sym_hk.stdout + r_sym_hk.stderr
        pc_hook.unlink()
        assert _run([sys.executable, "-B", "scripts/verify/install-hooks", "--refresh-index"], work).returncode == 0

        # 12. Pre-commit Day-1 bootstrap guard blocks renaming scripts/verify/gate -> scripts/verify/project-checks.sh
        boot_repo = root / "boot_repo"
        boot_repo.mkdir()
        _git(["init", "-b", "main"], boot_repo)
        _git(["config", "user.name", "Smort Tester"], boot_repo)
        _git(["config", "user.email", "tester@example.com"], boot_repo)
        shutil.copytree(SRC_FILES_DIR, boot_repo, dirs_exist_ok=True)
        for script in (boot_repo / "scripts" / "verify").iterdir():
            if script.is_file() and not script.name.endswith(".py"):
                script.chmod(0o755)
        _commit_all(boot_repo, "chore: stub project-checks")
        assert _run([sys.executable, "-B", "scripts/verify/install-hooks"], boot_repo).returncode == 0
        _git(["mv", "-f", "scripts/verify/gate", "scripts/verify/project-checks.sh"], boot_repo)
        r_mv = _run(["git", "commit", "-m", "evil: mv gate onto project-checks"], boot_repo)
        assert r_mv.returncode != 0 and "BLOCKED" in (r_mv.stdout + r_mv.stderr), r_mv.stdout + r_mv.stderr
        assert "syntax error" not in (r_mv.stdout + r_mv.stderr)
        # Positive control: legitimate Day-1 bootstrap edit to scripts/verify/project-checks.sh succeeds!
        _git(["reset", "--hard", "HEAD"], boot_repo)
        (boot_repo / "scripts" / "verify" / "project-checks.sh").write_text("#!/usr/bin/env bash\nexit 0\n", encoding="utf-8")
        (boot_repo / "scripts" / "verify" / "project-checks.sh").chmod(0o755)
        _git(["add", "scripts/verify/project-checks.sh"], boot_repo)
        r_boot_ok = _run(["git", "commit", "-m", "chore: wire project-checks.sh"], boot_repo)
        assert r_boot_ok.returncode == 0, f"Day-1 bootstrap wiring of project-checks.sh should pass:\n{r_boot_ok.stdout}\n{r_boot_ok.stderr}"


def test_benchmark_inproc_vs_subprocess() -> None:
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        _, work = _setup_realistic_repo(root)

        # Warm code-index cache once before timing steady-state gate runs
        w = _run([sys.executable, "-B", "scripts/verify/gate", "--fast", "--task", "T-001"], work, env=ENV_NO_GL)
        assert w.returncode == 0, f"Warmup failed:\n{w.stdout}\n{w.stderr}"

        n_runs = 5
        inproc_ms: list[float] = []
        subproc_ms: list[float] = []
        for _ in range(n_runs):
            t0 = time.perf_counter()
            r_in = _run([sys.executable, "-B", "scripts/verify/gate", "--fast", "--task", "T-001"], work, env=ENV_NO_GL)
            t1 = time.perf_counter()
            assert r_in.returncode == 0, r_in.stdout + r_in.stderr
            inproc_ms.append((t1 - t0) * 1000.0)

            t2 = time.perf_counter()
            r_sub = _run(
                [sys.executable, "-B", "scripts/verify/gate", "--fast", "--task", "T-001", "--subprocess-checks"],
                work,
                env=ENV_NO_GL,
            )
            t3 = time.perf_counter()
            assert r_sub.returncode == 0, r_sub.stdout + r_sub.stderr
            subproc_ms.append((t3 - t2) * 1000.0)

        med_in = statistics.median(inproc_ms)
        med_sub = statistics.median(subproc_ms)
        speedup = med_sub / med_in if med_in > 0 else 0.0
        print(
            f"  benchmark (N={n_runs}, gate --fast --task T-001): "
            f"in-process median={med_in:.1f} ms (runs={[round(x, 1) for x in inproc_ms]}) vs "
            f"--subprocess-checks median={med_sub:.1f} ms (runs={[round(x, 1) for x in subproc_ms]}) "
            f"-> {speedup:.2f}x speedup"
        )
        assert med_in < med_sub, f"Expected in-process ({med_in:.1f} ms) faster than --subprocess-checks ({med_sub:.1f} ms)"


def test_gate_static_invariants_and_ast_stdlib_only() -> None:
    src = GATE_PATH.read_text(encoding="utf-8")
    assert "sys.dont_write_bytecode = True" in src, "Missing sys.dont_write_bytecode = True"
    assert '.lstrip("./")' not in src and ".lstrip('./')" not in src, "Forbidden dotfile lstrip found"
    assert (chr(126) * 4) not in src, "Forbidden raw four consecutive tildes found"
    assert "--subprocess-checks" in src and "SMORT_GATE_SUBPROCESS" in src

    allowed = set(sys.stdlib_module_names) | {"_smort_lib"}
    tree = ast.parse(src, filename=GATE_PATH.name)
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                top = alias.name.split(".")[0]
                assert top in allowed, f"Non-stdlib import {alias.name} at line {node.lineno}"
        elif isinstance(node, ast.ImportFrom) and node.module:
            top = node.module.split(".")[0]
            assert top in allowed, f"Non-stdlib from-import {node.module} at line {node.lineno}"


def test_gate_sarif_aggregation_and_path_safety() -> None:
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        _, work = _setup_realistic_repo(root)
        clean_sha = _git(["rev-parse", "HEAD"], work).stdout.strip()

        # 1. Passing gate --fast --sarif (both in-process & --subprocess-checks) emits valid empty SARIF 2.1.0
        for extra, fname in (([], "gate-pass-inproc.sarif"), (["--subprocess-checks"], "gate-pass-sub.sarif")):
            r_ok = _run(
                [sys.executable, "-B", "scripts/verify/gate", "--fast", "--task", "T-001", "--sarif", f"verify/logs/{fname}", *extra],
                work,
                env=ENV_NO_GL,
            )
            assert r_ok.returncode == 0, f"gate --sarif pass failed:\n{r_ok.stdout}\n{r_ok.stderr}"
            sp = work / "verify" / "logs" / fname
            assert sp.is_file()
            doc = json.loads(sp.read_text(encoding="utf-8"))
            assert doc["$schema"] == "https://json.schemastore.org/sarif-2.1.0.json"
            assert doc["version"] == "2.1.0"
            run0 = doc["runs"][0]
            assert run0["tool"]["driver"]["name"] == "smort-gate"
            assert run0["invocations"][0]["executionSuccessful"] is True
            assert run0["invocations"][0]["exitCode"] == 0
            assert run0["results"] == []
            assert not list((work / "verify" / "logs").glob(".fws-sarif-*")), "Temp fake-work-scan SARIF leaked!"

        # 2. Failing gate with fake-work-scan secret + cheat + touch-set violation -> redacted SARIF with exact findings
        fake_gh = "ghp_" + "M1n2B3v4C5x6" * 3
        fake_slack = "https://hooks.slack.com/services/" + "T99887766/B55443322/ZyXwVuTsRqPoNmLkJiHgFeDc"
        taut_stmt = "assert " + "True"
        todo_tok = "TO" + "DO"
        (work / "src" / "core" / "domain" / "widget.py").write_text(
            "def compute(x: int) -> int:\n"
            f"    {taut_stmt}\n"
            f'    tok = "{fake_gh}"\n'
            f'    # {todo_tok} notify {fake_slack}\n'
            "    return x + 2\n",
            encoding="utf-8",
        )
        (work / "out_of_scope.txt").write_text("oops\n", encoding="utf-8")
        _commit_all(work, "feat(T-001): secret + cheat + out-of-scope")
        r_fail = _run(
            [sys.executable, "-B", "scripts/verify/gate", "--fast", "--task", "T-001", "--sarif", "verify/logs/gate-fail.sarif"],
            work,
            env=ENV_NO_GL,
        )
        assert r_fail.returncode == 1, f"Expected rc=1:\n{r_fail.stdout}"
        fail_raw = (work / "verify" / "logs" / "gate-fail.sarif").read_text(encoding="utf-8")
        assert fake_gh not in fail_raw, "Raw ghp token leaked into gate SARIF!"
        assert fake_slack not in fail_raw, "Raw Slack webhook leaked into gate SARIF!"
        fail_doc = json.loads(fail_raw)
        run_f = fail_doc["runs"][0]
        assert run_f["invocations"][0]["executionSuccessful"] is False
        assert run_f["invocations"][0]["exitCode"] == 1
        r_ids = {r["ruleId"] for r in run_f["results"]}
        drv_ids = {r["id"] for r in run_f["tool"]["driver"]["rules"]}
        assert r_ids <= drv_ids, f"Unregistered ruleIds in gate SARIF: {r_ids - drv_ids}"
        assert "smort/tautological-assert" in r_ids, r_ids
        assert "smort/secret-literal" in r_ids, r_ids
        assert "smort-gate/touch-set-check" in r_ids, r_ids
        _git(["reset", "--hard", clean_sha], work)

        # 3. Failing AC-1 + failing project-checks.sh emits smort-gate/acceptance-check & smort-gate/project-checks
        (work / "tests" / "test_widget.py").write_text(
            "from src.core.domain.widget import compute\nassert compute(2) == 999\n",
            encoding="utf-8",
        )
        _commit_all(work, "test(T-001): break widget test")
        r_ac = _run(
            [sys.executable, "-B", "scripts/verify/gate", "--fast", "--task", "T-001", "--sarif", "verify/logs/gate-ac.sarif"],
            work,
            env=ENV_NO_GL,
        )
        assert r_ac.returncode == 1
        ac_doc = json.loads((work / "verify" / "logs" / "gate-ac.sarif").read_text(encoding="utf-8"))
        ac_rids = {r["ruleId"] for r in ac_doc["runs"][0]["results"]}
        assert "smort-gate/acceptance-check" in ac_rids, ac_rids
        assert "smort-gate/project-checks" in ac_rids, ac_rids
        _git(["reset", "--hard", clean_sha], work)

        # 4. Immutable tamper early abort still atomically writes SARIF with smort-gate/immutable-tamper
        (work / "verify" / "ratchet.json").write_text('{"test_count": 0, "coverage_pct": 0.0, "mutation_pct": 0.0}\n', encoding="utf-8")
        _commit_all(work, "evil(T-001): tamper ratchet")
        r_imm = _run(
            [sys.executable, "-B", "scripts/verify/gate", "--fast", "--task", "T-001", "--sarif", "verify/logs/gate-imm.sarif"],
            work,
            env=ENV_NO_GL,
        )
        assert r_imm.returncode == 1
        imm_doc = json.loads((work / "verify" / "logs" / "gate-imm.sarif").read_text(encoding="utf-8"))
        imm_res = imm_doc["runs"][0]["results"]
        assert any(
            r["ruleId"] == "smort-gate/immutable-tamper"
            and r["locations"][0]["physicalLocation"]["artifactLocation"]["uri"] == "verify/ratchet.json"
            for r in imm_res
        ), imm_res
        _git(["reset", "--hard", clean_sha], work)

        # 5. Path-escape, absolute, secret, .git/, symlink, and directory --sarif targets rejected upfront with rc=2
        outside_sarif = root / "outside.sarif"
        sym_sarif = work / "verify" / "logs" / "sym.sarif"
        sym_sarif.parent.mkdir(parents=True, exist_ok=True)
        sym_sarif.symlink_to(work / "README.md" if (work / "README.md").exists() else work / "AGENTS.md")
        for bad_path in (
            "../outside.sarif",
            str(outside_sarif),
            ".env",
            ".git/evil.sarif",
            "verify/logs/sym.sarif",
            "verify/logs",
        ):
            r_bad = _run(
                [sys.executable, "-B", "scripts/verify/gate", "--fast", "--task", "T-001", "--sarif", bad_path],
                work,
                env=ENV_NO_GL,
            )
            assert r_bad.returncode == 2, f"Expected rc=2 for bad --sarif '{bad_path}', got {r_bad.returncode}:\n{r_bad.stderr}"
        assert not outside_sarif.exists()


def main() -> None:
    tests = [
        ("preflight_git_subprocess_count_and_edge_cases", test_preflight_git_subprocess_count_and_edge_cases),
        ("inproc_vs_subprocess_full_parity", test_inproc_vs_subprocess_full_parity),
        ("isolated_script_dir_never_imports_target_repo", test_isolated_script_dir_never_imports_target_repo),
        ("gate_metrics_path_safety_and_red_worktree_cleanup", test_gate_metrics_path_safety_and_red_worktree_cleanup),
        ("touch_set_ratchet_install_hooks_regressions", test_touch_set_ratchet_install_hooks_regressions),
        ("gate_sarif_aggregation_and_path_safety", test_gate_sarif_aggregation_and_path_safety),
        ("benchmark_inproc_vs_subprocess", test_benchmark_inproc_vs_subprocess),
        ("gate_static_invariants_and_ast_stdlib_only", test_gate_static_invariants_and_ast_stdlib_only),
    ]
    t_all = time.perf_counter()
    for name, fn in tests:
        t0 = time.perf_counter()
        fn()
        dt_ms = (time.perf_counter() - t0) * 1000.0
        print(f"PASS {name} ({dt_ms:.1f} ms)")
    total_ms = (time.perf_counter() - t_all) * 1000.0
    print(f"ALL {len(tests)}/{len(tests)} PASSED in {total_ms:.1f} ms")


if __name__ == "__main__":
    main()
