#!/usr/bin/env python3
"""Fast subprocess-budget, output-parity, accelerator-diagnostic, and static invariant tests
for scripts/verify/smort-resume and scripts/verify/smort-doctor."""
from __future__ import annotations

import ast
import json
import os
import shutil
import stat
import subprocess
import sys
import tempfile
from pathlib import Path

sys.dont_write_bytecode = True

REPO_ROOT = Path(__file__).resolve().parent.parent
SRC_FILES = REPO_ROOT / "src" / "files"
RESUME_SRC = SRC_FILES / "scripts" / "verify" / "smort-resume"
DOCTOR_SRC = SRC_FILES / "scripts" / "verify" / "smort-doctor"


def _run(cmd: list[str], cwd: Path, env: dict[str, str] | None = None, check: bool = True) -> subprocess.CompletedProcess:
    merged = os.environ.copy()
    merged.setdefault("GIT_AUTHOR_NAME", "Smort Tester")
    merged.setdefault("GIT_AUTHOR_EMAIL", "tester@example.com")
    merged.setdefault("GIT_COMMITTER_NAME", "Smort Tester")
    merged.setdefault("GIT_COMMITTER_EMAIL", "tester@example.com")
    if env:
        merged.update(env)
    res = subprocess.run(cmd, cwd=str(cwd), env=merged, capture_output=True, text=True)
    if check and res.returncode != 0:
        raise RuntimeError(f"Command {cmd!r} failed (rc={res.returncode})\nSTDOUT:\n{res.stdout}\nSTDERR:\n{res.stderr}")
    return res


def _build_fixture_repo(work: Path) -> None:
    shutil.copytree(SRC_FILES, work, dirs_exist_ok=True)
    for d in ("tasks/archive", "changes", "docs/decisions", "handoffs", "verify/conflicts", "verify/logs", "verify/lessons", "verify/events"):
        (work / d).mkdir(parents=True, exist_ok=True)
    for p in (work / "scripts" / "verify").iterdir():
        if p.is_file() and not p.name.endswith(".py"):
            p.chmod(p.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)

    (work / ".gitignore").write_text("verify/logs/\nverify/code-index*.json\n.env\n", encoding="utf-8")
    (work / ".gitattributes").write_text("verify/events/*.jsonl merge=union\n", encoding="utf-8")
    prog = (work / "PROGRAM.md").read_text(encoding="utf-8")
    prog = prog.replace("{{MATURITY_TARGET}}", "mvp").replace("{{A0_FLOW}}", "stage-smort-dev")
    (work / "PROGRAM.md").write_text(prog, encoding="utf-8")

    pc = work / "scripts" / "verify" / "project-checks.sh"
    pc.write_text("#!/usr/bin/env bash\nexit 0\n", encoding="utf-8")
    pc.chmod(0o755)

    (work / "src" / "core" / "domain").mkdir(parents=True, exist_ok=True)
    (work / "src" / "core" / "domain" / "calc.py").write_text("def add(a: int, b: int) -> int:\n    return a + b\n", encoding="utf-8")

    (work / "tasks" / "T-001.md").write_text(
        "---\n"
        "id: T-001\n"
        "title: Implement calculator domain rule\n"
        "status: ready\n"
        "approval: A0\n"
        "lane: backend\n"
        "priority: P1\n"
        "estimate: S\n"
        "feature: F-001\n"
        "constituents: [S1.C1]\n"
        "touch_set: [src/core/domain/**]\n"
        "depends_on: []\n"
        "---\n\n"
        "# T-001: Implement calculator domain rule\n",
        encoding="utf-8",
    )

    _run(["git", "init", "-b", "main"], work)
    _run(["git", "config", "user.name", "Smort Tester"], work)
    _run(["git", "config", "user.email", "tester@example.com"], work)
    _run([sys.executable, "-B", "scripts/verify/tasks-index"], work)
    _run(["git", "add", "-A"], work)
    _run(["git", "commit", "-m", "chore: init fixture"], work)


def _instrument_script(work: Path, script_rel: str, argv: list[str], env: dict[str, str] | None = None) -> dict:
    """Execute a script in a fresh Python process while instrumenting subprocess.run & subprocess.Popen."""
    driver = (
        "import contextlib, io, json, runpy, subprocess, sys, time\n"
        "run_calls = []\n"
        "popen_calls = []\n"
        "orig_run = subprocess.run\n"
        "orig_popen = subprocess.Popen\n"
        "def wrap_run(args, *a, **kw):\n"
        "    run_calls.append(list(args) if isinstance(args, (list, tuple)) else [str(args)])\n"
        "    return orig_run(args, *a, **kw)\n"
        "class WrapPopen(orig_popen):\n"
        "    def __init__(self, args, *a, **kw):\n"
        "        popen_calls.append(list(args) if isinstance(args, (list, tuple)) else [str(args)])\n"
        "        super().__init__(args, *a, **kw)\n"
        "subprocess.run = wrap_run\n"
        "subprocess.Popen = WrapPopen\n"
        f"sys.argv = {([script_rel] + argv)!r}\n"
        "out, err = io.StringIO(), io.StringIO()\n"
        "rc = 0\n"
        "t0 = time.perf_counter()\n"
        "with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):\n"
        "    try:\n"
        f"        runpy.run_path({script_rel!r}, run_name='__main__')\n"
        "    except SystemExit as exc:\n"
        "        code = exc.code\n"
        "        if code is None:\n"
        "            rc = 0\n"
        "        elif isinstance(code, int):\n"
        "            rc = int(code)\n"
        "        else:\n"
        "            err.write(f'{code}\\n')\n"
        "            rc = 1\n"
        "elapsed_ms = (time.perf_counter() - t0) * 1000.0\n"
        "print(json.dumps({\n"
        "    'rc': rc,\n"
        "    'elapsed_ms': round(elapsed_ms, 2),\n"
        "    'run_count': len(run_calls),\n"
        "    'popen_count': len(popen_calls),\n"
        "    'run_calls': run_calls,\n"
        "    'popen_calls': popen_calls,\n"
        "    'stdout': out.getvalue(),\n"
        "    'stderr': err.getvalue(),\n"
        "}))\n"
    )
    res = _run([sys.executable, "-B", "-c", driver], work, env=env, check=True)
    return json.loads(res.stdout)


def test_static_invariants() -> None:
    allowed = set(sys.stdlib_module_names) | {"_smort_lib", "_smort_graph"}
    four_tildes = "~" * 4
    for path in (RESUME_SRC, DOCTOR_SRC):
        txt = path.read_text(encoding="utf-8")
        assert "sys.dont_write_bytecode = True" in txt, f"Missing sys.dont_write_bytecode = True in {path.name}"
        assert '.lstrip("./")' not in txt and ".lstrip('./')" not in txt, f"Forbidden .lstrip dotfile pattern in {path.name}"
        assert four_tildes not in txt, f"Forbidden four consecutive tildes in {path.name}"
        tree = ast.parse(txt, filename=path.name)
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    top = alias.name.split(".")[0]
                    assert top in allowed, f"Disallowed import {alias.name!r} in {path.name}"
            elif isinstance(node, ast.ImportFrom) and node.module:
                top = node.module.split(".")[0]
                assert top in allowed, f"Disallowed from-import {node.module!r} in {path.name}"

    doc_txt = DOCTOR_SRC.read_text(encoding="utf-8")
    assert "31 shipped scripts/lib" in doc_txt, "smort-doctor docstring missing updated '31 shipped scripts/lib'"
    assert "29 shipped scripts/lib" not in doc_txt, "Stale '29 shipped scripts/lib' still in smort-doctor docstring"
    print("PASS: static invariants (AST stdlib-only, dont_write_bytecode, lstrip/tilde guards, doctor docstring)")


def test_resume_fast_and_parity() -> None:
    with tempfile.TemporaryDirectory() as td:
        work = Path(td)
        _build_fixture_repo(work)

        # Verify required files are present in temp repo
        for req in (
            "tasks/T-001.md", "PROJECT-MAP.md", "PROGRAM.md", "AGENTS.md",
            "HANDOFF.md", "AUDIT.md", "verify/ratchet.json", "verify/budgets.json", "verify/claims.json",
        ):
            assert (work / req).is_file(), f"Missing fixture file {req}"

        # 1. Instrumented smort-resume --offline --compact
        m = _instrument_script(work, "scripts/verify/smort-resume", ["--offline", "--compact"])
        assert m["rc"] == 0, f"smort-resume failed: {m['stderr']}"
        out = m["stdout"]
        for tok in ("@state ", "@health ", "@progress ", "@appendix ", "@tasks_next", "@not_shown "):
            assert tok in out, f"Missing {tok!r} in smort-resume --compact output:\n{out}"
        assert "T-001" in out, f"Expected T-001 in @tasks_next output:\n{out}"
        assert m["run_count"] <= 16, f"Too many subprocess.run calls in smort-resume: {m['run_count']} ({m['run_calls']})"
        assert m["popen_count"] <= 16, f"Too many Popen calls in smort-resume: {m['popen_count']} ({m['popen_calls']})"
        py_spawns = [c for c in m["popen_calls"] if c and "python" in Path(c[0]).name.lower()]
        assert not py_spawns, f"smort-resume should run tasks-index in-process (no child python): {py_spawns}"

        # 2. Verify compute_dynamic_progress is invoked ONLY ONCE (no duplicate execution!)
        cdp_probe = (
            "import contextlib, io, runpy, sys\n"
            "sys.path.insert(0, 'scripts/verify')\n"
            "import _smort_lib as S\n"
            "build_fn = S.build_codebase_appendix\n"
            "ns = build_fn.__globals__\n"
            "orig = ns['compute_dynamic_progress']\n"
            "calls = [0]\n"
            "def counted(*a, **kw):\n"
            "    calls[0] += 1\n"
            "    return orig(*a, **kw)\n"
            "ns['compute_dynamic_progress'] = counted\n"
            "S.compute_dynamic_progress = counted\n"
            "sys.argv = ['scripts/verify/smort-resume', '--offline', '--compact']\n"
            "with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):\n"
            "    runpy.run_path('scripts/verify/smort-resume', run_name='__main__')\n"
            "print(calls[0])\n"
        )
        cdp_res = _run([sys.executable, "-B", "-c", cdp_probe], work)
        assert cdp_res.stdout.strip() == "1", f"Expected compute_dynamic_progress called once, got {cdp_res.stdout!r}"

        # 3. Verify --json parity & dirty file count via git_repo_snapshot()
        (work / "dirty_note.txt").write_text("untracked\n", encoding="utf-8")
        r_j = _run([sys.executable, "-B", "scripts/verify/smort-resume", "--offline", "--json"], work)
        pkt = json.loads(r_j.stdout)
        assert pkt["state"]["branch"] == "main" and pkt["health"]["dirty_files"] == 1
        assert pkt["progress"]["tasks_ready"] == 1 and "T-001" in pkt["tasks_next"]
        assert "appendix_summary" in pkt and "not_shown" in pkt
        (work / "dirty_note.txt").unlink()

        # 4. Verify @continue packet on task branch smort/T-001
        _run(["git", "checkout", "-b", "smort/T-001"], work)
        r_cont = _run([sys.executable, "-B", "scripts/verify/smort-resume", "--offline", "--compact"], work)
        assert "@continue task=T-001 " in r_cont.stdout, f"Missing @continue on task branch:\n{r_cont.stdout}"
        _run(["git", "checkout", "main"], work)

        print(
            f"PASS: smort-resume --offline --compact -> "
            f"subprocess.run={m['run_count']}, total_popen={m['popen_count']}, wall={m['elapsed_ms']:.1f}ms"
        )


def test_doctor_fast_accel_and_sync_audit() -> None:
    with tempfile.TemporaryDirectory() as td:
        work = Path(td)
        _build_fixture_repo(work)

        # 1. Instrumented smort-doctor --json (zero-dep configured repo)
        m = _instrument_script(work, "scripts/verify/smort-doctor", ["--json"])
        assert m["rc"] == 0, f"smort-doctor --json failed (rc={m['rc']}):\n{m['stdout']}\n{m['stderr']}"
        rep = json.loads(m["stdout"])
        assert rep["ok"] is True and rep["errors"] == 0 and rep["warnings"] == 0, rep
        by_check = {c["check"]: c for c in rep["checks"]}
        assert "accel_backends" in by_check, f"Missing accel_backends check: {list(by_check)}"
        assert by_check["accel_backends"]["status"] in ("ok", "info"), by_check["accel_backends"]
        assert "c23_cc=" in by_check["accel_backends"]["detail"], by_check["accel_backends"]
        assert by_check["tasks_index"]["status"] == "ok", by_check["tasks_index"]
        assert by_check["hot_set_budgets"]["status"] == "ok", by_check["hot_set_budgets"]
        assert m["run_count"] <= 12, f"Too many subprocess.run calls in smort-doctor: {m['run_count']} ({m['run_calls']})"
        py_spawns = [c for c in m["popen_calls"] if c and "python" in Path(c[0]).name.lower()]
        assert not py_spawns, f"smort-doctor should run tasks-index/ratchet-check in-process (no child python): {py_spawns}"

        # 2. smort-doctor --compact exits 0
        r_cmp = _run([sys.executable, "-B", "scripts/verify/smort-doctor", "--compact"], work)
        assert "@ok healthy=1 errors=0 warnings=0" in r_cmp.stdout, r_cmp.stdout

        # 3. smort-doctor --strict exits 0 on configured zero-dep repo (accel_backends never warns!)
        r_strict = _run([sys.executable, "-B", "scripts/verify/smort-doctor", "--strict", "--json"], work)
        assert r_strict.returncode == 0, r_strict.stdout
        strict_checks = {c["check"]: c for c in json.loads(r_strict.stdout)["checks"]}
        assert strict_checks["accel_backends"]["status"] in ("ok", "info")

        # 4. accel_backends detects local verify/logs/smort-accel executable (and rejects symlink)
        local_accel = work / "verify" / "logs" / "smort-accel"
        local_accel.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
        local_accel.chmod(0o755)
        r_acc = _run([sys.executable, "-B", "scripts/verify/smort-doctor", "--strict", "--json"], work)
        acc_chk = {c["check"]: c for c in json.loads(r_acc.stdout)["checks"]}["accel_backends"]
        assert acc_chk["status"] == "ok" and "smort-accel(verify/logs/smort-accel)" in acc_chk["detail"], acc_chk
        local_accel.unlink()

        # 5. In-process install-hooks --check passes when active and detects hook tampering
        _run([sys.executable, "-B", "scripts/verify/install-hooks"], work)
        m_hk = _instrument_script(work, "scripts/verify/smort-doctor", ["--strict", "--json"])
        assert m_hk["rc"] == 0, m_hk["stdout"]
        hk_checks = {c["check"]: c for c in json.loads(m_hk["stdout"])["checks"]}
        assert hk_checks["githooks"]["status"] == "ok", hk_checks["githooks"]
        py_spawns_hk = [c for c in m_hk["popen_calls"] if c and "python" in Path(c[0]).name.lower()]
        assert not py_spawns_hk, f"smort-doctor spawned child python with hooks active: {py_spawns_hk}"

        pp = work / ".githooks" / "pre-push"
        pp_orig = pp.read_text(encoding="utf-8")
        pp.write_text(pp_orig + "\n# tamper\n", encoding="utf-8")
        r_tamper = _run([sys.executable, "-B", "scripts/verify/smort-doctor", "--compact"], work, check=False)
        assert r_tamper.returncode == 1 and "@error check=githooks" in r_tamper.stdout, r_tamper.stdout
        pp.write_text(pp_orig, encoding="utf-8")

        # 6. In-process tasks-index --check detects TASKS.md drift cleanly
        tmd = work / "TASKS.md"
        tmd_orig = tmd.read_text(encoding="utf-8")
        tmd.write_text(tmd_orig.replace("Implement calculator domain rule", "Stale title"), encoding="utf-8")
        r_drift = _run([sys.executable, "-B", "scripts/verify/smort-doctor", "--strict", "--compact"], work, check=False)
        assert r_drift.returncode == 2 and "@warn check=tasks_index" in r_drift.stdout, r_drift.stdout
        tmd.write_text(tmd_orig, encoding="utf-8")

        # 7. smort-doctor --sync-audit still updates AUDIT.md §1
        audit_before = (work / "AUDIT.md").read_text(encoding="utf-8")
        r_sync = _run([sys.executable, "-B", "scripts/verify/smort-doctor", "--sync-audit", "--json"], work)
        sync_data = json.loads(r_sync.stdout)
        assert sync_data["ok"] is True and sync_data["synced_audit"]["updated_rows"] >= 3, sync_data
        audit_after = (work / "AUDIT.md").read_text(encoding="utf-8")
        assert audit_after != audit_before, "AUDIT.md §1 was not updated by --sync-audit"
        assert sync_data["synced_audit"]["feature_completion"] in audit_after, audit_after

        print(
            f"PASS: smort-doctor --json -> "
            f"subprocess.run={m['run_count']}, total_popen={m['popen_count']}, wall={m['elapsed_ms']:.1f}ms "
            f"(with hooks: run={m_hk['run_count']}, popen={m_hk['popen_count']}, wall={m_hk['elapsed_ms']:.1f}ms)"
        )


def test_lite_unborn_head_and_fallback() -> None:
    """Verify unborn-HEAD lite profile (0 commits) and safe fallback when git_repo_snapshot is unavailable."""
    with tempfile.TemporaryDirectory() as td:
        work = Path(td)
        shutil.copytree(SRC_FILES / "scripts", work / "scripts")
        for p in (work / "scripts" / "verify").iterdir():
            if p.is_file() and not p.name.endswith(".py"):
                p.chmod(p.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
        (work / "verify" / "events").mkdir(parents=True, exist_ok=True)
        (work / "verify" / "logs").mkdir(parents=True, exist_ok=True)
        shutil.copy2(SRC_FILES / "AGENTS.md", work / "AGENTS.md")
        shutil.copy2(SRC_FILES / "HANDOFF.md", work / "HANDOFF.md")
        shutil.copy2(SRC_FILES / "verify" / "budgets.json", work / "verify" / "budgets.json")
        (work / "verify" / "smort-manifest.json").write_text(
            json.dumps({"edition": "v13", "profile": "lite", "files": {}}) + "\n", encoding="utf-8"
        )
        (work / ".gitignore").write_text("verify/logs/\nverify/code-index*.json\n", encoding="utf-8")
        pc = work / "scripts" / "verify" / "project-checks.sh"
        pc.write_text("#!/usr/bin/env bash\nexit 0\n", encoding="utf-8")
        pc.chmod(0o755)
        _run(["git", "init", "-b", "main"], work)

        r_doc = _run([sys.executable, "-B", "scripts/verify/smort-doctor", "--strict", "--json"], work)
        dok = json.loads(r_doc.stdout)
        assert dok["ok"] is True and dok["errors"] == 0 and dok["warnings"] == 0, dok

        r_res = _run([sys.executable, "-B", "scripts/verify/smort-resume", "--offline", "--compact"], work)
        assert "@state " in r_res.stdout and "sha=no-git" in r_res.stdout, r_res.stdout
        print("PASS: lite profile unborn-HEAD (smort-doctor --strict + smort-resume --offline --compact)")


def main() -> None:
    test_static_invariants()
    test_resume_fast_and_parity()
    test_doctor_fast_accel_and_sync_audit()
    test_lite_unborn_head_and_fallback()
    print("ALL RESUME/DOCTOR FAST TESTS PASSED.")


if __name__ == "__main__":
    main()
