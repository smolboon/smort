#!/usr/bin/env python3
"""Focused tests for in-process smort CLI dispatch, lazy imports, warm end-to-end MCP
(persistent WarmDbHandle + in-process smort_resume), and read-only PLAYBOOK §4.4 smort bench."""
from __future__ import annotations

import ast
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

sys.dont_write_bytecode = True

REPO_ROOT = Path(__file__).resolve().parent.parent
SRC_FILES = REPO_ROOT / "src" / "files"
SMORT_SCRIPT = SRC_FILES / "scripts" / "verify" / "smort"


def _run(
    cmd: list[str],
    cwd: Path,
    *,
    env: dict[str, str] | None = None,
    input_text: str | None = None,
    check: bool = False,
) -> subprocess.CompletedProcess:
    full_env = dict(os.environ)
    full_env.pop("SMORT_SUBPROCESS", None)
    if env:
        full_env.update(env)
    return subprocess.run(
        cmd,
        cwd=str(cwd),
        env=full_env,
        input=input_text,
        capture_output=True,
        text=True,
        check=check,
    )


def _setup_temp_repo(work: Path) -> None:
    """Copy src/files/ into a temp git repo seeded with sample code, docs, and tasks/T-001.md."""
    shutil.copytree(SRC_FILES, work, dirs_exist_ok=True)
    verify_dir = work / "scripts" / "verify"
    for p in verify_dir.iterdir():
        if p.is_file() and not p.name.endswith(".py"):
            p.chmod(0o755)

    _run(["git", "init", "-b", "main"], work, check=True)
    _run(["git", "config", "user.name", "Test Bot"], work, check=True)
    _run(["git", "config", "user.email", "test@example.com"], work, check=True)

    (work / "src" / "auth").mkdir(parents=True, exist_ok=True)
    (work / "src" / "api").mkdir(parents=True, exist_ok=True)
    (work / "tests").mkdir(parents=True, exist_ok=True)
    (work / "tasks").mkdir(parents=True, exist_ok=True)
    (work / "docs").mkdir(parents=True, exist_ok=True)

    (work / "src" / "auth" / "core.py").write_text(
        '"""Authentication helpers."""\n'
        "def validate_jwt(token: str) -> bool:\n"
        '    """Validate JWT signature."""\n'
        "    return bool(token and token.startswith('jwt_'))\n",
        encoding="utf-8",
    )
    (work / "src" / "api" / "routes.py").write_text(
        "from src.auth.core import validate_jwt\n\n"
        "def handle_login(tok: str) -> bool:\n"
        '    """Authenticate login route."""\n'
        "    return validate_jwt(tok)\n",
        encoding="utf-8",
    )
    (work / "tests" / "test_auth.py").write_text(
        "from src.auth.core import validate_jwt\n\n"
        "def test_validate_jwt() -> None:\n"
        "    assert validate_jwt('jwt_ok')\n",
        encoding="utf-8",
    )
    (work / "docs" / "SECRET_DOC.md").write_text(
        "# Secret Safety Section\n\n"
        "Canary secret: ghp_1234567890abcdef1234567890abcdef1234\n",
        encoding="utf-8",
    )
    (work / "PROJECT-MAP.md").write_text(
        "# PROJECT-MAP.md\n\n"
        "<!-- PROJECT-MAP:ROOTS: src -->\n\n"
        "<!-- PROJECT-MAP:FEATURES:START -->\n"
        "| Feature | Name | MoSCoW | PRD Reqs | Constituents | Entry code | Status |\n"
        "|---|---|---|---|---|---|---|\n"
        "| F-001 | Auth | Must | FR-001 | S1.C1, S1.C2 | `src/api/routes.py` | in-progress |\n"
        "<!-- PROJECT-MAP:FEATURES:END -->\n\n"
        "<!-- PROJECT-MAP:CONSTITUENTS:START -->\n"
        "| ID | Name | Level | Layer | Lane | Status | Source path | Tests | Requirements |\n"
        "|---|---|---|---|---|---|---|---|---|\n"
        "| S1 | Core | Subsystem | L0 | backend | in-progress | `src` | `tests` | FR-001 |\n"
        "| S1.C1 | Auth | Component | L0 | backend | in-progress | `src/auth` | `tests/test_auth.py` | FR-001 |\n"
        "| S1.C2 | API | Component | L1 | backend | in-progress | `src/api` | `tests/test_auth.py` | FR-001 |\n"
        "<!-- PROJECT-MAP:CONSTITUENTS:END -->\n\n"
        "<!-- PROJECT-MAP:TOC:START -->\n<!-- PROJECT-MAP:TOC:END -->\n\n"
        "<!-- PROJECT-MAP:EDGES:START -->\n"
        "| Edge | From | To | Type | Confidence | Interface | Failure behaviour | Required |\n"
        "|---|---|---|---|---|---|---|---|\n"
        "| E-001 | S1.C2 | S1.C1 | runtime | EXTRACTED | validate_jwt | 401 | yes |\n"
        "<!-- PROJECT-MAP:EDGES:END -->\n\n"
        "<!-- PROJECT-MAP:ORDER:START -->\n<!-- PROJECT-MAP:ORDER:END -->\n",
        encoding="utf-8",
    )
    (work / "AGENTS.md").write_text(
        "# AGENTS.md\n\n"
        "smort edition: v13.\n"
        "Template version: 2026-12-27.v1.\n\n"
        "## 0. Repo facts\n"
        "- Stack: python\n\n"
        "## 1. Hard rules\n"
        "- 1.1 Never commit secrets.\n",
        encoding="utf-8",
    )
    (work / "PROGRAM.md").write_text(
        "# PROGRAM.md\n\n"
        "## 0. Settings\n"
        "| Setting | Value |\n"
        "|---|---|\n"
        "| Maturity target | production |\n"
        "| A0 flow | auto-merge-main |\n"
        "| Lifecycle | active |\n"
        "| Release freeze | off |\n",
        encoding="utf-8",
    )
    (work / "HANDOFF.md").write_text(
        "# HANDOFF.md\n\n"
        "Updated: 2026-12-27T00:00:00Z\n"
        "- **Next:** Continue auth task T-001.\n",
        encoding="utf-8",
    )
    (work / "tasks" / "T-001.md").write_text(
        "---\n"
        "id: T-001\n"
        "title: Harden JWT verification\n"
        "feature: F-001\n"
        "constituents: [S1.C1]\n"
        "lane: backend\n"
        "approval: A0\n"
        "priority: P1\n"
        "estimate: S\n"
        "status: ready\n"
        "depends_on: []\n"
        "touch_set: [src/auth/**]\n"
        "---\n\n"
        "## Context\n"
        "Sample task T-001.\n",
        encoding="utf-8",
    )
    (work / ".gitignore").write_text(
        "verify/logs/\nverify/code-index*.json\nverify/code-index*.db*\n",
        encoding="utf-8",
    )

    _run(["git", "add", "-A"], work, check=True)
    _run(["git", "commit", "-m", "feat: seed sample smort repo"], work, check=True)


def test_static_invariants() -> None:
    src = SMORT_SCRIPT.read_text(encoding="utf-8")
    assert "sys.dont_write_bytecode = True" in src, "Missing sys.dont_write_bytecode = True"
    assert os.access(SMORT_SCRIPT, os.X_OK), "scripts/verify/smort must remain executable"
    assert '.lstrip("./")' not in src and ".lstrip('./')" not in src, "Forbidden .lstrip('./') found"
    assert ("~" * 4) not in src, "Forbidden raw four-tilde fence found"

    tree = ast.parse(src, filename="smort")
    allowed = set(sys.stdlib_module_names) | {
        "_smort_lib",
        "_smort_deps",
        "_smort_truth",
        "_smort_graph",
        "_smort_viz",
    }
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                root_mod = alias.name.split(".")[0]
                assert root_mod in allowed, f"Non-stdlib import: {alias.name}"
        elif isinstance(node, ast.ImportFrom) and node.module:
            root_mod = node.module.split(".")[0]
            assert root_mod in allowed, f"Non-stdlib from-import: {node.module}"

    # Verify _smort_graph and _smort_viz are NOT imported at top level
    for node in tree.body:
        if isinstance(node, ast.Import):
            names = {a.name.split(".")[0] for a in node.names}
            assert "_smort_graph" not in names, "Eager top-level _smort_graph import forbidden"
            assert "_smort_viz" not in names, "Eager top-level _smort_viz import forbidden"
        elif isinstance(node, ast.ImportFrom) and node.module:
            root_mod = node.module.split(".")[0]
            assert root_mod not in ("_smort_graph", "_smort_viz"), f"Eager top-level {root_mod} import forbidden"


def test_inproc_cli_dispatch_and_lazy_imports() -> None:
    with tempfile.TemporaryDirectory() as td:
        work = Path(td) / "repo"
        work.mkdir()
        _setup_temp_repo(work)

        # --help exits 0 and documents bench, mcp, dashboard
        r_help = _run(["scripts/verify/smort", "--help"], work)
        assert r_help.returncode == 0, r_help.stderr
        assert "bench" in r_help.stdout and "mcp" in r_help.stdout and "dashboard" in r_help.stdout

        # Unknown verb exits 2
        r_unk = _run(["scripts/verify/smort", "nonexistent-verb-xyz"], work)
        assert r_unk.returncode == 2, f"Expected exit 2, got {r_unk.returncode}"
        assert "unknown smort verb" in r_unk.stderr.lower()

        # Index first (in-process)
        r_idx = _run(["scripts/verify/smort", "index"], work)
        assert r_idx.returncode == 0, f"smort index failed:\n{r_idx.stdout}\n{r_idx.stderr}"
        assert "OK: code-index clean" in r_idx.stdout

        # Compare in-process vs SMORT_SUBPROCESS=1 across verbs & error exit codes
        cases = [
            (["index"], (0,)),
            (["search", "validate_jwt", "--format", "leane"], (0,)),
            (["def", "validate_jwt", "--compact"], (0,)),
            (["def", "no_such_symbol_xyz", "--compact"], (4,)),
            (["resume", "--offline", "--compact"], (0,)),
            (["doctor", "--json"], (0, 2)),
        ]
        for verb_args, allowed_rcs in cases:
            r_in = _run(["scripts/verify/smort", *verb_args], work)
            r_sub = _run(["scripts/verify/smort", *verb_args], work, env={"SMORT_SUBPROCESS": "1"})
            assert r_in.returncode in allowed_rcs, f"{verb_args} unexpected rc={r_in.returncode}: {r_in.stderr}"
            assert r_in.returncode == r_sub.returncode, (
                f"rc mismatch for {verb_args}: inproc={r_in.returncode} vs subproc={r_sub.returncode}"
            )
            assert r_in.stdout == r_sub.stdout, (
                f"stdout mismatch for {verb_args}:\n--- INPROC ---\n{r_in.stdout}\n--- SUBPROC ---\n{r_sub.stdout}"
            )
            assert r_in.stderr == r_sub.stderr, (
                f"stderr mismatch for {verb_args}:\n--- INPROC ---\n{r_in.stderr}\n--- SUBPROC ---\n{r_sub.stderr}"
            )

        # Verify lazy imports: _smort_viz NOT loaded on smort search or smort resume,
        # and neither _smort_graph nor _smort_viz loaded on smort resume / smort --help.
        probe_code = (
            "import contextlib, io, json, runpy, sys\n"
            "sys.argv = ['scripts/verify/smort', *sys.argv[1:]]\n"
            "buf_out, buf_err = io.StringIO(), io.StringIO()\n"
            "rc = 0\n"
            "with contextlib.redirect_stdout(buf_out), contextlib.redirect_stderr(buf_err):\n"
            "    try:\n"
            "        runpy.run_path('scripts/verify/smort', run_name='__main__')\n"
            "    except SystemExit as e:\n"
            "        rc = 0 if e.code is None else int(e.code)\n"
            "print(json.dumps({\n"
            "    'rc': rc,\n"
            "    'has_graph': '_smort_graph' in sys.modules,\n"
            "    'has_viz': '_smort_viz' in sys.modules,\n"
            "    'out_len': len(buf_out.getvalue()),\n"
            "}))\n"
        )

        r_p_help = _run([sys.executable, "-B", "-c", probe_code, "--help"], work)
        assert r_p_help.returncode == 0, r_p_help.stderr
        d_help = json.loads(r_p_help.stdout)
        assert d_help["rc"] == 0 and not d_help["has_graph"] and not d_help["has_viz"], d_help

        r_p_res = _run([sys.executable, "-B", "-c", probe_code, "resume", "--offline", "--compact"], work)
        assert r_p_res.returncode == 0, r_p_res.stderr
        d_res = json.loads(r_p_res.stdout)
        assert d_res["rc"] == 0 and not d_res["has_graph"] and not d_res["has_viz"] and d_res["out_len"] > 0, d_res

        r_p_src = _run([sys.executable, "-B", "-c", probe_code, "search", "validate_jwt", "--format", "leane"], work)
        assert r_p_src.returncode == 0, r_p_src.stderr
        d_src = json.loads(r_p_src.stdout)
        assert d_src["rc"] == 0 and not d_src["has_viz"] and d_src["out_len"] > 0, d_src

        assert not (work / "scripts" / "verify" / "__pycache__").exists(), "Unexpected __pycache__ created!"


def test_warm_mcp_stdio_and_framing() -> None:
    with tempfile.TemporaryDirectory() as td:
        work = Path(td) / "repo"
        work.mkdir()
        _setup_temp_repo(work)
        assert _run(["scripts/verify/smort", "index"], work).returncode == 0

        reqs = [
            {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}},
            {"jsonrpc": "2.0", "method": "notifications/initialized", "params": {}},
            {"jsonrpc": "2.0", "id": 2, "method": "ping", "params": {}},
            {"jsonrpc": "2.0", "id": 3, "method": "tools/list", "params": {}},
            {"jsonrpc": "2.0", "id": 4, "method": "tools/call", "params": {"name": "smort_resume", "arguments": {"lane": "solo", "offline": True}}},
            {"jsonrpc": "2.0", "id": 5, "method": "tools/call", "params": {"name": "smort_search", "arguments": {"query": "validate_jwt", "graph": True}}},
            {"jsonrpc": "2.0", "id": 6, "method": "tools/call", "params": {"name": "smort_def", "arguments": {"symbol": "validate_jwt"}}},
            {"jsonrpc": "2.0", "id": 7, "method": "tools/call", "params": {"name": "smort_affected", "arguments": {"target": "src/auth/core.py"}}},
            {"jsonrpc": "2.0", "id": 8, "method": "tools/call", "params": {"name": "smort_explain", "arguments": {"target": "src/auth/core.py"}}},
            {"jsonrpc": "2.0", "id": 9, "method": "tools/call", "params": {"name": "smort_path", "arguments": {"source": "src/api/routes.py", "target": "src/auth/core.py"}}},
            {"jsonrpc": "2.0", "id": 10, "method": "tools/call", "params": {"name": "smort_appendix", "arguments": {"offline": True, "compact": True}}},
            {"jsonrpc": "2.0", "id": 11, "method": "tools/call", "params": {"name": "smort_section", "arguments": {"heading": "Secret Safety Section", "file": "docs/SECRET_DOC.md"}}},
            {"jsonrpc": "2.0", "id": 12, "method": "tools/call", "params": {"name": "smort_integrate", "arguments": {}}},
            {"jsonrpc": "2.0", "id": 13, "method": "unknown/method", "params": {}},
        ]
        ndjson_in = "\n".join(json.dumps(r) for r in reqs) + "\n"
        r_mcp = _run(["scripts/verify/smort", "mcp"], work, input_text=ndjson_in)
        assert r_mcp.returncode == 0, f"smort mcp failed:\n{r_mcp.stderr}"
        resps = [json.loads(line) for line in r_mcp.stdout.splitlines() if line.strip()]
        assert len(resps) == 13, f"Expected 13 responses (notification silent), got {len(resps)}"
        by_id = {r["id"]: r for r in resps}

        assert by_id[1]["result"]["serverInfo"]["name"] == "smort"
        assert by_id[2]["result"] == {}

        tools = by_id[3]["result"]["tools"]
        assert len(tools) <= 8 and len(tools) == 8, tools
        schema_bytes = len(json.dumps(tools).encode("utf-8"))
        assert schema_bytes < 5120, f"MCP schema exceeds 5 KB: {schema_bytes} B"
        tool_names = {t["name"] for t in tools}
        assert not any(w in n for n in tool_names for w in ("write", "integrate", "claim", "apply", "delete", "exec")), tool_names

        for rid in range(4, 12):
            res_obj = by_id[rid]["result"]
            assert res_obj["isError"] is False, f"Tool id={rid} errored: {res_obj}"
            txt = res_obj["content"][0]["text"]
            assert txt, f"Empty text for id={rid}"
            assert "ghp_1234567890abcdef1234567890abcdef1234" not in txt, "Raw secret leaked!"

        assert "@state " in by_id[4]["result"]["content"][0]["text"]
        assert "validate_jwt" in by_id[5]["result"]["content"][0]["text"]
        assert "@def " in by_id[6]["result"]["content"][0]["text"]
        assert "src/api/routes.py" in by_id[7]["result"]["content"][0]["text"]
        assert "Explain file:src/auth/core.py" in by_id[8]["result"]["content"][0]["text"]
        assert "src/api/routes.py" in by_id[9]["result"]["content"][0]["text"]
        assert "@ok " in by_id[10]["result"]["content"][0]["text"]
        assert "[redacted]" in by_id[11]["result"]["content"][0]["text"]
        assert by_id[12]["error"]["code"] == -32601
        assert by_id[13]["error"]["code"] == -32601

        # Content-Length framing support
        ping_raw = json.dumps({"jsonrpc": "2.0", "id": 77, "method": "ping"}).encode("utf-8")
        framed_in = f"Content-Length: {len(ping_raw)}\r\n\r\n" + ping_raw.decode("utf-8")
        r_fr = _run(["scripts/verify/smort", "mcp"], work, input_text=framed_in)
        assert r_fr.returncode == 0 and "Content-Length:" in r_fr.stdout and '"id":77' in r_fr.stdout, r_fr.stdout


def test_warm_db_handle_reuse_reload_and_inproc_resume() -> None:
    with tempfile.TemporaryDirectory() as td:
        work = Path(td) / "repo"
        work.mkdir()
        _setup_temp_repo(work)
        assert _run(["scripts/verify/smort", "index"], work).returncode == 0

        # Execute inside a fresh Python process rooted in `work` to inspect WarmDbHandle identity,
        # open_db call count, transparent reload on DB change, and in-process smort_resume git refresh.
        driver = """
import importlib.machinery, importlib.util, json, subprocess, sys
from pathlib import Path

smort_path = Path("scripts/verify/smort").resolve()
loader = importlib.machinery.SourceFileLoader("_smort_test_mod", str(smort_path))
spec = importlib.util.spec_from_loader("_smort_test_mod", loader)
mod = importlib.util.module_from_spec(spec)
loader.exec_module(mod)
G = mod._graph()

# Spy on G.open_db to verify persistent connection reuse
open_calls = []
orig_open_db = G.open_db
def spy_open_db(*a, **kw):
    open_calls.append((str(a[0]) if a else "", kw.get("read_only")))
    return orig_open_db(*a, **kw)
G.open_db = spy_open_db

# Spy on mod._run_readonly_script to verify smort_resume runs IN-PROCESS (never spawns subprocess!)
subproc_calls = []
orig_readonly = mod._run_readonly_script
def spy_readonly(name, extra_args):
    subproc_calls.append((name, list(extra_args)))
    return orig_readonly(name, extra_args)
mod._run_readonly_script = spy_readonly

dispatch = mod._dispatch_mcp_tool

# 1. Multiple DB-backed MCP tool calls MUST share the exact same persistent WarmDbHandle & connection
err1, out1 = dispatch("smort_def", {"symbol": "validate_jwt"})
h1 = mod._WARM_DB_HANDLE
c1 = h1._conn if h1 is not None else None
assert not err1 and "@def " in out1, (err1, out1)
assert h1 is not None and c1 is not None

for tname, targs in (
    ("smort_search", {"query": "validate_jwt", "graph": True}),
    ("smort_affected", {"target": "src/auth/core.py"}),
    ("smort_explain", {"target": "src/auth/core.py"}),
    ("smort_path", {"source": "src/api/routes.py", "target": "src/auth/core.py"}),
    ("smort_def", {"symbol": "handle_login"}),
):
    err_i, out_i = dispatch(tname, targs)
    assert not err_i and out_i, (tname, err_i, out_i)
    assert mod._WARM_DB_HANDLE is h1, f"Handle recreated unexpectedly on {tname}"
    assert h1._conn is c1, f"SQLite connection reopened unexpectedly on {tname}"

opens_after_reuse = len(open_calls)
assert opens_after_reuse == 1, f"Expected exactly 1 open_db across 6 calls, got {open_calls}"
assert open_calls[0][1] is True, f"Expected read_only=True open, got {open_calls[0]}"

# 2. Modify source + rebuild DB externally -> WarmDbHandle transparently reloads new connection!
auth_p = Path("src/auth/core.py")
auth_p.write_text(
    auth_p.read_text(encoding="utf-8")
    + "\\ndef brand_new_reloaded_symbol(x: int) -> int:\\n    return x + 42\\n",
    encoding="utf-8",
)
r_reb = subprocess.run([sys.executable, "-B", "scripts/verify/code-index", "build", "--quiet"], capture_output=True, text=True)
assert r_reb.returncode == 0, r_reb.stderr

err_new, out_new = dispatch("smort_def", {"symbol": "brand_new_reloaded_symbol"})
c2 = mod._WARM_DB_HANDLE._conn
assert not err_new and "brand_new_reloaded_symbol" in out_new, (err_new, out_new)
assert c2 is not c1, "Expected WarmDbHandle to reload connection after DB change"
assert len(open_calls) == 2, f"Expected exactly 2 open_db calls after reload, got {open_calls}"

# Next query reuses the reloaded connection c2 without reopening again
err_s2, out_s2 = dispatch("smort_search", {"query": "brand_new_reloaded_symbol"})
assert not err_s2 and "brand_new_reloaded_symbol" in out_s2, (err_s2, out_s2)
assert mod._WARM_DB_HANDLE._conn is c2
assert len(open_calls) == 2

# 3. smort_resume runs in-process AND refreshes git cache across new commits!
err_r1, out_r1 = dispatch("smort_resume", {"lane": "solo", "offline": True})
assert not err_r1 and "@state " in out_r1, (err_r1, out_r1)
assert not any(n == "smort-resume" for n, _ in subproc_calls), f"smort_resume used subprocess: {subproc_calls}"
sha1 = subprocess.run(["git", "rev-parse", "--short=7", "HEAD"], capture_output=True, text=True, check=True).stdout.strip()
assert f"sha={sha1}" in out_r1, (sha1, out_r1)

subprocess.run(["git", "add", "src/auth/core.py"], check=True)
subprocess.run(["git", "commit", "-m", "feat: add brand_new_reloaded_symbol"], capture_output=True, text=True, check=True)
sha2 = subprocess.run(["git", "rev-parse", "--short=7", "HEAD"], capture_output=True, text=True, check=True).stdout.strip()
assert sha2 != sha1

err_r2, out_r2 = dispatch("smort_resume", {"lane": "solo", "offline": True})
assert not err_r2 and f"sha={sha2}" in out_r2, (sha2, out_r2)
assert not any(n == "smort-resume" for n, _ in subproc_calls), f"smort_resume used subprocess: {subproc_calls}"

# 4. Clean handle shutdown
mod._close_warm_db_handle()
assert mod._WARM_DB_HANDLE is None

print(json.dumps({
    "ok": True,
    "opens_after_reuse": opens_after_reuse,
    "opens_after_reload": len(open_calls),
    "sha1": sha1,
    "sha2": sha2,
}))
"""
        r_drv = _run([sys.executable, "-B", "-c", driver], work)
        assert r_drv.returncode == 0, f"Warm DB handle test failed:\n{r_drv.stdout}\n{r_drv.stderr}"
        res = json.loads(r_drv.stdout)
        assert res["ok"] is True and res["opens_after_reuse"] == 1 and res["opens_after_reload"] == 2, res


def test_bench_cli() -> None:
    with tempfile.TemporaryDirectory() as td:
        work = Path(td) / "repo"
        work.mkdir()
        _setup_temp_repo(work)

        # 1. Read-only check when SQLite DB does NOT exist yet
        status_before = _run(["git", "status", "--porcelain"], work, check=True).stdout
        r_nodb = _run(["scripts/verify/smort", "bench", "--iterations", "1", "--json"], work)
        assert r_nodb.returncode == 0, f"smort bench (no db) failed:\n{r_nodb.stdout}\n{r_nodb.stderr}"
        j_nodb = json.loads(r_nodb.stdout)
        assert j_nodb["read_only"] is True
        assert j_nodb["timings"]["search_sqlite_ab"]["db_available"] is False
        assert j_nodb["timings"]["search_sqlite_ab"]["mode"] == "in_memory_check"
        assert j_nodb["timings"]["search_sqlite_ab"]["sanity"]["all_rc_ok"] is True
        assert _run(["git", "status", "--porcelain"], work, check=True).stdout == status_before
        assert not (work / "verify" / "code-index.db").exists(), "bench must stay strictly read-only!"

        # 2. Index the repo, then run full alternating A/B bench --iterations 2 --json
        assert _run(["scripts/verify/smort", "index"], work).returncode == 0
        r_bj = _run(["scripts/verify/smort", "bench", "--iterations", "2", "--json"], work)
        assert r_bj.returncode == 0, f"smort bench --json failed:\n{r_bj.stdout}\n{r_bj.stderr}"
        bj = json.loads(r_bj.stdout)

        assert isinstance(bj.get("measured_on"), str) and "Python" in bj["measured_on"] and "CPUs" in bj["measured_on"], bj
        assert bj["iterations"] == 2 and bj["order"] == "alternating_AB" and bj["read_only"] is True
        timings = bj["timings"]
        assert timings["python_startup_floor"]["count"] == 2 and timings["python_startup_floor"]["median_ms"] > 0
        sab = timings["search_sqlite_ab"]
        assert sab["db_available"] is True and sab["mode"] == "db_ab"
        assert sab["warm_inproc"]["count"] == 2 and sab["cold_cli"]["count"] == 2
        assert sab["sanity"]["warm_hits"] >= 1 and sab["sanity"]["hits_match"] is True and sab["sanity"]["all_rc_ok"] is True
        cab = timings["cli_dispatch_ab"]
        assert cab["inproc"]["count"] == 2 and cab["subprocess"]["count"] == 2
        assert cab["sanity"]["rc_match"] is True and cab["sanity"]["all_rc_ok"] is True

        accels = bj["accelerators"]
        for k in ("ftlc", "blood", "bgrep", "xerj", "smort_accel", "tree_sitter", "clang", "gcc"):
            assert k in accels and "available" in accels[k], (k, accels)

        # 3. Human-readable bench output includes "Measured on:" and "Accelerators:"
        r_txt = _run(["scripts/verify/smort", "bench", "--iterations", "1"], work)
        assert r_txt.returncode == 0, r_txt.stderr
        assert "Measured on:" in r_txt.stdout and "Accelerators:" in r_txt.stdout, r_txt.stdout

        # 4. Optional verify/logs/smort-accel version probe (+ batch-strip capability & timing probe)
        fake_accel = work / "verify" / "logs" / "smort-accel"
        fake_accel.parent.mkdir(parents=True, exist_ok=True)
        fake_accel.write_text(
            "#!/usr/bin/env python3\n"
            "import json, sys\n"
            "if len(sys.argv) > 1 and sys.argv[1] == 'version':\n"
            "    print(json.dumps({'engine': 'smort-accel', 'lang': 'c23', 'ops': ['version', 'sha256', 'batch-strip']}))\n"
            "    sys.exit(0)\n"
            "if len(sys.argv) > 1 and sys.argv[1] == 'batch-strip':\n"
            "    files = [a for a in sys.argv[2:] if a != '--']\n"
            "    print(json.dumps({'files': len(files)}))\n"
            "    sys.exit(0)\n"
            "sys.exit(2)\n",
            encoding="utf-8",
        )
        fake_accel.chmod(0o755)
        r_ac = _run(["scripts/verify/smort", "bench", "--iterations", "1", "--json"], work)
        assert r_ac.returncode == 0, r_ac.stderr
        ac_info = json.loads(r_ac.stdout)["accelerators"]["smort_accel"]
        assert ac_info["available"] is True and ac_info["source"] == "verify/logs/smort-accel", ac_info
        assert ac_info["version_probe"]["ok"] is True and ac_info["version_probe"]["data"]["engine"] == "smort-accel", ac_info
        assert ac_info["batch_strip_available"] is True, ac_info
        assert ac_info["batch_strip_probe"]["supported"] is True and ac_info["batch_strip_probe"]["ok"] is True, ac_info
        assert ac_info["batch_strip_probe"]["files"] >= 1 and ac_info["batch_strip_probe"]["elapsed_ms"] >= 0, ac_info

        # 5. Usage error handling
        assert _run(["scripts/verify/smort", "bench", "--iterations", "0"], work).returncode == 2
        assert _run(["scripts/verify/smort", "bench", "--bogus-flag"], work).returncode == 2
        assert _run(["scripts/verify/smort", "bench", "--help"], work).returncode == 0

        # Tracked repo files untouched
        assert _run(["git", "status", "--porcelain"], work, check=True).stdout == status_before


def test_mcp_protocol_errors_dos_and_inproc_state() -> None:
    """Regression tests for in-process CWD/state restoration, JSON-RPC -32700/-32600/-32601/-32602,
    multi-byte UTF-8 Content-Length framing, Content-Type header order, oversized DoS guard, and C++ :: headings."""
    with tempfile.TemporaryDirectory() as td:
        work = Path(td) / "repo"
        work.mkdir()
        _setup_temp_repo(work)
        (work / "docs" / "CPP.md").write_text(
            "---\ntitle: Cpp\n# Frontmatter Comment\n---\n\n"
            "## std::vector (café §4)\n"
            "Notes on std::vector with token ghp_1234567890abcdef1234567890abcdef1234.\n",
            encoding="utf-8",
        )

        # 1. NDJSON JSON-RPC error codes: -32700 parse error (continues!), -32600 invalid request,
        #    -32602 invalid params (incl. bad int 'top': 'abc' & bool 'top': true), silent non-notifications/* notification!
        ndjson_lines = [
            "{malformed json",
            "[1, 2, 3]",
            json.dumps({"jsonrpc": "1.0", "id": 10, "method": "ping"}),
            json.dumps({"jsonrpc": "2.0", "id": 11}),
            json.dumps({"jsonrpc": "2.0", "id": True, "method": "ping"}),
            json.dumps({"jsonrpc": "2.0", "method": "ping"}),  # notification (no id) -> silent!
            json.dumps({"jsonrpc": "2.0", "id": 12, "method": "tools/call", "params": "not-a-dict"}),
            json.dumps({"jsonrpc": "2.0", "id": 13, "method": "tools/call", "params": {"name": "smort_search", "arguments": "bad"}}),
            json.dumps({"jsonrpc": "2.0", "id": 14, "method": "tools/call", "params": {"name": "smort_search", "arguments": {"query": "x", "top": "abc"}}}),
            json.dumps({"jsonrpc": "2.0", "id": 15, "method": "tools/call", "params": {"name": "smort_search", "arguments": {"query": "x", "top": True}}}),
            json.dumps({"jsonrpc": "2.0", "id": 16, "method": "tools/call", "params": {"name": "smort_def", "arguments": {}}}),
            json.dumps({"jsonrpc": "2.0", "id": 17, "method": "tools/call", "params": {"name": "smort_section", "arguments": {"heading": "std::vector", "file": "docs/CPP.md"}}}),
            json.dumps({"jsonrpc": "2.0", "id": 18, "method": "ping", "params": {}}),
        ]
        r_err = _run(["scripts/verify/smort", "mcp"], work, input_text="\n".join(ndjson_lines) + "\n")
        assert r_err.returncode == 0, f"smort mcp crashed on malformed requests:\n{r_err.stderr}"
        resps = [json.loads(ln) for ln in r_err.stdout.splitlines() if ln.strip()]
        assert len(resps) == 12, f"Expected 12 responses (notification silent), got {len(resps)}: {resps}"
        assert resps[0]["error"]["code"] == -32700 and resps[0]["id"] is None
        assert resps[1]["error"]["code"] == -32600 and resps[1]["id"] is None
        by_id = {r["id"]: r for r in resps if r["id"] is not None}
        assert by_id[10]["error"]["code"] == -32600
        assert by_id[11]["error"]["code"] == -32600
        assert resps[4]["error"]["code"] == -32600 and resps[4]["id"] is None
        for rid in (12, 13, 14, 15, 16):
            assert by_id[rid]["error"]["code"] == -32602, (rid, by_id[rid])
        sec_res = by_id[17]["result"]
        assert sec_res["isError"] is False and "Notes on std::vector" in sec_res["content"][0]["text"]
        assert "ghp_1234567890abcdef1234567890abcdef1234" not in sec_res["content"][0]["text"]
        assert by_id[18]["result"] == {}

        # 2. Multi-byte UTF-8 Content-Length framing + Content-Type header BEFORE Content-Length!
        req_mb = json.dumps(
            {"jsonrpc": "2.0", "id": 21, "method": "tools/call", "params": {"name": "smort_section", "arguments": {"heading": "café §4", "file": "docs/CPP.md"}}},
            ensure_ascii=False,
        ).encode("utf-8")
        req_p2 = json.dumps({"jsonrpc": "2.0", "id": 22, "method": "ping"}).encode("utf-8")
        framed_bytes = (
            b"Content-Type: application/vscode-jsonrpc; charset=utf-8\r\n"
            + f"Content-Length: {len(req_mb)}\r\n\r\n".encode("ascii")
            + req_mb
            + f"Content-Length: {len(req_p2)}\r\n\r\n".encode("ascii")
            + req_p2
        )
        r_mb = subprocess.run(
            ["scripts/verify/smort", "mcp"],
            cwd=str(work),
            input=framed_bytes,
            capture_output=True,
        )
        assert r_mb.returncode == 0, r_mb.stderr.decode("utf-8", errors="replace")
        out_mb = r_mb.stdout.decode("utf-8")
        assert '"id":21' in out_mb and '"id":22' in out_mb and "Notes on std::vector" in out_mb, out_mb

        # 3. Oversized / negative Content-Length DoS guards return -32600 cleanly without hanging/OOM
        for bad_hdr in ("Content-Length: -5\r\n\r\n", "Content-Length: 999999999\r\n\r\n"):
            r_dos = _run(["scripts/verify/smort", "mcp"], work, input_text=bad_hdr)
            assert r_dos.returncode == 0 and '"code":-32600' in r_dos.stdout, (bad_hdr, r_dos.stdout, r_dos.stderr)

        # 4. In-process runpy dispatch restores sys.argv, sys.path, sys.dont_write_bytecode, AND CWD!
        probe_state = """
import importlib.machinery, importlib.util, json, os, sys
from pathlib import Path

smort_path = Path("scripts/verify/smort").resolve()
loader = importlib.machinery.SourceFileLoader("_smort_state_mod", str(smort_path))
spec = importlib.util.spec_from_loader("_smort_state_mod", loader)
mod = importlib.util.module_from_spec(spec)
loader.exec_module(mod)

mut_script = Path("scripts/verify/_tmp_mutator")
mut_script.write_text(
    "import os, sys\\n"
    "os.chdir('docs')\\n"
    "sys.dont_write_bytecode = False\\n"
    "sys.path.insert(0, '/nonexistent_mut_path')\\n"
    "print('mutated')\\n"
    "sys.exit(7)\\n",
    encoding="utf-8",
)
cwd_before = os.getcwd()
argv_before = list(sys.argv)
dwb_before = sys.dont_write_bytecode
rc1, out1 = mod._run_inproc_script("_tmp_mutator", ["--foo"], force_inproc=True)
assert rc1 == 7 and out1 == "mutated", (rc1, out1)
assert os.getcwd() == cwd_before, f"CWD leaked: {os.getcwd()} != {cwd_before}"
assert sys.argv == argv_before
assert sys.dont_write_bytecode == dwb_before
assert "/nonexistent_mut_path" not in sys.path

rc2 = mod._exec_verb_inproc(mut_script, [])
assert rc2 == 7
assert os.getcwd() == cwd_before, f"CWD leaked in _exec_verb_inproc: {os.getcwd()}"
assert sys.dont_write_bytecode == dwb_before
assert "/nonexistent_mut_path" not in sys.path
mut_script.unlink()
print("STATE_OK")
"""
        r_st = _run([sys.executable, "-B", "-c", probe_state], work)
        assert r_st.returncode == 0 and "STATE_OK" in r_st.stdout, r_st.stdout + r_st.stderr


def test_dashboard_5tab_healing_and_graph_controls() -> None:
    """Verify 5-tab smort dashboard (Self-Healing CI & Prod + upgraded Architecture Graph), redaction, and XSS safety."""
    import re
    import datetime as _dt

    with tempfile.TemporaryDirectory() as td:
        work = Path(td) / "repo"
        work.mkdir()
        _setup_temp_repo(work)
        # Include tests/ in ROOTS and add a governing ADR so node inspector exercises symbols, ADRs, tasks & tests.
        pm_p = work / "PROJECT-MAP.md"
        pm_p.write_text(
            pm_p.read_text(encoding="utf-8").replace("<!-- PROJECT-MAP:ROOTS: src -->", "<!-- PROJECT-MAP:ROOTS: src, tests -->"),
            encoding="utf-8",
        )
        (work / "docs" / "decisions").mkdir(parents=True, exist_ok=True)
        (work / "docs" / "decisions" / "D-001-jwt.md").write_text(
            "# D-001: JWT token contract\n\n"
            "Status: accepted\n\n"
            "Governs S1.C1 and `src/auth/core.py`.\n",
            encoding="utf-8",
        )
        assert _run(["scripts/verify/smort", "index"], work).returncode == 0

        now_iso = _dt.datetime.now(_dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        canary = "ghp_99887766554433221100aabbccddeeff1122"
        xss_str = "</script><img src=x onerror=alert(1)>"

        (work / "verify").mkdir(parents=True, exist_ok=True)
        (work / "verify" / "heal-policy.json").write_text(
            json.dumps({
                "schema_version": 1,
                "ci_healing": {
                    "mode": "pr-autofix",
                    "breaker": {"window_minutes": 60, "max_actions": 2},
                },
                "prod_healing": {
                    "mode": "owner-confirm",
                    "cooldown_minutes": 15,
                    "breaker": {"window_minutes": 60, "max_mitigations": 2},
                },
            }, indent=2),
            encoding="utf-8",
        )
        ev_dir = work / "verify" / "events"
        ev_dir.mkdir(parents=True, exist_ok=True)
        (ev_dir / "ci-heal.jsonl").write_text(
            "\n".join([
                json.dumps({
                    "id": "ci-ev-1", "ts": now_iso, "type": "ci_rerun", "ok": True, "rc": 0,
                    "task": "T-001", "sha": "1111aaa", "reason": f"Flake rerun {canary} {xss_str}",
                }),
                json.dumps({
                    "id": "ci-ev-2", "ts": now_iso, "type": "ci_rerun", "ok": False, "rc": 1,
                    "task": "T-001", "sha": "2222bbb", "reason": "Second rerun tripping breaker",
                }),
            ]) + "\n",
            encoding="utf-8",
        )
        (ev_dir / "prod-heal.jsonl").write_text(
            json.dumps({
                "id": "pr-ev-1", "ts": now_iso, "type": "prod_mitigation", "ok": True, "rc": 0,
                "sha": "deadbeef1234", "reason": f"Rollback initiated token={canary}",
                "extra": {"blocked_sha": "deadbeef1234", "incident_id": "INC-20261228-deadbeef"},
            }) + "\n",
            encoding="utf-8",
        )

        inc_dir = work / "verify" / "incidents"
        inc_dir.mkdir(parents=True, exist_ok=True)
        (inc_dir / "INC-20261228-deadbeef.md").write_text(
            "# Incident Dossier: INC-20261228-deadbeef\n\n"
            f"**Title:** Auth 500 spike {xss_str} {canary}\n\n"
            "| Field | Value |\n|---|---|\n"
            "| Incident ID | `INC-20261228-deadbeef` |\n"
            "| Severity | `critical` |\n"
            "| Culprit SHA | `deadbeef1234` |\n"
            "| Constituents | `S1.C1` |\n"
            "| Linked Tasks | `T-001` |\n\n"
            "- **Matched stack/repo files:** `src/auth/core.py`\n",
            encoding="utf-8",
        )
        (inc_dir / "INC-20261228-closed01.md").write_text(
            "---\nid: INC-20261228-closed01\nseverity: low\nstatus: resolved\nsummary: Already fixed\n---\n",
            encoding="utf-8",
        )
        (work / ".env").write_text(f"ENV_LEAK={canary}\n", encoding="utf-8")
        (inc_dir / "INC-20261228-symlink01.md").symlink_to(work / ".env")

        r_dash = _run(["scripts/verify/smort", "dashboard", "--offline", "--out", "verify/logs/dashboard.html"], work)
        assert r_dash.returncode == 0, f"smort dashboard failed:\n{r_dash.stdout}\n{r_dash.stderr}"

        html_out = (work / "verify" / "logs" / "dashboard.html").read_text(encoding="utf-8")
        assert "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; img-src data:;" in html_out
        assert "http://" not in html_out and "https://" not in html_out
        assert canary not in html_out, "Canary secret leaked into dashboard HTML!"
        assert "</script><img" not in html_out, "Raw XSS breakout leaked into dashboard HTML!"
        assert 'data-t="healing"' in html_out and 'id="p-healing"' in html_out
        assert "Self-Healing (CI &amp; Prod)" in html_out
        assert "Heal Status" in html_out
        # Upgraded Architecture Graph controls
        for tok in ('id="gq"', 'id="gfilters"', 'id="greset"', "Reset View", "mousedown", "wheel", "hasOwn.call(D.colors", "Math.max(0.05"):
            assert tok in html_out, f"Missing graph control/safety token: {tok}"

        m_json = re.search(r'<script type="application/json" id="smort-dash-data">(.*?)</script>', html_out, re.S)
        assert m_json is not None, "Missing smort-dash-data script tag"
        data = json.loads(m_json.group(1))
        assert data["summary"]["heal_status"] == "BREAKER OPEN", data["summary"]
        h = data["healing"]
        assert h["ci_mode"] == "pr-autofix" and h["prod_mode"] == "owner-confirm", h
        assert h["ci_breaker"]["open"] is True and h["ci_breaker"]["state"] == "OPEN" and h["ci_breaker"]["window_count"] == 2
        assert h["prod_breaker"]["open"] is False and h["prod_breaker"]["cooldown_active"] is True
        inc_ids = [x["id"] for x in h["incidents"]]
        assert inc_ids == ["INC-20261228-deadbeef"], inc_ids
        assert h["incidents"][0]["culprit_sha"] == "deadbeef1234"
        assert "[redacted]" in h["incidents"][0]["summary"]
        assert len(h["timeline"]) == 3
        shards = {e["shard"] for e in h["timeline"]}
        assert shards == {"ci-heal", "prod-heal"}, shards

        # Node inspector fields populated per file (symbols, ADRs, tasks, tests)
        auth_node = next((n for n in data["nodes"] if n["path"] == "src/auth/core.py"), None)
        assert auth_node is not None, data["nodes"]
        assert any("validate_jwt" in s for s in auth_node["symbols"]), auth_node
        assert any("D-001" in a for a in auth_node["adrs"]), auth_node
        assert any("T-001" in t for t in auth_node["tasks"]), auth_node
        assert any("test_auth.py" in t for t in auth_node["tests"]), auth_node


def test_accel_cli_status_build_and_safety() -> None:
    """Verify smort accel status, dry-run build, safe-path rejection, and optional atomic compile + bench."""
    with tempfile.TemporaryDirectory() as td:
        work = Path(td) / "repo"
        work.mkdir()
        _setup_temp_repo(work)

        # --help documents accel and 5-tab dashboard
        r_help = _run(["scripts/verify/smort", "--help"], work)
        assert r_help.returncode == 0 and "accel" in r_help.stdout and "5-tab" in r_help.stdout, r_help.stdout

        # 1. Read-only accel status --json (no accel/smort_accel.c yet)
        status_before = _run(["git", "status", "--porcelain"], work, check=True).stdout
        r_st = _run(["scripts/verify/smort", "accel", "status", "--json"], work)
        assert r_st.returncode == 0, f"accel status failed:\n{r_st.stdout}\n{r_st.stderr}"
        st_j = json.loads(r_st.stdout)
        assert st_j["read_only"] is True
        assert st_j["source"]["present"] is False
        for k in ("ftlc", "clang", "gcc"):
            assert k in st_j["compilers"] and "available" in st_j["compilers"][k]
        for k in ("blood", "bgrep", "xerj", "tree_sitter"):
            assert k in st_j["tools"] and "available" in st_j["tools"][k]
        assert "available" in st_j["binary"]

        # 2. Safe-path rejections on --out (traversal, secret path, symlink target)
        for bad_out in ("../escape", "/tmp/smort_escape_bin", ".env", ".git/smort-accel"):
            r_bad = _run(["scripts/verify/smort", "accel", "build", "--out", bad_out, "--dry-run", "--json"], work)
            assert r_bad.returncode == 2, f"Expected rc=2 for --out {bad_out}, got {r_bad.returncode}: {r_bad.stdout} {r_bad.stderr}"
            assert json.loads(r_bad.stdout)["status"] == "unsafe_out_path"

        (work / "verify" / "logs").mkdir(parents=True, exist_ok=True)
        sym_out = work / "verify" / "logs" / "sym-accel"
        sym_out.symlink_to(work / "AGENTS.md")
        r_sym = _run(["scripts/verify/smort", "accel", "build", "--out", "verify/logs/sym-accel", "--dry-run", "--json"], work)
        assert r_sym.returncode == 2 and json.loads(r_sym.stdout)["status"] == "unsafe_out_path", r_sym.stdout
        sym_out.unlink()

        # 3. Missing accel/smort_accel.c exits cleanly with rc=4 and guidance
        r_miss = _run(["scripts/verify/smort", "accel", "build", "--dry-run", "--json"], work)
        assert r_miss.returncode == 4, (r_miss.returncode, r_miss.stdout, r_miss.stderr)
        miss_j = json.loads(r_miss.stdout)
        assert miss_j["status"] == "source_missing" and "smort_accel.c" in miss_j["guidance"]

        # Missing binary on bench exits cleanly with rc=4 and guidance
        r_bmiss = _run(["scripts/verify/smort", "accel", "bench", "--json"], work)
        assert r_bmiss.returncode == 4 and json.loads(r_bmiss.stdout)["status"] == "binary_missing"

        # 4. Copy real accel/smort_accel.c into temp repo -> test dry-run & atomic --execute + bench
        src_c = REPO_ROOT / "accel" / "smort_accel.c"
        assert src_c.is_file(), f"Missing {src_c}"
        (work / "accel").mkdir(parents=True, exist_ok=True)
        shutil.copy2(src_c, work / "accel" / "smort_accel.c")

        r_st2 = _run(["scripts/verify/smort", "accel", "status", "--json"], work)
        assert r_st2.returncode == 0
        st2 = json.loads(r_st2.stdout)
        assert st2["source"]["present"] is True and st2["source"]["size_bytes"] > 1000

        # Conflicting --dry-run --execute -> rc=2
        assert _run(["scripts/verify/smort", "accel", "build", "--dry-run", "--execute"], work).returncode == 2

        if st2["compilers"]["recommended"]:
            # Default build is dry-run (writes nothing)
            r_dry = _run(["scripts/verify/smort", "accel", "build", "--dry-run", "--json"], work)
            assert r_dry.returncode == 0, r_dry.stdout + r_dry.stderr
            dry_j = json.loads(r_dry.stdout)
            assert dry_j["ok"] is True and dry_j["dry_run"] is True and dry_j["executed"] is False
            assert dry_j["command"] and not (work / "verify" / "logs" / "smort-accel").exists()

            r_def_dry = _run(["scripts/verify/smort", "accel", "build", "--json"], work)
            assert r_def_dry.returncode == 0 and json.loads(r_def_dry.stdout)["executed"] is False
            assert not (work / "verify" / "logs" / "smort-accel").exists()

            # --execute compiles atomically and probes version
            r_exec = _run(["scripts/verify/smort", "accel", "build", "--execute", "--json"], work)
            assert r_exec.returncode == 0, f"accel build --execute failed:\n{r_exec.stdout}\n{r_exec.stderr}"
            ex_j = json.loads(r_exec.stdout)
            assert ex_j["ok"] is True and ex_j["executed"] is True and ex_j["out"] == "verify/logs/smort-accel"
            assert ex_j["version_probe"]["ok"] is True and ex_j["version_probe"]["data"]["engine"] == "smort-accel"
            assert (work / "verify" / "logs" / "smort-accel").is_file()
            assert not list((work / "verify" / "logs").glob("*.tmp")), "Leftover temp build files!"

            # accel bench runs bench-scan over sample repo files
            r_ab = _run(["scripts/verify/smort", "accel", "bench", "--iterations", "2", "--json"], work)
            assert r_ab.returncode == 0, f"accel bench failed:\n{r_ab.stdout}\n{r_ab.stderr}"
            ab_j = json.loads(r_ab.stdout)
            assert ab_j["ok"] is True and ab_j["bench_scan"]["files"] >= 1 and ab_j["timing"]["count"] == 2

        # Clean up copied untracked accel/ and verify repo remained clean
        shutil.rmtree(work / "accel")
        assert _run(["git", "status", "--porcelain"], work, check=True).stdout == status_before


def test_mcp_explain_surfaces_open_incidents_and_schema_budget() -> None:
    """Verify smort mcp smort_explain surfaces open verify/incidents/INC-*.md dossiers while preserving <=8 tools & <5000B schema."""
    with tempfile.TemporaryDirectory() as td:
        work = Path(td) / "repo"
        work.mkdir()
        _setup_temp_repo(work)
        assert _run(["scripts/verify/smort", "index"], work).returncode == 0

        canary = "ghp_abcdef0123456789abcdef0123456789abcd"
        inc_dir = work / "verify" / "incidents"
        inc_dir.mkdir(parents=True, exist_ok=True)
        (inc_dir / "INC-20261228-99aa11bb.md").write_text(
            "---\n"
            "id: INC-20261228-99aa11bb\n"
            "severity: critical\n"
            "status: open\n"
            "culprit_sha: feedface1234\n"
            "constituents: [S1.C1]\n"
            "tasks: [T-001]\n"
            "files: [src/auth/core.py]\n"
            f"summary: Token regression leaked {canary}\n"
            "---\n\n"
            "Correlated with `src/auth/core.py` and S1.C1.\n",
            encoding="utf-8",
        )
        (inc_dir / "INC-20261228-closed99.md").write_text(
            "---\nid: INC-20261228-closed99\nseverity: high\nstatus: closed\nfiles: [src/auth/core.py]\nsummary: Closed issue\n---\n",
            encoding="utf-8",
        )
        (work / ".env").write_text(f"SECRET={canary}\n", encoding="utf-8")
        (inc_dir / "INC-20261228-sym99.md").symlink_to(work / ".env")

        reqs = [
            {"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {}},
            {"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {"name": "smort_explain", "arguments": {"target": "src/auth/core.py"}}},
        ]
        r_mcp = _run(["scripts/verify/smort", "mcp"], work, input_text="\n".join(json.dumps(r) for r in reqs) + "\n")
        assert r_mcp.returncode == 0, r_mcp.stderr
        resps = {r["id"]: r for r in (json.loads(ln) for ln in r_mcp.stdout.splitlines() if ln.strip())}

        tools = resps[1]["result"]["tools"]
        assert len(tools) <= 8, len(tools)
        schema_bytes = len(json.dumps(tools).encode("utf-8"))
        assert schema_bytes < 5000, f"MCP tool schema exceeds 5000 bytes: {schema_bytes}"

        expl_res = resps[2]["result"]
        assert expl_res["isError"] is False, expl_res
        txt = expl_res["content"][0]["text"]
        assert "Incidents:" in txt and "INC-20261228-99aa11bb" in txt, txt
        assert "INC-20261228-closed99" not in txt, txt
        assert "INC-20261228-sym99" not in txt, txt
        assert canary not in txt and "[redacted]" in txt, txt


def test_status_cli_fleet_cockpit_and_redaction() -> None:
    """Verify smort status (--offline, --json, --compact, text), lazy imports, task branches, parked/dev_ahead, worktrees, open INC next_cmd, and secret redaction."""
    with tempfile.TemporaryDirectory() as td:
        work = Path(td) / "repo"
        work.mkdir()
        _setup_temp_repo(work)

        # --help lists status and impact
        r_help = _run(["scripts/verify/smort", "--help"], work)
        assert r_help.returncode == 0 and "status" in r_help.stdout and "impact" in r_help.stdout, r_help.stdout

        # Lazy import check: smort status must NOT load _smort_graph or _smort_viz
        probe_code = (
            "import contextlib, io, json, runpy, sys\n"
            "sys.argv = ['scripts/verify/smort', 'status', '--offline', '--compact']\n"
            "buf_out, buf_err = io.StringIO(), io.StringIO()\n"
            "rc = 0\n"
            "with contextlib.redirect_stdout(buf_out), contextlib.redirect_stderr(buf_err):\n"
            "    try:\n"
            "        runpy.run_path('scripts/verify/smort', run_name='__main__')\n"
            "    except SystemExit as e:\n"
            "        rc = 0 if e.code is None else int(e.code)\n"
            "print(json.dumps({'rc': rc, 'has_graph': '_smort_graph' in sys.modules, 'has_viz': '_smort_viz' in sys.modules}))\n"
        )
        r_lazy = _run([sys.executable, "-B", "-c", probe_code], work)
        assert r_lazy.returncode == 0, r_lazy.stderr
        d_lazy = json.loads(r_lazy.stdout)
        assert d_lazy["rc"] == 0 and not d_lazy["has_graph"] and not d_lazy["has_viz"], d_lazy

        # 1. Clean repo on main with ready T-001 -> recommends smort claim --lane solo, strictly read-only
        status_before = _run(["git", "status", "--porcelain"], work, check=True).stdout
        r_j = _run(["scripts/verify/smort", "status", "--offline", "--json"], work)
        assert r_j.returncode == 0, r_j.stderr
        st = json.loads(r_j.stdout)
        assert st["read_only"] is True
        assert st["repo"]["branch"] == "main" and st["repo"]["clean"] is True and st["repo"]["dirty_files"] == 0
        assert st["repo"]["worktrees"] == 1 and st["repo"]["linked_worktrees"] == 0
        assert st["fleet"]["tasks"]["ready"] == 1 and st["fleet"]["tasks"]["in_progress"] == 0
        assert st["fleet"]["tasks"]["awaiting_slot"] == 0
        assert "smort claim --lane solo" in st["next_cmd"], st
        assert _run(["git", "status", "--porcelain"], work, check=True).stdout == status_before
        assert not (work / "verify" / "logs" / "code-index.db").exists(), "smort status must stay strictly read-only!"

        # Compact & text outputs
        r_cmp = _run(["scripts/verify/smort", "status", "--offline", "--compact"], work)
        assert r_cmp.returncode == 0
        for tok in ("@status ", "@fleet ", "@appendix ", "@heal ", "@next "):
            assert tok in r_cmp.stdout, (tok, r_cmp.stdout)
        r_txt = _run(["scripts/verify/smort", "status", "--offline"], work)
        assert r_txt.returncode == 0 and "smort status" in r_txt.stdout and "Next:" in r_txt.stdout, r_txt.stdout

        # 2. Add smort/dev M0 commit ahead of main, parked ref, linked worktree, and active smort/T-001 with dirty file
        _run(["git", "checkout", "-b", "smort/dev"], work, check=True)
        (work / "docs" / "M0_NOTE.md").write_text("# M0 staged note\n", encoding="utf-8")
        _run(["git", "add", "docs/M0_NOTE.md"], work, check=True)
        _run(["git", "commit", "-m", "chore: stage M0 commit on smort/dev"], work, check=True)
        _run(["git", "checkout", "main"], work, check=True)

        head_sha = _run(["git", "rev-parse", "HEAD"], work, check=True).stdout.strip()
        _run(["git", "update-ref", "refs/smort/parked/T-001-wip", head_sha], work, check=True)

        wt_dir = Path(td) / "wt_linked"
        _run(["git", "worktree", "add", "-b", "smort/T-002", str(wt_dir), "main"], work, check=True)
        try:
            _run(["git", "checkout", "-b", "smort/T-001"], work, check=True)
            (work / "src" / "auth" / "core.py").write_text(
                (work / "src" / "auth" / "core.py").read_text(encoding="utf-8") + "\n# dirty edit\n",
                encoding="utf-8",
            )
            r_tb = _run(["scripts/verify/smort", "status", "--offline", "--json"], work)
            assert r_tb.returncode == 0, r_tb.stderr
            st_tb = json.loads(r_tb.stdout)
            assert st_tb["repo"]["branch"] == "smort/T-001" and st_tb["repo"]["dirty_files"] == 1
            assert st_tb["repo"]["worktrees"] == 2 and st_tb["repo"]["linked_worktrees"] == 1
            assert "smort/T-001" in st_tb["fleet"]["active_task_branches"]
            assert "smort/T-002" in st_tb["fleet"]["active_task_branches"]
            assert st_tb["fleet"]["parked_count"] == 1 and st_tb["fleet"]["dev_ahead"] == 1
            assert "smort gate --fast" in st_tb["next_cmd"] and "T-001" in st_tb["next_cmd"], st_tb
            _run(["git", "checkout", "--", "src/auth/core.py"], work, check=True)
            _run(["git", "checkout", "main"], work, check=True)
        finally:
            _run(["git", "worktree", "remove", "--force", str(wt_dir)], work)

        # 3. Awaiting-slot task on main recommends smort brief
        t1 = work / "tasks" / "T-001.md"
        t1_orig = t1.read_text(encoding="utf-8")
        t1.write_text(t1_orig.replace("status: ready", "status: awaiting-slot"), encoding="utf-8")
        _run(["git", "add", "tasks/T-001.md"], work, check=True)
        _run(["git", "commit", "-m", "chore: T-001 awaiting slot"], work, check=True)
        r_aw = _run(["scripts/verify/smort", "status", "--base", "main", "--offline", "--json"], work)
        assert r_aw.returncode == 0, r_aw.stderr
        st_aw = json.loads(r_aw.stdout)
        assert st_aw["fleet"]["tasks"]["awaiting_slot"] == 1 and "smort brief" in st_aw["next_cmd"], st_aw

        # 4. Open incident takes highest priority -> recommends smort prod-heal status & redacts secrets across all formats!
        canary = "ghp_11223344556677889900aabbccddeeff1122"
        inc_dir = work / "verify" / "incidents"
        inc_dir.mkdir(parents=True, exist_ok=True)
        (inc_dir / f"INC-20261229-{canary}.md").write_text(
            f"---\nid: INC-20261229-aabbccdd\nstatus: open\nsummary: Prod 500 {canary}\n---\n",
            encoding="utf-8",
        )
        _run(["git", "checkout", "-b", f"feat/{canary}"], work, check=True)
        for fmt_flag in ("--json", "--compact", ""):
            cmd = ["scripts/verify/smort", "status", "--offline"] + ([fmt_flag] if fmt_flag else [])
            r_inc = _run(cmd, work)
            assert r_inc.returncode == 0, r_inc.stderr
            assert canary not in r_inc.stdout, f"Canary leaked in status {fmt_flag}:\n{r_inc.stdout}"
            assert "[redacted]" in r_inc.stdout, (fmt_flag, r_inc.stdout)
            if fmt_flag == "--json":
                st_inc = json.loads(r_inc.stdout)
                assert st_inc["healing"]["open_incidents_count"] == 1
                assert any("[redacted]" in p for p in st_inc["healing"]["open_incidents"]), st_inc["healing"]
                assert "smort prod-heal status" in st_inc["next_cmd"], st_inc
        _run(["git", "checkout", "main"], work, check=True)

        # Usage errors
        assert _run(["scripts/verify/smort", "status", "--bogus"], work).returncode == 2
        assert _run(["scripts/verify/smort", "status", "--base", "nonexistent_ref_xyz"], work).returncode == 2


def test_impact_cli_with_without_db_and_redaction() -> None:
    """Verify smort impact works with and without SQLite DB, resolves --files and git diffs, and redacts secrets."""
    with tempfile.TemporaryDirectory() as td:
        work = Path(td) / "repo"
        work.mkdir()
        _setup_temp_repo(work)
        pm_p = work / "PROJECT-MAP.md"
        pm_p.write_text(
            pm_p.read_text(encoding="utf-8").replace("<!-- PROJECT-MAP:ROOTS: src -->", "<!-- PROJECT-MAP:ROOTS: src, tests -->"),
            encoding="utf-8",
        )
        (work / "docs" / "decisions").mkdir(parents=True, exist_ok=True)
        (work / "docs" / "decisions" / "D-001-jwt.md").write_text(
            "# D-001: JWT contract\n\nStatus: accepted\n\nGoverns S1.C1 and `src/auth/core.py`.\n",
            encoding="utf-8",
        )
        _run(["git", "add", "-A"], work, check=True)
        _run(["git", "commit", "-m", "chore: add ADR D-001"], work, check=True)

        canary = "ghp_fedcba9876543210fedcba9876543210abcd"
        inc_dir = work / "verify" / "incidents"
        inc_dir.mkdir(parents=True, exist_ok=True)
        (inc_dir / "INC-20261229-impact01.md").write_text(
            "---\n"
            "id: INC-20261229-impact01\n"
            "severity: high\n"
            "status: open\n"
            "files: [src/auth/core.py]\n"
            f"summary: Auth regression token={canary}\n"
            "---\n",
            encoding="utf-8",
        )

        # 1. --no-rebuild without SQLite DB works cleanly and never creates DB
        r_nodb = _run(["scripts/verify/smort", "impact", "--no-rebuild", "--files", "src/auth/core.py", "--json"], work)
        assert r_nodb.returncode == 0, r_nodb.stderr
        assert not (work / "verify" / "logs" / "code-index.db").exists(), "--no-rebuild must not create DB!"
        j_nodb = json.loads(r_nodb.stdout)
        assert j_nodb["db_available"] is False and j_nodb["changed_files"] == ["src/auth/core.py"]
        assert "src/auth/core.py" in j_nodb["sensitive_hits"]
        assert j_nodb["risk_level"] in ("A1-SENSITIVE", "HIGH", "CRITICAL"), j_nodb
        assert canary not in r_nodb.stdout and "[redacted]" in r_nodb.stdout

        # 2. Full impact with SQLite DB (auto-builds when --no-rebuild omitted)
        r_db = _run(["scripts/verify/smort", "impact", "--files", "src/auth/core.py", "--json"], work)
        assert r_db.returncode == 0, r_db.stderr
        j_db = json.loads(r_db.stdout)
        for req_k in (
            "changed_files", "risk_level", "risk_reasons", "constituents",
            "direct_importers", "transitive_importers", "covering_tests",
            "adrs", "tasks", "findings", "lessons", "incidents",
            "articulation_hits", "sensitive_hits",
        ):
            assert req_k in j_db, (req_k, j_db)
        assert j_db["db_available"] is True
        assert "S1.C1" in j_db["constituents"], j_db
        assert "src/api/routes.py" in j_db["direct_importers"], j_db
        assert any("test_auth.py" in str(t) for t in j_db["covering_tests"]), j_db
        assert len(j_db["incidents"]) >= 1
        assert canary not in r_db.stdout and "[redacted]" in r_db.stdout

        # 3. Compact & human-readable output + automatic working-tree diff detection (no --files)
        (work / "src" / "auth" / "core.py").write_text(
            (work / "src" / "auth" / "core.py").read_text(encoding="utf-8") + "\n# working tree change\n",
            encoding="utf-8",
        )
        r_cmp = _run(["scripts/verify/smort", "impact", "--no-rebuild", "--compact"], work)
        assert r_cmp.returncode == 0, r_cmp.stderr
        assert "@impact risk=" in r_cmp.stdout and "src/auth/core.py" in r_cmp.stdout, r_cmp.stdout
        assert canary not in r_cmp.stdout

        r_txt = _run(["scripts/verify/smort", "impact", "--no-rebuild"], work)
        assert r_txt.returncode == 0 and "smort impact" in r_txt.stdout and "src/auth/core.py" in r_txt.stdout, r_txt.stdout
        assert canary not in r_txt.stdout

        # 4. Usage errors
        assert _run(["scripts/verify/smort", "impact", "--unknown-flag"], work).returncode == 2
        assert _run(["scripts/verify/smort", "impact", "--base", "no_such_ref_999"], work).returncode == 2


def test_install_hooks_multi_harness_and_write_mcp() -> None:
    """Verify install-hooks --agents --target (all|claude|cursor|gemini|codex|vscode) & --write-mcp merge/schema/safety guards."""
    with tempfile.TemporaryDirectory() as td:
        work = Path(td) / "repo"
        work.mkdir()
        _setup_temp_repo(work)

        # 1. Per-target stdout output checks (zero PreToolUse, mentions smort status & smort impact)
        for tgt, expect_tok in (
            ("all", '"mcpServers"'),
            ("claude", "CLAUDE.md"),
            ("cursor", ".cursor/mcp.json"),
            ("gemini", ".gemini/settings.json"),
            ("codex", "[mcp_servers.smort]"),
            ("vscode", '"servers"'),
        ):
            r_t = _run(["scripts/verify/install-hooks", "--agents", "--target", tgt], work)
            assert r_t.returncode == 0, (tgt, r_t.stderr)
            assert expect_tok in r_t.stdout, (tgt, expect_tok, r_t.stdout)
            assert "smort status" in r_t.stdout and "smort impact" in r_t.stdout, (tgt, r_t.stdout)
            assert "PreToolUse" not in r_t.stdout, (tgt, r_t.stdout)

        # 2. --write-mcp .mcp.json fresh write + safe merge preserving existing user MCP servers & top-level keys
        r_m1 = _run(["scripts/verify/install-hooks", "--agents", "--write-mcp", ".mcp.json"], work)
        assert r_m1.returncode == 0, r_m1.stderr
        mcp_p = work / ".mcp.json"
        d1 = json.loads(mcp_p.read_text(encoding="utf-8"))
        assert d1 == {"mcpServers": {"smort": {"command": "scripts/verify/smort", "args": ["mcp"]}}}, d1

        mcp_p.write_text(
            json.dumps({
                "extraMeta": {"keep": True},
                "mcpServers": {"github": {"command": "npx", "args": ["-y", "gh-mcp"]}},
            }, indent=2) + "\n",
            encoding="utf-8",
        )
        r_m2 = _run(["scripts/verify/install-hooks", "--agents", "--target", "claude", "--write-mcp", ".mcp.json"], work)
        assert r_m2.returncode == 0, r_m2.stderr
        d2 = json.loads(mcp_p.read_text(encoding="utf-8"))
        assert d2["extraMeta"] == {"keep": True}, d2
        assert d2["mcpServers"]["github"] == {"command": "npx", "args": ["-y", "gh-mcp"]}, d2
        assert d2["mcpServers"]["smort"] == {"command": "scripts/verify/smort", "args": ["mcp"]}, d2

        # 3. --write-mcp .cursor/mcp.json uses mcpServers & creates parent dir atomically
        r_cur = _run(["scripts/verify/install-hooks", "--agents", "--target", "cursor", "--write-mcp", ".cursor/mcp.json"], work)
        assert r_cur.returncode == 0, r_cur.stderr
        d_cur = json.loads((work / ".cursor" / "mcp.json").read_text(encoding="utf-8"))
        assert d_cur["mcpServers"]["smort"] == {"command": "scripts/verify/smort", "args": ["mcp"]}, d_cur

        # 4. --write-mcp .vscode/mcp.json automatically uses "servers" root key (even with default --target all!) & preserves existing servers
        vs_p = work / ".vscode" / "mcp.json"
        vs_p.parent.mkdir(parents=True, exist_ok=True)
        vs_p.write_text(json.dumps({"servers": {"localTool": {"command": "node", "args": ["srv.js"]}}}, indent=2) + "\n", encoding="utf-8")
        r_vs = _run(["scripts/verify/install-hooks", "--agents", "--write-mcp", ".vscode/mcp.json"], work)
        assert r_vs.returncode == 0, r_vs.stderr
        d_vs = json.loads(vs_p.read_text(encoding="utf-8"))
        assert "servers" in d_vs and "mcpServers" not in d_vs, d_vs
        assert d_vs["servers"]["localTool"] == {"command": "node", "args": ["srv.js"]}, d_vs
        assert d_vs["servers"]["smort"] == {"command": "scripts/verify/smort", "args": ["mcp"]}, d_vs

        # 5. Corrupt JSON & non-object JSON refusal (never overwrites!)
        for bad_body in ("{corrupt json", "[1, 2, 3]", '{"mcpServers": "not-an-object"}'):
            mcp_p.write_text(bad_body, encoding="utf-8")
            r_bad = _run(["scripts/verify/install-hooks", "--agents", "--write-mcp", ".mcp.json"], work)
            assert r_bad.returncode == 2, (bad_body, r_bad.returncode, r_bad.stdout, r_bad.stderr)
            assert mcp_p.read_text(encoding="utf-8") == bad_body, "Corrupt JSON was overwritten!"

        # 6. Path-escape, secret path, and symlink refusals for --write-mcp and --write-agents
        for bad_path in ("../escape.json", "/tmp/smort_escape_mcp.json", ".env", ".git/mcp.json"):
            r_esc = _run(["scripts/verify/install-hooks", "--agents", "--write-mcp", bad_path], work)
            assert r_esc.returncode == 2, (bad_path, r_esc.returncode, r_esc.stderr)

        agents_orig = (work / "AGENTS.md").read_text(encoding="utf-8")
        sym_mcp = work / "sym-mcp.json"
        sym_mcp.symlink_to(work / "AGENTS.md")
        r_sym1 = _run(["scripts/verify/install-hooks", "--agents", "--write-mcp", "sym-mcp.json"], work)
        assert r_sym1.returncode == 2, r_sym1.stderr
        assert (work / "AGENTS.md").read_text(encoding="utf-8") == agents_orig
        sym_mcp.unlink()

        sym_dir = work / "symdir"
        sym_dir.symlink_to(work / "docs")
        r_sym2 = _run(["scripts/verify/install-hooks", "--agents", "--write-mcp", "symdir/mcp.json"], work)
        assert r_sym2.returncode == 2, r_sym2.stderr
        assert not (work / "docs" / "mcp.json").exists()
        sym_dir.unlink()

        sym_ag = work / "CLAUDE_SYM.md"
        sym_ag.symlink_to(work / "AGENTS.md")
        r_sym3 = _run(["scripts/verify/install-hooks", "--agents", "--write-agents", "CLAUDE_SYM.md"], work)
        assert r_sym3.returncode == 2, r_sym3.stderr
        assert (work / "AGENTS.md").read_text(encoding="utf-8") == agents_orig
        sym_ag.unlink()


def main() -> int:
    tests = [
        ("1. Static invariants (dont_write_bytecode, AST stdlib-only, lazy graph/viz, no bad patterns)", test_static_invariants),
        ("2. In-process CLI verb dispatch, SMORT_SUBPROCESS=1 parity & lazy import isolation", test_inproc_cli_dispatch_and_lazy_imports),
        ("3. Warm stdio JSON-RPC MCP server (<=8 tools, <5 KB schema, redaction, framing)", test_warm_mcp_stdio_and_framing),
        ("4. Persistent WarmDbHandle connection reuse, DB-change reload & in-proc smort_resume git refresh", test_warm_db_handle_reuse_reload_and_inproc_resume),
        ("5. Read-only PLAYBOOK §4.4 smort bench (no-DB check, alternating A/B, accelerators & smort-accel probe)", test_bench_cli),
        ("6. MCP JSON-RPC error codes, UTF-8 framing, DoS guards, C++ :: headings & in-proc state restoration", test_mcp_protocol_errors_dos_and_inproc_state),
        ("7. 5-tab smort dashboard (Self-Healing CI & Prod, upgraded graph controls, redaction & XSS)", test_dashboard_5tab_healing_and_graph_controls),
        ("8. smort accel CLI (status, dry-run build, safe-path rejection, atomic execute & bench-scan)", test_accel_cli_status_build_and_safety),
        ("9. smort mcp smort_explain open incident dossiers & <=8 tools / <5000B schema budget", test_mcp_explain_surfaces_open_incidents_and_schema_budget),
        ("10. smort status CLI cockpit (clean/active/parked/dev_ahead/worktrees/open INC next_cmd/redaction/lazy)", test_status_cli_fleet_cockpit_and_redaction),
        ("11. smort impact CLI blast radius (no-DB, SQLite DB, working-tree diff, redaction & usage errors)", test_impact_cli_with_without_db_and_redaction),
        ("12. install-hooks multi-harness --agents --target & --write-mcp merge/schema/corrupt/symlink guards", test_install_hooks_multi_harness_and_write_mcp),
    ]
    passed, failed = 0, 0
    for name, fn in tests:
        t0 = time.perf_counter()
        try:
            fn()
            dt = (time.perf_counter() - t0) * 1000.0
            print(f"[PASS] {name} ({dt:.1f} ms)")
            passed += 1
        except Exception as exc:
            import traceback
            print(f"[FAIL] {name}: {exc}")
            traceback.print_exc()
            failed += 1
    print(f"\nSummary: {passed}/{len(tests)} tests passed, {failed} failed.")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
