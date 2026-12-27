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
        # Also place decoy modules in target repo root and pass target scripts/verify in PYTHONPATH to test stripping!
        (target / "_smort_graph.py").write_text(poison_py, encoding="utf-8")
        (target / "_smort_viz.py").write_text(poison_py, encoding="utf-8")

        r = _run(
            [sys.executable, "-B", str(trusted_dir / "gate"), "--fast", "--task", "T-001", "--allow-dirty"],
            target,
            env={
                **ENV_NO_GL,
                "PYTHONPATH": f"{target}{os.pathsep}{target / 'scripts' / 'verify'}",
            },
        )
        assert not pwn_log.exists(), f"SECURITY FAILURE: target repo module executed/imported:\n{pwn_log.read_text(encoding='utf-8')}"
        assert r.returncode == 0, f"Isolated trusted gate failed:\n{r.stdout}\n{r.stderr}"
        assert "[PASS] touch-set-check" in r.stdout
        assert "[PASS] fake-work-scan" in r.stdout
        assert "[PASS] project-map" in r.stdout
        assert "[PASS] code-index" in r.stdout
        assert not (trusted_dir / "__pycache__").exists()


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


def main() -> None:
    tests = [
        ("preflight_git_subprocess_count_and_edge_cases", test_preflight_git_subprocess_count_and_edge_cases),
        ("inproc_vs_subprocess_full_parity", test_inproc_vs_subprocess_full_parity),
        ("isolated_script_dir_never_imports_target_repo", test_isolated_script_dir_never_imports_target_repo),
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
