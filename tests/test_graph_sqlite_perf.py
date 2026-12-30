#!/usr/bin/env python3
"""Performance & correctness test suite for batched SQLite WAL+FTS5 ingestion,
WarmDbHandle, is_db_fresh_fast, and optimized deterministic Louvain in _smort_graph.py."""
from __future__ import annotations

import ast
import hashlib
import os
import random
import sqlite3
import sys
import tempfile
import time
from pathlib import Path

sys.dont_write_bytecode = True

REPO_ROOT = Path(__file__).resolve().parent.parent
VERIFY_DIR = REPO_ROOT / "src" / "files" / "scripts" / "verify"
GRAPH_PY = VERIFY_DIR / "_smort_graph.py"
sys.path.insert(0, str(VERIFY_DIR))

import _smort_graph as G  # noqa: E402


def _louvain_reference(n: int, adj: list[list[tuple[int, float]]]) -> list[int]:
    """Verbatim pre-optimization reference Louvain partition for bit-for-bit parity checks."""
    if n <= 0:
        return []
    m2 = sum(w for nbrs in adj for _, w in nbrs)
    if m2 <= 0.0:
        return list(range(n))

    comm = list(range(n))
    k_node = [sum(w for _, w in adj[u]) for u in range(n)]
    sigma_tot = list(k_node)

    for _ in range(20):
        moved = False
        for u in range(n):
            ku = k_node[u]
            if ku <= 0.0:
                continue
            cu = comm[u]
            w_to_comm: dict[int, float] = {}
            for v, w in adj[u]:
                if v != u:
                    cv = comm[v]
                    w_to_comm[cv] = w_to_comm.get(cv, 0.0) + w
            sigma_tot[cu] -= ku
            k_in_cur = w_to_comm.get(cu, 0.0)
            best_c = cu
            best_gain = k_in_cur - (sigma_tot[cu] * ku) / m2
            for c_cand in sorted(w_to_comm):
                if c_cand == cu:
                    continue
                gain = w_to_comm[c_cand] - (sigma_tot[c_cand] * ku) / m2
                if gain > best_gain + 1e-12:
                    best_gain = gain
                    best_c = c_cand
            comm[u] = best_c
            sigma_tot[best_c] += ku
            if best_c != cu:
                moved = True
        if not moved:
            break

    remap: dict[int, int] = {}
    out = [0] * n
    for u, c in enumerate(comm):
        if c not in remap:
            remap[c] = len(remap)
        out[u] = remap[c]
    return out


def _build_synthetic_500_repo(root: Path):
    """Create a 500-file synthetic Python repository with imports, calls, secrets, and a secret path."""
    code_files: dict[str, dict] = {}
    code_edges: list[dict] = []
    corpus_candidates: dict[str, tuple[int, int, str, int]] = {}
    decoded_cache: dict[str, str] = {}
    skipped_files: dict[str, str] = {"assets/logo.bin": "binary"}

    fake_ghp = "ghp_" + "AbCdEf0123456789" * 2 + "XyZw"
    fake_assign = "STRIPE_API_KEY = 'rK9zQpLmN2vXy7Wt4Bc8Df1Hj6'"

    file_idx = 0
    for pkg in range(10):
        pkg_dir = root / "src" / f"pkg{pkg:02d}"
        pkg_dir.mkdir(parents=True, exist_ok=True)
        for mod in range(50):
            rel = f"src/pkg{pkg:02d}/mod{mod:02d}.py"
            fn_name = f"compute_pkg{pkg:02d}_mod{mod:02d}"
            helper_name = f"_helper_{pkg:02d}_{mod:02d}"
            lines = [f'"""Module {pkg:02d}.{mod:02d} handling token_unique_{pkg:02d}_{mod:02d}."""']
            callees: list[str] = []
            calls: list[dict] = []

            if mod > 0:
                prev_rel = f"src/pkg{pkg:02d}/mod{mod - 1:02d}.py"
                prev_fn = f"compute_pkg{pkg:02d}_mod{mod - 1:02d}"
                lines.append(f"from .mod{mod - 1:02d} import {prev_fn}")
                code_edges.append({
                    "source": rel,
                    "target": prev_rel,
                    "line": len(lines),
                    "kind": "import",
                    "confidence": "EXTRACTED",
                })
                callees.append(prev_fn)
                calls.append({"name": prev_fn, "line": len(lines) + 4})

            if pkg > 0 and mod == 0:
                cross_rel = f"src/pkg{pkg - 1:02d}/mod00.py"
                cross_fn = f"compute_pkg{pkg - 1:02d}_mod00"
                lines.append(f"from ..pkg{pkg - 1:02d}.mod00 import {cross_fn}")
                code_edges.append({
                    "source": rel,
                    "target": cross_rel,
                    "line": len(lines),
                    "kind": "import",
                    "confidence": "EXTRACTED",
                })
                callees.append(cross_fn)
                calls.append({"name": cross_fn, "line": len(lines) + 4})

            fn_start = len(lines) + 1
            if pkg == 0 and mod == 0:
                lines.extend([
                    f"def {fn_name}(value: int) -> int:",
                    '    """Core root computation needle_anchor_symbol."""',
                    "    return value * 2 + 1",
                ])
            elif pkg == 9 and mod == 49:
                lines.extend([
                    f"def {fn_name}(svc, value: int) -> int:",
                    '    """Dynamic dispatch caller."""',
                    '    fn = getattr(svc, "compute_pkg00_mod00")',
                    "    return fn(value)",
                ])
            elif pkg == 1 and mod == 1:
                lines.extend([
                    f"def {fn_name}(value: int) -> int:",
                    f'    """Secret redaction test {fake_ghp}."""',
                    f"    {fake_assign}",
                    f"    return compute_pkg01_mod00(value) + 1",
                ])
            else:
                call_expr = f"{callees[0]}(value) + {mod}" if callees else f"value + {mod}"
                lines.extend([
                    f"def {fn_name}(value: int) -> int:",
                    f'    """Compute step {pkg:02d}/{mod:02d}."""',
                    f"    return {call_expr}",
                ])
            fn_end = len(lines)

            hlp_start = len(lines) + 1
            lines.extend([
                f"def {helper_name}(x: int) -> int:",
                f"    return x + {file_idx}",
            ])
            hlp_end = len(lines)

            text = "\n".join(lines) + "\n"
            fp = root / rel
            fp.write_text(text, encoding="utf-8")
            st = os.lstat(fp)
            sha = hashlib.sha256(text.encode("utf-8")).hexdigest()

            sig = f"def {fn_name}(value: int) -> int"
            doc = f"Secret redaction test {fake_ghp}" if (pkg == 1 and mod == 1) else f"Compute step {pkg:02d}/{mod:02d}"
            syms = [
                {
                    "name": fn_name,
                    "kind": "function",
                    "line": fn_start,
                    "end_line": fn_end,
                    "signature": sig,
                    "doc": doc,
                    "callees": callees,
                    "bases": [],
                },
                {
                    "name": helper_name,
                    "kind": "function",
                    "line": hlp_start,
                    "end_line": hlp_end,
                    "signature": f"def {helper_name}(x: int) -> int",
                    "doc": "",
                    "callees": [],
                    "bases": [],
                },
            ]
            code_files[rel] = {
                "lang": "python",
                "loc": len(lines),
                "sha256": sha,
                "symbols": syms,
                "calls": calls,
            }
            corpus_candidates[rel] = (st.st_mtime_ns, st.st_size, "code", 1)
            decoded_cache[rel] = text
            file_idx += 1

    # Add a .env secret path that must be classified as skipped ('secret_path') and never indexed
    env_p = root / ".env"
    env_p.write_text(f"SECRET_TOKEN={fake_ghp}\n", encoding="utf-8")
    env_st = os.lstat(env_p)
    corpus_candidates[".env"] = (env_st.st_mtime_ns, env_st.st_size, "config", 1)

    return code_files, code_edges, corpus_candidates, skipped_files, decoded_cache, fake_ghp, fake_assign


def test_500_file_sync_queries_and_incremental():
    print("[1/6] Testing 500-file batched sync_repo_db, queries, secret redaction, and incremental re-sync...")
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        db_path = root / "verify" / "logs" / "code-index.db"
        code_files, code_edges, corpus_cands, skipped_files, decoded_cache, fake_ghp, fake_assign = (
            _build_synthetic_500_repo(root)
        )
        assert len(code_files) == 500

        t0 = time.perf_counter()
        stats = G.sync_repo_db(
            db_path,
            code_files=code_files,
            code_edges=code_edges,
            corpus_candidates=corpus_cands,
            skipped_files=skipped_files,
            decoded_cache=decoded_cache,
            leaves={},
            pm_edges=[],
            feats=[],
            root_dir=root,
        )
        cold_ms = (time.perf_counter() - t0) * 1000.0
        print(
            f"  500-file cold sync_repo_db: {cold_ms:.1f} ms "
            f"(chunks={stats['total_chunks']}, nodes={stats['total_nodes']}, edges={stats['total_edges']})"
        )

        assert stats["fts5"] is True, "Expected FTS5 to be enabled on this SQLite build"
        assert stats["updated_files"] == 502  # 500 code + 1 .env + 1 skipped binary
        assert stats["removed_files"] == 0
        assert stats["skipped_files"] == 2  # .env (secret_path) + assets/logo.bin (binary)
        # Each of the 500 code files has 2 symbols + 1 module header chunk = 3 chunks/file -> 1500 chunks
        assert stats["total_chunks"] == 1500, f"Unexpected chunk count: {stats['total_chunks']}"
        assert stats["total_nodes"] == 500

        # Fast freshness probe on 500-file repo
        t_f0 = time.perf_counter()
        assert G.is_db_fresh_fast(db_path, root) is True, "Expected is_db_fresh_fast=True on fresh 500-file DB"
        fresh_500_ms = (time.perf_counter() - t_f0) * 1000.0
        print(f"  500-file is_db_fresh_fast: {fresh_500_ms:.2f} ms -> True")

        # Verify PRAGMAs, counts, rowid alignment, and secret redaction directly in DB
        conn = G.open_db(db_path, create=False)
        try:
            jm = conn.execute("PRAGMA journal_mode").fetchone()[0].lower()
            sync_mode = conn.execute("PRAGMA synchronous").fetchone()[0]
            temp_store = conn.execute("PRAGMA temp_store").fetchone()[0]
            cache_sz = conn.execute("PRAGMA cache_size").fetchone()[0]
            assert jm == "wal", f"Expected WAL journal_mode, got {jm}"
            assert sync_mode == 1, f"Expected synchronous=NORMAL (1), got {sync_mode}"
            assert temp_store == 2, f"Expected temp_store=MEMORY (2), got {temp_store}"
            assert cache_sz == -32000, f"Expected cache_size=-32000, got {cache_sz}"

            sym_cnt = conn.execute("SELECT COUNT(*) FROM symbols").fetchone()[0]
            assert sym_cnt == 1000, f"Expected 1000 symbols, got {sym_cnt}"

            chunk_ids = [r[0] for r in conn.execute("SELECT id FROM chunks ORDER BY id").fetchall()]
            fts_docsize_ids = [r[0] for r in conn.execute("SELECT id FROM chunks_fts_docsize ORDER BY id").fetchall()]
            fts_match_ids = [
                r[0]
                for r in conn.execute(
                    "SELECT chunks_fts.rowid FROM chunks_fts JOIN chunks c ON c.id = chunks_fts.rowid "
                    "WHERE chunks_fts MATCH 'src' ORDER BY chunks_fts.rowid"
                ).fetchall()
            ]
            assert chunk_ids == fts_docsize_ids == fts_match_ids == list(range(1, 1501)), (
                "chunks.id != chunks_fts.rowid alignment!"
            )

            # Secret redaction checks
            leaked_chunks = conn.execute(
                "SELECT COUNT(*) FROM chunks WHERE text_redacted LIKE ? OR text_redacted LIKE ?",
                (f"%{fake_ghp}%", "%rK9zQpLmN2vXy7Wt4Bc8Df1Hj6%"),
            ).fetchone()[0]
            assert leaked_chunks == 0, "Raw secret leaked into chunks table!"
            leaked_syms = conn.execute(
                "SELECT COUNT(*) FROM symbols WHERE signature LIKE ? OR doc LIKE ?",
                (f"%{fake_ghp}%", f"%{fake_ghp}%"),
            ).fetchone()[0]
            assert leaked_syms == 0, "Raw secret leaked into symbols table!"
            env_chunks = conn.execute("SELECT COUNT(*) FROM chunks WHERE file = '.env'").fetchone()[0]
            assert env_chunks == 0, ".env file must never produce chunks!"
            redacted_cnt = conn.execute(
                "SELECT COUNT(*) FROM chunks WHERE file = 'src/pkg01/mod01.py' AND text_redacted LIKE '%[redacted]%'"
            ).fetchone()[0]
            assert redacted_cnt >= 1, "Expected [redacted] marker in src/pkg01/mod01.py chunk"

            # query_def
            rc_d, defs = G.query_def(conn, "compute_pkg00_mod00")
            assert rc_d == 0 and len(defs) == 1 and defs[0]["file"] == "src/pkg00/mod00.py"
            rc_d2, defs2 = G.query_def(conn, "mod05.py::compute_pkg03_mod05")
            assert rc_d2 == 0 and len(defs2) == 1 and defs2[0]["file"] == "src/pkg03/mod05.py"
            rc_miss, _ = G.query_def(conn, "nonexistent_symbol_xyz")
            assert rc_miss == 4

            # query_callers (graph + FTS5-prefiltered lexical-only reflection caller)
            rc_c, callers = G.query_callers(conn, "compute_pkg00_mod00", root)
            assert rc_c == 0
            graph_files = {g["file"] for g in callers["graph_callers"]}
            lex_files = {g["file"] for g in callers["lexical_only_callers"]}
            assert "src/pkg00/mod01.py" in graph_files, f"Missing graph caller: {graph_files}"
            assert "src/pkg01/mod00.py" in graph_files, f"Missing cross-pkg graph caller: {graph_files}"
            assert "src/pkg09/mod49.py" in lex_files, f"Missing lexical-only reflection caller: {lex_files}"

            # explain_target
            rc_e, expl = G.explain_target(conn, "src/pkg00/mod01.py")
            assert rc_e == 0
            assert expl["node"]["id"] == "file:src/pkg00/mod01.py"
            assert "src/pkg00/mod00.py" in expl["upstream"]
            assert "src/pkg00/mod02.py" in expl["downstream"]
            assert expl["community"] is not None
            assert len(expl["symbols"]) == 2

            # find_shortest_path (pkg00/mod03 -> pkg00/mod00 = 3 hops)
            rc_p, path_res = G.find_shortest_path(conn, "src/pkg00/mod03.py", "src/pkg00/mod00.py")
            assert rc_p == 0 and path_res["hop_count"] == 3 and path_res["weakest_confidence"] == "EXACT"
        finally:
            conn.close()

        # FTS5 search_db checks
        sres = G.search_db(db_path, "needle_anchor_symbol", root_dir=root, enable_literal_floor=False)
        assert sres["backend"] == "builtin-fts5"
        assert sres["results"] and sres["results"][0]["file"] == "src/pkg00/mod00.py"

        sres_sec = G.search_db(db_path, "compute_pkg01_mod01", root_dir=root, enable_literal_floor=False)
        assert sres_sec["results"]
        assert fake_ghp not in sres_sec["results"][0]["snippet"]
        assert "rK9zQpLmN2vXy7Wt4Bc8Df1Hj6" not in sres_sec["results"][0]["snippet"]

        # Verify direct _insert_chunk still works cleanly after batched sync (no AUTOINCREMENT collision)
        conn_ic = G.open_db(db_path, create=False)
        try:
            with conn_ic:
                G._insert_chunk(
                    conn_ic,
                    True,
                    file="virtual/manual.py",
                    kind="code",
                    title="manual.py: manual_probe",
                    symbol="manual_probe",
                    start_line=1,
                    end_line=2,
                    raw_text="def manual_probe(): return 42",
                )
            r_m = conn_ic.execute("SELECT id FROM chunks WHERE file = 'virtual/manual.py'").fetchone()
            assert r_m is not None and r_m["id"] == 1501
            m_hit = conn_ic.execute(
                "SELECT c.id, c.file FROM chunks_fts JOIN chunks c ON c.id = chunks_fts.rowid WHERE chunks_fts MATCH 'manual_probe'"
            ).fetchall()
            assert len(m_hit) == 1 and m_hit[0]["id"] == 1501
            with conn_ic:
                G._delete_file_rows(conn_ic, "virtual/manual.py", True)
        finally:
            conn_ic.close()

        # Incremental re-sync: modify 1 file + delete 1 file
        mod_rel = "src/pkg02/mod10.py"
        del_rel = "src/pkg04/mod20.py"

        new_mod_text = (
            '"""Modified module with brandnew_incremental_token_987."""\n'
            "from .mod09 import compute_pkg02_mod09\n"
            "def compute_pkg02_mod10_v2(value: int) -> int:\n"
            '    """Updated symbol."""\n'
            "    return compute_pkg02_mod09(value) + 99\n"
        )
        mod_fp = root / mod_rel
        mod_fp.write_text(new_mod_text, encoding="utf-8")
        # Ensure mtime_ns differs even on coarse filesystems
        mod_st = os.lstat(mod_fp)
        os.utime(mod_fp, ns=(mod_st.st_atime_ns, mod_st.st_mtime_ns + 1_000_000))
        mod_st = os.lstat(mod_fp)

        (root / del_rel).unlink()
        del code_files[del_rel]
        del corpus_cands[del_rel]
        decoded_cache.pop(del_rel, None)
        code_edges = [e for e in code_edges if e["source"] != del_rel and e["target"] != del_rel]

        code_files[mod_rel] = {
            "lang": "python",
            "loc": len(new_mod_text.splitlines()),
            "sha256": hashlib.sha256(new_mod_text.encode("utf-8")).hexdigest(),
            "symbols": [
                {
                    "name": "compute_pkg02_mod10_v2",
                    "kind": "function",
                    "line": 3,
                    "end_line": 5,
                    "signature": "def compute_pkg02_mod10_v2(value: int) -> int",
                    "doc": "Updated symbol.",
                    "callees": ["compute_pkg02_mod09"],
                    "bases": [],
                }
            ],
            "calls": [{"name": "compute_pkg02_mod09", "line": 5}],
        }
        corpus_cands[mod_rel] = (mod_st.st_mtime_ns, mod_st.st_size, "code", 1)
        decoded_cache[mod_rel] = new_mod_text

        t1 = time.perf_counter()
        inc_stats = G.sync_repo_db(
            db_path,
            code_files=code_files,
            code_edges=code_edges,
            corpus_candidates=corpus_cands,
            skipped_files=skipped_files,
            decoded_cache=decoded_cache,
            leaves={},
            pm_edges=[],
            feats=[],
            root_dir=root,
        )
        inc_ms = (time.perf_counter() - t1) * 1000.0
        print(
            f"  Incremental sync (1 mod + 1 del): {inc_ms:.1f} ms "
            f"(updated={inc_stats['updated_files']}, removed={inc_stats['removed_files']}, chunks={inc_stats['total_chunks']})"
        )
        assert inc_stats["updated_files"] == 1, f"Expected updated_files=1, got {inc_stats['updated_files']}"
        assert inc_stats["removed_files"] == 1
        assert G.is_db_fresh_fast(db_path, root) is True, "Expected fresh DB after incremental sync"
        # Deleted 3 chunks from del_rel, replaced 3 chunks in mod_rel with 2 chunks -> 1500 - 3 - 3 + 2 = 1496
        assert inc_stats["total_chunks"] == 1496, f"Expected 1496 chunks, got {inc_stats['total_chunks']}"

        conn2 = G.open_db(db_path, create=False)
        try:
            # Verify exact chunks.id == chunks_fts.rowid parity after delete+update
            c_ids = [r[0] for r in conn2.execute("SELECT id FROM chunks ORDER BY id").fetchall()]
            f_doc_ids = [r[0] for r in conn2.execute("SELECT id FROM chunks_fts_docsize ORDER BY id").fetchall()]
            f_match_ids = [
                r[0]
                for r in conn2.execute(
                    "SELECT chunks_fts.rowid FROM chunks_fts JOIN chunks c ON c.id = chunks_fts.rowid "
                    "WHERE chunks_fts MATCH 'src' ORDER BY chunks_fts.rowid"
                ).fetchall()
            ]
            assert c_ids == f_doc_ids == f_match_ids and len(c_ids) == 1496, (
                "chunks_fts rowids corrupted after incremental sync!"
            )
            # New chunks for mod_rel must have strictly monotonic IDs > previous max (1501)
            mod_ids = [r[0] for r in conn2.execute("SELECT id FROM chunks WHERE file = ? ORDER BY id", (mod_rel,)).fetchall()]
            assert len(mod_ids) == 2 and min(mod_ids) > 1501, f"Expected monotonic IDs > 1501, got {mod_ids}"
            # Deleted file completely absent
            assert conn2.execute("SELECT COUNT(*) FROM files WHERE path = ?", (del_rel,)).fetchone()[0] == 0
            assert conn2.execute("SELECT COUNT(*) FROM symbols WHERE file = ?", (del_rel,)).fetchone()[0] == 0
            assert conn2.execute("SELECT COUNT(*) FROM chunks WHERE file = ?", (del_rel,)).fetchone()[0] == 0
            # Symbol table updated
            assert G.query_def(conn2, "compute_pkg02_mod10")[0] == 4
            assert G.query_def(conn2, "compute_pkg02_mod10_v2")[0] == 0
            assert G.query_def(conn2, "compute_pkg04_mod20")[0] == 4
        finally:
            conn2.close()

        # FTS5 searches confirm deleted/old tokens are gone and new + untouched tokens resolve cleanly
        assert not G.search_db(db_path, "token_unique_04_20", root_dir=root, enable_literal_floor=False)["results"]
        assert not G.search_db(db_path, "token_unique_02_10", root_dir=root, enable_literal_floor=False)["results"]
        new_hit = G.search_db(db_path, "brandnew_incremental_token_987", root_dir=root, enable_literal_floor=False)
        assert new_hit["results"] and new_hit["results"][0]["file"] == mod_rel
        untouched_hit = G.search_db(db_path, "token_unique_07_33", root_dir=root, enable_literal_floor=False)
        assert untouched_hit["results"] and untouched_hit["results"][0]["file"] == "src/pkg07/mod33.py"

        # Verify FTS5-disabled fallback still works cleanly
        old_fts = G._FTS5_AVAILABLE
        try:
            G._FTS5_AVAILABLE = False
            nofts_db = root / "verify" / "logs" / "code-index-nofts.db"
            subset_files = {k: code_files[k] for k in list(code_files)[:10]}
            subset_cands = {k: corpus_cands[k] for k in subset_files}
            nf_stats = G.sync_repo_db(
                nofts_db,
                code_files=subset_files,
                code_edges=[],
                corpus_candidates=subset_cands,
                skipped_files={},
                decoded_cache=decoded_cache,
                leaves={},
                pm_edges=[],
                feats=[],
                root_dir=root,
            )
            assert nf_stats["fts5"] is False and nf_stats["total_chunks"] == 30
            nf_res = G.search_db(nofts_db, "needle_anchor_symbol", root_dir=root, enable_literal_floor=False)
            assert nf_res["backend"] == "builtin" and nf_res["results"][0]["file"] == "src/pkg00/mod00.py"
        finally:
            G._FTS5_AVAILABLE = old_fts


def test_warm_db_handle():
    print("[2/6] Testing WarmDbHandle persistence, read-only enforcement, and WAL/DB reopen...")
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        db_path = root / "verify" / "logs" / "warm.db"

        # Missing DB raises FileNotFoundError
        with G.WarmDbHandle(db_path) as missing_h:
            try:
                missing_h.get()
                raise AssertionError("Expected FileNotFoundError for missing DB")
            except FileNotFoundError:
                pass

        # Seed initial DB
        p1 = root / "src" / "alpha.py"
        p1.parent.mkdir(parents=True, exist_ok=True)
        txt1 = "def alpha_v1():\n    return 1\n"
        p1.write_text(txt1, encoding="utf-8")
        st1 = os.lstat(p1)
        G.sync_repo_db(
            db_path,
            code_files={"src/alpha.py": {"lang": "python", "loc": 2, "symbols": [{"name": "alpha_v1", "kind": "function", "line": 1, "end_line": 2}]}},
            code_edges=[],
            corpus_candidates={"src/alpha.py": (st1.st_mtime_ns, st1.st_size, "code", 1)},
            skipped_files={},
            decoded_cache={"src/alpha.py": txt1},
            leaves={},
            pm_edges=[],
            feats=[],
            root_dir=root,
        )

        with G.WarmDbHandle(db_path) as handle:
            c1 = handle.get()
            c2 = handle.get()
            assert isinstance(c1, sqlite3.Connection)
            assert c1 is c2, "WarmDbHandle must return the exact same Connection when DB is unchanged!"

            # Enforce read-only
            try:
                c1.execute("INSERT INTO meta(k, v) VALUES('ro_test', 'fail')")
                raise AssertionError("WarmDbHandle connection should be read-only!")
            except sqlite3.OperationalError:
                pass

            # Confirm search_db works with warm conn without closing it
            res1 = G.search_db(db_path, "alpha_v1", root_dir=root, enable_literal_floor=False, conn=c1)
            assert res1["results"] and res1["results"][0]["file"] == "src/alpha.py"
            assert handle.get() is c1

            # Update DB while handle is open -> must transparently close & reopen
            txt2 = "def alpha_v2():\n    return 2\n"
            p1.write_text(txt2, encoding="utf-8")
            st2 = os.lstat(p1)
            os.utime(p1, ns=(st2.st_atime_ns, st2.st_mtime_ns + 2_000_000))
            st2 = os.lstat(p1)
            G.sync_repo_db(
                db_path,
                code_files={"src/alpha.py": {"lang": "python", "loc": 2, "symbols": [{"name": "alpha_v2", "kind": "function", "line": 1, "end_line": 2}]}},
                code_edges=[],
                corpus_candidates={"src/alpha.py": (st2.st_mtime_ns, st2.st_size, "code", 1)},
                skipped_files={},
                decoded_cache={"src/alpha.py": txt2},
                leaves={},
                pm_edges=[],
                feats=[],
                root_dir=root,
            )

            c3 = handle.get()
            assert c3 is not c1, "WarmDbHandle must reopen connection after DB update!"
            c4 = handle.get()
            assert c4 is c3, "WarmDbHandle must reuse newly reopened connection when unchanged!"
            assert G.query_def(c3, "alpha_v2")[0] == 0
            assert G.query_def(c3, "alpha_v1")[0] == 4

            # Idempotent close + clean reopen
            handle.close()
            handle.close()
            c5 = handle.get()
            assert c5 is not c3 and G.query_def(c5, "alpha_v2")[0] == 0
    print("  WarmDbHandle checks passed!")


def test_is_db_fresh_fast():
    print("[3/6] Testing is_db_fresh_fast...")
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        db_path = root / "verify" / "logs" / "fresh.db"

        # Nonexistent DB -> False
        assert G.is_db_fresh_fast(db_path, root) is False

        # Empty initialized DB (never synced) -> False
        empty_conn = G.open_db(db_path, create=True)
        empty_conn.close()
        assert G.is_db_fresh_fast(db_path, root) is False

        # Sync 3 tracked files
        cands = {}
        cfiles = {}
        dcache = {}
        for i in range(3):
            rel = f"src/f{i}.py"
            fp = root / rel
            fp.parent.mkdir(parents=True, exist_ok=True)
            txt = f"def func_{i}():\n    return {i}\n"
            fp.write_text(txt, encoding="utf-8")
            st = os.lstat(fp)
            cands[rel] = (st.st_mtime_ns, st.st_size, "code", 1)
            cfiles[rel] = {"lang": "python", "loc": 2, "symbols": [{"name": f"func_{i}", "kind": "function", "line": 1, "end_line": 2}]}
            dcache[rel] = txt

        G.sync_repo_db(
            db_path,
            code_files=cfiles,
            code_edges=[],
            corpus_candidates=cands,
            skipped_files={},
            decoded_cache=dcache,
            leaves={},
            pm_edges=[],
            feats=[],
            root_dir=root,
        )
        t0 = time.perf_counter()
        fresh_ok = G.is_db_fresh_fast(db_path, root)
        probe_ms = (time.perf_counter() - t0) * 1000.0
        assert fresh_ok is True, "Expected is_db_fresh_fast=True when clean!"
        print(f"  is_db_fresh_fast clean check: {probe_ms:.2f} ms -> True")

        # Edit 1 file (size + mtime change) -> False
        f1 = root / "src/f1.py"
        txt_edit = "def func_1():\n    return 100\n"
        f1.write_text(txt_edit, encoding="utf-8")
        st_e = os.lstat(f1)
        os.utime(f1, ns=(st_e.st_atime_ns, st_e.st_mtime_ns + 5_000_000))
        assert G.is_db_fresh_fast(db_path, root) is False, "Expected False after editing file!"

        # Re-sync -> True
        st_e = os.lstat(f1)
        cands["src/f1.py"] = (st_e.st_mtime_ns, st_e.st_size, "code", 1)
        dcache["src/f1.py"] = txt_edit
        G.sync_repo_db(
            db_path,
            code_files=cfiles,
            code_edges=[],
            corpus_candidates=cands,
            skipped_files={},
            decoded_cache=dcache,
            leaves={},
            pm_edges=[],
            feats=[],
            root_dir=root,
        )
        assert G.is_db_fresh_fast(db_path, root) is True

        # Same-size mtime touch -> False
        os.utime(f1, ns=(st_e.st_atime_ns, st_e.st_mtime_ns + 9_000_000))
        assert G.is_db_fresh_fast(db_path, root) is False, "Expected False after mtime_ns change!"

        # Restore mtime -> True, then delete file -> False
        os.utime(f1, ns=(st_e.st_atime_ns, st_e.st_mtime_ns))
        assert G.is_db_fresh_fast(db_path, root) is True
        (root / "src/f2.py").unlink()
        assert G.is_db_fresh_fast(db_path, root) is False, "Expected False after deleting file!"

        # Recreate f2 and corrupt schema version -> False
        (root / "src/f2.py").write_text(dcache["src/f2.py"], encoding="utf-8")
        st2 = os.lstat(root / "src/f2.py")
        cands["src/f2.py"] = (st2.st_mtime_ns, st2.st_size, "code", 1)
        G.sync_repo_db(
            db_path,
            code_files=cfiles,
            code_edges=[],
            corpus_candidates=cands,
            skipped_files={},
            decoded_cache=dcache,
            leaves={},
            pm_edges=[],
            feats=[],
            root_dir=root,
        )
        assert G.is_db_fresh_fast(db_path, root) is True
        c_ver = G.open_db(db_path, create=False)
        c_ver.execute("PRAGMA user_version = 999")
        c_ver.commit()
        c_ver.close()
        assert G.is_db_fresh_fast(db_path, root) is False, "Expected False on mismatched schema version!"
    print("  is_db_fresh_fast checks passed!")


def test_batched_corpus_index_db():
    print("[4/6] Testing batched corpus_index_db (initial + incremental update/delete)...")
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        work = root / "work"
        src = root / "ref_lib"
        work.mkdir()
        src.mkdir()
        (src / "LICENSE").write_text("MIT License\nPermission is hereby granted, free of charge...\n", encoding="utf-8")
        for i in range(25):
            (src / f"mod_{i:02d}.py").write_text(
                f"def ref_fn_{i:02d}(x):\n    # corpustoken_{i:02d}\n    return x + {i}\n",
                encoding="utf-8",
            )

        def _mini_extract(rel: str, txt: str) -> dict:
            syms = []
            for idx, ln in enumerate(txt.splitlines(), 1):
                if ln.startswith("def "):
                    nm = ln[4:].split("(", 1)[0].strip()
                    syms.append({"name": nm, "kind": "function", "line": idx, "end_line": idx + 2, "signature": ln})
            return {"symbols": syms}

        old_cwd = os.getcwd()
        try:
            os.chdir(work)
            rc, res = G.corpus_index_db(
                "demo-ref",
                str(src),
                allow_license=False,
                code_exts={".py"},
                doc_exts={".md"},
                config_names=set(),
                lockfiles=set(),
                skip_dirs={".git"},
                extract_fn=_mini_extract,
            )
            assert rc == 0 and res["file_count"] == 25 and res["updated_files"] == 25
            rc_s, sres = G.corpus_search_db("demo-ref", "corpustoken_12")
            assert rc_s == 0 and sres["results"][0]["file"] == "mod_12.py"

            # Modify 1 + delete 1 in reference corpus
            p_mod = src / "mod_05.py"
            p_mod.write_text("def replacement_five(x):\n    # freshcorpustoken_05\n    return x * 100\n", encoding="utf-8")
            st_m = os.lstat(p_mod)
            os.utime(p_mod, ns=(st_m.st_atime_ns, st_m.st_mtime_ns + 5_000_000))
            (src / "mod_24.py").unlink()

            rc2, res2 = G.corpus_index_db(
                "demo-ref",
                str(src),
                allow_license=False,
                code_exts={".py"},
                doc_exts={".md"},
                config_names=set(),
                lockfiles=set(),
                skip_dirs={".git"},
                extract_fn=_mini_extract,
            )
            assert rc2 == 0 and res2["file_count"] == 24 and res2["updated_files"] == 1
            assert G.corpus_search_db("demo-ref", "freshcorpustoken_05")[0] == 0
            assert G.corpus_search_db("demo-ref", "corpustoken_05")[0] == 4
            assert G.corpus_search_db("demo-ref", "corpustoken_24")[0] == 4
        finally:
            os.chdir(old_cwd)
    print("  Batched corpus_index_db checks passed!")


def test_louvain_deterministic_parity():
    print("[5/6] Testing _louvain_partition 100% bit-for-bit parity & speedup...")
    # 1. Edge cases
    assert G._louvain_partition(0, []) == _louvain_reference(0, []) == []
    assert G._louvain_partition(1, [[]]) == _louvain_reference(1, [[]]) == [0]
    assert G._louvain_partition(5, [[] for _ in range(5)]) == _louvain_reference(5, [[] for _ in range(5)])
    # Self-loop-only + isolated mix
    self_adj = [[(0, 2.0)], [(1, 1.0), (2, 1.0)], [(1, 1.0)], []]
    assert G._louvain_partition(4, self_adj) == _louvain_reference(4, self_adj)

    # 2. Fixed structured graphs: two 6-cliques + weak bridge + 3 isolated nodes
    fixed_adj: list[list[tuple[int, float]]] = [[] for _ in range(15)]
    for base in (0, 6):
        for i in range(6):
            for j in range(i + 1, 6):
                fixed_adj[base + i].append((base + j, 1.0))
                fixed_adj[base + j].append((base + i, 1.0))
    fixed_adj[0].append((6, 0.25))
    fixed_adj[6].append((0, 0.25))
    p_opt = G._louvain_partition(15, fixed_adj)
    p_ref = _louvain_reference(15, fixed_adj)
    assert p_opt == p_ref
    assert len(set(p_opt[:6])) == 1 and len(set(p_opt[6:12])) == 1 and p_opt[0] != p_opt[6]
    # Determinism on repeat calls
    assert G._louvain_partition(15, fixed_adj) == p_opt

    # 3. 150 seeded random graphs (varying densities, non-dyadic floats, self-loops, zero weights)
    rng = random.Random(20261227)
    for trial in range(150):
        n = rng.randint(1, 120)
        adj: list[list[tuple[int, float]]] = [[] for _ in range(n)]
        for _ in range(rng.randint(0, n * 4)):
            u, v = rng.randrange(n), rng.randrange(n)
            w = rng.choice([0.0, 0.25, 0.4, 0.5, 0.8, 1.0, 1.3333333, 2.7])
            adj[u].append((v, w))
            if u != v:
                adj[v].append((u, w))
        got = G._louvain_partition(n, adj)
        exp = _louvain_reference(n, adj)
        assert got == exp, f"Louvain parity mismatch on seeded trial {trial} (n={n})"

    # 4. Benchmark on 1500-node modular graph with 20% isolated nodes
    n_big = 1500
    big_adj: list[list[tuple[int, float]]] = [[] for _ in range(n_big)]
    for blk in range(30):
        base = blk * 40
        for i in range(40):
            for j in range(i + 1, min(40, i + 6)):
                big_adj[base + i].append((base + j, 1.0))
                big_adj[base + j].append((base + i, 1.0))
        if blk < 29:
            big_adj[base].append((base + 40, 0.4))
            big_adj[base + 40].append((base, 0.4))

    ref_res = _louvain_reference(n_big, big_adj)
    opt_res = G._louvain_partition(n_big, big_adj)
    assert opt_res == ref_res, "Louvain parity mismatch on 1500-node benchmark graph!"

    runs = 15
    t0 = time.perf_counter()
    for _ in range(runs):
        _louvain_reference(n_big, big_adj)
    t1 = time.perf_counter()
    for _ in range(runs):
        G._louvain_partition(n_big, big_adj)
    t2 = time.perf_counter()
    ref_ms = (t1 - t0) / runs * 1000.0
    opt_ms = (t2 - t1) / runs * 1000.0
    print(f"  Louvain 1500-node modular parity OK: ref={ref_ms:.2f}ms opt={opt_ms:.2f}ms ({ref_ms / opt_ms:.2f}x)")


def test_static_invariants():
    print("[6/6] Testing AST stdlib-only compliance and critical invariants...")
    src = GRAPH_PY.read_text(encoding="utf-8")
    assert "sys.dont_write_bytecode = True" in src, "Missing sys.dont_write_bytecode = True!"
    assert '.lstrip("./")' not in src and ".lstrip('./')" not in src, "Forbidden dotfile .lstrip('./') found!"
    assert (chr(126) * 4) not in src, "Forbidden four consecutive tildes found in _smort_graph.py!"

    allowed = set(sys.stdlib_module_names) | {"_smort_lib"}
    tree = ast.parse(src, filename=GRAPH_PY.name)
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                top = alias.name.split(".")[0]
                assert top in allowed, f"Non-stdlib import '{alias.name}' in _smort_graph.py"
        elif isinstance(node, ast.ImportFrom) and node.module:
            top = node.module.split(".")[0]
            assert top in allowed, f"Non-stdlib from-import '{node.module}' in _smort_graph.py"
    print("  AST stdlib-only & critical invariant checks passed!")


def test_audit_graph_fts_security_and_viz_regressions():
    print("[7/7] Testing FTS5 syntax/NEAR, LIKE escaping, 600-file batching, Tarjan deep chain, WarmDbHandle data_version, LEANE, and _smort_viz security/Canvas...")
    import json
    import re
    import _smort_viz as V

    # 1. FTS5 NEAR, AND NOT, malformed consecutive boolean operators, underscore-only queries
    c_mem = sqlite3.connect(":memory:")
    c_mem.execute("CREATE VIRTUAL TABLE t USING fts5(a, tokenize='unicode61')")
    c_mem.execute("INSERT INTO t VALUES ('hello alpha beta world foo_bar baz qux')")
    for q, exp_hits in (
        ("hello NEAR/3 world", 1),
        ("hello NEAR/1 world", 0),
        ("hello NEAR world", 1),
        ("NEAR(hello world, 3)", 1),
        ("hello AND NOT qux", 0),
        ("hello AND NOT missing", 1),
        ("hello AND OR world", 1),
        ("hello OR NOT world", 1),
        ("foo_bar NEAR/2 qux", 1),
        ("NEAR", 0),
        ("___", 0),
    ):
        sq, _, _ = G.build_fts5_queries(q)
        hits = len(c_mem.execute("SELECT * FROM t WHERE t MATCH ?", (sq,)).fetchall()) if sq else 0
        assert hits == exp_hits, f"FTS5 query {q!r} -> {sq!r} got {hits}, expected {exp_hits}"
    c_mem.close()

    # 2. LIKE wildcard escaping (a_b.py vs axb.py), find_shortest_path src==dst hop_count & parallel-edge hub fix,
    #    600-file query_cross_artifact_context batching (> SQLite 999 var limit), & 2000-node deep Tarjan chain
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        db_path = root / "verify" / "logs" / "audit.db"
        (root / "src").mkdir(parents=True)
        for fn in ("a_b.py", "axb.py"):
            p = root / "src" / fn
            p.write_text(f"def shared_fn():\n    return '{fn}'\n", encoding="utf-8")
        # Lesson with secret in topic + PRD.md with secret -> must NEVER leak into nodes.meta_json or glossary!
        fake_tok = "ghp_" + "9876543210abcdef" * 2 + "ABCD"
        (root / "verify/lessons").mkdir(parents=True)
        (root / "verify/lessons/l.jsonl").write_text(
            json.dumps({"topic": f"auth {fake_tok}", "note": "check src/a_b.py", "outcome": f"warn {fake_tok}"}) + "\n",
            encoding="utf-8",
        )
        (root / "PRD.md").write_text(f"FR-1: S1.C1 uses {fake_tok} bearer rotation\n", encoding="utf-8")
        # Internal symlink dir pointing to .env must be rejected by extract_redacted_snippet
        (root / ".env").write_text(f"TOP_SECRET={fake_tok}\n", encoding="utf-8")
        (root / "sub").mkdir()
        (root / "sub/link_env").symlink_to(root / ".env")

        st_ab = os.lstat(root / "src/a_b.py")
        st_ax = os.lstat(root / "src/axb.py")
        cfiles = {
            "src/a_b.py": {"lang": "python", "loc": 2, "symbols": [{"name": "shared_fn", "kind": "function", "line": 1, "end_line": 2}]},
            "src/axb.py": {"lang": "python", "loc": 2, "symbols": [{"name": "shared_fn", "kind": "function", "line": 1, "end_line": 2}]},
        }
        cands = {
            "src/a_b.py": (st_ab.st_mtime_ns, st_ab.st_size, "code", 1),
            "src/axb.py": (st_ax.st_mtime_ns, st_ax.st_size, "code", 0),  # untracked indexed file!
        }
        G.sync_repo_db(
            db_path,
            code_files=cfiles,
            code_edges=[],
            corpus_candidates=cands,
            skipped_files={},
            decoded_cache={"src/a_b.py": "def shared_fn():\n    return 'a_b.py'\n", "src/axb.py": "def shared_fn():\n    return 'axb.py'\n"},
            leaves={"S1.C1": {"Name": f"Auth {fake_tok}", "Source path": "src/**", "Status": "working", "Requirements": "FR-1"}},
            pm_edges=[],
            feats=[],
            root_dir=root,
        )

        # Verify zero secret leakage anywhere in SQLite DB bytes (nodes.meta_json, status, glossary, chunks)
        raw_db = db_path.read_bytes()
        assert fake_tok.encode("utf-8") not in raw_db, "Secret leaked into SQLite DB!"
        # Verify extract_redacted_snippet refuses secret via symlinked path
        _, _, sn_sym = G.extract_redacted_snippet(root, "sub/link_env", 1, 2, ["secret"])
        assert fake_tok not in sn_sym

        conn = G.open_db(db_path, create=False, read_only=True)
        try:
            rc_d, defs = G.query_def(conn, "a_b.py::shared_fn")
            assert rc_d == 0 and len(defs) == 1 and defs[0]["file"] == "src/a_b.py", defs
            rc_e, expl = G.explain_target(conn, "a_b.py")
            assert rc_e == 0 and expl["node"]["path"] == "src/a_b.py", expl
            rc_same, psame = G.find_shortest_path(conn, "src/a_b.py", "src/a_b.py")
            assert rc_same == 0 and psame["hop_count"] == 0 and psame["cost"] == 0.0, psame
            # 600-file batch query_cross_artifact_context must not fail with too many SQL variables
            ctx_big = G.query_cross_artifact_context(conn, [f"src/f{i}.py" for i in range(600)], ["S1.C1"])
            assert isinstance(ctx_big["lessons"], list)
        finally:
            conn.close()

        # is_db_fresh_fast catches (a) newly created file in src/ and (b) modified untracked tracked=0 file!
        assert G.is_db_fresh_fast(db_path, root) is True
        new_p = root / "src/brand_new.py"
        new_p.write_text("x = 1\n", encoding="utf-8")
        assert G.is_db_fresh_fast(db_path, root) is False, "Expected False after adding new file in indexed dir!"
        new_p.unlink()
        # Re-sync so sync_dir_mtimes reflects clean src/, then touch untracked (tracked=0) axb.py!
        G.sync_repo_db(
            db_path, code_files=cfiles, code_edges=[], corpus_candidates=cands, skipped_files={},
            decoded_cache={"src/a_b.py": "def shared_fn():\n    return 'a_b.py'\n", "src/axb.py": "def shared_fn():\n    return 'axb.py'\n"},
            leaves={}, pm_edges=[], feats=[], root_dir=root, force=True,
        )
        assert G.is_db_fresh_fast(db_path, root) is True
        ax_p = root / "src/axb.py"
        os.utime(ax_p, ns=(st_ax.st_atime_ns, st_ax.st_mtime_ns + 5_000_000))
        assert G.is_db_fresh_fast(db_path, root) is False, "Expected False after modifying untracked indexed file!"

        # WarmDbHandle recovers from externally closed connection & detects same-size WAL write via data_version
        with G.WarmDbHandle(db_path) as wh:
            hc1 = wh.get()
            hc1.close()
            hc2 = wh.get()
            assert hc2 is not hc1 and hc2.execute("SELECT 1").fetchone()[0] == 1
            # Same-size meta update with restored mtime_ns (simulates coarse filesystem!)
            db_st0 = os.stat(db_path)
            wconn = G.open_db(db_path, create=False)
            wconn.execute("INSERT OR REPLACE INTO meta(k, v) VALUES('dv_probe', 'aaaa')")
            wconn.commit()
            wconn.close()
            hc3 = wh.get()
            assert hc3 is not hc2
            db_st1 = os.stat(db_path)
            wconn2 = G.open_db(db_path, create=False)
            wconn2.execute("INSERT OR REPLACE INTO meta(k, v) VALUES('dv_probe', 'bbbb')")
            wconn2.commit()
            wconn2.close()
            os.utime(db_path, ns=(db_st1.st_atime_ns, db_st1.st_mtime_ns))
            hc4 = wh.get()
            assert hc4 is not hc3
            assert hc4.execute("SELECT v FROM meta WHERE k = 'dv_probe'").fetchone()[0] == "bbbb"

    # 3. Tarjan iterative analysis on 2000-node deep chain (zero RecursionError) + Dijkstra parallel-edge hub fix
    c_deep = sqlite3.connect(":memory:")
    c_deep.row_factory = sqlite3.Row
    G.ensure_schema(c_deep)
    c_deep.executemany(
        "INSERT INTO nodes VALUES(?,?,?,?,?,?,?,?)",
        [(f"file:src/n{i:04d}.py", "code", f"n{i:04d}.py", f"src/n{i:04d}.py", 1, "", 0, "{}") for i in range(2000)],
    )
    c_deep.executemany(
        "INSERT INTO edges VALUES(?,?,?,?,?,?,?,?)",
        [(f"file:src/n{i:04d}.py", f"file:src/n{i+1:04d}.py", "imports", "EXACT", 1.0, f"src/n{i:04d}.py", 1, "imp") for i in range(1999)],
    )
    # Add 25 parallel call edges between n0001 and n0002 to prove distinct-neighbor degree prevents false hub penalty
    c_deep.executemany(
        "INSERT INTO edges VALUES(?,?,?,?,?,?,?,?)",
        [("file:src/n0001.py", "file:src/n0002.py", "calls", "EXACT", 0.8, "src/n0001.py", k + 2, "call") for k in range(25)],
    )
    c_deep.commit()
    st_deep = G.analyze_graph_structure(c_deep)
    assert len(st_deep["articulation_points"]) == 1998 and len(st_deep["bridges"]) == 1999
    rc_dp, p_dp = G.find_shortest_path(c_deep, "src/n0000.py", "src/n0003.py")
    assert rc_dp == 0 and p_dp["hop_count"] == 3 and p_dp["cost"] == 3.0, p_dp
    c_deep.close()

    # 4. format_leane budget strictness, hits_clipped vs locator_only, colon paths, and zero-match escaping
    leane_payload = {
        "query": "test",
        "backend": "builtin-fts5",
        "stale_files": ["a.py"],
        "not_shown": {"hits_clipped": 2},
        "results": [
            {"file": f"src/dir:1/f{i}.py", "kind": "code", "score": 10.0 - i, "title": f"f{i}", "snippet_range": f"src/dir:1/f{i}.py:L1-L5", "snippet": "x" * 200}
            for i in range(10)
        ],
    }
    l_out = G.format_leane(leane_payload, max_bytes=300)
    assert len(l_out.encode("utf-8")) <= 320, len(l_out.encode("utf-8"))
    assert "hits_clipped=" in l_out and not ("hits_clipped=2 " in l_out and "locator_only=10" in l_out), l_out
    assert "f0.py:L1-L5" in l_out, l_out
    z_out = G.format_leane({"query": f'bad\n"q" ghp_' + 'a'*36, "results": []})
    assert "\n" not in z_out.rstrip("\n") and ("ghp_" + "a" * 36) not in z_out, z_out

    # 5. _smort_viz.py: JSON secret-redaction integrity, XSS/</script> escaping, CSP, Mermaid sanitization, empty/singleton/None-community Canvas
    priv_key = "-----BEGIN RSA PRIVATE KEY-----\nMIIEowIBAAKCAQEA..."
    evil_payload = {"title": f'x </script><img onerror=1> {priv_key}', "nodes": [{"path": "a.py"}]}
    safe_js = V._safe_json_for_script(evil_payload)
    assert "</script>" not in safe_js and "MIIEowIBAAKCAQEA" not in safe_js
    parsed_js = json.loads(safe_js)
    assert parsed_js["nodes"] == [{"path": "a.py"}] and "[redacted]" in parsed_js["title"]

    # _compute_packed_layout handles empty, singleton, None community, and large non-overlapping communities
    V._compute_packed_layout([], [])
    sing = [{"path": "only.py", "community": None, "deg": 0}]
    V._compute_packed_layout(sing, [])
    assert sing[0]["x"] == 0.0 and sing[0]["y"] == 0.0
    big_nodes = [{"path": f"c0/f{i}.py", "community": 0, "deg": 1} for i in range(60)] + [{"path": "c1/g0.py", "community": 1, "deg": 1}]
    V._compute_packed_layout(big_nodes, [])
    c1_n = next(n for n in big_nodes if n["path"] == "c1/g0.py")
    assert (c1_n["x"] ** 2 + c1_n["y"] ** 2) ** 0.5 > 38.0 * (59 ** 0.5), c1_n

    # Explorer & Dashboard HTML on empty DB + malicious title/badge
    c_viz = sqlite3.connect(":memory:")
    c_viz.row_factory = sqlite3.Row
    G.ensure_schema(c_viz)
    evil_title = "</title></script><script>alert(1)</script>"
    evil_app = {"constituents": {"S1.C1": {"name": "Bad\n```\n<script>", "truth_badge": "toString", "reason": priv_key}}, "summary": {}}
    html_exp = V.render_offline_html_explorer(c_viz, title=evil_title, appendix_data=evil_app)
    html_dash = V.render_unified_dashboard(c_viz, title=evil_title, appendix_data=evil_app)
    for h_out in (html_exp, html_dash):
        assert "default-src 'none'" in h_out
        assert "http://" not in h_out and "https://" not in h_out
        assert "eval(" not in h_out and "new Function" not in h_out
        assert "<script>alert(1)</script>" not in h_out
        assert "hasOwn.call(D.colors" in h_out
        assert "Math.max(0.05" in h_out
        m_json = re.search(r'<script type="application/json"[^>]*>(.*?)</script>', h_out, re.S)
        assert m_json is not None
        json.loads(m_json.group(1))
    mmd = V.render_mermaid_architecture(c_viz, evil_app["constituents"])
    assert mmd.count("```") == 2 and "<script>" not in mmd, mmd
    c_viz.close()
    print("  Audit FTS5/LIKE/batching/Tarjan/WarmDbHandle/LEANE/_smort_viz regressions passed!")


def test_explain_incidents_and_dashboard_healing_graph():
    print("[8/8] Testing explain_target open-incident correlation & 5-tab non-git dashboard healing/graph polish...")
    import datetime as _dt
    import json
    import re
    import _smort_viz as V

    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        db_path = root / "verify" / "logs" / "inc.db"
        (root / "src").mkdir(parents=True)
        (root / "src" / "pay.py").write_text("def charge(amount: int) -> int:\n    return amount\n", encoding="utf-8")
        (root / "src" / "other.py").write_text("def noop() -> None:\n    return None\n", encoding="utf-8")
        st_pay = os.lstat(root / "src" / "pay.py")
        st_oth = os.lstat(root / "src" / "other.py")
        G.sync_repo_db(
            db_path,
            code_files={
                "src/pay.py": {"lang": "python", "loc": 2, "symbols": [{"name": "charge", "kind": "function", "line": 1, "end_line": 2}]},
                "src/other.py": {"lang": "python", "loc": 2, "symbols": [{"name": "noop", "kind": "function", "line": 1, "end_line": 2}]},
            },
            code_edges=[],
            corpus_candidates={
                "src/pay.py": (st_pay.st_mtime_ns, st_pay.st_size, "code", 1),
                "src/other.py": (st_oth.st_mtime_ns, st_oth.st_size, "code", 1),
            },
            skipped_files={},
            decoded_cache={
                "src/pay.py": "def charge(amount: int) -> int:\n    return amount\n",
                "src/other.py": "def noop() -> None:\n    return None\n",
            },
            leaves={"S2.C1": {"Name": "Payments", "Source path": "src/pay.py", "Status": "working", "Requirements": "FR-2"}},
            pm_edges=[],
            feats=[],
            root_dir=root,
        )

        conn = G.open_db(db_path, create=False, read_only=True)
        try:
            # 1. Zero verify/incidents/ dir -> fast empty incidents list + healthy non-git dashboard
            rc0, expl0 = G.explain_target(conn, "src/pay.py", root_dir=root)
            assert rc0 == 0 and expl0["incidents"] == [], expl0

            html_nogit = V.render_unified_dashboard(
                conn,
                title="Non-Git Repo Dashboard",
                appendix_data={"constituents": {"S2.C1": {"name": "Payments", "truth_badge": "WORKING", "reason": "ok"}}, "summary": {"working": 1, "constituents_total": 1}},
                root_dir=root,
            )
            assert 'data-t="healing"' in html_nogit and 'id="p-healing"' in html_nogit
            assert 'id="gq"' in html_nogit and 'id="greset"' in html_nogit and 'id="gfilters"' in html_nogit
            m0 = re.search(r'<script type="application/json" id="smort-dash-data">(.*?)</script>', html_nogit, re.S)
            assert m0 is not None
            d0 = json.loads(m0.group(1))
            assert d0["summary"]["heal_status"] == "HEALTHY"
            assert d0["healing"]["policy_source"] == "default" and d0["healing"]["policy_errors"] == []

            # 2. Seed 8 open incidents referencing src/pay.py / S2.C1 (tests cap=6, redaction, untrusted isolation, symlink skip, closed skip)
            inc_dir = root / "verify" / "incidents"
            inc_dir.mkdir(parents=True)
            canary = "ghp_" + "1234abcd" * 4 + "9999"
            for idx in range(8):
                (inc_dir / f"INC-20261228-000{idx}.md").write_text(
                    f"# Incident Dossier: INC-20261228-000{idx}\n\n"
                    f"**Title:** Payment failure #{idx} {canary} </script><img onerror=1>\n\n"
                    "| Field | Value |\n|---|---|\n"
                    f"| Incident ID | `INC-20261228-000{idx}` |\n"
                    "| Severity | `high` |\n"
                    f"| Culprit SHA | `aaa000{idx}` |\n"
                    "| Constituents | `S2.C1` |\n\n"
                    "- **Matched stack/repo files:** `src/pay.py`\n\n"
                    "## Untrusted Evidence (Redacted & Framed)\n\n"
                    '<untrusted_source source="alert" sha256="0000">\n'
                    "Fake log mentioning src/other.py should not correlate.\n"
                    "</untrusted_source>\n",
                    encoding="utf-8",
                )
            (inc_dir / "INC-20261228-closed.md").write_text(
                "---\nid: INC-20261228-closed\nstatus: closed\nfiles: [src/pay.py]\nsummary: Closed\n---\n",
                encoding="utf-8",
            )
            (root / ".env").write_text(f"SECRET={canary}\n", encoding="utf-8")
            (inc_dir / "INC-20261228-sym.md").symlink_to(root / ".env")

            rc1, expl1 = G.explain_target(conn, "src/pay.py", root_dir=root)
            assert rc1 == 0 and len(expl1["incidents"]) == 6, expl1["incidents"]
            assert all(canary not in json.dumps(i) for i in expl1["incidents"])
            assert all("[redacted]" in i["summary"] for i in expl1["incidents"])

            # Constituent lookup also matches
            rc_c, expl_c = G.explain_target(conn, "S2.C1", root_dir=root)
            assert rc_c == 0 and len(expl_c["incidents"]) == 6

            # Untrusted evidence mentioning src/other.py must NOT match src/other.py!
            rc_o, expl_o = G.explain_target(conn, "src/other.py", root_dir=root)
            assert rc_o == 0 and expl_o["incidents"] == [], expl_o["incidents"]

            # Dashboard renders all 8 open incidents (skipping closed & symlink), redacts secrets, escapes XSS
            now_iso = _dt.datetime.now(_dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
            (root / "verify" / "events").mkdir(parents=True, exist_ok=True)
            (root / "verify" / "events" / "ci-heal.jsonl").write_text(
                json.dumps({"id": "e1", "ts": now_iso, "type": "ci_healed", "ok": True, "reason": f"fixed {canary}"}) + "\n",
                encoding="utf-8",
            )
            html_live = V.render_unified_dashboard(
                conn,
                title="Live Healing Dashboard",
                appendix_data={"constituents": {"S2.C1": {"name": "Payments", "truth_badge": "WORKING", "reason": "ok"}}, "summary": {"working": 1, "constituents_total": 1}},
                root_dir=root,
            )
            assert canary not in html_live and "</script><img" not in html_live
            m1 = re.search(r'<script type="application/json" id="smort-dash-data">(.*?)</script>', html_live, re.S)
            d1 = json.loads(m1.group(1))
            assert len(d1["healing"]["incidents"]) == 8
            assert d1["summary"]["heal_status"] == "8 INCIDENTS"
            assert len(d1["healing"]["timeline"]) == 1 and "[redacted]" in d1["healing"]["timeline"][0]["reason"]
        finally:
            conn.close()
    print("  explain_target incident correlation & 5-tab dashboard healing/graph checks passed!")


def test_compute_diff_impact():
    print("[9/10] Testing compute_diff_impact (2-hop blast radius, tests, cross-artifacts, Tarjan, A1, >500 batching, conn=None, redaction)...")
    import json

    expected_keys = {
        "changed_files",
        "risk_level",
        "risk_reasons",
        "constituents",
        "direct_importers",
        "transitive_importers",
        "covering_tests",
        "adrs",
        "tasks",
        "findings",
        "lessons",
        "incidents",
        "articulation_hits",
        "sensitive_hits",
    }

    canary = "ghp_" + "AbCdEf9876543210" * 2 + "ZyXw"

    # 1. Full cross-artifact + 2-hop transitive + covering tests (rel='tests', importing direct, test_* naming) + open incident + redaction
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        db_path = root / "verify" / "logs" / "impact.db"

        files_src = {
            "src/core.py": "def core_fn():\n    return 1\n",
            "src/hop1.py": "from .core import core_fn\ndef hop1_fn():\n    return core_fn()\n",
            "src/caller1.py": "def caller1_fn():\n    return core_fn()\n",
            "src/hop2.py": "from .hop1 import hop1_fn\ndef hop2_fn():\n    return hop1_fn()\n",
            "src/hop3.py": "from .hop2 import hop2_fn\ndef hop3_fn():\n    return hop2_fn()\n",
            "src/leaf_isolated.py": "def leaf_fn():\n    return 0\n",
            "tests/test_direct_rel.py": "from src.core import core_fn\ndef test_a(): assert core_fn() == 1\n",
            "tests/test_hop1_cov.py": "from src.hop1 import hop1_fn\ndef test_b(): assert hop1_fn() == 1\n",
            "tests/test_core_extra.py": "def test_naming_match(): assert True\n",
        }
        code_files = {}
        corpus_cands = {}
        for rel, txt in files_src.items():
            fp = root / rel
            fp.parent.mkdir(parents=True, exist_ok=True)
            fp.write_text(txt, encoding="utf-8")
            st = os.lstat(fp)
            corpus_cands[rel] = (st.st_mtime_ns, st.st_size, "code", 1)
            syms = []
            for idx, ln in enumerate(txt.splitlines(), 1):
                if ln.startswith("def "):
                    nm = ln[4:].split("(", 1)[0].strip()
                    syms.append({"name": nm, "kind": "function", "line": idx, "end_line": idx + 1})
            code_files[rel] = {
                "lang": "python",
                "loc": len(txt.splitlines()),
                "symbols": syms,
                "calls": [{"name": "core_fn", "line": 2}] if rel == "src/caller1.py" else [],
            }

        code_edges = [
            {"source": "src/hop1.py", "target": "src/core.py", "line": 1, "kind": "import", "confidence": "EXTRACTED"},
            {"source": "src/hop2.py", "target": "src/hop1.py", "line": 1, "kind": "import", "confidence": "EXTRACTED"},
            {"source": "src/hop3.py", "target": "src/hop2.py", "line": 1, "kind": "import", "confidence": "EXTRACTED"},
            {"source": "tests/test_direct_rel.py", "target": "src/core.py", "line": 1, "kind": "import", "confidence": "EXTRACTED"},
            {"source": "tests/test_hop1_cov.py", "target": "src/hop1.py", "line": 1, "kind": "import", "confidence": "EXTRACTED"},
        ]

        # ADR governing src/core.py & S1.C1 (with secret canary)
        (root / "docs" / "decisions").mkdir(parents=True)
        (root / "docs" / "decisions" / "D-001.md").write_text(
            f"# D-001 Core Invariants {canary}\n\nGoverns `src/core.py` and S1.C1.\n",
            encoding="utf-8",
        )
        # Task touching src/core.py with 1 open P1 finding + 1 closed finding (with secret canary)
        (root / "tasks").mkdir(parents=True)
        f_open = json.dumps({"severity": "P1", "status": "open", "path": "src/core.py", "evidence": f"missing check {canary}"})
        f_closed = json.dumps({"severity": "P0", "status": "closed", "path": "src/core.py", "evidence": "already fixed"})
        (root / "tasks" / "T-010.md").write_text(
            "---\n"
            "id: T-010\n"
            f"title: Harden core {canary}\n"
            "status: in-progress\n"
            "constituents: [S1.C1]\n"
            "touch_set: [src/core.py]\n"
            "---\n\n"
            "## Findings\n"
            "```jsonl\n"
            f"{f_open}\n"
            f"{f_closed}\n"
            "```\n",
            encoding="utf-8",
        )
        # Lesson linked to src/core.py (with secret canary)
        (root / "verify" / "lessons").mkdir(parents=True)
        (root / "verify" / "lessons" / "l.jsonl").write_text(
            json.dumps({"outcome": "warn", "topic": "core", "files": ["src/core.py"], "note": f"Watch src/core.py {canary}"}) + "\n",
            encoding="utf-8",
        )
        # Open HIGH incident referencing src/core.py (with secret canary)
        (root / "verify" / "incidents").mkdir(parents=True)
        (root / "verify" / "incidents" / "INC-20261229-001.md").write_text(
            "---\n"
            "id: INC-20261229-001\n"
            "severity: high\n"
            "status: open\n"
            "files: [src/core.py]\n"
            f"summary: Latency spike in core {canary}\n"
            "---\n",
            encoding="utf-8",
        )

        leaves = {
            "S1.C1": {"Name": "Core", "Source path": "src/core.py", "Status": "working"},
            "S1.C2": {"Name": "Edge", "Source path": "src/hop1.py", "Status": "working"},
            "S1.C3": {"Name": "Leaf", "Source path": "src/leaf_isolated.py", "Status": "working"},
        }
        G.sync_repo_db(
            db_path,
            code_files=code_files,
            code_edges=code_edges,
            corpus_candidates=corpus_cands,
            skipped_files={},
            decoded_cache=files_src,
            leaves=leaves,
            pm_edges=[],
            feats=[],
            root_dir=root,
        )

        conn = G.open_db(db_path, create=False, read_only=True)
        try:
            res = G.compute_diff_impact(conn, ["./src/core.py", "src/core.py"], root_dir=root)
            assert set(res.keys()) == expected_keys, f"Schema mismatch: {set(res.keys()) ^ expected_keys}"
            assert res["changed_files"] == ["src/core.py"]
            assert res["direct_importers"] == ["src/caller1.py", "src/hop1.py"], res["direct_importers"]
            assert res["transitive_importers"] == ["src/hop2.py"], res["transitive_importers"]
            assert "src/hop3.py" not in res["transitive_importers"]
            assert res["covering_tests"] == [
                "tests/test_core_extra.py",
                "tests/test_direct_rel.py",
                "tests/test_hop1_cov.py",
            ], res["covering_tests"]
            assert res["constituents"] == ["S1.C1", "S1.C2"], res["constituents"]
            assert [a["id"] for a in res["adrs"]] == ["D-001"], res["adrs"]
            assert [t["id"] for t in res["tasks"]] == ["T-010"], res["tasks"]
            assert len(res["findings"]) == 1 and res["findings"][0]["id"].startswith("T-010:"), res["findings"]
            assert len(res["lessons"]) == 1, res["lessons"]
            assert [i["id"] for i in res["incidents"]] == ["INC-20261229-001"], res["incidents"]
            assert res["incidents"][0]["severity"] == "high"
            assert res["risk_level"] == "HIGH", res
            assert canary not in json.dumps(res), "Raw secret leaked in compute_diff_impact output!"

            # LOW risk on isolated leaf file with zero incidents/ADRs/findings/importers
            low_res = G.compute_diff_impact(conn, ["src/leaf_isolated.py"], root_dir=root)
            assert low_res["risk_level"] == "LOW", low_res
            assert low_res["risk_reasons"] == []
            assert low_res["constituents"] == ["S1.C3"]

            # Open P0 incident escalates directly to A1-SENSITIVE
            (root / "verify" / "incidents" / "INC-20261229-002.md").write_text(
                "---\n"
                "id: INC-20261229-002\n"
                "severity: P0\n"
                "status: open\n"
                "files: [src/leaf_isolated.py]\n"
                f"summary: Critical outage {canary}\n"
                "---\n",
                encoding="utf-8",
            )
            p0_res = G.compute_diff_impact(conn, ["src/leaf_isolated.py"], root_dir=root)
            assert p0_res["risk_level"] == "A1-SENSITIVE", p0_res
            assert canary not in json.dumps(p0_res)

            # conn=None graceful fallback still computes sensitive_hits, incidents, and risk_level
            none_low = G.compute_diff_impact(None, ["src/non_sensitive_helper.py"], root_dir=root)
            assert set(none_low.keys()) == expected_keys
            assert none_low["risk_level"] == "LOW"
            assert none_low["direct_importers"] == [] and none_low["incidents"] == []

            none_sens = G.compute_diff_impact(None, ["src/auth/oauth_handler.py", "scripts/verify/gate"], root_dir=root)
            assert none_sens["sensitive_hits"] == ["scripts/verify/gate", "src/auth/oauth_handler.py"], none_sens
            assert none_sens["risk_level"] == "A1-SENSITIVE"

            none_inc_high = G.compute_diff_impact(None, ["src/core.py"], root_dir=root)
            assert none_inc_high["risk_level"] == "HIGH" and len(none_inc_high["incidents"]) == 1

            none_inc_p0 = G.compute_diff_impact(None, ["src/leaf_isolated.py"], root_dir=root)
            assert none_inc_p0["risk_level"] == "A1-SENSITIVE" and len(none_inc_p0["incidents"]) == 1
        finally:
            conn.close()

    # 2. Deterministic risk tiers (Tarjan articulation hit, biconnected MEDIUM >=3 direct, HIGH >=10 blast,
    #    HIGH P0/P1 finding, MEDIUM multi-constituent, MEDIUM ADR, A1-SENSITIVE immutable/sensitive, secret redaction on raw DB labels)
    c_mem = sqlite3.connect(":memory:")  # intentionally leave row_factory=None to verify row_factory safety!
    G.ensure_schema(c_mem)
    # 2a. Tarjan bridge: left -> bridge -> right
    c_mem.executemany(
        "INSERT INTO nodes VALUES(?,?,?,?,?,?,?,?)",
        [
            ("file:src/left.py", "code", "left.py", "src/left.py", 1, "", 0, "{}"),
            ("file:src/bridge.py", "code", "bridge.py", "src/bridge.py", 1, "", 0, "{}"),
            ("file:src/right.py", "code", "right.py", "src/right.py", 1, "", 0, "{}"),
        ],
    )
    c_mem.executemany(
        "INSERT INTO edges VALUES(?,?,?,?,?,?,?,?)",
        [
            ("file:src/left.py", "file:src/bridge.py", "imports", "EXACT", 1.0, "src/left.py", 1, "imp"),
            ("file:src/bridge.py", "file:src/right.py", "imports", "EXACT", 1.0, "src/bridge.py", 1, "imp"),
        ],
    )
    # 2b. Biconnected 4-clique (k0..k3) where k1,k2,k3 all import k0 AND form a triangle -> k0 is NOT an articulation point, has 3 direct importers -> MEDIUM
    for i in range(4):
        c_mem.execute("INSERT INTO nodes VALUES(?,?,?,?,?,?,?,?)", (f"file:src/k{i}.py", "code", f"k{i}.py", f"src/k{i}.py", 1, "", 1, "{}"))
    for src_i, dst_i in ((1, 0), (2, 0), (3, 0), (1, 2), (2, 3), (3, 1)):
        c_mem.execute("INSERT INTO edges VALUES(?,?,?,?,?,?,?,?)", (f"file:src/k{src_i}.py", f"file:src/k{dst_i}.py", "imports", "EXACT", 1.0, f"src/k{src_i}.py", 1, "imp"))
    # 2c. Wide blast radius (10 biconnected importers in a cycle + edges to w0 -> w0 not articulation, 10 direct importers -> HIGH)
    c_mem.execute("INSERT INTO nodes VALUES(?,?,?,?,?,?,?,?)", ("file:src/w0.py", "code", "w0.py", "src/w0.py", 1, "", 2, "{}"))
    for i in range(1, 11):
        c_mem.execute("INSERT INTO nodes VALUES(?,?,?,?,?,?,?,?)", (f"file:src/w{i}.py", "code", f"w{i}.py", f"src/w{i}.py", 1, "", 2, "{}"))
        c_mem.execute("INSERT INTO edges VALUES(?,?,?,?,?,?,?,?)", (f"file:src/w{i}.py", "file:src/w0.py", "imports", "EXACT", 1.0, f"src/w{i}.py", 1, "imp"))
        nxt = 1 if i == 10 else i + 1
        c_mem.execute("INSERT INTO edges VALUES(?,?,?,?,?,?,?,?)", (f"file:src/w{i}.py", f"file:src/w{nxt}.py", "imports", "EXACT", 1.0, f"src/w{i}.py", 2, "imp"))
    # 2d. Raw DB secret redaction + open P1 finding on non-articulation node
    c_mem.execute("INSERT INTO nodes VALUES(?,?,?,?,?,?,?,?)", ("file:src/fnode.py", "code", "fnode.py", "src/fnode.py", 1, "", 3, "{}"))
    c_mem.execute("INSERT INTO nodes VALUES(?,?,?,?,?,?,?,?)", ("finding:T-99:1", "finding", f"[P1] T-99: leaked {canary}", "tasks/T-99.md", 1, "open", -1, '{"severity":"P1"}'))
    c_mem.execute("INSERT INTO nodes VALUES(?,?,?,?,?,?,?,?)", ("adr:D-099", "adr", f"D-099 Secret {canary}", "docs/decisions/D-099.md", 1, "accepted", -1, "{}"))
    c_mem.execute("INSERT INTO edges VALUES(?,?,?,?,?,?,?,?)", ("finding:T-99:1", "file:src/fnode.py", "finding_on", "EXACT", 1.0, "tasks/T-99.md", 1, "f"))
    c_mem.execute("INSERT INTO edges VALUES(?,?,?,?,?,?,?,?)", ("adr:D-099", "file:src/fnode.py", "governs", "EXACT", 1.0, "docs/decisions/D-099.md", 1, "a"))
    # 2e. ADR-only leaf -> MEDIUM
    c_mem.execute("INSERT INTO nodes VALUES(?,?,?,?,?,?,?,?)", ("file:src/adr_leaf.py", "code", "adr_leaf.py", "src/adr_leaf.py", 1, "", 4, "{}"))
    c_mem.execute("INSERT INTO edges VALUES(?,?,?,?,?,?,?,?)", ("adr:D-099", "file:src/adr_leaf.py", "governs", "EXACT", 1.0, "docs/decisions/D-099.md", 1, "a"))
    c_mem.commit()

    with tempfile.TemporaryDirectory() as empty_tmp:
        eroot = Path(empty_tmp)
        r_bridge = G.compute_diff_impact(c_mem, ["src/bridge.py"], root_dir=eroot)
        assert r_bridge["articulation_hits"] == ["src/bridge.py"] and r_bridge["risk_level"] == "HIGH", r_bridge
        r_left = G.compute_diff_impact(c_mem, ["src/left.py"], root_dir=eroot)
        assert r_left["articulation_hits"] == [] and r_left["risk_level"] == "LOW", r_left

        r_med3 = G.compute_diff_impact(c_mem, ["src/k0.py"], root_dir=eroot)
        assert r_med3["articulation_hits"] == [] and len(r_med3["direct_importers"]) == 3 and r_med3["risk_level"] == "MEDIUM", r_med3

        r_wide = G.compute_diff_impact(c_mem, ["src/w0.py"], root_dir=eroot)
        assert r_wide["articulation_hits"] == [] and len(r_wide["direct_importers"]) == 10 and r_wide["risk_level"] == "HIGH", r_wide

        r_fnd = G.compute_diff_impact(c_mem, ["src/fnode.py"], root_dir=eroot)
        assert r_fnd["risk_level"] == "HIGH" and canary not in json.dumps(r_fnd) and "[redacted]" in r_fnd["findings"][0]["label"], r_fnd

        r_adr = G.compute_diff_impact(c_mem, ["src/adr_leaf.py"], root_dir=eroot)
        assert r_adr["risk_level"] == "MEDIUM" and [a["id"] for a in r_adr["adrs"]] == ["D-099"], r_adr

        r_a1 = G.compute_diff_impact(c_mem, ["src/billing/invoice.py", "AGENTS.md", ".github/workflows/ci.yml"], root_dir=eroot)
        assert r_a1["sensitive_hits"] == [".github/workflows/ci.yml", "AGENTS.md", "src/billing/invoice.py"], r_a1
        assert r_a1["risk_level"] == "A1-SENSITIVE"
    c_mem.close()

    # 3. >500 changed files chunking safety (must never hit SQLITE_MAX_VARIABLE_NUMBER=999!)
    c_big = sqlite3.connect(":memory:")
    c_big.row_factory = sqlite3.Row
    G.ensure_schema(c_big)
    n_files = 560
    c_big.executemany(
        "INSERT INTO nodes VALUES(?,?,?,?,?,?,?,?)",
        [(f"file:src/m{i:04d}.py", "code", f"m{i:04d}.py", f"src/m{i:04d}.py", 1, "", 0, '{"constituent":"S1.C1"}') for i in range(n_files)]
        + [("file:src/downstream_extra.py", "code", "downstream_extra.py", "src/downstream_extra.py", 1, "", 0, "{}")]
        + [("file:src/downstream_hop2.py", "code", "downstream_hop2.py", "src/downstream_hop2.py", 1, "", 0, "{}")]
        + [("adr:D-500", "adr", "D-500 Scale", "docs/decisions/D-500.md", 1, "accepted", -1, "{}")],
    )
    c_big.executemany(
        "INSERT INTO edges VALUES(?,?,?,?,?,?,?,?)",
        [
            ("file:src/downstream_extra.py", "file:src/m0550.py", "imports", "EXACT", 1.0, "src/downstream_extra.py", 1, "imp"),
            ("file:src/downstream_hop2.py", "file:src/downstream_extra.py", "imports", "EXACT", 1.0, "src/downstream_hop2.py", 1, "imp"),
            ("adr:D-500", "file:src/m0555.py", "governs", "EXACT", 1.0, "docs/decisions/D-500.md", 1, "gov"),
        ],
    )
    c_big.commit()
    with tempfile.TemporaryDirectory() as empty_tmp2:
        t0 = time.perf_counter()
        big_res = G.compute_diff_impact(c_big, [f"src/m{i:04d}.py" for i in range(n_files)], root_dir=Path(empty_tmp2))
        big_ms = (time.perf_counter() - t0) * 1000.0
    c_big.close()
    assert len(big_res["changed_files"]) == n_files
    assert big_res["direct_importers"] == ["src/downstream_extra.py"]
    assert big_res["transitive_importers"] == ["src/downstream_hop2.py"]
    assert [a["id"] for a in big_res["adrs"]] == ["D-500"]
    print(f"  compute_diff_impact checks passed! (560-file chunked diff: {big_ms:.2f} ms)")


def test_viz_theme_toggle_and_blast_radius_ux():
    print("[10/10] Testing _smort_viz Dark/Light theme toggle, directional arrowheads, blast-radius UX & node --check...")
    import json
    import re
    import shutil
    import subprocess
    import _smort_viz as V

    c_viz = sqlite3.connect(":memory:")
    c_viz.row_factory = sqlite3.Row
    G.ensure_schema(c_viz)
    canary = "ghp_" + "FeedFace12345678" * 2 + "9999"
    c_viz.executemany(
        "INSERT INTO nodes VALUES(?,?,?,?,?,?,?,?)",
        [
            ("file:src/api.py", "code", "api.py", "src/api.py", 1, "", 0, '{"constituent":"S1.C1","loc":30}'),
            ("file:src/service.py", "code", "service.py", "src/service.py", 1, "", 0, '{"constituent":"S1.C1","loc":45}'),
            ("file:src/db.py", "code", "db.py", "src/db.py", 1, "", 0, '{"constituent":"S1.C2","loc":60}'),
            ("file:src/util.py", "code", "util.py", "src/util.py", 1, "", 1, '{"constituent":"S1.C2","loc":15}'),
            ("file:src/helper.py", "code", "helper.py", "src/helper.py", 1, "", 1, '{"constituent":"S1.C2","loc":10}'),
        ],
    )
    c_viz.executemany(
        "INSERT INTO edges VALUES(?,?,?,?,?,?,?,?)",
        [
            ("file:src/api.py", "file:src/service.py", "imports", "EXACT", 1.0, "src/api.py", 1, "imp"),
            ("file:src/service.py", "file:src/db.py", "imports", "EXACT", 1.0, "src/service.py", 1, "imp"),
            ("file:src/util.py", "file:src/helper.py", "imports", "EXACT", 1.0, "src/util.py", 1, "imp"),
        ],
    )
    c_viz.commit()

    app_data = {
        "constituents": {
            "S1.C1": {"name": "API & Service", "truth_badge": "WORKING", "reason": f"verified ok {canary}"},
            "S1.C2": {"name": "Storage </script><img onerror=1>", "truth_badge": "STALE", "reason": "needs re-verify"},
        },
        "summary": {"working": 1, "stale": 1, "constituents_total": 2},
    }
    evil_title = f"Codebase Explorer {canary} </title></script><script>alert(9)</script>"

    with tempfile.TemporaryDirectory() as tmp:
        html_exp = V.render_offline_html_explorer(c_viz, title=evil_title, appendix_data=app_data)
        html_dash = V.render_unified_dashboard(c_viz, title=evil_title, appendix_data=app_data, root_dir=Path(tmp))
    c_viz.close()

    node_bin = shutil.which("node")
    for name, html_doc, json_id, insp_id in (
        ("explorer", html_exp, "smort-graph-data", "inspector"),
        ("dashboard", html_dash, "smort-dash-data", "ginsp"),
    ):
        # CSP, zero-CDN, XSS & secret redaction preserved
        assert "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; img-src data:;" in html_doc
        assert "http://" not in html_doc and "https://" not in html_doc
        assert "eval(" not in html_doc and "new Function" not in html_doc
        assert canary not in html_doc, f"Secret leaked in {name} HTML!"
        assert "<script>alert(9)</script>" not in html_doc
        assert "</script><img onerror=1>" not in html_doc
        assert "\x00" not in html_doc, f"Raw NUL byte in {name} HTML!"

        # Theme toggle + directional blast-radius highlight + clickable inspector links
        assert 'id="theme-btn"' in html_doc, f"Missing #theme-btn in {name}"
        assert '[data-theme="light"]' in html_doc, f"Missing light theme CSS variables in {name}"
        assert "prefers-color-scheme: light" in html_doc, f"Missing prefers-color-scheme detection in {name}"
        assert "#f59e0b" in html_doc and "#38bdf8" in html_doc, f"Missing amber/cyan blast colors in {name}"
        assert "drawArrow" in html_doc, f"Missing directional arrowhead renderer in {name}"
        assert "Upstream Imports" in html_doc and "Downstream Blast Radius" in html_doc, f"Missing blast sections in {name}"
        assert "focusNode" in html_doc and "data-node" in html_doc, f"Missing clickable neighbor navigation in {name}"

        m_json = re.search(rf'<script type="application/json" id="{json_id}">(.*?)</script>', html_doc, re.S)
        assert m_json is not None, f"Missing JSON payload in {name}"
        parsed = json.loads(m_json.group(1))
        assert len(parsed["nodes"]) == 5 and len(parsed["edges"]) == 3

        scripts = re.findall(r"<script>(.*?)</script>", html_doc, re.S)
        assert len(scripts) == 1, f"Expected exactly 1 inline <script> in {name}"
        js_src = scripts[0]

        if node_bin:
            with tempfile.NamedTemporaryFile("w", suffix=".js", encoding="utf-8", delete=True) as tf:
                tf.write(js_src)
                tf.flush()
                chk = subprocess.run([node_bin, "--check", tf.name], capture_output=True, text=True)
                assert chk.returncode == 0, f"node --check failed for {name}:\n{chk.stderr}"

            # Runtime DOM + Canvas2D harness verifying theme toggle, arrowheads, dimming, and clickable neighbor focus
            harness = (
                "const jsonPayload = " + json.dumps(m_json.group(1)) + ";\n"
                "const jsonId = " + json.dumps(json_id) + ";\n"
                "const inspId = " + json.dumps(insp_id) + ";\n"
                """
                const draws = [];
                const strokes = [];
                const fills = [];
                const attrs = {};
                function mkEl(id) {
                  const listeners = {};
                  const el = {
                    id, value: '', textContent: '', innerHTML: '', dataset: {},
                    width: 800, height: 600,
                    classList: { _s: new Set(id === 'p-graph' ? ['active'] : []), toggle(c, v){ if(v) this._s.add(c); else this._s.delete(c); }, contains(c){ return this._s.has(c); } },
                    setAttribute(k, v) { attrs[id + ':' + k] = String(v); },
                    removeAttribute(k) { delete attrs[id + ':' + k]; },
                    getAttribute(k) { return attrs[id + ':' + k] ?? null; },
                    addEventListener(ev, fn) { (listeners[ev] = listeners[ev] || []).push(fn); },
                    dispatch(ev, obj) { for (const fn of (listeners[ev] || [])) fn(obj || {}); },
                    getBoundingClientRect() { return { left: 0, top: 0, width: 800, height: 600 }; },
                    parentElement: { getBoundingClientRect() { return { left: 0, top: 0, width: 800, height: 600 }; } },
                    getContext() {
                      return {
                        _fillStyle: '', _strokeStyle: '', lineWidth: 1, font: '', textAlign: 'start', globalAlpha: 1,
                        set fillStyle(v) { this._fillStyle = v; },
                        get fillStyle() { return this._fillStyle; },
                        set strokeStyle(v) { this._strokeStyle = v; },
                        get strokeStyle() { return this._strokeStyle; },
                        setTransform() {}, clearRect() {}, save() {}, restore() {}, translate() {}, scale() {},
                        beginPath() {}, moveTo() {}, lineTo() {}, closePath() {}, arc() {}, fillText() {},
                        fillRect() { draws.push(this._fillStyle); },
                        stroke() { strokes.push(this._strokeStyle); },
                        fill() { fills.push(this._fillStyle); },
                      };
                    },
                  };
                  return el;
                }
                const els = Object.create(null);
                const getEl = id => (els[id] || (els[id] = mkEl(id)));
                getEl(jsonId).textContent = jsonPayload;
                global.document = {
                  documentElement: mkEl('html'),
                  getElementById: getEl,
                  querySelectorAll() { return []; },
                };
                global.window = {
                  devicePixelRatio: 1,
                  matchMedia: () => ({ matches: true }),
                  addEventListener() {},
                };
                """
                + js_src
                + """
                // 1. Respects prefers-color-scheme: light initially, toggles to dark and back
                if (attrs['html:data-theme'] !== 'light') throw new Error('Expected initial light theme');
                if (getEl('theme-btn').textContent !== 'Dark') throw new Error('Expected theme-btn text Dark');
                if (getEl('tabs') && getEl('tabs').dispatch) {
                  getEl('tabs').dispatch('click', { target: { closest: () => ({ dataset: { t: 'graph' } }) } });
                }
                draws.length = 0;
                getEl('theme-btn').dispatch('click');
                if ('html:data-theme' in attrs) throw new Error('Expected dark theme after toggle');
                if (!draws.includes('#0b1220')) throw new Error('Expected dark canvas redraw bg #0b1220, got ' + JSON.stringify(draws));
                draws.length = 0;
                getEl('theme-btn').dispatch('click');
                if (attrs['html:data-theme'] !== 'light') throw new Error('Expected light theme after second toggle');
                if (!draws.includes('#f1f5f9')) throw new Error('Expected light canvas redraw bg #f1f5f9, got ' + JSON.stringify(draws));

                // 2. Focus src/service.py via inspector link delegation -> checks amber upstream & cyan downstream arrowheads + inspector HTML
                strokes.length = 0; fills.length = 0;
                getEl(inspId).dispatch('click', { target: { closest: () => ({ dataset: { node: 'src/service.py' } }) } });
                const h1 = getEl(inspId).innerHTML;
                if (!h1.includes('Upstream Imports (1)') || !h1.includes('src/db.py')) throw new Error('Missing Upstream Imports for service.py: ' + h1);
                if (!h1.includes('Downstream Blast Radius (1)') || !h1.includes('src/api.py')) throw new Error('Missing Downstream Blast Radius for service.py: ' + h1);
                if (!strokes.includes('#f59e0b') || !fills.includes('#f59e0b')) throw new Error('Expected amber #f59e0b upstream arrow');
                if (!strokes.includes('#38bdf8') || !fills.includes('#38bdf8')) throw new Error('Expected cyan #38bdf8 downstream arrow');
                if (!strokes.some(s => String(s).includes('0.09'))) throw new Error('Expected dimmed unrelated edges in light theme: ' + JSON.stringify(strokes));

                // 3. Click neighbor src/db.py -> selects & updates inspector to src/db.py
                getEl(inspId).dispatch('click', { target: { closest: () => ({ dataset: { node: 'src/db.py' } }) } });
                const h2 = getEl(inspId).innerHTML;
                if (!h2.includes('Upstream Imports (0)') || !h2.includes('Downstream Blast Radius (1)') || !h2.includes('src/service.py')) {
                  throw new Error('Neighbor click navigation failed for src/db.py: ' + h2);
                }
                """
            )
            with tempfile.NamedTemporaryFile("w", suffix=".js", encoding="utf-8", delete=True) as hf:
                hf.write(harness)
                hf.flush()
                run_res = subprocess.run([node_bin, hf.name], capture_output=True, text=True)
                assert run_res.returncode == 0, f"Node runtime UX test failed for {name}:\n{run_res.stderr}"

    print(f"  _smort_viz theme toggle & directional blast-radius checks passed! (node verified={bool(node_bin)})")


def main() -> int:
    test_500_file_sync_queries_and_incremental()
    test_warm_db_handle()
    test_is_db_fresh_fast()
    test_batched_corpus_index_db()
    test_louvain_deterministic_parity()
    test_static_invariants()
    test_audit_graph_fts_security_and_viz_regressions()
    test_explain_incidents_and_dashboard_healing_graph()
    test_compute_diff_impact()
    test_viz_theme_toggle_and_blast_radius_ux()
    print("ALL TESTS PASSED!")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
