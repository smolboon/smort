#!/usr/bin/env python3
"""Zero-dependency offline visualization helpers for smort:
- CSP-hardened, zero-CDN interactive HTML5 Canvas 2D codebase & verification-truth explorer
- Auto-generated Mermaid flowchart TD diagrams (constituent or Louvain community graphs)
- Topological "Start Here" onboarding reading order (entrypoints -> L0 contracts -> core hubs).
Internal helper imported by code-index and project-map."""
from __future__ import annotations
import contextlib, html, json, math, os, re, sqlite3, sys
from collections import defaultdict
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
import _smort_lib as S
import _smort_graph as G

BADGE_COLORS = {
    "WORKING": "#22c55e",
    "STALE": "#f59e0b",
    "DEGRADED": "#ef4444",
    "IN-PROGRESS": "#3b82f6",
    "LACKING": "#64748b",
    "UNMAPPED": "#94a3b8",
}

def _redact_obj(obj: object) -> object:
    """Recursively redact secrets in strings before JSON serialization so secrets cannot corrupt JSON syntax."""
    if isinstance(obj, str):
        return S.redact_secrets(obj)
    if isinstance(obj, dict):
        return {(_redact_obj(k) if isinstance(k, str) else k): _redact_obj(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_redact_obj(v) for v in obj]
    if isinstance(obj, tuple):
        return [_redact_obj(v) for v in obj]
    return obj

def _safe_json_for_script(obj: object) -> str:
    """Serialize JSON safely for embedding inside <script type='application/json'> (prevents </script> breakout & redacts secrets)."""
    raw = json.dumps(_redact_obj(obj), separators=(",", ":"))
    return (
        raw.replace("<", "\\u003c")
        .replace(">", "\\u003e")
        .replace("&", "\\u0026")
        .replace("\u2028", "\\u2028")
        .replace("\u2029", "\\u2029")
    )

def compute_start_here_order(conn: sqlite3.Connection, freshness: dict[str, dict] | None = None, limit: int = 12) -> list[dict]:
    """Compute a narrative onboarding reading order: (1) Entrypoints, (2) Core Hubs/Contracts, (3) Needs Attention."""
    fresh = freshness or {}
    code_rows = conn.execute("SELECT id, path, community_id, meta_json FROM nodes WHERE node_type = 'code' ORDER BY path").fetchall()
    if not code_rows:
        return []
    indeg: dict[str, int] = defaultdict(int)
    outdeg: dict[str, int] = defaultdict(int)
    for e in conn.execute("SELECT src, dst FROM edges WHERE rel = 'imports'").fetchall():
        outdeg[e["src"]] += 1
        indeg[e["dst"]] += 1

    entries, hubs, attention = [], [], []
    for r in code_rows:
        nid, fp = r["id"], r["path"]
        meta = json.loads(r["meta_json"] or "{}")
        cid = meta.get("constituent") or ""
        badge = fresh.get(cid, {}).get("truth_badge", "UNMAPPED") if cid else "UNMAPPED"
        idg, odg = indeg.get(nid, 0), outdeg.get(nid, 0)
        stem = Path(fp).stem.lower()
        item = {"file": fp, "constituent": cid or "unowned", "badge": badge, "indeg": idg, "outdeg": odg, "loc": int(meta.get("loc") or 0)}
        if badge in ("DEGRADED", "STALE"):
            attention.append({**item, "role": f"Needs Attention ({badge})"})
        if (odg > 0 and idg == 0) or stem in ("main", "cli", "app", "server", "index", "routes", "router"):
            entries.append({**item, "role": "Entrypoint / Orchestrator"})
        if idg > 0:
            hubs.append({**item, "role": "Core Hub / Contract"})

    entries.sort(key=lambda x: (-x["outdeg"], x["file"]))
    hubs.sort(key=lambda x: (-x["indeg"], x["file"]))
    attention.sort(key=lambda x: (0 if x["badge"] == "DEGRADED" else 1, -x["indeg"], x["file"]))

    picked: list[dict] = []
    seen: set[str] = set()
    for bucket in (entries[:4], hubs[:5], attention[:3]):
        for it in bucket:
            if it["file"] not in seen and len(picked) < limit:
                seen.add(it["file"])
                picked.append(it)
    if len(picked) < limit:
        for r in code_rows:
            if r["path"] not in seen and len(picked) < limit:
                meta = json.loads(r["meta_json"] or "{}")
                cid = meta.get("constituent") or ""
                badge = fresh.get(cid, {}).get("truth_badge", "UNMAPPED") if cid else "UNMAPPED"
                seen.add(r["path"])
                picked.append({"file": r["path"], "constituent": cid or "unowned", "badge": badge, "indeg": indeg.get(r["id"], 0), "outdeg": outdeg.get(r["id"], 0), "loc": int(meta.get("loc") or 0), "role": "Module"})
    return picked

def _mermaid_id(raw: str) -> str:
    return "N_" + re.sub(r"[^A-Za-z0-9_]", "_", raw)

def _mermaid_label(raw: str, max_len: int = 56) -> str:
    """Sanitize and redact Mermaid node label text to prevent fence breakout or HTML/syntax injection."""
    clean = S.redact_secrets(str(raw or ""))
    clean = re.sub(r"[\r\n\t]+", " ", clean)
    clean = re.sub(r'["\[\]`<>|{}]', "", clean).strip()
    return clean[:max_len] or "node"

def render_mermaid_architecture(conn: sqlite3.Connection | None = None, freshness: dict[str, dict] | None = None) -> str:
    """Emit a Mermaid flowchart TD showing constituents (or Louvain communities) colored by live verification truth."""
    fresh = freshness or {}
    lines = ["```mermaid", "flowchart TD"]
    lines += [
        "    classDef working fill:#14532d,stroke:#22c55e,color:#f0fdf4",
        "    classDef stale fill:#78350f,stroke:#f59e0b,color:#fffbeb",
        "    classDef degraded fill:#7f1d1d,stroke:#ef4444,color:#fef2f2",
        "    classDef inprog fill:#1e3a8a,stroke:#3b82f6,color:#eff6ff",
        "    classDef lacking fill:#1e293b,stroke:#64748b,color:#f1f5f9",
    ]
    cls_map = {"WORKING": "working", "STALE": "stale", "DEGRADED": "degraded", "IN-PROGRESS": "inprog", "LACKING": "lacking"}

    if fresh:
        for cid in sorted(fresh):
            info = fresh[cid]
            mid = _mermaid_id(cid)
            lbl = _mermaid_label(f"{cid}: {info.get('name', cid)} [{info.get('truth_badge', 'LACKING')}]")
            lines.append(f'    {mid}["{lbl}"]:::{cls_map.get(info.get("truth_badge", "LACKING"), "lacking")}')
        if conn is not None:
            for e in conn.execute("SELECT DISTINCT src, dst FROM edges WHERE rel = 'map_edge' ORDER BY src, dst").fetchall():
                u, v = e["src"].removeprefix("const:"), e["dst"].removeprefix("const:")
                if u in fresh and v in fresh:
                    lines.append(f"    {_mermaid_id(u)} --> {_mermaid_id(v)}")
    elif conn is not None:
        comms = conn.execute("SELECT community_id, label, node_count, cohesion FROM communities ORDER BY community_id LIMIT 20").fetchall()
        c_ids = {r["community_id"] for r in comms}
        for r in comms:
            lbl = _mermaid_label(f"C{r['community_id']}: {r['label']} ({r['node_count']}f, coh={r['cohesion']})")
            lines.append(f'    C{r["community_id"]}["{lbl}"]:::inprog')
        node_c = {r["id"]: r["community_id"] for r in conn.execute("SELECT id, community_id FROM nodes WHERE node_type = 'code'").fetchall()}
        c_edges: set[tuple[int, int]] = set()
        for e in conn.execute("SELECT src, dst FROM edges WHERE rel = 'imports'").fetchall():
            cu, cv = node_c.get(e["src"], -1), node_c.get(e["dst"], -1)
            if cu in c_ids and cv in c_ids and cu != cv:
                c_edges.add((cu, cv))
        for cu, cv in sorted(c_edges)[:40]:
            lines.append(f"    C{cu} --> C{cv}")
    lines.append("```")
    return "\n".join(lines)

def _compute_packed_layout(nodes: list[dict], communities: list[dict]) -> None:
    """Deterministic Python-precomputed community-packed 2D coordinates (zero browser physics freeze)."""
    if not nodes:
        return
    by_comm: dict[int, list[dict]] = defaultdict(list)
    for n in nodes:
        raw_c = n.get("community")
        cid = int(raw_c) if raw_c is not None else -1
        by_comm[cid].append(n)
    comm_order = sorted(by_comm.keys(), key=lambda c: (-len(by_comm[c]), c))
    golden = 2.399963229728653
    max_r = max((38.0 * math.sqrt(max(1, len(by_comm[c]) - 1)) + 48.0) for c in comm_order)
    ring_step = max(240.0, max_r * 1.15)
    for ci, cid in enumerate(comm_order):
        members = sorted(by_comm[cid], key=lambda x: (-x.get("deg", 0), x["path"]))
        if len(comm_order) == 1 or ci == 0:
            cx, cy = 0.0, 0.0
        else:
            dist = ring_step * math.sqrt(ci)
            cx = math.cos(ci * golden) * dist
            cy = math.sin(ci * golden) * dist
        for mi, m in enumerate(members):
            if mi == 0:
                m["x"], m["y"] = round(cx, 1), round(cy, 1)
            else:
                r = 38.0 * math.sqrt(mi)
                ang = mi * golden
                m["x"] = round(cx + math.cos(ang) * r, 1)
                m["y"] = round(cy + math.sin(ang) * r, 1)

def render_offline_html_explorer(
    conn: sqlite3.Connection,
    *,
    title: str = "smort Living Codebase Explorer",
    appendix_data: dict | None = None,
    struct_data: dict | None = None,
) -> str:
    """Emit a 100% self-contained, zero-CDN, CSP-hardened HTML5 Canvas 2D interactive codebase explorer
    fusing Louvain clusters, hubs/bridges, symbols, cross-artifact ADRs/tasks/findings/lessons, and
    smort's live verification truth badges (WORKING / STALE / DEGRADED / IN-PROGRESS / LACKING)."""
    freshness = (appendix_data or {}).get("constituents") or {}
    summary_app = (appendix_data or {}).get("summary") or {}
    struct = struct_data or {}

    code_rows = conn.execute("SELECT id, path, label, community_id, meta_json FROM nodes WHERE node_type = 'code' ORDER BY path").fetchall()
    node_ids = {r["id"] for r in code_rows}
    indeg: dict[str, int] = defaultdict(int)
    outdeg: dict[str, int] = defaultdict(int)
    edges_out: list[dict] = []
    for e in conn.execute("SELECT src, dst, rel, confidence FROM edges WHERE rel IN ('imports', 'calls')").fetchall():
        if e["src"] in node_ids and e["dst"] in node_ids and e["src"] != e["dst"]:
            outdeg[e["src"]] += 1
            indeg[e["dst"]] += 1
            if len(edges_out) < 4000:
                edges_out.append({"s": e["src"].removeprefix("file:"), "t": e["dst"].removeprefix("file:"), "r": e["rel"], "c": e["confidence"]})

    # Pre-fetch per-file symbols & cross-artifact badges
    syms_by_file: dict[str, list[str]] = defaultdict(list)
    for s in conn.execute("SELECT file, qualname, kind, line, signature FROM symbols ORDER BY file, line").fetchall():
        if len(syms_by_file[s["file"]]) < 12:
            sig = f" — {s['signature']}" if s["signature"] else ""
            syms_by_file[s["file"]].append(S.redact_secrets(f"L{s['line']} [{s['kind']}] {s['qualname']}{sig}")[:120])

    extra_by_file: dict[str, dict[str, list[str]]] = defaultdict(lambda: {"adrs": [], "tasks": [], "findings": [], "lessons": [], "tests": []})
    for e in conn.execute("""
        SELECT e.src, e.dst, e.rel, ns.node_type AS st, ns.label AS sl, nd.node_type AS dt, nd.label AS dl
        FROM edges e
        LEFT JOIN nodes ns ON ns.id = e.src
        LEFT JOIN nodes nd ON nd.id = e.dst
        WHERE e.rel IN ('governs', 'touches', 'finding_on', 'lesson_for', 'tests')
    """).fetchall():
        for fnid, otype, olabel in ((e["dst"], e["st"], e["sl"]), (e["src"], e["dt"], e["dl"])):
            if fnid and fnid.startswith("file:"):
                fp = fnid.removeprefix("file:")
                bucket = {"adr": "adrs", "task": "tasks", "finding": "findings", "lesson": "lessons", "test": "tests"}.get(otype or "")
                if bucket and olabel and len(extra_by_file[fp][bucket]) < 8:
                    clean_l = S.redact_secrets(olabel)[:100]
                    if clean_l not in extra_by_file[fp][bucket]:
                        extra_by_file[fp][bucket].append(clean_l)

    nodes_out: list[dict] = []
    for r in code_rows:
        fp = r["path"]
        meta = json.loads(r["meta_json"] or "{}")
        cid = meta.get("constituent") or ""
        f_info = freshness.get(cid) or {}
        badge = f_info.get("truth_badge", "UNMAPPED")
        ex = extra_by_file[fp]
        nodes_out.append({
            "path": fp,
            "label": Path(fp).name,
            "lang": meta.get("lang") or Path(fp).suffix.lstrip(".").lower(),
            "loc": int(meta.get("loc") or 0),
            "constituent": cid or "unowned",
            "community": int(r["community_id"]),
            "badge": badge,
            "reason": S.redact_secrets(str(f_info.get("reason") or "no constituent mapping"))[:140],
            "indeg": indeg.get(r["id"], 0),
            "outdeg": outdeg.get(r["id"], 0),
            "deg": indeg.get(r["id"], 0) + outdeg.get(r["id"], 0),
            "symbols": syms_by_file.get(fp, []),
            "adrs": ex["adrs"],
            "tasks": ex["tasks"],
            "findings": ex["findings"],
            "lessons": ex["lessons"],
            "tests": ex["tests"],
        })

    comms = [
        {"id": r["community_id"], "label": r["label"], "count": r["node_count"], "cohesion": r["cohesion"], "hub": r["hub_node"]}
        for r in conn.execute("SELECT * FROM communities ORDER BY community_id").fetchall()
    ]
    _compute_packed_layout(nodes_out, comms)
    start_here = compute_start_here_order(conn, freshness, limit=10)
    skipped_cnt = conn.execute("SELECT COUNT(*) FROM files WHERE skipped_reason != ''").fetchone()[0]

    payload = {
        "nodes": nodes_out,
        "edges": edges_out,
        "communities": comms,
        "start_here": start_here,
        "articulation_points": (struct.get("articulation_points") or [])[:15],
        "surprising_edges": (struct.get("surprising_edges") or [])[:10],
        "skipped_files": skipped_cnt,
        "colors": BADGE_COLORS,
    }
    safe_title = html.escape(S.redact_secrets(title))
    safe_payload = _safe_json_for_script(payload)
    w_cnt = summary_app.get("working", 0)
    t_cnt = summary_app.get("constituents_total", len(freshness))
    st_cnt = summary_app.get("stale", 0)
    dg_cnt = summary_app.get("degraded", 0)
    lk_cnt = summary_app.get("lacking", 0)

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; img-src data:;">
<title>{safe_title}</title>
<style>
:root{{--bg:#0f172a;--panel:#1e293b;--surface:#0b1220;--border:#334155;--text:#e2e8f0;--heading:#cbd5e1;--muted:#94a3b8;--accent:#38bdf8;--pill-active-bg:#0c4a6e;--pill-active-fg:#e0f2fe;--code-bg:#0f172a;--link:#38bdf8;--up:#f59e0b;--down:#38bdf8;}}
[data-theme="light"]{{--bg:#f8fafc;--panel:#ffffff;--surface:#f1f5f9;--border:#cbd5e1;--text:#0f172a;--heading:#1e293b;--muted:#475569;--accent:#0284c7;--pill-active-bg:#e0f2fe;--pill-active-fg:#0369a1;--code-bg:#e2e8f0;--link:#0369a1;--up:#d97706;--down:#0284c7;}}
*{{box-sizing:border-box;}}
body{{margin:0;font-family:ui-sans-serif,system-ui,-apple-system,sans-serif;background:var(--bg);color:var(--text);display:flex;flex-direction:column;height:100vh;overflow:hidden;}}
header{{padding:10px 16px;background:var(--panel);border-bottom:1px solid var(--border);display:flex;flex-wrap:wrap;gap:12px;align-items:center;justify-content:space-between;}}
header h1{{margin:0;font-size:15px;font-weight:600;}}
.pills{{display:flex;gap:6px;flex-wrap:wrap;font-size:12px;}}
.pill{{padding:3px 8px;border-radius:999px;background:var(--surface);border:1px solid var(--border);cursor:pointer;color:var(--text);}}
.pill.active{{border-color:var(--accent);background:var(--pill-active-bg);color:var(--pill-active-fg);}}
.controls{{display:flex;gap:8px;align-items:center;flex-wrap:wrap;}}
input[type=search]{{background:var(--surface);color:var(--text);border:1px solid var(--border);border-radius:6px;padding:5px 10px;font-size:12px;width:220px;}}
main{{flex:1;display:flex;min-height:0;}}
#stage{{flex:1;position:relative;overflow:hidden;background:var(--surface);}}
canvas{{width:100%;height:100%;display:block;cursor:grab;background:var(--surface);}}
canvas:active{{cursor:grabbing;}}
aside{{width:360px;background:var(--panel);border-left:1px solid var(--border);padding:14px;overflow-y:auto;font-size:12px;line-height:1.5;}}
h2{{font-size:13px;margin:12px 0 6px;color:var(--heading);border-bottom:1px solid var(--border);padding-bottom:3px;}}
code{{background:var(--code-bg);padding:1px 4px;border-radius:4px;font-size:11px;color:var(--text);}}
.badge{{display:inline-block;padding:1px 6px;border-radius:4px;font-weight:600;font-size:11px;color:#0f172a;}}
ul{{margin:4px 0;padding-left:16px;}}
.muted{{color:var(--muted);}}
.dot{{display:inline-block;width:8px;height:8px;border-radius:50%;margin-right:6px;vertical-align:middle;}}
.navlist{{list-style:none;padding-left:0;margin:4px 0;}}
.navlist li{{margin:2px 0;}}
.nlink{{background:none;border:none;padding:2px 4px;margin:0;color:var(--link);cursor:pointer;text-align:left;border-radius:4px;font:inherit;max-width:100%;word-break:break-all;}}
.nlink:hover{{text-decoration:underline;background:var(--surface);}}
.nlink code{{color:inherit;background:var(--code-bg);}}
</style>
</head>
<body>
<header>
  <h1>{safe_title}</h1>
  <div class="pills" id="filters">
    <button class="pill active" data-b="ALL">All ({len(nodes_out)} files)</button>
    <button class="pill" data-b="WORKING">Working ({w_cnt}/{t_cnt})</button>
    <button class="pill" data-b="STALE">Stale ({st_cnt})</button>
    <button class="pill" data-b="DEGRADED">Degraded ({dg_cnt})</button>
    <button class="pill" data-b="IN-PROGRESS">In-Progress</button>
    <button class="pill" data-b="LACKING">Lacking ({lk_cnt})</button>
  </div>
  <div class="controls">
    <input id="q" type="search" placeholder="Filter file, symbol, ADR...">
    <button class="pill" id="reset" type="button">Reset View</button>
    <button class="pill" id="theme-btn" type="button" title="Toggle light/dark theme">Light</button>
  </div>
</header>
<main>
  <div id="stage"><canvas id="cv"></canvas></div>
  <aside id="inspector"></aside>
</main>
<script type="application/json" id="smort-graph-data">{safe_payload}</script>
<script>
(function(){{
  const D = JSON.parse(document.getElementById('smort-graph-data').textContent);
  const cv = document.getElementById('cv'), ctx = cv.getContext('2d');
  const insp = document.getElementById('inspector'), qEl = document.getElementById('q');
  const rootEl = document.documentElement, themeBtn = document.getElementById('theme-btn');
  const nodeMap = new Map(D.nodes.map(n => [n.path, n]));
  const upMap = new Map(), downMap = new Map(), seenPairs = new Set();
  for (const n of D.nodes){{ upMap.set(n.path, []); downMap.set(n.path, []); }}
  for (const e of D.edges){{
    if (!nodeMap.has(e.s) || !nodeMap.has(e.t) || e.s === e.t) continue;
    const pk = e.s + '\\u0000' + e.t;
    if (seenPairs.has(pk)) continue;
    seenPairs.add(pk);
    upMap.get(e.s).push(e.t);
    downMap.get(e.t).push(e.s);
  }}
  for (const arr of upMap.values()) arr.sort();
  for (const arr of downMap.values()) arr.sort();
  let scale = 1, ox = 0, oy = 0, drag = false, moved = false, lx = 0, ly = 0, selected = null, filterB = 'ALL', query = '';
  let isLight = !!(window.matchMedia && window.matchMedia('(prefers-color-scheme: light)').matches);
  const hasOwn = Object.prototype.hasOwnProperty;

  function esc(s){{ return String(s ?? '').replace(/[&<>"']/g, c => ({{'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}}[c])); }}
  function colorFor(b){{ return hasOwn.call(D.colors, b) ? D.colors[b] : '#94a3b8'; }}
  function nodeRadius(n){{ return Math.min(16, 5 + Math.sqrt((n.deg || 0) + 1) * 2.1); }}
  function themePalette(){{
    return isLight
      ? {{ bg:'#f1f5f9', edge:'rgba(100,116,139,0.30)', edgeDim:'rgba(100,116,139,0.09)', label:'#0f172a', empty:'#475569', selRing:'#0f172a', up:'#f59e0b', down:'#38bdf8' }}
      : {{ bg:'#0b1220', edge:'rgba(148,163,184,0.24)', edgeDim:'rgba(148,163,184,0.08)', label:'#e2e8f0', empty:'#94a3b8', selRing:'#f8fafc', up:'#f59e0b', down:'#38bdf8' }};
  }}
  function applyTheme(light){{
    isLight = !!light;
    if (isLight) rootEl.setAttribute('data-theme', 'light');
    else rootEl.removeAttribute('data-theme');
    if (themeBtn){{
      themeBtn.textContent = isLight ? 'Dark' : 'Light';
      themeBtn.setAttribute('aria-pressed', isLight ? 'true' : 'false');
    }}
    if (cv.width > 0 && cv.height > 0) draw();
  }}
  function fit(){{
    const r = cv.parentElement.getBoundingClientRect();
    if (r.width < 10 || r.height < 10) return;
    const dpr = window.devicePixelRatio || 1;
    const cw = Math.max(300, r.width), ch = Math.max(200, r.height);
    cv.width = Math.round(cw * dpr);
    cv.height = Math.round(ch * dpr);
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    if (!D.nodes.length){{ scale = 1; ox = cw / 2; oy = ch / 2; draw(); return; }}
    let minX=1e9,maxX=-1e9,minY=1e9,maxY=-1e9;
    for (const n of D.nodes){{ if(n.x<minX)minX=n.x; if(n.x>maxX)maxX=n.x; if(n.y<minY)minY=n.y; if(n.y>maxY)maxY=n.y; }}
    const w = Math.max(120, maxX - minX + 120), h = Math.max(120, maxY - minY + 120);
    scale = Math.max(0.05, Math.min(cw / w, ch / h, 1.8));
    ox = cw / 2 - ((minX + maxX) / 2) * scale;
    oy = ch / 2 - ((minY + maxY) / 2) * scale;
    draw();
  }}
  function visible(n){{
    if (filterB !== 'ALL' && n.badge !== filterB) return false;
    if (!query) return true;
    const hay = (n.path + ' ' + n.constituent + ' ' + n.symbols.join(' ') + ' ' + n.adrs.join(' ')).toLowerCase();
    return hay.includes(query);
  }}
  function drawArrow(a, b, color){{
    const dx = b.x - a.x, dy = b.y - a.y, dist = Math.hypot(dx, dy);
    if (dist < 1e-3) return;
    const ux = dx / dist, uy = dy / dist;
    const rA = nodeRadius(a), rB = nodeRadius(b);
    const sx = a.x + ux * rA, sy = a.y + uy * rA;
    const tipX = b.x - ux * (rB + 2 / scale), tipY = b.y - uy * (rB + 2 / scale);
    if (Math.hypot(tipX - sx, tipY - sy) < 2 / scale) return;
    const headLen = Math.min(12 / scale, Math.max(6 / scale, dist * 0.18));
    const ang = Math.atan2(dy, dx);
    ctx.strokeStyle = color;
    ctx.lineWidth = 2 / scale;
    ctx.beginPath(); ctx.moveTo(sx, sy); ctx.lineTo(tipX, tipY); ctx.stroke();
    ctx.fillStyle = color;
    ctx.beginPath();
    ctx.moveTo(tipX, tipY);
    ctx.lineTo(tipX - headLen * Math.cos(ang - 0.42), tipY - headLen * Math.sin(ang - 0.42));
    ctx.lineTo(tipX - headLen * Math.cos(ang + 0.42), tipY - headLen * Math.sin(ang + 0.42));
    ctx.closePath();
    ctx.fill();
  }}
  function draw(){{
    const dpr = window.devicePixelRatio || 1;
    const w = cv.width / dpr, h = cv.height / dpr;
    const pal = themePalette();
    ctx.clearRect(0, 0, w, h);
    ctx.fillStyle = pal.bg;
    ctx.fillRect(0, 0, w, h);
    if (!D.nodes.length){{
      ctx.fillStyle = pal.empty; ctx.font = '13px ui-sans-serif,sans-serif'; ctx.textAlign = 'center';
      ctx.fillText('No indexed code nodes to display.', w / 2, h / 2);
      ctx.textAlign = 'start';
      return;
    }}
    const upSet = selected ? new Set(upMap.get(selected.path) || []) : null;
    const downSet = selected ? new Set(downMap.get(selected.path) || []) : null;
    ctx.save(); ctx.translate(ox, oy); ctx.scale(scale, scale);
    ctx.lineWidth = 1 / scale;
    const hiUp = [], hiDown = [];
    for (const e of D.edges){{
      const a = nodeMap.get(e.s), b = nodeMap.get(e.t);
      if (!a || !b || !visible(a) || !visible(b)) continue;
      if (selected && selected.path === a.path){{ hiUp.push([a, b]); continue; }}
      if (selected && selected.path === b.path){{ hiDown.push([a, b]); continue; }}
      ctx.strokeStyle = selected ? pal.edgeDim : pal.edge;
      ctx.beginPath(); ctx.moveTo(a.x, a.y); ctx.lineTo(b.x, b.y); ctx.stroke();
    }}
    for (const pair of hiUp) drawArrow(pair[0], pair[1], pal.up);
    for (const pair of hiDown) drawArrow(pair[0], pair[1], pal.down);
    for (const n of D.nodes){{
      if (!visible(n)) continue;
      const sx = n.x * scale + ox, sy = n.y * scale + oy;
      if (sx < -40 || sx > w + 40 || sy < -40 || sy > h + 40) continue;
      const rad = nodeRadius(n);
      const isSel = !!(selected && selected.path === n.path);
      const isUp = !!(upSet && upSet.has(n.path));
      const isDown = !!(downSet && downSet.has(n.path));
      ctx.globalAlpha = (!selected || isSel || isUp || isDown) ? 1.0 : 0.28;
      ctx.beginPath(); ctx.arc(n.x, n.y, rad, 0, Math.PI * 2);
      ctx.fillStyle = colorFor(n.badge); ctx.fill();
      if (isSel){{ ctx.lineWidth = 2.5 / scale; ctx.strokeStyle = pal.selRing; ctx.stroke(); }}
      else if (isDown){{ ctx.lineWidth = 2 / scale; ctx.strokeStyle = pal.down; ctx.stroke(); }}
      else if (isUp){{ ctx.lineWidth = 2 / scale; ctx.strokeStyle = pal.up; ctx.stroke(); }}
      if (scale > 0.55 || n.deg >= 3 || isSel || isUp || isDown){{
        ctx.fillStyle = pal.label; ctx.font = (11 / scale) + 'px ui-sans-serif,sans-serif';
        ctx.fillText(n.label, n.x + rad + 3 / scale, n.y + 3 / scale);
      }}
    }}
    ctx.globalAlpha = 1.0;
    ctx.restore();
  }}
  function nodeLink(p){{
    return nodeMap.has(p)
      ? '<button type="button" class="nlink" data-node="' + esc(p) + '"><code>' + esc(p) + '</code></button>'
      : '<code>' + esc(p) + '</code>';
  }}
  function focusNode(path){{
    const target = nodeMap.get(path);
    if (!target) return;
    if (!visible(target)){{
      filterB = 'ALL';
      query = '';
      if (qEl) qEl.value = '';
      document.querySelectorAll('#filters .pill').forEach(b => b.classList.toggle('active', b.dataset.b === 'ALL'));
    }}
    selected = target;
    const dpr = window.devicePixelRatio || 1;
    const w = cv.width / dpr, h = cv.height / dpr;
    if (w > 10 && h > 10 && Number.isFinite(target.x) && Number.isFinite(target.y)){{
      if (!Number.isFinite(scale) || scale < 0.65) scale = Math.max(0.65, Number.isFinite(scale) ? scale : 1);
      ox = w / 2 - target.x * scale;
      oy = h / 2 - target.y * scale;
    }}
    showNode(target);
    draw();
  }}
  function showOverview(){{
    let h = '<h2>Start Here (Reading Order)</h2><ul>';
    for (const s of D.start_here) h += '<li>' + nodeLink(s.file) + ' <span class="muted">(' + esc(s.role) + ', ' + esc(s.badge) + ')</span></li>';
    h += '</ul><h2>Louvain Communities (' + esc(D.communities.length) + ')</h2><ul>';
    for (const c of D.communities.slice(0, 12)) h += '<li><b>C' + esc(c.id) + '</b> ' + esc(c.label) + ' <span class="muted">(' + esc(c.count) + ' files, coh=' + esc(c.cohesion) + ')</span></li>';
    h += '</ul>';
    if (D.articulation_points.length){{
      h += '<h2>Bridge / Articulation Hotspots</h2><ul>' + D.articulation_points.slice(0, 8).map(p => '<li>' + nodeLink(p) + '</li>').join('') + '</ul>';
    }}
    h += '<p class="muted">Click any node to inspect upstream imports (amber), downstream blast radius (cyan), symbols, ADRs, tasks, findings &amp; verification proof. Skipped files: ' + esc(D.skipped_files) + '. Offline CSP-safe zero-CDN viewer.</p>';
    insp.innerHTML = h;
  }}
  function showNode(n){{
    if (!n){{ showOverview(); return; }}
    const col = esc(colorFor(n.badge));
    const ups = upMap.get(n.path) || [];
    const downs = downMap.get(n.path) || [];
    let h = '<h2>' + esc(n.path) + '</h2>'
      + '<span class="badge" style="background:' + col + '">' + esc(n.badge) + '</span> '
      + '<code>' + esc(n.constituent) + '</code> · C' + esc(n.community) + ' · ' + esc(n.loc) + ' LOC · in=' + esc(n.indeg) + ' out=' + esc(n.outdeg)
      + '<p class="muted">' + esc(n.reason) + '</p>';
    const navSec = (t, dotCol, arr) =>
      '<h2><span class="dot" style="background:' + dotCol + '"></span>' + esc(t) + ' (' + esc(arr.length) + ')</h2>'
      + (arr.length ? '<ul class="navlist">' + arr.map(p => '<li>' + nodeLink(p) + '</li>').join('') + '</ul>' : '<p class="muted">None</p>');
    const sec = (t, arr) => arr && arr.length ? '<h2>' + esc(t) + '</h2><ul>' + arr.map(x => '<li><code>' + esc(x) + '</code></li>').join('') + '</ul>' : '';
    h += navSec('Upstream Imports', '#f59e0b', ups)
      + navSec('Downstream Blast Radius', '#38bdf8', downs)
      + sec('Symbols', n.symbols) + sec('Governing ADRs', n.adrs) + sec('Active Tasks', n.tasks) + sec('Open Findings', n.findings) + sec('Lessons', n.lessons) + sec('Covering Tests', n.tests);
    insp.innerHTML = h;
  }}
  insp.addEventListener('click', e => {{
    const btn = e.target.closest('button.nlink[data-node]');
    if (!btn) return;
    focusNode(btn.dataset.node);
  }});
  cv.addEventListener('mousedown', e => {{ drag = true; moved = false; lx = e.clientX; ly = e.clientY; }});
  window.addEventListener('mouseup', () => drag = false);
  window.addEventListener('mousemove', e => {{ if(!drag) return; const dx = e.clientX - lx, dy = e.clientY - ly; if (Math.abs(dx) + Math.abs(dy) > 2) moved = true; ox += dx; oy += dy; lx = e.clientX; ly = e.clientY; draw(); }});
  cv.addEventListener('wheel', e => {{
    e.preventDefault();
    const f = e.deltaY < 0 ? 1.12 : 0.89;
    const nextScale = Math.max(0.05, Math.min(12, scale * f));
    const ratio = nextScale / scale;
    const r = cv.getBoundingClientRect();
    const mx = e.clientX - r.left, my = e.clientY - r.top;
    ox = mx - (mx - ox) * ratio; oy = my - (my - oy) * ratio; scale = nextScale; draw();
  }}, {{passive:false}});
  cv.addEventListener('click', e => {{
    if (moved) {{ moved = false; return; }}
    if (!D.nodes.length) return;
    const r = cv.getBoundingClientRect();
    const wx = (e.clientX - r.left - ox) / scale, wy = (e.clientY - r.top - oy) / scale;
    let best = null, bd = 24 / scale;
    for (const n of D.nodes){{ if(!visible(n)) continue; const d = Math.hypot(n.x - wx, n.y - wy); if (d < bd){{ bd = d; best = n; }} }}
    selected = best; showNode(best); draw();
  }});
  document.getElementById('filters').addEventListener('click', e => {{
    const btn = e.target.closest('button[data-b]'); if (!btn) return;
    filterB = btn.dataset.b;
    document.querySelectorAll('#filters .pill').forEach(b => b.classList.toggle('active', b === btn));
    draw();
  }});
  qEl.addEventListener('input', () => {{ query = qEl.value.trim().toLowerCase(); draw(); }});
  document.getElementById('reset').addEventListener('click', fit);
  if (themeBtn) themeBtn.addEventListener('click', () => applyTheme(!isLight));
  window.addEventListener('resize', fit);
  applyTheme(isLight);
  showOverview(); fit();
}})();
</script>
</body>
</html>
"""


def _collect_heal_dashboard_data(root_dir: Path) -> dict:
    """Safely load live CI & Prod self-healing summary, circuit breakers, open incidents, and recent timeline."""
    root_res = Path(root_dir).resolve()
    verify_dir = root_res / "verify"
    ev_dir = verify_dir / "events"
    ev_symlink_blocked = verify_dir.is_symlink() or ev_dir.is_symlink()
    ev_arg = (root_res / ".smort_no_symlink_events") if ev_symlink_blocked else ev_dir

    default_pol = S.default_heal_policy() if hasattr(S, "default_heal_policy") else {
        "ci_healing": {"mode": "observe", "breaker": {"window_minutes": 60, "max_actions": 6}},
        "prod_healing": {"mode": "observe", "cooldown_minutes": 30, "breaker": {"window_minutes": 60, "max_mitigations": 2}},
    }
    heal_sum: dict = {
        "policy_source": "default",
        "policy_errors": [],
        "ci_mode": default_pol["ci_healing"]["mode"],
        "prod_mode": default_pol["prod_healing"]["mode"],
        "ci_reruns": 0,
        "ci_fixes": 0,
        "ci_reverts": 0,
        "ci_escalations": 0,
        "ci_breaker_open": False,
        "prod_mitigations": 0,
        "prod_escalations": 0,
        "prod_breaker_open": False,
        "prod_cooldown_active": False,
        "blocked_shas": [],
        "open_repair_packets": [],
        "incidents": [],
    }
    pol = default_pol
    pol_errs: list[str] = []
    pol_src = "default"
    ci_brk: dict = {
        "breaker_open": False,
        "window_count": 0,
        "window_limit": int(default_pol["ci_healing"]["breaker"]["max_actions"]),
        "window_minutes": int(default_pol["ci_healing"]["breaker"]["window_minutes"]),
        "blocked_reasons": [],
    }
    pr_brk: dict = {
        "breaker_open": False,
        "window_count": 0,
        "window_limit": int(default_pol["prod_healing"]["breaker"]["max_mitigations"]),
        "window_minutes": int(default_pol["prod_healing"]["breaker"]["window_minutes"]),
        "cooldown_active": False,
        "cooldown_remaining_s": 0,
        "blocked_reasons": [],
    }

    if root_res.is_dir():
        prev_cwd = os.getcwd()
        changed = False
        try:
            if Path(prev_cwd).resolve() != root_res:
                os.chdir(root_res)
                changed = True
            if hasattr(S, "summarize_heal_state"):
                try:
                    heal_sum = S.summarize_heal_state(base_ref="", events_dir=ev_arg)
                except (OSError, ValueError, KeyError, TypeError):
                    heal_sum = dict(heal_sum)
            if hasattr(S, "load_heal_policy"):
                try:
                    pol, pol_errs, pol_src = S.load_heal_policy(base_ref="")
                except (OSError, ValueError, KeyError, TypeError):
                    pol, pol_errs, pol_src = default_pol, [], "default"
            if hasattr(S, "eval_circuit_breaker"):
                try:
                    ci_cfg = pol["ci_healing"]
                    pr_cfg = pol["prod_healing"]
                    ci_brk = S.eval_circuit_breaker(
                        "ci-heal",
                        window_minutes=ci_cfg["breaker"]["window_minutes"],
                        max_actions=ci_cfg["breaker"]["max_actions"],
                        action_types=("ci_rerun", "ci_healed", "ci_revert", "ci_rebased"),
                        events_dir=ev_arg,
                    )
                    pr_brk = S.eval_circuit_breaker(
                        "prod-heal",
                        window_minutes=pr_cfg["breaker"]["window_minutes"],
                        max_actions=pr_cfg["breaker"]["max_mitigations"],
                        action_types=("prod_mitigation",),
                        cooldown_minutes=pr_cfg["cooldown_minutes"],
                        events_dir=ev_arg,
                    )
                except (OSError, ValueError, KeyError, TypeError):
                    ci_brk = dict(ci_brk)
        finally:
            if changed:
                with contextlib.suppress(OSError):
                    os.chdir(prev_cwd)

    # Load open production incident dossiers safely (skipping symlinks)
    open_incidents = G.load_incident_dossiers(root_res, only_open=True)[:50]
    incidents_out = [
        {
            "id": str(inc.get("id") or "")[:80],
            "severity": str(inc.get("severity") or "unknown")[:32],
            "status": str(inc.get("status") or "open")[:32],
            "culprit_sha": str(inc.get("culprit_sha") or inc.get("blocked_sha") or "")[:64],
            "blocked_sha": str(inc.get("blocked_sha") or inc.get("culprit_sha") or "")[:64],
            "summary": str(inc.get("summary") or "")[:200],
            "path": str(inc.get("path") or "")[:140],
        }
        for inc in open_incidents
    ]

    # Collect last 30 CI & Prod healing events from verify/events/{ci-heal,prod-heal}.jsonl
    raw_events: list[tuple[str, int, dict]] = []
    seen_eids: set[str] = set()
    seq = 0
    if not ev_symlink_blocked and ev_dir.is_dir():
        for shard in ("ci-heal", "prod-heal"):
            jf = ev_dir / f"{shard}.jsonl"
            try:
                if jf.is_symlink() or not jf.is_file():
                    continue
                jf_res = jf.resolve()
                if not jf_res.is_relative_to(root_res):
                    continue
                txt = jf_res.read_text(encoding="utf-8", errors="replace")
            except OSError:
                continue
            for ln in txt.splitlines():
                s = ln.strip()
                if not s:
                    continue
                try:
                    obj = json.loads(s)
                except json.JSONDecodeError:
                    continue
                if not isinstance(obj, dict) or not obj.get("type"):
                    continue
                eid = str(obj.get("id") or "")
                if eid:
                    if eid in seen_eids:
                        continue
                    seen_eids.add(eid)
                ex = obj.get("extra") if isinstance(obj.get("extra"), dict) else {}
                sha_val = str(obj.get("sha") or ex.get("blocked_sha") or ex.get("culprit_sha") or "").strip()[:16]
                ref_val = str(obj.get("task") or obj.get("branch") or ex.get("incident_id") or "").strip()[:80]
                ts_val = str(obj.get("ts") or "")[:32]
                ok_v = obj.get("ok")
                rc_v = obj.get("rc")
                res_lbl = "ok" if ok_v is True else ("fail" if ok_v is False else (f"rc={rc_v}" if rc_v is not None else "info"))
                seq += 1
                raw_events.append((
                    ts_val,
                    seq,
                    {
                        "ts": ts_val,
                        "shard": shard,
                        "type": str(obj.get("type") or "")[:48],
                        "result": res_lbl,
                        "ok": ok_v if isinstance(ok_v, bool) else None,
                        "ref": ref_val,
                        "sha": sha_val,
                        "reason": str(obj.get("reason") or "")[:180],
                    },
                ))
    raw_events.sort(key=lambda pair: (pair[0], pair[1]))
    recent_events = [item for _, _, item in reversed(raw_events[-30:])]

    final_pol_errs = list(heal_sum.get("policy_errors") or pol_errs or [])
    final_pol_src = str(heal_sum.get("policy_source") or pol_src or "default")
    ci_open = bool(heal_sum.get("ci_breaker_open") or ci_brk.get("breaker_open"))
    prod_open = bool(heal_sum.get("prod_breaker_open") or pr_brk.get("breaker_open"))
    prod_cd = bool(heal_sum.get("prod_cooldown_active") or pr_brk.get("cooldown_active"))

    if final_pol_errs:
        heal_status, heal_color = "POLICY ERR", "#ef4444"
    elif ci_open or prod_open:
        heal_status, heal_color = "BREAKER OPEN", "#ef4444"
    elif incidents_out:
        has_sev = any(inc["severity"].lower() in ("critical", "p0", "sev0", "sev1", "high") for inc in incidents_out)
        heal_status = f"{len(incidents_out)} INCIDENT" + ("" if len(incidents_out) == 1 else "S")
        heal_color = "#ef4444" if has_sev else "#f59e0b"
    elif prod_cd:
        heal_status, heal_color = "COOLDOWN", "#f59e0b"
    else:
        heal_status, heal_color = "HEALTHY", "#22c55e"

    ci_cfg_eff = pol.get("ci_healing") or default_pol["ci_healing"]
    pr_cfg_eff = pol.get("prod_healing") or default_pol["prod_healing"]

    return _redact_obj({
        "status": heal_status,
        "status_color": heal_color,
        "policy_source": final_pol_src,
        "policy_errors": [str(e)[:200] for e in final_pol_errs[:20]],
        "ci_mode": str(heal_sum.get("ci_mode") or ci_cfg_eff.get("mode") or "observe"),
        "prod_mode": str(heal_sum.get("prod_mode") or pr_cfg_eff.get("mode") or "observe"),
        "blocked_shas": [str(x)[:64] for x in (heal_sum.get("blocked_shas") or [])[:20]],
        "open_repair_packets": [str(x)[:140] for x in (heal_sum.get("open_repair_packets") or [])[:20]],
        "ci_breaker": {
            "open": ci_open,
            "state": "OPEN" if ci_open else "CLOSED",
            "window_count": int(ci_brk.get("window_count") or 0),
            "window_limit": int(ci_brk.get("window_limit") or ci_cfg_eff["breaker"]["max_actions"]),
            "window_minutes": int(ci_brk.get("window_minutes") or ci_cfg_eff["breaker"]["window_minutes"]),
            "reruns": int(heal_sum.get("ci_reruns") or 0),
            "fixes": int(heal_sum.get("ci_fixes") or 0),
            "reverts": int(heal_sum.get("ci_reverts") or 0),
            "escalations": int(heal_sum.get("ci_escalations") or 0),
            "blocked_reasons": [str(r)[:160] for r in (ci_brk.get("blocked_reasons") or [])[:6]],
        },
        "prod_breaker": {
            "open": prod_open,
            "state": "OPEN" if prod_open else "CLOSED",
            "window_count": int(pr_brk.get("window_count") or 0),
            "window_limit": int(pr_brk.get("window_limit") or pr_cfg_eff["breaker"]["max_mitigations"]),
            "window_minutes": int(pr_brk.get("window_minutes") or pr_cfg_eff["breaker"]["window_minutes"]),
            "cooldown_active": prod_cd,
            "cooldown_remaining_s": int(pr_brk.get("cooldown_remaining_s") or 0),
            "cooldown_minutes": int(pr_cfg_eff.get("cooldown_minutes") or 15),
            "mitigations": int(heal_sum.get("prod_mitigations") or 0),
            "escalations": int(heal_sum.get("prod_escalations") or 0),
            "blocked_reasons": [str(r)[:160] for r in (pr_brk.get("blocked_reasons") or [])[:6]],
        },
        "incidents": incidents_out,
        "timeline": recent_events,
    })


def render_unified_dashboard(
    conn: sqlite3.Connection | None,
    *,
    title: str = "smort Cockpit Dashboard",
    appendix_data: dict | None = None,
    dyn_progress: dict | None = None,
    struct_data: dict | None = None,
    root_dir: Path = Path.cwd(),
) -> str:
    """Zero-CDN CSP-hardened single-file HTML5 cockpit combining Living Appendix truth,
    interactive HTML5 Canvas 2D architecture graph, filterable Task Board, Findings/Lessons,
    and Self-Healing (CI & Prod) live status."""
    app = appendix_data or S.build_codebase_appendix("", offline=True, include_symbols=False)
    freshness = app.get("constituents") or {}
    summary = app.get("summary") or {}
    struct = struct_data if struct_data is not None else (G.analyze_graph_structure(conn) if conn is not None else {})
    healing = _collect_heal_dashboard_data(Path(root_dir))

    # Collect graph nodes/edges, per-file symbols, and cross-artifact badges safely when SQLite DB is available
    nodes_out: list[dict] = []
    edges_out: list[dict] = []
    start_here: list[dict] = []
    if conn is not None:
        code_rows = conn.execute("SELECT id, path, community_id, meta_json FROM nodes WHERE node_type = 'code' ORDER BY path").fetchall()
        node_ids = {r["id"] for r in code_rows}
        indeg: dict[str, int] = defaultdict(int)
        outdeg: dict[str, int] = defaultdict(int)
        for e in conn.execute("SELECT src, dst, rel FROM edges WHERE rel IN ('imports', 'calls')").fetchall():
            if e["src"] in node_ids and e["dst"] in node_ids and e["src"] != e["dst"]:
                outdeg[e["src"]] += 1
                indeg[e["dst"]] += 1
                if len(edges_out) < 3500:
                    edges_out.append({"s": e["src"].removeprefix("file:"), "t": e["dst"].removeprefix("file:"), "r": e["rel"]})

        syms_by_file: dict[str, list[str]] = defaultdict(list)
        for s in conn.execute("SELECT file, qualname, kind, line, signature FROM symbols ORDER BY file, line").fetchall():
            if len(syms_by_file[s["file"]]) < 12:
                sig = f" — {s['signature']}" if s["signature"] else ""
                syms_by_file[s["file"]].append(S.redact_secrets(f"L{s['line']} [{s['kind']}] {s['qualname']}{sig}")[:120])

        extra_by_file: dict[str, dict[str, list[str]]] = defaultdict(lambda: {"adrs": [], "tasks": [], "findings": [], "lessons": [], "tests": []})
        extra_by_const: dict[str, dict[str, list[str]]] = defaultdict(lambda: {"adrs": [], "tasks": [], "findings": [], "lessons": [], "tests": []})
        for e in conn.execute("""
            SELECT e.src, e.dst, e.rel, ns.node_type AS st, ns.label AS sl, ns.path AS sp,
                   nd.node_type AS dt, nd.label AS dl
            FROM edges e
            LEFT JOIN nodes ns ON ns.id = e.src
            LEFT JOIN nodes nd ON nd.id = e.dst
            WHERE e.rel IN ('governs', 'touches', 'finding_on', 'lesson_for', 'tests')
        """).fetchall():
            if e["rel"] == "tests":
                dst_id = e["dst"] or ""
                test_lbl = S.redact_secrets(str(e["sp"] or e["sl"] or (e["src"] or "").removeprefix("file:")))[:100]
                if test_lbl:
                    if dst_id.startswith("file:"):
                        b = extra_by_file[dst_id.removeprefix("file:")]["tests"]
                        if len(b) < 8 and test_lbl not in b:
                            b.append(test_lbl)
                    elif dst_id.startswith("const:"):
                        b = extra_by_const[dst_id.removeprefix("const:")]["tests"]
                        if len(b) < 8 and test_lbl not in b:
                            b.append(test_lbl)
                continue
            for target_id, otype, olabel in ((e["dst"], e["st"], e["sl"]), (e["src"], e["dt"], e["dl"])):
                if not target_id:
                    continue
                bucket = {"adr": "adrs", "task": "tasks", "finding": "findings", "lesson": "lessons", "test": "tests"}.get(otype or "")
                if not bucket or not olabel:
                    continue
                clean_l = S.redact_secrets(olabel)[:100]
                if target_id.startswith("file:"):
                    b = extra_by_file[target_id.removeprefix("file:")][bucket]
                    if len(b) < 8 and clean_l not in b:
                        b.append(clean_l)
                elif target_id.startswith("const:"):
                    b = extra_by_const[target_id.removeprefix("const:")][bucket]
                    if len(b) < 8 and clean_l not in b:
                        b.append(clean_l)

        node_inputs: list[dict] = []
        for r in code_rows:
            fp = r["path"]
            meta = json.loads(r["meta_json"] or "{}")
            cid = meta.get("constituent") or ""
            tr = freshness.get(cid) or {}
            ex_f = extra_by_file[fp]
            ex_c = extra_by_const[cid] if cid else None
            merged = {
                k: list(dict.fromkeys(ex_f[k] + (ex_c[k] if ex_c else [])))[:8]
                for k in ("adrs", "tasks", "findings", "lessons", "tests")
            }
            idg = indeg.get(r["id"], 0)
            odg = outdeg.get(r["id"], 0)
            node_inputs.append({
                "path": fp,
                "label": Path(fp).name,
                "lang": meta.get("lang") or Path(fp).suffix.lstrip(".").lower(),
                "community": int(r["community_id"]),
                "constituent": cid or "unowned",
                "badge": str(tr.get("truth_badge") or "UNMAPPED"),
                "reason": S.redact_secrets(str(tr.get("reason") or "Not mapped in PROJECT-MAP.md"))[:140],
                "indeg": idg,
                "outdeg": odg,
                "deg": idg + odg,
                "loc": int(meta.get("loc") or 0),
                "symbols": syms_by_file.get(fp, []),
                "adrs": merged["adrs"],
                "tasks": merged["tasks"],
                "findings": merged["findings"],
                "lessons": merged["lessons"],
                "tests": merged["tests"],
            })
        _compute_packed_layout(node_inputs, struct.get("communities") or [])
        nodes_out = node_inputs
        start_here = compute_start_here_order(conn, freshness, limit=10)

    # Collect tasks from tasks/T-*.md
    tasks_out: list[dict] = []
    tdir = Path(root_dir) / "tasks"
    if tdir.is_dir() and not tdir.is_symlink():
        for tp in sorted(tdir.glob("T-*.md")):
            if not tp.is_file() or tp.is_symlink():
                continue
            fm = S.parse_fm(tp.read_text(encoding="utf-8", errors="replace"), require=False)
            tid = str(fm.get("id") or "").strip()
            if not tid:
                continue
            tasks_out.append({
                "id": tid,
                "title": S.redact_secrets(str(fm.get("title") or ""))[:120],
                "status": str(fm.get("status") or "ready").strip().lower(),
                "lane": str(fm.get("lane") or "general").strip(),
                "approval": str(fm.get("approval") or "A1").strip().upper(),
                "priority": str(fm.get("priority") or "P2").strip().upper(),
                "constituents": S.as_list(fm.get("constituents")),
            })

    consts_out = [
        {
            "id": cid,
            "name": S.redact_secrets(str(info.get("name") or ""))[:80],
            "badge": str(info.get("truth_badge") or "UNMAPPED"),
            "status": str(info.get("declared_status") or ""),
            "reason": S.redact_secrets(str(info.get("reason") or ""))[:160],
            "open_findings": int(info.get("open_findings") or 0),
            "flaky_tests": int(info.get("flaky_tests") or 0),
        }
        for cid, info in sorted(freshness.items())
    ]

    findings_out = [
        {
            "severity": str(f.get("severity") or "P2"),
            "task": str(f.get("task") or ""),
            "constituent": str(f.get("constituent") or ""),
            "path": S.redact_secrets(str(f.get("path") or ""))[:100],
            "evidence": S.redact_secrets(str(f.get("evidence") or ""))[:160],
        }
        for f in (app.get("open_findings") or [])[:60]
    ]
    lessons_out = [S.redact_secrets(str(x))[:180] for x in (app.get("lessons_top") or [])[:30]]
    gaps_out = [
        {
            "domain": S.redact_secrets(str(g.get("domain") or ""))[:80],
            "target": str(g.get("target") or ""),
            "verified": str(g.get("verified") or ""),
            "missing": S.redact_secrets(str(g.get("missing") or ""))[:140],
        }
        for g in (app.get("audit_gaps") or [])[:20]
    ]

    payload = {
        "title": S.redact_secrets(title),
        "summary": {
            "working": int(summary.get("working") or 0),
            "stale": int(summary.get("stale") or 0),
            "degraded": int(summary.get("degraded") or 0),
            "in_progress": int(summary.get("in_progress") or 0),
            "lacking": int(summary.get("lacking") or 0),
            "total": int(summary.get("constituents_total") or len(consts_out)),
            "tasks_total": len(tasks_out),
            "findings_total": len(findings_out),
            "heal_status": healing["status"],
            "heal_color": healing["status_color"],
            "open_incidents_total": len(healing["incidents"]),
        },
        "colors": BADGE_COLORS,
        "constituents": consts_out,
        "tasks": tasks_out,
        "findings": findings_out,
        "lessons": lessons_out,
        "audit_gaps": gaps_out,
        "healing": healing,
        "nodes": nodes_out[:1200],
        "edges": edges_out[:3500],
        "start_here": start_here,
        "articulation_points": [S.redact_secrets(str(p)) for p in (struct.get("articulation_points") or [])[:15]],
        "communities": [
            {"id": c["id"], "label": S.redact_secrets(c["label"]), "count": c["node_count"], "cohesion": c["cohesion"]}
            for c in (struct.get("communities") or [])[:40]
        ],
    }
    data_js = _safe_json_for_script(payload)
    safe_title = html.escape(S.redact_secrets(title))

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; img-src data:;">
<title>{safe_title}</title>
<style>
  :root {{ --bg:#0f172a; --panel:#1e293b; --surface:#0b1220; --line:#334155; --fg:#e2e8f0; --heading:#cbd5e1; --muted:#94a3b8; --accent:#38bdf8; --tab-active-bg:#172554; --pill-active-bg:#0c4a6e; --pill-active-fg:#e0f2fe; --code-fg:#cbd5e1; --code-bg:rgba(15,23,42,0.55); --err-bg:#450a0a; --err-fg:#fecaca; --link:#38bdf8; --up:#f59e0b; --down:#38bdf8; }}
  [data-theme="light"] {{ --bg:#f8fafc; --panel:#ffffff; --surface:#f1f5f9; --line:#cbd5e1; --fg:#0f172a; --heading:#1e293b; --muted:#475569; --accent:#0284c7; --tab-active-bg:#e0f2fe; --pill-active-bg:#e0f2fe; --pill-active-fg:#0369a1; --code-fg:#1e293b; --code-bg:#e2e8f0; --err-bg:#fef2f2; --err-fg:#991b1b; --link:#0369a1; --up:#d97706; --down:#0284c7; }}
  * {{ box-sizing:border-box; }}
  body {{ margin:0; font:13px/1.45 ui-sans-serif,system-ui,-apple-system,sans-serif; background:var(--bg); color:var(--fg); }}
  header {{ display:flex; align-items:center; justify-content:space-between; gap:12px; padding:10px 16px; background:var(--panel); border-bottom:1px solid var(--line); flex-wrap:wrap; }}
  header h1 {{ margin:0; font-size:15px; }}
  .hdr-right {{ display:flex; align-items:center; gap:8px; flex-wrap:wrap; }}
  nav {{ display:flex; gap:6px; flex-wrap:wrap; }}
  .tab {{ padding:5px 11px; border-radius:6px; border:1px solid var(--line); background:var(--surface); color:var(--fg); cursor:pointer; font-size:12px; }}
  .tab.active {{ border-color:var(--accent); color:var(--accent); background:var(--tab-active-bg); }}
  main {{ padding:16px; max-width:1280px; margin:0 auto; }}
  .kpis {{ display:grid; grid-template-columns:repeat(auto-fit,minmax(130px,1fr)); gap:10px; margin-bottom:16px; }}
  .kpi {{ background:var(--panel); border:1px solid var(--line); border-radius:8px; padding:10px 12px; }}
  .kpi .v {{ font-size:20px; font-weight:700; }}
  .kpi .l {{ font-size:11px; color:var(--muted); text-transform:uppercase; }}
  .panel {{ display:none; }}
  .panel.active {{ display:block; }}
  table {{ width:100%; border-collapse:collapse; background:var(--panel); border:1px solid var(--line); border-radius:8px; overflow:hidden; margin-bottom:16px; }}
  th, td {{ text-align:left; padding:7px 10px; border-bottom:1px solid var(--line); font-size:12px; }}
  th {{ color:var(--muted); font-size:11px; text-transform:uppercase; }}
  .badge {{ display:inline-block; padding:2px 7px; border-radius:999px; font-size:11px; font-weight:600; color:#0f172a; }}
  .muted {{ color:var(--muted); }}
  input {{ background:var(--surface); color:var(--fg); border:1px solid var(--line); border-radius:6px; padding:5px 9px; margin-bottom:10px; min-width:240px; }}
  .gtoolbar {{ display:flex; flex-wrap:wrap; gap:8px; align-items:center; justify-content:space-between; margin-bottom:10px; }}
  .pills {{ display:flex; gap:6px; flex-wrap:wrap; font-size:12px; }}
  .pill {{ padding:4px 9px; border-radius:999px; background:var(--surface); border:1px solid var(--line); cursor:pointer; color:var(--fg); font-size:12px; }}
  .pill.active {{ border-color:var(--accent); background:var(--pill-active-bg); color:var(--pill-active-fg); }}
  .gcontrols {{ display:flex; gap:8px; align-items:center; flex-wrap:wrap; }}
  .gcontrols input {{ margin-bottom:0; }}
  #gwrap {{ display:grid; grid-template-columns:1fr 340px; gap:12px; height:580px; }}
  canvas {{ width:100%; height:100%; background:var(--surface); border:1px solid var(--line); border-radius:8px; cursor:grab; }}
  canvas:active {{ cursor:grabbing; }}
  #ginsp {{ background:var(--panel); border:1px solid var(--line); border-radius:8px; padding:12px; overflow:auto; font-size:12px; }}
  #ginsp h4 {{ margin:10px 0 4px; font-size:12px; color:var(--heading); border-bottom:1px solid var(--line); padding-bottom:2px; }}
  #ginsp ul {{ margin:4px 0; padding-left:16px; }}
  .cards {{ display:grid; grid-template-columns:repeat(auto-fit,minmax(280px,1fr)); gap:12px; margin-bottom:16px; }}
  .card {{ background:var(--panel); border:1px solid var(--line); border-radius:8px; padding:12px 14px; }}
  .card h4 {{ margin:0 0 8px; font-size:13px; display:flex; align-items:center; justify-content:space-between; gap:8px; }}
  .errbox {{ background:var(--err-bg); border:1px solid #ef4444; border-radius:8px; padding:10px 12px; margin-bottom:14px; color:var(--err-fg); }}
  code {{ font-family:ui-monospace,SFMono-Regular,Menlo,monospace; font-size:11.5px; color:var(--code-fg); background:var(--code-bg); padding:1px 4px; border-radius:4px; }}
  .dot {{ display:inline-block; width:8px; height:8px; border-radius:50%; margin-right:6px; vertical-align:middle; }}
  .navlist {{ list-style:none; padding-left:0 !important; margin:4px 0; }}
  .navlist li {{ margin:2px 0; }}
  .nlink {{ background:none; border:none; padding:2px 4px; margin:0; color:var(--link); cursor:pointer; text-align:left; border-radius:4px; font:inherit; max-width:100%; word-break:break-all; }}
  .nlink:hover {{ text-decoration:underline; background:var(--surface); }}
  .nlink code {{ color:inherit; }}
</style>
</head>
<body>
<header>
  <h1>{safe_title}</h1>
  <div class="hdr-right">
    <nav id="tabs">
      <button class="tab active" data-t="overview">Living Appendix</button>
      <button class="tab" data-t="graph">Architecture Graph</button>
      <button class="tab" data-t="tasks">Tasks</button>
      <button class="tab" data-t="findings">Findings &amp; Lessons</button>
      <button class="tab" data-t="healing">Self-Healing (CI &amp; Prod)</button>
    </nav>
    <button class="pill" id="theme-btn" type="button" title="Toggle light/dark theme">Light</button>
  </div>
</header>
<main>
  <div class="kpis" id="kpis"></div>
  <section class="panel active" id="p-overview"></section>
  <section class="panel" id="p-graph">
    <div class="gtoolbar">
      <div class="pills" id="gfilters">
        <button class="pill active" data-b="ALL">All</button>
        <button class="pill" data-b="WORKING">Working</button>
        <button class="pill" data-b="STALE">Stale</button>
        <button class="pill" data-b="DEGRADED">Degraded</button>
        <button class="pill" data-b="IN-PROGRESS">In-Progress</button>
        <button class="pill" data-b="LACKING">Lacking</button>
        <button class="pill" data-b="UNMAPPED">Unmapped</button>
      </div>
      <div class="gcontrols">
        <input id="gq" type="search" placeholder="Filter file, constituent, symbol, ADR...">
        <button class="pill" id="greset" type="button">Reset View</button>
      </div>
    </div>
    <div id="gwrap"><canvas id="cv"></canvas><aside id="ginsp"></aside></div>
  </section>
  <section class="panel" id="p-tasks">
    <input id="tq" type="search" placeholder="Filter tasks by ID, status, lane, title...">
    <div id="tbox"></div>
  </section>
  <section class="panel" id="p-findings"></section>
  <section class="panel" id="p-healing"></section>
</main>
<script type="application/json" id="smort-dash-data">{data_js}</script>
<script>
(() => {{
  const D = JSON.parse(document.getElementById('smort-dash-data').textContent);
  const rootEl = document.documentElement, themeBtn = document.getElementById('theme-btn');
  let isLight = !!(window.matchMedia && window.matchMedia('(prefers-color-scheme: light)').matches);
  const hasOwn = Object.prototype.hasOwnProperty;
  const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({{'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}}[c]));
  const colorFor = b => hasOwn.call(D.colors, b) ? D.colors[b] : '#94a3b8';
  const badge = b => '<span class="badge" style="background:' + esc(colorFor(b)) + '">' + esc(b) + '</span>';
  const pillColor = (txt, bg) => '<span class="badge" style="background:' + esc(bg) + '">' + esc(txt) + '</span>';
  const S = D.summary;
  const healColor = /^#[0-9a-fA-F]{{6}}$/.test(String(S.heal_color || '')) ? S.heal_color : '#94a3b8';
  document.getElementById('kpis').innerHTML = [
    ['Working', S.working + '/' + S.total, '#22c55e'],
    ['Stale', S.stale, '#f59e0b'],
    ['Degraded', S.degraded, '#ef4444'],
    ['In Progress', S.in_progress, '#3b82f6'],
    ['Lacking', S.lacking, '#64748b'],
    ['Active Tasks', S.tasks_total, '#38bdf8'],
    ['Open Findings', S.findings_total, '#ef4444'],
    ['Heal Status', S.heal_status || 'HEALTHY', healColor]
  ].map(([l,v,c]) => '<div class="kpi"><div class="v" style="color:'+esc(c)+'">'+esc(v)+'</div><div class="l">'+esc(l)+'</div></div>').join('');

  let ov = '<h3>Constituents (' + esc(D.constituents.length) + ')</h3><table><thead><tr><th>ID</th><th>Name</th><th>Truth</th><th>Reason</th><th>Findings</th></tr></thead><tbody>';
  for (const c of D.constituents) ov += '<tr><td><code>'+esc(c.id)+'</code></td><td>'+esc(c.name)+'</td><td>'+badge(c.badge)+'</td><td class="muted">'+esc(c.reason)+'</td><td>'+esc(c.open_findings)+'</td></tr>';
  ov += '</tbody></table>';
  if (D.audit_gaps.length) {{
    ov += '<h3>Audit Domain Gaps</h3><table><thead><tr><th>Domain</th><th>Target</th><th>Verified</th><th>Missing</th></tr></thead><tbody>';
    for (const g of D.audit_gaps) ov += '<tr><td>'+esc(g.domain)+'</td><td>'+esc(g.target)+'</td><td>'+esc(g.verified)+'</td><td class="muted">'+esc(g.missing)+'</td></tr>';
    ov += '</tbody></table>';
  }}
  document.getElementById('p-overview').innerHTML = ov;

  function renderTasks(q) {{
    const ql = (q || '').toLowerCase();
    const rows = D.tasks.filter(t => !ql || (t.id+' '+t.title+' '+t.status+' '+t.lane+' '+t.approval).toLowerCase().includes(ql));
    let h = '<table><thead><tr><th>ID</th><th>Title</th><th>Status</th><th>Lane</th><th>Approval</th><th>Priority</th></tr></thead><tbody>';
    for (const t of rows) h += '<tr><td><code>'+esc(t.id)+'</code></td><td>'+esc(t.title)+'</td><td>'+esc(t.status)+'</td><td>'+esc(t.lane)+'</td><td>'+esc(t.approval)+'</td><td>'+esc(t.priority)+'</td></tr>';
    if (!rows.length) h += '<tr><td colspan="6" class="muted">No matching tasks.</td></tr>';
    document.getElementById('tbox').innerHTML = h + '</tbody></table>';
  }}
  renderTasks('');
  document.getElementById('tq').addEventListener('input', e => renderTasks(e.target.value));

  let fh = '<h3>Open Findings (' + esc(D.findings.length) + ')</h3><table><thead><tr><th>Sev</th><th>Task</th><th>Constituent</th><th>Path</th><th>Evidence</th></tr></thead><tbody>';
  for (const f of D.findings) fh += '<tr><td>'+esc(f.severity)+'</td><td><code>'+esc(f.task)+'</code></td><td><code>'+esc(f.constituent)+'</code></td><td><code>'+esc(f.path)+'</code></td><td>'+esc(f.evidence)+'</td></tr>';
  if (!D.findings.length) fh += '<tr><td colspan="5" class="muted">Zero open findings.</td></tr>';
  fh += '</tbody></table><h3>Top Lessons (' + esc(D.lessons.length) + ')</h3><ul>' + (D.lessons.map(l => '<li>'+esc(l)+'</li>').join('') || '<li class="muted">None recorded.</li>') + '</ul>';
  document.getElementById('p-findings').innerHTML = fh;

  // 5th Tab: Self-Healing (CI & Prod)
  const H = D.healing || {{}};
  const ciB = H.ci_breaker || {{}};
  const prB = H.prod_breaker || {{}};
  const modeBg = m => (m === 'full' || m === 'pr-autofix' || m === 'mitigate-reversible') ? '#22c55e' : (m === 'owner-confirm' ? '#f59e0b' : '#38bdf8');
  const brkBg = isOpen => isOpen ? '#ef4444' : '#22c55e';
  const sevBg = s => {{
    const sl = String(s || '').toLowerCase();
    if (sl === 'critical' || sl === 'p0' || sl === 'sev0' || sl === 'sev1') return '#ef4444';
    if (sl === 'high' || sl === 'p1') return '#f59e0b';
    return '#38bdf8';
  }};
  let hh = '<h3>Policy Modes</h3><div class="cards">'
    + '<div class="card"><h4><span>CI Mode</span>' + pillColor(H.ci_mode || 'observe', modeBg(H.ci_mode)) + '</h4>'
    + '<div class="muted">Policy Source: <code>' + esc(H.policy_source || 'default') + '</code></div>'
    + '<div class="muted">Open Repair Packets: ' + esc((H.open_repair_packets || []).length) + '</div></div>'
    + '<div class="card"><h4><span>Prod Mode</span>' + pillColor(H.prod_mode || 'observe', modeBg(H.prod_mode)) + '</h4>'
    + '<div class="muted">Blocked SHAs: ' + ((H.blocked_shas || []).length ? (H.blocked_shas || []).map(x => '<code>' + esc(x) + '</code>').join(' ') : 'none') + '</div>'
    + '<div class="muted">Open Incidents: ' + esc((H.incidents || []).length) + '</div></div></div>';
  if ((H.policy_errors || []).length) {{
    hh += '<div class="errbox"><strong>Policy Validation Errors (' + esc(H.policy_errors.length) + ')</strong><ul>'
      + H.policy_errors.map(e => '<li>' + esc(e) + '</li>').join('') + '</ul></div>';
  }}
  const ciState = ciB.open ? 'OPEN' : 'CLOSED';
  const prState = prB.open ? 'OPEN' : 'CLOSED';
  const cdText = prB.cooldown_active
    ? ('ACTIVE (' + esc(prB.cooldown_remaining_s || 0) + 's remaining of ' + esc(prB.cooldown_minutes || 0) + 'm)')
    : ('IDLE (' + esc(prB.cooldown_minutes || 0) + 'm configured)');
  hh += '<h3>Circuit Breakers</h3><div class="cards">'
    + '<div class="card"><h4><span>CI Breaker: ' + esc(ciState) + '</span>' + pillColor(ciState, brkBg(ciB.open)) + '</h4>'
    + '<div>Window: <code>' + esc(ciB.window_count ?? 0) + '/' + esc(ciB.window_limit ?? 0) + '</code> actions in ' + esc(ciB.window_minutes ?? 60) + 'm</div>'
    + '<div class="muted">7d counts: reruns=' + esc(ciB.reruns ?? 0) + ', fixes=' + esc(ciB.fixes ?? 0) + ', reverts=' + esc(ciB.reverts ?? 0) + ', escalations=' + esc(ciB.escalations ?? 0) + '</div>'
    + ((ciB.blocked_reasons || []).length ? '<div class="muted">Blocked: ' + esc(ciB.blocked_reasons.join('; ')) + '</div>' : '')
    + '</div>'
    + '<div class="card"><h4><span>Prod Breaker: ' + esc(prState) + '</span>' + pillColor(prState, brkBg(prB.open)) + '</h4>'
    + '<div>Window: <code>' + esc(prB.window_count ?? 0) + '/' + esc(prB.window_limit ?? 0) + '</code> mitigations in ' + esc(prB.window_minutes ?? 60) + 'm</div>'
    + '<div>Cooldown: ' + cdText + '</div>'
    + '<div class="muted">7d counts: mitigations=' + esc(prB.mitigations ?? 0) + ', escalations=' + esc(prB.escalations ?? 0) + '</div>'
    + ((prB.blocked_reasons || []).length ? '<div class="muted">Blocked: ' + esc(prB.blocked_reasons.join('; ')) + '</div>' : '')
    + '</div></div>';

  const incs = H.incidents || [];
  hh += '<h3>Open Production Incidents (' + esc(incs.length) + ')</h3><table><thead><tr><th>ID</th><th>Severity</th><th>Status</th><th>Culprit / Blocked SHA</th><th>Summary</th></tr></thead><tbody>';
  for (const inc of incs) {{
    const shaCell = inc.culprit_sha || inc.blocked_sha || 'none';
    hh += '<tr><td><code>' + esc(inc.id) + '</code></td><td>' + pillColor(inc.severity || 'unknown', sevBg(inc.severity)) + '</td><td>' + esc(inc.status || 'open') + '</td><td><code>' + esc(shaCell) + '</code></td><td>' + esc(inc.summary || '') + '</td></tr>';
  }}
  if (!incs.length) hh += '<tr><td colspan="5" class="muted">No open production incidents.</td></tr>';
  hh += '</tbody></table>';

  const tline = H.timeline || [];
  hh += '<h3>Recent CI &amp; Prod Healing Timeline (' + esc(tline.length) + ')</h3><table><thead><tr><th>Timestamp</th><th>Shard</th><th>Type</th><th>Result</th><th>Ref / SHA</th><th>Reason</th></tr></thead><tbody>';
  for (const ev of tline) {{
    const rbg = ev.ok === true ? '#22c55e' : (ev.ok === false ? '#ef4444' : '#94a3b8');
    const refSha = [ev.ref, ev.sha].filter(Boolean).join(' · ') || '—';
    hh += '<tr><td><code>' + esc(ev.ts) + '</code></td><td><code>' + esc(ev.shard) + '</code></td><td><code>' + esc(ev.type) + '</code></td><td>' + pillColor(ev.result || 'info', rbg) + '</td><td><code>' + esc(refSha) + '</code></td><td>' + esc(ev.reason) + '</td></tr>';
  }}
  if (!tline.length) hh += '<tr><td colspan="6" class="muted">No CI or Prod healing events recorded.</td></tr>';
  hh += '</tbody></table>';
  document.getElementById('p-healing').innerHTML = hh;

  // Upgraded Architecture Graph (pan, cursor wheel zoom, search, badge pills, directional blast-radius & rich inspector)
  const cv = document.getElementById('cv'), ctx = cv.getContext('2d'), ginsp = document.getElementById('ginsp');
  const gq = document.getElementById('gq');
  const nmap = new Map(D.nodes.map(n => [n.path, n]));
  const upMap = new Map(), downMap = new Map(), seenPairs = new Set();
  for (const n of D.nodes) {{ upMap.set(n.path, []); downMap.set(n.path, []); }}
  for (const e of D.edges) {{
    if (!nmap.has(e.s) || !nmap.has(e.t) || e.s === e.t) continue;
    const pk = e.s + '\\u0000' + e.t;
    if (seenPairs.has(pk)) continue;
    seenPairs.add(pk);
    upMap.get(e.s).push(e.t);
    downMap.get(e.t).push(e.s);
  }}
  for (const arr of upMap.values()) arr.sort();
  for (const arr of downMap.values()) arr.sort();
  let scale = 1, ox = 0, oy = 0, drag = false, moved = false, lx = 0, ly = 0, sel = null, filterB = 'ALL', gquery = '';

  const badgeCounts = Object.create(null);
  badgeCounts.ALL = D.nodes.length;
  for (const n of D.nodes) badgeCounts[n.badge] = (badgeCounts[n.badge] || 0) + 1;
  document.querySelectorAll('#gfilters .pill[data-b]').forEach(btn => {{
    const k = btn.dataset.b;
    const cnt = badgeCounts[k] || 0;
    btn.textContent = btn.textContent.split(' (')[0] + ' (' + cnt + ')';
  }});

  function nodeRadius(n) {{
    return Math.min(16, 5 + Math.sqrt((n.deg || 0) + 1) * 2.1);
  }}
  function themePalette() {{
    return isLight
      ? {{ bg:'#f1f5f9', edge:'rgba(100,116,139,0.30)', edgeDim:'rgba(100,116,139,0.09)', label:'#0f172a', empty:'#475569', selRing:'#0f172a', up:'#f59e0b', down:'#38bdf8' }}
      : {{ bg:'#0b1220', edge:'rgba(148,163,184,0.24)', edgeDim:'rgba(148,163,184,0.08)', label:'#e2e8f0', empty:'#94a3b8', selRing:'#f8fafc', up:'#f59e0b', down:'#38bdf8' }};
  }}
  function applyTheme(light) {{
    isLight = !!light;
    if (isLight) rootEl.setAttribute('data-theme', 'light');
    else rootEl.removeAttribute('data-theme');
    if (themeBtn) {{
      themeBtn.textContent = isLight ? 'Dark' : 'Light';
      themeBtn.setAttribute('aria-pressed', isLight ? 'true' : 'false');
    }}
    if (cv.width > 0 && cv.height > 0) draw();
  }}
  function visible(n) {{
    if (filterB !== 'ALL' && n.badge !== filterB) return false;
    if (!gquery) return true;
    const hay = (
      n.path + ' ' + n.constituent + ' '
      + (n.symbols || []).join(' ') + ' '
      + (n.adrs || []).join(' ') + ' '
      + (n.tasks || []).join(' ')
    ).toLowerCase();
    return hay.includes(gquery);
  }}
  function nodeLink(p) {{
    return nmap.has(p)
      ? '<button type="button" class="nlink" data-node="' + esc(p) + '"><code>' + esc(p) + '</code></button>'
      : '<code>' + esc(p) + '</code>';
  }}
  function focusNode(path) {{
    const target = nmap.get(path);
    if (!target) return;
    if (!visible(target)) {{
      filterB = 'ALL';
      gquery = '';
      if (gq) gq.value = '';
      document.querySelectorAll('#gfilters .pill').forEach(b => b.classList.toggle('active', b.dataset.b === 'ALL'));
    }}
    sel = target;
    const dpr = window.devicePixelRatio || 1;
    const w = cv.width / dpr, h = cv.height / dpr;
    if (w > 10 && h > 10 && Number.isFinite(target.x) && Number.isFinite(target.y)) {{
      if (!Number.isFinite(scale) || scale < 0.65) scale = Math.max(0.65, Number.isFinite(scale) ? scale : 1);
      ox = w / 2 - target.x * scale;
      oy = h / 2 - target.y * scale;
    }}
    showNode(target);
    draw();
  }}
  function showDashOverview() {{
    let h = '';
    if ((D.start_here || []).length) {{
      h += '<h4>Start Here (Reading Order)</h4><ul>'
        + D.start_here.map(s => '<li>' + nodeLink(s.file) + ' <span class="muted">(' + esc(s.role) + ', ' + esc(s.badge) + ')</span></li>').join('')
        + '</ul>';
    }}
    h += '<h4>Louvain Communities (' + esc(D.communities.length) + ')</h4><ul>'
      + (D.communities.slice(0, 15).map(c => '<li><b>C' + esc(c.id) + '</b> ' + esc(c.label) + ' <span class="muted">(' + esc(c.count) + ' files, coh=' + esc(c.cohesion) + ')</span></li>').join('') || '<li class="muted">None indexed.</li>')
      + '</ul>';
    if ((D.articulation_points || []).length) {{
      h += '<h4>Bridge / Articulation Hotspots</h4><ul>'
        + D.articulation_points.slice(0, 8).map(p => '<li>' + nodeLink(p) + '</li>').join('')
        + '</ul>';
    }}
    h += '<p class="muted">Drag to pan, scroll to zoom, or click any node to inspect upstream imports (amber), downstream blast radius (cyan), symbols, ADRs, tasks, findings, lessons &amp; tests.</p>';
    ginsp.innerHTML = h;
  }}
  function showNode(n) {{
    if (!n) {{ showDashOverview(); return; }}
    const ups = upMap.get(n.path) || [];
    const downs = downMap.get(n.path) || [];
    let h = '<h3>' + esc(n.path) + '</h3>'
      + badge(n.badge) + ' <code>' + esc(n.constituent) + '</code> · C' + esc(n.community) + ' · ' + esc(n.loc) + ' LOC · in=' + esc(n.indeg ?? 0) + ' out=' + esc(n.outdeg ?? 0)
      + '<p class="muted">' + esc(n.reason) + '</p>';
    const navSec = (t, dotCol, arr) =>
      '<h4><span class="dot" style="background:' + dotCol + '"></span>' + esc(t) + ' (' + esc(arr.length) + ')</h4>'
      + (arr.length ? '<ul class="navlist">' + arr.map(p => '<li>' + nodeLink(p) + '</li>').join('') + '</ul>' : '<p class="muted">None</p>');
    const sec = (t, arr) => arr && arr.length ? '<h4>' + esc(t) + ' (' + esc(arr.length) + ')</h4><ul>' + arr.map(x => '<li><code>' + esc(x) + '</code></li>').join('') + '</ul>' : '';
    h += navSec('Upstream Imports', '#f59e0b', ups)
      + navSec('Downstream Blast Radius', '#38bdf8', downs)
      + sec('Symbols', n.symbols)
      + sec('Governing ADRs', n.adrs)
      + sec('Active Tasks', n.tasks)
      + sec('Open Findings', n.findings)
      + sec('Lessons', n.lessons)
      + sec('Covering Tests', n.tests);
    ginsp.innerHTML = h;
  }}
  function drawArrow(a, b, color) {{
    const dx = b.x - a.x, dy = b.y - a.y, dist = Math.hypot(dx, dy);
    if (dist < 1e-3) return;
    const ux = dx / dist, uy = dy / dist;
    const rA = nodeRadius(a), rB = nodeRadius(b);
    const sx = a.x + ux * rA, sy = a.y + uy * rA;
    const tipX = b.x - ux * (rB + 2 / scale), tipY = b.y - uy * (rB + 2 / scale);
    if (Math.hypot(tipX - sx, tipY - sy) < 2 / scale) return;
    const headLen = Math.min(12 / scale, Math.max(6 / scale, dist * 0.18));
    const ang = Math.atan2(dy, dx);
    ctx.strokeStyle = color;
    ctx.lineWidth = 2 / scale;
    ctx.beginPath(); ctx.moveTo(sx, sy); ctx.lineTo(tipX, tipY); ctx.stroke();
    ctx.fillStyle = color;
    ctx.beginPath();
    ctx.moveTo(tipX, tipY);
    ctx.lineTo(tipX - headLen * Math.cos(ang - 0.42), tipY - headLen * Math.sin(ang - 0.42));
    ctx.lineTo(tipX - headLen * Math.cos(ang + 0.42), tipY - headLen * Math.sin(ang + 0.42));
    ctx.closePath();
    ctx.fill();
  }}
  function fit() {{
    const r = cv.getBoundingClientRect(); if (r.width < 10 || r.height < 10) return;
    const dpr = window.devicePixelRatio || 1;
    const cw = Math.max(300, r.width), ch = Math.max(200, r.height);
    cv.width = Math.round(cw * dpr); cv.height = Math.round(ch * dpr);
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    if (!D.nodes.length) {{ scale = 1; ox = cw / 2; oy = ch / 2; draw(); return; }}
    const pool = D.nodes.filter(n => visible(n) && Number.isFinite(n.x) && Number.isFinite(n.y));
    const use = pool.length ? pool : D.nodes.filter(n => Number.isFinite(n.x) && Number.isFinite(n.y));
    if (!use.length) {{ scale = 1; ox = cw / 2; oy = ch / 2; draw(); return; }}
    let minX=1e9,maxX=-1e9,minY=1e9,maxY=-1e9;
    for (const n of use) {{ if(n.x<minX)minX=n.x; if(n.x>maxX)maxX=n.x; if(n.y<minY)minY=n.y; if(n.y>maxY)maxY=n.y; }}
    const nextS = Math.max(0.05, Math.min(cw / Math.max(120, maxX - minX + 120), ch / Math.max(120, maxY - minY + 120), 1.8));
    scale = (Number.isFinite(nextS) && nextS > 0) ? nextS : 1;
    ox = cw / 2 - ((minX + maxX) / 2) * scale; oy = ch / 2 - ((minY + maxY) / 2) * scale;
    draw();
  }}
  function draw() {{
    if (!Number.isFinite(scale) || scale <= 0) scale = 1;
    const dpr = window.devicePixelRatio || 1;
    const w = cv.width / dpr, h = cv.height / dpr;
    const pal = themePalette();
    ctx.clearRect(0, 0, w, h);
    ctx.fillStyle = pal.bg;
    ctx.fillRect(0, 0, w, h);
    if (!D.nodes.length) {{
      ctx.fillStyle = pal.empty; ctx.font = '13px ui-sans-serif,sans-serif'; ctx.textAlign = 'center';
      ctx.fillText('No indexed code nodes to display.', w / 2, h / 2);
      ctx.textAlign = 'start';
      return;
    }}
    const upSet = sel ? new Set(upMap.get(sel.path) || []) : null;
    const downSet = sel ? new Set(downMap.get(sel.path) || []) : null;
    ctx.save(); ctx.translate(ox, oy); ctx.scale(scale, scale);
    ctx.lineWidth = 1 / scale;
    const hiUp = [], hiDown = [];
    for (const e of D.edges) {{
      const a = nmap.get(e.s), b = nmap.get(e.t);
      if (!a || !b || !visible(a) || !visible(b)) continue;
      if (sel && sel.path === a.path) {{ hiUp.push([a, b]); continue; }}
      if (sel && sel.path === b.path) {{ hiDown.push([a, b]); continue; }}
      ctx.strokeStyle = sel ? pal.edgeDim : pal.edge;
      ctx.beginPath(); ctx.moveTo(a.x, a.y); ctx.lineTo(b.x, b.y); ctx.stroke();
    }}
    for (const pair of hiUp) drawArrow(pair[0], pair[1], pal.up);
    for (const pair of hiDown) drawArrow(pair[0], pair[1], pal.down);
    for (const n of D.nodes) {{
      if (!visible(n) || !Number.isFinite(n.x) || !Number.isFinite(n.y)) continue;
      const sx = n.x * scale + ox, sy = n.y * scale + oy;
      if (sx < -40 || sx > w + 40 || sy < -40 || sy > h + 40) continue;
      const rad = nodeRadius(n);
      const isSel = !!(sel && sel.path === n.path);
      const isUp = !!(upSet && upSet.has(n.path));
      const isDown = !!(downSet && downSet.has(n.path));
      ctx.globalAlpha = (!sel || isSel || isUp || isDown) ? 1.0 : 0.28;
      ctx.beginPath(); ctx.arc(n.x, n.y, rad, 0, Math.PI * 2);
      ctx.fillStyle = colorFor(n.badge); ctx.fill();
      if (isSel) {{ ctx.lineWidth = 2.5 / scale; ctx.strokeStyle = pal.selRing; ctx.stroke(); }}
      else if (isDown) {{ ctx.lineWidth = 2 / scale; ctx.strokeStyle = pal.down; ctx.stroke(); }}
      else if (isUp) {{ ctx.lineWidth = 2 / scale; ctx.strokeStyle = pal.up; ctx.stroke(); }}
      if (scale > 0.55 || (n.deg || 0) >= 3 || isSel || isUp || isDown) {{
        ctx.fillStyle = pal.label; ctx.font = (11 / scale) + 'px ui-sans-serif,sans-serif';
        ctx.fillText(n.label, n.x + rad + 3 / scale, n.y + 3 / scale);
      }}
    }}
    ctx.globalAlpha = 1.0;
    ctx.restore();
  }}
  applyTheme(isLight);
  showDashOverview();
  ginsp.addEventListener('click', e => {{
    const btn = e.target.closest('button.nlink[data-node]');
    if (!btn) return;
    focusNode(btn.dataset.node);
  }});
  cv.addEventListener('mousedown', e => {{ drag = true; moved = false; lx = e.clientX; ly = e.clientY; }});
  window.addEventListener('mouseup', () => {{ drag = false; }});
  window.addEventListener('mousemove', e => {{
    if (!drag) return;
    const dx = e.clientX - lx, dy = e.clientY - ly;
    if (Math.abs(dx) + Math.abs(dy) > 2) moved = true;
    ox += dx; oy += dy; lx = e.clientX; ly = e.clientY; draw();
  }});
  cv.addEventListener('wheel', e => {{
    e.preventDefault();
    if (!Number.isFinite(scale) || scale <= 0) scale = 1;
    const f = e.deltaY < 0 ? 1.12 : 0.89;
    const nextScale = Math.max(0.05, Math.min(12, scale * f));
    const ratio = nextScale / scale;
    const r = cv.getBoundingClientRect();
    const mx = e.clientX - r.left, my = e.clientY - r.top;
    ox = mx - (mx - ox) * ratio; oy = my - (my - oy) * ratio; scale = nextScale; draw();
  }}, {{passive:false}});
  cv.addEventListener('click', e => {{
    if (moved) {{ moved = false; return; }}
    if (!D.nodes.length || !Number.isFinite(scale) || scale <= 0) return;
    const r = cv.getBoundingClientRect(), wx = (e.clientX - r.left - ox) / scale, wy = (e.clientY - r.top - oy) / scale;
    let best = null, bd = 24 / scale;
    for (const n of D.nodes) {{
      if (!visible(n)) continue;
      const d = Math.hypot(n.x - wx, n.y - wy);
      if (d < bd) {{ bd = d; best = n; }}
    }}
    sel = best; showNode(best); draw();
  }});
  document.getElementById('gfilters').addEventListener('click', e => {{
    const btn = e.target.closest('button[data-b]'); if (!btn) return;
    filterB = btn.dataset.b;
    document.querySelectorAll('#gfilters .pill').forEach(b => b.classList.toggle('active', b === btn));
    draw();
  }});
  gq.addEventListener('input', () => {{ gquery = gq.value.trim().toLowerCase(); draw(); }});
  document.getElementById('greset').addEventListener('click', fit);
  if (themeBtn) themeBtn.addEventListener('click', () => applyTheme(!isLight));
  window.addEventListener('resize', () => {{ if (document.getElementById('p-graph').classList.contains('active')) fit(); }});
  document.getElementById('tabs').addEventListener('click', e => {{
    const b = e.target.closest('button[data-t]'); if (!b) return;
    document.querySelectorAll('.tab').forEach(x => x.classList.toggle('active', x === b));
    document.querySelectorAll('.panel').forEach(p => p.classList.toggle('active', p.id === 'p-' + b.dataset.t));
    if (b.dataset.t === 'graph') fit();
  }});
}})();
</script>
</body>
</html>
"""

