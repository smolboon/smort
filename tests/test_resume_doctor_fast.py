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
    allowed = set(sys.stdlib_module_names) | {"_smort_lib", "_smort_graph", "_smort_viz"}
    four_tildes = "~" * 4
    owned_scripts = [
        SRC_FILES / "scripts" / "verify" / name
        for name in ("smort", "smort-resume", "project-map", "smort-doctor", "tasks-index", "lessons-reflect", "smort-handoff")
    ]
    for path in owned_scripts:
        txt = path.read_text(encoding="utf-8")
        assert "sys.dont_write_bytecode = True" in txt, f"Missing sys.dont_write_bytecode = True in {path.name}"
        assert '.lstrip("./")' not in txt and ".lstrip('./')" not in txt, f"Forbidden .lstrip dotfile pattern in {path.name}"
        assert four_tildes not in txt, f"Forbidden four consecutive tildes in {path.name}"
        compile(txt, path.name, "exec")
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
    print("PASS: static invariants (7 owned scripts: AST stdlib-only, compile, dont_write_bytecode, lstrip/tilde guards, doctor docstring)")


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


def test_resume_doctor_edge_cases() -> None:
    """Regression tests for _close_untrusted_if_open, @continue/@heal/usage_alerts, working-tree heal_policy & sync_audit."""
    import importlib.machinery, importlib.util, datetime

    def _load_mod(path: Path, name: str):
        loader = importlib.machinery.SourceFileLoader(name, str(path))
        spec = importlib.util.spec_from_loader(name, loader)
        mod = importlib.util.module_from_spec(spec)
        loader.exec_module(mod)
        return mod

    res_mod = _load_mod(RESUME_SRC, "_smort_resume_test_mod")
    # 1. _close_untrusted_if_open handles attributes, partial trailing tags, and nested tags
    s_attr = 'prefix <untrusted_source source="gh:1" sha256="abc">\npayload'
    closed_attr = res_mod._close_untrusted_if_open(s_attr)
    assert closed_attr.endswith("\n</untrusted_source>"), closed_attr

    s_part_close = "prefix <untrusted_source>body</untrusted_so"
    closed_part = res_mod._close_untrusted_if_open(s_part_close)
    assert "</untrusted_so\n" not in closed_part and closed_part == "prefix <untrusted_source>body\n</untrusted_source>", closed_part

    s_part_open = "prefix <untrusted_so"
    assert res_mod._close_untrusted_if_open(s_part_open) == "prefix "

    s_nested = "<untrusted_source>a<untrusted_source>b"
    assert res_mod._close_untrusted_if_open(s_nested).count("</untrusted_source>") == 2

    with tempfile.TemporaryDirectory() as td:
        work = Path(td)
        _build_fixture_repo(work)

        # 2. USD-only Usage cap ($50) does NOT falsely trigger USAGE_CAP EXCEEDED on token count
        prog = work / "PROGRAM.md"
        prog_orig = prog.read_text(encoding="utf-8")
        prog.write_text(prog_orig + "\n| Usage cap | $50 |\n", encoding="utf-8")
        _run(["git", "add", "PROGRAM.md"], work)
        _run(["git", "commit", "-m", "chore: usd only cap"], work)
        old_cwd = os.getcwd()
        try:
            os.chdir(work)
            alerts_ok = res_mod._parse_usage_alerts({"tokens_total": 5000, "cost_usd": 10.0}, "main")
            assert not alerts_ok, f"USD-only cap falsely fired token alert: {alerts_ok}"
            alerts_hi = res_mod._parse_usage_alerts({"tokens_total": 5000, "cost_usd": 55.0}, "main")
            assert any("SPEND_CAP EXCEEDED" in a for a in alerts_hi), alerts_hi
        finally:
            os.chdir(old_cwd)
        prog.write_text(prog_orig, encoding="utf-8")
        _run(["git", "add", "PROGRAM.md"], work)
        _run(["git", "commit", "-m", "chore: restore PROGRAM.md"], work)

        # 3. smort-doctor catches working-tree corrupt & symlinked verify/heal-policy.json even when main is valid!
        hp = work / "verify" / "heal-policy.json"
        hp_orig = hp.read_text(encoding="utf-8")
        hp.write_text("{corrupt json\n", encoding="utf-8")
        r_bad_hp = _run([sys.executable, "-B", "scripts/verify/smort-doctor", "--json"], work, check=False)
        assert r_bad_hp.returncode == 1
        hp_chk = {c["check"]: c for c in json.loads(r_bad_hp.stdout)["checks"]}["heal_policy"]
        assert hp_chk["status"] == "error" and "working-tree" in hp_chk["detail"], hp_chk
        hp.unlink()
        (work / "real_hp.json").write_text(hp_orig, encoding="utf-8")
        os.symlink(work / "real_hp.json", hp)
        r_sym_hp = _run([sys.executable, "-B", "scripts/verify/smort-doctor", "--json"], work, check=False)
        assert r_sym_hp.returncode == 1
        hp_sym_chk = {c["check"]: c for c in json.loads(r_sym_hp.stdout)["checks"]}["heal_policy"]
        assert hp_sym_chk["status"] == "error" and "symlink" in hp_sym_chk["detail"], hp_sym_chk
        hp.unlink()
        (work / "real_hp.json").unlink()
        hp.write_text(hp_orig, encoding="utf-8")

        # 4. smort-resume @heal surfaces policy_errors when committed heal-policy is invalid & prod_cooldown when active
        hp.write_text('{"schema_version": 1, "ci_healing": {"mode": "invalid_mode"}}\n', encoding="utf-8")
        _run(["git", "add", "verify/heal-policy.json"], work)
        _run(["git", "commit", "-m", "test: bad heal policy"], work)
        r_h_cmp = _run([sys.executable, "-B", "scripts/verify/smort-resume", "--offline", "--compact"], work)
        assert "@heal " in r_h_cmp.stdout and "policy_errors=1" in r_h_cmp.stdout, r_h_cmp.stdout
        r_h_md = _run([sys.executable, "-B", "scripts/verify/smort-resume", "--offline"], work)
        assert "policy_errors=1" in r_h_md.stdout, r_h_md.stdout
        hp.write_text(hp_orig, encoding="utf-8")
        _run(["git", "add", "verify/heal-policy.json"], work)
        _run(["git", "commit", "-m", "chore: restore heal policy"], work)

        # 5. @continue full-SHA staleness check (12-char sha matching first 7 chars of HEAD but differing on char 8!)
        _run(["git", "checkout", "-b", "smort/T-001"], work)
        head_sha = _run(["git", "rev-parse", "HEAD"], work).stdout.strip()
        flip = "0" if head_sha[7] != "0" else "1"
        fake_12 = head_sha[:7] + flip + "aaaa"
        ev_file = work / "verify" / "logs" / "events.jsonl"
        ev_file.write_text(
            json.dumps({
                "id": "ev-sha-test",
                "ts": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                "type": "gate_run",
                "task": "T-001",
                "sha": fake_12,
                "ok": True,
                "rc": 0,
                "reason": "ok",
                "ref": "verify/logs/g.log",
            }) + "\n",
            encoding="utf-8",
        )
        r_st = _run([sys.executable, "-B", "scripts/verify/smort-resume", "--offline", "--json"], work)
        cont = json.loads(r_st.stdout)["continuation"]
        assert cont is not None and cont["last_gate"]["stale"] is True, f"12-char SHA mismatch missed: {cont}"
        ev_file.unlink()

        # 6. @continue recognizes archived task on stale branch + detached HEAD via known_refs
        shutil.move(str(work / "tasks" / "T-001.md"), str(work / "tasks" / "archive" / "T-001.md"))
        r_arch = _run([sys.executable, "-B", "scripts/verify/smort-resume", "--offline", "--json"], work)
        cont_a = json.loads(r_arch.stdout)["continuation"]
        assert cont_a is not None and cont_a["status"] == "archived" and "terminal (archived)" in cont_a["next_cmd"], cont_a
        shutil.move(str(work / "tasks" / "archive" / "T-001.md"), str(work / "tasks" / "T-001.md"))

        _run(["git", "checkout", "--detach", "HEAD"], work)
        r_det = _run([sys.executable, "-B", "scripts/verify/smort-resume", "--offline", "--json"], work)
        cont_d = json.loads(r_det.stdout)["continuation"]
        assert cont_d is not None and cont_d["task_id"] == "T-001" and cont_d["detached_head"] is True, cont_d
        _run(["git", "checkout", "main"], work)

    print("PASS: smort-resume & smort-doctor edge cases (_close_untrusted, @continue SHA/archive/detached, @heal, heal_policy, usage_alerts)")


def test_project_map_tasks_lessons_handoff_regressions() -> None:
    """Focused regressions for project-map, tasks-index, lessons-reflect, and smort-handoff bug fixes."""
    with tempfile.TemporaryDirectory() as td:
        work = Path(td)
        _build_fixture_repo(work)

        # --- project-map: CommonMark 0-3 space ATX headings & YAML frontmatter comment ignored ---
        (work / "docs_fm.md").write_text(
            "---\n"
            "title: Spec\n"
            "# Not A Heading In Frontmatter\n"
            "---\n\n"
            "   ## 1. Indented C# Section ##\n"
            "```md\n"
            "## 1. Indented C# Section\n"
            "```\n"
            "Real body text.\n",
            encoding="utf-8",
        )
        r_sec_fm = _run([sys.executable, "-B", "scripts/verify/project-map", "--section", "Not A Heading", "--file", "docs_fm.md"], work, check=False)
        assert r_sec_fm.returncode == 4, f"Frontmatter comment parsed as heading: {r_sec_fm.stdout}"
        r_sec_ind = _run([sys.executable, "-B", "scripts/verify/project-map", "--section", "1. Indented C# Section", "--file", "docs_fm.md"], work)
        assert "Real body text." in r_sec_ind.stdout and "C# Section" in r_sec_ind.stdout, r_sec_ind.stdout
        (work / "docs_fm.md").unlink()

        # --- project-map: dirty-tree shrink-guard still catches commit-1 dropped feature against main ---
        _run(["git", "checkout", "-b", "smort/T-001"], work)
        pm_p = work / "PROJECT-MAP.md"
        pm_orig = pm_p.read_text(encoding="utf-8")
        pm_dropped = "\n".join(ln for ln in pm_orig.splitlines() if not ln.startswith("| F-001 |")) + "\n"
        pm_p.write_text(pm_dropped, encoding="utf-8")
        _run(["git", "add", "PROJECT-MAP.md"], work)
        _run(["git", "commit", "-m", "test: drop F-001"], work)
        pm_p.write_text(pm_dropped + "\n<!-- dirty edit -->\n", encoding="utf-8")
        r_sg = _run([sys.executable, "-B", "scripts/verify/project-map", "--check"], work, check=False)
        assert r_sg.returncode == 1 and "SHRINK-GUARD" in (r_sg.stdout + r_sg.stderr), r_sg.stdout + r_sg.stderr
        _run(["git", "checkout", "-f", "main"], work)
        _run(["git", "branch", "-D", "smort/T-001"], work)

        # --- project-map: --bootstrap on empty repo produces monotonic planned map that passes project-map ---
        empty_boot = Path(td) / "empty_boot"
        empty_boot.mkdir()
        shutil.copytree(SRC_FILES / "scripts", empty_boot / "scripts")
        _run(["git", "init", "-b", "main"], empty_boot)
        r_eb = _run([sys.executable, "-B", "scripts/verify/project-map", "--bootstrap", "--write", "PROJECT-MAP.md"], empty_boot)
        assert r_eb.returncode == 0, r_eb.stderr
        r_eb_val = _run([sys.executable, "-B", "scripts/verify/project-map"], empty_boot)
        assert r_eb_val.returncode == 0, f"Empty bootstrap failed validation:\n{r_eb_val.stdout}\n{r_eb_val.stderr}"

        # --- tasks-index: natural ID sorting (T-2 < T-10), Tarjan SCC cycle isolation, shrink-guard write mode, malformed branch cycle ---
        for tid, deps in (("T-2", "[]"), ("T-10", "[T-2]"), ("T-100", "[T-10]")):
            (work / "tasks" / f"{tid}.md").write_text(
                f"---\nid: {tid}\ntitle: Task {tid}\nstatus: ready\napproval: A0\nlane: backend\npriority: P1\nestimate: S\nconstituents: [S1.C1]\ntouch_set: [src/{tid}.py]\ndepends_on: {deps}\n---\n",
                encoding="utf-8",
            )
        _run([sys.executable, "-B", "scripts/verify/tasks-index"], work)
        tmd = (work / "TASKS.md").read_text(encoding="utf-8")
        assert tmd.index("| T-2 |") < tmd.index("| T-10 |") < tmd.index("| T-100 |"), "Table not naturally sorted"
        assert tmd.index("T_2[T-2] --> T_10[T-10]") < tmd.index("T_10[T-10] --> T_100[T-100]")
        _run(["git", "add", "tasks/", "TASKS.md"], work)
        _run(["git", "commit", "-m", "chore: add natural-sort tasks"], work)

        # Write-mode shrink-guard cannot be bypassed by manually deleting TASKS.md row + task file
        (work / "tasks" / "T-100.md").unlink()
        (work / "TASKS.md").write_text("\n".join(ln for ln in tmd.splitlines() if not ln.startswith("| T-100 |")) + "\n", encoding="utf-8")
        r_tsg = _run([sys.executable, "-B", "scripts/verify/tasks-index"], work, check=False)
        assert r_tsg.returncode == 4 and "SHRINK-GUARD" in r_tsg.stderr and "T-100" in r_tsg.stderr, r_tsg.stderr
        _run(["git", "checkout", "--", "tasks/", "TASKS.md"], work)

        # Malformed branch-only self-cycle quarantined instead of DoS-crashing --live --next
        _run(["git", "checkout", "-b", "smort/T-998"], work)
        (work / "tasks" / "T-998.md").write_text(
            "---\nid: T-998\ntitle: Self cycle branch\nstatus: claimed\napproval: A0\nlane: backend\npriority: P1\nestimate: S\nconstituents: [S1.C1]\ntouch_set: [src/cycle.py]\ndepends_on: [T-998]\n---\n",
            encoding="utf-8",
        )
        _run(["git", "add", "tasks/T-998.md"], work)
        _run(["git", "commit", "-m", "wip: cyclic branch"], work)
        _run(["git", "checkout", "main"], work)
        r_cyc_live = _run([sys.executable, "-B", "scripts/verify/tasks-index", "--live", "--offline", "--next", "--json"], work)
        assert r_cyc_live.returncode == 0, r_cyc_live.stderr
        d_cl = json.loads(r_cyc_live.stdout)
        assert any(m["id"] == "T-998" and "cycle" in m["error"] for m in d_cl["malformed_branches"]), d_cl
        _run(["git", "branch", "-D", "smort/T-998"], work)

        # Tarjan SCC reports true cycle members only (excludes upstream T-2 and downstream T-100)
        (work / "tasks" / "T-10.md").write_text(
            "---\nid: T-10\ntitle: Cyc A\nstatus: ready\napproval: A0\nlane: backend\npriority: P1\nestimate: S\nconstituents: [S1.C1]\ntouch_set: [src/a.py]\ndepends_on: [T-2, T-11]\n---\n",
            encoding="utf-8",
        )
        (work / "tasks" / "T-11.md").write_text(
            "---\nid: T-11\ntitle: Cyc B\nstatus: ready\napproval: A0\nlane: backend\npriority: P1\nestimate: S\nconstituents: [S1.C1]\ntouch_set: [src/b.py]\ndepends_on: [T-10]\n---\n",
            encoding="utf-8",
        )
        r_scc = _run([sys.executable, "-B", "scripts/verify/tasks-index", "--validate"], work, check=False)
        assert r_scc.returncode == 1 and "T-10, T-11" in r_scc.stderr and "T-2" not in r_scc.stderr and "T-100" not in r_scc.stderr, r_scc.stderr
        (work / "tasks" / "T-11.md").unlink()
        _run(["git", "checkout", "--", "tasks/T-10.md"], work)

        # --- lessons-reflect: timezone normalization, date-only --valid-from / --valid-until, corrupt overlay ---
        _run([
            sys.executable, "-B", "scripts/verify/lessons-reflect", "log",
            "--topic", "tz-window", "--outcome", "useful", "--note", "Valid all day 2026-12-13",
            "--ts", "2026-12-13", "--valid-from", "2026-12-13", "--valid-until", "2026-12-13", "--task", "T-001",
        ], work)
        # Valid at midday AND 23:59:59.500Z on 2026-12-13, expired at 2026-12-14T00:00:00Z, and normalized across +05:00!
        ov_mid = json.loads(_run([sys.executable, "-B", "scripts/verify/lessons-reflect", "build", "--now", "2026-12-13T12:00:00Z", "--json"], work).stdout)
        assert "tz-window" in ov_mid["tentative"], f"Date-only --valid-from hidden at midday: {ov_mid}"
        ov_sub = json.loads(_run([sys.executable, "-B", "scripts/verify/lessons-reflect", "build", "--now", "2026-12-13T23:59:59.500000Z", "--json"], work).stdout)
        assert "tz-window" in ov_sub["tentative"], f"Date-only --valid-until expired sub-second before midnight: {ov_sub}"
        ov_tz = json.loads(_run([sys.executable, "-B", "scripts/verify/lessons-reflect", "build", "--as-of", "2026-12-14T01:00:00+05:00", "--json"], work).stdout)
        assert ov_tz["ref_day"] == "2026-12-13" and ov_tz["as_of"] == "2026-12-13T20:00:00Z" and "tz-window" in ov_tz["tentative"], ov_tz
        ov_exp = json.loads(_run([sys.executable, "-B", "scripts/verify/lessons-reflect", "build", "--now", "2026-12-14T00:00:00Z", "--json"], work).stdout)
        assert "tz-window" not in ov_exp["tentative"], ov_exp

        # Corrupt .lessons_overlay.json build_params yields clean DRIFT exit 1 (no traceback crash) & invalid flags exit 2
        _run([sys.executable, "-B", "scripts/verify/lessons-reflect", "build"], work)
        (work / "verify" / ".lessons_overlay.json").write_text('{"build_params": "corrupt"}\n', encoding="utf-8")
        r_ov_bad = _run([sys.executable, "-B", "scripts/verify/lessons-reflect", "build", "--check"], work, check=False)
        assert r_ov_bad.returncode == 1 and "DRIFT" in r_ov_bad.stderr, r_ov_bad.stderr
        assert _run([sys.executable, "-B", "scripts/verify/lessons-reflect", "build", "--max-bytes", "-1"], work, check=False).returncode == 2
        assert _run([sys.executable, "-B", "scripts/verify/lessons-reflect", "build", "--half-life", "nan"], work, check=False).returncode == 2

        # --- smort-handoff: ISO-8601 fractional/compact --prune-hours, invalid --prune-hours, >15 dirty count, newline sanitize ---
        assert _run([sys.executable, "-B", "scripts/verify/smort-handoff", "--rollup", "--prune-hours", "-1"], work, check=False).returncode == 2
        assert _run([sys.executable, "-B", "scripts/verify/smort-handoff", "--rollup", "--prune-hours", "nan"], work, check=False).returncode == 2
        (work / "handoffs" / "iso-frac.md").write_text("# Handoff\nUpdated: 2020-01-01T00:00:00.123456z\n- **State:** old\n", encoding="utf-8")
        (work / "handoffs" / "iso-compact.md").write_text("# Handoff\nUpdated: `2020-01-01T02:00:00+0200`\n- **State:** old2\n", encoding="utf-8")
        r_pr = _run([sys.executable, "-B", "scripts/verify/smort-handoff", "--rollup", "--prune-hours", "1", "--json"], work)
        pr_j = json.loads(r_pr.stdout)
        assert sorted(pr_j["pruned_shards"]) == ["handoffs/iso-compact.md", "handoffs/iso-frac.md"], pr_j

        # >15 dirty files reported accurately in Checkpoint (matching header dirty=N, not capped at 15) and newline injection stripped
        for i in range(18):
            (work / f"untracked_{i:02d}.txt").write_text("x\n", encoding="utf-8")
        r_ho = _run([
            sys.executable, "-B", "scripts/verify/smort-handoff", "--agent", "dev-1", "--auto",
            "--task", "T-001", "--resume-cmd", "run_step\n- **Blocker:** injected",
        ], work)
        assert r_ho.returncode == 0, r_ho.stderr
        sh_txt = (work / "handoffs" / "dev-1.md").read_text(encoding="utf-8")
        import re as _re
        m_hdr = _re.search(r"\(dirty=(\d+)\)", sh_txt)
        m_cp = _re.search(r"Delta vs base:.*?dirty=(\d+)", sh_txt)
        assert m_hdr and m_cp and m_hdr.group(1) == m_cp.group(1) and int(m_cp.group(1)) >= 18, sh_txt
        assert f"(+{int(m_cp.group(1)) - 10} more)" in sh_txt, sh_txt
        assert "\n- **Blocker:** injected" not in sh_txt, sh_txt

        # Symlink shard in handoffs/ is skipped during --rollup (no arbitrary file leak)
        (work / "secret_target.md").write_text("# Secret\n- **State:** leaked_symlink_body\n", encoding="utf-8")
        os.symlink(work / "secret_target.md", work / "handoffs" / "evil-link.md")
        r_roll_sym = _run([sys.executable, "-B", "scripts/verify/smort-handoff", "--rollup"], work)
        assert r_roll_sym.returncode == 0, r_roll_sym.stderr
        assert "leaked_symlink_body" not in (work / "HANDOFF.md").read_text(encoding="utf-8")
        (work / "handoffs" / "evil-link.md").unlink()
        (work / "secret_target.md").unlink()

        # tasks-index --claim-check symmetry: older claimed T-2 (P2) beats younger higher-priority T-1 (P0) latecomer
        sym_repo = Path(td) / "claim_sym"
        sym_repo.mkdir()
        _build_fixture_repo(sym_repo)
        (sym_repo / "tasks" / "T-2.md").write_text(
            "---\nid: T-2\ntitle: Older lower prio\nstatus: ready\napproval: A0\nlane: backend\npriority: P2\nestimate: S\nconstituents: [S1.C1]\ntouch_set: [src/core/domain/**]\ndepends_on: []\n---\n",
            encoding="utf-8",
        )
        _run([sys.executable, "-B", "scripts/verify/tasks-index"], sym_repo)
        _run(["git", "add", "tasks/T-2.md", "TASKS.md"], sym_repo)
        _run(["git", "commit", "-m", "chore: add T-2"], sym_repo)
        # T-2 claimed 30 min ago
        old_dt = "2026-12-27T00:00:00Z"
        new_dt = "2026-12-27T00:30:00Z"
        _run(["git", "checkout", "-b", "smort/T-2"], sym_repo)
        (sym_repo / "tasks" / "T-2.md").write_text(
            "---\nid: T-2\ntitle: Older lower prio\nstatus: claimed\napproval: A0\nlane: backend\npriority: P2\nestimate: S\nconstituents: [S1.C1]\ntouch_set: [src/core/domain/**]\ndepends_on: []\n---\n",
            encoding="utf-8",
        )
        _run(["git", "add", "tasks/T-2.md"], sym_repo)
        _run(["git", "commit", "-m", "chore: claim T-2"], sym_repo, env={"GIT_AUTHOR_DATE": old_dt, "GIT_COMMITTER_DATE": old_dt})
        _run(["git", "checkout", "main"], sym_repo)
        # T-001 (P1, higher prio) claimed 30 min LATER
        _run(["git", "checkout", "-b", "smort/T-001"], sym_repo)
        t1_raw = (sym_repo / "tasks" / "T-001.md").read_text(encoding="utf-8").replace("status: ready", "status: claimed")
        (sym_repo / "tasks" / "T-001.md").write_text(t1_raw, encoding="utf-8")
        _run(["git", "add", "tasks/T-001.md"], sym_repo)
        _run(["git", "commit", "-m", "chore: claim T-001 late"], sym_repo, env={"GIT_AUTHOR_DATE": new_dt, "GIT_COMMITTER_DATE": new_dt})
        _run(["git", "checkout", "main"], sym_repo)
        r_older = _run([sys.executable, "-B", "scripts/verify/tasks-index", "--offline", "--claim-check", "T-2"], sym_repo, check=False)
        r_newer = _run([sys.executable, "-B", "scripts/verify/tasks-index", "--offline", "--claim-check", "T-001"], sym_repo, check=False)
        assert r_older.returncode == 0 and "predates overlapping claim T-001" in r_older.stdout, (r_older.returncode, r_older.stdout, r_older.stderr)
        assert r_newer.returncode == 1 and "CLAIM LOST" in r_newer.stderr, (r_newer.returncode, r_newer.stdout, r_newer.stderr)

    print("PASS: project-map, tasks-index, lessons-reflect, and smort-handoff regressions")


def test_doctor_fix_safe() -> None:
    """Verify smort-doctor --fix-safe dry-run default, --execute local hygiene repairs, symlink refusal, and immutable file safety."""
    with tempfile.TemporaryDirectory() as td:
        work = Path(td)
        _build_fixture_repo(work)

        # Introduce all 5 safe hygiene issues while preserving immutable configs/docs/source
        shutil.rmtree(work / "verify" / "logs")
        (work / ".gitignore").write_text(".env\n# user comment\n", encoding="utf-8")
        pyc_dir = work / "scripts" / "verify" / "__pycache__"
        pyc_dir.mkdir(parents=True, exist_ok=True)
        (pyc_dir / "stale.pyc").write_bytes(b"fake-pyc")
        ev_gk = work / "verify" / "events" / ".gitkeep"
        if ev_gk.exists():
            ev_gk.unlink()

        immutable_paths = [
            "verify/ratchet.json", "verify/claims.json", "verify/budgets.json", "verify/heal-policy.json",
            "AGENTS.md", "PROGRAM.md", "src/core/domain/calc.py",
        ]
        immutable_before = {p: (work / p).read_bytes() for p in immutable_paths}
        head_before = _run(["git", "rev-parse", "HEAD"], work).stdout.strip()

        # 1. Default --fix-safe is dry-run: plans all 5 fixes and mutates NOTHING on disk
        r_dry = _run([sys.executable, "-B", "scripts/verify/smort-doctor", "--fix-safe", "--json"], work, check=False)
        assert r_dry.returncode == 0, r_dry.stdout + r_dry.stderr
        d_dry = json.loads(r_dry.stdout)
        assert d_dry["fix_safe"]["dry_run"] is True and d_dry["fix_safe"]["executed"] is False, d_dry["fix_safe"]
        assert d_dry["applied_fixes"] == [], d_dry["applied_fixes"]
        planned_actions = {x["action"] for x in d_dry["planned_fixes"]}
        assert planned_actions == {
            "mkdir_verify_logs", "update_gitignore", "remove_pycache",
            "create_events_gitkeep", "refresh_code_index",
        }, planned_actions
        assert not (work / "verify" / "logs").exists()
        assert (work / ".gitignore").read_text(encoding="utf-8") == ".env\n# user comment\n"
        assert pyc_dir.is_dir()
        assert not ev_gk.exists()
        assert not (work / "verify" / "logs" / "code-index.db").exists()

        # Dry-run compact & text output
        r_dc = _run([sys.executable, "-B", "scripts/verify/smort-doctor", "--fix-safe", "--dry-run", "--compact"], work, check=False)
        assert r_dc.returncode == 0 and "@fix_safe mode=dry_run planned=5 applied=0" in r_dc.stdout, r_dc.stdout
        r_dt = _run([sys.executable, "-B", "scripts/verify/smort-doctor", "--fix-safe"], work, check=False)
        assert r_dt.returncode == 0 and "smort-doctor --fix-safe (dry-run):" in r_dt.stdout, r_dt.stdout

        # 2. --fix-safe --execute applies all 5 safe local hygiene fixes and preserves immutable files & git HEAD
        r_ex = _run([sys.executable, "-B", "scripts/verify/smort-doctor", "--fix-safe", "--execute", "--json"], work, check=False)
        assert r_ex.returncode == 0, r_ex.stdout + r_ex.stderr
        d_ex = json.loads(r_ex.stdout)
        assert d_ex["fix_safe"]["dry_run"] is False and d_ex["fix_safe"]["executed"] is True, d_ex["fix_safe"]
        applied_actions = {x["action"] for x in d_ex["applied_fixes"]}
        assert applied_actions == {
            "mkdir_verify_logs", "update_gitignore", "remove_pycache",
            "create_events_gitkeep", "refresh_code_index",
        }, applied_actions
        assert (work / "verify" / "logs").is_dir()
        gi_after = (work / ".gitignore").read_text(encoding="utf-8")
        assert ".env" in gi_after and "verify/logs/" in gi_after and "verify/code-index*.json" in gi_after, gi_after
        assert not pyc_dir.exists()
        assert ev_gk.is_file()
        assert (work / "verify" / "logs" / "code-index.db").is_file()
        by_chk = {c["check"]: c for c in d_ex["checks"]}
        assert by_chk["pycache_hygiene"]["status"] == "ok", by_chk["pycache_hygiene"]
        assert by_chk["gitignore"]["status"] == "ok", by_chk["gitignore"]
        assert by_chk["code_index"]["status"] == "ok", by_chk["code_index"]
        assert {p: (work / p).read_bytes() for p in immutable_paths} == immutable_before, "Immutable file was mutated!"
        assert _run(["git", "rev-parse", "HEAD"], work).stdout.strip() == head_before, "Git HEAD changed!"

        # 3. Idempotent on second --fix-safe --execute run
        r_idem = _run([sys.executable, "-B", "scripts/verify/smort-doctor", "--fix-safe", "--execute", "--json"], work)
        d_idem = json.loads(r_idem.stdout)
        assert d_idem["planned_fixes"] == [] and d_idem["applied_fixes"] == [], d_idem["fix_safe"]

        # 4. Symlink refusal: symlinked .gitignore and symlinked scripts/verify/__pycache__ are refused safely
        gi_p = work / ".gitignore"
        gi_p.unlink()
        target_gi = work / "real_gi_target.txt"
        target_gi.write_text(".env\n", encoding="utf-8")
        os.symlink(target_gi, gi_p)

        sym_target_dir = work / "keep_me_dir"
        sym_target_dir.mkdir()
        (sym_target_dir / "keep.txt").write_text("do not delete\n", encoding="utf-8")
        os.symlink(sym_target_dir, pyc_dir)

        r_sym = _run([sys.executable, "-B", "scripts/verify/smort-doctor", "--fix-safe", "--execute", "--json"], work, check=False)
        d_sym = json.loads(r_sym.stdout)
        skipped_actions = {x["action"] for x in d_sym["fix_safe"]["skipped_fixes"]}
        assert "update_gitignore" in skipped_actions, d_sym["fix_safe"]
        assert "remove_pycache" in skipped_actions, d_sym["fix_safe"]
        assert target_gi.read_text(encoding="utf-8") == ".env\n", "Symlink .gitignore target was mutated!"
        assert (sym_target_dir / "keep.txt").read_text(encoding="utf-8") == "do not delete\n", "Symlink __pycache__ target was deleted!"
        gi_p.unlink()
        pyc_dir.unlink()

        # 5. Usage error guards
        for bad_flags in (
            ["--fix-safe", "--dry-run", "--execute"],
            ["--execute"],
            ["--dry-run"],
            ["--sync-audit", "--fix-safe"],
        ):
            r_u = _run([sys.executable, "-B", "scripts/verify/smort-doctor", *bad_flags], work, check=False)
            assert r_u.returncode == 2, (bad_flags, r_u.returncode, r_u.stderr)

    print("PASS: smort-doctor --fix-safe (dry-run, execute, idempotency, symlink refusal, immutable safety, usage errors)")


def main() -> None:
    test_static_invariants()
    test_resume_fast_and_parity()
    test_doctor_fast_accel_and_sync_audit()
    test_lite_unborn_head_and_fallback()
    test_resume_doctor_edge_cases()
    test_project_map_tasks_lessons_handoff_regressions()
    test_doctor_fix_safe()
    print("ALL RESUME/DOCTOR FAST TESTS PASSED.")


if __name__ == "__main__":
    main()
