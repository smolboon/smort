#!/usr/bin/env python3
"""Permanent documentation & template parity guard for smort.

Dynamically reads live artifact/script/config counts from `src/manifest.json`
and live suite count + `TPL_VER` from `tests/verify_smort.py`, then enforces:
  1. Zero stale count strings in `src/preamble.md`, `src/files/TASKS.md`, and `README.md`.
  2. Live manifest & suite count parity across all three files (+ extractor parity).
  3. Execution Runtime & Optional Native Accelerators documentation in `README.md`.
  4. Suite-1 static preamble & template invariants on `src/preamble.md` and `src/files/TASKS.md`.
  5. `.github/workflows/ci.yml` live suite count, `focused-tests` (`needs: [verify]`), and `ci-guard` (+ `--diff-base origin/main`) compliance.
  6. `README.md` drift checks (7 triggers, 5-tab dashboard, C23 accel/healing/status/impact/SARIF/signers/fix-safe/MCP CLI) & `claim-check` compliance.
  7. `accel/README.md` parity (no stale `44-Artifact` or `30/30 CI` drift).
"""
from __future__ import annotations

import ast
import json
import re
import subprocess
import sys
from pathlib import Path

sys.dont_write_bytecode = True

REPO_ROOT = Path(__file__).resolve().parent.parent
MANIFEST_PATH = REPO_ROOT / "src" / "manifest.json"
PREAMBLE_PATH = REPO_ROOT / "src" / "preamble.md"
TASKS_PATH = REPO_ROOT / "src" / "files" / "TASKS.md"
README_PATH = REPO_ROOT / "README.md"
ACCEL_README_PATH = REPO_ROOT / "accel" / "README.md"
CI_WORKFLOW_PATH = REPO_ROOT / ".github" / "workflows" / "ci.yml"
CI_GUARD_PATH = REPO_ROOT / "src" / "files" / "scripts" / "verify" / "ci-guard"
CLAIM_CHECK_PATH = REPO_ROOT / "src" / "files" / "scripts" / "verify" / "claim-check"
CLAIMS_RULES_PATH = REPO_ROOT / "src" / "files" / "verify" / "claims.json"
VERIFY_SMORT_PATH = REPO_ROOT / "tests" / "verify_smort.py"

STALE_COUNT_STRINGS = (
    "42 artifacts",
    "27 scripts/lib",
    "`27` scripts/lib",
    "count == 42",
    "29-suite",
    "29 suites",
    "All 22 Python files",
    "23 engine scripts",
    "24 scripts + 3 configs",
    "44 artifacts",
    "29 scripts/lib",
    "`29` scripts/lib",
    "count == 44",
    "30-suite",
    "30 suites",
    "All 28 Python files",
    "28 engine scripts",
    "29 scripts/lib + 3 configs",
)

SUITE1_BANNED_STRINGS = (
    "{{400}}",
    "{{800}}",
    "{{MAX_GATE_LINES}}",
    "{{5}}",
    "{{45}}",
    "{{T2}}",
    "2026-11-25.v10",
    "2026-11-25.v11",
    "2026-11-25.v12",
    "2026-12-01.v13",
    "2026-12-01.v14",
    "2026-12-02.v15",
    "2026-12-03.v16",
    "smort v6",
    "smort v7",
    "smort v8",
    "smort v9",
    "smort v10",
    "smort v11",
    "smort v12",
)

STALE_XREF_RE = re.compile(
    r"(?:AGENTS\.md\s*(?:§|:)(?:5|6\.[1-9]|7|8|9|10|2\.4)|PROGRAM\.md\s*§[2-8])"
)


def load_live_counts() -> dict[str, object]:
    manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    blocks = manifest.get("blocks") or []
    artifact_count = int(manifest["artifact_count"])
    assert artifact_count == len(blocks), (
        f"src/manifest.json artifact_count={artifact_count} != len(blocks)={len(blocks)}"
    )

    scripts_lib = [b for b in blocks if str(b["path"]).startswith("scripts/verify/")]
    python_scripts = [b for b in scripts_lib if b.get("lang") == "python"]
    engine_scripts = [
        b for b in scripts_lib if b["path"] != "scripts/verify/project-checks.sh"
    ]
    configs = [b for b in blocks if str(b["path"]).startswith("verify/")]
    templates = [
        b
        for b in blocks
        if not str(b["path"]).startswith(("scripts/verify/", "verify/"))
    ]

    assert len(templates) + len(scripts_lib) + len(configs) == artifact_count, (
        "Manifest artifact categories do not partition artifact_count"
    )

    vs_src = VERIFY_SMORT_PATH.read_text(encoding="utf-8")
    tree = ast.parse(vs_src, filename=str(VERIFY_SMORT_PATH))
    suite_count: int | None = None
    tpl_ver: str | None = None
    for node in tree.body:
        if isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name) and target.id == "SUITES":
                    assert isinstance(node.value, (ast.List, ast.Tuple)), (
                        "SUITES in tests/verify_smort.py must be a list/tuple literal"
                    )
                    suite_count = len(node.value.elts)
                elif isinstance(target, ast.Name) and target.id == "TPL_VER":
                    assert isinstance(node.value, ast.Constant) and isinstance(
                        node.value.value, str
                    ), "TPL_VER in tests/verify_smort.py must be a string literal"
                    tpl_ver = node.value.value

    assert suite_count is not None and suite_count > 0, (
        "Could not find SUITES list in tests/verify_smort.py"
    )
    assert tpl_ver, "Could not find TPL_VER in tests/verify_smort.py"

    return {
        "artifact_count": artifact_count,
        "scripts_lib_count": len(scripts_lib),
        "python_scripts_count": len(python_scripts),
        "engine_scripts_count": len(engine_scripts),
        "configs_count": len(configs),
        "templates_count": len(templates),
        "suite_count": suite_count,
        "tpl_ver": tpl_ver,
    }


def test_no_stale_count_strings() -> None:
    docs = {
        "src/preamble.md": PREAMBLE_PATH.read_text(encoding="utf-8"),
        "src/files/TASKS.md": TASKS_PATH.read_text(encoding="utf-8"),
        "README.md": README_PATH.read_text(encoding="utf-8"),
    }
    for name, text in docs.items():
        for stale in STALE_COUNT_STRINGS:
            assert stale not in text, f"Stale count string {stale!r} found in {name}"


def test_live_manifest_and_suite_parity() -> None:
    c = load_live_counts()
    n_art = c["artifact_count"]
    n_scr = c["scripts_lib_count"]
    n_py = c["python_scripts_count"]
    n_eng = c["engine_scripts_count"]
    n_cfg = c["configs_count"]
    n_tpl = c["templates_count"]
    n_suites = c["suite_count"]

    preamble = PREAMBLE_PATH.read_text(encoding="utf-8").replace("\r\n", "\n")
    tasks_md = TASKS_PATH.read_text(encoding="utf-8").replace("\r\n", "\n")
    readme = README_PATH.read_text(encoding="utf-8").replace("\r\n", "\n")

    # src/preamble.md live count checks
    for expected in (
        f"assert count == {n_art}",
        f"{n_art} artifacts, {n_scr} scripts/lib",
        f"Extracts {n_art} files",
        f'assert count == {n_art}, f"expected {n_art} blocks, found {{count}}"',
        f"{n_art} artifacts / {n_scr} scripts/lib",
    ):
        assert expected in preamble, f"Missing live count {expected!r} in src/preamble.md"

    # src/files/TASKS.md live count checks
    expected_tasks = f"checks {n_scr} scripts/lib"
    assert expected_tasks in tasks_md, (
        f"Missing live count {expected_tasks!r} in src/files/TASKS.md"
    )

    # README.md live count checks
    for expected in (
        f"self--extracted-{n_art}%20artifacts",
        f"CI%20harness-{n_suites}%20suites",
        f"1 file → {n_art} artifacts",
        f"{n_tpl} templates · {n_scr} scripts/lib · {n_cfg} configs",
        f"**{n_suites}/{n_suites} suites**",
        f'assert count == {n_art}, f"expected {n_art} blocks, found {{count}}"',
        f"**{n_art} artifacts** (`{n_scr}` scripts/lib)",
        f"{n_suites}-suite cross-platform CI harness",
        f"All {n_py} Python files",
        f"All {n_art} Self-Extracted Artifacts",
        f"({n_tpl} Templates · {n_scr} Scripts/Lib · {n_cfg} Configs)",
        f"#### Templates ({n_tpl})",
        f"#### Shared Core & Executable Scripts ({n_scr})",
        f"atomically upgrades {n_eng} engine scripts/lib",
        f"{n_scr} scripts/lib + {n_cfg} configs",
        f"{n_tpl} Repo Templates",
        f"{n_scr} Scripts/Lib & {n_cfg} Configs",
        f"**{n_suites}-suite**",
        f"Zero-dependency {n_suites}-suite",
    ):
        assert expected in readme, f"Missing live count {expected!r} in README.md"

    # Extractor parity between src/preamble.md §4.1 and README.md Option 2
    m_pre = re.search(r"### 4\.1 .*?```bash\n(SMORT_FILE=.*?\nPY)\n```", preamble, re.S)
    m_rm = re.search(r"(SMORT_FILE=.*?\nPY)\n\n# 3\.", readme, re.S)
    assert m_pre and m_rm, "Could not locate §4.1 / README Option 2 extractor blocks"
    assert m_pre.group(1) == m_rm.group(1), (
        "src/preamble.md §4.1 and README.md Option 2 extractors diverged"
    )


def test_readme_execution_runtime_and_accelerators_docs() -> None:
    readme = README_PATH.read_text(encoding="utf-8")
    for required_token in (
        "Execution Runtime",
        "Optional Native Accelerators",
        "Python 3",
        "SQLite",
        "FTS5",
        "executemany",
        "smort mcp",
        "FTLC",
        "C23",
        "accel/smort_accel.c",
        "Blood",
        "accel/blood_spike.blood",
        "xerj",
        "tree-sitter",
        "--accel",
        "SMORT_ACCEL",
        "smort bench",
    ):
        assert required_token in readme, (
            f"README.md missing Execution Runtime / Accelerator documentation token: {required_token!r}"
        )


def test_suite1_static_preamble_and_tasks_invariants() -> None:
    c = load_live_counts()
    tpl_ver = str(c["tpl_ver"])
    preamble = PREAMBLE_PATH.read_text(encoding="utf-8").replace("\r\n", "\n")
    tasks_md = TASKS_PATH.read_text(encoding="utf-8").replace("\r\n", "\n")

    # Stop marker and top-of-file directive invariants
    stop_marker = "\n<!-- SMORT-STOP-READING-HERE -->\n"
    assert stop_marker in preamble, "Missing <!-- SMORT-STOP-READING-HERE --> in src/preamble.md"
    assert "TOKEN-BUDGET DIRECTIVE — STOP READING AT" in preamble[:1500], (
        "TOKEN-BUDGET DIRECTIVE must appear within first 1500 chars of src/preamble.md"
    )

    head = preamble[: preamble.index(stop_marker)]
    assert len(head.encode("utf-8")) > 0, "Empty read-first head in src/preamble.md"

    idx_router = head.find("MODE ROUTER")
    idx_budget = head.find("TOKEN-BUDGET DIRECTIVE")
    assert idx_router >= 0 and idx_budget >= 0 and idx_router < idx_budget, (
        "MODE ROUTER must appear before TOKEN-BUDGET DIRECTIVE in src/preamble.md"
    )

    assert "never downgrade" in head.lower(), "Missing 'never downgrade' in src/preamble.md head"
    assert "Upgrade notes" in head, "Missing 'Upgrade notes' in src/preamble.md head"
    assert "YYYY-MM-DD.vN" in head, "Missing 'YYYY-MM-DD.vN' in src/preamble.md head"
    assert "has no byte ceiling" in head, "Missing 'has no byte ceiling' in src/preamble.md head"
    assert "Repo edition: v13" in head, "Missing 'Repo edition: v13' in src/preamble.md head"
    assert f"Repo template version: {tpl_ver}" in head, (
        f"Missing 'Repo template version: {tpl_ver}' in src/preamble.md head"
    )

    # Outer fence safety
    raw_fence = "~" * 4
    assert not re.search(rf"^{raw_fence}", preamble, re.M), (
        "src/preamble.md must not contain line-leading raw four-tilde fences"
    )
    assert raw_fence not in tasks_md, (
        "src/files/TASKS.md must never contain raw four consecutive tildes"
    )

    # Banned stale strings & stale cross-references (Suite 1)
    for label, text in (("src/preamble.md", preamble), ("src/files/TASKS.md", tasks_md)):
        for bad in SUITE1_BANNED_STRINGS:
            assert bad not in text, f"Banned stale string {bad!r} found in {label}"
        xref_hits = STALE_XREF_RE.findall(text)
        assert not xref_hits, f"Stale cross-reference(s) {xref_hits} found in {label}"


def test_ci_workflow_parity_and_ci_guard() -> None:
    c = load_live_counts()
    n_suites = c["suite_count"]
    ci_yml = CI_WORKFLOW_PATH.read_text(encoding="utf-8").replace("\r\n", "\n")

    assert f"{n_suites}-suite" in ci_yml, (
        f".github/workflows/ci.yml missing live '{n_suites}-suite' reference"
    )
    assert "30-suite" not in ci_yml, (
        "Stale '30-suite' reference found in .github/workflows/ci.yml"
    )
    for required in (
        "focused-tests:",
        "tests/test_*.py",
        "ci-guard --self-test",
        "claim-check --self-test",
        "__pycache__",
    ):
        assert required in ci_yml, (
            f".github/workflows/ci.yml missing required token {required!r}"
        )

    # Ensure focused-tests serializes after verify to cap peak concurrent macos-latest runners at 1
    m_focused = re.search(
        r"^  focused-tests:[ \t]*(?:#[^\n]*)?\n(.*?)(?=^  [A-Za-z_][A-Za-z0-9_.-]*:[ \t]*(?:#[^\n]*)?$|\Z)",
        ci_yml,
        re.M | re.S,
    )
    assert m_focused, ".github/workflows/ci.yml missing `focused-tests:` job block"
    focused_block = m_focused.group(1)
    assert re.search(
        r"^[ \t]+needs:[ \t]*\[[ \t]*verify[ \t]*\][ \t]*(?:#[^\n]*)?$",
        focused_block,
        re.M,
    ), (
        ".github/workflows/ci.yml `focused-tests` job must declare `needs: [verify]` "
        "to prevent macOS concurrent-runner queue starvation"
    )

    res = subprocess.run(
        [
            sys.executable,
            "-B",
            str(CI_GUARD_PATH),
            "--dir",
            str(REPO_ROOT / ".github" / "workflows"),
            "--require-workflows",
            "--max-timeout",
            "20",
        ],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
    )
    assert res.returncode == 0, (
        f"ci-guard failed on .github/workflows (rc={res.returncode}):\n{res.stdout}\n{res.stderr}"
    )

    # Anti-weakening diff guard against origin/main when the remote-tracking ref exists
    has_origin_main = (
        subprocess.run(
            ["git", "rev-parse", "--verify", "--quiet", "origin/main"],
            cwd=str(REPO_ROOT),
            capture_output=True,
            text=True,
        ).returncode
        == 0
    )
    if has_origin_main:
        res_diff = subprocess.run(
            [
                sys.executable,
                "-B",
                str(CI_GUARD_PATH),
                "--dir",
                ".github/workflows",
                "--diff-base",
                "origin/main",
                "--max-timeout",
                "20",
            ],
            cwd=str(REPO_ROOT),
            capture_output=True,
            text=True,
        )
        assert res_diff.returncode == 0, (
            f"ci-guard --diff-base origin/main failed (rc={res_diff.returncode}):\n"
            f"{res_diff.stdout}\n{res_diff.stderr}"
        )


def test_readme_drift_and_claim_check() -> None:
    readme = README_PATH.read_text(encoding="utf-8").replace("\r\n", "\n")
    for stale in (
        "5 triggers",
        "all 5 `TASKS.md §8` triggers",
        "4-tab",
        "18.4×–20.0×",
    ):
        assert stale not in readme, f"Stale README.md token {stale!r} still present"

    for required in (
        "7 triggers",
        "5-tab",
        "32.6×",
        "smort accel",
        "init-workflow",
        "drill",
        "focused-tests",
        "smort status",
        "smort impact",
        "--sarif",
        "--init-signers",
        "--inspect-note",
        "--fix-safe",
        "--write-mcp",
        "batch-strip",
    ):
        assert required in readme, f"README.md missing expected token {required!r}"

    res = subprocess.run(
        [
            sys.executable,
            "-B",
            str(CLAIM_CHECK_PATH),
            "--rules",
            str(CLAIMS_RULES_PATH),
            "README.md",
            "--allow-dirty",
        ],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
    )
    assert res.returncode == 0, (
        f"claim-check failed on README.md (rc={res.returncode}):\n{res.stdout}\n{res.stderr}"
    )
    assert "0 warning(s)" in res.stdout, (
        f"claim-check reported warnings on README.md:\n{res.stdout}\n{res.stderr}"
    )


def test_accel_readme_parity() -> None:
    accel_readme = ACCEL_README_PATH.read_text(encoding="utf-8").replace("\r\n", "\n")
    for stale in (
        "44-Artifact",
        "44-artifact",
        "44 artifacts",
        "30/30 CI",
    ):
        assert stale not in accel_readme, (
            f"Stale count string {stale!r} found in accel/README.md"
        )


CHECKS = (
    ("No stale count strings across preamble, TASKS.md, and README.md", test_no_stale_count_strings),
    ("Live manifest & suite count parity (+ §4.1/README extractor parity)", test_live_manifest_and_suite_parity),
    ("README Execution Runtime & Optional Native Accelerators section", test_readme_execution_runtime_and_accelerators_docs),
    ("Suite-1 static preamble & TASKS.md invariants", test_suite1_static_preamble_and_tasks_invariants),
    ("CI workflow suite count, focused-tests job & ci-guard compliance", test_ci_workflow_parity_and_ci_guard),
    ("README drift guards (7 triggers, 5-tab dashboard, accel/heal CLI) & claim-check", test_readme_drift_and_claim_check),
    ("accel/README.md parity (no stale 44-Artifact / 30/30 CI references)", test_accel_readme_parity),
)


def main() -> int:
    counts = load_live_counts()
    passed = 0
    failed = 0
    for label, fn in CHECKS:
        try:
            fn()
            print(f"[PASS] {label}")
            passed += 1
        except Exception as exc:
            print(f"[FAIL] {label}: {exc}", file=sys.stderr)
            failed += 1
    print(
        f"\nDocs parity summary: {passed}/{len(CHECKS)} checks passed, {failed} failed "
        f"(manifest: {counts['artifact_count']} artifacts = {counts['templates_count']} templates + "
        f"{counts['scripts_lib_count']} scripts/lib [{counts['python_scripts_count']} Python] + "
        f"{counts['configs_count']} configs; harness: {counts['suite_count']} suites; tpl: {counts['tpl_ver']})."
    )
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
