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


def test_static_invariants_and_ast_stdlib_only() -> None:
    src = SMORT_LIB_PATH.read_text(encoding="utf-8")
    assert "sys.dont_write_bytecode = True" in src, "Missing sys.dont_write_bytecode = True"
    assert '.lstrip("./")' not in src and ".lstrip('./')" not in src, "Forbidden dotfile lstrip found"
    assert (chr(126) * 4) not in src, "Forbidden raw four consecutive tildes found"

    allowed = set(sys.stdlib_module_names) | {"_smort_lib", "_smort_deps", "_smort_truth", "_smort_graph", "_smort_viz"}
    tree = ast.parse(src, filename=SMORT_LIB_PATH.name)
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
        ("lazy_import_isolation_and_circular_fix", test_lazy_import_isolation_and_circular_fix),
        ("all_reexported_symbols_getattr_and_from_import", test_all_reexported_symbols_getattr_and_from_import),
        ("internal_callers_and_cli_flags", test_internal_callers_and_cli_flags),
        ("git_memoization_invalidation_and_mutation_safety", test_git_memoization_invalidation_and_mutation_safety),
        ("git_repo_snapshot", test_git_repo_snapshot),
        ("configure_ephemeral_pycache", test_configure_ephemeral_pycache),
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
