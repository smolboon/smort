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


def main() -> int:
    test_500_file_sync_queries_and_incremental()
    test_warm_db_handle()
    test_is_db_fresh_fast()
    test_batched_corpus_index_db()
    test_louvain_deterministic_parity()
    test_static_invariants()
    print("ALL TESTS PASSED!")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
