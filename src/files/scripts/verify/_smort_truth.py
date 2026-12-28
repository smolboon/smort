#!/usr/bin/env python3
"""Zero-dependency Living Codebase Appendix, dynamic progress rollup, batched commit-freshness truth
overlay, flaky quarantine, contract invalidation & SPDX License Wall for smort.
Re-exported via _smort_lib.py so all scripts keep stable `import _smort_lib as S` compatibility."""
from __future__ import annotations
import datetime, json, os, posixpath, re, subprocess, sys
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
from _smort_lib import (
    ATTEST_NOTES_REF,
    META_PREFIXES,
    TASK_STAGE_WEIGHTS,
    _GIT_MEMO_MISS,
    _GIT_SHOW_MAX_CACHE_CHARS,
    _git_cache_enabled,
    _git_memo_get,
    _git_memo_set,
    _git_state_sig,
    _has_local_symlink_escape,
    as_list,
    batch_git_cat_files,
    decision_status,
    detect_maturity_target,
    file_to_leaf,
    find_existing_code_index_path,
    git_diff_names,
    git_show_text,
    inspect_live_task_branches,
    load_constituent_leaves,
    load_events,
    load_tasks_from_ref,
    norm_rel_path,
    parse_findings_block,
    parse_fm,
    patterns_overlap,
    redact_secrets,
    ref_exists,
    resolve_base_ref,
    rev_sha,
    split_md_row,
    unquote_git_path,
)

def _load_ref_task_snapshot(ref: str) -> tuple[list[tuple[str, str]], list[tuple[str, str]], int]:
    """Memoized single-pass read of tasks/T-*.md, tasks/archive/T-*.md, and draft count on a Git ref."""
    if not ref or not isinstance(ref, str):
        return [], [], 0
    cwd = os.getcwd()
    cached = _git_memo_get("_truth_ref_tasks", (ref,), cwd=cwd)
    if cached is not _GIT_MEMO_MISS and isinstance(cached, tuple) and len(cached) == 3:
        return list(cached[0]), list(cached[1]), int(cached[2])
    sig_before = _git_state_sig(cwd) if _git_cache_enabled() else _GIT_MEMO_MISS
    ls = subprocess.run(["git", "-c", "core.quotepath=false", "ls-tree", "-r", "--name-only", "-z", ref, "tasks/"], capture_output=True)
    active_paths: list[str] = []
    arch_paths: list[str] = []
    draft_inbox = 0
    if ls.returncode == 0:
        for raw in ls.stdout.split(b"\0"):
            if not raw:
                continue
            p = raw.decode("utf-8", errors="replace")
            if re.match(r"^tasks/T-[^/]+\.md$", p):
                active_paths.append(p)
            elif re.match(r"^tasks/archive/T-[^/]+\.md$", p):
                arch_paths.append(p)
            elif re.match(r"^tasks/draft-[^/]+\.md$", p):
                draft_inbox += 1
    active_sorted = sorted(active_paths)
    arch_sorted = sorted(arch_paths)
    blobs = batch_git_cat_files([f"{ref}:{p}" for p in active_sorted + arch_sorted]) if (active_sorted or arch_sorted) else {}
    active_items = [(p, blobs.get(f"{ref}:{p}", "")) for p in active_sorted]
    arch_items = [(p, blobs.get(f"{ref}:{p}", "")) for p in arch_sorted]
    _git_memo_set("_truth_ref_tasks", (ref,), (tuple(active_items), tuple(arch_items), draft_inbox), cwd=cwd, expected_sig=sig_before)
    return active_items, arch_items, draft_inbox

def _derived_rollup_status(merged_done: int, built_done: int, total: int, in_prog: int) -> str:
    if total <= 0:
        return "planned"
    if merged_done >= total:
        return "verified"
    if built_done >= total:
        return "built"
    if built_done > 0 or in_prog > 0:
        return "in-progress"
    return "planned"

def compute_dynamic_progress(
    base: str = "",
    live: bool = True,
    offline: bool = False,
    events_dir: Path | None = None,
    use_working_tree: bool | None = None,
) -> dict:
    """Bottom-up dynamic progress rollup: Tasks -> Constituents -> Features + deduplicated 7d event velocity/ROI."""
    if use_working_tree is None:
        use_working_tree = (base == "" and not live)
    resolved_base = base
    if not resolved_base:
        try:
            resolved_base = resolve_base_ref("", for_new_task=True, allow_head_fallback=True)
        except ValueError:
            resolved_base = ""
    tasks: dict[str, dict] = {}
    archived: set[str] = set()
    archived_tasks: dict[str, dict] = {}
    use_base = (not use_working_tree) and bool(resolved_base and resolved_base != "HEAD" and rev_sha(resolved_base) and rev_sha(resolved_base) != rev_sha("HEAD"))
    draft_inbox = 0
    if use_base:
        active_items, arch_items, draft_inbox = _load_ref_task_snapshot(resolved_base)
        for p, txt in active_items:
            if not txt:
                continue
            d = parse_fm(txt, f"{resolved_base}:{p}", require=False)
            tid = str(d.get("id") or "").strip()
            if tid:
                tasks[tid] = d
        for p, txt in arch_items:
            if not txt:
                continue
            afm = parse_fm(txt, f"{resolved_base}:{p}", require=False)
            aid = str(afm.get("id") or "").strip()
            if aid:
                archived.add(aid)
                orig_st = str(afm.get("status") or "").strip().lower()
                if orig_st != "rejected":
                    afm["status"] = "archived"
                archived_tasks[aid] = afm
    else:
        if Path("tasks").is_dir():
            for p in sorted(Path("tasks").glob("T-*.md")):
                if p.is_file():
                    fm = parse_fm(p.read_text(encoding="utf-8", errors="replace"))
                    tid = str(fm.get("id") or "").strip()
                    if tid:
                        tasks[tid] = fm
            draft_inbox = len([p for p in Path("tasks").glob("draft-*.md") if p.is_file()])
        if Path("tasks/archive").is_dir():
            for p in sorted(Path("tasks/archive").glob("T-*.md")):
                if p.is_file():
                    afm = parse_fm(p.read_text(encoding="utf-8", errors="replace"))
                    aid = str(afm.get("id") or "").strip()
                    if aid:
                        archived.add(aid)
                        orig_st = str(afm.get("status") or "").strip().lower()
                        if orig_st != "rejected":
                            afm["status"] = "archived"
                        archived_tasks[aid] = afm

    if live and resolved_base:
        for m in inspect_live_task_branches(resolved_base, with_diff_files=False, with_diff_lines=False, local_only=offline):
            tid = m["tid"]
            if m.get("merged_into_base") or tid in archived:
                continue
            bt = tasks.get(tid)
            if bt and str(bt.get("status", "")).lower() in ("merged", "staged", "archived", "rejected"):
                continue
            if m.get("blob"):
                br_fm = parse_fm(m["blob"])
                br_st = str(br_fm.get("status", "")).strip().lower()
                if bt:
                    if br_st in ("claimed", "in-progress", "in-review", "verified", "awaiting-slot", "blocked", "parked"):
                        tasks[tid] = {**bt, "status": br_st}
                elif br_st and br_st not in ("merged", "staged", "archived"):
                    tasks[tid] = br_fm

    all_tasks = {**archived_tasks, **tasks}
    stage_counts: dict[str, int] = {}
    for t in tasks.values():
        st = str(t.get("status", "draft")).strip().lower() or "draft"
        stage_counts[st] = stage_counts.get(st, 0) + 1
    stage_counts["archived"] = len(archived)

    leaves, _, feats, _ = load_constituent_leaves(ref=resolved_base if use_base else "")
    const_prog: dict[str, dict] = {}
    for cid, c in leaves.items():
        linked = [
            t for t in all_tasks.values()
            if cid in as_list(t.get("constituents")) and str(t.get("status", "")).strip().lower() != "rejected"
        ]
        weights = [TASK_STAGE_WEIGHTS.get(str(t.get("status", "")).strip().lower(), 0.0) for t in linked]
        merged_done = sum(1 for t in linked if str(t.get("status", "")).strip().lower() in ("merged", "archived"))
        done = sum(1 for t in linked if str(t.get("status", "")).strip().lower() in ("merged", "staged", "archived"))
        built_done = sum(1 for t in linked if str(t.get("status", "")).strip().lower() in ("verified", "awaiting-slot", "staged", "merged", "archived"))
        in_prog = sum(1 for t in linked if str(t.get("status", "")).strip().lower() in ("claimed", "in-progress", "in-review", "verified", "awaiting-slot", "staged"))
        decl_raw = str(c.get("Status", "planned")).strip().lower()
        decl = decl_raw.split()[0] if decl_raw else "planned"
        wpct = int(round((sum(weights) / len(weights)) * 100)) if weights else (100 if decl == "verified" else (75 if decl == "built" else (35 if decl == "in-progress" else 0)))
        derived = _derived_rollup_status(merged_done, built_done, len(linked), in_prog) if linked else decl
        const_prog[cid] = {
            "declared_status": decl,
            "derived_status": derived,
            "status_drift": bool(linked) and derived != decl and decl != "deprecated",
            "tasks_total": len(linked),
            "tasks_done": done,
            "weighted_pct": wpct,
        }

    feat_prog: dict[str, dict] = {}
    must_total, must_verified, must_weight_sum = 0, 0, 0.0
    for f in feats:
        fid = str(f.get("Feature", "")).strip()
        if not fid or fid.startswith("{{"):
            continue
        moscow = str(f.get("MoSCoW", "")).strip()
        decl_raw = str(f.get("Status", "planned")).strip().lower()
        decl = decl_raw.split()[0] if decl_raw else "planned"
        f_consts = [
            tok.strip("`") for tok in re.split(r"[,;\s]+", str(f.get("Constituents", "")))
            if tok.strip().strip("`") in const_prog
        ]
        linked = [
            t for t in all_tasks.values()
            if str(t.get("feature", "")).strip() == fid and str(t.get("status", "")).strip().lower() != "rejected"
        ]
        weights = [TASK_STAGE_WEIGHTS.get(str(t.get("status", "")).strip().lower(), 0.0) for t in linked]
        merged_done = sum(1 for t in linked if str(t.get("status", "")).strip().lower() in ("merged", "archived"))
        done = sum(1 for t in linked if str(t.get("status", "")).strip().lower() in ("merged", "staged", "archived"))
        built_done = sum(1 for t in linked if str(t.get("status", "")).strip().lower() in ("verified", "awaiting-slot", "staged", "merged", "archived"))
        in_prog = sum(1 for t in linked if str(t.get("status", "")).strip().lower() in ("claimed", "in-progress", "in-review", "verified", "awaiting-slot", "staged"))
        all_consts_verified = all(
            const_prog[fc]["derived_status"] == "verified" or const_prog[fc]["declared_status"] == "verified"
            for fc in f_consts
        ) if f_consts else True
        all_consts_built = all(
            const_prog[fc]["derived_status"] in ("built", "verified") or const_prog[fc]["declared_status"] in ("built", "verified")
            for fc in f_consts
        ) if f_consts else True
        if linked:
            task_derived = _derived_rollup_status(merged_done, built_done, len(linked), in_prog)
            if f_consts:
                covered_consts = {c_id for t in linked for c_id in as_list(t.get("constituents")) if c_id in f_consts}
                uncovered_unverified = [
                    fc for fc in f_consts
                    if fc not in covered_consts and const_prog[fc]["derived_status"] != "verified" and const_prog[fc]["declared_status"] != "verified"
                ]
                if uncovered_unverified:
                    wpct = int(round(sum(const_prog[fc]["weighted_pct"] for fc in f_consts) / len(f_consts)))
                    derived = "built" if (task_derived in ("built", "verified") and all_consts_built) else ("in-progress" if (wpct > 0 or in_prog > 0) else "planned")
                else:
                    wpct = int(round((sum(weights) / len(weights)) * 100))
                    derived = task_derived
            else:
                wpct = int(round((sum(weights) / len(weights)) * 100))
                derived = task_derived
        elif f_consts:
            wpct = int(round(sum(const_prog[fc]["weighted_pct"] for fc in f_consts) / len(f_consts)))
            if all_consts_verified:
                derived = "verified"
            elif all_consts_built:
                derived = "built"
            elif wpct > 0 or any(const_prog[fc]["derived_status"] == "in-progress" for fc in f_consts):
                derived = "in-progress"
            else:
                derived = decl
        else:
            wpct = 100 if decl == "verified" else (75 if decl == "built" else (35 if decl == "in-progress" else 0))
            derived = decl
        is_verified = (decl == "verified") or (bool(linked) and merged_done == len(linked) and all_consts_verified) or (not linked and bool(f_consts) and all_consts_verified)
        feat_prog[fid] = {
            "name": str(f.get("Name", "")).strip(),
            "moscow": moscow,
            "declared_status": decl,
            "derived_status": derived,
            "status_drift": (bool(linked) or bool(f_consts)) and derived != decl and decl != "deprecated",
            "tasks_total": len(linked),
            "tasks_done": done,
            "weighted_pct": wpct,
        }
        if moscow.lower() == "must":
            must_total += 1
            if is_verified:
                must_verified += 1
            must_weight_sum += wpct / 100.0

    evs = load_events(since_days=7.0, ref=resolved_base if use_base else "", include_local_log=not use_base, events_dir=events_dir)
    gate_evs = [e for e in evs if e.get("type") == "gate_run"]
    gate_runs = len(gate_evs)
    gate_catches = sum(1 for e in gate_evs if not e.get("ok"))
    first_pass_by_key: dict[tuple[str, str], bool] = {}
    for e in gate_evs:
        tk = str(e.get("task") or "").strip().upper()
        sha_k = str(e.get("sha") or "").strip() or str(e.get("id") or "")
        k = (tk, sha_k)
        if k not in first_pass_by_key:
            first_pass_by_key[k] = bool(e.get("ok"))
    fp_total = len(first_pass_by_key)
    fp_ok = sum(1 for ok_v in first_pass_by_key.values() if ok_v)

    merged_evs = [e for e in evs if e.get("type") in ("task_merged", "task_staged", "slot_applied") and e.get("ok") is True]
    shipped_by_key: dict[tuple[str, str], bool] = {}
    for e in merged_evs:
        tk = str(e.get("task") or "").strip().upper() or str(e.get("id") or "")
        ex = e.get("extra") if isinstance(e.get("extra"), dict) else {}
        appr = str(ex.get("approval", "")).strip().upper()
        if appr not in ("A0", "A1"):
            appr = "A0" if e.get("type") == "task_staged" else "A1"
        shipped_by_key[(tk, appr)] = True
    a0_n = sum(1 for (_tk, appr) in shipped_by_key if appr == "A0")
    a1_n = sum(1 for (_tk, appr) in shipped_by_key if appr == "A1")
    tot_shipped = a0_n + a1_n

    return {
        "base": resolved_base,
        "maturity_target": detect_maturity_target(ref=resolved_base if use_base else ""),
        "tasks": {
            "active_total": len(tasks),
            "archived_total": len(archived),
            "draft_inbox": draft_inbox,
            "by_stage": stage_counts,
        },
        "constituents": const_prog,
        "features": feat_prog,
        "must_summary": {
            "verified": must_verified,
            "total": must_total,
            "strict_pct": int(round((must_verified / must_total) * 100)) if must_total else 0,
            "weighted_pct": int(round((must_weight_sum / must_total) * 100)) if must_total else 0,
        },
        "velocity_7d": {
            "events_total": len(evs),
            "gate_runs": gate_runs,
            "gate_catches": gate_catches,
            "gate_first_pass_pct": int(round((fp_ok / fp_total) * 100)) if fp_total else 0,
            "a0_shipped": a0_n,
            "a1_shipped": a1_n,
            "a0_autonomy_pct": int(round((a0_n / tot_shipped) * 100)) if tot_shipped else 0,
        },
    }

def check_contract_invalidation(
    note_base_sha: str,
    target_sha: str,
    changed_files: list[str],
    code_index_path: str | Path = "verify/code-index.json",
) -> dict:
    """Detect whether base movement between note_base_sha..target_sha invalidates an attestation via contract_only tasks or code-index deps."""
    n_sha = rev_sha(note_base_sha) if note_base_sha else ""
    t_sha = rev_sha(target_sha) if target_sha else ""
    if not n_sha or not t_sha or n_sha == t_sha:
        return {"invalidated": False, "reasons": [], "base_changed_files": []}
    base_changed, err = git_diff_names(n_sha, t_sha, three_dot=False)
    if err:
        return {"invalidated": True, "reasons": [f"unable to inspect base delta {n_sha[:12]}..{t_sha[:12]}: {err}"], "base_changed_files": []}
    reasons: list[str] = []
    # 1. Check whether any contract_only: true task landed on target_sha
    task_paths = [p for p in base_changed if re.match(r"^tasks/(?:archive/)?T-\d+.*\.md$", p)]
    if task_paths:
        blobs = batch_git_cat_files([f"{t_sha}:{p}" for p in task_paths])
        for p in task_paths:
            fm = parse_fm(blobs.get(f"{t_sha}:{p}", ""), require=False)
            if str(fm.get("contract_only", "")).strip().lower() == "true":
                reasons.append(f"contract_only task landed on base: {fm.get('id') or p}")
    pr_non_meta = {norm_rel_path(p) for p in (changed_files or []) if norm_rel_path(p) and not norm_rel_path(p).startswith(META_PREFIXES)}
    base_non_meta = {norm_rel_path(p) for p in base_changed if norm_rel_path(p) and not norm_rel_path(p).startswith(META_PREFIXES)}
    # 2. Direct file overlap
    direct = sorted(pr_non_meta & base_non_meta)
    if direct:
        reasons.append(f"base modified file(s) also touched by PR: {', '.join(direct[:5])}")
    # 3. Forward & reverse dependency intersection via verify/code-index.json
    idx_p = Path(code_index_path)
    if not idx_p.is_file() and str(code_index_path) == "verify/code-index.json":
        found_idx = find_existing_code_index_path()
        if found_idx is not None:
            idx_p = found_idx
    if pr_non_meta and base_non_meta and idx_p.is_file() and not idx_p.is_symlink():
        try:
            idx_data = json.loads(idx_p.read_text(encoding="utf-8"))
            edges = idx_data.get("edges") if isinstance(idx_data, dict) else []
            fwd: dict[str, set[str]] = {}
            rev: dict[str, set[str]] = {}
            for e in edges or []:
                if not isinstance(e, dict):
                    continue
                src = norm_rel_path(str(e.get("source") or ""))
                dst = norm_rel_path(str(e.get("target") or ""))
                if src and dst:
                    fwd.setdefault(src, set()).add(dst)
                    rev.setdefault(dst, set()).add(src)
            def _bfs(seeds: set[str], adj: dict[str, set[str]]) -> set[str]:
                seen_n: set[str] = set()
                frontier = list(seeds)
                while frontier:
                    cur = frontier.pop()
                    for nxt in adj.get(cur, ()):
                        if nxt not in seen_n:
                            seen_n.add(nxt)
                            frontier.append(nxt)
                return seen_n
            pr_fwd = _bfs(pr_non_meta, fwd)
            pr_rev = _bfs(pr_non_meta, rev)
            hit_deps = sorted(base_non_meta & ((pr_fwd | pr_rev) - pr_non_meta))
            if hit_deps:
                reasons.append(f"base modified code-index dependency/dependent of PR: {', '.join(hit_deps[:5])}")
        except Exception:
            hit_deps = []
    return {"invalidated": bool(reasons), "reasons": reasons, "base_changed_files": base_changed}

def check_flaky_quarantine(
    path: str | Path = "verify/flaky.json",
    base_ref: str = "",
    today: datetime.date | None = None,
) -> tuple[list[dict], list[str]]:
    """Validate time-boxed flaky test quarantine ledger (verify/flaky.json); fail closed on symlinks, bad schema, or expired entries."""
    rel = norm_rel_path(str(path))
    p = Path(path)
    if _has_local_symlink_escape(p):
        return [], [f"{rel}: symlink forbidden"]
    raw_text = ""
    if isinstance(base_ref, str) and base_ref:
        if not ref_exists(base_ref):
            return [], [f"{rel}: invalid base ref '{base_ref}'"]
        raw_text = git_show_text(base_ref, rel)
        if not raw_text:
            cached_has = _git_memo_get("git_ls_tree_has", (base_ref, rel))
            if cached_has is True:
                return [], [f"{rel}: empty flaky quarantine file"]
            ref_differs = rev_sha(base_ref) != rev_sha("HEAD")
            if cached_has is _GIT_MEMO_MISS and ref_differs and git_ls_tree_has(base_ref, rel):
                return [], [f"{rel}: empty flaky quarantine file"]
            if p.is_file():
                if ref_differs:
                    return [], [f"{rel}: untrusted branch-only flaky quarantine (must exist on {base_ref})"]
                raw_text = p.read_text(encoding="utf-8", errors="replace")
            else:
                return [], []
    else:
        if not p.is_file():
            return [], []
        try:
            raw_text = p.read_text(encoding="utf-8")
        except OSError as exc:
            return [], [f"{rel}: unable to read ({exc})"]
    if not raw_text.strip():
        return [], [f"{rel}: empty flaky quarantine file"]
    def _no_nan(tok: str):
        raise ValueError(f"non-standard JSON constant {tok!r} forbidden")
    try:
        data = json.loads(raw_text, parse_constant=_no_nan)
    except Exception as exc:
        return [], [f"{rel}: invalid JSON ({exc})"]
    if isinstance(data, list):
        entries = data
    elif isinstance(data, dict):
        entries = data.get("quarantined") if "quarantined" in data else data.get("entries")
        if not isinstance(entries, list):
            return [], [f"{rel}: must be a JSON list or object with 'quarantined'/'entries' list"]
    else:
        return [], [f"{rel}: root must be a JSON list or object"]
    today_d = today or datetime.datetime.now(datetime.timezone.utc).date()
    active: list[dict] = []
    errors: list[str] = []
    for i, ent in enumerate(entries):
        if not isinstance(ent, dict):
            errors.append(f"{rel}: entry #{i} must be a JSON object")
            continue
        test_name = str(ent.get("test") or ent.get("id") or "").strip()
        task_id = str(ent.get("task") or "").strip()
        exp_str = str(ent.get("expires") or "").strip()
        if not test_name:
            errors.append(f"{rel}: entry #{i} missing non-empty 'test'")
            continue
        if not re.fullmatch(r"T-0*[1-9]\d*", task_id):
            errors.append(f"{rel}: entry #{i} ({test_name}) must link a valid tracking task 'T-nnn', got {task_id!r}")
            continue
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", exp_str):
            errors.append(f"{rel}: entry #{i} ({test_name}) invalid 'expires' date {exp_str!r} (expected YYYY-MM-DD)")
            continue
        try:
            exp_d = datetime.date.fromisoformat(exp_str)
        except ValueError:
            errors.append(f"{rel}: entry #{i} ({test_name}) invalid calendar date {exp_str!r}")
            continue
        if exp_d < today_d:
            errors.append(f"{rel}: expired flaky quarantine entry ({test_name}, {task_id}) expired on {exp_str}")
            continue
        active.append({
            "test": test_name,
            "task": task_id,
            "expires": exp_str,
            "reason": str(ent.get("reason") or "").strip(),
        })
    return active, errors

_LICENSE_PATTERNS: list[tuple[str, str, re.Pattern]] = [
    ("AGPL-3.0", "copyleft", re.compile(r"\bGNU\s+AFFERO\s+GENERAL\s+PUBLIC\s+LICENSE\b|\bAGPL[-\s]?v?3(?:\.0)?\b", re.I)),
    ("GPL-3.0", "copyleft", re.compile(r"\bGNU\s+GENERAL\s+PUBLIC\s+LICENSE\b[\s\S]{0,80}\b3(?:\.0)?\b|\bGPL[-\s]?v?3(?:\.0)?\b", re.I)),
    ("GPL-2.0", "copyleft", re.compile(r"\bGNU\s+GENERAL\s+PUBLIC\s+LICENSE\b[\s\S]{0,80}\b2(?:\.0)?\b|\bGPL[-\s]?v?2(?:\.0)?\b", re.I)),
    ("SSPL-1.0", "copyleft", re.compile(r"\bSERVER\s+SIDE\s+PUBLIC\s+LICENSE\b|\bSSPL[-\s]?v?1(?:\.0)?\b", re.I)),
    ("BSL-1.1", "copyleft", re.compile(r"\bBUSINESS\s+SOURCE\s+LICENSE\b|\bBSL[-\s]?v?1\.1\b", re.I)),
    ("LGPL-3.0", "weak-copyleft", re.compile(r"\bGNU\s+LESSER\s+GENERAL\s+PUBLIC\s+LICENSE\b[\s\S]{0,80}\b3(?:\.0)?\b|\bLGPL[-\s]?v?3(?:\.0)?\b", re.I)),
    ("LGPL-2.1", "weak-copyleft", re.compile(r"\bGNU\s+LESSER\s+GENERAL\s+PUBLIC\s+LICENSE\b[\s\S]{0,80}\b2\.1\b|\bLGPL[-\s]?v?2\.1\b", re.I)),
    ("MPL-2.0", "weak-copyleft", re.compile(r"\bMOZILLA\s+PUBLIC\s+LICENSE\b[\s\S]{0,80}\b2\.0\b|\bMPL[-\s]?v?2\.0\b", re.I)),
    ("Apache-2.0", "permissive", re.compile(r"\bApache\s+License\b[\s\S]{0,80}\b2\.0\b|\bApache[-\s]?v?2(?:\.0)?\b", re.I)),
    ("MIT", "permissive", re.compile(r"\bMIT\s+License\b|Permission\s+is\s+hereby\s+granted,\s+free\s+of\s+charge", re.I)),
    ("BSD-3-Clause", "permissive", re.compile(r"\bBSD[-\s]3[-\s]Clause\b|Neither\s+the\s+name\s+of\s+the\s+copyright\s+holder|nor\s+the\s+names?\s+of\s+its\s+contributors\s+may\s+be\s+used\s+to\s+endorse", re.I)),
    ("BSD-2-Clause", "permissive", re.compile(r"\bBSD[-\s]2[-\s]Clause\b|Redistribution\s+and\s+use\s+in\s+source\s+and\s+binary\s+forms", re.I)),
    ("ISC", "permissive", re.compile(r"\bISC\s+License\b|Permission\s+to\s+use,\s+copy,\s+modify,\s+and(?:/or)?\s+distribute\s+this\s+software", re.I)),
    ("0BSD", "permissive", re.compile(r"\b0BSD\b|Zero[-\s]Clause\s+BSD", re.I)),
    ("Unlicense", "permissive", re.compile(r"\bThe\s+Unlicense\b|This\s+is\s+free\s+and\s+unencumbered\s+software", re.I)),
    ("CC0-1.0", "permissive", re.compile(r"\bCC0[-\s]1\.0\b|Creative\s+Commons\s+Zero", re.I)),
]

def _classify_spdx_token(tok: str) -> tuple[str, str]:
    s = (tok or "").strip().strip("\"'` ")
    if not s:
        return "unknown", "unknown"
    for spdx, cls, pat in _LICENSE_PATTERNS:
        if s.lower() == spdx.lower() or pat.search(s):
            return spdx, cls
    if re.search(r"\b(?:AGPL|GPL|SSPL|BSL)(?:v?\d|\b)", s, re.I):
        return s, "copyleft"
    if re.search(r"\b(?:LGPL|MPL|EPL|CDDL)(?:v?\d|\b)", s, re.I):
        return s, "weak-copyleft"
    if re.search(r"\b(?:MIT|Apache|BSD|ISC|Unlicense|CC0|Zlib|WTFPL)(?:v?\d|\b)", s, re.I):
        return s, "permissive"
    return s, "unknown"

def detect_spdx_license(dir_path: Path) -> tuple[str, str]:
    """Inspect LICENSE* files and package manifests in dir_path (no symlinks) for SPDX license & class."""
    root = Path(dir_path)
    if not root.is_dir() or root.is_symlink():
        return "unknown", "unknown"
    # 1. Explicit LICENSE* / COPYING* files at root
    try:
        entries = sorted(root.iterdir(), key=lambda x: x.name.lower())
    except OSError:
        entries = []
    for p in entries:
        if p.is_symlink() or not p.is_file():
            continue
        low = p.name.lower()
        if low.startswith(("license", "licence", "copying")):
            try:
                head = p.read_bytes()[:65536].decode("utf-8", errors="replace")
            except OSError:
                continue
            # Prefer earliest match in top title header (first 3 non-empty lines) so body cross-references (e.g. GPL-3.0 §13 citing AGPL, LGPL-3.0 citing GPL) do not misclassify.
            non_empty = [ln for ln in head.splitlines() if ln.strip()]
            title_band = "\n".join(non_empty[:3])[:300]
            title_hits: list[tuple[int, int, str, str]] = []
            for pat_idx, (spdx, cls, pat) in enumerate(_LICENSE_PATTERNS):
                m_t = pat.search(title_band)
                if m_t:
                    title_hits.append((m_t.start(), pat_idx, spdx, cls))
            if title_hits:
                title_hits.sort()
                _, _, spdx_h, cls_h = title_hits[0]
                if spdx_h == "BSD-2-Clause":
                    for spdx2, cls2, pat2 in _LICENSE_PATTERNS:
                        if spdx2 == "BSD-3-Clause" and pat2.search(head):
                            return spdx2, cls2
                return spdx_h, cls_h
            for spdx, cls, pat in _LICENSE_PATTERNS:
                if pat.search(head):
                    return spdx, cls
    # 2. Manifest license fields (package.json, Cargo.toml, pyproject.toml)
    pj = root / "package.json"
    if pj.is_file() and not pj.is_symlink():
        try:
            obj = json.loads(pj.read_bytes()[:65536].decode("utf-8", errors="replace"))
            lic = obj.get("license") if isinstance(obj, dict) else ""
            if isinstance(lic, dict):
                lic = lic.get("type", "")
            if isinstance(lic, str) and lic.strip():
                return _classify_spdx_token(lic)
        except Exception:
            lic = ""
    for mf_name in ("Cargo.toml", "pyproject.toml"):
        mf = root / mf_name
        if mf.is_file() and not mf.is_symlink():
            try:
                txt = mf.read_bytes()[:65536].decode("utf-8", errors="replace")
                m = re.search(r"""^\s*license\s*=\s*(?:"([^"]+)"|'([^']+)'|\{\s*text\s*=\s*(?:"([^"]+)"|'([^']+)'))""", txt, re.M)
                if m:
                    tok = next((g for g in m.groups() if g), "")
                    if tok:
                        return _classify_spdx_token(tok)
            except OSError:
                continue
    return "unknown", "unknown"

def _list_all_verify_notes() -> list[dict]:
    """Batch-read all refs/notes/smort-verify notes once (fast single git cat-file --batch)."""
    nl = subprocess.run(["git", "notes", "--ref", ATTEST_NOTES_REF, "list"], capture_output=True, text=True)
    if nl.returncode != 0 or not nl.stdout.strip():
        return []
    pairs: list[tuple[str, str]] = []
    for ln in nl.stdout.splitlines():
        parts = ln.strip().split()
        if len(parts) == 2:
            pairs.append((parts[0], parts[1]))
    if not pairs:
        return []
    blobs = batch_git_cat_files([blob_sha for blob_sha, _ in pairs])
    out: list[dict] = []
    for blob_sha, obj_sha in pairs:
        raw = blobs.get(blob_sha, "")
        if not raw.strip():
            continue
        try:
            obj = json.loads(raw)
        except Exception:
            continue
        if isinstance(obj, dict):
            obj.setdefault("_note_target_sha", obj_sha)
            out.append(obj)
    out.sort(key=lambda n: str(n.get("verified_at") or ""), reverse=True)
    return out

def _split_map_paths(raw: str) -> list[str]:
    out: list[str] = []
    for part in str(raw or "").split(","):
        s = part.strip().strip("`").strip()
        if not s or "{{" in s or s.lower() in ("none", "n/a", "—", "-"):
            continue
        out.append(norm_rel_path(s).rstrip("/"))
    return out

def _collect_open_findings_summary(leaves: dict, active_tasks: dict[str, dict], ref: str = "") -> list[dict]:
    """Collect open P0–P2 findings across tasks/T-*.md and AUDIT.md §3."""
    findings: list[dict] = []
    use_ref = bool(isinstance(ref, str) and ref and ref_exists(ref) and rev_sha(ref) != rev_sha("HEAD"))
    # 1. Task ## Findings blocks
    task_sources: list[tuple[str, str]] = []
    if use_ref:
        active_items, _, _ = _load_ref_task_snapshot(ref)
        for p, raw in active_items:
            if raw:
                task_sources.append((Path(p).stem, raw))
    else:
        tdir = Path("tasks")
        if tdir.is_dir():
            for p in sorted(tdir.glob("T-*.md")):
                if p.is_file():
                    task_sources.append((p.stem, p.read_text(encoding="utf-8", errors="replace")))
    for stem, raw in task_sources:
        fm = parse_fm(raw)
        tid = str(fm.get("id") or stem).strip()
        for f in parse_findings_block(raw):
            if str(f.get("status", "open")).strip().lower() != "open":
                continue
            sev = str(f.get("severity", "P2")).strip().upper()
            if sev not in ("P0", "P1", "P2"):
                continue
            fp = norm_rel_path(str(f.get("path") or ""))
            cid = file_to_leaf(fp, leaves) if fp else ""
            if not cid:
                cs = as_list(fm.get("constituents"))
                cid = cs[0] if cs else ""
            findings.append({
                "source": tid,
                "severity": sev,
                "path": fp,
                "constituent": cid,
                "summary": str(f.get("evidence") or f.get("existing_code") or f.get("message") or "open finding").strip()[:160],
            })
    # 2. AUDIT.md §3 Findings table
    audit_txt = git_show_text(ref, "AUDIT.md") if (isinstance(ref, str) and ref and ref_exists(ref)) else ""
    if not audit_txt and not use_ref and Path("AUDIT.md").is_file():
        audit_txt = Path("AUDIT.md").read_text(encoding="utf-8", errors="replace")
    if audit_txt:
        in_f = False
        hdrs: list[str] = []
        for ln in audit_txt.splitlines():
            if re.match(r"^##\s+3\.\s+(?:Open\s+)?Findings\b", ln, re.I):
                in_f = True
                hdrs = []
                continue
            if in_f and re.match(r"^##\s+", ln):
                break
            if not in_f or not ln.strip().startswith("|"):
                continue
            cols = split_md_row(ln)
            if not hdrs:
                hdrs = [c.strip().lower() for c in cols]
                continue
            if all(re.fullmatch(r":?-+:?", c.strip()) for c in cols if c.strip()):
                continue
            if len(cols) < 4 or "{{" in cols[0]:
                continue
            row = dict(zip(hdrs, cols))
            st_v = str(row.get("status") or (cols[7] if len(cols) > 7 else "open")).strip().lower()
            if st_v in ("resolved", "fixed", "closed", "dismissed", "done"):
                continue
            sev = str(row.get("severity (p0–p3)") or row.get("severity") or cols[1]).strip().upper()
            if sev not in ("P0", "P1", "P2"):
                continue
            ev_col = str(row.get("evidence (`file:line` / log)") or row.get("evidence") or (cols[4] if len(cols) > 4 else "")).strip().strip("`")
            msg_col = str(row.get("finding") or cols[3]).strip()
            fp = norm_rel_path(ev_col.split(":", 1)[0]) if ev_col else ""
            cid = file_to_leaf(fp, leaves) if fp else ""
            findings.append({
                "source": f"AUDIT:{cols[0].strip().strip('`')}",
                "severity": sev,
                "path": fp,
                "constituent": cid,
                "summary": msg_col[:160],
            })
    return findings

def _collect_audit_domain_gaps(ref: str = "") -> list[dict]:
    """Parse AUDIT.md §2 Domain scorecard for domains where Verified tier < Target."""
    use_ref = bool(isinstance(ref, str) and ref and ref_exists(ref) and rev_sha(ref) != rev_sha("HEAD"))
    audit_txt = git_show_text(ref, "AUDIT.md") if (isinstance(ref, str) and ref and ref_exists(ref)) else ""
    if not audit_txt and not use_ref and Path("AUDIT.md").is_file():
        audit_txt = Path("AUDIT.md").read_text(encoding="utf-8", errors="replace")
    if not audit_txt:
        return []
    tmap = {"T0": 0, "T1": 1, "T2": 2, "T3": 3}
    gaps: list[dict] = []
    in_s = False
    hdrs: list[str] = []
    for ln in audit_txt.splitlines():
        if re.match(r"^##\s+2\.\s+", ln):
            in_s = True
            hdrs = []
            continue
        if in_s and re.match(r"^##\s+", ln):
            break
        if not in_s or not ln.strip().startswith("|"):
            continue
        cols = split_md_row(ln)
        if not hdrs:
            hdrs = [c.strip().lower() for c in cols]
            continue
        if all(re.fullmatch(r":?-+:?", c.strip()) for c in cols if c.strip()):
            continue
        if len(cols) < 5 or "{{" in cols[0]:
            continue
        dom = cols[1].strip()
        tgt = cols[2].strip().upper()
        ver = cols[3].strip().upper()
        missing = cols[5].strip() if len(cols) > 5 else ""
        if tgt in tmap and ver in tmap and tmap[ver] < tmap[tgt]:
            gaps.append({"domain": dom, "target": tgt, "verified": ver, "missing": missing or "below target tier"})
    return gaps

def compute_constituent_freshness(
    base_ref: str = "",
    leaves: dict | None = None,
    *,
    dyn_prog: dict | None = None,
    open_findings: list[dict] | None = None,
    flaky_entries: list[dict] | None = None,
) -> dict[str, dict]:
    """Bind every constituent to observed commit freshness, refs/notes/smort-verify attestation, findings & flaky state."""
    if isinstance(base_ref, dict) and leaves is None:
        leaves, base_ref = base_ref, ""
    use_ref = bool(isinstance(base_ref, str) and base_ref and ref_exists(base_ref))
    ref_head = base_ref if use_ref else "HEAD"
    if leaves is None:
        leaves, _, _, _ = load_constituent_leaves(ref=base_ref)
    if dyn_prog is None:
        dyn_prog = compute_dynamic_progress(base_ref, live=True, offline=True, use_working_tree=(not base_ref))
    if open_findings is None:
        open_findings = _collect_open_findings_summary(leaves, {}, ref=base_ref)
    if flaky_entries is None:
        flaky_entries, _ = check_flaky_quarantine("verify/flaky.json", base_ref=base_ref)

    notes = _list_all_verify_notes()
    # Map task_id -> constituents from active + archived tasks (memoized ref snapshot in ref mode; local otherwise)
    task_consts: dict[str, list[str]] = {}
    ref_differs_from_head = bool(use_ref and rev_sha(base_ref) != rev_sha("HEAD"))
    if ref_differs_from_head:
        active_items, arch_items, _ = _load_ref_task_snapshot(base_ref)
        for p, txt in active_items + arch_items:
            if not txt:
                continue
            fm = parse_fm(txt, f"{base_ref}:{p}", require=False)
            tid = str(fm.get("id") or "").strip()
            if tid and tid not in task_consts:
                task_consts[tid] = as_list(fm.get("constituents"))
    else:
        for d in (Path("tasks"), Path("tasks/archive")):
            if d.is_dir():
                for p in sorted(d.glob("T-*.md")):
                    if p.is_file():
                        fm = parse_fm(p.read_text(encoding="utf-8", errors="replace"), require=False)
                        tid = str(fm.get("id") or "").strip()
                        if tid and tid not in task_consts:
                            task_consts[tid] = as_list(fm.get("constituents"))

    flaky_by_const: dict[str, list[dict]] = {}
    for fq in flaky_entries:
        for cid in task_consts.get(fq.get("task", ""), []):
            flaky_by_const.setdefault(cid, []).append(fq)

    findings_by_const: dict[str, list[dict]] = {}
    for f in open_findings:
        cid = f.get("constituent", "")
        if cid:
            findings_by_const.setdefault(cid, []).append(f)

    # Batched git lookups (O(1) subprocesses instead of O(N_notes + 3*N_constituents)!)
    anc_rank: dict[str, int] = {}
    rv = subprocess.run(["git", "rev-list", "--max-count=2000", ref_head], capture_output=True, text=True)
    if rv.returncode == 0:
        for idx_a, ln in enumerate(rv.stdout.splitlines()):
            s = ln.strip()
            if s and s not in anc_rank:
                anc_rank[s] = idx_a

    tree_files: set[str] = set()
    tree_dirs: set[str] = set()
    ls_r = subprocess.run(["git", "-c", "core.quotepath=false", "ls-tree", "-r", "--name-only", "-z", ref_head], capture_output=True)
    if ls_r.returncode == 0:
        for raw_p in ls_r.stdout.split(b"\0"):
            if not raw_p:
                continue
            ps = raw_p.decode("utf-8", errors="replace")
            tree_files.add(ps)
            cur_d = posixpath.dirname(ps)
            while cur_d and cur_d not in tree_dirs:
                tree_dirs.add(cur_d)
                cur_d = posixpath.dirname(cur_d)

    latest_by_file: dict[str, tuple[str, str]] = {}
    fp_commits: list[tuple[str, list[str]]] = []
    fp_pos: dict[str, int] = {}
    gl_r = subprocess.run(
        ["git", "-c", "core.quotepath=false", "log", "-n", "200", "-m", "--first-parent", "--name-only", "--format=COMMIT:%H\t%cs", ref_head],
        capture_output=True, text=True, errors="replace",
    )
    if gl_r.returncode == 0:
        cur_sha, cur_dt = "", ""
        cur_files: list[str] = []
        for ln in gl_r.stdout.splitlines():
            if ln.startswith("COMMIT:"):
                if cur_sha:
                    fp_pos[cur_sha] = len(fp_commits)
                    fp_commits.append((cur_sha, cur_files))
                parts = ln[7:].split("\t", 1)
                cur_sha = parts[0].strip()
                cur_dt = parts[1].strip() if len(parts) > 1 else ""
                cur_files = []
            elif ln.strip() and cur_sha:
                fp = norm_rel_path(unquote_git_path(ln))
                if fp:
                    cur_files.append(fp)
                    if fp not in latest_by_file:
                        latest_by_file[fp] = (cur_sha, cur_dt)
        if cur_sha:
            fp_pos[cur_sha] = len(fp_commits)
            fp_commits.append((cur_sha, cur_files))

    # Index latest attestation per constituent (preferring ancestors of ref_head; tie-breaking same verified_at by newer commit anc_rank)
    leaf_src_paths: dict[str, list[str]] = {
        cid: _split_map_paths(cinfo.get("Source path", "")) for cid, cinfo in leaves.items()
    }
    anc_notes: list[tuple[int, dict]] = []
    for n in notes:
        n_sha = str(n.get("source_sha") or n.get("_note_target_sha") or "").strip()
        if not n_sha:
            continue
        if n_sha in anc_rank:
            anc_notes.append((anc_rank[n_sha], n))
        elif len(anc_rank) >= 2000 and ref_exists(n_sha):
            if subprocess.run(["git", "merge-base", "--is-ancestor", n_sha, ref_head], capture_output=True).returncode == 0:
                anc_notes.append((len(anc_rank) + 1, n))
    # Sort descending by verified_at, then ascending by anc_rank (closer to ref_head wins ties!)
    anc_notes.sort(key=lambda pair: pair[0])
    anc_notes.sort(key=lambda pair: str(pair[1].get("verified_at") or ""), reverse=True)

    latest_note_by_const: dict[str, dict] = {}
    total_leaves = len(leaves)
    for _, n in anc_notes:
        if len(latest_note_by_const) >= total_leaves:
            break
        n_tid = str(n.get("task") or "").strip()
        n_touch = as_list(n.get("touch_set"))
        matched_cids = {cid for cid in task_consts.get(n_tid, []) if cid in leaves and cid not in latest_note_by_const}
        if n_touch:
            for cid, src_ps in leaf_src_paths.items():
                if cid in latest_note_by_const or cid in matched_cids:
                    continue
                for sp in src_ps:
                    if any(patterns_overlap(sp, tp) or patterns_overlap(sp + "/**", tp) for tp in n_touch):
                        matched_cids.add(cid)
                        break
        for cid in matched_cids:
            latest_note_by_const[cid] = n

    # O(1) changed-files resolution using single batched first-parent git log + 1 working-tree diff (falls back to git diff only outside window)
    wt_dirty_files: set[str] = set()
    if not base_ref:
        wt_df = subprocess.run(["git", "-c", "core.quotepath=false", "diff", "--name-only", "-z", "HEAD"], capture_output=True)
        if wt_df.returncode == 0:
            wt_dirty_files = {
                norm_rel_path(raw.decode("utf-8", errors="replace"))
                for raw in wt_df.stdout.split(b"\0")
                if raw
            }

    diff_cache: dict[str, list[str]] = {}
    for note in latest_note_by_const.values():
        asha = str(note.get("source_sha") or note.get("_note_target_sha") or "").strip()
        if asha and asha not in diff_cache:
            if asha in fp_pos:
                pos = fp_pos[asha]
                chg: set[str] = set(wt_dirty_files)
                for idx_c in range(pos):
                    chg.update(fp_commits[idx_c][1])
                diff_cache[asha] = sorted(chg)
            else:
                diff_cmd = (
                    ["git", "-c", "core.quotepath=false", "diff", "--name-only", "-z", asha, ref_head]
                    if base_ref
                    else ["git", "-c", "core.quotepath=false", "diff", "--name-only", "-z", asha]
                )
                df = subprocess.run(diff_cmd, capture_output=True)
                diff_cache[asha] = [
                    norm_rel_path(raw.decode("utf-8", errors="replace"))
                    for raw in df.stdout.split(b"\0")
                    if raw
                ] if df.returncode == 0 else []

    def _path_matches_prefixes(fp: str, prefixes: list[str]) -> bool:
        return any(fp == sp or fp.startswith(sp + "/") for sp in prefixes)

    c_prog = dyn_prog.get("constituents", {})
    out: dict[str, dict] = {}
    for cid, cinfo in sorted(leaves.items()):
        src_paths = leaf_src_paths[cid]
        if ref_differs_from_head:
            existing_paths = [p for p in src_paths if (p in tree_files or p in tree_dirs)]
        else:
            existing_paths = [p for p in src_paths if (Path(p).exists() or p in tree_files or p in tree_dirs)]
        latest_sha, latest_date = "", ""
        if existing_paths:
            for fp, (fsha, fdt) in latest_by_file.items():
                if _path_matches_prefixes(fp, existing_paths):
                    latest_sha, latest_date = fsha, fdt
                    break

        cp = c_prog.get(cid, {})
        decl_raw = str(cp.get("declared_status") or cinfo.get("Status") or "planned").strip().lower()
        decl_st = decl_raw.split()[0] if decl_raw else "planned"
        der_st = str(cp.get("derived_status") or decl_st).strip().lower()
        wpct = int(cp.get("weighted_pct", 0))
        c_findings = findings_by_const.get(cid, [])
        c_flaky = flaky_by_const.get(cid, [])
        note = latest_note_by_const.get(cid)
        att_sha = str(note.get("source_sha") or note.get("_note_target_sha") or "") if note else ""
        att_date = str(note.get("verified_at") or "")[:10] if note else ""
        att_tier = str(note.get("policy_tier") or "T1") if note else ""

        stale_files: list[str] = []
        fresh = False
        if att_sha and existing_paths:
            stale_files = [fp for fp in diff_cache.get(att_sha, []) if _path_matches_prefixes(fp, existing_paths)]
            fresh = len(stale_files) == 0
        elif att_sha:
            fresh = True

        reason = ""
        if c_findings or c_flaky:
            badge = "DEGRADED"
            bits = []
            if c_findings:
                bits.append(f"{len(c_findings)} open P0-P2 finding(s)")
            if c_flaky:
                bits.append(f"{len(c_flaky)} quarantined flaky test(s)")
            reason = "; ".join(bits)
        elif att_sha and not fresh:
            badge = "STALE"
            reason = f"{len(stale_files)} file(s) modified after attestation {att_sha[:7]}"
        elif att_sha and fresh:
            badge = "WORKING"
            reason = f"attested @ {att_sha[:7]} ({att_tier}, {att_date or 'verified'})"
        elif der_st in ("verified", "built") and int(cp.get("tasks_done", 0)) > 0:
            badge = "WORKING"
            reason = f"{cp.get('tasks_done')}/{cp.get('tasks_total')} task(s) {der_st}"
        elif decl_st == "verified" and not att_sha and int(cp.get("tasks_done", 0)) == 0:
            badge = "STALE"
            reason = "marked verified in PROJECT-MAP.md without attestation or completed task"
        elif der_st == "in-progress" or decl_st == "in-progress" or wpct > 0:
            badge = "IN-PROGRESS"
            reason = f"{wpct}% weighted ({cp.get('tasks_done', 0)}/{cp.get('tasks_total', 0)} tasks done)"
        else:
            badge = "LACKING"
            reason = "unbuilt (no verified tasks)"

        out[cid] = {
            "id": cid,
            "name": str(cinfo.get("Name") or cid),
            "layer": str(cinfo.get("Layer") or ""),
            "lane": str(cinfo.get("Lane") or ""),
            "source_paths": src_paths,
            "declared_status": decl_st,
            "derived_status": der_st,
            "weighted_pct": wpct,
            "truth_badge": badge,
            "reason": reason,
            "attested_sha": att_sha[:12],
            "attested_date": att_date,
            "attested_tier": att_tier,
            "latest_code_sha": latest_sha[:12],
            "latest_code_date": latest_date,
            "stale_files": stale_files[:10],
            "open_findings": len(c_findings),
            "flaky_tests": len(c_flaky),
        }
    return out

def git_ls_tree_has(ref: str, path: str) -> bool:
    if not ref or not path or not isinstance(ref, str) or not isinstance(path, str):
        return False
    cwd = os.getcwd()
    cached = _git_memo_get("git_ls_tree_has", (ref, path), cwd=cwd)
    if cached is not _GIT_MEMO_MISS:
        return bool(cached)
    sig_before = _git_state_sig(cwd) if _git_cache_enabled() else _GIT_MEMO_MISS
    r = subprocess.run(["git", "ls-tree", "--name-only", ref, "--", path], capture_output=True, text=True)
    val = r.returncode == 0 and bool(r.stdout.strip())
    _git_memo_set("git_ls_tree_has", (ref, path), val, cwd=cwd, expected_sig=sig_before)
    return val

def _prefetch_appendix_ref_docs(base_ref: str) -> None:
    """Batch-read core ref docs into _GIT_MEMO in one cat-file --batch call when uncached."""
    if not isinstance(base_ref, str) or not base_ref or not _git_cache_enabled() or not ref_exists(base_ref):
        return
    cwd = os.getcwd()
    doc_paths = ("PROJECT-MAP.md", "PROGRAM.md", "AGENTS.md", "AUDIT.md", "verify/flaky.json")
    missing = [p for p in doc_paths if _git_memo_get("git_show_text", (base_ref, p), cwd=cwd) is _GIT_MEMO_MISS]
    if len(missing) < 2:
        return
    sig_before = _git_state_sig(cwd)
    specs = [f"{base_ref}:{p}" for p in missing]
    blobs = batch_git_cat_files(specs)
    for p, sp in zip(missing, specs):
        exists = sp in blobs
        txt = blobs.get(sp, "")
        if len(txt) <= _GIT_SHOW_MAX_CACHE_CHARS:
            _git_memo_set("git_show_text", (base_ref, p), txt, cwd=cwd, expected_sig=sig_before)
        _git_memo_set("git_ls_tree_has", (base_ref, p), exists, cwd=cwd, expected_sig=sig_before)

def build_codebase_appendix(
    base_ref: str = "",
    offline: bool = True,
    include_symbols: bool = True,
    max_symbols: int = 80,
) -> dict:
    """Build the unified Living Codebase Appendix combining structural symbol TOC with live verification truth."""
    if base_ref:
        _prefetch_appendix_ref_docs(base_ref)
    leaves, edges, feats, _ = load_constituent_leaves(ref=base_ref)
    dyn = compute_dynamic_progress(base_ref, live=True, offline=offline, use_working_tree=(not base_ref))
    open_findings = _collect_open_findings_summary(leaves, {}, ref=base_ref)
    flaky_entries, flaky_errs = check_flaky_quarantine("verify/flaky.json", base_ref=base_ref)
    audit_gaps = _collect_audit_domain_gaps(ref=base_ref)
    freshness = compute_constituent_freshness(
        base_ref=base_ref, leaves=leaves, dyn_prog=dyn, open_findings=open_findings, flaky_entries=flaky_entries,
    )

    # Roll up constituent truth badges to Feature level (DEGRADED > STALE > IN-PROGRESS > LACKING > WORKING)
    prio = {"DEGRADED": 4, "STALE": 3, "IN-PROGRESS": 2, "LACKING": 1, "WORKING": 0}
    features_out: list[dict] = []
    for f in feats:
        fid = str(f.get("Feature") or "").strip()
        if not fid or "{{" in fid:
            continue
        f_consts = [
            tok.strip().strip("`")
            for tok in re.split(r"[,;\s]+", str(f.get("Constituents") or ""))
            if tok.strip().strip("`") and "{{" not in tok
        ]
        badges = [freshness[c]["truth_badge"] for c in f_consts if c in freshness]
        if not badges:
            f_badge = "LACKING"
        else:
            f_badge = max(badges, key=lambda b: prio.get(b, 1))
            if f_badge == "LACKING" and any(b == "WORKING" for b in badges):
                f_badge = "IN-PROGRESS"
        f_dyn = dyn.get("features", {}).get(fid, {})
        features_out.append({
            "feature": fid,
            "name": str(f.get("Name") or fid),
            "moscow": str(f.get("MoSCoW") or ""),
            "entry": str(f.get("Entry code") or "").strip().strip("`"),
            "constituents": f_consts,
            "truth_badge": f_badge,
            "weighted_pct": int(f_dyn.get("weighted_pct", 0)),
            "reasons": [f"{c}: {freshness[c]['reason']}" for c in f_consts if c in freshness and freshness[c]["truth_badge"] != "WORKING"][:4],
        })

    # Active ADRs
    adrs: list[dict] = []
    ddir = Path("docs/decisions")
    if ddir.is_dir():
        for p in sorted(ddir.glob("D-*.md")):
            if not p.is_file():
                continue
            m = re.match(r"^(D-\d+)", p.name, re.I)
            if not m:
                continue
            did = m.group(1).upper()
            try:
                p_lines = p.read_text(encoding="utf-8", errors="replace").splitlines()
            except OSError:
                p_lines = []
            first = p_lines[0] if p_lines else p.stem
            adrs.append({"id": did, "status": decision_status(did, ref=base_ref), "title": first.lstrip("# ").strip()[:80], "path": p.as_posix()})

    # Top lessons traps
    lessons_top: list[str] = []
    lp = Path("verify/LESSONS.md")
    if lp.is_file():
        for ln in lp.read_text(encoding="utf-8", errors="replace").splitlines():
            s = ln.strip()
            if s.startswith("- ") and not s.startswith("- ("):
                lessons_top.append(redact_secrets(s[2:])[:140])
                if len(lessons_top) >= 6:
                    break

    # Structural symbol appendix from code-index (worktree-aware, ranked by architectural centrality!)
    symbol_toc: list[dict] = []
    sym_total = 0
    ci_path = find_existing_code_index_path() if include_symbols else None
    if ci_path and ci_path.is_file():
        try:
            idx = json.loads(ci_path.read_text(encoding="utf-8"))
            files_map = idx.get("files") or {}
            indeg_map: dict[str, int] = {}
            for e in idx.get("edges") or []:
                tgt = str(e.get("target") or "")
                if tgt:
                    indeg_map[tgt] = indeg_map.get(tgt, 0) + 1
            ranked_fps = sorted(
                files_map.keys(),
                key=lambda fp: (-indeg_map.get(fp, 0), -len((files_map.get(fp) or {}).get("symbols") or []), fp),
            )
            for fp in ranked_fps:
                info = files_map[fp] or {}
                cid = file_to_leaf(fp, leaves)
                syms = info.get("symbols") or []
                sym_total += len(syms)
                if len(symbol_toc) < max_symbols and syms:
                    top_s = [
                        f"{s.get('name')} (L{s.get('line', 1)})"
                        for s in syms[:6]
                        if isinstance(s, dict) and s.get("name")
                    ]
                    if top_s:
                        lang = str(info.get("lang") or Path(fp).suffix.lstrip(".").lower())
                        symbol_toc.append({
                            "path": fp, "constituent": cid or "unowned", "lang": lang,
                            "indeg": indeg_map.get(fp, 0), "symbols": top_s, "more": max(0, len(syms) - 6),
                        })
        except Exception:
            symbol_toc = []

    counts = {"WORKING": 0, "STALE": 0, "DEGRADED": 0, "IN-PROGRESS": 0, "LACKING": 0}
    for info in freshness.values():
        b = info["truth_badge"]
        counts[b] = counts.get(b, 0) + 1

    return {
        "base": base_ref or "HEAD",
        "maturity_target": dyn.get("maturity_target", "mvp"),
        "summary": {
            "constituents_total": len(freshness),
            "working": counts["WORKING"],
            "stale": counts["STALE"],
            "degraded": counts["DEGRADED"],
            "in_progress": counts["IN-PROGRESS"],
            "lacking": counts["LACKING"],
            "open_findings": len(open_findings),
            "flaky_active": len(flaky_entries),
            "flaky_errors": len(flaky_errs),
            "audit_domain_gaps": len(audit_gaps),
            "must_summary": dyn.get("must_summary", {}),
            "velocity_7d": dyn.get("velocity_7d", {}),
        },
        "features": features_out,
        "constituents": freshness,
        "open_findings": open_findings[:25],
        "flaky_quarantine": flaky_entries[:15],
        "audit_gaps": audit_gaps,
        "adrs": adrs[:20],
        "lessons_top": lessons_top,
        "symbol_toc": symbol_toc,
        "symbols_total": sym_total,
    }

def render_codebase_appendix_md(data: dict) -> str:
    """Render a deterministic, human- and agent-readable New-Hire Living Codebase Appendix."""
    s = data.get("summary") or {}
    ms = s.get("must_summary") or {}
    v7 = s.get("velocity_7d") or {}
    lines = [
        f"**Codebase Truth Summary** (target: `{data.get('maturity_target', 'mvp')}`): "
        f"Working=`{s.get('working', 0)}/{s.get('constituents_total', 0)}` · "
        f"Stale=`{s.get('stale', 0)}` · Degraded=`{s.get('degraded', 0)}` · "
        f"In-Progress=`{s.get('in_progress', 0)}` · Lacking=`{s.get('lacking', 0)}` · "
        f"Must Features=`{ms.get('verified', 0)}/{ms.get('total', 0)}` ({ms.get('weighted_pct', 0)}% weighted) · "
        f"Open P0–P2=`{s.get('open_findings', 0)}` · Flaky=`{s.get('flaky_active', 0)}` · "
        f"7d Gate First-Pass=`{v7.get('gate_first_pass_pct', 0)}%`",
        "",
    ]
    working = [c for c in (data.get("constituents") or {}).values() if c["truth_badge"] == "WORKING"]
    attention = [c for c in (data.get("constituents") or {}).values() if c["truth_badge"] in ("DEGRADED", "STALE")]
    inprog = [c for c in (data.get("constituents") or {}).values() if c["truth_badge"] == "IN-PROGRESS"]
    lacking = [c for c in (data.get("constituents") or {}).values() if c["truth_badge"] == "LACKING"]

    lines.append("#### What Works (Verified & Fresh)")
    if working:
        lines += ["| Constituent | Name | Paths | Proof |", "|---|---|---|---|"]
        for c in working:
            ps = ", ".join(f"`{p}`" for p in c["source_paths"]) or "—"
            lines.append(f"| {c['id']} | {c['name']} | {ps} | {c['reason']} |")
    else:
        lines.append("_No constituents verified & fresh yet._")

    lines.append("\n#### What Isn't Working / Needs Attention (Stale, Degraded, Open Findings, Flaky)")
    if attention or data.get("open_findings") or data.get("flaky_quarantine"):
        if attention:
            lines += ["| Constituent | Badge | Paths | Why |", "|---|---|---|---|"]
            for c in attention:
                ps = ", ".join(f"`{p}`" for p in c["source_paths"]) or "—"
                extra = f" (`{', '.join(c['stale_files'][:3])}`)" if c.get("stale_files") else ""
                lines.append(f"| {c['id']} | **{c['truth_badge']}** | {ps} | {c['reason']}{extra} |")
        for f in (data.get("open_findings") or [])[:10]:
            loc = f"`{f['path']}` " if f.get("path") else ""
            lines.append(f"- **[{f['severity']}]** ({f['source']}) {loc}{f['summary']}")
        for fq in (data.get("flaky_quarantine") or [])[:5]:
            lines.append(f"- **[FLAKY]** `{fq['test']}` (task `{fq['task']}`, expires `{fq['expires']}`): {fq.get('reason') or 'quarantined'}")
    else:
        lines.append("_None — zero stale/degraded constituents, open P0–P2 findings, or active flaky quarantines._")

    lines.append("\n#### What Is Lacking (Unbuilt Specs, In-Progress & Audit Gaps)")
    if lacking or inprog or data.get("audit_gaps"):
        for c in inprog:
            lines.append(f"- **[IN-PROGRESS]** `{c['id']}` {c['name']} — {c['reason']}")
        for c in lacking:
            lines.append(f"- **[LACKING]** `{c['id']}` {c['name']} (`{', '.join(c['source_paths']) or 'unmapped'}`) — {c['reason']}")
        for g in data.get("audit_gaps") or []:
            lines.append(f"- **[AUDIT GAP]** {g['domain']}: `{g['verified']}` < target `{g['target']}` ({g['missing']})")
    else:
        lines.append("_All mapped constituents and audit domains meet target._")

    if data.get("adrs") or data.get("symbol_toc"):
        lines.append("\n#### Architecture Decisions & Symbol Appendix")
        for a in (data.get("adrs") or [])[:8]:
            lines.append(f"- `{a['id']}` [{a['status']}] {a['title']} (`{a['path']}`)")
        if data.get("symbol_toc"):
            lines += ["", "| File | Constituent | Key Symbols (`file:line`) |", "|---|---|---|"]
            for row in data["symbol_toc"][:25]:
                more = f" (+{row['more']} more)" if row.get("more") else ""
                lines.append(f"| `{row['path']}` | {row['constituent']} | {', '.join(row['symbols'])}{more} |")
            clipped = max(0, len(data["symbol_toc"]) - 25)
            if clipped:
                lines.append(f"\n_not_shown: additional_symbol_files={clipped} (run `scripts/verify/code-index map` for full TOC)_")
    return "\n".join(lines).rstrip() + "\n"
