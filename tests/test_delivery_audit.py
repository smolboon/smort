#!/usr/bin/env python3
"""Focused regression & hardening tests for the 7 delivery/verification scripts:
smort-verify, smort-integrate, slot-apply, smort-claim, gate-brief, conflict-matrix, smort-upgrade.
Zero third-party imports; runnable directly via `python3 -B tests/test_delivery_audit.py`."""
from __future__ import annotations

import importlib.machinery
import importlib.util
import json
import os
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.dont_write_bytecode = True

REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = REPO_ROOT / "src/files/scripts/verify"
sys.path.insert(0, str(SCRIPTS_DIR))
import _smort_lib as S  # noqa: E402


def _load_script_module(name: str):
    path = SCRIPTS_DIR / name
    mod_name = "mod_" + name.replace("-", "_")
    loader = importlib.machinery.SourceFileLoader(mod_name, str(path))
    spec = importlib.util.spec_from_loader(mod_name, loader)
    assert spec is not None
    mod = importlib.util.module_from_spec(spec)
    loader.exec_module(mod)
    return mod


def _run(cmd: list[str], cwd: Path, env: dict[str, str] | None = None, check: bool = False) -> subprocess.CompletedProcess:
    merged = {**os.environ, "PYTHONDONTWRITEBYTECODE": "1", **(env or {})}
    return subprocess.run(cmd, cwd=str(cwd), env=merged, capture_output=True, text=True, check=check)


def _init_smort_repo(work: Path, bare: Path | None = None, *, maturity: str = "mvp", a0_flow: str = "stage-smort-dev") -> None:
    work.mkdir(parents=True, exist_ok=True)
    _run(["git", "init", "-q", "-b", "main"], work, check=True)
    _run(["git", "config", "user.name", "audit-bot"], work, check=True)
    _run(["git", "config", "user.email", "audit@local"], work, check=True)
    if bare is not None:
        bare.mkdir(parents=True, exist_ok=True)
        _run(["git", "init", "-q", "--bare", "-b", "main"], bare, check=True)
        _run(["git", "remote", "add", "origin", str(bare)], work, check=True)
    sv = work / "scripts/verify"
    sv.mkdir(parents=True, exist_ok=True)
    for f in SCRIPTS_DIR.iterdir():
        if f.is_file():
            dst = sv / f.name
            dst.write_bytes(f.read_bytes())
            dst.chmod(f.stat().st_mode)
    # Minimal fast project-checks.sh that passes cleanly
    pc = sv / "project-checks.sh"
    pc.write_text("#!/usr/bin/env bash\nset -euo pipefail\nexit 0\n", encoding="utf-8")
    pc.chmod(0o755)
    for d in ("tasks/archive", "changes", "docs/decisions", "handoffs", "verify/conflicts", "verify/incidents", "verify/logs", "verify/lessons", "verify/events", "src"):
        (work / d).mkdir(parents=True, exist_ok=True)
    (work / "verify/events/.gitkeep").write_text("", encoding="utf-8")
    (work / ".gitignore").write_text("verify/logs/\nverify/code-index*.json\n", encoding="utf-8")
    (work / "PROGRAM.md").write_text(
        "# PROGRAM\n\n"
        "| Setting | Value |\n|---|---|\n"
        f"| MATURITY_TARGET | {maturity} |\n"
        f"| A0_FLOW | {a0_flow} |\n"
        "| Lifecycle mode | `active` |\n"
        "| Release freeze | off |\n"
        "| DO_NOT_TOUCH | `secrets/**` |\n"
        "| A1 sensitive paths | `auth`, `security` |\n",
        encoding="utf-8",
    )
    (work / "AGENTS.md").write_text("# AGENTS\nTemplate version: 2026-12-01.v1\nsmort edition: v27\n", encoding="utf-8")
    (work / "HANDOFF.md").write_text("# HANDOFF\nTemplate version: 2026-12-01.v1\n", encoding="utf-8")
    (work / "PROJECT-MAP.md").write_text(
        "# PROJECT-MAP\n\n"
        "<!-- PROJECT-MAP:TOC:START -->\n<!-- PROJECT-MAP:TOC:END -->\n\n"
        "<!-- PROJECT-MAP:CONSTITUENTS:START -->\n"
        "| ID | Name | Type | Layer | Owner | Status | Source path | Tests |\n"
        "|---|---|---|---|---|---|---|---|\n"
        "| S1.C1 | Core | Component | L1 | backend | planned | `src/core` | `tests` |\n"
        "| S1.C2 | API | Component | L2 | backend | planned | `src/api` | `tests` |\n"
        "<!-- PROJECT-MAP:CONSTITUENTS:END -->\n\n"
        "<!-- PROJECT-MAP:EDGES:START -->\n"
        "| From | To | Type | Interface | Required |\n"
        "|---|---|---|---|---|\n"
        "| S1.C2 | S1.C1 | import | Core API | yes |\n"
        "<!-- PROJECT-MAP:EDGES:END -->\n\n"
        "<!-- PROJECT-MAP:ORDER:START -->\n<!-- PROJECT-MAP:ORDER:END -->\n\n"
        "<!-- PROJECT-MAP:FEATURES:START -->\n"
        "| ID | Name | MoSCoW | FRs | Constituents | Paths | Status |\n"
        "|---|---|---|---|---|---|---|\n"
        "| F-001 | Core | Must | FR-001 | S1.C1 | `src/core` | planned |\n"
        "<!-- PROJECT-MAP:FEATURES:END -->\n",
        encoding="utf-8",
    )
    (work / "TASKS.md").write_text("# TASKS\n\n<!-- TASKS-INDEX:START -->\n<!-- TASKS-INDEX:END -->\n", encoding="utf-8")
    (work / "verify/ratchet.json").write_text(json.dumps({"coverage_min": 0, "max_debt": {}}, indent=2) + "\n", encoding="utf-8")
    (work / "verify/budgets.json").write_text(json.dumps({"hot_set": {"files": ["AGENTS.md", "PROGRAM.md"]}}, indent=2) + "\n", encoding="utf-8")
    (work / "verify/claims.json").write_text(json.dumps({"rules": []}, indent=2) + "\n", encoding="utf-8")


def _commit(work: Path, msg: str, env: dict[str, str] | None = None) -> str:
    _run(["git", "add", "-A"], work, check=True)
    _run(["git", "commit", "-q", "-m", msg], work, env=env, check=True)
    return _run(["git", "rev-parse", "HEAD"], work, check=True).stdout.strip()


def _task_md(
    tid: str,
    *,
    title: str = "Sample task",
    approval: str = "A0",
    status: str = "ready",
    claim: str = "none",
    constituents: list[str] | None = None,
    depends_on: list[str] | None = None,
    requires_decisions: list[str] | None = None,
    touch_set: list[str] | None = None,
    extra_fm: dict[str, str] | None = None,
    body_extra: str = "",
) -> str:
    ts = "\n".join(f"  - {p}" for p in (touch_set or ["src/**"]))
    rd = f"\nrequires_decisions: [{', '.join(requires_decisions)}]" if requires_decisions else ""
    efm = "".join(f"\n{k}: {v}" for k, v in (extra_fm or {}).items())
    return (
        f"---\n"
        f"id: {tid}\n"
        f"title: {title}\n"
        f"feature: F-001\n"
        f"constituents: [{', '.join(constituents or ['S1.C1'])}]\n"
        f"domain: 1 Correctness & Soundness\n"
        f"traces_to: [FR-001]\n"
        f"lane: backend\n"
        f"approval: {approval}\n"
        f"approval_reason: review\n"
        f"priority: P1\n"
        f"estimate: S\n"
        f"status: {status}\n"
        f"claim: {claim}\n"
        f"depends_on: [{', '.join(depends_on or [])}]{rd}\n"
        f"contract_only: false\n"
        f"touch_set:\n{ts}\n"
        f"regenerate:\n  - none\n"
        f"flag: none{efm}\n"
        f"---\n\n# {tid}: {title}\n{body_extra}\n## Log\n- created\n"
    )


def _write_note(work: Path, sha: str, payload: dict, sign_key: str = "") -> None:
    script = (
        "import json, sys; sys.path.insert(0, 'scripts/verify'); import _smort_lib as S\n"
        f"S.write_verify_note({sha!r}, json.loads({json.dumps(payload)!r}), sign_key={sign_key!r})\n"
    )
    _run([sys.executable, "-B", "-c", script], work, check=True)


def _code_hash(work: Path, ref: str) -> str:
    script = f"import sys; sys.path.insert(0, 'scripts/verify'); import _smort_lib as S; print(S.compute_code_tree_hash({ref!r}))"
    return _run([sys.executable, "-B", "-c", script], work, check=True).stdout.strip()


class TestSmortVerifyAudit(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.sv = _load_script_module("smort-verify")

    def test_scrub_gate_env_strips_privileged_and_hijack_vars(self):
        saved = dict(os.environ)
        try:
            os.environ.update({
                "SMORT_VERIFIER_INTEGRATION_OK": "1",
                "SMORT_ALLOW_MAIN_PUSH": "1",
                "SMORT_LANE": "integration",
                "BASH_FUNC_git%%": "() { echo pwned; }",
                "SSH_ASKPASS": "/tmp/evil",
                "PYTHONHOME": "/tmp/py",
                "PERL5LIB": "/tmp/perl",
                "RUBYLIB": "/tmp/ruby",
                "JDK_JAVA_OPTIONS": "-Xmx1m",
                "_JAVA_OPTIONS": "-Xmx1m",
                "CDPATH": "/tmp",
                "IFS": ":",
                "AUTHORIZATION": "Bearer xyz",
                "MY_BEARER_HEADER": "abc",
                "CUSTOM_SIGNING_KEY": "secret",
                "SECRET_SCANNER_CMD": "gitleaks",
            })
            env_builder = self.sv.scrub_gate_env(integration_ok=False)
            for forbidden in (
                "SMORT_VERIFIER_INTEGRATION_OK", "SMORT_ALLOW_MAIN_PUSH", "SMORT_LANE",
                "BASH_FUNC_git%%", "SSH_ASKPASS", "PYTHONHOME", "PERL5LIB", "RUBYLIB",
                "JDK_JAVA_OPTIONS", "_JAVA_OPTIONS", "CDPATH", "IFS",
                "AUTHORIZATION", "MY_BEARER_HEADER", "CUSTOM_SIGNING_KEY",
            ):
                self.assertNotIn(forbidden, env_builder, f"scrub_gate_env leaked {forbidden}")
            self.assertEqual(env_builder.get("SECRET_SCANNER_CMD"), "gitleaks")
            self.assertEqual(env_builder.get("PYTHONDONTWRITEBYTECODE"), "1")

            env_int = self.sv.scrub_gate_env(integration_ok=True)
            self.assertEqual(env_int.get("SMORT_VERIFIER_INTEGRATION_OK"), "1")
            self.assertNotIn("SMORT_ALLOW_MAIN_PUSH", env_int)
        finally:
            os.environ.clear()
            os.environ.update(saved)

    def test_read_safe_metrics_fifo_hardlink_symlink_overflow_and_key_redaction(self):
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            # 1) Missing file -> empty dict, no error
            m, err = self.sv._read_safe_metrics(d / "absent.json")
            self.assertEqual((m, err), ({}, ""))

            # 2) FIFO must NOT deadlock and must be rejected as non-regular file
            fifo = d / "metrics.fifo"
            os.mkfifo(fifo)
            m, err = self.sv._read_safe_metrics(fifo)
            self.assertEqual(m, {})
            self.assertIn("regular file", err)

            # 3) Symlink rejected
            real = d / "real.json"
            real.write_text('{"test_count": 5}', encoding="utf-8")
            sym = d / "sym.json"
            sym.symlink_to(real)
            m, err = self.sv._read_safe_metrics(sym)
            self.assertEqual(m, {})
            self.assertIn("symlink rejected", err)

            # 4) Hardlink rejected
            hl = d / "hard.json"
            os.link(real, hl)
            m, err = self.sv._read_safe_metrics(hl)
            self.assertEqual(m, {})
            self.assertIn("hardlink rejected", err)

            # 5) > 1 MiB rejected
            big = d / "big.json"
            big.write_bytes(b" " * (1_048_577))
            m, err = self.sv._read_safe_metrics(big)
            self.assertEqual(m, {})
            self.assertIn("exceeds 1 MiB", err)

            # 6) Dict key secret redaction
            sec_key = "ghp_" + "A" * 36
            km = d / "keys.json"
            km.write_text(json.dumps({"test_count": 3, "perf": {sec_key: 12.5}}), encoding="utf-8")
            m, err = self.sv._read_safe_metrics(km)
            self.assertEqual(err, "")
            self.assertNotIn(sec_key, json.dumps(m))
            self.assertEqual(m["test_count"], 3)

    def test_rmtree_force_readonly_and_isolated_clone_blocks_pushback(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            # Verify _rmtree_force removes read-only dirs and files
            ro_base = root / "ro_tree"
            ro_sub = ro_base / "locked"
            ro_sub.mkdir(parents=True)
            ro_file = ro_sub / "obj"
            ro_file.write_text("immutable", encoding="utf-8")
            ro_file.chmod(0o400)
            ro_sub.chmod(0o500)
            self.sv._rmtree_force(ro_base)
            self.assertFalse(ro_base.exists())

            # Verify _create_isolated_clone severs origin URL/pushurl to /dev/null
            bare, work = root / "origin.git", root / "work"
            _init_smort_repo(work, bare)
            (work / "src/a.py").write_text("X = 1\n", encoding="utf-8")
            base_sha = _commit(work, "chore: base")
            _run(["git", "push", "-u", "origin", "main"], work, check=True)

            wt_dir = str(root / "isolated_wt")
            ok, err = self.sv._create_isolated_clone(work.resolve(), wt_dir, base_sha, base_sha)
            self.assertTrue(ok, err)
            url = _run(["git", "remote", "get-url", "origin"], Path(wt_dir), check=True).stdout.strip()
            self.assertEqual(url, "/dev/null")
            push_try = _run(["git", "push", "origin", "HEAD:refs/heads/evil"], Path(wt_dir))
            self.assertNotEqual(push_try.returncode, 0)
            self.assertNotEqual(_run(["git", "rev-parse", "--verify", "--quiet", "refs/heads/evil"], work).returncode, 0)
            self.sv._rmtree_force(wt_dir)

    def test_t3_allow_no_red_records_decision_and_sign_key_fail_fast_and_manifest_guards(self):
        if not shutil.which("ssh-keygen"):
            self.skipTest("ssh-keygen unavailable")
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            work = root / "work"
            _init_smort_repo(work, maturity="hardened", a0_flow="stage-smort-dev")
            key_path = root / "verifier_ed25519"
            _run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-f", str(key_path)], root, check=True)
            pub_key = Path(str(key_path) + ".pub").read_text(encoding="utf-8").strip()
            (work / "verify/allowed_signers").write_text(f"rev-t3 {pub_key}\n", encoding="utf-8")
            (work / "docs/decisions/D-005-allow-docs-only.md").write_text("# D-005\n- Status: accepted\n", encoding="utf-8")
            (work / "tasks/T-001.md").write_text(_task_md("T-001", approval="A0", status="ready", touch_set=["src/**"]), encoding="utf-8")
            (work / "src/a.py").write_text("X = 1\n", encoding="utf-8")
            (work / "PROJECT-MAP.md").unlink()
            _commit(work, "chore: init hardened")
            _run(["git", "checkout", "-q", "-b", "smort/dev"], work, check=True)
            _run(["git", "checkout", "-q", "-b", "smort/T-001"], work, check=True)
            (work / "tasks/T-001.md").write_text(_task_md("T-001", approval="A0", status="claimed", claim="dev-1", touch_set=["src/**"]), encoding="utf-8")
            (work / "src/a.py").write_text("X = 2\nY = 3\n", encoding="utf-8")
            src_sha = _commit(work, "feat(T-001): edit a.py")
            _run(["git", "checkout", "-q", "smort/dev"], work, check=True)

            # 1) Fail fast on nonexistent --sign-key BEFORE running gate
            man_p = work / "verify/logs/man.json"
            man_p.write_text(json.dumps({
                "task": "T-001", "source_sha": src_sha,
                "files": [{"path": "src/a.py", "status": "reviewed", "reason": "", "lines_read": 2, "total": 2}],
            }), encoding="utf-8")
            r_bad_key = _run([
                sys.executable, "-B", "scripts/verify/smort-verify", "T-001",
                "--verifier", "rev-t3", "--base", "smort/dev", "--offline",
                "--review-manifest", str(man_p), "--sign-key", str(root / "missing_key"), "--execute",
            ], work)
            self.assertEqual(r_bad_key.returncode, 2)
            self.assertIn("--sign-key file not found", r_bad_key.stderr)

            # 2) Stale source_sha in dict manifest rejected
            stale_man = work / "verify/logs/stale.json"
            stale_man.write_text(json.dumps({
                "task": "T-001", "source_sha": "0" * 40,
                "files": [{"path": "src/a.py", "status": "reviewed", "reason": "", "lines_read": 2, "total": 2}],
            }), encoding="utf-8")
            r_stale = _run([
                sys.executable, "-B", "scripts/verify/smort-verify", "T-001",
                "--verifier", "rev-t3", "--base", "smort/dev", "--offline",
                "--review-manifest", str(stale_man), "--dry-run",
            ], work)
            self.assertEqual(r_stale.returncode, 2)
            self.assertIn("stale review manifest source_sha", r_stale.stderr)

            # 3) Partial read lines_read < total (when actual=2, lines_read=2, total=5) rejected
            part_man = work / "verify/logs/part.json"
            part_man.write_text(json.dumps([
                {"path": "src/a.py", "status": "reviewed", "reason": "", "lines_read": 2, "total": 5},
            ]), encoding="utf-8")
            r_part = _run([
                sys.executable, "-B", "scripts/verify/smort-verify", "T-001",
                "--verifier", "rev-t3", "--base", "smort/dev", "--offline",
                "--review-manifest", str(part_man), "--dry-run",
            ], work)
            self.assertEqual(r_part.returncode, 2)
            self.assertIn("incomplete review", r_part.stderr)

            # 4) T3 --allow-no-red citing D-005 writes red_green.decision == "D-005" AND passes smort-integrate!
            r_ok = _run([
                sys.executable, "-B", "scripts/verify/smort-verify", "T-001",
                "--verifier", "rev-t3", "--base", "smort/dev", "--offline",
                "--review-manifest", str(man_p),
                "--allow-no-red", "--allow-no-red-reason", "Approved via d-005",
                "--sign-key", str(key_path), "--execute", "--json",
            ], work, env={"SECRET_SCANNER_CMD": "nonexistent_gl"})
            self.assertEqual(r_ok.returncode, 0, f"T3 smort-verify failed:\n{r_ok.stdout}\n{r_ok.stderr}")
            new_sha = _run(["git", "rev-parse", "smort/T-001"], work, check=True).stdout.strip()
            note = json.loads(_run(["git", "notes", "--ref=refs/notes/smort-verify", "show", new_sha], work, check=True).stdout)
            self.assertEqual(note["red_green"].get("decision"), "D-005")
            self.assertFalse(note["red_green"].get("verified_cmd"))

            # Verify smort-integrate now ACCEPTS the T3 --allow-no-red attestation!
            r_int = _run([
                sys.executable, "-B", "scripts/verify/smort-integrate", "T-001",
                "--offline", "--dry-run", "--json",
            ], work)
            self.assertEqual(r_int.returncode, 0, f"smort-integrate rejected T3 allow-no-red note:\n{r_int.stdout}\n{r_int.stderr}")

    def test_init_signers_dry_run_execute_security_and_dedup(self):
        if not shutil.which("ssh-keygen"):
            self.skipTest("ssh-keygen unavailable")
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            work = root / "work"
            _init_smort_repo(work)
            _commit(work, "chore: base")

            key1 = root / "rev1_ed25519"
            key2 = root / "rev2_ed25519"
            key1_rot = root / "rev1_new_ed25519"
            for kp in (key1, key2, key1_rot):
                _run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-f", str(kp)], root, check=True)

            # 1) Dry-run by default does NOT create verify/allowed_signers
            r_dry = _run([
                sys.executable, "-B", "scripts/verify/smort-verify", "--init-signers",
                "--verifier", "rev-alpha", "--pubkey", str(key1) + ".pub", "--json",
            ], work)
            self.assertEqual(r_dry.returncode, 0, r_dry.stderr)
            j_dry = json.loads(r_dry.stdout)
            self.assertEqual(j_dry["mode"], "dry-run")
            self.assertFalse(j_dry["written"])
            self.assertIn('rev-alpha namespaces="smort-verify" ssh-ed25519 ', j_dry["entry"])
            self.assertFalse((work / "verify/allowed_signers").exists())

            # 2) --execute writes canonical entry atomically
            r_ex1 = _run([
                sys.executable, "-B", "scripts/verify/smort-verify", "--init-signers",
                "--verifier", "rev-alpha", "--pubkey", str(key1) + ".pub", "--execute", "--json",
            ], work)
            self.assertEqual(r_ex1.returncode, 0, r_ex1.stderr)
            j_ex1 = json.loads(r_ex1.stdout)
            self.assertTrue(j_ex1["written"] and j_ex1["action"] == "added")
            as_path = work / "verify/allowed_signers"
            self.assertTrue(as_path.is_file())
            self.assertIn(j_ex1["entry"], as_path.read_text(encoding="utf-8"))

            # 3) Re-run same verifier + same key is idempotent (no duplicate line)
            r_dup = _run([
                sys.executable, "-B", "scripts/verify/smort-verify", "--init-signers",
                "--verifier", "rev-alpha", "--pubkey", str(key1) + ".pub", "--execute", "--json",
            ], work)
            self.assertEqual(r_dup.returncode, 0, r_dup.stderr)
            self.assertEqual(json.loads(r_dup.stdout)["action"], "unchanged")
            active_lines = [ln for ln in as_path.read_text(encoding="utf-8").splitlines() if ln.strip() and not ln.strip().startswith("#")]
            self.assertEqual(len(active_lines), 1)

            # 4) Add second verifier rev-beta without clobbering rev-alpha
            r_ex2 = _run([
                sys.executable, "-B", "scripts/verify/smort-verify", "--init-signers",
                "--verifier", "rev-beta@team.org", "--pubkey", str(key2) + ".pub", "--execute", "--compact",
            ], work)
            self.assertEqual(r_ex2.returncode, 0, r_ex2.stderr)
            self.assertIn("@ok mode=execute action=added verifier=rev-beta@team.org", r_ex2.stdout)

            # 5) Rotate rev-alpha key -> updates rev-alpha in place, preserves rev-beta
            r_rot = _run([
                sys.executable, "-B", "scripts/verify/smort-verify", "--init-signers",
                "--verifier", "rev-alpha", "--pubkey", str(key1_rot) + ".pub", "--execute", "--json",
            ], work)
            self.assertEqual(r_rot.returncode, 0, r_rot.stderr)
            self.assertEqual(json.loads(r_rot.stdout)["action"], "updated")
            active_lines = [ln for ln in as_path.read_text(encoding="utf-8").splitlines() if ln.strip() and not ln.strip().startswith("#")]
            self.assertEqual(len(active_lines), 2)
            self.assertTrue(any(ln.startswith('rev-alpha namespaces="smort-verify" ') for ln in active_lines))
            self.assertTrue(any(ln.startswith('rev-beta@team.org namespaces="smort-verify" ') for ln in active_lines))

            # 6) Refuse private key file passed to --pubkey
            r_priv = _run([
                sys.executable, "-B", "scripts/verify/smort-verify", "--init-signers",
                "--verifier", "rev-alpha", "--pubkey", str(key1), "--execute",
            ], work)
            self.assertEqual(r_priv.returncode, 2)
            self.assertIn("private key", r_priv.stderr.lower())

            # 7) Refuse wildcard, whitespace, quote, comma, newline in --verifier
            for bad_v in ("*", "rev-*", "rev?", "rev alpha", 'rev"1', "rev,other", "rev\n1"):
                r_bv = _run([
                    sys.executable, "-B", "scripts/verify/smort-verify", "--init-signers",
                    "--verifier", bad_v, "--pubkey", str(key1) + ".pub",
                ], work)
                self.assertEqual(r_bv.returncode, 2, f"Expected rc=2 for bad verifier {bad_v!r}")

            # 8) Refuse --generate-key INSIDE the repository root (relative, absolute, or symlinked into repo!)
            link_into_repo = root / "link_in"
            link_into_repo.symlink_to(work / "verify")
            for inside_kp in ("verify/my_priv_key", str(work / "evil_key"), str(link_into_repo / "sneaky_key")):
                r_in = _run([
                    sys.executable, "-B", "scripts/verify/smort-verify", "--init-signers",
                    "--verifier", "rev-gen", "--generate-key", inside_kp, "--execute",
                ], work)
                self.assertEqual(r_in.returncode, 2, f"Expected rc=2 for in-repo --generate-key {inside_kp!r}")
                self.assertIn("OUTSIDE", r_in.stderr)
            self.assertFalse((work / "evil_key").exists())

            # 9) --generate-key OUTSIDE repo: dry-run skips ssh-keygen; --execute generates 0600 key & updates allowed_signers
            ext_key = root / "ext_keys" / "rev_gen_ed25519"
            r_gd = _run([
                sys.executable, "-B", "scripts/verify/smort-verify", "--init-signers",
                "--verifier", "rev-gen", "--generate-key", str(ext_key), "--json",
            ], work)
            self.assertEqual(r_gd.returncode, 0, r_gd.stderr)
            self.assertFalse(ext_key.exists())
            r_ge = _run([
                sys.executable, "-B", "scripts/verify/smort-verify", "--init-signers",
                "--verifier", "rev-gen", "--generate-key", str(ext_key), "--execute", "--json",
            ], work)
            self.assertEqual(r_ge.returncode, 0, r_ge.stderr)
            j_ge = json.loads(r_ge.stdout)
            self.assertTrue(j_ge["key_generated"] and j_ge["written"])
            self.assertTrue(ext_key.is_file() and Path(str(ext_key) + ".pub").is_file())
            self.assertEqual(stat.S_IMODE(ext_key.stat().st_mode), 0o600)
            self.assertIn('rev-gen namespaces="smort-verify" ssh-ed25519 ', as_path.read_text(encoding="utf-8"))

            # 10) Refuse unsafe --signers-file (escape, secret, symlink)
            sym_sf = work / "verify/sym_signers"
            sym_sf.symlink_to(work / "AGENTS.md")
            for bad_sf in ("../outside_signers", ".env", ".git/allowed_signers", "verify/sym_signers"):
                r_bsf = _run([
                    sys.executable, "-B", "scripts/verify/smort-verify", "--init-signers",
                    "--verifier", "rev-alpha", "--pubkey", str(key1) + ".pub",
                    "--signers-file", bad_sf, "--execute",
                ], work)
                self.assertEqual(r_bsf.returncode, 2, f"Expected rc=2 for bad --signers-file {bad_sf!r}")

    def test_inspect_note_unsigned_signed_tampered_and_missing(self):
        if not shutil.which("ssh-keygen"):
            self.skipTest("ssh-keygen unavailable")
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            work = root / "work"
            _init_smort_repo(work, maturity="mvp")
            (work / "src/app.py").write_text("X = 1\n", encoding="utf-8")
            (work / "tasks/T-001.md").write_text(_task_md("T-001", approval="A0", status="ready", touch_set=["src/**"]), encoding="utf-8")
            base_sha = _commit(work, "chore: base")
            _run(["git", "checkout", "-q", "-b", "smort/T-001"], work, check=True)
            (work / "src/app.py").write_text("X = 2\n", encoding="utf-8")
            (work / "tasks/T-001.md").write_text(_task_md("T-001", approval="A0", status="verified", claim="dev-1", touch_set=["src/**"]), encoding="utf-8")
            src_sha = _commit(work, "feat(T-001): update app")
            code_h = _code_hash(work, src_sha)

            # 1) Missing note returns exit 4
            r_miss = _run([
                sys.executable, "-B", "scripts/verify/smort-verify", "--inspect-note", "T-001", "--json",
            ], work)
            self.assertEqual(r_miss.returncode, 4, r_miss.stdout + r_miss.stderr)
            j_miss = json.loads(r_miss.stdout)
            self.assertFalse(j_miss["note_present"])
            self.assertFalse(j_miss["valid"])
            self.assertEqual(j_miss["commit_sha"], src_sha)

            # 2) Valid unsigned note (no verify/allowed_signers) returns exit 0 with signature_status="unsigned"
            sec_leak = "ghp_" + "Z9y8X7w6V5u4" * 3
            _write_note(work, src_sha, {
                "schema": 2, "task": "T-001", "source_sha": src_sha, "base_sha": base_sha,
                "verified_code_hash": code_h, "approval": "A0", "policy_tier": "T1",
                "verifier": "rev-1", "mode": "different-model", "status": "verified",
                "coverage_rate": 1.0,
                "ac_results": [{"id": "AC-1", "type": "auto", "passed": True}],
                "red_green": {"red_sha": "", "verified_cmd": False, "allow_no_red": True, "allow_no_red_reason": "docs"},
                "findings": [{"id": "F-1", "severity": "P2", "status": "open", "note": f"check {sec_leak}"}],
            })
            r_uns = _run([
                sys.executable, "-B", "scripts/verify/smort-verify", "--inspect-note", "T-001", "--base", "main", "--json",
            ], work)
            self.assertEqual(r_uns.returncode, 0, r_uns.stdout + r_uns.stderr)
            self.assertNotIn(sec_leak, r_uns.stdout, "Secret leaked in --inspect-note output!")
            j_uns = json.loads(r_uns.stdout)
            self.assertTrue(j_uns["note_present"] and j_uns["valid"])
            self.assertEqual(j_uns["schema_version"], 2)
            self.assertEqual(j_uns["signature_status"], "unsigned")
            self.assertEqual(j_uns["verifier"], "rev-1")
            self.assertEqual(j_uns["policy_tier"], "T1")
            self.assertEqual(j_uns["ac_summary"]["passed"], 1)
            self.assertEqual(j_uns["ac_summary"]["total"], 1)
            self.assertEqual(len(j_uns["open_findings"]), 1)
            self.assertEqual(j_uns["errors"], [])

            # 3) Signed note BEFORE verify/allowed_signers is configured -> signature_status="not_configured"
            ext_key = root / "sig_key_ed25519"
            _run(["git", "checkout", "-q", "main"], work, check=True)
            _run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-f", str(ext_key)], root, check=True)
            _write_note(work, src_sha, {
                "schema": 2, "task": "T-001", "source_sha": src_sha, "base_sha": base_sha,
                "verified_code_hash": code_h, "approval": "A0", "policy_tier": "T2",
                "verifier": "rev-signed", "mode": "different-model", "status": "verified",
                "coverage_rate": 1.0,
                "ac_results": [{"id": "AC-1", "type": "auto", "passed": True}],
                "red_green": {"red_sha": base_sha, "verified_cmd": True},
                "findings": [],
            }, sign_key=str(ext_key))
            r_nc = _run([
                sys.executable, "-B", "scripts/verify/smort-verify", "--inspect-note", src_sha, "--base", "main", "--json",
            ], work)
            self.assertEqual(r_nc.returncode, 0, r_nc.stdout + r_nc.stderr)
            self.assertEqual(json.loads(r_nc.stdout)["signature_status"], "not_configured")

            # 4) Configure verify/allowed_signers via --init-signers --execute and commit on main -> signature_status="verified"!
            r_is = _run([
                sys.executable, "-B", "scripts/verify/smort-verify", "--init-signers",
                "--verifier", "rev-signed", "--pubkey", str(ext_key) + ".pub", "--execute",
            ], work)
            self.assertEqual(r_is.returncode, 0, r_is.stderr)
            _commit(work, "chore: add rev-signed allowed_signers")

            r_ver = _run([
                sys.executable, "-B", "scripts/verify/smort-verify", "--inspect-note", "T-001", "--base", "main", "--json",
            ], work)
            self.assertEqual(r_ver.returncode, 0, r_ver.stdout + r_ver.stderr)
            j_ver = json.loads(r_ver.stdout)
            self.assertTrue(j_ver["valid"] and j_ver["note_present"])
            self.assertEqual(j_ver["signature_status"], "verified")
            self.assertEqual(j_ver["errors"], [])

            # Also check --compact and human-readable output on valid signed note
            r_cmp = _run([
                sys.executable, "-B", "scripts/verify/smort-verify", "--inspect-note", "T-001", "--base", "main", "--compact",
            ], work)
            self.assertEqual(r_cmp.returncode, 0)
            self.assertIn("@ok", r_cmp.stdout)
            self.assertIn("sig=verified", r_cmp.stdout)

            # 5) Tamper note payload (keeps old sig, alters policy_tier) -> rc=1, signature_status="invalid"!
            orig_note = json.loads(_run(["git", "notes", "--ref=refs/notes/smort-verify", "show", src_sha], work, check=True).stdout)
            orig_note["policy_tier"] = "T3"
            _run([
                "git", "notes", "--ref=refs/notes/smort-verify", "add", "-f",
                "-m", json.dumps(orig_note, sort_keys=True, indent=2), src_sha,
            ], work, check=True)
            r_tam = _run([
                sys.executable, "-B", "scripts/verify/smort-verify", "--inspect-note", "T-001", "--base", "main", "--json",
            ], work)
            self.assertEqual(r_tam.returncode, 1, r_tam.stdout + r_tam.stderr)
            j_tam = json.loads(r_tam.stdout)
            self.assertTrue(j_tam["note_present"])
            self.assertFalse(j_tam["valid"])
            self.assertEqual(j_tam["signature_status"], "invalid")
            self.assertTrue(j_tam["errors"])

            # 6) Tamper verified_code_hash (even with fresh valid signature!) -> rc=1, valid=False, code_hash_match=False!
            _write_note(work, src_sha, {
                "schema": 2, "task": "T-001", "source_sha": src_sha, "base_sha": base_sha,
                "verified_code_hash": "0" * 64, "approval": "A0", "policy_tier": "T2",
                "verifier": "rev-signed", "mode": "different-model", "status": "verified",
                "coverage_rate": 1.0,
            }, sign_key=str(ext_key))
            r_ch = _run([
                sys.executable, "-B", "scripts/verify/smort-verify", "--inspect-note", src_sha, "--base", "main", "--json",
            ], work)
            self.assertEqual(r_ch.returncode, 1, r_ch.stdout + r_ch.stderr)
            j_ch = json.loads(r_ch.stdout)
            self.assertFalse(j_ch["valid"])
            self.assertFalse(j_ch["code_hash_match"])
            self.assertTrue(any("TAMPERING" in e for e in j_ch["errors"]), j_ch["errors"])

            # 7) Unsigned note when verify/allowed_signers is active on base -> rc=1, signature_status="unsigned", valid=False!
            _write_note(work, src_sha, {
                "schema": 2, "task": "T-001", "source_sha": src_sha, "base_sha": base_sha,
                "verified_code_hash": code_h, "approval": "A0", "policy_tier": "T1",
                "verifier": "rev-signed", "mode": "different-model", "status": "verified",
                "coverage_rate": 1.0,
            })
            r_req = _run([
                sys.executable, "-B", "scripts/verify/smort-verify", "--inspect-note", "T-001", "--base", "main", "--json",
            ], work)
            self.assertEqual(r_req.returncode, 1)
            j_req = json.loads(r_req.stdout)
            self.assertEqual(j_req["signature_status"], "unsigned")
            self.assertFalse(j_req["valid"])


class TestSmortIntegrateAudit(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.si = _load_script_module("smort-integrate")

    def test_requires_decisions_covers_new_dep_and_unresolvable_base_sha_blocks(self):
        with tempfile.TemporaryDirectory() as td:
            work = Path(td) / "work"
            _init_smort_repo(work)
            (work / "docs/decisions/D-010-add-zod.md").write_text("# D-010\n- Status: accepted\nAllow runtime dependency `zod`.\n", encoding="utf-8")
            (work / "package.json").write_text(json.dumps({"name": "demo", "dependencies": {}}) + "\n", encoding="utf-8")
            (work / "tasks/T-001.md").write_text(
                _task_md("T-001", approval="A0", status="ready", requires_decisions=["D-010"], touch_set=["package.json"]),
                encoding="utf-8",
            )
            _commit(work, "chore: base")
            _run(["git", "checkout", "-q", "-b", "smort/dev"], work, check=True)
            _run(["git", "checkout", "-q", "-b", "smort/T-001"], work, check=True)
            (work / "package.json").write_text(json.dumps({"name": "demo", "dependencies": {"zod": "^3.0.0"}}) + "\n", encoding="utf-8")
            (work / "tasks/T-001.md").write_text(
                _task_md("T-001", approval="A0", status="verified", claim="dev-1", requires_decisions=["D-010"], touch_set=["package.json"]),
                encoding="utf-8",
            )
            src_sha = _commit(work, "feat(T-001): add zod")
            ch = _code_hash(work, src_sha)

            # 1) Unresolvable base_sha in note MUST fail closed!
            _write_note(work, src_sha, {
                "schema": 2, "task": "T-001", "source_sha": src_sha, "base_sha": "f" * 40,
                "verified_code_hash": ch, "approval": "A0", "policy_tier": "T1",
                "verifier": "rev-1", "mode": "different-model", "status": "verified", "coverage_rate": 1.0,
            })
            _run(["git", "checkout", "-q", "smort/dev"], work, check=True)
            r_unres = _run([sys.executable, "-B", "scripts/verify/smort-integrate", "T-001", "--offline", "--dry-run"], work)
            self.assertEqual(r_unres.returncode, 1)
            self.assertIn("unavailable locally", r_unres.stderr)

            # 2) Valid base_sha + dep covered via requires_decisions: [D-010] PASSES!
            dev_sha = _run(["git", "rev-parse", "smort/dev"], work, check=True).stdout.strip()
            _write_note(work, src_sha, {
                "schema": 2, "task": "T-001", "source_sha": src_sha, "base_sha": dev_sha,
                "verified_code_hash": ch, "approval": "A0", "policy_tier": "T1",
                "verifier": "rev-1", "mode": "different-model", "status": "verified", "coverage_rate": 1.0,
            })
            r_ok = _run([sys.executable, "-B", "scripts/verify/smort-integrate", "T-001", "--offline", "--dry-run"], work)
            self.assertEqual(r_ok.returncode, 0, f"Expected D-010 via requires_decisions to allow zod:\n{r_ok.stderr}")

    def test_notes_only_overwrites_stale_yaml_and_detached_bookkeeping_rollback(self):
        with tempfile.TemporaryDirectory() as td:
            work = Path(td) / "work"
            _init_smort_repo(work)
            (work / "src/a.py").write_text("V = 1\n", encoding="utf-8")
            (work / "tasks/T-001.md").write_text(_task_md("T-001", approval="A0", status="ready", touch_set=["src/**"]), encoding="utf-8")
            base_sha = _commit(work, "chore: base")
            _run(["git", "checkout", "-q", "-b", "smort/dev"], work, check=True)
            _run(["git", "checkout", "-q", "-b", "smort/T-001"], work, check=True)
            # Simulate stale Round-1 frontmatter + old Verifier report + old Findings
            stale_body = "\n## Verifier report\n- OLD REPORT\n\n## Findings\n{\"path\":\"src/a.py\",\"severity\":\"P2\",\"status\":\"open\"}\n"
            (work / "tasks/T-001.md").write_text(
                _task_md(
                    "T-001", approval="A0", status="verified", claim="dev-1", touch_set=["src/**"],
                    extra_fm={"verified_by": "old-rev", "verified_code_hash": "a" * 64, "verified_at": "2026-01-01T00:00:00Z"},
                    body_extra=stale_body,
                ),
                encoding="utf-8",
            )
            (work / "src/a.py").write_text("V = 2\n", encoding="utf-8")
            src_sha = _commit(work, "feat(T-001): round 2 fix")
            ch = _code_hash(work, src_sha)
            _write_note(work, src_sha, {
                "schema": 2, "task": "T-001", "source_sha": src_sha, "base_sha": base_sha,
                "verified_code_hash": ch, "approval": "A0", "policy_tier": "T1",
                "verifier": "new-rev", "mode": "different-model", "status": "verified",
                "verified_at": "2026-12-28T00:00:00Z", "coverage_rate": 1.0,
                "report_md": "- FRESH ROUND 2 REPORT", "findings": [],
            })

            # 1) Test rollback from detached HEAD when tasks-index fails during --bookkeeping-pr
            _run(["git", "checkout", "-q", "--detach", base_sha], work, check=True)
            ti = work / "scripts/verify/tasks-index"
            orig_ti = ti.read_bytes()
            ti.write_text("#!/usr/bin/env python3\nimport sys; sys.exit(1)\n", encoding="utf-8")
            ti.chmod(0o755)
            # Commit broken tasks-index on a separate branch? No, smort-integrate checks clean tree; keep clean by testing failure via broken tasks-index on smort/dev
            _run(["git", "checkout", "-q", "smort/dev"], work, check=True)
            _commit(work, "test: break tasks-index")
            dev_broken_sha = _run(["git", "rev-parse", "smort/dev"], work, check=True).stdout.strip()
            _run(["git", "checkout", "-q", "--detach", base_sha], work, check=True)
            r_rb = _run([
                sys.executable, "-B", "scripts/verify/smort-integrate", "T-001",
                "--offline", "--bookkeeping-pr", "--allow-stale-base", "--execute",
            ], work)
            self.assertEqual(r_rb.returncode, 1)
            self.assertEqual(_run(["git", "rev-parse", "HEAD"], work, check=True).stdout.strip(), base_sha)
            self.assertEqual(_run(["git", "status", "--porcelain"], work, check=True).stdout.strip(), "")
            bk_refs = _run(["git", "for-each-ref", "--format=%(refname:short)", "refs/heads/smort/integrate-*"], work, check=True).stdout.strip()
            self.assertEqual(bk_refs, "", f"Leaked bookkeeping branch: {bk_refs}")

            # 2) Restore tasks-index on smort/dev and verify --notes-only stale YAML & report refresh!
            _run(["git", "checkout", "-q", "smort/dev"], work, check=True)
            _run(["git", "reset", "-q", "--hard", base_sha], work, check=True)
            r_int = _run([
                sys.executable, "-B", "scripts/verify/smort-integrate", "T-001",
                "--offline", "--execute",
            ], work)
            self.assertEqual(r_int.returncode, 0, f"smort-integrate failed:\n{r_int.stdout}\n{r_int.stderr}")
            t_after = (work / "tasks/T-001.md").read_text(encoding="utf-8")
            self.assertIn(f"verified_code_hash: {ch}", t_after)
            self.assertIn("verified_by: new-rev", t_after)
            self.assertIn("FRESH ROUND 2 REPORT", t_after)
            self.assertNotIn("OLD REPORT", t_after)


class TestSlotApplyAudit(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.sa = _load_script_module("slot-apply")

    def test_parse_reply_edge_cases(self):
        # CRLF, nested balanced parens, no-space parens, multi-space ship release, duplicate toggle dedup
        res = self.sa.parse_reply(
            "approve M0\r\nhold M1(load test); hold M2 (wait for M3 (staging)); ship   release; freeze; freeze",
            ["M0", "M1", "M2"], ["D1"],
        )
        self.assertEqual(res["errors"], [], res)
        self.assertEqual(res["approvals"], ["M0"])
        self.assertEqual(res["holds"]["M1"], "load test")
        self.assertEqual(res["holds"]["M2"], "wait for M3 (staging)")
        self.assertEqual(res["toggles"], ["ship release", "freeze"])

        # Contradictory duplicate decision
        r_dup_d = self.sa.parse_reply("D1 A; D1 B", ["M0"], ["D1"])
        self.assertTrue(any("contradictory choices for decision 'D1'" in e for e in r_dup_d["errors"]), r_dup_d)

        # Contradictory toggles
        r_tog = self.sa.parse_reply("freeze; unfreeze; pause; resume", ["M0"], [])
        self.assertTrue(any("freeze and unfreeze" in e for e in r_tog["errors"]), r_tog)
        self.assertTrue(any("pause and resume" in e for e in r_tog["errors"]), r_tog)

        # Malformed merge token rejected
        r_bad = self.sa.parse_reply("hold M1foo", ["M1"], [])
        self.assertTrue(r_bad["errors"], r_bad)

    def test_strict_40char_head_sha_and_m0_a1_hardening_and_cross_task_m0_invalidation(self):
        with tempfile.TemporaryDirectory() as td:
            work = Path(td) / "work"
            _init_smort_repo(work)
            (work / "src/core").mkdir(parents=True, exist_ok=True)
            (work / "src/auth").mkdir(parents=True, exist_ok=True)
            (work / "src/core/mod.py").write_text("A = 1\n", encoding="utf-8")
            (work / "src/auth/sec.py").write_text("S = 1\n", encoding="utf-8")
            (work / "tasks/T-001.md").write_text(_task_md("T-001", approval="A0", status="ready", touch_set=["src/core/**"]), encoding="utf-8")
            (work / "tasks/T-002.md").write_text(_task_md("T-002", approval="A1", status="ready", touch_set=["src/core/**"]), encoding="utf-8")
            main_sha = _commit(work, "chore: base")

            # Create smort/dev with a verified T-001 commit
            _run(["git", "checkout", "-q", "-b", "smort/dev"], work, check=True)
            _run(["git", "checkout", "-q", "-b", "smort/T-001"], work, check=True)
            (work / "src/core/mod.py").write_text("A = 2\n", encoding="utf-8")
            (work / "tasks/T-001.md").write_text(_task_md("T-001", approval="A0", status="verified", claim="dev-1", touch_set=["src/core/**"]), encoding="utf-8")
            t1_sha = _commit(work, "feat(T-001): core update")
            t1_hash = _code_hash(work, t1_sha)
            _write_note(work, t1_sha, {
                "schema": 2, "task": "T-001", "source_sha": t1_sha, "base_sha": main_sha,
                "verified_code_hash": t1_hash, "approval": "A0", "policy_tier": "T1",
                "verifier": "rev-1", "mode": "different-model", "status": "verified", "coverage_rate": 1.0,
            })

            # 1) Evil merge on smort/dev (injects extra code into src/core/evil.py during merge commit) -> BLOCKED!
            _run(["git", "checkout", "-q", "smort/dev"], work, check=True)
            _run(["git", "merge", "--no-ff", "--no-commit", t1_sha], work, check=True)
            (work / "src/core/evil.py").write_text("BACKDOOR = True\n", encoding="utf-8")
            evil_sha = _commit(work, "merge(T-001): evil merge")
            mpath = Path(td) / "m.json"

            # First check short head_sha rejected
            mpath.write_text(json.dumps({
                "slot": "S1", "main": "main", "base": "smort/dev",
                "merges": [{"code": "M0", "kind": "m0-staging", "source_ref": "smort/dev", "head_sha": evil_sha[:12], "target_ref": "main", "verified": True}],
                "decisions": [],
            }), encoding="utf-8")
            r_short = _run([sys.executable, "-B", "scripts/verify/slot-apply", "--manifest", str(mpath), "--reply", "approve M0", "--offline", "--dry-run"], work)
            self.assertEqual(r_short.returncode, 1)
            self.assertIn("40-char lowercase hex SHA", r_short.stderr)

            # Now exact 40-char head_sha -> evil merge blocked!
            mpath.write_text(json.dumps({
                "slot": "S1", "main": "main", "base": "smort/dev",
                "merges": [{"code": "M0", "kind": "m0-staging", "source_ref": "smort/dev", "head_sha": evil_sha, "target_ref": "main", "verified": True}],
                "decisions": [],
            }), encoding="utf-8")
            r_evil = _run([sys.executable, "-B", "scripts/verify/slot-apply", "--manifest", str(mpath), "--reply", "approve M0", "--offline", "--dry-run"], work)
            self.assertEqual(r_evil.returncode, 1)
            self.assertIn("modified code beyond attested parent", r_evil.stderr)

            # 2) M0 self-verified commit blocked!
            _run(["git", "reset", "-q", "--hard", main_sha], work, check=True)
            _write_note(work, t1_sha, {
                "schema": 2, "task": "T-001", "source_sha": t1_sha, "base_sha": main_sha,
                "verified_code_hash": t1_hash, "approval": "A0", "policy_tier": "T1",
                "verifier": "dev-1", "mode": "different-model", "status": "verified", "coverage_rate": 1.0,
            })
            _run(["git", "merge", "--no-ff", t1_sha, "-m", "merge(T-001)"], work, check=True)
            dev_self_sha = _run(["git", "rev-parse", "smort/dev"], work, check=True).stdout.strip()
            mpath.write_text(json.dumps({
                "slot": "S1", "main": "main", "base": "smort/dev",
                "merges": [{"code": "M0", "kind": "m0-staging", "source_ref": "smort/dev", "head_sha": dev_self_sha, "target_ref": "main", "verified": True}],
                "decisions": [],
            }), encoding="utf-8")
            r_self = _run([sys.executable, "-B", "scripts/verify/slot-apply", "--manifest", str(mpath), "--reply", "approve M0", "--offline", "--dry-run"], work)
            self.assertEqual(r_self.returncode, 1)
            self.assertIn("SELF-VERIFICATION BLOCKED", r_self.stderr)

            # 3) M0 with A1 attestation note blocked!
            _write_note(work, t1_sha, {
                "schema": 2, "task": "T-001", "source_sha": t1_sha, "base_sha": main_sha,
                "verified_code_hash": t1_hash, "approval": "A1", "policy_tier": "T1",
                "verifier": "rev-1", "mode": "different-model", "status": "awaiting-slot", "coverage_rate": 1.0,
            })
            r_a1m0 = _run([sys.executable, "-B", "scripts/verify/slot-apply", "--manifest", str(mpath), "--reply", "approve M0", "--offline", "--dry-run"], work)
            self.assertEqual(r_a1m0.returncode, 1)
            self.assertIn("ATTESTATION POLICY MISMATCH", r_a1m0.stderr)

            # Restore valid A0 attestation on T-001 so M0 is clean!
            _write_note(work, t1_sha, {
                "schema": 2, "task": "T-001", "source_sha": t1_sha, "base_sha": main_sha,
                "verified_code_hash": t1_hash, "approval": "A0", "policy_tier": "T1",
                "verifier": "rev-1", "mode": "different-model", "status": "verified", "coverage_rate": 1.0,
            })

            # 4) A1 PR verified at old main_sha touching src/core/mod.py (same file changed in M0 on smort/dev!)
            # Approving M0 + M1 together MUST trigger CROSS-TASK CONTRACT INVALIDATION!
            _run(["git", "checkout", "-q", "-b", "smort/T-002", main_sha], work, check=True)
            (work / "src/core/mod.py").write_text("A = 1\n# non-conflicting tail\nB = 2\n", encoding="utf-8")
            (work / "tasks/T-002.md").write_text(_task_md("T-002", approval="A1", status="awaiting-slot", claim="dev-2", touch_set=["src/core/**"]), encoding="utf-8")
            t2_sha = _commit(work, "feat(T-002): edit mod.py")
            t2_hash = _code_hash(work, t2_sha)
            _write_note(work, t2_sha, {
                "schema": 2, "task": "T-002", "source_sha": t2_sha, "base_sha": main_sha,
                "verified_code_hash": t2_hash, "approval": "A1", "policy_tier": "T1",
                "verifier": "rev-2", "mode": "different-model", "status": "awaiting-slot", "coverage_rate": 1.0,
            })
            _run(["git", "checkout", "-q", "main"], work, check=True)
            mpath.write_text(json.dumps({
                "slot": "S1", "main": "main", "base": "smort/dev",
                "merges": [
                    {"code": "M0", "kind": "m0-staging", "source_ref": "smort/dev", "head_sha": dev_self_sha, "target_ref": "main", "verified": True},
                    {"code": "M1", "kind": "a1-pr", "task_id": "T-002", "branch": "smort/T-002", "head_sha": t2_sha, "target_ref": "main", "status": "awaiting-slot", "verified": True},
                ],
                "decisions": [],
            }), encoding="utf-8")
            r_ci = _run([sys.executable, "-B", "scripts/verify/slot-apply", "--manifest", str(mpath), "--reply", "approve M0 M1", "--offline", "--dry-run"], work)
            self.assertEqual(r_ci.returncode, 1)
            self.assertIn("CROSS-TASK CONTRACT INVALIDATION", r_ci.stderr)

            # 5) M0 symlink targeting A1 sensitive path is blocked
            _run(["git", "checkout", "-q", "smort/dev"], work, check=True)
            (work / "src/core/link.py").symlink_to("../auth/sec.py")
            sym_sha = _commit(work, "feat: symlink to auth")
            _run(["git", "checkout", "-q", "main"], work, check=True)
            mpath.write_text(json.dumps({
                "slot": "S1", "main": "main", "base": "smort/dev",
                "merges": [{"code": "M0", "kind": "m0-staging", "source_ref": "smort/dev", "head_sha": sym_sha, "target_ref": "main", "verified": True}],
                "decisions": [],
            }), encoding="utf-8")
            r_sym = _run([sys.executable, "-B", "scripts/verify/slot-apply", "--manifest", str(mpath), "--reply", "approve M0", "--allow-unverified", "--offline", "--dry-run"], work)
            self.assertEqual(r_sym.returncode, 1)
            self.assertIn("A1 sensitive path", r_sym.stderr)

    def test_bookkeeping_pr_never_pushes_main_and_rollback_removes_untracked_adr(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            bare, work = root / "origin.git", root / "work"
            _init_smort_repo(work, bare)
            (work / "src/a.py").write_text("V = 1\n", encoding="utf-8")
            (work / "tasks/T-005.md").write_text(_task_md("T-005", approval="A1", status="needs-approval"), encoding="utf-8")
            main_sha = _commit(work, "chore: base")
            _run(["git", "push", "-u", "origin", "main"], work, check=True)

            # 1) --bookkeeping-pr --push with NO bookkeeping commit must NOT fall through to direct push to main!
            mpath = work / "verify/logs/m.json"
            mpath.write_text(json.dumps({"slot": "S1", "main": "main", "base": "main", "merges": [], "decisions": []}), encoding="utf-8")
            r_bp = _run(
                [sys.executable, "-B", "scripts/verify/slot-apply", "--manifest", str(mpath), "--reply", "ship release", "--bookkeeping-pr", "--execute", "--push", "--json"],
                work, env={"SMORT_NO_EVENTS": "1"},
            )
            self.assertEqual(r_bp.returncode, 0, r_bp.stderr)
            bp_j = json.loads(r_bp.stdout)
            self.assertEqual(bp_j["pushes"], [], "Must never directly push main under --bookkeeping-pr")
            self.assertEqual(_run(["git", "rev-parse", "--abbrev-ref", "HEAD"], work, check=True).stdout.strip(), "main")
            leftover_bk = _run(["git", "for-each-ref", "--format=%(refname:short)", "refs/heads/smort/slot-*"], work, check=True).stdout.strip()
            self.assertEqual(leftover_bk, "")

            # 2) Rollback on tasks-index failure removes newly created untracked ADR + event file + bookkeeping branch!
            ti = work / "scripts/verify/tasks-index"
            ti.write_text("#!/usr/bin/env python3\nimport sys; sys.exit(1)\n", encoding="utf-8")
            ti.chmod(0o755)
            pre_sha = _commit(work, "test: failing tasks-index")
            _run(["git", "push", "origin", "main"], work, check=True)
            mpath.write_text(json.dumps({
                "slot": "S1", "main": "main", "base": "main", "merges": [],
                "decisions": [{"code": "D1", "task_id": "T-005", "title": "Choose queue", "approval_reason": "arch"}],
            }), encoding="utf-8")
            r_fail = _run(
                [sys.executable, "-B", "scripts/verify/slot-apply", "--manifest", str(mpath), "--reply", "D1 A", "--bookkeeping-pr", "--execute", "--offline"],
                work,
            )
            self.assertEqual(r_fail.returncode, 1)
            self.assertEqual(_run(["git", "rev-parse", "HEAD"], work, check=True).stdout.strip(), pre_sha)
            self.assertEqual(list((work / "docs/decisions").glob("D-*.md")), [], "Untracked ADR leaked after rollback")
            self.assertFalse((work / "verify/events/slot.jsonl").exists(), "Untracked slot.jsonl leaked after rollback")
            self.assertEqual(_run(["git", "for-each-ref", "--format=%(refname:short)", "refs/heads/smort/slot-*"], work, check=True).stdout.strip(), "")

            # 3) write_adr_stub redacts secrets in choice and flattens newlines/backticks
            cwd_orig = os.getcwd()
            try:
                os.chdir(work)
                sec = "ghp_" + "Z" * 36
                adr_id, adr_p, created, _ = self.sa.write_adr_stub({"code": "D1", "task_id": "T-005", "title": "Auth"}, f"use `{sec}`\nnow", "2026-12-28")
                self.assertTrue(created and adr_id == "D-001")
                txt = adr_p.read_text(encoding="utf-8")
                self.assertNotIn(sec, txt)
                self.assertIn("[redacted]", txt)
                self.assertIn("- **Decision:** `use '[redacted]' now`", txt)
            finally:
                os.chdir(cwd_orig)

            # 4) _dep_covered_by_accepted_adr_on_ref matches <manifest>:<pkg> against ADR naming <pkg>
            (work / "docs/decisions/D-002-allow-zod.md").write_text("# D-002\n- Status: accepted\nAllow `zod` runtime dep.\n", encoding="utf-8")
            _commit(work, "docs: accept D-002 for zod")
            cwd_orig = os.getcwd()
            try:
                os.chdir(work)
                self.assertTrue(self.sa._dep_covered_by_accepted_adr_on_ref("package.json:zod", "main"))
                self.assertFalse(self.sa._dep_covered_by_accepted_adr_on_ref("package.json:lodash", "main"))
            finally:
                os.chdir(cwd_orig)


class TestSmortClaimAudit(unittest.TestCase):
    def test_archived_constituent_satisfies_explicit_claim_and_resume_blocks_terminal_base(self):
        with tempfile.TemporaryDirectory() as td:
            work = Path(td) / "work"
            _init_smort_repo(work)
            # S1.C1 completed via archived task T-001; T-002 owns S1.C2 which depends on S1.C1 in PROJECT-MAP.md!
            (work / "tasks/archive/T-001.md").write_text(
                _task_md("T-001", status="merged", constituents=["S1.C1"]), encoding="utf-8",
            )
            (work / "tasks/T-002.md").write_text(
                _task_md("T-002", status="ready", constituents=["S1.C2"], touch_set=["src/api/**"]), encoding="utf-8",
            )
            _commit(work, "chore: base with archived T-001")

            r_cl = _run([sys.executable, "-B", "scripts/verify/smort-claim", "T-002", "--agent", "dev-1", "--offline", "--dry-run", "--json"], work)
            self.assertEqual(r_cl.returncode, 0, f"Archived constituent should unblock T-002:\n{r_cl.stdout}\n{r_cl.stderr}")

            # Claim T-002 for real, then mark T-002 as staged on main (simulating smort-integrate without deleting branch)
            r_real = _run([sys.executable, "-B", "scripts/verify/smort-claim", "T-002", "--agent", "dev-1", "--offline", "--json"], work)
            self.assertEqual(r_real.returncode, 0, r_real.stderr)
            _run(["git", "checkout", "-q", "main"], work, check=True)
            (work / "tasks/T-002.md").write_text(
                _task_md("T-002", status="staged", constituents=["S1.C2"], touch_set=["src/api/**"]), encoding="utf-8",
            )
            _commit(work, "chore(T-002): mark staged on base")

            r_res = _run([sys.executable, "-B", "scripts/verify/smort-claim", "T-002", "--resume", "--agent", "dev-1", "--offline"], work)
            self.assertEqual(r_res.returncode, 1)
            self.assertIn("authoritative status", r_res.stderr)

    def test_cas_rollback_preserves_orig_branch_tracking_event_file(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            bare, work = root / "origin.git", root / "work"
            _init_smort_repo(work, bare)
            (work / "tasks/T-001.md").write_text(_task_md("T-001", status="ready", touch_set=["src/**"]), encoding="utf-8")
            _commit(work, "chore: base main")
            _run(["git", "push", "-u", "origin", "main"], work, check=True)

            # Pre-create origin/smort/T-001 so CAS push loses!
            _run(["git", "checkout", "-q", "-b", "smort/T-001"], work, check=True)
            _run(["git", "commit", "-q", "--allow-empty", "-m", "peer claim"], work, check=True)
            _run(["git", "push", "-u", "origin", "smort/T-001"], work, check=True)

            # Create orig_branch `smort/dev` which ALREADY tracks verify/events/T-001.jsonl (unlike main!)
            _run(["git", "checkout", "-q", "-b", "smort/dev", "main"], work, check=True)
            _run(["git", "branch", "-D", "smort/T-001"], work, check=True)
            (work / "verify/events/T-001.jsonl").write_text('{"id":"prior","type":"note"}\n', encoding="utf-8")
            _commit(work, "chore: track event file on smort/dev")

            r_cas = _run([sys.executable, "-B", "scripts/verify/smort-claim", "T-001", "--base", "main", "--agent", "dev-2"], work)
            self.assertEqual(r_cas.returncode, 1)
            self.assertIn("cas_push_lost", r_cas.stderr)
            self.assertEqual(_run(["git", "rev-parse", "--abbrev-ref", "HEAD"], work, check=True).stdout.strip(), "smort/dev")
            self.assertEqual(_run(["git", "status", "--porcelain"], work, check=True).stdout.strip(), "")
            self.assertIn("prior", (work / "verify/events/T-001.jsonl").read_text(encoding="utf-8"))

    def test_park_stale_empty_commit_safety_and_wip_preservation(self):
        with tempfile.TemporaryDirectory() as td:
            work = Path(td) / "work"
            _init_smort_repo(work)
            _commit(work, "chore: base main")
            # Create a stale branch for T-099 whose task file does NOT exist on main (so nothing changes on main when SMORT_NO_EVENTS=1)
            _run(["git", "checkout", "-q", "-b", "smort/T-099", "main"], work, check=True)
            (work / "tasks/T-099.md").write_text(_task_md("T-099", status="claimed", claim="stale-dev"), encoding="utf-8")
            (work / "src/wip.py").write_text("WIP = 1\n", encoding="utf-8")
            old_date = "2020-01-01T00:00:00Z"
            stale_sha = _commit(work, "wip(T-099)", env={"GIT_AUTHOR_DATE": old_date, "GIT_COMMITTER_DATE": old_date})
            _run(["git", "checkout", "-q", "main"], work, check=True)

            r_pk = _run(
                [sys.executable, "-B", "scripts/verify/smort-claim", "--park-stale", "--stale-hours", "1", "--offline", "--execute", "--json"],
                work, env={"SMORT_NO_EVENTS": "1"},
            )
            self.assertEqual(r_pk.returncode, 0, f"--park-stale failed:\n{r_pk.stdout}\n{r_pk.stderr}")
            pj = json.loads(r_pk.stdout)
            self.assertEqual(len(pj["parked"]), 1)
            bref = pj["parked"][0]["backup_ref"]
            self.assertEqual(_run(["git", "rev-parse", bref], work, check=True).stdout.strip(), stale_sha)
            self.assertNotEqual(_run(["git", "rev-parse", "--verify", "--quiet", "refs/heads/smort/T-099"], work).returncode, 0)


class TestGateBriefAudit(unittest.TestCase):
    def test_blocker_alignment_redaction_and_heal_state_display(self):
        with tempfile.TemporaryDirectory() as td:
            work = Path(td) / "work"
            _init_smort_repo(work)
            (work / "src/auth").mkdir(parents=True, exist_ok=True)
            (work / "tasks/T-010.md").write_text(_task_md("T-010", approval="A1", status="ready", touch_set=["src/auth/**"]), encoding="utf-8")
            _commit(work, "chore: base")

            # M0 on smort/dev touches an A1 sensitive path AND a committed .env file -> gate-brief MUST block M0!
            _run(["git", "checkout", "-q", "-b", "smort/dev"], work, check=True)
            (work / "src/auth/sneaky.py").write_text("S = 1\n", encoding="utf-8")
            (work / ".env.prod").write_text("FOO=bar\n", encoding="utf-8")
            # Also add a ci_escalation event (with zero reruns/fixes/reverts) and a secret in heal-policy error test
            now_iso = "2026-12-28T00:00:00Z"
            (work / "verify/events/ci-heal.jsonl").write_text(
                json.dumps({"id": "e1", "ts": now_iso, "type": "ci_escalation", "task": "ci", "ok": False, "rc": 1}) + "\n",
                encoding="utf-8",
            )
            (work / "handoffs/ci-heal-pkt1.md").write_text("# Repair packet\n", encoding="utf-8")
            _commit(work, "feat: sneaky M0")

            # A1 PR with tampered verified_code_hash in its Git Note -> gate-brief MUST exclude M1 from reply_hint!
            _run(["git", "checkout", "-q", "-b", "smort/T-010", "smort/dev"], work, check=True)
            (work / "tasks/T-010.md").write_text(_task_md("T-010", approval="A1", status="awaiting-slot", claim="dev-1", touch_set=["src/auth/**"]), encoding="utf-8")
            (work / "src/auth/ok.py").write_text("OK = 1\n", encoding="utf-8")
            t10_sha = _commit(work, "feat(T-010): auth")
            sec_tok = "ghp_" + "K" * 36
            _write_note(work, t10_sha, {
                "schema": 2, "task": "T-010", "source_sha": t10_sha,
                "verified_code_hash": "0" * 64,  # tampered!
                "approval": "A1", "policy_tier": "T1", "verifier": "rev-1",
                "mode": "different-model", "status": "awaiting-slot", "coverage_rate": 1.0,
                "ac_results": [{"id": "AC-1", "passed": True, "output_snippet": sec_tok}],
            })
            _run(["git", "checkout", "-q", "smort/dev"], work, check=True)

            r_json = _run([sys.executable, "-B", "scripts/verify/gate-brief", "--base", "smort/dev", "--offline", "--json"], work)
            self.assertEqual(r_json.returncode, 0, r_json.stderr)
            self.assertNotIn(sec_tok, r_json.stdout)
            man = json.loads(r_json.stdout)
            m0 = next(m for m in man["merges"] if m["code"] == "M0")
            m1 = next(m for m in man["merges"] if m["code"] == "M1")
            self.assertFalse(m0["verified"])
            self.assertTrue(any(".env" in r for r in m0["blocked_reasons"]), m0)
            self.assertTrue(any("sensitive path" in r for r in m0["blocked_reasons"]), m0)
            self.assertFalse(m1["attested_note"])
            self.assertTrue(any("TAMPERING" in r for r in m1["blocked_reasons"]), m1)

            r_md = _run([sys.executable, "-B", "scripts/verify/gate-brief", "--base", "smort/dev", "--offline"], work)
            self.assertEqual(r_md.returncode, 0, r_md.stderr)
            self.assertIn("`no action needed`", r_md.stdout)
            self.assertIn("repair_packets=1", r_md.stdout)


class TestConflictMatrixAudit(unittest.TestCase):
    def test_status_aware_disjoint_prefilter_dir_rename_stale_suffix_and_non_runtime_edges(self):
        with tempfile.TemporaryDirectory() as td:
            work = Path(td) / "work"
            _init_smort_repo(work)
            # Replace PROJECT-MAP edge with a non-runtime type-only edge + self-edge -> must NOT fire SEMANTIC-RISK!
            (work / "PROJECT-MAP.md").write_text(
                "# PROJECT-MAP\n\n"
                "<!-- PROJECT-MAP:CONSTITUENTS:START -->\n"
                "| ID | Name | Type | Layer | Owner | Status | Source path | Tests |\n"
                "|---|---|---|---|---|---|---|---|\n"
                "| S1.C1 | Alpha | Component | L1 | backend | planned | `src/alpha` | `tests` |\n"
                "| S1.C2 | Beta | Component | L2 | backend | planned | `src/beta` | `tests` |\n"
                "<!-- PROJECT-MAP:CONSTITUENTS:END -->\n\n"
                "<!-- PROJECT-MAP:EDGES:START -->\n"
                "| From | To | Type | Interface | Required |\n"
                "|---|---|---|---|---|\n"
                "| S1.C1 | S1.C2 | type-only | Types | no |\n"
                "| S1.C1 | S1.C1 | import | Self | yes |\n"
                "<!-- PROJECT-MAP:EDGES:END -->\n",
                encoding="utf-8",
            )
            (work / "src/alpha").mkdir(parents=True)
            (work / "src/beta").mkdir(parents=True)
            (work / "src/rdir").mkdir(parents=True)
            (work / "src/alpha/a.py").write_text("A = 1\n", encoding="utf-8")
            (work / "src/beta/b.py").write_text("B = 1\n", encoding="utf-8")
            (work / "src/rdir/x.py").write_text("X = 1\n", encoding="utf-8")
            (work / "tasks/T-001.md").write_text(_task_md("T-001", status="ready"), encoding="utf-8")
            (work / "tasks/T-002.md").write_text(_task_md("T-002", status="ready"), encoding="utf-8")
            (work / "tasks/T-009.md").write_text(_task_md("T-009", status="merged"), encoding="utf-8")
            _commit(work, "chore: base")

            # Two realistic SMORT branches touching tasks/T-nnn.md + verify/events/T-nnn.jsonl + disjoint src/
            _run(["git", "checkout", "-q", "-b", "smort/T-001", "main"], work, check=True)
            (work / "tasks/T-001.md").write_text(_task_md("T-001", status="claimed"), encoding="utf-8")
            (work / "verify/events/T-001.jsonl").write_text('{"id":"1"}\n', encoding="utf-8")
            (work / "src/alpha/a.py").write_text("A = 2\n", encoding="utf-8")
            _commit(work, "feat(T-001)")

            _run(["git", "checkout", "-q", "-b", "smort/T-002", "main"], work, check=True)
            (work / "tasks/T-002.md").write_text(_task_md("T-002", status="claimed"), encoding="utf-8")
            (work / "verify/events/T-002.jsonl").write_text('{"id":"2"}\n', encoding="utf-8")
            (work / "src/beta/b.py").write_text("B = 2\n", encoding="utf-8")
            _commit(work, "feat(T-002)")

            # Stale suffixed branch for already-merged T-009 -> must be skipped!
            _run(["git", "checkout", "-q", "-b", "smort/T-009-fix", "main"], work, check=True)
            (work / "src/alpha/a.py").write_text("A = 999\n", encoding="utf-8")
            _commit(work, "old stale T-009")

            _run(["git", "checkout", "-q", "main"], work, check=True)
            r = _run([sys.executable, "-B", "scripts/verify/conflict-matrix", "--offline", "--no-write", "--json"], work)
            self.assertEqual(r.returncode, 0, r.stderr)
            j = json.loads(r.stdout)
            self.assertEqual(j["branches"], 2, j)
            self.assertEqual(j["not_shown"]["disjoint_pairs_skipped"], 1, j)
            self.assertEqual(j["not_shown"].get("stale_merged_branches_skipped"), 1, j)
            self.assertEqual(j["semantic_risks"], 0, f"docs/self edges triggered false semantic risk: {j}")

            # Directory rename test: branch T-003 moves src/rdir/x.py -> src/moved/x.py, T-004 adds src/rdir/y.py -> MUST NOT skip!
            _run(["git", "checkout", "-q", "-b", "smort/T-003", "main"], work, check=True)
            (work / "src/moved").mkdir()
            (work / "src/rdir/x.py").rename(work / "src/moved/x.py")
            _commit(work, "refactor(T-003): rename rdir")
            _run(["git", "checkout", "-q", "-b", "smort/T-004", "main"], work, check=True)
            (work / "src/rdir/y.py").write_text("Y = 1\n", encoding="utf-8")
            _commit(work, "feat(T-004): add y in rdir")
            _run(["git", "checkout", "-q", "main"], work, check=True)
            r_dr = _run([
                sys.executable, "-B", "scripts/verify/conflict-matrix",
                "--offline", "--no-write", "--branches", "smort/T-003,smort/T-004", "--json",
            ], work)
            j_dr = json.loads(r_dr.stdout)
            self.assertEqual(j_dr["not_shown"]["disjoint_pairs_skipped"], 0, "Directory rename pair must not be skipped!")
            self.assertEqual(j_dr["conflicts"], 1, f"Expected directory rename conflict to be detected: {j_dr}")
            self.assertEqual(r_dr.returncode, 1)

            # Conflict with spaces & tabs in filename parsed accurately from raw -z bytes
            _run(["git", "checkout", "-q", "-b", "smort/T-005", "main"], work, check=True)
            (work / "src/alpha/my file\tname.py").write_text("X = 1\n", encoding="utf-8")
            _commit(work, "feat(T-005): add spaced tab file")
            _run(["git", "checkout", "-q", "-b", "smort/T-006", "main"], work, check=True)
            (work / "src/alpha/my file\tname.py").write_text("X = 2\n", encoding="utf-8")
            _commit(work, "feat(T-006): add conflicting spaced tab file")
            _run(["git", "checkout", "-q", "main"], work, check=True)
            r_sp = _run([
                sys.executable, "-B", "scripts/verify/conflict-matrix",
                "--offline", "--no-write", "--branches", "smort/T-005,smort/T-006", "--json",
            ], work)
            self.assertEqual(r_sp.returncode, 1)
            j_sp = json.loads(r_sp.stdout)
            self.assertEqual(j_sp["textual_conflicts"][0]["files"], ["src/alpha/my file\tname.py"])


class TestSmortUpgradeAudit(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.su = _load_script_module("smort-upgrade")

    def _make_smort_doc(self, ver: str, blocks: list[tuple[str, str, str]]) -> str:
        fence = chr(126) * 4
        parts = [f"smort v27\nRepo template version: `{ver}`\n"]
        for i, (rel, lang, body) in enumerate(blocks, 1):
            inner = (body + "\n") if body else ""
            parts.append(f"### 7.{i} `{rel}`\n\n{fence}{lang}\n{inner}{fence}\n")
        return "\n".join(parts)

    def test_crlf_owner_vs_engine_and_empty_block_and_security_guards(self):
        # 1) parse_smort_blocks handles empty block + json5 tag + CRLF + BOM
        doc = "\ufeff" + self._make_smort_doc("2026-12-28.v1", [
            ("verify/empty.txt", "", ""),
            ("verify/cfg.json", "json5", '{"ok": true}'),
        ]).replace("\n", "\r\n")
        ver, blocks = self.su.parse_smort_blocks(doc)
        self.assertEqual(ver, "2026-12-28.v1")
        self.assertEqual(blocks, [("verify/empty.txt", ""), ("verify/cfg.json", '{"ok": true}\n')])

        with tempfile.TemporaryDirectory() as td:
            work = Path(td) / "work"
            _init_smort_repo(work)
            # Pre-manifest owner template on disk with CRLF matching new template, and CRLF engine script
            owner_txt = "# PRD\nline 1\nline 2\n"
            engine_txt = "#!/usr/bin/env python3\nimport sys\nsys.dont_write_bytecode = True\n"
            (work / "PRD.md").write_bytes(owner_txt.replace("\n", "\r\n").encode("utf-8"))
            (work / "scripts/verify/helper").write_bytes(engine_txt.replace("\n", "\r\n").encode("utf-8"))
            src_md = Path(td) / "smort-new.md"
            src_md.write_text(self._make_smort_doc("2026-12-28.v2", [
                ("PRD.md", "markdown", owner_txt.rstrip("\n")),
                ("scripts/verify/helper", "python3", engine_txt.rstrip("\n")),
            ]), encoding="utf-8")

            r_up = _run([sys.executable, "-B", "scripts/verify/smort-upgrade", "--from", str(src_md), "--execute", "--json"], work)
            self.assertEqual(r_up.returncode, 0, r_up.stderr)
            j = json.loads(r_up.stdout)
            self.assertEqual(j["staged_smort_new"], [], f"CRLF owner template must not stage .smort-new: {j}")
            self.assertIn("scripts/verify/helper", j["upgraded_engine"])
            self.assertNotIn(b"\r\n", (work / "scripts/verify/helper").read_bytes())

            # 2) Symlink at .smort-new target blocked
            (work / "PRD.md").write_text("# Customized owner PRD\n", encoding="utf-8")
            (work / "PRD.md.smort-new").symlink_to(Path(td) / "outside.txt")
            src_v3 = Path(td) / "smort-v3.md"
            src_v3.write_text(self._make_smort_doc("2026-12-28.v3", [
                ("PRD.md", "markdown", "# Updated PRD v3"),
            ]), encoding="utf-8")
            r_sym = _run([sys.executable, "-B", "scripts/verify/smort-upgrade", "--from", str(src_v3), "--execute"], work)
            self.assertEqual(r_sym.returncode, 1)
            self.assertIn("SECURITY BLOCK", r_sym.stderr)
            (work / "PRD.md.smort-new").unlink()

            # 3) Case-insensitive duplicate path blocked
            src_dup = Path(td) / "smort-dup.md"
            src_dup.write_text(self._make_smort_doc("2026-12-28.v4", [
                ("PRD.md", "markdown", "a"),
                ("prd.md", "markdown", "b"),
            ]), encoding="utf-8")
            r_dup = _run([sys.executable, "-B", "scripts/verify/smort-upgrade", "--from", str(src_dup), "--dry-run"], work)
            self.assertEqual(r_dup.returncode, 1)
            self.assertIn("duplicate extraction path", r_dup.stderr)

            # 4) Reserved manifest target blocked
            src_res = Path(td) / "smort-res.md"
            src_res.write_text(self._make_smort_doc("2026-12-28.v4", [
                ("verify/smort-manifest.json", "json", "{}"),
            ]), encoding="utf-8")
            r_res = _run([sys.executable, "-B", "scripts/verify/smort-upgrade", "--from", str(src_res), "--dry-run"], work)
            self.assertEqual(r_res.returncode, 1)
            self.assertIn("SECURITY BLOCK", r_res.stderr)

            # 5) File occupying parent directory blocked before any write
            (work / "blocked_parent").write_text("file", encoding="utf-8")
            src_par = Path(td) / "smort-par.md"
            src_par.write_text(self._make_smort_doc("2026-12-28.v4", [
                ("blocked_parent/child.md", "markdown", "hello"),
            ]), encoding="utf-8")
            r_par = _run([sys.executable, "-B", "scripts/verify/smort-upgrade", "--from", str(src_par), "--dry-run"], work)
            self.assertEqual(r_par.returncode, 1)
            self.assertIn("non-directory parent", r_par.stderr)


if __name__ == "__main__":
    unittest.main(verbosity=2)
