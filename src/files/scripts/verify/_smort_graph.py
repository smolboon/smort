#!/usr/bin/env python3
"""Zero-dependency SQLite WAL + FTS5 intelligence store, unified cross-artifact knowledge graph,
deterministic Louvain clustering, Tarjan articulation/bridge analysis, hub-penalized shortest path,
LEANE wire formatter with locator-degrading token budgets, and live on-disk literal floor.
Internal helper imported by code-index, project-map, smort-resume, smort-doctor, and smort."""
from __future__ import annotations
import contextlib, datetime, fnmatch, hashlib, heapq, json, math, os, re, sqlite3, stat, subprocess, sys, time
from collections import Counter, defaultdict
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
import _smort_lib as S

DB_SCHEMA_VERSION = 2
MAX_DB_FILE_BYTES = 2_000_000
CORPUS_KINDS = ("all", "code", "doc", "adr", "task", "event", "lesson", "config")
CORPUS_SLUG_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,47}$")
ENTITY_ID_RE = re.compile(r"\b(?:[TDFEX]-\d+|S\d+(?:\.C\d+(?:\.M\d+)?)?)\b", re.I)
FTS_STOPWORDS = frozenset({
    "the", "and", "for", "with", "from", "into", "that", "this", "these", "those", "about",
    "how", "what", "why", "when", "where", "which", "who", "does", "did", "are", "was", "were",
    "can", "could", "should", "would", "will", "has", "have", "had", "not", "but", "all", "some",
})
CONF_RANK = {"EXACT": 3, "EXTRACTED": 3, "HEURISTIC": 2, "INFERRED": 2, "AMBIGUOUS": 1}

_FTS5_AVAILABLE: bool | None = None

def has_fts5(conn: sqlite3.Connection | None = None) -> bool:
    global _FTS5_AVAILABLE
    if _FTS5_AVAILABLE is not None:
        return _FTS5_AVAILABLE
    try:
        c = conn or sqlite3.connect(":memory:")
        opts = {r[0].upper() for r in c.execute("PRAGMA compile_options").fetchall()}
        if "ENABLE_FTS5" in opts:
            _FTS5_AVAILABLE = True
        else:
            c.execute("CREATE VIRTUAL TABLE IF NOT EXISTS _fts5_probe USING fts5(x)")
            c.execute("DROP TABLE IF EXISTS _fts5_probe")
            _FTS5_AVAILABLE = True
        if conn is None:
            c.close()
    except Exception:
        _FTS5_AVAILABLE = False
    return bool(_FTS5_AVAILABLE)

_CPP_NORM_RE = re.compile(r"(?<![A-Za-z0-9_])[Cc]\+\+(?![A-Za-z0-9_+])")
_CS_NORM_RE = re.compile(r"(?<![A-Za-z0-9_])[Cc]#(?![A-Za-z0-9_#])")
_FS_NORM_RE = re.compile(r"(?<![A-Za-z0-9_])[Ff]#(?![A-Za-z0-9_#])")
_CAMEL1_RE = re.compile(r"([A-Z]+)([A-Z][a-z])")
_CAMEL2_RE = re.compile(r"([a-z0-9])([A-Z])")
_ALNUM_RE = re.compile(r"[A-Za-z0-9]+")
_EID_SEP_RE = re.compile(r"[-.]")
_FTS_RAW_PARTS_RE = re.compile(r'NEAR\([^)]+\)|"[^"]+"|\S+')
_FTS_NEAR_FN_RE = re.compile(r"^NEAR\(\s*(.+?)(?:\s*,\s*(\d+))?\s*\)$")
_FTS_NEAR_OP_RE = re.compile(r"^NEAR(?:/(\d+))?$")
_FTS_EXPLICIT_BOOL_RE = re.compile(r'(?:^|\s)(?:AND|OR|NOT|NEAR(?:/\d+)?)(?:\s|$)|\bNEAR\([^)]+\)|"[^"]+"')

def _escape_like(s: str) -> str:
    """Escape SQLite LIKE metacharacters (\\, %, _) for use with ESCAPE '\\'."""
    return s.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")

def _redact_obj(obj: object) -> object:
    """Recursively redact secrets inside metadata dicts/lists before persisting JSON."""
    if isinstance(obj, str):
        return S.redact_secrets(obj)
    if isinstance(obj, dict):
        return {(_redact_obj(k) if isinstance(k, str) else k): _redact_obj(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_redact_obj(v) for v in obj]
    if isinstance(obj, tuple):
        return [_redact_obj(v) for v in obj]
    return obj

def normalize_tech_text(text: str) -> str:
    """Preserve C++/C#/F# tokens symmetrically across indexing and querying."""
    s = text or ""
    if "+" not in s and "#" not in s:
        return s
    if "+" in s:
        s = _CPP_NORM_RE.sub(" cpp ", s)
    if "#" in s:
        s = _CS_NORM_RE.sub(" csharp ", s)
        s = _FS_NORM_RE.sub(" fsharp ", s)
    return s

def split_camel_snake(text: str) -> str:
    """Split camelCase/PascalCase/snake_case while preserving entity IDs (T-014, D-001, S1.C1)."""
    norm = normalize_tech_text(text)
    spaced = _CAMEL2_RE.sub(r"\1 \2", _CAMEL1_RE.sub(r"\1 \2", norm))
    toks = [t.lower() for t in _ALNUM_RE.findall(spaced)]
    # Also retain intact lowercase compound forms for entity IDs like t_014 / s1_c1
    for m in ENTITY_ID_RE.finditer(text or ""):
        toks.append(_EID_SEP_RE.sub("_", m.group(0).lower()))
    return " ".join(toks)

def tokenize_terms(text: str) -> list[str]:
    """Entity-ID-preserving, C++/C#-safe tokenizer for ranking, snippet matching, and literal floor."""
    raw = normalize_tech_text(text)
    out: list[str] = []
    for m in ENTITY_ID_RE.finditer(raw):
        out.append(m.group(0).lower())
    spaced = _CAMEL2_RE.sub(r"\1 \2", _CAMEL1_RE.sub(r"\1 \2", raw))
    for tok in _ALNUM_RE.findall(spaced):
        tl = tok.lower()
        if len(tl) >= 2:
            out.append(tl)
    return list(dict.fromkeys(out))

def _fts_near_operand(expr: str) -> str:
    """Convert an FTS5 term expression into a valid NEAR(...) string/phrase operand."""
    s = expr.strip()
    if s.startswith("(") and s.endswith(")"):
        m_q = re.search(r'"[^"]+"', s)
        if m_q:
            return m_q.group(0)
        inner = re.sub(r"[^A-Za-z0-9_]+", " ", s).strip().split()
        return inner[0] if inner else ""
    return s

def build_fts5_queries(raw_query: str) -> tuple[str, str, list[str]]:
    """Build safe FTS5 MATCH queries (strict AND first + relaxed OR fallback) + display terms.
    Auto-quotes hyphenated/dotted entity IDs (T-014 -> "t 014", S1.C1 -> "s1 c1") while preserving
    intentional "phrases", AND/OR/NOT, NEAR / NEAR/N / NEAR(...), and prefix*."""
    q = normalize_tech_text(raw_query).strip()
    if not q:
        return "", "", []
    # Tokenize keeping native NEAR(...), quoted phrases, explicit boolean operators, prefix*, and hyphen/dot compounds
    raw_parts = _FTS_RAW_PARTS_RE.findall(q)
    has_explicit_bool = any(
        p in ("AND", "OR", "NOT") or _FTS_NEAR_OP_RE.fullmatch(p) or _FTS_NEAR_FN_RE.fullmatch(p)
        for p in raw_parts
    )
    tagged: list[tuple[str, str]] = []
    plain_terms: list[str] = []
    after_not = False

    for part in raw_parts:
        m_nfn = _FTS_NEAR_FN_RE.fullmatch(part)
        if m_nfn:
            ntoks = [t.lower() for t in _ALNUM_RE.findall(m_nfn.group(1))]
            dist = m_nfn.group(2)
            if len(ntoks) >= 2:
                expr = f"NEAR({' '.join(ntoks)}, {dist})" if dist is not None else f"NEAR({' '.join(ntoks)})"
                tagged.append(("TERM", expr))
            elif len(ntoks) == 1:
                tagged.append(("TERM", ntoks[0]))
            if not after_not:
                plain_terms.extend(t for t in ntoks if len(t) >= 2)
            after_not = False
            continue
        m_nop = _FTS_NEAR_OP_RE.fullmatch(part)
        if m_nop:
            tagged.append(("NEAR", m_nop.group(1) or ""))
            after_not = False
            continue
        if part in ("AND", "OR", "NOT"):
            tagged.append(("OP", part))
            after_not = (part == "NOT")
            continue
        if part.startswith('"') and part.endswith('"') and len(part) >= 2:
            inner = re.sub(r'[^A-Za-z0-9_\s-]+', ' ', part[1:-1]).strip()
            inner_clean = re.sub(r'[-]+', ' ', inner).strip()
            if inner_clean:
                tagged.append(("TERM", f'"{inner_clean}"'))
                if not after_not:
                    plain_terms.extend(tokenize_terms(part[1:-1]))
            after_not = False
            continue
        is_prefix = part.endswith("*") and len(part) > 2
        core = part[:-1] if is_prefix else part
        # Hyphenated/dotted entity ID or compound (e.g., T-014, D-001, S1.C1, guard.py)
        if ENTITY_ID_RE.fullmatch(core):
            eid_phrase = _EID_SEP_RE.sub(" ", core.lower())
            tagged.append(("TERM", f'"{eid_phrase}"'))
            if not after_not:
                plain_terms.append(core.lower())
            after_not = False
            continue
        if ("-" in core or "." in core) and re.search(r"[A-Za-z0-9]", core):
            sub_toks = [t.lower() for t in _ALNUM_RE.findall(core)]
            if len(sub_toks) >= 2:
                tagged.append(("TERM", '"' + " ".join(sub_toks) + '"'))
                if not after_not:
                    plain_terms.extend(sub_toks)
                after_not = False
                continue
        clean = re.sub(r"[^A-Za-z0-9_]+", " ", core).strip()
        if not clean:
            after_not = False
            continue
        for word in clean.split():
            wl = word.lower()
            if not re.search(r"[a-z0-9]", wl):
                continue
            if is_prefix and len(wl) >= 2:
                tagged.append(("TERM", f"{wl}*"))
                if not after_not:
                    plain_terms.append(wl)
            else:
                split_w = _CAMEL2_RE.sub(r"\1 \2", _CAMEL1_RE.sub(r"\1 \2", word))
                subs = [t.lower() for t in _ALNUM_RE.findall(split_w)]
                if len(subs) > 1:
                    tagged.append(("TERM", f'({wl} OR "{" ".join(subs)}")'))
                    if not after_not:
                        plain_terms.extend(subs)
                else:
                    tagged.append(("TERM", wl))
                    if not after_not:
                        plain_terms.append(wl)
        after_not = False

    if not tagged:
        return "", "", []

    # Resolve infix `lhs NEAR[/N] rhs` into valid FTS5 `NEAR(lhs rhs[, N])` and sanitize binary operators
    resolved: list[tuple[str, str]] = []
    i = 0
    while i < len(tagged):
        kind_t, val = tagged[i]
        if kind_t == "NEAR":
            if resolved and resolved[-1][0] == "TERM" and i + 1 < len(tagged) and tagged[i + 1][0] == "TERM":
                lhs = _fts_near_operand(resolved[-1][1])
                rhs = _fts_near_operand(tagged[i + 1][1])
                if lhs and rhs:
                    resolved[-1] = ("TERM", f"NEAR({lhs} {rhs}, {val})" if val else f"NEAR({lhs} {rhs})")
                i += 2
                continue
            i += 1
            continue
        if kind_t == "OP":
            if not resolved:
                i += 1
                continue
            if resolved[-1][0] == "OP":
                # In FTS5, `AND NOT` is a syntax error because NOT is binary; rewrite `AND NOT` -> `NOT`.
                if resolved[-1][1] == "AND" and val == "NOT":
                    resolved[-1] = ("OP", "NOT")
                i += 1
                continue
            resolved.append((kind_t, val))
        else:
            resolved.append((kind_t, val))
        i += 1

    while resolved and resolved[0][0] != "TERM":
        resolved.pop(0)
    while resolved and resolved[-1][0] != "TERM":
        resolved.pop()
    if not resolved:
        return "", "", []

    fts_parts = [val for _, val in resolved]
    strict_q = " ".join(fts_parts)
    if has_explicit_bool or len(fts_parts) <= 1:
        relaxed_q = ""
    else:
        relaxed_q = " OR ".join(fts_parts)
    uniq_terms = list(dict.fromkeys(t for t in plain_terms if t))
    return strict_q, relaxed_q, uniq_terms

def open_db(db_path: Path, create: bool = True, *, read_only: bool = False) -> sqlite3.Connection:
    if read_only:
        if not db_path.is_file():
            raise FileNotFoundError(f"SQLite DB not found: {db_path}")
        uri = f"{db_path.resolve().as_uri()}?mode=ro"
        conn = sqlite3.connect(uri, uri=True, timeout=15.0)
    else:
        if create:
            db_path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(str(db_path), timeout=15.0)
    try:
        conn.row_factory = sqlite3.Row
        if read_only:
            with contextlib.suppress(sqlite3.Error):
                conn.execute("PRAGMA query_only=ON")
        else:
            conn.execute("PRAGMA journal_mode=WAL")
        for pragma in (
            "PRAGMA synchronous=NORMAL",
            "PRAGMA temp_store=MEMORY",
            "PRAGMA cache_size=-32000",
            "PRAGMA mmap_size=67108864",
        ):
            with contextlib.suppress(sqlite3.Error):
                conn.execute(pragma)
        if create and not read_only:
            ensure_schema(conn)
        return conn
    except BaseException:
        with contextlib.suppress(sqlite3.Error):
            conn.close()
        raise

def ensure_schema(conn: sqlite3.Connection) -> None:
    cur_ver = conn.execute("PRAGMA user_version").fetchone()[0]
    if cur_ver != DB_SCHEMA_VERSION:
        for tbl in ("chunks_fts", "chunks", "edges", "nodes", "symbols", "files", "communities", "glossary", "meta"):
            conn.execute(f"DROP TABLE IF EXISTS {tbl}")
    conn.executescript("""
        CREATE TABLE IF NOT EXISTS meta (
            k TEXT PRIMARY KEY,
            v TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS files (
            path TEXT PRIMARY KEY,
            kind TEXT NOT NULL,
            lang TEXT NOT NULL DEFAULT '',
            constituent TEXT NOT NULL DEFAULT '',
            mtime_ns INTEGER NOT NULL DEFAULT 0,
            size INTEGER NOT NULL DEFAULT 0,
            sha256 TEXT NOT NULL DEFAULT '',
            tracked INTEGER NOT NULL DEFAULT 1,
            loc INTEGER NOT NULL DEFAULT 0,
            skipped_reason TEXT NOT NULL DEFAULT ''
        );
        CREATE TABLE IF NOT EXISTS symbols (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            file TEXT NOT NULL,
            name TEXT NOT NULL,
            qualname TEXT NOT NULL,
            kind TEXT NOT NULL,
            line INTEGER NOT NULL,
            end_line INTEGER NOT NULL,
            signature TEXT NOT NULL DEFAULT '',
            doc TEXT NOT NULL DEFAULT '',
            exported INTEGER NOT NULL DEFAULT 1,
            callees_json TEXT NOT NULL DEFAULT '[]',
            bases_json TEXT NOT NULL DEFAULT '[]'
        );
        CREATE INDEX IF NOT EXISTS idx_symbols_file ON symbols(file);
        CREATE INDEX IF NOT EXISTS idx_symbols_name ON symbols(name);
        CREATE INDEX IF NOT EXISTS idx_symbols_qualname ON symbols(qualname);
        CREATE TABLE IF NOT EXISTS nodes (
            id TEXT PRIMARY KEY,
            node_type TEXT NOT NULL,
            label TEXT NOT NULL,
            path TEXT NOT NULL DEFAULT '',
            line INTEGER NOT NULL DEFAULT 1,
            status TEXT NOT NULL DEFAULT '',
            community_id INTEGER NOT NULL DEFAULT -1,
            meta_json TEXT NOT NULL DEFAULT '{}'
        );
        CREATE INDEX IF NOT EXISTS idx_nodes_path ON nodes(path);
        CREATE INDEX IF NOT EXISTS idx_nodes_type ON nodes(node_type);
        CREATE TABLE IF NOT EXISTS edges (
            src TEXT NOT NULL,
            dst TEXT NOT NULL,
            rel TEXT NOT NULL,
            confidence TEXT NOT NULL DEFAULT 'EXACT',
            weight REAL NOT NULL DEFAULT 1.0,
            source_file TEXT NOT NULL DEFAULT '',
            line INTEGER NOT NULL DEFAULT 1,
            evidence_quote TEXT NOT NULL DEFAULT ''
        );
        CREATE INDEX IF NOT EXISTS idx_edges_src ON edges(src);
        CREATE INDEX IF NOT EXISTS idx_edges_dst ON edges(dst);
        CREATE INDEX IF NOT EXISTS idx_edges_rel ON edges(rel);
        CREATE TABLE IF NOT EXISTS chunks (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            file TEXT NOT NULL,
            kind TEXT NOT NULL,
            title TEXT NOT NULL,
            symbol TEXT NOT NULL DEFAULT '',
            start_line INTEGER NOT NULL,
            end_line INTEGER NOT NULL,
            text_redacted TEXT NOT NULL,
            sym_split TEXT NOT NULL DEFAULT ''
        );
        CREATE INDEX IF NOT EXISTS idx_chunks_file ON chunks(file);
        CREATE INDEX IF NOT EXISTS idx_chunks_kind ON chunks(kind);
        CREATE TABLE IF NOT EXISTS communities (
            community_id INTEGER PRIMARY KEY,
            label TEXT NOT NULL,
            node_count INTEGER NOT NULL,
            cohesion REAL NOT NULL,
            hub_node TEXT NOT NULL,
            members_json TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS glossary (
            term TEXT NOT NULL,
            target_tokens TEXT NOT NULL,
            source TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_glossary_term ON glossary(term);
    """)
    if has_fts5(conn):
        conn.execute(
            "CREATE VIRTUAL TABLE IF NOT EXISTS chunks_fts USING fts5("
            "symbol, sym_split, title, path, body, "
            "content='chunks', content_rowid='id', tokenize='unicode61')"
        )
    conn.execute(f"PRAGMA user_version = {DB_SCHEMA_VERSION}")
    conn.commit()

def _stat_git_index_at(root_dir: Path) -> list | None:
    """Return [index_path, mtime_ns, size] for root_dir/.git/index (or linked worktree gitdir/index)."""
    git_p = root_dir / ".git"
    idx_p: Path | None = None
    try:
        if git_p.is_dir():
            idx_p = git_p / "index"
        elif git_p.is_file():
            lines = git_p.read_text(encoding="utf-8", errors="replace").splitlines()
            if lines and lines[0].strip().startswith("gitdir:"):
                gd = Path(lines[0].strip()[len("gitdir:"):].strip())
                if not gd.is_absolute():
                    gd = (root_dir / gd).resolve()
                idx_p = gd / "index"
        if idx_p is not None:
            st = os.lstat(idx_p)
            if stat.S_ISREG(st.st_mode):
                return [str(idx_p), st.st_mtime_ns, st.st_size]
    except OSError:
        return None
    return None

def _collect_sync_dir_mtimes(root_dir: Path, db_path: Path, rel_paths: list[str], max_dirs: int = 2048) -> dict[str, list[int]] | None:
    """Snapshot (mtime_ns, size) for parent directories of indexed files (excluding verify/ & DB dir)."""
    root_res = root_dir.resolve()
    skip_dirs: set[str] = {"verify", "verify/logs"}
    with contextlib.suppress(OSError):
        db_parent_res = db_path.parent.resolve()
        if db_parent_res.is_relative_to(root_res):
            rel_db_dir = db_parent_res.relative_to(root_res).as_posix()
            skip_dirs.add(rel_db_dir)
    parents: set[str] = set()
    for rel in rel_paths:
        par = Path(rel).parent.as_posix()
        while par:
            if par in skip_dirs or par.startswith("verify/"):
                break
            if par in parents:
                break
            parents.add(par)
            if len(parents) > max_dirs:
                return None
            if par == ".":
                break
            nxt = Path(par).parent.as_posix()
            if nxt == par:
                break
            par = nxt
    out: dict[str, list[int]] = {}
    for drel in sorted(parents):
        dp = root_res if drel == "." else (root_res / drel)
        try:
            st = os.lstat(dp)
            if stat.S_ISDIR(st.st_mode):
                out[drel] = [st.st_mtime_ns, st.st_size]
        except OSError:
            continue
    return out

def is_db_fresh_fast(db_path: Path, root_dir: Path, max_sample: int = 2000) -> bool:
    """Fast DB freshness check: verifies DB exists, schema_version matches DB_SCHEMA_VERSION,
    parent directory & git-index fingerprints match, and indexed files match on-disk (mtime_ns, size)
    via os.lstat without spawning git or parsing JSON."""
    db_p = Path(db_path)
    if not db_p.is_file():
        return False
    conn: sqlite3.Connection | None = None
    try:
        conn = open_db(db_p, create=False, read_only=True)
        conn.row_factory = None
        ver_row = conn.execute("PRAGMA user_version").fetchone()
        if not ver_row or int(ver_row[0]) != DB_SCHEMA_VERSION:
            return False
        meta = dict(
            conn.execute(
                "SELECT k, v FROM meta WHERE k IN ('built_at_utc', 'fast_git_index', 'fast_dir_mtimes', 'sync_dir_mtimes')"
            ).fetchall()
        )
        limit = int(max_sample)
        if limit > 0:
            rows = conn.execute(
                "SELECT path, mtime_ns, size FROM files "
                "WHERE skipped_reason = '' ORDER BY tracked DESC, mtime_ns DESC LIMIT ?",
                (limit,),
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT path, mtime_ns, size FROM files "
                "WHERE skipped_reason = '' ORDER BY tracked DESC, mtime_ns DESC"
            ).fetchall()
        if not rows and "built_at_utc" not in meta:
            return False
        skip_rows = conn.execute(
            "SELECT path, skipped_reason FROM files WHERE skipped_reason IN ('too_large', 'symlink')"
        ).fetchall()
    except (sqlite3.Error, OSError, ValueError):
        return False
    finally:
        if conn is not None:
            with contextlib.suppress(sqlite3.Error):
                conn.close()

    root_p = Path(root_dir)
    raw_git = meta.get("fast_git_index")
    if raw_git is not None and raw_git != "null":
        try:
            if json.loads(raw_git) != _stat_git_index_at(root_p):
                return False
        except (ValueError, OSError):
            return False

    raw_dirs = meta.get("fast_dir_mtimes") or meta.get("sync_dir_mtimes")
    if raw_dirs and raw_dirs != "null":
        try:
            dir_mtimes = json.loads(raw_dirs)
        except ValueError:
            return False
        if isinstance(dir_mtimes, dict):
            root_str_d = os.fspath(root_p)
            for dpath, expected in dir_mtimes.items():
                target_d = root_str_d if dpath == "." else os.path.join(root_str_d, dpath)
                try:
                    st_d = os.lstat(target_d)
                except OSError:
                    return False
                if not stat.S_ISDIR(st_d.st_mode) or [st_d.st_mtime_ns, st_d.st_size] != expected:
                    return False

    root_str = os.fspath(root_p)
    join = os.path.join
    lstat = os.lstat
    is_reg = stat.S_ISREG
    for rel_path, mtime_ns, size in rows:
        try:
            st = lstat(join(root_str, rel_path))
        except OSError:
            return False
        if not is_reg(st.st_mode) or st.st_mtime_ns != mtime_ns or st.st_size != size:
            return False
    for rel_path, reason in skip_rows:
        try:
            st = lstat(join(root_str, rel_path))
        except OSError:
            return False
        if reason == "too_large" and st.st_size <= MAX_DB_FILE_BYTES:
            return False
        if reason == "symlink" and not stat.S_ISLNK(st.st_mode):
            return False
    return True


class WarmDbHandle:
    """Persistent read-only SQLite handle that caches (st_ino, st_mtime_ns, st_size) of the DB and its -wal sidecar
    plus PRAGMA data_version, and transparently closes/reopens when the DB changes or the connection was closed."""

    def __init__(self, db_path: Path | str) -> None:
        self._db_path = Path(db_path)
        self._wal_path = Path(f"{self._db_path}-wal")
        self._conn: sqlite3.Connection | None = None
        self._fp: tuple[tuple[int, int, int] | None, tuple[int, int, int] | None] | None = None
        self._data_version: int | None = None

    @property
    def db_path(self) -> Path:
        return self._db_path

    @staticmethod
    def _stat_fp(path: Path) -> tuple[int, int, int] | None:
        try:
            st = os.stat(path)
            return (st.st_ino, st.st_mtime_ns, st.st_size)
        except OSError:
            return None

    def _fingerprint(self) -> tuple[tuple[int, int, int] | None, tuple[int, int, int] | None]:
        return (self._stat_fp(self._db_path), self._stat_fp(self._wal_path))

    def get(self) -> sqlite3.Connection:
        fp = self._fingerprint()
        if fp[0] is None:
            self.close()
            raise FileNotFoundError(f"SQLite DB not found: {self._db_path}")
        if self._conn is not None and fp == self._fp:
            try:
                dv = self._conn.execute("PRAGMA data_version").fetchone()[0]
                if dv == self._data_version:
                    return self._conn
            except sqlite3.Error:
                self._data_version = None
        self.close()
        conn = open_db(self._db_path, create=False, read_only=True)
        try:
            dv = conn.execute("PRAGMA data_version").fetchone()[0]
        except BaseException:
            with contextlib.suppress(sqlite3.Error):
                conn.close()
            raise
        self._conn = conn
        self._fp = self._fingerprint()
        self._data_version = dv
        return conn

    def close(self) -> None:
        conn = self._conn
        self._conn = None
        self._fp = None
        self._data_version = None
        if conn is not None:
            with contextlib.suppress(sqlite3.Error):
                conn.close()

    def __del__(self) -> None:
        with contextlib.suppress(Exception):
            self.close()

    def __enter__(self) -> WarmDbHandle:
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        self.close()


def _delete_files_rows(conn: sqlite3.Connection, paths: list[str], fts_on: bool) -> None:
    if not paths:
        return
    for i in range(0, len(paths), 500):
        batch = paths[i : i + 500]
        ph = ",".join("?" for _ in batch)
        if fts_on:
            rows = conn.execute(
                f"SELECT id, symbol, sym_split, title, file, text_redacted FROM chunks WHERE file IN ({ph})",
                batch,
            ).fetchall()
            if rows:
                conn.executemany(
                    "INSERT INTO chunks_fts(chunks_fts, rowid, symbol, sym_split, title, path, body) "
                    "VALUES('delete', ?, ?, ?, ?, ?, ?)",
                    [
                        (
                            r["id"],
                            r["symbol"],
                            r["sym_split"],
                            r["title"],
                            normalize_tech_text(r["file"]),
                            r["text_redacted"],
                        )
                        for r in rows
                    ],
                )
        conn.execute(f"DELETE FROM chunks WHERE file IN ({ph})", batch)
        conn.execute(f"DELETE FROM symbols WHERE file IN ({ph})", batch)
        conn.execute(f"DELETE FROM files WHERE path IN ({ph})", batch)


def _delete_file_rows(conn: sqlite3.Connection, path: str, fts_on: bool) -> None:
    _delete_files_rows(conn, [path], fts_on)


def _next_chunk_id(conn: sqlite3.Connection) -> int:
    max_row = conn.execute("SELECT COALESCE(MAX(id), 0) FROM chunks").fetchone()
    max_id = int(max_row[0]) if max_row and max_row[0] else 0
    seq = 0
    try:
        seq_row = conn.execute("SELECT seq FROM sqlite_sequence WHERE name = 'chunks'").fetchone()
        if seq_row and seq_row[0]:
            seq = int(seq_row[0])
    except sqlite3.OperationalError:
        seq = 0
    return max(max_id, seq) + 1


def _prepare_chunk_fields(
    *,
    file: str,
    kind: str,
    title: str,
    symbol: str,
    start_line: int,
    end_line: int,
    raw_text: str,
) -> tuple[str, str, str, str, int, int, str, str, str]:
    # Mandatory pre-insert redaction: raw secrets must NEVER be persisted to SQLite!
    red_body = normalize_tech_text(S.redact_secrets(raw_text))
    red_title = normalize_tech_text(S.redact_secrets(title)[:160])
    red_sym = S.redact_secrets(symbol)[:160]
    sym_split = split_camel_snake(f"{red_sym} {red_title} {file}")
    norm_file = normalize_tech_text(file)
    return file, kind, red_title, red_sym, start_line, end_line, red_body, sym_split, norm_file


def _flush_ingestion_batch(
    conn: sqlite3.Connection,
    fts_on: bool,
    files_rows: list[tuple],
    symbols_rows: list[tuple],
    chunks_rows: list[tuple],
    fts_rows: list[tuple],
) -> None:
    if files_rows:
        conn.executemany(
            "INSERT INTO files(path, kind, lang, constituent, mtime_ns, size, sha256, tracked, loc, skipped_reason) "
            "VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            files_rows,
        )
        files_rows.clear()
    if symbols_rows:
        conn.executemany(
            "INSERT INTO symbols(file, name, qualname, kind, line, end_line, signature, doc, exported, callees_json, bases_json) "
            "VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            symbols_rows,
        )
        symbols_rows.clear()
    if chunks_rows:
        conn.executemany(
            "INSERT INTO chunks(id, file, kind, title, symbol, start_line, end_line, text_redacted, sym_split) "
            "VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?)",
            chunks_rows,
        )
        chunks_rows.clear()
    if fts_on and fts_rows:
        conn.executemany(
            "INSERT INTO chunks_fts(rowid, symbol, sym_split, title, path, body) "
            "VALUES(?, ?, ?, ?, ?, ?)",
            fts_rows,
        )
        fts_rows.clear()


def _insert_chunk(
    conn: sqlite3.Connection,
    fts_on: bool,
    *,
    file: str,
    kind: str,
    title: str,
    symbol: str,
    start_line: int,
    end_line: int,
    raw_text: str,
) -> None:
    f_p, c_kind, red_title, red_sym, sl, el, red_body, sym_split, norm_file = _prepare_chunk_fields(
        file=file,
        kind=kind,
        title=title,
        symbol=symbol,
        start_line=start_line,
        end_line=end_line,
        raw_text=raw_text,
    )
    cur = conn.execute(
        "INSERT INTO chunks(file, kind, title, symbol, start_line, end_line, text_redacted, sym_split) "
        "VALUES(?, ?, ?, ?, ?, ?, ?, ?)",
        (f_p, c_kind, red_title, red_sym, sl, el, red_body, sym_split),
    )
    if fts_on:
        conn.execute(
            "INSERT INTO chunks_fts(rowid, symbol, sym_split, title, path, body) VALUES(?, ?, ?, ?, ?, ?)",
            (cur.lastrowid, red_sym, sym_split, red_title, norm_file, red_body),
        )

def chunk_text_for_db(
    rel_path: str,
    kind: str,
    raw_text: str,
    symbols: list[dict] | None = None,
) -> list[dict]:
    """Produce compact, line-accurate chunks for SQLite FTS5 indexing (dual file + per-declaration for code)."""
    lines = raw_text.splitlines()
    n_lines = len(lines)
    if n_lines == 0:
        return []
    fname = Path(rel_path).name
    out: list[dict] = []

    if kind == "code":
        syms = sorted(symbols or [], key=lambda s: int(s.get("line", 1)))
        if syms:
            # Per-declaration chunks (exact go-to-def + focused BM25 length)
            for idx, s in enumerate(syms):
                sl = max(1, min(n_lines, int(s.get("line", 1))))
                el = int(s.get("end_line") or 0)
                if el < sl:
                    nxt_l = int(syms[idx + 1].get("line", n_lines + 1)) - 1 if idx + 1 < len(syms) else n_lines
                    el = min(n_lines, max(sl, min(nxt_l, sl + 60)))
                el = min(n_lines, max(sl, el))
                seg = "\n".join(lines[sl - 1 : min(el, sl + 119)])
                if seg.strip():
                    out.append({
                        "title": f"{fname}: {s.get('name', '')}",
                        "symbol": str(s.get("name") or ""),
                        "start_line": sl,
                        "end_line": el,
                        "text": seg,
                    })
            # Also index file header / module-level lines if non-empty before first symbol
            first_l = max(1, int(syms[0].get("line", 1)))
            if first_l > 1:
                hdr_seg = "\n".join(lines[: min(first_l - 1, 80)]).strip()
                if hdr_seg:
                    out.append({
                        "title": f"{fname} (module header)",
                        "symbol": "",
                        "start_line": 1,
                        "end_line": min(first_l - 1, 80),
                        "text": hdr_seg,
                    })
            return out
        for start_i in range(0, n_lines, 100):
            end_i = min(n_lines, start_i + 100)
            seg = "\n".join(lines[start_i:end_i])
            if seg.strip():
                out.append({
                    "title": f"{fname}:L{start_i + 1}-{end_i}",
                    "symbol": "",
                    "start_line": start_i + 1,
                    "end_line": end_i,
                    "text": seg,
                })
        return out

    if kind in ("doc", "adr", "task"):
        sections: list[tuple[int, int, str]] = []
        cur_s, cur_t = 1, fname
        fence_ch, fence_len = "", 0
        for idx, ln in enumerate(lines, 1):
            fence_ch, fence_len, toggled = S.step_fence(ln, fence_ch, fence_len)
            if toggled or fence_ch:
                continue
            hm = re.match(r"^(#{1,6})\s+(.+?)\s*$", ln)
            if hm:
                if idx > cur_s:
                    sections.append((cur_s, idx - 1, cur_t))
                cur_s, cur_t = idx, hm.group(2).strip()
        if cur_s <= n_lines:
            sections.append((cur_s, n_lines, cur_t))
        for s_s, s_e, s_t in sections:
            for sub_s in range(s_s, s_e + 1, 100):
                sub_e = min(s_e, sub_s + 99)
                seg = "\n".join(lines[sub_s - 1 : sub_e]).strip()
                if seg:
                    out.append({"title": s_t, "symbol": "", "start_line": sub_s, "end_line": sub_e, "text": seg})
        return out

    if kind in ("event", "lesson"):
        for start_i in range(0, n_lines, 20):
            end_i = min(n_lines, start_i + 20)
            seg = "\n".join(lines[start_i:end_i]).strip()
            if seg:
                out.append({"title": f"{fname}:L{start_i + 1}-{end_i}", "symbol": "", "start_line": start_i + 1, "end_line": end_i, "text": seg})
        return out

    for start_i in range(0, n_lines, 100):
        end_i = min(n_lines, start_i + 100)
        seg = "\n".join(lines[start_i:end_i]).strip()
        if seg:
            out.append({"title": fname if n_lines <= 100 else f"{fname}:L{start_i + 1}-{end_i}", "symbol": "", "start_line": start_i + 1, "end_line": end_i, "text": seg})
    return out

def _extract_cross_artifact_graph(
    conn: sqlite3.Connection,
    code_files: dict[str, dict],
    code_edges: list[dict],
    leaves: dict[str, dict],
    pm_edges: list[dict],
    feats: list[dict],
    root_dir: Path,
) -> str:
    """Populate unified cross-artifact nodes & deterministic edges (with verbatim evidence quotes)
    linking Code <-> Tests <-> Constituents <-> Features <-> Tasks <-> ADRs <-> Findings <-> Lessons <-> Docs.
    Returns topology XOR-SHA256 hash for Louvain cache invalidation."""
    conn.execute("DELETE FROM edges")
    conn.execute("DELETE FROM nodes")

    nodes_rows: list[tuple] = []
    edges_rows: list[tuple] = []
    seen_nodes: set[str] = set()
    seen_edges: set[tuple] = set()

    def add_node(nid: str, ntype: str, label: str, path: str = "", line: int = 1, status: str = "", meta: dict | None = None):
        if nid in seen_nodes:
            return
        seen_nodes.add(nid)
        red_meta = _redact_obj(meta) if meta else {}
        nodes_rows.append((
            nid, ntype, S.redact_secrets(label)[:140], path, int(line), S.redact_secrets(status)[:80], -1,
            json.dumps(red_meta, separators=(",", ":")),
        ))

    def add_edge(src: str, dst: str, rel: str, conf: str = "EXACT", weight: float = 1.0, sfile: str = "", line: int = 1, quote: str = ""):
        if not src or not dst or src == dst:
            return
        key = (src, dst, rel, int(line))
        if key in seen_edges:
            return
        seen_edges.add(key)
        edges_rows.append((src, dst, rel, conf, float(weight), sfile, int(line), S.redact_secrets(quote)[:140]))

    all_code_paths = set(code_files.keys())
    sym_to_files: dict[str, list[str]] = defaultdict(list)

    # 1. Code/Test file nodes + symbol index
    for fp, info in sorted(code_files.items()):
        is_test = S.is_test_path(fp)
        cid = S.file_to_leaf(fp, leaves) if leaves else ""
        add_node(f"file:{fp}", "test" if is_test else "code", Path(fp).name, fp, 1, "", {"lang": info.get("lang", ""), "loc": info.get("loc", 0), "constituent": cid})
        if cid:
            add_edge(f"file:{fp}", f"const:{cid}", "owned_by", "EXACT", 1.0, "PROJECT-MAP.md", 1, f"{fp} -> {cid}")
        for s in info.get("symbols") or []:
            nm = str(s.get("name") or "")
            if nm:
                sym_to_files[nm].append(fp)
                short = nm.split(".")[-1]
                if short != nm:
                    sym_to_files[short].append(fp)

    # 2. Code import & test-covers edges
    imports_by_file: dict[str, set[str]] = defaultdict(set)
    topo_hash = hashlib.sha256()
    for e in sorted(code_edges, key=lambda x: (x["source"], x["target"], x["line"], x["kind"])):
        src, dst = e["source"], e["target"]
        ek = str(e.get("kind") or "import")
        is_test_src = S.is_test_path(src)
        rel = "tests" if (is_test_src and not S.is_test_path(dst)) else ("type_only" if ek in S.NON_RUNTIME_EDGE_TYPES else "imports")
        add_edge(f"file:{src}", f"file:{dst}", rel, "EXACT", 1.0 if rel == "imports" else 0.5, src, int(e.get("line", 1)), f"{ek} {dst}")
        imports_by_file[src].add(dst)
        if rel == "imports":
            topo_hash.update(f"{src}->{dst}\n".encode("utf-8"))

    # 3. Symbol-level call edges (file-level resolved vs heuristic)
    for fp, info in sorted(code_files.items()):
        if S.is_test_path(fp):
            continue
        imp_set = imports_by_file.get(fp, set())
        for c in info.get("calls") or []:
            cname = str(c.get("name") or "")
            if not cname or len(cname) < 3:
                continue
            tgts = sym_to_files.get(cname)
            if not tgts:
                continue
            uniq_tgts = [t for t in dict.fromkeys(tgts) if t != fp and not S.is_test_path(t)]
            if not uniq_tgts:
                continue
            direct = [t for t in uniq_tgts if t in imp_set]
            if direct:
                for t in direct[:3]:
                    add_edge(f"file:{fp}", f"file:{t}", "calls", "EXACT", 0.8, fp, int(c.get("line", 1)), f"call {cname}()")
            elif len(uniq_tgts) == 1:
                add_edge(f"file:{fp}", f"file:{uniq_tgts[0]}", "calls", "HEURISTIC", 0.4, fp, int(c.get("line", 1)), f"call {cname}()")

    # 4. Constituents & Features (PROJECT-MAP.md)
    for cid, cinfo in sorted(leaves.items()):
        add_node(f"const:{cid}", "constituent", f"{cid} {cinfo.get('Name', '')}".strip(), "PROJECT-MAP.md", 1, str(cinfo.get("Status", "planned")), {"layer": cinfo.get("Layer", ""), "lane": cinfo.get("Lane", "")})
    for pe in pm_edges:
        u, v = pe.get("From", ""), pe.get("To", "")
        if u in leaves and v in leaves:
            add_edge(f"const:{u}", f"const:{v}", "map_edge", "EXACT", 1.0, "PROJECT-MAP.md", 1, str(pe.get("Interface") or pe.get("Type") or ""))
    for f in feats:
        fid = str(f.get("Feature") or "").strip()
        if not fid or "{{" in fid:
            continue
        add_node(f"feat:{fid}", "feature", f"{fid} {f.get('Name', '')}".strip(), "PROJECT-MAP.md", 1, str(f.get("Status", "planned")), {"moscow": f.get("MoSCoW", "")})
        for cid in [x.strip().strip("`") for x in str(f.get("Constituents") or "").split(",") if x.strip()]:
            if cid in leaves:
                add_edge(f"const:{cid}", f"feat:{fid}", "part_of", "EXACT", 1.0, "PROJECT-MAP.md", 1, f"{cid} in {fid}")

    # 5. ADRs (docs/decisions/D-*.md) -> governed files, symbols, constituents, supersedes
    ddir = root_dir / "docs/decisions"
    if ddir.is_dir():
        for p in sorted(ddir.glob("D-*.md")):
            if not p.is_file() or p.is_symlink():
                continue
            m = re.match(r"^(D-\d+)", p.name, re.I)
            if not m:
                continue
            did = m.group(1).upper()
            rel_p = p.relative_to(root_dir).as_posix()
            raw = p.read_text(encoding="utf-8", errors="replace")
            raw_lines = raw.splitlines()
            title = raw_lines[0].lstrip("# ").strip() if raw_lines else did
            st = S.decision_status(did)
            add_node(f"adr:{did}", "adr", title, rel_p, 1, st)
            for lno, ln in enumerate(raw_lines, 1):
                ms = re.search(r"\bSupersedes\s*:\s*(D-\d+)\b", ln, re.I)
                if ms:
                    add_edge(f"adr:{did}", f"adr:{ms.group(1).upper()}", "supersedes", "EXACT", 1.0, rel_p, lno, ln.strip())
                for cid_m in re.finditer(r"\b(S\d+\.C\d+(?:\.M\d+)?)\b", ln):
                    cid = cid_m.group(1)
                    if cid in leaves:
                        add_edge(f"adr:{did}", f"const:{cid}", "governs", "EXACT", 1.0, rel_p, lno, ln.strip())
                for bt in re.findall(r"`([^`]+)`", ln):
                    tok = S.norm_rel_path(bt.strip())
                    if tok in all_code_paths:
                        add_edge(f"adr:{did}", f"file:{tok}", "governs", "EXACT", 1.0, rel_p, lno, ln.strip())
                    elif bt.strip() in sym_to_files:
                        for fp in sym_to_files[bt.strip()][:3]:
                            add_edge(f"adr:{did}", f"file:{fp}", "governs", "HEURISTIC", 0.7, rel_p, lno, ln.strip())

    # 6. Tasks & Findings (tasks/T-*.md)
    tdir = root_dir / "tasks"
    if tdir.is_dir():
        for p in sorted(tdir.glob("T-*.md")):
            if not p.is_file() or p.is_symlink():
                continue
            rel_p = p.relative_to(root_dir).as_posix()
            raw = p.read_text(encoding="utf-8", errors="replace")
            fm = S.parse_fm(raw, require=False)
            tid = str(fm.get("id") or "").strip()
            if not tid:
                continue
            st = str(fm.get("status") or "ready").strip().lower()
            add_node(f"task:{tid}", "task", f"{tid}: {fm.get('title', '')}".strip(": "), rel_p, 1, st, {"approval": fm.get("approval", "A1"), "lane": fm.get("lane", "")})
            for cid in S.as_list(fm.get("constituents")):
                if cid in leaves:
                    add_edge(f"task:{tid}", f"const:{cid}", "modifies", "EXACT", 1.0, rel_p, 1, f"constituents: {cid}")
            for dep in S.as_list(fm.get("depends_on")) + S.as_list(fm.get("requires_decisions")):
                du = dep.strip().upper()
                if re.fullmatch(r"T-\d+", du):
                    add_edge(f"task:{tid}", f"task:{du}", "depends_on", "EXACT", 1.0, rel_p, 1, f"depends_on: {du}")
                elif re.fullmatch(r"D-\d+", du):
                    add_edge(f"task:{tid}", f"adr:{du}", "requires_adr", "EXACT", 1.0, rel_p, 1, f"requires: {du}")
            tset = S.as_list(fm.get("touch_set"))
            if tset:
                for fp in sorted(all_code_paths):
                    if any(S.matches_glob(fp, pat) for pat in tset):
                        add_edge(f"task:{tid}", f"file:{fp}", "touches", "EXACT", 1.0, rel_p, 1, f"touch_set matches {fp}")
            for idx_f, fnd in enumerate(S.parse_findings_block(raw), 1):
                if str(fnd.get("status", "open")).strip().lower() != "open":
                    continue
                sev = str(fnd.get("severity", "P2")).strip().upper()
                fp = S.norm_rel_path(str(fnd.get("path") or ""))
                fnid = f"finding:{tid}:{idx_f}"
                ev = str(fnd.get("evidence") or fnd.get("existing_code") or "open finding")
                add_node(fnid, "finding", f"[{sev}] {tid}: {ev[:80]}", rel_p, 1, "open", {"severity": sev, "file": fp})
                add_edge(fnid, f"task:{tid}", "reported_on", "EXACT", 1.0, rel_p, 1, ev)
                if fp and fp in all_code_paths:
                    add_edge(fnid, f"file:{fp}", "finding_on", "EXACT", 1.0, rel_p, 1, ev)
                elif fp:
                    cid_f = S.file_to_leaf(fp, leaves)
                    if cid_f:
                        add_edge(fnid, f"const:{cid_f}", "finding_on", "EXACT", 1.0, rel_p, 1, ev)

    # 7. Lessons (verify/lessons/*.jsonl)
    ldir = root_dir / "verify/lessons"
    if ldir.is_dir():
        for p in sorted(ldir.glob("*.jsonl")):
            if not p.is_file() or p.is_symlink():
                continue
            rel_p = p.relative_to(root_dir).as_posix()
            for lno, ln in enumerate(p.read_text(encoding="utf-8", errors="replace").splitlines(), 1):
                if not ln.strip():
                    continue
                try:
                    obj = json.loads(ln)
                except Exception:
                    continue
                if not isinstance(obj, dict):
                    continue
                note = str(obj.get("note") or obj.get("lesson") or "").strip()
                if not note:
                    continue
                lnid = f"lesson:{rel_p}:{lno}"
                add_node(lnid, "lesson", f"[{obj.get('outcome', 'note')}] {note[:80]}", rel_p, lno, str(obj.get("outcome", "")), {"topic": obj.get("topic", ""), "task": obj.get("task", "")})
                tid_l = str(obj.get("task") or "").strip()
                if tid_l:
                    add_edge(lnid, f"task:{tid_l}", "lesson_for", "EXACT", 1.0, rel_p, lno, note)
                for lf in S.as_list(obj.get("files")):
                    lfp = S.norm_rel_path(lf)
                    if lfp in all_code_paths:
                        add_edge(lnid, f"file:{lfp}", "lesson_for", "EXACT", 1.0, rel_p, lno, note)
                lesson_blob = f"{obj.get('topic', '')} {note}"
                for cid_m in re.finditer(r"\b(S\d+\.C\d+(?:\.M\d+)?)\b", lesson_blob):
                    cid_l = cid_m.group(1)
                    if cid_l in leaves:
                        add_edge(lnid, f"const:{cid_l}", "lesson_for", "EXACT", 1.0, rel_p, lno, note)
                for cand_m in re.finditer(r"(?<![A-Za-z0-9_./-])([A-Za-z0-9_.-]+/[A-Za-z0-9_./-]+)", lesson_blob):
                    lfp = S.norm_rel_path(cand_m.group(1).rstrip(".,:;`'\")"))
                    if lfp in all_code_paths:
                        add_edge(lnid, f"file:{lfp}", "lesson_for", "EXACT", 1.0, rel_p, lno, note)

    # 8. Docs -> Code citations (Markdown links & backticked repo file paths)
    for r in conn.execute("SELECT path FROM files WHERE kind = 'doc' AND skipped_reason = ''").fetchall():
        dp = r["path"]
        p_abs = root_dir / dp
        if not p_abs.is_file() or p_abs.is_symlink():
            continue
        add_node(f"doc:{dp}", "doc", Path(dp).name, dp, 1)
        try:
            dlines = p_abs.read_text(encoding="utf-8", errors="replace").splitlines()
        except OSError:
            continue
        for lno, ln in enumerate(dlines[:400], 1):
            for ref in re.findall(r"\]\(([^)#\s]+)\)|`([A-Za-z0-9_.-]+/[A-Za-z0-9_./-]+)`", ln):
                cand = S.norm_rel_path(ref[0] or ref[1])
                if cand in all_code_paths:
                    add_edge(f"doc:{dp}", f"file:{cand}", "cites", "EXACT", 0.6, dp, lno, ln.strip())

    conn.executemany(
        "INSERT OR REPLACE INTO nodes(id, node_type, label, path, line, status, community_id, meta_json) VALUES(?, ?, ?, ?, ?, ?, ?, ?)",
        nodes_rows,
    )
    conn.executemany(
        "INSERT INTO edges(src, dst, rel, confidence, weight, source_file, line, evidence_quote) VALUES(?, ?, ?, ?, ?, ?, ?, ?)",
        edges_rows,
    )

    # 9. Zero-dep domain glossary (PROJECT-MAP Constituents/Features + PRD headings -> code symbols/stems)
    conn.execute("DELETE FROM glossary")
    const_tokens: dict[str, list[str]] = {}
    const_files: dict[str, list[str]] = defaultdict(list)
    for fp, info in sorted(code_files.items()):
        if S.is_test_path(fp):
            continue
        cid_f = S.file_to_leaf(fp, leaves) if leaves else ""
        if cid_f:
            const_files[cid_f].append(fp)
    for cid, cinfo in sorted(leaves.items()):
        toks_out: list[str] = []
        for fp in const_files.get(cid, [])[:12]:
            st = Path(fp).stem.lower()
            if len(st) >= 3 and st not in FTS_STOPWORDS:
                toks_out.append(st)
            for sym in (code_files.get(fp, {}).get("symbols") or [])[:6]:
                sn = str(sym.get("name") or "").split(".")[-1]
                if sn and not sn.startswith("_") and len(sn) >= 3:
                    toks_out.append(sn.lower())
        const_tokens[cid] = list(dict.fromkeys(toks_out))[:12]

    glossary_rows: list[tuple[str, str, str]] = []
    seen_gl: set[tuple[str, str]] = set()
    req_to_cids: dict[str, list[str]] = defaultdict(list)
    for cid, cinfo in sorted(leaves.items()):
        tgts = const_tokens.get(cid) or []
        if not tgts:
            continue
        tgt_str = " ".join(tgts)
        for req_m in re.finditer(r"\b(?:FR|NFR)-\d+\b", str(cinfo.get("Requirements") or ""), re.I):
            req_to_cids[req_m.group(0).upper()].append(cid)
        for term in tokenize_terms(S.redact_secrets(str(cinfo.get("Name") or ""))):
            if len(term) >= 3 and term not in FTS_STOPWORDS and (term, tgt_str) not in seen_gl:
                seen_gl.add((term, tgt_str))
                glossary_rows.append((term, tgt_str, f"const:{cid}"))
    for f in feats:
        f_cids = [x.strip().strip("`") for x in str(f.get("Constituents") or "").split(",") if x.strip()]
        tgts = list(dict.fromkeys(t for cid in f_cids for t in const_tokens.get(cid, [])))[:12]
        entry = S.norm_rel_path(str(f.get("Entry code") or "").strip("` "))
        if entry in code_files:
            tgts = list(dict.fromkeys([Path(entry).stem.lower()] + tgts))[:12]
        if not tgts:
            continue
        tgt_str = " ".join(tgts)
        for req_m in re.finditer(r"\b(?:FR|NFR)-\d+\b", str(f.get("PRD Reqs") or ""), re.I):
            for cid in f_cids:
                if cid not in req_to_cids[req_m.group(0).upper()]:
                    req_to_cids[req_m.group(0).upper()].append(cid)
        for term in tokenize_terms(S.redact_secrets(str(f.get("Name") or ""))):
            if len(term) >= 3 and term not in FTS_STOPWORDS and (term, tgt_str) not in seen_gl:
                seen_gl.add((term, tgt_str))
                glossary_rows.append((term, tgt_str, f"feat:{f.get('Feature', '')}"))
    prd_p = root_dir / "PRD.md"
    if prd_p.is_file() and not prd_p.is_symlink():
        try:
            prd_lines = prd_p.read_text(encoding="utf-8", errors="replace").splitlines()
        except OSError:
            prd_lines = []
        for ln in prd_lines[:300]:
            ln_safe = S.redact_secrets(ln)
            req_ids = [m.group(0).upper() for m in re.finditer(r"\b(?:FR|NFR)-\d+\b", ln_safe, re.I)]
            cids_in = [m.group(1) for m in re.finditer(r"\b(S\d+\.C\d+(?:\.M\d+)?)\b", ln_safe)]
            for rq in req_ids:
                cids_in.extend(req_to_cids.get(rq, []))
            if not cids_in:
                continue
            tgts = list(dict.fromkeys(t for cid in cids_in for t in const_tokens.get(cid, [])))[:12]
            if not tgts:
                continue
            tgt_str = " ".join(tgts)
            for term in tokenize_terms(ln_safe):
                if len(term) >= 4 and term not in FTS_STOPWORDS and not re.fullmatch(r"(?:fr|nfr)-\d+", term):
                    if (term, tgt_str) not in seen_gl:
                        seen_gl.add((term, tgt_str))
                        glossary_rows.append((term, tgt_str, "PRD.md"))
    if glossary_rows:
        conn.executemany("INSERT INTO glossary(term, target_tokens, source) VALUES(?, ?, ?)", glossary_rows[:2000])
    return topo_hash.hexdigest()

def sync_repo_db(
    db_path: Path,
    *,
    code_files: dict[str, dict],
    code_edges: list[dict],
    corpus_candidates: dict[str, tuple[int, int, str, int]],
    skipped_files: dict[str, str],
    decoded_cache: dict[str, str],
    leaves: dict[str, dict],
    pm_edges: list[dict],
    feats: list[dict],
    root_dir: Path,
    force: bool = False,
) -> dict:
    """Incrementally sync files, declarations, FTS5 chunks, and unified cross-artifact graph into SQLite WAL DB."""
    conn = open_db(db_path, create=True)
    try:
        fts_on = has_fts5(conn)
        existing = {
            r["path"]: (r["mtime_ns"], r["size"], r["kind"], r["tracked"], r["skipped_reason"])
            for r in conn.execute("SELECT path, mtime_ns, size, kind, tracked, skipped_reason FROM files").fetchall()
        }
        desired_paths = set(corpus_candidates.keys()) | set(skipped_files.keys())
        removed = sorted(set(existing.keys()) - desired_paths)
        dirty_paths: list[str] = []

        for p, (mns, sz, kind, tracked) in sorted(corpus_candidates.items()):
            old = existing.get(p)
            expected = (mns, sz, "skipped", tracked, "secret_path") if S.is_secret_review_path(p) else (mns, sz, kind, tracked, "")
            if force or old != expected:
                dirty_paths.append(p)
        for p, reason in sorted(skipped_files.items()):
            old = existing.get(p)
            if force or old is None or old[4] != reason:
                dirty_paths.append(p)
        dirty_paths = list(dict.fromkeys(dirty_paths))

        now_utc = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        with conn:
            to_delete = list(removed)
            if existing and dirty_paths:
                to_delete.extend(p for p in dirty_paths if p in existing)
            if to_delete:
                _delete_files_rows(conn, to_delete, fts_on)

            next_cid = _next_chunk_id(conn)
            files_rows: list[tuple] = []
            symbols_rows: list[tuple] = []
            chunks_rows: list[tuple] = []
            fts_rows: list[tuple] = []
            batch_file_limit = 1000

            for p in dirty_paths:
                if p in skipped_files:
                    files_rows.append((p, "skipped", "", "", 0, 0, "", 1, 0, skipped_files[p]))
                    if len(files_rows) >= batch_file_limit:
                        _flush_ingestion_batch(conn, fts_on, files_rows, symbols_rows, chunks_rows, fts_rows)
                    continue
                mns, sz, kind, tracked = corpus_candidates[p]
                if S.is_secret_review_path(p):
                    files_rows.append((p, "skipped", "", "", mns, sz, "", tracked, 0, "secret_path"))
                    if len(files_rows) >= batch_file_limit:
                        _flush_ingestion_batch(conn, fts_on, files_rows, symbols_rows, chunks_rows, fts_rows)
                    continue
                txt = decoded_cache.get(p)
                if txt is None:
                    try:
                        raw_b = (root_dir / p).read_bytes()
                        txt = raw_b.decode("utf-8", errors="replace")
                        sha = hashlib.sha256(raw_b).hexdigest()
                    except OSError:
                        continue
                else:
                    sha = code_files.get(p, {}).get("sha256") or hashlib.sha256(txt.encode("utf-8", errors="replace")).hexdigest()
                cinfo = code_files.get(p) or {}
                lang = str(cinfo.get("lang") or Path(p).suffix.lstrip(".").lower())
                cid_leaf = S.file_to_leaf(p, leaves) if leaves else ""
                loc = int(cinfo.get("loc") or len(txt.splitlines()))
                files_rows.append((p, kind, lang, cid_leaf, mns, sz, sha, tracked, loc, ""))
                syms = cinfo.get("symbols") or []
                for s in syms:
                    nm = str(s.get("name") or "")
                    short_nm = nm.split(".")[-1]
                    symbols_rows.append((
                        p,
                        short_nm,
                        nm,
                        str(s.get("kind") or "sym"),
                        int(s.get("line", 1)),
                        int(s.get("end_line") or s.get("line", 1)),
                        S.redact_secrets(str(s.get("signature") or ""))[:200],
                        S.redact_secrets(str(s.get("doc") or ""))[:200],
                        0 if short_nm.startswith("_") else 1,
                        json.dumps(s.get("callees") or [], separators=(",", ":")),
                        json.dumps(s.get("bases") or [], separators=(",", ":")),
                    ))
                for ch in chunk_text_for_db(p, kind, txt, symbols=syms if kind == "code" else None):
                    f_p, c_kind, red_title, red_sym, sl, el, red_body, sym_split, norm_file = _prepare_chunk_fields(
                        file=p,
                        kind=kind,
                        title=ch["title"],
                        symbol=ch["symbol"],
                        start_line=ch["start_line"],
                        end_line=ch["end_line"],
                        raw_text=ch["text"],
                    )
                    chunk_id = next_cid
                    next_cid += 1
                    chunks_rows.append((chunk_id, f_p, c_kind, red_title, red_sym, sl, el, red_body, sym_split))
                    if fts_on:
                        fts_rows.append((chunk_id, red_sym, sym_split, red_title, norm_file, red_body))
                if len(files_rows) >= batch_file_limit:
                    _flush_ingestion_batch(conn, fts_on, files_rows, symbols_rows, chunks_rows, fts_rows)

            _flush_ingestion_batch(conn, fts_on, files_rows, symbols_rows, chunks_rows, fts_rows)

            if removed or dirty_paths or force or conn.execute("SELECT COUNT(*) FROM nodes").fetchone()[0] == 0:
                topo_h = _extract_cross_artifact_graph(conn, code_files, code_edges, leaves, pm_edges, feats, root_dir)
                old_topo = conn.execute("SELECT v FROM meta WHERE k = 'topology_hash'").fetchone()
                if force or not old_topo or old_topo["v"] != topo_h or conn.execute("SELECT COUNT(*) FROM communities").fetchone()[0] == 0:
                    compute_louvain_communities(conn, topo_h)
                active_paths = [
                    p for p in corpus_candidates if p not in skipped_files and not S.is_secret_review_path(p)
                ]
                sync_dirs = _collect_sync_dir_mtimes(root_dir, db_path, active_paths)
                conn.executemany(
                    "INSERT OR REPLACE INTO meta(k, v) VALUES(?, ?)",
                    [
                        ("built_at_utc", now_utc),
                        ("fts5", "1" if fts_on else "0"),
                        ("sync_dir_mtimes", json.dumps(sync_dirs, separators=(",", ":"))),
                    ],
                )

        stats = {
            "db_path": db_path.as_posix(),
            "fts5": fts_on,
            "updated_files": len(dirty_paths),
            "removed_files": len(removed),
            "total_chunks": conn.execute("SELECT COUNT(*) FROM chunks").fetchone()[0],
            "total_nodes": conn.execute("SELECT COUNT(*) FROM nodes").fetchone()[0],
            "total_edges": conn.execute("SELECT COUNT(*) FROM edges").fetchone()[0],
            "skipped_files": conn.execute("SELECT COUNT(*) FROM files WHERE skipped_reason != ''").fetchone()[0],
        }
        return stats
    finally:
        conn.close()

# ---------------------------------------------------------------------------
# Wave 2 Core: Deterministic Pure-Python Louvain Community Detection
# ---------------------------------------------------------------------------
def _louvain_partition(n: int, adj: list[list[tuple[int, float]]]) -> list[int]:
    """Deterministic integer-indexed Louvain modularity optimization (zero external deps)."""
    if n <= 0:
        return []
    m2 = 0.0
    sigma_tot = [0.0] * n
    active: list[tuple[int, float, list[tuple[int, float]]]] = []
    append_active = active.append
    for u, nbrs in enumerate(adj):
        if not nbrs:
            continue
        ku = 0.0
        has_self = False
        for v, w in nbrs:
            ku += w
            m2 += w
            if v == u:
                has_self = True
        sigma_tot[u] = ku
        if ku > 0.0:
            if has_self:
                nbrs = [(v, w) for v, w in nbrs if v != u]
                if not nbrs:
                    continue
            append_active((u, ku, nbrs))
    if m2 <= 0.0:
        return list(range(n))

    comm = list(range(n))
    w_to_comm: dict[int, float] = {}
    w_clear = w_to_comm.clear
    w_get = w_to_comm.get
    w_popitem = w_to_comm.popitem
    sorted_fn = sorted
    eps = 1e-12

    # Phase 1: greedy local moves (canonical node order 0..n-1 -> 100% deterministic)
    for _ in range(20):
        moved = False
        for u, ku, nbrs in active:
            cu = comm[u]
            if len(nbrs) == 1:
                v0, w0 = nbrs[0]
                cv = comm[v0]
                if cv == cu:
                    continue
                sigma_cu = sigma_tot[cu] - ku
                best_gain = -(sigma_cu * ku) / m2
                gain = w0 - (sigma_tot[cv] * ku) / m2
                if gain > best_gain + eps:
                    sigma_tot[cu] = sigma_cu
                    comm[u] = cv
                    sigma_tot[cv] += ku
                    moved = True
                continue

            k_in_cur = 0.0
            has_ext = False
            for v, w in nbrs:
                cv = comm[v]
                if cv == cu:
                    k_in_cur += w
                else:
                    if not has_ext:
                        if w_to_comm:
                            w_clear()
                        has_ext = True
                    w_to_comm[cv] = w_get(cv, 0.0) + w

            if not has_ext:
                continue

            sigma_cu = sigma_tot[cu] - ku
            best_c = cu
            best_gain = k_in_cur - (sigma_cu * ku) / m2
            best_thresh = best_gain + eps

            n_ext = len(w_to_comm)
            if n_ext == 1:
                c0, w0 = w_popitem()
                if w0 - (sigma_tot[c0] * ku) / m2 > best_thresh:
                    best_c = c0
            elif n_ext == 2:
                c1, w1 = w_popitem()
                c0, w0 = w_popitem()
                if c0 > c1:
                    c0, w0, c1, w1 = c1, w1, c0, w0
                gain = w0 - (sigma_tot[c0] * ku) / m2
                if gain > best_thresh:
                    best_gain = gain
                    best_thresh = gain + eps
                    best_c = c0
                if w1 - (sigma_tot[c1] * ku) / m2 > best_thresh:
                    best_c = c1
            else:
                for c_cand in sorted_fn(w_to_comm):
                    gain = w_to_comm[c_cand] - (sigma_tot[c_cand] * ku) / m2
                    if gain > best_thresh:
                        best_gain = gain
                        best_thresh = gain + eps
                        best_c = c_cand

            if best_c != cu:
                sigma_tot[cu] = sigma_cu
                comm[u] = best_c
                sigma_tot[best_c] += ku
                moved = True
        if not moved:
            break

    # Renumber communities deterministically by smallest member index
    remap = [-1] * n
    out = [0] * n
    nxt = 0
    for u, c in enumerate(comm):
        rc = remap[c]
        if rc < 0:
            remap[c] = nxt
            rc = nxt
            nxt += 1
        out[u] = rc
    return out

def _split_community_once(members: list[int], adj: list[list[tuple[int, float]]]) -> list[list[int]]:
    idx_map = {u: i for i, u in enumerate(members)}
    sub_adj: list[list[tuple[int, float]]] = [[] for _ in members]
    for u in members:
        iu = idx_map[u]
        for v, w in adj[u]:
            iv = idx_map.get(v)
            if iv is not None and iv != iu:
                sub_adj[iu].append((iv, w))
    sub_part = _louvain_partition(len(members), sub_adj)
    groups: dict[int, list[int]] = defaultdict(list)
    for i, c in enumerate(sub_part):
        groups[c].append(members[i])
    res = [sorted(g) for _, g in sorted(groups.items())]
    return res if len(res) > 1 else [members]

def compute_louvain_communities(conn: sqlite3.Connection, topology_hash: str) -> list[dict]:
    """Deterministic Louvain clustering over code files with hub exclusion, oversized/low-cohesion splitting, and hub naming."""
    rows = conn.execute("SELECT id, path FROM nodes WHERE node_type = 'code' ORDER BY id").fetchall()
    node_ids = [r["id"] for r in rows]
    n = len(node_ids)
    conn.execute("DELETE FROM communities")
    if n == 0:
        conn.execute("INSERT OR REPLACE INTO meta(k, v) VALUES('topology_hash', ?)", (topology_hash,))
        return []
    id_to_i = {nid: i for i, nid in enumerate(node_ids)}
    w_pair: dict[tuple[int, int], float] = defaultdict(float)
    for e in conn.execute("SELECT src, dst, rel, confidence, weight FROM edges WHERE rel IN ('imports', 'calls')").fetchall():
        iu, iv = id_to_i.get(e["src"]), id_to_i.get(e["dst"])
        if iu is None or iv is None or iu == iv:
            continue
        a, b = (iu, iv) if iu < iv else (iv, iu)
        mult = 1.0 if e["confidence"] in ("EXACT", "EXTRACTED") else (0.5 if e["confidence"] in ("HEURISTIC", "INFERRED") else 0.25)
        w_pair[(a, b)] += float(e["weight"] or 1.0) * mult

    full_adj: list[list[tuple[int, float]]] = [[] for _ in range(n)]
    for (a, b), w in sorted(w_pair.items()):
        full_adj[a].append((b, w))
        full_adj[b].append((a, w))

    # Exclude p95 utility hubs before partitioning when graph is non-trivial, then reattach by majority vote
    degs = sorted(len(nbrs) for nbrs in full_adj)
    p95 = degs[int(0.95 * (n - 1))] if n >= 10 else 10**9
    hub_cut = max(p95, 12) if n >= 10 else 10**9
    excluded = {i for i in range(n) if len(full_adj[i]) >= hub_cut}
    kept = [i for i in range(n) if i not in excluded]
    kept_map = {u: idx for idx, u in enumerate(kept)}
    part_adj: list[list[tuple[int, float]]] = [[] for _ in kept]
    for u in kept:
        iu = kept_map[u]
        for v, w in full_adj[u]:
            iv = kept_map.get(v)
            if iv is not None:
                part_adj[iu].append((iv, w))

    raw_part = _louvain_partition(len(kept), part_adj)
    node_comm: dict[int, int] = {kept[i]: c for i, c in enumerate(raw_part)}
    next_c = (max(node_comm.values()) + 1) if node_comm else 0
    for h in sorted(excluded):
        votes: Counter[int] = Counter()
        for nbr, w in full_adj[h]:
            if nbr in node_comm:
                votes[node_comm[nbr]] += int(round(w * 100))
        if votes:
            node_comm[h] = sorted(votes.items(), key=lambda kv: (-kv[1], kv[0]))[0][0]
        else:
            node_comm[h] = next_c
            next_c += 1

    groups_d: dict[int, list[int]] = defaultdict(list)
    for u, c in sorted(node_comm.items()):
        groups_d[c].append(u)
    groups: list[list[int]] = [sorted(g) for _, g in sorted(groups_d.items())]

    # Oversized (>25% & >=10) and low-cohesion (<0.05 & >=12) splitting pass
    refined: list[list[int]] = []
    for g in groups:
        m_cnt = len(g)
        gset_chk = set(g)
        intra = sum(1 for u in g for v, _ in full_adj[u] if v in gset_chk and u < v)
        cohesion = (2.0 * intra / (m_cnt * (m_cnt - 1))) if m_cnt > 1 else 1.0
        if (m_cnt >= 10 and m_cnt > 0.25 * n) or (m_cnt >= 12 and cohesion < 0.05):
            refined.extend(_split_community_once(g, full_adj))
        else:
            refined.append(g)

    refined.sort(key=lambda g: (-len(g), node_ids[g[0]]))
    out_comms: list[dict] = []
    comm_rows: list[tuple] = []
    node_comm_updates: list[tuple[int, str]] = []
    for cid, g in enumerate(refined):
        gset = set(g)
        m_cnt = len(g)
        intra = sum(1 for u in g for v, _ in full_adj[u] if v in gset and u < v)
        cohesion = round((2.0 * intra / (m_cnt * (m_cnt - 1))) if m_cnt > 1 else 1.0, 3)
        hub_u = max(g, key=lambda u: (sum(1 for v, _ in full_adj[u] if v in gset), len(full_adj[u]), -u))
        hub_path = node_ids[hub_u].removeprefix("file:")
        dirs = Counter(Path(node_ids[u].removeprefix("file:")).parent.as_posix() for u in g)
        top_dir = dirs.most_common(1)[0][0] if dirs else "."
        label = Path(hub_path).stem if top_dir in (".", "") else f"{top_dir}/{Path(hub_path).stem}"
        member_paths = [node_ids[u].removeprefix("file:") for u in g]
        comm_rows.append((cid, label, m_cnt, cohesion, hub_path, json.dumps(member_paths, separators=(",", ":"))))
        for u in g:
            node_comm_updates.append((cid, node_ids[u]))
        out_comms.append({
            "id": cid, "label": label, "node_count": m_cnt, "cohesion": cohesion,
            "hub_node": hub_path, "members": member_paths,
        })
    if comm_rows:
        conn.executemany(
            "INSERT INTO communities(community_id, label, node_count, cohesion, hub_node, members_json) VALUES(?, ?, ?, ?, ?, ?)",
            comm_rows,
        )
    if node_comm_updates:
        conn.executemany("UPDATE nodes SET community_id = ? WHERE id = ?", node_comm_updates)
    conn.execute("INSERT OR REPLACE INTO meta(k, v) VALUES('topology_hash', ?)", (topology_hash,))
    return out_comms

# ---------------------------------------------------------------------------
# Wave 2 Core: Multi-Axis Hubs, Tarjan Articulation/Bridges, Surprises, Path, Explain
# ---------------------------------------------------------------------------
def _tarjan_articulation_and_bridges(
    code_node_paths: dict[str, str],
    undir: dict[str, set[str]],
) -> tuple[set[str], list[tuple[str, str]]]:
    """Iterative O(V+E) Tarjan articulation points (node IDs) & bridge edges (sorted path pairs)."""
    disc: dict[str, int] = {}
    low: dict[str, int] = {}
    parent: dict[str, str | None] = {}
    art_pts: set[str] = set()
    bridges: list[tuple[str, str]] = []
    timer = 0

    for root_u in sorted(code_node_paths):
        if root_u in disc:
            continue
        disc[root_u] = low[root_u] = timer
        timer += 1
        parent[root_u] = None
        root_children = 0
        stack: list[tuple[str, list[str], int]] = [(root_u, sorted(undir.get(root_u, ())), 0)]
        while stack:
            u, nbrs, idx = stack[-1]
            if idx < len(nbrs):
                stack[-1] = (u, nbrs, idx + 1)
                v = nbrs[idx]
                if v not in disc:
                    parent[v] = u
                    if u == root_u:
                        root_children += 1
                    disc[v] = low[v] = timer
                    timer += 1
                    stack.append((v, sorted(undir.get(v, ())), 0))
                elif v != parent.get(u):
                    if disc[v] < low[u]:
                        low[u] = disc[v]
            else:
                stack.pop()
                p_u = parent.get(u)
                if p_u is not None:
                    if low[u] < low[p_u]:
                        low[p_u] = low[u]
                    if p_u != root_u and low[u] >= disc[p_u]:
                        art_pts.add(p_u)
                    if low[u] > disc[p_u]:
                        a, b = sorted((code_node_paths[p_u], code_node_paths[u]))
                        bridges.append((a, b))
        if root_children > 1:
            art_pts.add(root_u)
    return art_pts, bridges


def analyze_graph_structure(conn: sqlite3.Connection) -> dict:
    """Multi-axis structural analysis: fan-in hubs, fan-out orchestrators, O(V+E) Tarjan articulation points
    & bridges, surprising cross-community/layer edges, and orphan files."""
    code_nodes = {
        r["id"]: {"path": r["path"], "community": r["community_id"], "meta": json.loads(r["meta_json"] or "{}")}
        for r in conn.execute("SELECT id, path, community_id, meta_json FROM nodes WHERE node_type = 'code'").fetchall()
    }
    in_deg: dict[str, set[str]] = defaultdict(set)
    out_deg: dict[str, set[str]] = defaultdict(set)
    undir: dict[str, set[str]] = defaultdict(set)
    directed_edges: list[tuple[str, str, str, str]] = []

    for e in conn.execute("SELECT src, dst, rel, confidence FROM edges WHERE rel = 'imports'").fetchall():
        u, v = e["src"], e["dst"]
        if u in code_nodes and v in code_nodes and u != v:
            in_deg[v].add(u)
            out_deg[u].add(v)
            undir[u].add(v)
            undir[v].add(u)
            directed_edges.append((u, v, e["rel"], e["confidence"]))

    fan_in = sorted(((code_nodes[u]["path"], len(s)) for u, s in in_deg.items()), key=lambda x: (-x[1], x[0]))
    fan_out = sorted(((code_nodes[u]["path"], len(s)) for u, s in out_deg.items()), key=lambda x: (-x[1], x[0]))
    orphans = sorted(code_nodes[u]["path"] for u in code_nodes if not in_deg.get(u) and not out_deg.get(u))

    # Iterative O(V+E) Tarjan articulation points & bridges
    code_node_paths = {nid: info["path"] for nid, info in code_nodes.items()}
    art_pts, bridges = _tarjan_articulation_and_bridges(code_node_paths, undir)

    # Surprising edges: cross-community or cross-constituent with low Jaccard neighborhood overlap
    surprises: list[dict] = []
    seen_s: set[tuple[str, str]] = set()
    for u, v, rel, conf in directed_edges:
        if (u, v) in seen_s:
            continue
        seen_s.add((u, v))
        cu, cv = code_nodes[u]["community"], code_nodes[v]["community"]
        ku, kv = code_nodes[u]["meta"].get("constituent", ""), code_nodes[v]["meta"].get("constituent", "")
        nu, nv = undir.get(u, set()) - {v}, undir.get(v, set()) - {u}
        union = len(nu | nv)
        jaccard = (len(nu & nv) / union) if union else 0.0
        score = 0.0
        reasons: list[str] = []
        if cu >= 0 and cv >= 0 and cu != cv:
            score += 2.0
            reasons.append(f"cross-community(C{cu}->C{cv})")
        if ku and kv and ku != kv:
            score += 1.5
            reasons.append(f"cross-constituent({ku}->{kv})")
        if jaccard <= 0.1 and union >= 2:
            score += 1.0
            reasons.append(f"low-overlap({jaccard:.2f})")
        if Path(code_nodes[u]["path"]).parts[:1] != Path(code_nodes[v]["path"]).parts[:1]:
            score += 0.5
            reasons.append("cross-top-dir")
        if score >= 2.0:
            surprises.append({
                "source": code_nodes[u]["path"], "target": code_nodes[v]["path"],
                "score": round(score, 2), "reasons": reasons, "confidence": conf,
            })
    surprises.sort(key=lambda x: (-x["score"], x["source"], x["target"]))

    comms = [
        {
            "id": r["community_id"], "label": r["label"], "node_count": r["node_count"],
            "cohesion": r["cohesion"], "hub_node": r["hub_node"], "members": json.loads(r["members_json"] or "[]"),
        }
        for r in conn.execute("SELECT * FROM communities ORDER BY community_id").fetchall()
    ]
    return {
        "fan_in": [{"file": f, "indeg": d} for f, d in fan_in],
        "fan_out": [{"file": f, "outdeg": d} for f, d in fan_out],
        "articulation_points": sorted(code_nodes[u]["path"] for u in art_pts),
        "bridges": [{"a": a, "b": b} for a, b in sorted(set(bridges))],
        "surprising_edges": surprises[:20],
        "orphans": orphans,
        "communities": comms,
    }

def _resolve_node(conn: sqlite3.Connection, target: str) -> tuple[list[dict], str]:
    """Resolve a user target (file, symbol, file::Sym, constituent, task, ADR, community) to matching nodes."""
    t = target.strip()
    if not t:
        return [], "empty"
    if t.startswith(("file:", "const:", "feat:", "task:", "adr:", "doc:")):
        r = conn.execute("SELECT * FROM nodes WHERE id = ?", (t,)).fetchone()
        return ([dict(r)] if r else []), "exact"
    if re.fullmatch(r"S\d+(?:\.C\d+(?:\.M\d+)?)?", t):
        r = conn.execute("SELECT * FROM nodes WHERE id = ?", (f"const:{t}",)).fetchone()
        return ([dict(r)] if r else []), "constituent"
    if re.fullmatch(r"T-\d+", t, re.I):
        r = conn.execute("SELECT * FROM nodes WHERE id = ?", (f"task:{t.upper()}",)).fetchone()
        return ([dict(r)] if r else []), "task"
    if re.fullmatch(r"D-\d+", t, re.I):
        r = conn.execute("SELECT * FROM nodes WHERE id = ?", (f"adr:{t.upper()}",)).fetchone()
        return ([dict(r)] if r else []), "adr"
    if "::" in t:
        tf, ts = t.split("::", 1)
        tf_n = S.norm_rel_path(tf)
        rows = conn.execute(
            "SELECT DISTINCT file FROM symbols WHERE (file = ? OR file LIKE ? ESCAPE '\\') AND (qualname = ? OR name = ?)",
            (tf_n, f"%/{_escape_like(tf_n)}", ts, ts),
        ).fetchall()
        out = [dict(r) for row in rows for r in conn.execute("SELECT * FROM nodes WHERE id = ?", (f"file:{row['file']}",)).fetchall()]
        return out, "symbol"
    tn = S.norm_rel_path(t)
    r = conn.execute("SELECT * FROM nodes WHERE id = ? OR id = ?", (f"file:{tn}", f"doc:{tn}")).fetchone()
    if r:
        return [dict(r)], "file"
    # Suffix file match
    suffix_rows = conn.execute(
        "SELECT * FROM nodes WHERE path = ? OR path LIKE ? ESCAPE '\\' ORDER BY id",
        (tn, f"%/{_escape_like(tn)}"),
    ).fetchall()
    if suffix_rows:
        return [dict(x) for x in suffix_rows], "file"
    # Symbol match
    sym_rows = conn.execute(
        "SELECT DISTINCT file FROM symbols WHERE qualname = ? OR name = ? ORDER BY file",
        (t, t),
    ).fetchall()
    if sym_rows:
        out = [dict(r) for row in sym_rows for r in conn.execute("SELECT * FROM nodes WHERE id = ?", (f"file:{row['file']}",)).fetchall()]
        return out, "symbol"
    return [], "none"

def find_shortest_path(conn: sqlite3.Connection, src_q: str, dst_q: str) -> tuple[int, dict]:
    """Hub-penalized Dijkstra shortest path reporting weakest-hop confidence & fail-closed exit codes (0/3/4)."""
    src_m, _ = _resolve_node(conn, src_q)
    dst_m, _ = _resolve_node(conn, dst_q)
    if not src_m:
        return 4, {"error": f"NOT FOUND: source '{src_q}' not found in graph."}
    if len(src_m) > 1:
        return 3, {"error": f"AMBIGUOUS: source '{src_q}' matched {len(src_m)} nodes", "candidates": [m["id"] for m in src_m[:10]]}
    if not dst_m:
        return 4, {"error": f"NOT FOUND: target '{dst_q}' not found in graph."}
    if len(dst_m) > 1:
        return 3, {"error": f"AMBIGUOUS: target '{dst_q}' matched {len(dst_m)} nodes", "candidates": [m["id"] for m in dst_m[:10]]}

    src_id, dst_id = src_m[0]["id"], dst_m[0]["id"]
    if src_id == dst_id:
        return 0, {"source": src_id, "target": dst_id, "hops": [], "hop_count": 0, "weakest_confidence": "EXACT", "cost": 0.0}

    # Fetch edges as lightweight raw tuples, deduplicating parallel (u, v) edges to lowest deterministic step cost
    # and computing hub degree from distinct neighbors (prevents parallel call lines from inflating hub penalties).
    best_edge: dict[tuple[str, str], tuple[float, str, str, str, int]] = {}
    nbr_sets: dict[str, set[str]] = defaultdict(set)
    prev_rf = conn.row_factory
    try:
        conn.row_factory = None
        edge_rows = conn.execute("SELECT src, dst, rel, confidence, source_file, line FROM edges").fetchall()
    finally:
        conn.row_factory = prev_rf

    for u, v, rel, conf, sf, ln in edge_rows:
        if u == v:
            continue
        nbr_sets[u].add(v)
        nbr_sets[v].add(u)
        conf_pen = 0.6 if conf in ("HEURISTIC", "INFERRED") else (1.5 if conf == "AMBIGUOUS" else 0.0)
        ln_i = int(ln)
        fwd_cand = (1.0 + conf_pen, rel, conf, sf, ln_i)
        cur_f = best_edge.get((u, v))
        if cur_f is None or fwd_cand < cur_f:
            best_edge[(u, v)] = fwd_cand
        rev_cand = (1.35 + conf_pen, f"rev:{rel}", conf, sf, ln_i)
        cur_r = best_edge.get((v, u))
        if cur_r is None or rev_cand < cur_r:
            best_edge[(v, u)] = rev_cand

    deg_vals = sorted(len(s) for s in nbr_sets.values())
    p99 = deg_vals[int(0.99 * (len(deg_vals) - 1))] if deg_vals else 50
    hub_thresh = max(p99, 20)
    hub_pen = {
        nid: (3.0 + math.log2(1 + len(ns) - hub_thresh))
        for nid, ns in nbr_sets.items()
        if len(ns) >= hub_thresh
    }

    adj: dict[str, list[tuple[str, float, str, str, str, int]]] = defaultdict(list)
    for (u, v), (base_cost, rel, conf, sf, ln_i) in best_edge.items():
        adj[u].append((v, base_cost, rel, conf, sf, ln_i))

    inf = float("inf")
    dist: dict[str, float] = {src_id: 0.0}
    prev: dict[str, tuple[str, str, str, str, int]] = {}
    pq: list[tuple[float, str]] = [(0.0, src_id)]
    heappop = heapq.heappop
    heappush = heapq.heappush
    while pq:
        d, u = heappop(pq)
        if d > dist.get(u, inf):
            continue
        if u == dst_id:
            break
        for v, base_cost, rel, conf, sf, ln_i in adj.get(u, ()):
            nd = d + base_cost + (0.0 if v == dst_id else hub_pen.get(v, 0.0))
            if nd < dist.get(v, inf):
                dist[v] = nd
                prev[v] = (u, rel, conf, sf, ln_i)
                heappush(pq, (nd, v))

    if dst_id not in prev:
        return 4, {"error": f"NOT FOUND: no path between '{src_id}' and '{dst_id}'."}

    hops: list[dict] = []
    cur = dst_id
    while cur != src_id:
        u, rel, conf, sf, ln = prev[cur]
        hops.append({"from": u, "rel": rel, "to": cur, "confidence": conf, "source_file": sf, "line": ln})
        cur = u
    hops.reverse()
    weakest = min((h["confidence"] for h in hops), key=lambda c: CONF_RANK.get(c, 1))
    return 0, {"source": src_id, "target": dst_id, "hops": hops, "hop_count": len(hops), "weakest_confidence": weakest, "cost": round(dist[dst_id], 2)}

def query_cross_artifact_context(conn: sqlite3.Connection, files: list[str], constituents: list[str] | None = None) -> dict:
    """Return tests, governing ADRs, active tasks, open findings, and lessons linked to files/constituents."""
    node_keys = list(dict.fromkeys([f"file:{f}" for f in files] + [f"const:{c}" for c in (constituents or [])]))
    if not node_keys:
        return {"tests": [], "adrs": [], "tasks": [], "findings": [], "lessons": []}
    rows = []
    # Batch IN clauses at <= 400 keys (<= 800 SQL bind params) to stay safely under SQLite SQLITE_MAX_VARIABLE_NUMBER=999
    for i in range(0, len(node_keys), 400):
        batch = node_keys[i : i + 400]
        placeholders = ",".join("?" for _ in batch)
        q = f"""
            SELECT e.src, e.dst, e.rel, e.source_file, e.line, e.evidence_quote,
                   ns.node_type AS s_type, ns.label AS s_label, ns.status AS s_status, ns.path AS s_path,
                   nd.node_type AS d_type, nd.label AS d_label, nd.status AS d_status, nd.path AS d_path
            FROM edges e
            LEFT JOIN nodes ns ON ns.id = e.src
            LEFT JOIN nodes nd ON nd.id = e.dst
            WHERE e.src IN ({placeholders}) OR e.dst IN ({placeholders})
        """
        rows.extend(conn.execute(q, batch + batch).fetchall())
    tests, adrs, tasks, findings, lessons = {}, {}, {}, {}, {}
    key_set = set(node_keys)
    for r in rows:
        if r["rel"] == "tests" and r["src"]:
            tests[r["src"]] = {
                "id": r["src"].split(":", 1)[-1],
                "label": r["s_label"] or r["src"],
                "status": r["s_status"] or "",
                "path": r["s_path"] or r["src"].split(":", 1)[-1],
                "rel": "tests",
                "evidence": r["evidence_quote"],
            }
            continue
        other_id, o_type, o_label, o_status, o_path = (
            (r["src"], r["s_type"], r["s_label"], r["s_status"], r["s_path"])
            if r["dst"] in key_set
            else (r["dst"], r["d_type"], r["d_label"], r["d_status"], r["d_path"])
        )
        if not other_id or other_id in key_set:
            continue
        item = {"id": other_id.split(":", 1)[-1], "label": o_label or other_id, "status": o_status or "", "path": o_path or "", "rel": r["rel"], "evidence": r["evidence_quote"]}
        if o_type == "test" or r["rel"] == "tests":
            tests[other_id] = item
        elif o_type == "adr":
            adrs[other_id] = item
        elif o_type == "task":
            tasks[other_id] = item
        elif o_type == "finding":
            findings[other_id] = item
        elif o_type == "lesson":
            lessons[other_id] = item
    return {
        "tests": sorted(tests.values(), key=lambda x: x["id"]),
        "adrs": sorted(adrs.values(), key=lambda x: x["id"]),
        "tasks": sorted(tasks.values(), key=lambda x: x["id"]),
        "findings": sorted(findings.values(), key=lambda x: x["id"]),
        "lessons": sorted(lessons.values(), key=lambda x: x["id"]),
    }

_INC_TABLE_ROW_RE = re.compile(r"^\s*\|\s*([^|]+?)\s*\|\s*([^|]+?)\s*\|\s*$")
_INC_BOLD_KV_RE = re.compile(r"^\s*(?:[-*]\s+)?\*\*([A-Za-z0-9 _/-]{1,40}):?\*\*:?\s*(.+?)\s*$")
_INC_ID_TOKEN_RE = re.compile(r"\bINC-[A-Za-z0-9._-]{1,64}\b")
_INC_CONST_RE = re.compile(r"\bS\d+(?:\.C\d+(?:\.M\d+)?)?\b")
_INC_TASK_RE = re.compile(r"\bT-0*[1-9]\d*\b")
_INC_BACKTICK_PATH_RE = re.compile(r"`([A-Za-z0-9._-]+(?:/[A-Za-z0-9._-]+)+)(?::\d+)?`")
_INC_CLOSED_STATUSES = frozenset({"closed", "resolved", "done", "archived", "wontfix"})


def _strip_leading_dot_slash(p: str) -> str:
    s = str(p or "").strip().replace("\\", "/")
    while s.startswith("./"):
        s = s[2:]
    return s


def _strip_incident_fm_and_untrusted(raw: str) -> str:
    """Return trusted Markdown body after optional YAML frontmatter and before <untrusted_source>."""
    lines = raw.splitlines()
    start_idx = 0
    if lines and lines[0].strip() == "---":
        for idx in range(1, min(len(lines), 120)):
            s = lines[idx].strip()
            if s == "---":
                start_idx = idx + 1
                break
            if s and not s.startswith("#") and ":" not in s and not s.startswith("- "):
                break
    body = "\n".join(lines[start_idx:])
    low = body.lower()
    cut = len(body)
    for marker in ("<untrusted_source", "\n## untrusted evidence"):
        pos = low.find(marker)
        if pos != -1 and pos < cut:
            cut = pos
    if low.startswith("## untrusted evidence"):
        cut = 0
    return body[:cut]


def load_incident_dossiers(
    root_dir: Path | str | None = None,
    *,
    only_open: bool = False,
    include_trusted_text: bool = False,
) -> list[dict]:
    """Safely parse verify/incidents/INC-*.md dossiers (skipping symlinks, redacting all text)."""
    base = Path(root_dir) if root_dir is not None else Path.cwd()
    verify_dir = base / "verify"
    inc_dir = verify_dir / "incidents"
    if not inc_dir.is_dir() or verify_dir.is_symlink() or inc_dir.is_symlink():
        return []
    try:
        root_res = base.resolve()
        inc_res = inc_dir.resolve()
    except OSError:
        return []
    if not inc_res.is_relative_to(root_res):
        return []

    out: list[dict] = []
    for p in sorted(inc_dir.glob("INC-*.md")):
        try:
            if p.is_symlink() or not p.is_file():
                continue
            p_res = p.resolve()
            if not p_res.is_relative_to(root_res):
                continue
            st = os.lstat(p)
            if stat.S_ISLNK(st.st_mode) or not stat.S_ISREG(st.st_mode):
                continue
            if st.st_size > 262_144:
                with p_res.open("rb") as fh:
                    raw = fh.read(262_144).decode("utf-8", errors="replace")
            else:
                raw = p_res.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue

        fm = S.parse_fm(raw, require=False)
        trusted_raw = _strip_incident_fm_and_untrusted(raw)
        trusted_red = S.redact_secrets(trusted_raw)

        table: dict[str, str] = {}
        bold_fields: dict[str, str] = {}
        h1_title = ""
        for ln in trusted_red.splitlines():
            ls = ln.strip()
            if not h1_title and ls.startswith("# "):
                h1_title = ls[2:].strip()
            tm = _INC_TABLE_ROW_RE.match(ln)
            if tm:
                rk = re.sub(r"[^a-z0-9]+", "_", tm.group(1).strip().lower()).strip("_")
                rv = tm.group(2).replace("`", "").strip()
                if rk and rk != "field" and not set(rv).issubset({"-", ":", " "}):
                    table.setdefault(rk, rv)
                continue
            bm = _INC_BOLD_KV_RE.match(ln)
            if bm:
                bk = re.sub(r"[^a-z0-9]+", "_", bm.group(1).strip().lower()).strip("_")
                bv = bm.group(2).strip()
                if bk and bv:
                    bold_fields.setdefault(bk, bv)

        def _pick(*vals: object) -> str:
            for v in vals:
                if v is None:
                    continue
                s = S.redact_secrets(str(v)).strip()
                if s:
                    return s
            return ""

        inc_id = _pick(fm.get("id"), fm.get("incident_id"), table.get("incident_id"), bold_fields.get("incident_id"))
        if not inc_id:
            m_id = _INC_ID_TOKEN_RE.search(h1_title)
            inc_id = m_id.group(0) if m_id else p.stem
        inc_id = inc_id[:80]

        severity = _pick(fm.get("severity"), table.get("severity"), bold_fields.get("severity"), "unknown").lower()[:32]
        status = _pick(fm.get("status"), table.get("status"), bold_fields.get("status"), "open").lower()[:32]
        if only_open and status in _INC_CLOSED_STATUSES:
            continue

        culprit = _pick(
            fm.get("culprit_sha"),
            fm.get("blocked_sha"),
            fm.get("sha"),
            table.get("culprit_sha"),
            table.get("blocked_sha"),
            bold_fields.get("culprit_sha"),
            bold_fields.get("blocked_sha"),
        )
        if culprit.lower() in ("none", "n/a", "unknown", "-"):
            culprit = ""
        culprit = culprit[:64]

        blocked = _pick(fm.get("blocked_sha"), table.get("blocked_sha"), bold_fields.get("blocked_sha"), culprit)
        if blocked.lower() in ("none", "n/a", "unknown", "-"):
            blocked = ""
        blocked = blocked[:64]

        summary = _pick(
            fm.get("summary"),
            fm.get("title"),
            bold_fields.get("summary"),
            bold_fields.get("title"),
            table.get("summary"),
            table.get("title"),
            bold_fields.get("reason"),
            h1_title,
            inc_id,
        )
        summary = re.sub(r"\s+", " ", summary).strip()[:200]

        category = _pick(fm.get("category"), table.get("category"), bold_fields.get("category"))[:64]
        service = _pick(fm.get("service"), table.get("service_env"), table.get("service"), bold_fields.get("service"))[:80]
        started_at = _pick(fm.get("started_at"), table.get("started_at"), bold_fields.get("started_at"))[:40]

        consts_set: dict[str, None] = {}
        for c in S.as_list(fm.get("constituents")):
            cs = S.redact_secrets(str(c)).strip()
            if cs and cs.lower() != "none":
                consts_set[cs] = None
        for c in _INC_CONST_RE.findall(f"{table.get('constituents', '')} {trusted_red}"):
            consts_set[c] = None

        tasks_set: dict[str, None] = {}
        for t in S.as_list(fm.get("tasks")) + S.as_list(fm.get("linked_tasks")):
            ts = S.redact_secrets(str(t)).strip().upper()
            if ts and ts != "NONE":
                tasks_set[ts] = None
        for t in _INC_TASK_RE.findall(f"{table.get('linked_tasks', '')} {trusted_red}"):
            tasks_set[t.upper()] = None

        files_set: dict[str, None] = {}
        for f_item in S.as_list(fm.get("files")) + S.as_list(fm.get("matched_files")) + S.as_list(fm.get("culprit_files")):
            fn = _strip_leading_dot_slash(S.redact_secrets(str(f_item)))
            if fn and fn.lower() != "none":
                files_set[fn] = None
        for m_fp in _INC_BACKTICK_PATH_RE.findall(trusted_red):
            fn = _strip_leading_dot_slash(m_fp)
            if fn:
                files_set[fn] = None

        rec: dict = {
            "id": inc_id,
            "severity": severity,
            "status": status,
            "culprit_sha": culprit,
            "blocked_sha": blocked,
            "summary": summary,
            "category": category,
            "service": service,
            "started_at": started_at,
            "path": f"verify/incidents/{p.name}",
            "constituents": list(consts_set.keys())[:20],
            "tasks": list(tasks_set.keys())[:20],
            "files": list(files_set.keys())[:30],
        }
        if include_trusted_text:
            rec["_trusted_text"] = trusted_red
        out.append(rec)
    return out


def find_matching_incidents(
    root_dir: Path | str | None,
    *,
    files: list[str] | None = None,
    constituents: list[str] | None = None,
    tasks: list[str] | None = None,
    limit: int = 6,
) -> list[dict]:
    """Return up to `limit` redacted open incidents referencing any of the given files, constituents, or tasks."""
    dossiers = load_incident_dossiers(root_dir, only_open=True, include_trusted_text=True)
    if not dossiers:
        return []
    norm_files = [_strip_leading_dot_slash(f) for f in (files or []) if str(f or "").strip()]
    norm_consts = [str(c).strip().upper() for c in (constituents or []) if str(c or "").strip()]
    norm_tasks = [str(t).strip().upper() for t in (tasks or []) if str(t or "").strip()]
    if not norm_files and not norm_consts and not norm_tasks:
        return []

    file_pats = [(fp, re.compile(rf"(?<![A-Za-z0-9._/-]){re.escape(fp)}(?![A-Za-z0-9._/-])")) for fp in norm_files]
    const_pats = [(c, re.compile(rf"(?<![A-Za-z0-9._-]){re.escape(c)}(?![A-Za-z0-9._-])", re.I)) for c in norm_consts]
    task_pats = [(t, re.compile(rf"(?<![A-Za-z0-9_-]){re.escape(t)}(?![A-Za-z0-9_-])", re.I)) for t in norm_tasks]

    hits: list[dict] = []
    for inc in dossiers:
        txt = inc.get("_trusted_text") or ""
        inc_files = set(inc.get("files") or [])
        inc_consts = {c.upper() for c in (inc.get("constituents") or [])}
        inc_tasks = {t.upper() for t in (inc.get("tasks") or [])}
        matched_by: list[str] = []

        for fp, pat in file_pats:
            if fp in inc_files or pat.search(txt):
                matched_by.append(f"file:{fp}")
        for c, pat in const_pats:
            if c in inc_consts or pat.search(txt):
                matched_by.append(f"constituent:{c}")
        for t, pat in task_pats:
            if t in inc_tasks or pat.search(txt):
                matched_by.append(f"task:{t}")

        if not matched_by:
            continue
        inc_id = S.redact_secrets(inc["id"])
        sev = S.redact_secrets(inc["severity"])
        st = S.redact_secrets(inc["status"])
        summ = S.redact_secrets(inc["summary"])
        label = S.redact_secrets(f"{inc_id} [{sev}/{st}] {summ}")[:120]
        hits.append({
            "id": inc_id,
            "label": label,
            "severity": sev,
            "status": st,
            "culprit_sha": S.redact_secrets(inc["culprit_sha"]),
            "blocked_sha": S.redact_secrets(inc["blocked_sha"]),
            "summary": summ,
            "path": S.redact_secrets(inc["path"]),
            "matched_by": [S.redact_secrets(m) for m in matched_by[:6]],
        })
        if len(hits) >= max(1, int(limit)):
            break
    return hits


def explain_target(
    conn: sqlite3.Connection,
    target: str,
    base_ref: str = "",
    offline: bool = True,
    root_dir: Path | None = None,
) -> tuple[int, dict]:
    """1-call unified dossier for a file, symbol, constituent, or community (structure + cross-artifacts + live truth)."""
    matches, mkind = _resolve_node(conn, target)
    if not matches:
        return 4, {"error": f"NOT FOUND: '{target}' did not match any indexed file, symbol, constituent, task, or ADR."}
    if len(matches) > 1:
        return 3, {"error": f"AMBIGUOUS: '{target}' matched {len(matches)} nodes", "candidates": [m["id"] for m in matches[:10]]}

    node = matches[0]
    nid = node["id"]
    meta = json.loads(node.get("meta_json") or "{}")
    fp = node.get("path") or ""
    cid = meta.get("constituent") or (nid.removeprefix("const:") if nid.startswith("const:") else "")

    syms = [
        {"name": r["qualname"], "kind": r["kind"], "line": r["line"], "end_line": r["end_line"], "signature": r["signature"], "doc": r["doc"]}
        for r in conn.execute("SELECT qualname, kind, line, end_line, signature, doc FROM symbols WHERE file = ? ORDER BY line", (fp,)).fetchall()
    ] if nid.startswith("file:") else []

    upstream = sorted({
        r["dst"].removeprefix("file:")
        for r in conn.execute("SELECT dst FROM edges WHERE src = ? AND rel IN ('imports', 'calls', 'map_edge')", (nid,)).fetchall()
    })
    downstream = sorted({
        r["src"].removeprefix("file:")
        for r in conn.execute("SELECT src FROM edges WHERE dst = ? AND rel IN ('imports', 'calls', 'map_edge')", (nid,)).fetchall()
    })

    comm_info = None
    if node.get("community_id", -1) >= 0:
        cr = conn.execute("SELECT * FROM communities WHERE community_id = ?", (node["community_id"],)).fetchone()
        if cr:
            comm_info = {"id": cr["community_id"], "label": cr["label"], "node_count": cr["node_count"], "cohesion": cr["cohesion"], "hub_node": cr["hub_node"]}

    files_for_ctx = [fp] if nid.startswith("file:") else [
        r["src"].removeprefix("file:")
        for r in conn.execute("SELECT src FROM edges WHERE dst = ? AND rel = 'owned_by'", (nid,)).fetchall()
    ]
    ctx = query_cross_artifact_context(conn, files_for_ctx, [cid] if cid else [])

    # Fast-path open incident lookup: 0 extra work when verify/incidents/ does not exist.
    base_root = Path(root_dir) if root_dir is not None else Path.cwd()
    inc_dir = base_root / "verify" / "incidents"
    incidents_out: list[dict] = []
    if inc_dir.is_dir() and not inc_dir.is_symlink() and not (base_root / "verify").is_symlink():
        task_ids = [str(t.get("id") or "") for t in (ctx.get("tasks") or []) if t.get("id")]
        if nid.startswith("task:"):
            self_tid = nid.removeprefix("task:")
            if self_tid and self_tid not in task_ids:
                task_ids.insert(0, self_tid)
        const_ids = [cid] if cid else []
        for mc in S.as_list(meta.get("constituents")):
            mcs = str(mc).strip()
            if mcs and mcs not in const_ids:
                const_ids.append(mcs)
        incidents_out = find_matching_incidents(
            base_root,
            files=files_for_ctx,
            constituents=const_ids,
            tasks=task_ids,
            limit=6,
        )

    truth = None
    if cid and (base_root / "PROJECT-MAP.md").is_file():
        fresh = S.compute_constituent_freshness(base_ref=base_ref)
        truth = fresh.get(cid)

    return 0, {
        "node": {"id": nid, "type": node["node_type"], "label": node["label"], "path": fp, "constituent": cid or None, "meta": meta},
        "truth": truth,
        "community": comm_info,
        "symbols": syms[:40],
        "symbols_clipped": max(0, len(syms) - 40),
        "upstream": upstream[:25],
        "downstream": downstream[:25],
        **ctx,
        "incidents": incidents_out,
    }


_CLOSED_FINDING_STATUSES = frozenset({"closed", "resolved", "fixed", "done", "wontfix", "dismissed"})
_HIGH_FINDING_SEV_RE = re.compile(r"\b(?:P0|P1|SEV0|SEV1)\b", re.I)
_P0_INCIDENT_SEVERITIES = frozenset({"p0", "sev0", "critical"})
_HIGH_FINDING_SEVERITIES = frozenset({"P0", "P1", "SEV0", "SEV1", "CRITICAL"})


def _load_a1_sensitive_tokens(root_dir: Path, base_ref: str = "") -> list[str]:
    """Load A1 sensitive path tokens for root_dir (strictly additive over base_ref/defaults + env)."""
    try:
        root_res = root_dir.resolve()
        cwd_res = Path.cwd().resolve()
    except OSError:
        root_res, cwd_res = root_dir, Path.cwd()
    if root_res == cwd_res:
        return S.load_a1_sensitive_paths(base_ref=base_ref)

    parse_fn = getattr(S, "_parse_a1_sens_from_text", None)
    base_vals: list[str] = []
    if base_ref and parse_fn is not None:
        for fn in ("AGENTS.md", "PROGRAM.md"):
            try:
                res = subprocess.run(
                    ["git", "-C", str(root_res), "show", f"{base_ref}:{fn}"],
                    capture_output=True, text=True, timeout=5,
                )
                if res.returncode == 0 and res.stdout:
                    base_vals.extend(parse_fn(res.stdout))
            except (OSError, subprocess.SubprocessError):
                continue
    local_vals: list[str] = []
    if parse_fn is not None:
        for fn in ("AGENTS.md", "PROGRAM.md"):
            doc = root_res / fn
            if doc.is_file() and not doc.is_symlink():
                with contextlib.suppress(OSError):
                    local_vals.extend(parse_fn(doc.read_text(encoding="utf-8", errors="replace")))
    if base_ref:
        vals = list(base_vals) if base_vals else list(S.A1_SENSITIVE_DEFAULT)
        vals.extend(local_vals)
    else:
        vals = list(local_vals) if local_vals else list(S.A1_SENSITIVE_DEFAULT)
    env_val = os.environ.get("A1_SENSITIVE_PATHS", "")
    if env_val and "{{" not in env_val:
        vals.extend(x.strip() for x in env_val.split(",") if x.strip() and x.strip().lower() != "none")
    return sorted(set(vals))


def _is_sensitive_or_immutable_path(path: str, a1_tokens: list[str], *, base_ref: str = "") -> bool:
    if hasattr(S, "is_a1_sensitive_path"):
        try:
            if S.is_a1_sensitive_path(path, base_ref=base_ref):
                return True
        except TypeError:
            if S.is_a1_sensitive_path(path):
                return True
    if hasattr(S, "is_immutable_path"):
        try:
            if S.is_immutable_path(path, base_ref=base_ref):
                return True
        except TypeError:
            if S.is_immutable_path(path):
                return True
    if S.hits_sensitive_path(path, a1_tokens):
        return True
    return bool(S.is_policy_or_immutable(path, base_ref=base_ref))


def compute_diff_impact(
    conn: sqlite3.Connection | None,
    changed_files: list[str],
    *,
    root_dir: Path | None = None,
    base_ref: str = "",
) -> dict:
    """Compute transitive 2-hop blast radius, covering tests, cross-artifact context,
    Tarjan articulation hits, A1/immutable path hits, open incidents, and deterministic risk level.
    Batches all SQLite IN(...) queries at <= 400 keys to avoid SQLITE_MAX_VARIABLE_NUMBER limits."""
    base_root = Path(root_dir) if root_dir is not None else Path.cwd()
    norm_changed = sorted({
        p
        for p in (S.norm_rel_path(str(f or "")) for f in (changed_files or []))
        if p and p != "."
    })
    changed_set = set(norm_changed)

    a1_tokens = _load_a1_sensitive_tokens(base_root, base_ref=base_ref)
    sensitive_hits = sorted(
        fp for fp in norm_changed if _is_sensitive_or_immutable_path(fp, a1_tokens, base_ref=base_ref)
    )

    direct_set: set[str] = set()
    transitive_set: set[str] = set()
    covering_tests_set: set[str] = set()
    constituents_set: set[str] = set()
    adrs_map: dict[str, dict[str, str]] = {}
    tasks_map: dict[str, dict[str, str]] = {}
    findings_map: dict[str, dict[str, str]] = {}
    lessons_map: dict[str, dict[str, str]] = {}
    high_finding_ids: set[str] = set()
    articulation_hits: list[str] = []

    if conn is not None and norm_changed:
        prev_rf = conn.row_factory
        conn.row_factory = None
        try:
            # 1. Single batched incoming-edge pass for 1-hop direct importers + direct covering tests
            changed_keys = [f"file:{p}" for p in norm_changed]
            for i in range(0, len(changed_keys), 400):
                batch = changed_keys[i : i + 400]
                ph = ",".join("?" for _ in batch)
                rows = conn.execute(
                    f"SELECT e.src, e.rel, ns.node_type "
                    f"FROM edges e LEFT JOIN nodes ns ON ns.id = e.src "
                    f"WHERE e.dst IN ({ph}) AND e.rel IN ('imports', 'calls', 'tests')",
                    batch,
                ).fetchall()
                for src, rel, s_type in rows:
                    if not src or not src.startswith("file:"):
                        continue
                    sfp = src.removeprefix("file:")
                    if rel == "tests" or s_type == "test" or S.is_test_path(sfp):
                        covering_tests_set.add(sfp)
                    elif sfp not in changed_set:
                        direct_set.add(sfp)

            # 2. Batched 2-hop incoming edges for transitive importers + tests covering direct importers
            if direct_set:
                direct_keys = [f"file:{p}" for p in sorted(direct_set)]
                for i in range(0, len(direct_keys), 400):
                    batch = direct_keys[i : i + 400]
                    ph = ",".join("?" for _ in batch)
                    rows = conn.execute(
                        f"SELECT e.src, e.rel, ns.node_type "
                        f"FROM edges e LEFT JOIN nodes ns ON ns.id = e.src "
                        f"WHERE e.dst IN ({ph}) AND e.rel IN ('imports', 'calls', 'tests')",
                        batch,
                    ).fetchall()
                    for src, rel, s_type in rows:
                        if not src or not src.startswith("file:"):
                            continue
                        sfp = src.removeprefix("file:")
                        if rel == "tests" or s_type == "test" or S.is_test_path(sfp):
                            covering_tests_set.add(sfp)
                        elif sfp not in changed_set and sfp not in direct_set:
                            transitive_set.add(sfp)

            # 3. Constituents owning changed or directly impacted files (batched <= 400)
            core_files = sorted(changed_set | direct_set)
            for i in range(0, len(core_files), 400):
                batch_f = core_files[i : i + 400]
                batch_k = [f"file:{p}" for p in batch_f]
                ph = ",".join("?" for _ in batch_k)
                for (dst_c,) in conn.execute(
                    f"SELECT dst FROM edges WHERE rel = 'owned_by' AND src IN ({ph})",
                    batch_k,
                ).fetchall():
                    if dst_c and dst_c.startswith("const:"):
                        cid_v = dst_c.removeprefix("const:").strip()
                        if cid_v:
                            constituents_set.add(cid_v)
                for (raw_meta,) in conn.execute(
                    f"SELECT meta_json FROM nodes WHERE id IN ({ph})",
                    batch_k,
                ).fetchall():
                    if not raw_meta:
                        continue
                    try:
                        meta_d = json.loads(raw_meta)
                    except (ValueError, TypeError):
                        continue
                    if isinstance(meta_d, dict):
                        cid_v = str(meta_d.get("constituent") or "").strip()
                        if cid_v:
                            constituents_set.add(cid_v)
                with contextlib.suppress(sqlite3.OperationalError):
                    for (cid_v,) in conn.execute(
                        f"SELECT constituent FROM files WHERE constituent != '' AND path IN ({ph})",
                        batch_f,
                    ).fetchall():
                        cs = str(cid_v or "").strip()
                        if cs:
                            constituents_set.add(cs)

            # 4. Single batched cross-artifact query (ADRs, tasks, open findings, lessons, constituent tests)
            impacted_files = sorted(changed_set | direct_set | transitive_set)
            sorted_consts = sorted(constituents_set)
            ctx_keys = list(dict.fromkeys([f"file:{p}" for p in impacted_files] + [f"const:{c}" for c in sorted_consts]))
            ctx_key_set = set(ctx_keys)
            core_ctx_keys = {f"file:{p}" for p in core_files} | {f"const:{c}" for c in sorted_consts}

            for i in range(0, len(ctx_keys), 400):
                batch = ctx_keys[i : i + 400]
                ph = ",".join("?" for _ in batch)
                q = (
                    "SELECT e.src, e.dst, e.rel, "
                    "ns.node_type, ns.label, ns.status, ns.path, ns.meta_json, "
                    "nd.node_type, nd.label, nd.status, nd.path, nd.meta_json "
                    "FROM edges e "
                    "LEFT JOIN nodes ns ON ns.id = e.src "
                    "LEFT JOIN nodes nd ON nd.id = e.dst "
                    f"WHERE (e.src IN ({ph}) OR e.dst IN ({ph})) "
                    "AND e.rel NOT IN ('imports', 'calls', 'type_only', 'owned_by', 'cites')"
                )
                for row in conn.execute(q, batch + batch).fetchall():
                    src, dst, rel = row[0], row[1], row[2]
                    st, sl, ss, sp, sm = row[3], row[4], row[5], row[6], row[7]
                    dt, dl, ds, dp, dm = row[8], row[9], row[10], row[11], row[12]
                    if rel == "tests":
                        if dst in core_ctx_keys and src:
                            tp = sp or (src.removeprefix("file:") if src.startswith("file:") else src)
                            if tp:
                                covering_tests_set.add(tp)
                        continue
                    if dst in ctx_key_set:
                        other_id, o_type, o_label, o_status, o_path, o_meta = src, st, sl, ss, sp, sm
                    else:
                        other_id, o_type, o_label, o_status, o_path, o_meta = dst, dt, dl, ds, dp, dm
                    if not other_id or other_id in ctx_key_set:
                        continue
                    if not o_type:
                        if other_id.startswith("adr:"):
                            o_type = "adr"
                        elif other_id.startswith("task:"):
                            o_type = "task"
                        elif other_id.startswith("finding:"):
                            o_type = "finding"
                        elif other_id.startswith("lesson:"):
                            o_type = "lesson"
                    oid = S.redact_secrets(other_id.split(":", 1)[-1])
                    olabel = S.redact_secrets(str(o_label or other_id))
                    if o_type == "adr":
                        adrs_map[oid] = {"id": oid, "label": olabel}
                    elif o_type == "task":
                        tasks_map[oid] = {"id": oid, "label": olabel}
                    elif o_type == "finding":
                        if str(o_status or "").strip().lower() in _CLOSED_FINDING_STATUSES:
                            continue
                        f_sev = ""
                        if o_meta:
                            try:
                                fm_d = json.loads(o_meta)
                                if isinstance(fm_d, dict):
                                    f_sev = str(fm_d.get("severity") or "").strip().upper()
                            except (ValueError, TypeError):
                                f_sev = ""
                        if f_sev in _HIGH_FINDING_SEVERITIES or _HIGH_FINDING_SEV_RE.search(olabel):
                            high_finding_ids.add(oid)
                        findings_map[oid] = {"id": oid, "label": olabel}
                    elif o_type == "lesson":
                        lessons_map[oid] = {"id": oid, "label": olabel}
                    elif o_type == "test" and (dst in core_ctx_keys or src in core_ctx_keys):
                        tp = o_path or other_id.removeprefix("file:")
                        if tp:
                            covering_tests_set.add(tp)

            # 5. Graph code/test nodes for test_* naming match + Tarjan articulation analysis
            target_stems: set[str] = set()
            for fp in core_files:
                if S.is_test_path(fp):
                    if fp in changed_set:
                        covering_tests_set.add(fp)
                    continue
                stem = Path(fp).stem.lower()
                if len(stem) >= 2 and stem not in ("__init__", "index", "mod"):
                    target_stems.add(stem)
                    stripped = stem.lstrip("_")
                    if len(stripped) >= 2:
                        target_stems.add(stripped)

            code_node_paths: dict[str, str] = {}
            test_node_paths: list[str] = []
            for nid_r, ntype_r, path_r in conn.execute(
                "SELECT id, node_type, path FROM nodes WHERE node_type IN ('code', 'test')"
            ).fetchall():
                if not path_r:
                    continue
                if ntype_r == "code":
                    code_node_paths[nid_r] = path_r
                    if S.is_test_path(path_r):
                        test_node_paths.append(path_r)
                else:
                    test_node_paths.append(path_r)

            if target_stems and test_node_paths:
                exact_stems: set[str] = set()
                prefix_stems: list[str] = []
                for s in target_stems:
                    exact_stems.update((f"test_{s}", f"{s}_test", f"{s}.test", f"{s}.spec", f"test-{s}", f"{s}-test"))
                    if len(s) >= 3:
                        prefix_stems.append(s)
                for tp in test_node_paths:
                    tp_stem = Path(tp).stem.lower()
                    if tp_stem in exact_stems:
                        covering_tests_set.add(tp)
                        continue
                    for s in prefix_stems:
                        if (
                            tp_stem.startswith(f"test_{s}_")
                            or tp_stem.startswith(f"{s}_test_")
                            or tp_stem.endswith(f"_{s}_test")
                        ):
                            covering_tests_set.add(tp)
                            break

            if code_node_paths and any(f"file:{p}" in code_node_paths for p in changed_set):
                undir: dict[str, set[str]] = defaultdict(set)
                for u, v in conn.execute("SELECT src, dst FROM edges WHERE rel = 'imports'").fetchall():
                    if u in code_node_paths and v in code_node_paths and u != v:
                        undir[u].add(v)
                        undir[v].add(u)
                art_pts, _ = _tarjan_articulation_and_bridges(code_node_paths, undir)
                articulation_hits = sorted(code_node_paths[u] for u in art_pts if code_node_paths[u] in changed_set)
        finally:
            conn.row_factory = prev_rf

    direct_importers = sorted(direct_set)
    transitive_importers = sorted(transitive_set)
    covering_tests = sorted(covering_tests_set)
    constituents = sorted(constituents_set)
    adrs_out = sorted(adrs_map.values(), key=lambda x: (x["id"], x["label"]))
    tasks_out = sorted(tasks_map.values(), key=lambda x: (x["id"], x["label"]))
    findings_out = sorted(findings_map.values(), key=lambda x: (x["id"], x["label"]))
    lessons_out = sorted(lessons_map.values(), key=lambda x: (x["id"], x["label"]))

    # 6. Open INC-* dossier correlation (works even when conn is None!)
    raw_incidents = find_matching_incidents(
        base_root,
        files=sorted(changed_set | direct_set),
        constituents=constituents,
        tasks=[t["id"] for t in tasks_out],
        limit=20,
    ) if (norm_changed or constituents or tasks_out) else []
    incidents_out = [
        {
            "id": S.redact_secrets(str(inc.get("id") or "")),
            "severity": S.redact_secrets(str(inc.get("severity") or "unknown")),
            "summary": S.redact_secrets(str(inc.get("summary") or "")),
        }
        for inc in raw_incidents
    ]

    # 7. Deterministic risk classification & redacted risk reasons
    p0_incidents = [i for i in incidents_out if i["severity"].strip().lower() in _P0_INCIDENT_SEVERITIES]
    non_p0_incidents = [i for i in incidents_out if i["severity"].strip().lower() not in _P0_INCIDENT_SEVERITIES]
    high_findings = [f for f in findings_out if f["id"] in high_finding_ids]
    blast_total = len(direct_importers) + len(transitive_importers)

    risk_reasons: list[str] = []
    if sensitive_hits:
        sample = ", ".join(sensitive_hits[:5])
        more = f" (+{len(sensitive_hits) - 5} more)" if len(sensitive_hits) > 5 else ""
        risk_reasons.append(f"A1-sensitive or immutable path(s): {sample}{more}")
    if p0_incidents:
        risk_reasons.append(f"open P0 incident(s): {', '.join(i['id'] for i in p0_incidents[:5])}")
    if articulation_hits:
        sample = ", ".join(articulation_hits[:5])
        more = f" (+{len(articulation_hits) - 5} more)" if len(articulation_hits) > 5 else ""
        risk_reasons.append(f"Tarjan articulation bridge(s): {sample}{more}")
    if blast_total >= 10:
        risk_reasons.append(
            f"wide transitive blast radius ({len(direct_importers)} direct + {len(transitive_importers)} transitive = {blast_total})"
        )
    if non_p0_incidents:
        risk_reasons.append(f"open incident(s): {', '.join(i['id'] for i in non_p0_incidents[:5])}")
    if high_findings:
        risk_reasons.append(f"open P0/P1 finding(s): {', '.join(f['id'] for f in high_findings[:5])}")
    if len(direct_importers) >= 3:
        risk_reasons.append(f"{len(direct_importers)} direct downstream importer(s)")
    if len(constituents) >= 2:
        risk_reasons.append(f"cross-constituent change ({', '.join(constituents[:5])})")
    if len(adrs_out) >= 1:
        risk_reasons.append(f"governed by ADR(s): {', '.join(a['id'] for a in adrs_out[:5])}")
    risk_reasons = [S.redact_secrets(r) for r in risk_reasons]

    if sensitive_hits or p0_incidents:
        risk_level = "A1-SENSITIVE"
    elif articulation_hits or blast_total >= 10 or incidents_out or high_findings:
        risk_level = "HIGH"
    elif len(direct_importers) >= 3 or len(constituents) >= 2 or len(adrs_out) >= 1:
        risk_level = "MEDIUM"
    else:
        risk_level = "LOW"

    return {
        "changed_files": norm_changed,
        "risk_level": risk_level,
        "risk_reasons": risk_reasons,
        "constituents": constituents,
        "direct_importers": direct_importers,
        "transitive_importers": transitive_importers,
        "covering_tests": covering_tests,
        "adrs": adrs_out,
        "tasks": tasks_out,
        "findings": findings_out,
        "lessons": lessons_out,
        "incidents": incidents_out,
        "articulation_hits": articulation_hits,
        "sensitive_hits": sensitive_hits,
    }

# ---------------------------------------------------------------------------
# Wave 1 Core: FTS5 Search, Live Literal Floor, 50ms Staleness, LEANE, def/callers
# ---------------------------------------------------------------------------
def check_fast_staleness(conn: sqlite3.Connection, root_dir: Path, max_ms: float = 50.0, max_files: int = 256) -> list[str]:
    """Bounded sub-50ms staleness probe comparing disk lstat against indexed files."""
    t0 = time.monotonic()
    stale: list[str] = []
    rows = conn.execute("SELECT path, mtime_ns, size FROM files WHERE skipped_reason = '' ORDER BY mtime_ns DESC LIMIT ?", (max_files,)).fetchall()
    for r in rows:
        if (time.monotonic() - t0) * 1000.0 > max_ms:
            break
        fp = root_dir / r["path"]
        try:
            st = os.lstat(fp)
            if st.st_mtime_ns != r["mtime_ns"] or st.st_size != r["size"]:
                stale.append(r["path"])
        except OSError:
            stale.append(r["path"])
    return stale

def extract_redacted_snippet(
    root_dir: Path,
    rel_path: str,
    start_line: int,
    end_line: int,
    terms: list[str],
    context_lines: int = 2,
    fallback_text: str = "",
) -> tuple[int, int, str]:
    """Read a secret-redacted file:start-end snippet centered on the highest-matching line."""
    if S.is_secret_review_path(rel_path):
        return start_line, end_line, "[redacted: secret path]"
    lines: list[str] = []
    try:
        root_res = root_dir.resolve()
        cand = root_res / rel_path
        if not cand.is_symlink():
            cand_res = cand.resolve()
            if cand_res.is_relative_to(root_res) and cand_res.is_file():
                rel_res = cand_res.relative_to(root_res).as_posix()
                if S.is_secret_review_path(rel_res):
                    return start_line, end_line, "[redacted: secret path]"
                lines = cand_res.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        lines = []
    if not lines:
        fb_lines = [S.redact_secrets(l) for l in (fallback_text or "").splitlines()[: max(1, context_lines * 2 + 1)]]
        return start_line, min(end_line, start_line + max(0, len(fb_lines) - 1)), "\n".join(fb_lines)

    s_ln = max(1, min(len(lines), int(start_line)))
    e_ln = max(s_ln, min(len(lines), int(end_line)))
    best_ln, best_hits = s_ln, -1
    for ln in range(s_ln, e_ln + 1):
        low = normalize_tech_text(lines[ln - 1]).lower()
        hits = sum(1 for t in terms if t in low)
        if hits > best_hits:
            best_hits = hits
            best_ln = ln
    ctx = max(0, min(6, int(context_lines)))
    win_s = max(s_ln, best_ln - ctx)
    win_e = min(e_ln, best_ln + ctx)
    if win_e - win_s + 1 > 10:
        win_e = win_s + 9
    return win_s, win_e, "\n".join(S.redact_secrets(lines[i - 1]) for i in range(win_s, win_e + 1))

def literal_floor_scan(
    root_dir: Path,
    terms: list[str],
    *,
    file_glob: str = "",
    exclude_files: set[str] | None = None,
    max_ms: float = 120.0,
    top_n: int = 5,
    context_lines: int = 2,
) -> list[dict]:
    """Bounded rarity-weighted on-disk literal co-occurrence floor catching fresh edits or unindexed exact tokens."""
    if not terms:
        return []
    t0 = time.monotonic()
    res = subprocess.run(
        ["git", "-c", "core.quotepath=false", "ls-files", "-z", "--cached", "--others", "--exclude-standard"],
        cwd=str(root_dir), capture_output=True,
    )
    if res.returncode != 0:
        return []
    cands = [s for s in res.stdout.decode("utf-8", errors="replace").split("\0") if s]
    excl = exclude_files or set()
    hits: list[tuple[float, dict]] = []
    root_res = root_dir.resolve()
    for rel in cands:
        if (time.monotonic() - t0) * 1000.0 > max_ms:
            break
        if rel in excl or rel.startswith(("verify/logs/", "verify/code-index", "scripts/verify/")) or S.is_secret_review_path(rel):
            continue
        if file_glob and not (fnmatch.fnmatch(rel, file_glob) or fnmatch.fnmatch(Path(rel).name, file_glob)):
            continue
        fp = root_res / rel
        try:
            st = os.lstat(fp)
            if stat.S_ISLNK(st.st_mode) or not stat.S_ISREG(st.st_mode) or st.st_size > 262_144:
                continue
            txt = fp.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        low_all = normalize_tech_text(txt).lower()
        matched_t = [t for t in terms if t in low_all]
        if not matched_t:
            continue
        lines = txt.splitlines()
        best_sc, best_ln = 0.0, 1
        for idx, ln in enumerate(lines, 1):
            win = normalize_tech_text("\n".join(lines[max(0, idx - 3) : min(len(lines), idx + 2)])).lower()
            sc = sum(1.0 + len(t) * 0.15 for t in matched_t if t in win)
            if sc > best_sc:
                best_sc, best_ln = sc, idx
        if best_sc > 0:
            ws = max(1, best_ln - context_lines)
            we = min(len(lines), best_ln + context_lines)
            snip = "\n".join(S.redact_secrets(lines[i - 1]) for i in range(ws, we + 1))
            hits.append((best_sc, {
                "score": round(best_sc, 3),
                "file": rel,
                "kind": "code",
                "title": f"{Path(rel).name} [on disk]",
                "start_line": ws,
                "end_line": we,
                "snippet_range": f"{rel}:L{ws}-L{we}",
                "snippet": snip,
                "symbols": [],
                "source": "on_disk",
            }))
    hits.sort(key=lambda x: (-x[0], x[1]["file"]))
    return [h for _, h in hits[:top_n]]

def dedup_overlapping_hits(hits: list[dict]) -> list[dict]:
    """Deduplicate overlapping file:start-end spans while preserving highest-ranked order."""
    out: list[dict] = []
    seen_spans: dict[str, list[tuple[int, int]]] = defaultdict(list)
    for h in hits:
        fp = h["file"]
        s, e = int(h.get("start_line", 1)), int(h.get("end_line", 1))
        if any(not (e < os_ or s > oe_) for os_, oe_ in seen_spans[fp]):
            continue
        seen_spans[fp].append((s, e))
        out.append(h)
    return out

def search_db(
    db_path: Path,
    query: str,
    *,
    kind: str = "all",
    file_glob: str = "",
    top_n: int = 10,
    context_lines: int = 2,
    root_dir: Path = Path.cwd(),
    enable_literal_floor: bool = True,
    include_graph: bool = False,
    conn: sqlite3.Connection | None = None,
) -> dict:
    """Weighted FTS5 BM25F search (with pure-Python fallback), glossary synonym expansion,
    span dedup, optional 1-hop graph neighborhood, and bounded on-disk literal floor."""
    owns_conn = conn is None
    if conn is None:
        conn = open_db(db_path, create=False, read_only=True)
    try:
        fts_on = has_fts5(conn)
        strict_q, relaxed_q, terms = build_fts5_queries(query)
        has_explicit_bool = bool(_FTS_EXPLICIT_BOOL_RE.search(query))
        total_chunks = conn.execute("SELECT COUNT(*) FROM chunks").fetchone()[0]
        raw_hits: list[dict] = []
        seen_ids: set[int] = set()
        glossary_expanded: list[str] = []

        def _run_fts(match_expr: str, boost: float = 1.0) -> bool:
            if not match_expr:
                return True
            sql = """
                SELECT c.id, c.file, c.kind, c.title, c.symbol, c.start_line, c.end_line, c.text_redacted,
                       -bm25(chunks_fts, 10.0, 5.0, 5.0, 3.0, 1.0) AS score
                FROM chunks_fts
                JOIN chunks c ON c.id = chunks_fts.rowid
                WHERE chunks_fts MATCH ?
            """
            params: list = [match_expr]
            if kind and kind != "all":
                sql += " AND c.kind = ?"
                params.append(kind)
            sql += " ORDER BY score DESC LIMIT ?"
            params.append(max(top_n * 6, 60))
            try:
                rows = conn.execute(sql, params).fetchall()
            except sqlite3.OperationalError:
                return False
            for r in rows:
                if r["id"] in seen_ids:
                    continue
                fp = r["file"]
                if file_glob and not (fnmatch.fnmatch(fp, file_glob) or fnmatch.fnmatch(Path(fp).name, file_glob)):
                    continue
                seen_ids.add(r["id"])
                sc = max(0.01, float(r["score"])) * boost
                if r["symbol"] and r["symbol"].lower() == query.strip().lower():
                    sc += 15.0
                raw_hits.append({
                    "score": round(sc, 3),
                    "file": fp,
                    "kind": r["kind"],
                    "title": r["title"],
                    "start_line": int(r["start_line"]),
                    "end_line": int(r["end_line"]),
                    "symbol": r["symbol"],
                    "fallback_text": r["text_redacted"],
                    "source": "fts5",
                })
            return True

        if fts_on and strict_q:
            strict_ok = _run_fts(strict_q, boost=1.35)
            if not strict_ok and terms:
                safe_expr = " ".join(f'"{t}"' for t in terms if _ALNUM_RE.search(t))
                if safe_expr:
                    _run_fts(safe_expr, boost=1.2)
            if len(raw_hits) < top_n and relaxed_q:
                _run_fts(relaxed_q, boost=1.0)
            # Zero-dep glossary synonym expansion for conceptual queries when direct FTS hits are sparse
            if not has_explicit_bool and len(raw_hits) < top_n and terms:
                q_terms = [t for t in terms if len(t) >= 3 and t not in FTS_STOPWORDS][:8]
                if q_terms:
                    try:
                        ph = ",".join("?" for _ in q_terms)
                        grows = conn.execute(f"SELECT term, target_tokens FROM glossary WHERE term IN ({ph})", q_terms).fetchall()
                    except sqlite3.OperationalError:
                        grows = []
                    if grows:
                        tok_votes: Counter[str] = Counter()
                        q_set = set(q_terms)
                        for gr in grows:
                            for tk in str(gr["target_tokens"] or "").split():
                                if tk and tk not in q_set and re.fullmatch(r"[a-z0-9_]+", tk):
                                    tok_votes[tk] += 1
                        glossary_expanded = [tk for tk, _ in tok_votes.most_common(6)]
                        if glossary_expanded:
                            _run_fts(" OR ".join(glossary_expanded), boost=0.65)
        elif terms:
            # Pure-Python BM25 fallback when host sqlite3 was compiled without ENABLE_FTS5
            sql = "SELECT id, file, kind, title, symbol, start_line, end_line, text_redacted, sym_split FROM chunks"
            params = []
            if kind and kind != "all":
                sql += " WHERE kind = ?"
                params.append(kind)
            rows = conn.execute(sql, params).fetchall()
            for r in rows:
                fp = r["file"]
                if file_glob and not (fnmatch.fnmatch(fp, file_glob) or fnmatch.fnmatch(Path(fp).name, file_glob)):
                    continue
                hay = f"{r['symbol']} {r['sym_split']} {r['title']} {fp} {r['text_redacted']}".lower()
                sc = sum(2.0 if t in (r["symbol"] or "").lower() else (1.0 if t in hay else 0.0) for t in terms)
                if sc > 0:
                    raw_hits.append({
                        "score": round(sc, 3), "file": fp, "kind": r["kind"], "title": r["title"],
                        "start_line": int(r["start_line"]), "end_line": int(r["end_line"]),
                        "symbol": r["symbol"], "fallback_text": r["text_redacted"], "source": "fallback",
                    })

        raw_hits.sort(key=lambda x: (-x["score"], x["file"], x["start_line"]))
        deduped = dedup_overlapping_hits(raw_hits)

        # Bounded live on-disk literal floor when FTS has sparse results (disabled on explicit boolean/phrase queries
        # so NOT / AND / "exact phrase" semantics are never overridden by naive substring fallback!)
        if enable_literal_floor and not has_explicit_bool and kind in ("all", "code") and len(deduped) < top_n and terms:
            floor_hits = literal_floor_scan(
                root_dir, terms, file_glob=file_glob,
                exclude_files={h["file"] for h in deduped[:top_n]},
                top_n=max(2, top_n - len(deduped)), context_lines=context_lines,
            )
            for fh in floor_hits:
                deduped.append(fh)

        graph_edges: list[dict] = []
        if include_graph and deduped:
            seed_nodes = [f"file:{h['file']}" for h in deduped[:6]]
            ph_g = ",".join("?" for _ in seed_nodes)
            for er in conn.execute(
                f"SELECT src, dst, rel, confidence, source_file, line FROM edges "
                f"WHERE (src IN ({ph_g}) OR dst IN ({ph_g})) AND rel IN ('imports', 'calls', 'tests', 'governs') "
                f"ORDER BY source_file, line LIMIT 25",
                seed_nodes + seed_nodes,
            ).fetchall():
                graph_edges.append({
                    "from": er["src"], "rel": er["rel"], "to": er["dst"],
                    "confidence": er["confidence"], "source_file": er["source_file"], "line": int(er["line"]),
                })

        stale_paths = check_fast_staleness(conn, root_dir)
        skipped_cnt = conn.execute("SELECT COUNT(*) FROM files WHERE skipped_reason != ''").fetchone()[0]
    finally:
        if owns_conn:
            conn.close()

    results: list[dict] = []
    for rank, h in enumerate(deduped[:top_n], 1):
        if "snippet" in h and "snippet_range" in h:
            ws, we, snip = h["start_line"], h["end_line"], h["snippet"]
        else:
            ws, we, snip = extract_redacted_snippet(
                root_dir, h["file"], h["start_line"], h["end_line"], terms,
                context_lines=context_lines, fallback_text=h.get("fallback_text", ""),
            )
        results.append({
            "rank": rank,
            "score": h["score"],
            "file": h["file"],
            "kind": h["kind"],
            "title": h["title"],
            "start_line": h["start_line"],
            "end_line": h["end_line"],
            "snippet_range": f"{h['file']}:L{ws}-L{we}",
            "snippet": snip,
            "symbols": [h["symbol"]] if h.get("symbol") else [],
            "source": h.get("source", "fts5"),
        })

    payload = {
        "query": query,
        "terms": terms,
        "backend": "builtin-fts5" if fts_on else "builtin",
        "kind": kind,
        "file_glob": file_glob or None,
        "total_hits": len(deduped),
        "results": results,
        "stale_files": stale_paths[:5],
        "not_shown": {
            "hits_clipped": max(0, len(deduped) - len(results)),
            "corpus_chunks": total_chunks,
            "skipped_files": skipped_cnt,
        },
    }
    if glossary_expanded:
        payload["glossary_expanded"] = glossary_expanded
    if include_graph:
        payload["graph_edges"] = graph_edges
    return payload

def format_leane(payload: dict, *, max_bytes: int = 4000) -> str:
    """LEANE wire grammar: directory factoring (`in <dir>/`), 1-space verbatim lines (zero escaping),
    and UTF-8 byte/4 token budgeting that degrades lower hits to compact locators instead of mid-token slicing."""
    results = payload.get("results") or []
    stale = payload.get("stale_files") or []
    ns = payload.get("not_shown") or {}
    if not results:
        q_safe = S.compact_escape(S.redact_secrets(str(payload.get("query", ""))))
        return f'no "{q_safe}" : zero-matches\n'

    header_lines: list[str] = []
    if stale:
        header_lines.append(f"weak index-stale ({len(stale)} file(s)) | fix: scripts/verify/code-index build")

    budget_bytes = max(256, int(max_bytes))
    header_bytes = sum(len(l.encode("utf-8")) + 1 for l in header_lines)
    footer_reserve = 120
    avail = max(0, budget_bytes - header_bytes - footer_reserve)

    # Group contiguous/same-dir files cleanly while preserving score order
    out_blocks: list[str] = []
    used = 0
    degraded = 0
    extra_clipped = 0
    cur_dir: str | None = None

    for r in results:
        fp = r["file"]
        pdir = Path(fp).parent.as_posix()
        fname = Path(fp).name
        rng = r["snippet_range"].rsplit(":", 1)[-1]
        src_tag = " [on disk]" if r.get("source") == "on_disk" else ""
        dir_prefix = f"in {pdir}/\n" if pdir != cur_dir else ""
        full_lines = [f"{dir_prefix}{fname}:{rng} [{r['kind']}] ({r['score']:.2f}) {r['title']}{src_tag}"]
        for sl in (r.get("snippet") or "").splitlines()[:6]:
            full_lines.append(f" {sl}")
        full_block = "\n".join(full_lines) + "\n"
        loc_block = f"{dir_prefix}{fname}:{rng} [{r['kind']}] ({r['score']:.2f}){src_tag}\n"

        fb_len = len(full_block.encode("utf-8"))
        lb_len = len(loc_block.encode("utf-8"))
        if used + fb_len <= avail:
            out_blocks.append(full_block)
            used += fb_len
            cur_dir = pdir
        elif used + lb_len <= avail:
            out_blocks.append(loc_block)
            used += lb_len
            degraded += 1
            cur_dir = pdir
        else:
            extra_clipped += 1

    total_clipped = int(ns.get("hits_clipped", 0)) + extra_clipped
    est_tokens = max(1, (used + header_bytes) // 4)
    footer = f"@not_shown hits_clipped={total_clipped} locator_only={degraded} est_tokens={est_tokens} backend={payload.get('backend', 'builtin-fts5')}"
    return "\n".join(header_lines) + ("\n" if header_lines else "") + "".join(out_blocks) + footer + "\n"

def query_def(conn: sqlite3.Connection, symbol: str) -> tuple[int, list[dict]]:
    """Fast per-declaration go-to-definition lookup (`code-index def <sym>`)."""
    sym = symbol.strip()
    if not sym:
        return 2, []
    if "::" in sym:
        tf, ts = sym.split("::", 1)
        tf_n = S.norm_rel_path(tf)
        rows = conn.execute(
            "SELECT file, name, qualname, kind, line, end_line, signature, doc FROM symbols "
            "WHERE (file = ? OR file LIKE ? ESCAPE '\\') AND (qualname = ? OR name = ?) ORDER BY file, line",
            (tf_n, f"%/{_escape_like(tf_n)}", ts, ts),
        ).fetchall()
    else:
        rows = conn.execute(
            "SELECT file, name, qualname, kind, line, end_line, signature, doc FROM symbols "
            "WHERE qualname = ? OR name = ? ORDER BY file, line",
            (sym, sym),
        ).fetchall()
    if not rows:
        return 4, []
    return 0, [dict(r) for r in rows]

def query_callers(conn: sqlite3.Connection, symbol: str, root_dir: Path, *, max_ms: float = 250.0) -> tuple[int, dict]:
    """Graph callers + FTS5-prefiltered bounded lexical cross-check (O(hits), never linear over 50k files)."""
    rc, defs = query_def(conn, symbol)
    if rc != 0:
        return rc, {"error": f"NOT FOUND: symbol '{symbol}' not defined in index."}
    short = defs[0]["name"]
    def_files = {d["file"] for d in defs}
    def_pairs = {(d["file"], d["qualname"]) for d in defs}
    graph_sites: list[dict] = []
    seen_graph: set[tuple[str, int]] = set()

    # 1. SQL-prefiltered indexed symbol-callees and file-call edges
    for r in conn.execute(
        "SELECT file, qualname, line, callees_json FROM symbols WHERE callees_json LIKE ? ESCAPE '\\'",
        (f"%{_escape_like(short)}%",),
    ).fetchall():
        callees = json.loads(r["callees_json"] or "[]")
        if short in callees or any(c.endswith("." + short) for c in callees):
            if (r["file"], r["qualname"]) not in def_pairs:
                graph_sites.append({"file": r["file"], "line": r["line"], "caller": r["qualname"], "source": "graph"})
                seen_graph.add((r["file"], int(r["line"])))
    for dfile in def_files:
        for r in conn.execute("SELECT src, line, evidence_quote FROM edges WHERE dst = ? AND rel IN ('calls', 'imports')", (f"file:{dfile}",)).fetchall():
            sf = r["src"].removeprefix("file:")
            if (sf, int(r["line"])) not in seen_graph:
                graph_sites.append({"file": sf, "line": int(r["line"]), "caller": Path(sf).name, "source": "graph"})
                seen_graph.add((sf, int(r["line"])))

    # 2. FTS5-prefiltered & time-bounded lexical cross-check (catches parser-missed calls & reflection/string dispatch!)
    lexical_only: list[dict] = []
    call_rx = re.compile(rf"(?:\b{re.escape(short)}\s*\(|['\"]{re.escape(short)}['\"])")
    graph_files = {g["file"] for g in graph_sites}
    cand_files: list[str] = []
    fts_on = has_fts5(conn)
    if fts_on:
        tok_clean = re.sub(r"[^A-Za-z0-9_]+", " ", short).strip().lower()
        if tok_clean:
            try:
                cand_files = [
                    r["file"]
                    for r in conn.execute(
                        "SELECT DISTINCT c.file FROM chunks_fts "
                        "JOIN chunks c ON c.id = chunks_fts.rowid "
                        "WHERE c.kind = 'code' AND chunks_fts MATCH ? ORDER BY c.file LIMIT 80",
                        (f'"{tok_clean}"',),
                    ).fetchall()
                ]
            except sqlite3.OperationalError:
                cand_files = []
    if not cand_files and not fts_on:
        cand_files = [
            r["file"]
            for r in conn.execute(
                "SELECT DISTINCT file FROM chunks WHERE kind = 'code' AND text_redacted LIKE ? ESCAPE '\\' ORDER BY file LIMIT 80",
                (f"%{_escape_like(short)}%",),
            ).fetchall()
        ]

    t0 = time.monotonic()
    checked = 0
    root_res = root_dir.resolve()
    for fp in cand_files:
        if (time.monotonic() - t0) * 1000.0 > max_ms:
            break
        if fp in graph_files or S.is_secret_review_path(fp):
            continue
        p_abs = root_res / fp
        if p_abs.is_symlink():
            continue
        safe_p = S.safe_repo_path(fp, root_res, allow_secret=False)
        if safe_p is None or not safe_p.is_file():
            continue
        checked += 1
        try:
            lines = safe_p.read_text(encoding="utf-8", errors="replace").splitlines()
        except OSError:
            continue
        for lno, ln in enumerate(lines, 1):
            if any(d["file"] == fp and int(d["line"]) == lno for d in defs):
                continue
            if call_rx.search(ln) and (fp, lno) not in seen_graph:
                lexical_only.append({"file": fp, "line": lno, "snippet": S.redact_secrets(ln.strip())[:120], "source": "lexical-only"})
                if len(lexical_only) >= 30:
                    break
        if len(lexical_only) >= 30:
            break

    return 0, {
        "symbol": symbol,
        "definitions": defs[:10],
        "graph_callers": sorted(graph_sites, key=lambda x: (x["file"], x["line"]))[:40],
        "lexical_only_callers": lexical_only,
        "lexical_candidates_checked": checked,
    }

# ---------------------------------------------------------------------------
# Incremental SQLite-Backed Reference-Coding Corpus (SPDX License Wall + Provenance)
# ---------------------------------------------------------------------------
def corpus_db_path(slug: str) -> Path:
    return Path("verify/logs") / f"code-index-corpus-{slug}.db"

def corpus_index_db(
    slug: str,
    src_raw: str,
    *,
    allow_license: bool,
    code_exts: set[str],
    doc_exts: set[str],
    config_names: set[str],
    lockfiles: set[str],
    skip_dirs: set[str],
    extract_fn,
) -> tuple[int, dict]:
    if not CORPUS_SLUG_RE.fullmatch(slug):
        return 2, {"error": f"invalid corpus name '{slug}'"}
    raw_dir = Path(src_raw)
    if raw_dir.is_symlink() or not raw_dir.is_dir():
        return 2, {"error": f"reference corpus path '{src_raw}' is not an accessible non-symlink directory."}
    src_dir = raw_dir.resolve()
    spdx, lic_class = S.detect_spdx_license(src_dir)
    if lic_class in ("copyleft", "unknown") and not allow_license:
        return 1, {
            "ok": False, "blocked": True, "name": slug, "license_spdx": spdx, "license_class": lic_class,
            "error": (
                f"BLOCKED (LICENSE WALL): reference corpus '{slug}' ({src_dir}) detected license={spdx} (class={lic_class}); "
                f"copyleft/unknown licenses are blocked by default (pass --allow-license only after explicit human approval)."
            ),
        }

    dbp = corpus_db_path(slug)
    conn = open_db(dbp, create=True)
    try:
        fts_on = has_fts5(conn)
        existing = {r["path"]: (r["mtime_ns"], r["size"], r["kind"]) for r in conn.execute("SELECT path, mtime_ns, size, kind FROM files").fetchall()}
        seen: set[str] = set()
        updated, skipped = 0, 0
        sha_manifest: dict[str, str] = {}

        with conn:
            next_cid = _next_chunk_id(conn)
            to_delete_batch: list[str] = []
            files_rows: list[tuple] = []
            symbols_rows: list[tuple] = []
            chunks_rows: list[tuple] = []
            fts_rows: list[tuple] = []
            batch_file_limit = 1000

            for cur, dirs, fns in os.walk(src_dir, followlinks=False):
                dirs[:] = sorted(d for d in dirs if d not in skip_dirs and not (Path(cur) / d).is_symlink())
                for fn in sorted(fns):
                    fp = Path(cur) / fn
                    try:
                        st = os.lstat(fp)
                    except OSError:
                        skipped += 1
                        continue
                    if stat.S_ISLNK(st.st_mode) or not stat.S_ISREG(st.st_mode) or st.st_size > MAX_DB_FILE_BYTES:
                        skipped += 1
                        continue
                    try:
                        fp_res = fp.resolve()
                        if not fp_res.is_relative_to(src_dir):
                            skipped += 1
                            continue
                        rel = fp_res.relative_to(src_dir).as_posix()
                    except ValueError:
                        skipped += 1
                        continue
                    if S.is_secret_review_path(rel) or fn in lockfiles:
                        skipped += 1
                        continue
                    ext = fp.suffix.lower()
                    if ext in code_exts:
                        ckind = "code"
                    elif ext in doc_exts:
                        ckind = "doc"
                    elif fn in config_names:
                        ckind = "config"
                    else:
                        continue
                    if rel in seen:
                        continue
                    seen.add(rel)
                    if existing.get(rel) == (st.st_mtime_ns, st.st_size, ckind):
                        continue
                    try:
                        raw_b = fp_res.read_bytes()
                        txt = raw_b.decode("utf-8", errors="replace")
                    except OSError:
                        skipped += 1
                        continue
                    fsha = hashlib.sha256(raw_b).hexdigest()
                    sha_manifest[rel] = fsha
                    if rel in existing:
                        to_delete_batch.append(rel)
                    c_info = extract_fn(rel, txt) if ckind == "code" else {}
                    syms = c_info.get("symbols") or []
                    files_rows.append((rel, ckind, ext.lstrip("."), "", st.st_mtime_ns, st.st_size, fsha, 1, len(txt.splitlines()), ""))
                    for s in syms:
                        nm = str(s.get("name") or "")
                        symbols_rows.append((
                            rel,
                            nm.split(".")[-1],
                            nm,
                            str(s.get("kind") or "sym"),
                            int(s.get("line", 1)),
                            int(s.get("end_line") or s.get("line", 1)),
                            S.redact_secrets(str(s.get("signature") or ""))[:200],
                            "",
                            1,
                            "[]",
                            "[]",
                        ))
                    for ch in chunk_text_for_db(rel, ckind, txt, symbols=syms if ckind == "code" else None):
                        f_p, c_kind, red_title, red_sym, sl, el, red_body, sym_split, norm_file = _prepare_chunk_fields(
                            file=rel,
                            kind=ckind,
                            title=ch["title"],
                            symbol=ch["symbol"],
                            start_line=ch["start_line"],
                            end_line=ch["end_line"],
                            raw_text=ch["text"],
                        )
                        chunk_id = next_cid
                        next_cid += 1
                        chunks_rows.append((chunk_id, f_p, c_kind, red_title, red_sym, sl, el, red_body, sym_split))
                        if fts_on:
                            fts_rows.append((chunk_id, red_sym, sym_split, red_title, norm_file, red_body))
                    updated += 1
                    if len(files_rows) >= batch_file_limit:
                        if to_delete_batch:
                            _delete_files_rows(conn, to_delete_batch, fts_on)
                            to_delete_batch.clear()
                        _flush_ingestion_batch(conn, fts_on, files_rows, symbols_rows, chunks_rows, fts_rows)

            if to_delete_batch:
                _delete_files_rows(conn, to_delete_batch, fts_on)
                to_delete_batch.clear()
            _flush_ingestion_batch(conn, fts_on, files_rows, symbols_rows, chunks_rows, fts_rows)

            dead = sorted(set(existing.keys()) - seen)
            if dead:
                _delete_files_rows(conn, dead, fts_on)

            now_utc = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
            tree_hash = hashlib.sha256("\n".join(f"{r['sha256']}  {r['path']}" for r in conn.execute("SELECT path, sha256 FROM files ORDER BY path")).encode("utf-8")).hexdigest()
            meta_kv = {
                "corpus_name": slug,
                "source_dir": str(src_dir),
                "license_spdx": spdx,
                "license_class": lic_class,
                "license_override": "1" if (allow_license and lic_class in ("copyleft", "unknown")) else "0",
                "built_at_utc": now_utc,
                "sha256_tree": tree_hash,
            }
            conn.executemany("INSERT OR REPLACE INTO meta(k, v) VALUES(?, ?)", list(meta_kv.items()))

        file_cnt = conn.execute("SELECT COUNT(*) FROM files").fetchone()[0]
        chunk_cnt = conn.execute("SELECT COUNT(*) FROM chunks").fetchone()[0]
    finally:
        conn.close()
    return 0, {
        "schema_version": DB_SCHEMA_VERSION,
        "corpus_name": slug,
        "source_dir": str(src_dir),
        "license_spdx": spdx,
        "license_class": lic_class,
        "license_override": bool(allow_license and lic_class in ("copyleft", "unknown")),
        "built_at_utc": meta_kv["built_at_utc"],
        "sha256_tree": meta_kv["sha256_tree"],
        "file_count": file_cnt,
        "chunk_count": chunk_cnt,
        "updated_files": updated,
        "skipped_files": skipped,
        "cache": dbp.as_posix(),
    }

def corpus_list_db() -> list[dict]:
    vdir = Path("verify/logs")
    items: list[dict] = []
    if not vdir.is_dir():
        return items
    for p in sorted(vdir.glob("code-index-corpus-*.db")):
        if not p.is_file():
            continue
        conn = None
        try:
            conn = open_db(p, create=False, read_only=True)
            meta = {r["k"]: r["v"] for r in conn.execute("SELECT k, v FROM meta").fetchall()}
            fcnt = conn.execute("SELECT COUNT(*) FROM files").fetchone()[0]
            ccnt = conn.execute("SELECT COUNT(*) FROM chunks").fetchone()[0]
            items.append({
                "name": meta.get("corpus_name") or p.stem.removeprefix("code-index-corpus-"),
                "source_dir": meta.get("source_dir", ""),
                "license_spdx": meta.get("license_spdx", "unknown"),
                "license_class": meta.get("license_class", "unknown"),
                "license_override": meta.get("license_override") == "1",
                "files": int(fcnt),
                "chunks": int(ccnt),
                "built_at_utc": meta.get("built_at_utc", ""),
                "sha256_tree": meta.get("sha256_tree", ""),
                "cache": p.as_posix(),
            })
        except Exception:
            continue
        finally:
            if conn is not None:
                with contextlib.suppress(sqlite3.Error):
                    conn.close()
    return items

def corpus_search_db(slug: str, query: str, *, kind: str = "all", file_glob: str = "", top_n: int = 10, context_lines: int = 2) -> tuple[int, dict]:
    if not CORPUS_SLUG_RE.fullmatch(slug):
        return 2, {"error": f"invalid corpus name '{slug}'"}
    dbp = corpus_db_path(slug)
    if not dbp.is_file():
        return 4, {"error": f"NOT FOUND: reference corpus '{slug}' not indexed."}
    conn = open_db(dbp, create=False, read_only=True)
    try:
        meta = {r["k"]: r["v"] for r in conn.execute("SELECT k, v FROM meta").fetchall()}
        src_root = Path(meta.get("source_dir") or ".")
        res = search_db(dbp, query, kind=kind, file_glob=file_glob, top_n=top_n, context_lines=context_lines, root_dir=src_root, enable_literal_floor=False, conn=conn)
    finally:
        with contextlib.suppress(sqlite3.Error):
            conn.close()
    # 30-day Reference-Coding staleness check (PLAYBOOK.md §2.9)
    stale_warn = ""
    raw_ts = meta.get("built_at_utc", "")
    if raw_ts:
        try:
            dt = datetime.datetime.fromisoformat(raw_ts.replace("Z", "+00:00"))
            age_d = (datetime.datetime.now(datetime.timezone.utc) - dt).total_seconds() / 86400.0
            if age_d > 30.0:
                stale_warn = f"WARN: reference corpus '{slug}' is {age_d:.1f}d old (> 30d PLAYBOOK §2.9 cap); run code-index corpus refresh {slug}."
        except ValueError:
            stale_warn = ""
    res["corpus"] = slug
    res["license_spdx"] = meta.get("license_spdx", "unknown")
    res["license_class"] = meta.get("license_class", "unknown")
    res["staleness_warning"] = stale_warn or None
    return (0 if res["results"] else 4), res

def corpus_remove_db(slug: str) -> int:
    if not CORPUS_SLUG_RE.fullmatch(slug):
        return 2
    dbp = corpus_db_path(slug)
    if not dbp.is_file():
        return 4
    for suf in ("", "-wal", "-shm"):
        p = Path(str(dbp) + suf)
        try:
            p.unlink(missing_ok=True)
        except OSError:
            continue
    return 0
