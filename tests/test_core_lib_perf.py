#!/usr/bin/env python3
"""Focused tests for _smort_lib.py lazy re-exports, Git memoization, repo snapshot & ephemeral pycache."""
from __future__ import annotations

import ast
import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

sys.dont_write_bytecode = True

REPO_ROOT = Path(__file__).resolve().parent.parent
VERIFY_DIR = REPO_ROOT / "src" / "files" / "scripts" / "verify"
SMORT_LIB_PATH = VERIFY_DIR / "_smort_lib.py"

DEPS_SYMBOLS = (
    "_is_dep_manifest",
    "_parse_pep508_name",
    "_strip_jsonc",
    "_strip_toml_comment",
    "_scan_toml_array_strings",
    "_bracket_delta_outside_strings",
    "_parse_pyproject_fallback",
    "_parse_cargo_fallback",
    "_extract_manifest_deps",
    "detect_new_runtime_deps",
)

TRUTH_SYMBOLS = (
    "_derived_rollup_status",
    "compute_dynamic_progress",
    "check_contract_invalidation",
    "check_flaky_quarantine",
    "_classify_spdx_token",
    "detect_spdx_license",
    "_list_all_verify_notes",
    "_split_map_paths",
    "_collect_open_findings_summary",
    "_collect_audit_domain_gaps",
    "compute_constituent_freshness",
    "git_ls_tree_has",
    "build_codebase_appendix",
    "render_codebase_appendix_md",
)


def _py(code: str, cwd: Path | None = None, env: dict[str, str] | None = None) -> subprocess.CompletedProcess:
    full_env = dict(os.environ)
    if env:
        full_env.update(env)
    return subprocess.run(
        [sys.executable, "-B", "-c", code],
        cwd=str(cwd or REPO_ROOT),
        env=full_env,
        capture_output=True,
        text=True,
    )


def _git(args: list[str], cwd: Path) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["git", *args],
        cwd=str(cwd),
        capture_output=True,
        text=True,
        check=True,
    )


def _init_repo(path: Path) -> None:
    _git(["init", "-b", "main"], path)
    _git(["config", "user.name", "Test Bot"], path)
    _git(["config", "user.email", "test@example.com"], path)
    (path / "README.md").write_text("# Demo Repo\n", encoding="utf-8")
    (path / "PROGRAM.md").write_text(
        "| Setting | Value |\n| --- | --- |\n"
        "| Maturity target | production |\n"
        "| A0 flow | auto-merge-main |\n",
        encoding="utf-8",
    )
    (path / "tasks").mkdir(parents=True, exist_ok=True)
    (path / "tasks" / "T-001-demo.md").write_text(
        "---\n"
        "id: T-001\n"
        "status: in-progress\n"
        "approval: A0\n"
        "lane: builder\n"
        "---\n\n"
        "# T-001 Demo\n\n"
        "## Acceptance checks\n"
        "| ID | Criterion | Check | Expected | Type |\n"
        "| --- | --- | --- | --- | --- |\n"
        "| AC-1 | echo ok | `true` | exit 0 | auto |\n",
        encoding="utf-8",
    )
    (path / "verify").mkdir(parents=True, exist_ok=True)
    (path / "verify" / "flaky.json").write_text('{"entries": []}\n', encoding="utf-8")
    _git(["add", "-A"], path)
    _git(["commit", "-m", "chore: initial commit"], path)


def test_lazy_import_isolation_and_circular_fix() -> None:
    # 1. Importing _smort_lib in a fresh process must NOT load _smort_deps or _smort_truth
    r = _py(
        f"import sys, json; sys.path.insert(0, {str(VERIFY_DIR)!r}); "
        "import _smort_lib as S; "
        "print(json.dumps({"
        "'deps_loaded': '_smort_deps' in sys.modules, "
        "'truth_loaded': '_smort_truth' in sys.modules, "
        "'dir_has_deps': 'detect_new_runtime_deps' in dir(S), "
        "'dir_has_truth': 'compute_dynamic_progress' in dir(S), "
        "'missing_attr': hasattr(S, 'definitely_missing_attr_xyz')"
        "}))"
    )
    assert r.returncode == 0, f"fresh import failed:\n{r.stderr}"
    info = json.loads(r.stdout)
    assert info["deps_loaded"] is False, f"_smort_deps eagerly loaded: {info}"
    assert info["truth_loaded"] is False, f"_smort_truth eagerly loaded: {info}"
    assert info["dir_has_deps"] is True, info
    assert info["dir_has_truth"] is True, info
    assert info["missing_attr"] is False, info

    # 2. Accessing one _smort_deps symbol loads ONLY _smort_deps (not _smort_truth)
    r_deps = _py(
        f"import sys, json; sys.path.insert(0, {str(VERIFY_DIR)!r}); "
        "import _smort_lib as S; "
        "fn = S._is_dep_manifest; "
        "assert fn('package.json') is True; "
        "print(json.dumps({'deps': '_smort_deps' in sys.modules, 'truth': '_smort_truth' in sys.modules}))"
    )
    assert r_deps.returncode == 0, r_deps.stderr
    d_info = json.loads(r_deps.stdout)
    assert d_info == {"deps": True, "truth": False}, d_info

    # 3. Accessing one _smort_truth symbol loads ONLY _smort_truth (not _smort_deps)
    r_truth = _py(
        f"import sys, json; sys.path.insert(0, {str(VERIFY_DIR)!r}); "
        "import _smort_lib as S; "
        "fn = S._derived_rollup_status; "
        "assert fn(1, 1, 1, 0) == 'verified'; "
        "print(json.dumps({'deps': '_smort_deps' in sys.modules, 'truth': '_smort_truth' in sys.modules}))"
    )
    assert r_truth.returncode == 0, r_truth.stderr
    t_info = json.loads(r_truth.stdout)
    assert t_info == {"deps": False, "truth": True}, t_info

    # 4. Direct import of _smort_deps and _smort_truth without importing _smort_lib first (no circular ImportError!)
    for mod_name in ("_smort_deps", "_smort_truth"):
        rc = _py(f"import sys; sys.path.insert(0, {str(VERIFY_DIR)!r}); import {mod_name}; print({mod_name}.__name__)")
        assert rc.returncode == 0 and rc.stdout.strip() == mod_name, f"Direct import {mod_name} failed:\n{rc.stderr}"


def test_all_reexported_symbols_getattr_and_from_import() -> None:
    all_syms = DEPS_SYMBOLS + TRUTH_SYMBOLS
    # Verify via getattr(S, sym) and caching into S.__dict__
    code_getattr = (
        f"import sys\n"
        f"sys.path.insert(0, {str(VERIFY_DIR)!r})\n"
        "import _smort_lib as S\n"
        f"syms = {list(all_syms)!r}\n"
        "for sym in syms:\n"
        "    val = getattr(S, sym)\n"
        "    assert callable(val), f'{sym} not callable'\n"
        "    assert sym in S.__dict__, f'{sym} not cached in globals()'\n"
        "    assert getattr(S, sym) is val\n"
        "print(len(syms))\n"
    )
    r1 = _py(code_getattr)
    assert r1.returncode == 0 and r1.stdout.strip() == str(len(all_syms)), f"getattr test failed:\n{r1.stderr}"

    # Verify via `from _smort_lib import ...` for every symbol in a fresh process
    joined = ", ".join(all_syms)
    code_from = (
        f"import sys; sys.path.insert(0, {str(VERIFY_DIR)!r}); "
        f"from _smort_lib import {joined}; "
        f"print({len(all_syms)})"
    )
    r2 = _py(code_from)
    assert r2.returncode == 0 and r2.stdout.strip() == str(len(all_syms)), f"from-import test failed:\n{r2.stderr}"


def test_internal_callers_and_cli_flags() -> None:
    with tempfile.TemporaryDirectory() as td:
        repo = Path(td)
        _init_repo(repo)
        # Create a feature branch with a new runtime dep so resolve_gate_policy exercises detect_new_runtime_deps
        _git(["checkout", "-b", "smort/T-001"], repo)
        (repo / "requirements.txt").write_text("requests==2.32.0\n", encoding="utf-8")
        (repo / "app.py").write_text("def hello():\n    return 1\n", encoding="utf-8")
        _git(["add", "-A"], repo)
        _git(["commit", "-m", "feat(T-001): add app and reqs"], repo)

        # Fresh process 1: call resolve_gate_policy WITHOUT touching S.detect_new_runtime_deps first
        r_int = _py(
            f"import sys, json; sys.path.insert(0, {str(VERIFY_DIR)!r}); "
            "import _smort_lib as S; "
            "assert '_smort_deps' not in sys.modules; "
            "pol = S.resolve_gate_policy({'approval': 'A0'}, base_ref='main', head_ref='HEAD'); "
            "assert 'requirements.txt:requests' in pol['new_runtime_deps'], pol; "
            "assert pol['effective_approval'] == 'A1', pol; "
            "sha = S.rev_sha('HEAD'); "
            "code_hash = S.compute_code_tree_hash(sha); "
            "S.write_verify_note(sha, {"
            "'task': 'T-001', 'source_sha': sha, 'verified_code_hash': code_hash, "
            "'approval': 'A1', 'verifier': 'verifier-1', 'mode': 'different-model', "
            "'status': 'verified', 'policy_tier': 'T2', 'coverage_rate': 1.0, "
            "'ac_results': [{'id': 'AC-1', 'passed': True}], "
            "'red_green': {'verified_cmd': True}"
            "}); "
            "print(sha)",
            cwd=repo,
        )
        assert r_int.returncode == 0 and len(r_int.stdout.strip()) == 40, f"resolve_gate_policy failed:\n{r_int.stdout}\n{r_int.stderr}"
        head_sha = r_int.stdout.strip()

        # Fresh process 2: call verify_attestation(enforce_policy=True) directly WITHOUT touching _smort_deps first
        r_va = _py(
            f"import sys; sys.path.insert(0, {str(VERIFY_DIR)!r}); "
            "import _smort_lib as S; "
            "assert '_smort_deps' not in sys.modules and '_smort_truth' not in sys.modules; "
            f"ok, err, note = S.verify_attestation({head_sha!r}, 'T-001', base_ref='main', enforce_policy=True); "
            "assert ok, f'verify_attestation failed: {err}'; "
            "print('OK')",
            cwd=repo,
        )
        assert r_va.returncode == 0 and r_va.stdout.strip() == "OK", f"verify_attestation failed:\n{r_va.stdout}\n{r_va.stderr}"

        # Fresh CLI subprocesses for --progress, --appendix, --check-flaky, --gate-policy
        for flag, extra in (
            ("--progress", ["--offline"]),
            ("--appendix", ["--offline"]),
            ("--check-flaky", ["--base", "main"]),
            ("--gate-policy", ["T-001", "--base", "main"]),
        ):
            cli = subprocess.run(
                [sys.executable, "-B", str(SMORT_LIB_PATH), flag, *extra],
                cwd=str(repo),
                capture_output=True,
                text=True,
            )
            assert cli.returncode == 0, f"CLI {flag} failed (rc={cli.returncode}):\n{cli.stdout}\n{cli.stderr}"
            parsed = json.loads(cli.stdout)
            assert isinstance(parsed, dict), f"CLI {flag} did not emit JSON object"
            if flag == "--check-flaky":
                assert parsed["ok"] is True, parsed
            elif flag == "--gate-policy":
                assert "requirements.txt:requests" in parsed["new_runtime_deps"], parsed


def test_git_memoization_invalidation_and_mutation_safety() -> None:
    if str(VERIFY_DIR) not in sys.path:
        sys.path.insert(0, str(VERIFY_DIR))
    import _smort_lib as S

    with tempfile.TemporaryDirectory() as td:
        repo = Path(td)
        _init_repo(repo)
        orig_cwd = os.getcwd()
        os.chdir(repo)
        try:
            S.invalidate_git_cache()
            assert len(S._GIT_MEMO) == 0

            calls: list[list[str]] = []
            real_run = subprocess.run

            def counting_run(*args, **kwargs):
                cmd = args[0] if args else kwargs.get("args", [])
                calls.append(list(cmd) if isinstance(cmd, (list, tuple)) else [str(cmd)])
                return real_run(*args, **kwargs)

            subprocess.run = counting_run
            try:
                # 1. Repeated rev_sha -> 1 subprocess
                calls.clear()
                s1 = S.rev_sha("HEAD")
                s2 = S.rev_sha("HEAD")
                s3 = S.rev_sha("HEAD")
                assert len(s1) == 40 and s1 == s2 == s3
                assert len(calls) == 1, f"Expected 1 rev_sha subprocess, got {len(calls)}: {calls}"

                # 2. ref_exists on same ref hits rev_sha cache -> 0 extra subprocesses, repeated -> 0
                calls.clear()
                assert S.ref_exists("HEAD") is True
                assert S.ref_exists("HEAD") is True
                assert len(calls) == 0, f"Expected 0 extra subprocesses for cached ref, got {len(calls)}: {calls}"

                # 3. ref_exists on fresh ref -> 1 subprocess total across repeated calls
                calls.clear()
                assert S.ref_exists("main") is True
                assert S.ref_exists("main") is True
                assert S.ref_exists("main") is True
                assert len(calls) == 1, f"Expected 1 ref_exists subprocess, got {len(calls)}: {calls}"

                # 4. git_show_text -> 1 subprocess across repeated calls
                calls.clear()
                t1 = S.git_show_text("HEAD", "README.md")
                t2 = S.git_show_text("HEAD", "README.md")
                t3 = S.git_show_text("HEAD", "README.md")
                assert "Demo Repo" in t1 and t1 == t2 == t3
                assert len(calls) == 1, f"Expected 1 git_show_text subprocess, got {len(calls)}: {calls}"

                # 5. _known_branch_refs -> 1 subprocess + mutating returned set does NOT corrupt cache
                calls.clear()
                r1 = S._known_branch_refs()
                assert "main" in r1
                r1.add("corrupted/fake-branch")
                r1.discard("main")
                r2 = S._known_branch_refs()
                assert "main" in r2 and "corrupted/fake-branch" not in r2, f"Cache corrupted: {r2}"
                assert len(calls) == 1, f"Expected 1 _known_branch_refs subprocess, got {len(calls)}: {calls}"

                # 6. current_branch -> 1 subprocess across repeated calls
                calls.clear()
                b1 = S.current_branch()
                b2 = S.current_branch()
                assert b1 == "main" == b2
                assert len(calls) == 1, f"Expected 1 current_branch subprocess, got {len(calls)}: {calls}"

                # 7. SMORT_NO_GIT_CACHE=1 bypasses memoization completely
                calls.clear()
                os.environ["SMORT_NO_GIT_CACHE"] = "1"
                try:
                    assert S.rev_sha("HEAD") == s1
                    assert S.rev_sha("HEAD") == s1
                    assert len(calls) == 2, f"Expected 2 subprocesses with SMORT_NO_GIT_CACHE=1, got {len(calls)}"
                finally:
                    os.environ.pop("SMORT_NO_GIT_CACHE", None)
            finally:
                subprocess.run = real_run

            # 8. invalidate_git_cache() clears _GIT_MEMO and sees a new commit immediately
            assert len(S._GIT_MEMO) > 0
            (repo / "README.md").write_text("# Demo Repo v2\n", encoding="utf-8")
            _git(["add", "README.md"], repo)
            _git(["commit", "-m", "feat: second commit"], repo)
            S.invalidate_git_cache()
            assert len(S._GIT_MEMO) == 0
            new_sha = S.rev_sha("HEAD")
            assert new_sha != s1 and len(new_sha) == 40
            assert "v2" in S.git_show_text("HEAD", "README.md")

            # 9. External git mutation without manual invalidate_git_cache() also stays coherent
            (repo / "README.md").write_text("# Demo Repo v3\n", encoding="utf-8")
            _git(["add", "README.md"], repo)
            _git(["commit", "-m", "feat: third commit"], repo)
            third_sha = S.rev_sha("HEAD")
            assert third_sha != new_sha and len(third_sha) == 40
            assert "v3" in S.git_show_text("HEAD", "README.md")

            # 10. write_verify_note clears _GIT_MEMO explicitly
            assert len(S._GIT_MEMO) > 0
            S.write_verify_note(third_sha, {"task": "T-001", "source_sha": third_sha})
            assert len(S._GIT_MEMO) == 0
        finally:
            os.chdir(orig_cwd)
            S.invalidate_git_cache()


def test_git_repo_snapshot() -> None:
    if str(VERIFY_DIR) not in sys.path:
        sys.path.insert(0, str(VERIFY_DIR))
    import _smort_lib as S

    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        non_git = root / "non_git"
        non_git.mkdir()
        unborn = root / "unborn"
        unborn.mkdir()
        repo = root / "repo"
        repo.mkdir()

        orig_cwd = os.getcwd()
        try:
            # 1. Non-git directory
            os.chdir(non_git)
            S.invalidate_git_cache()
            snap_ng = S.git_repo_snapshot()
            assert snap_ng["ok"] is False and snap_ng["head_sha"] == "" and snap_ng["branch"] == "" and snap_ng["dirty_files"] == []

            # 2. Unborn repo (0 commits)
            _git(["init", "-b", "main"], unborn)
            os.chdir(unborn)
            S.invalidate_git_cache()
            snap_ub = S.git_repo_snapshot(populate_cache=False)
            assert snap_ub["ok"] is True
            assert snap_ub["head_sha"] == "" == S.rev_sha("HEAD")
            assert snap_ub["branch"] == "main" == S.current_branch()
            assert snap_ub["dirty_files"] == [] and S.is_dirty_tree() == []

            # 3. Clean repo + verify 1 subprocess and cache seeding
            _init_repo(repo)
            os.chdir(repo)
            S.invalidate_git_cache()
            calls: list[list[str]] = []
            real_run = subprocess.run

            def counting_run(*args, **kwargs):
                cmd = args[0] if args else kwargs.get("args", [])
                calls.append(list(cmd) if isinstance(cmd, (list, tuple)) else [str(cmd)])
                return real_run(*args, **kwargs)

            subprocess.run = counting_run
            try:
                snap = S.git_repo_snapshot()
                assert len(calls) == 1, f"git_repo_snapshot must use 1 subprocess, used {len(calls)}"
                # Subsequent current_branch / rev_sha('HEAD') / ref_exists('HEAD') must use 0 extra subprocesses!
                br = S.current_branch()
                hd = S.rev_sha("HEAD")
                ex = S.ref_exists("HEAD")
                assert len(calls) == 1, f"Expected 0 extra subprocesses after snapshot cache seed, got {len(calls)}"
            finally:
                subprocess.run = real_run

            assert snap["ok"] is True
            assert snap["branch"] == br == "main"
            assert snap["head_sha"] == hd and len(hd) == 40
            assert ex is True
            assert snap["detached"] is False
            assert snap["dirty"] is False and snap["dirty_files"] == []
            assert S.is_dirty_tree() == []

            # 4. Dirty repo (modified, staged, renamed, untracked with space)
            (repo / "README.md").write_text("# Edited\n", encoding="utf-8")
            (repo / "staged.txt").write_text("staged\n", encoding="utf-8")
            _git(["add", "staged.txt"], repo)
            (repo / "spaced file.txt").write_text("hello\n", encoding="utf-8")
            snap_dirty = S.git_repo_snapshot()
            dirty_v1 = S.is_dirty_tree()
            assert snap_dirty["dirty"] is True
            assert len(snap_dirty["dirty_files"]) == len(dirty_v1) == 3, (snap_dirty["dirty_files"], dirty_v1)
            assert set(snap_dirty["dirty_files"]) == {"README.md", "staged.txt", "spaced file.txt"}, snap_dirty["dirty_files"]

            # 5. Detached HEAD
            _git(["add", "-A"], repo)
            _git(["commit", "-m", "chore: commit dirty"], repo)
            _git(["checkout", "--detach", "HEAD"], repo)
            S.invalidate_git_cache()
            snap_det = S.git_repo_snapshot(populate_cache=False)
            assert snap_det["detached"] is True
            assert snap_det["branch"] == "HEAD" == S.current_branch()
            assert snap_det["head_sha"] == S.rev_sha("HEAD")
            assert snap_det["dirty_files"] == [] and S.is_dirty_tree() == []
        finally:
            os.chdir(orig_cwd)
            S.invalidate_git_cache()


def test_configure_ephemeral_pycache() -> None:
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        outside = root / "outside"
        outside.mkdir()

        # 1. No-op without SMORT_PYCACHE=1
        repo_off = root / "repo_off"
        repo_off.mkdir()
        r_off = _py(
            f"import os, sys; from pathlib import Path; sys.path.insert(0, {str(VERIFY_DIR)!r}); "
            "os.environ.pop('SMORT_PYCACHE', None); "
            "import _smort_lib as S; "
            f"ok = S.configure_ephemeral_pycache(Path({str(repo_off)!r})); "
            "assert ok is False; "
            "assert sys.dont_write_bytecode is True; "
            "assert sys.pycache_prefix is None; "
            "print('OK')",
            env={"SMORT_PYCACHE": "0"},
        )
        assert r_off.returncode == 0 and r_off.stdout.strip() == "OK", r_off.stderr
        assert not (repo_off / "verify").exists()

        # 2. Enabled with SMORT_PYCACHE=1 redirects pycache to verify/logs/pycache and never writes scripts/verify/__pycache__
        repo_on = root / "repo_on"
        (repo_on / "scripts" / "verify").mkdir(parents=True)
        (repo_on / "scripts" / "verify" / "ephemeral_mod.py").write_text("VALUE = 42\n", encoding="utf-8")
        r_on = subprocess.run(
            [
                sys.executable, "-B", "-c",
                f"import sys; from pathlib import Path; sys.path.insert(0, {str(VERIFY_DIR)!r}); "
                "import _smort_lib as S; "
                f"repo = Path({str(repo_on)!r}); "
                "ok = S.configure_ephemeral_pycache(repo); "
                "assert ok is True; "
                "assert sys.dont_write_bytecode is False; "
                "expected = str((repo / 'verify' / 'logs' / 'pycache').resolve()); "
                "assert sys.pycache_prefix == expected, (sys.pycache_prefix, expected); "
                "sys.path.insert(0, str(repo / 'scripts' / 'verify')); "
                "import ephemeral_mod; "
                "assert ephemeral_mod.VALUE == 42; "
                "print('OK')",
            ],
            cwd=str(repo_on),
            env={**os.environ, "SMORT_PYCACHE": "1"},
            capture_output=True,
            text=True,
        )
        assert r_on.returncode == 0 and r_on.stdout.strip() == "OK", f"pycache enable failed:\n{r_on.stdout}\n{r_on.stderr}"
        assert (repo_on / "verify" / "logs" / "pycache").is_dir()
        pycs = list((repo_on / "verify" / "logs" / "pycache").rglob("*.pyc"))
        assert pycs, "Expected .pyc written under verify/logs/pycache"
        assert not (repo_on / "scripts" / "verify" / "__pycache__").exists(), "Must NEVER write into scripts/verify/__pycache__"
        assert not (VERIFY_DIR / "__pycache__").exists(), "Test must not pollute src/files/scripts/verify/__pycache__"

        # 3. Refuse symlinks on verify, verify/logs, and verify/logs/pycache (and non-dir regular file)
        cases = []
        # 3a: verify -> outside
        c1 = root / "sym_verify"
        c1.mkdir()
        (c1 / "verify").symlink_to(outside)
        cases.append(("sym_verify", c1))

        # 3b: verify/logs -> outside
        c2 = root / "sym_logs"
        (c2 / "verify").mkdir(parents=True)
        (c2 / "verify" / "logs").symlink_to(outside)
        cases.append(("sym_logs", c2))

        # 3c: verify/logs/pycache -> outside
        c3 = root / "sym_pycache"
        (c3 / "verify" / "logs").mkdir(parents=True)
        (c3 / "verify" / "logs" / "pycache").symlink_to(outside)
        cases.append(("sym_pycache", c3))

        # 3d: dangling symlink on verify/logs
        c4 = root / "sym_dangling"
        (c4 / "verify").mkdir(parents=True)
        (c4 / "verify" / "logs").symlink_to(root / "nonexistent_target")
        cases.append(("sym_dangling", c4))

        # 3e: regular file at verify/logs
        c5 = root / "file_logs"
        (c5 / "verify").mkdir(parents=True)
        (c5 / "verify" / "logs").write_text("not a dir\n", encoding="utf-8")
        cases.append(("file_logs", c5))

        for label, case_dir in cases:
            rc = _py(
                f"import sys; from pathlib import Path; sys.path.insert(0, {str(VERIFY_DIR)!r}); "
                "import _smort_lib as S; "
                f"ok = S.configure_ephemeral_pycache(Path({str(case_dir)!r})); "
                "assert ok is False, 'should refuse symlink/non-dir'; "
                "assert sys.dont_write_bytecode is True, 'must not flip dont_write_bytecode on refusal'; "
                "assert sys.pycache_prefix is None, 'must not set pycache_prefix on refusal'; "
                "print('REFUSED')",
                env={"SMORT_PYCACHE": "1"},
            )
            assert rc.returncode == 0 and rc.stdout.strip() == "REFUSED", f"Case {label} failed:\n{rc.stdout}\n{rc.stderr}"


def test_git_memo_nested_refs_tags_worktree_and_concurrency() -> None:
    import threading
    if str(VERIFY_DIR) not in sys.path:
        sys.path.insert(0, str(VERIFY_DIR))
    import _smort_lib as S

    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        repo = root / "repo"
        repo.mkdir()
        _init_repo(repo)
        _git(["checkout", "-b", "feat/sub"], repo)
        (repo / "sub.txt").write_text("sub1\n", encoding="utf-8")
        _git(["add", "-A"], repo)
        _git(["commit", "-m", "feat: sub"], repo)
        _git(["checkout", "main"], repo)
        (repo / "main.txt").write_text("m2\n", encoding="utf-8")
        _git(["add", "-A"], repo)
        _git(["commit", "-m", "feat: main2"], repo)

        orig_cwd = os.getcwd()
        os.chdir(repo)
        try:
            S.invalidate_git_cache()
            # 1. Nested branch ref update (refs/heads/feat/sub) auto-invalidates cache
            old_sub = S.rev_sha("feat/sub")
            head_sha = S.rev_sha("HEAD")
            assert old_sub != head_sha
            _git(["update-ref", "refs/heads/feat/sub", head_sha], repo)
            assert S.rev_sha("feat/sub") == head_sha, "Nested branch ref update served stale _GIT_MEMO!"

            # 2. Tag creation auto-invalidates cache
            assert S.ref_exists("v1.0.0") is False
            _git(["tag", "v1.0.0", "HEAD"], repo)
            assert S.ref_exists("v1.0.0") is True, "Tag creation served stale _GIT_MEMO!"

            # 3. Sibling git worktree commit auto-invalidates cache in main repo
            wt = root / "wt_feat"
            _git(["worktree", "add", str(wt), "feat/sub"], repo)
            try:
                before_wt = S.rev_sha("feat/sub")
                (wt / "sub.txt").write_text("sub2\n", encoding="utf-8")
                _git(["add", "-A"], wt)
                _git(["commit", "-m", "feat: wt commit"], wt)
                after_wt = S.rev_sha("feat/sub")
                assert after_wt != before_wt, "Worktree ref update served stale _GIT_MEMO!"
            finally:
                _git(["worktree", "remove", "--force", str(wt)], repo)

            # 4. In-flight TOCTOU race: git mutation during subprocess must NOT poison cache with stale SHA
            S.invalidate_git_cache()
            real_run = subprocess.run
            mutated = [False]
            def racing_run(*a, **kw):
                res = real_run(*a, **kw)
                cmd = a[0] if a else kw.get("args", [])
                if not mutated[0] and isinstance(cmd, (list, tuple)) and "rev-parse" in cmd:
                    mutated[0] = True
                    (repo / "race.txt").write_text("race\n", encoding="utf-8")
                    real_run(["git", "add", "race.txt"], cwd=str(repo), check=True)
                    real_run(["git", "commit", "-m", "race commit"], cwd=str(repo), check=True, capture_output=True)
                return res
            subprocess.run = racing_run
            try:
                stale_returned = S.rev_sha("HEAD")
            finally:
                subprocess.run = real_run
            fresh_sha = S.rev_sha("HEAD")
            assert fresh_sha != stale_returned and len(fresh_sha) == 40, "In-flight mutation poisoned _GIT_MEMO!"

            # 5. Concurrent multi-threaded reads stay safe and coherent
            errors: list[Exception] = []
            def worker():
                try:
                    for _ in range(25):
                        assert S.rev_sha("HEAD") == fresh_sha
                        assert S.current_branch() == "main"
                        assert "Demo Repo" in S.git_show_text("HEAD", "README.md")
                except Exception as exc:
                    errors.append(exc)
            threads = [threading.Thread(target=worker) for _ in range(6)]
            for th in threads:
                th.start()
            for th in threads:
                th.join()
            assert not errors, f"Concurrent _GIT_MEMO errors: {errors}"

            # 6. resolve_code_index_path(..., 'shared') uses 0 git subprocesses
            spawns: list[list[str]] = []
            def counting_run(*a, **kw):
                cmd = a[0] if a else kw.get("args", [])
                spawns.append(list(cmd))
                return real_run(*a, **kw)
            subprocess.run = counting_run
            try:
                p_shared = S.resolve_code_index_path("verify/code-index.json", "shared")
            finally:
                subprocess.run = real_run
            assert spawns == [], f"Expected 0 git spawns for shared code-index path, got {spawns}"
            assert p_shared.resolve() == (repo / "verify" / "code-index.json").resolve()
        finally:
            os.chdir(orig_cwd)
            S.invalidate_git_cache()


def test_security_redos_path_diff_and_attestation_hardening() -> None:
    if str(VERIFY_DIR) not in sys.path:
        sys.path.insert(0, str(VERIFY_DIR))
    import _smort_lib as S

    # 1. SECRET_ASSIGN_RE linear-time ReDoS regression guard
    t0 = time.perf_counter()
    assert S.SECRET_ASSIGN_RE.search("a-" * 4000 + "x") is None
    dt_sec = (time.perf_counter() - t0) * 1000.0
    assert dt_sec < 50.0, f"SECRET_ASSIGN_RE regressed to slow backtracking: {dt_sec:.1f} ms"
    assert S.high_entropy_secret_hit("x-api-key = 'AbCdEf987654!@%GhIjKl7890MnOp'") is True

    # 2. matches_glob polynomial-time NFA regression guard (previously hung exponentially at n=25)
    t0 = time.perf_counter()
    assert S.matches_glob("a" * 50 + "c", "*a" * 25 + "b") is False
    dt_glob = (time.perf_counter() - t0) * 1000.0
    assert dt_glob < 50.0, f"matches_glob regressed to exponential backtracking: {dt_glob:.1f} ms"
    assert S.matches_glob("src/a/b/foo.py", "src/**/foo.py") is True
    assert S.matches_glob("src/foo.py", "src/**/foo.py") is True
    assert S.matches_glob("src/a/b.py", "src/*.py") is False
    assert S.matches_glob("src/a.py", "src/?.py") is True

    # 3. Path normalization prevents //, /./, and internal .. bypasses while preserving dotfiles
    assert S.norm_rel_path("./.env") == ".env"
    assert S.is_immutable_verify("scripts//verify/gate") is True
    assert S.is_immutable_verify("scripts/./verify/gate") is True
    assert S.is_policy_or_immutable("verify/../AGENTS.md") is True
    assert S.is_code_attest_excluded("tasks/../src/app.py") is False
    assert "build.zig.zon" in S.DEP_MANIFEST_NAMES and "workspace.blood" in S.DEP_MANIFEST_NAMES

    # 4. scan_commit_history_secrets: deleting 0-byte .env must NOT false-positive; adding 0-byte .env MUST flag
    with tempfile.TemporaryDirectory() as td:
        repo = Path(td)
        _init_repo(repo)
        (repo / ".env").write_text("", encoding="utf-8")
        _git(["add", ".env"], repo)
        _git(["commit", "-m", "add empty env"], repo)
        base_with_env = _git(["rev-parse", "HEAD"], repo).stdout.strip()
        _git(["rm", ".env"], repo)
        _git(["commit", "-m", "remove empty env"], repo)
        orig_cwd = os.getcwd()
        os.chdir(repo)
        try:
            hits_del, err_del = S.scan_commit_history_secrets(base_with_env, "HEAD")
            assert not err_del and hits_del == [], f"False positive deleting empty .env: {hits_del}"
            hits_add, err_add = S.scan_commit_history_secrets("HEAD~2", base_with_env)
            assert not err_add and any(".env" in h for h in hits_add), f"Missed empty .env commit: {hits_add}"

            # 5. verify_attestation strict boolean checks & verify_attest_signature control-char guard
            ok_sig, err_sig = S.verify_attest_signature(b"{}", "sig", "bad\x00user", "alice ssh-ed25519 AAAA")
            assert ok_sig is False and "control" in err_sig

            _git(["checkout", "-b", "smort/T-001"], repo)
            (repo / "app.py").write_text("x = 1\n", encoding="utf-8")
            _git(["add", "-A"], repo)
            _git(["commit", "-m", "add app"], repo)
            head_sha = S.rev_sha("HEAD")
            chash = S.compute_code_tree_hash(head_sha)
            base_note = {
                "task": "T-001", "source_sha": head_sha, "verified_code_hash": chash,
                "approval": "A0", "verifier": "ver-1", "mode": "different-model",
                "status": "verified", "policy_tier": "T2", "coverage_rate": 1.0,
                "ac_results": [{"id": "AC-1", "passed": True}],
                "red_green": {"verified_cmd": True},
            }
            for label, bad_patch in (
                ("bool_coverage", {"coverage_rate": True}),
                ("str_ac_false", {"ac_results": [{"id": "AC-1", "passed": "false"}]}),
                ("str_rg_false", {"red_green": {"verified_cmd": "false"}}),
            ):
                S.write_verify_note(head_sha, {**base_note, **bad_patch})
                ok_a, err_a, _ = S.verify_attestation(head_sha, "T-001", base_ref="main", enforce_policy=True)
                assert ok_a is False, f"{label} unexpectedly passed verify_attestation: {err_a}"
        finally:
            os.chdir(orig_cwd)
            S.invalidate_git_cache()


def test_truth_freshness_spdx_flaky_and_contract_invalidation() -> None:
    if str(VERIFY_DIR) not in sys.path:
        sys.path.insert(0, str(VERIFY_DIR))
    import _smort_lib as S
    import _smort_truth as T

    # 1. SPDX license detection on real multiline headers & shorthand tokens
    with tempfile.TemporaryDirectory() as td:
        d = Path(td)
        (d / "LICENSE").write_text(
            "                                 Apache License\n"
            "                           Version 2.0, January 2004\n",
            encoding="utf-8",
        )
        assert T.detect_spdx_license(d) == ("Apache-2.0", "permissive")
        (d / "LICENSE").write_text(
            "                    GNU GENERAL PUBLIC LICENSE\n"
            "                       Version 3, 29 June 2007\n\n"
            "Section 13: ... version 3 of the GNU Affero General Public License ...\n",
            encoding="utf-8",
        )
        assert T.detect_spdx_license(d) == ("GPL-3.0", "copyleft")
        (d / "LICENSE").write_text(
            "                   GNU LESSER GENERAL PUBLIC LICENSE\n"
            "                       Version 3, 29 June 2007\n\n"
            "Copyright (C) 2007 FSF\n"
            "This version incorporates terms of version 3 of the GNU General Public License\n",
            encoding="utf-8",
        )
        assert T.detect_spdx_license(d) == ("LGPL-3.0", "weak-copyleft")
        (d / "LICENSE").write_text(
            "Copyright 2026 Acme Corp.\nRedistribution and use in source and binary forms...\n"
            "3. Neither the name of Acme Corp nor the names of its contributors may be used to endorse or promote.\n",
            encoding="utf-8",
        )
        assert T.detect_spdx_license(d) == ("BSD-3-Clause", "permissive")
        (d / "LICENSE").unlink()
        (d / "pyproject.toml").write_text("[project]\nlicense = { text = 'MIT' }\n", encoding="utf-8")
        assert T.detect_spdx_license(d) == ("MIT", "permissive")
        assert T._classify_spdx_token("GPLv3") == ("GPL-3.0", "copyleft")
        assert T._classify_spdx_token("LGPLv2.1") == ("LGPL-2.1", "weak-copyleft")

    # 2. Flaky quarantine parent-dir symlink, invalid base_ref, and empty base file fail closed
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        outside = root / "outside"
        outside.mkdir()
        (outside / "flaky.json").write_text('{"entries": []}', encoding="utf-8")
        ws = root / "ws"
        ws.mkdir()
        os.symlink(outside, ws / "verify")
        orig_cwd = os.getcwd()
        os.chdir(ws)
        try:
            _, ferrs = T.check_flaky_quarantine("verify/flaky.json")
            assert any("symlink" in e for e in ferrs), ferrs
        finally:
            os.chdir(orig_cwd)

        repo = root / "repo"
        repo.mkdir()
        _init_repo(repo)
        (repo / "verify" / "flaky.json").write_text("", encoding="utf-8")
        _git(["add", "verify/flaky.json"], repo)
        _git(["commit", "-m", "empty flaky"], repo)
        os.chdir(repo)
        try:
            S.invalidate_git_cache()
            _, bad_ref_errs = T.check_flaky_quarantine("verify/flaky.json", base_ref="nonexistent-ref-xyz")
            assert any("invalid base ref" in e for e in bad_ref_errs), bad_ref_errs
            _, empty_errs = T.check_flaky_quarantine("verify/flaky.json", base_ref="main")
            assert any("empty" in e for e in empty_errs), empty_errs
        finally:
            os.chdir(orig_cwd)
            S.invalidate_git_cache()

    # 3. Freshness tie-breaking, positional dict call, ref-mode isolation, backticked feature constituents, cyclic code-index
    with tempfile.TemporaryDirectory() as td:
        repo = Path(td)
        _init_repo(repo)
        (repo / "src" / "m1").mkdir(parents=True)
        (repo / "src" / "m1" / "a.py").write_text("x = 1\n", encoding="utf-8")
        (repo / "src" / "m2").mkdir(parents=True)
        (repo / "src" / "m2" / "b.py").write_text("y = 1\n", encoding="utf-8")
        (repo / "PROJECT-MAP.md").write_text(
            "# PROJECT-MAP.md\n"
            "<!-- PROJECT-MAP:FEATURES:START -->\n"
            "| Feature | Name | MoSCoW | PRD Reqs | Constituents | Entry code | Status |\n"
            "|---|---|---|---|---|---|---|\n"
            "| F-1 | Core | Must | FR-1 | `S1.C1`, `S1.C2` | `src/m1/a.py` | verified |\n"
            "<!-- PROJECT-MAP:FEATURES:END -->\n"
            "<!-- PROJECT-MAP:CONSTITUENTS:START -->\n"
            "| ID | Name | Level | Layer | Lane | Status | Source path | Tests | Requirements |\n"
            "|---|---|---|---|---|---|---|---|---|\n"
            "| S1.C1 | M1 | Component | L0 | backend | verified | `src/m1` | `tests` | FR-1 |\n"
            "| S1.C2 | M2 | Component | L0 | backend |   | `src/m2` | `tests` | FR-1 |\n"
            "<!-- PROJECT-MAP:CONSTITUENTS:END -->\n"
            "<!-- PROJECT-MAP:EDGES:START -->\n<!-- PROJECT-MAP:EDGES:END -->\n"
            "<!-- PROJECT-MAP:ORDER:START -->\n<!-- PROJECT-MAP:ORDER:END -->\n",
            encoding="utf-8",
        )
        (repo / "verify" / "events").mkdir(parents=True, exist_ok=True)
        (repo / "verify" / "events" / "repo.jsonl").write_text(
            json.dumps({"id": "ev-bad-extra", "ts": "2026-12-28T00:00:00Z", "type": "task_merged", "ok": True, "extra": "not-a-dict"}) + "\n",
            encoding="utf-8",
        )
        _git(["add", "-A"], repo)
        _git(["commit", "-m", "seed map"], repo)
        sha1 = _git(["rev-parse", "HEAD"], repo).stdout.strip()
        (repo / "src" / "m1" / "a.py").write_text("x = 2\n", encoding="utf-8")
        _git(["add", "-A"], repo)
        _git(["commit", "-m", "update m1"], repo)
        sha2 = _git(["rev-parse", "HEAD"], repo).stdout.strip()

        # Same verified_at timestamp on older sha1 and newer sha2 -> newer sha2 MUST win!
        same_ts = "2026-12-28T12:00:00Z"
        for s_target in (sha1, sha2):
            note_s = json.dumps({"schema": 2, "task": "T-001", "source_sha": s_target, "verified_at": same_ts, "touch_set": ["src/m1/**"]})
            _git(["notes", "--ref=refs/notes/smort-verify", "add", "-f", "-m", note_s, s_target], repo)
        note_m2 = json.dumps({"schema": 2, "task": "T-002", "source_sha": sha2, "verified_at": same_ts, "touch_set": ["src/m2/**"]})
        # Also test cyclic code-index invalidation (a.py <-> b.py)
        (repo / "verify" / "code-index.json").write_text(
            json.dumps({"edges": [{"source": "src/m1/a.py", "target": "src/m2/b.py"}, {"source": "src/m2/b.py", "target": "src/m1/a.py"}]}),
            encoding="utf-8",
        )

        # Branch-only open finding must NOT leak into build_codebase_appendix(base_ref="main")
        _git(["checkout", "-b", "feat/branch-only"], repo)
        (repo / "tasks" / "T-001-demo.md").write_text(
            "---\nid: T-001\nstatus: in-progress\nconstituents: [S1.C1]\n---\n\n"
            "## Findings\n"
            '{"path": "src/m1/a.py", "severity": "P1", "status": "open", "evidence": "branch-only"}\n',
            encoding="utf-8",
        )
        _git(["add", "-A"], repo)
        _git(["commit", "-m", "branch finding"], repo)

        orig_cwd = os.getcwd()
        os.chdir(repo)
        try:
            S.invalidate_git_cache()
            # Cyclic code-index: direct hit on a.py must not ALSO report a.py as indirect dependency
            ci_res = T.check_contract_invalidation(sha1, sha2, ["src/m1/a.py"])
            assert ci_res["invalidated"] is True
            assert len(ci_res["reasons"]) == 1 and "also touched by PR" in ci_res["reasons"][0], ci_res

            # Positional dict call compute_constituent_freshness(leaves) works without errors
            leaves, _, _, _ = S.load_constituent_leaves(ref="main")
            fr_pos = T.compute_constituent_freshness(leaves)
            assert fr_pos["S1.C1"]["truth_badge"] in ("WORKING", "DEGRADED")
            assert fr_pos["S1.C2"]["declared_status"] == "planned"

            # Ref-mode appendix: F-1 backticked constituents roll up properly, sha2 wins tie, branch finding isolated, <=14 git spawns
            S.invalidate_git_cache()
            spawns: list[list[str]] = []
            real_popen = subprocess.Popen
            def counting_popen(*a, **kw):
                cmd = a[0] if a else kw.get("args", [])
                if isinstance(cmd, (list, tuple)) and cmd and cmd[0] == "git":
                    spawns.append(list(cmd[:4]))
                return real_popen(*a, **kw)
            subprocess.Popen = counting_popen
            try:
                app = T.build_codebase_appendix(base_ref="main", offline=True, include_symbols=False)
            finally:
                subprocess.Popen = real_popen
            assert app["constituents"]["S1.C1"]["truth_badge"] == "WORKING", app["constituents"]["S1.C1"]
            assert app["constituents"]["S1.C1"]["attested_sha"] == sha2[:12], app["constituents"]["S1.C1"]
            assert app["summary"]["open_findings"] == 0, app["open_findings"]
            assert app["features"][0]["constituents"] == ["S1.C1", "S1.C2"], app["features"][0]
            assert len(spawns) <= 14, f"Expected <=14 git spawns in build_codebase_appendix, got {len(spawns)}: {spawns}"
        finally:
            os.chdir(orig_cwd)
            S.invalidate_git_cache()


def test_static_invariants_and_ast_stdlib_only() -> None:
    allowed = set(sys.stdlib_module_names) | {"_smort_lib", "_smort_deps", "_smort_truth", "_smort_graph", "_smort_viz"}
    bad_markers = ("TO" + "DO", "FIX" + "ME", "HA" + "CK")
    for fname in ("_smort_lib.py", "_smort_deps.py", "_smort_truth.py"):
        fpath = VERIFY_DIR / fname
        src = fpath.read_text(encoding="utf-8")
        assert "sys.dont_write_bytecode = True" in src, f"{fname}: Missing sys.dont_write_bytecode = True"
        assert '.lstrip("./")' not in src and ".lstrip('./')" not in src, f"{fname}: Forbidden dotfile lstrip found"
        assert (chr(126) * 4) not in src, f"{fname}: Forbidden raw four consecutive tildes found"
        for mk in bad_markers:
            assert mk not in src, f"{fname}: Forbidden bare marker {mk!r} found"

        tree = ast.parse(src, filename=fname)
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    top = alias.name.split(".")[0]
                    assert top in allowed, f"{fname}: Non-stdlib import {alias.name} at line {node.lineno}"
            elif isinstance(node, ast.ImportFrom) and node.module:
                top = node.module.split(".")[0]
                assert top in allowed, f"{fname}: Non-stdlib from-import {node.module} at line {node.lineno}"


def main() -> None:
    tests = [
        ("lazy_import_isolation_and_circular_fix", test_lazy_import_isolation_and_circular_fix),
        ("all_reexported_symbols_getattr_and_from_import", test_all_reexported_symbols_getattr_and_from_import),
        ("internal_callers_and_cli_flags", test_internal_callers_and_cli_flags),
        ("git_memoization_invalidation_and_mutation_safety", test_git_memoization_invalidation_and_mutation_safety),
        ("git_memo_nested_refs_tags_worktree_and_concurrency", test_git_memo_nested_refs_tags_worktree_and_concurrency),
        ("git_repo_snapshot", test_git_repo_snapshot),
        ("configure_ephemeral_pycache", test_configure_ephemeral_pycache),
        ("security_redos_path_diff_and_attestation_hardening", test_security_redos_path_diff_and_attestation_hardening),
        ("truth_freshness_spdx_flaky_and_contract_invalidation", test_truth_freshness_spdx_flaky_and_contract_invalidation),
        ("static_invariants_and_ast_stdlib_only", test_static_invariants_and_ast_stdlib_only),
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
