#!/usr/bin/env python3
"""Zero-dependency offline visualization helpers for smort:
- CSP-hardened, zero-CDN interactive HTML5 Canvas 2D codebase & verification-truth explorer
- Auto-generated Mermaid flowchart TD diagrams (constituent or Louvain community graphs)
- Topological "Start Here" onboarding reading order (entrypoints -> L0 contracts -> core hubs).
Internal helper imported by code-index and project-map."""
from __future__ import annotations
import html, json, math, re, sqlite3, sys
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
:root{{--bg:#0f172a;--panel:#1e293b;--border:#334155;--text:#e2e8f0;--muted:#94a3b8;}}
*{{box-sizing:border-box;}}
body{{margin:0;font-family:ui-sans-serif,system-ui,-apple-system,sans-serif;background:var(--bg);color:var(--text);display:flex;flex-direction:column;height:100vh;overflow:hidden;}}
header{{padding:10px 16px;background:var(--panel);border-bottom:1px solid var(--border);display:flex;flex-wrap:wrap;gap:12px;align-items:center;justify-content:space-between;}}
header h1{{margin:0;font-size:15px;font-weight:600;}}
.pills{{display:flex;gap:6px;flex-wrap:wrap;font-size:12px;}}
.pill{{padding:3px 8px;border-radius:999px;background:#0f172a;border:1px solid var(--border);cursor:pointer;color:var(--text);}}
.pill.active{{border-color:#38bdf8;background:#0c4a6e;}}
.controls{{display:flex;gap:8px;align-items:center;}}
input[type=search]{{background:#0f172a;color:var(--text);border:1px solid var(--border);border-radius:6px;padding:5px 10px;font-size:12px;width:220px;}}
main{{flex:1;display:flex;min-height:0;}}
#stage{{flex:1;position:relative;overflow:hidden;}}
canvas{{width:100%;height:100%;display:block;cursor:grab;}}
canvas:active{{cursor:grabbing;}}
aside{{width:360px;background:var(--panel);border-left:1px solid var(--border);padding:14px;overflow-y:auto;font-size:12px;line-height:1.5;}}
h2{{font-size:13px;margin:12px 0 6px;color:#cbd5e1;border-bottom:1px solid var(--border);padding-bottom:3px;}}
code{{background:#0f172a;padding:1px 4px;border-radius:4px;font-size:11px;}}
.badge{{display:inline-block;padding:1px 6px;border-radius:4px;font-weight:600;font-size:11px;color:#0f172a;}}
ul{{margin:4px 0;padding-left:16px;}}
.muted{{color:var(--muted);}}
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
    <button class="pill" id="reset">Reset View</button>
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
  const nodeMap = new Map(D.nodes.map(n => [n.path, n]));
  let scale = 1, ox = 0, oy = 0, drag = false, moved = false, lx = 0, ly = 0, selected = null, filterB = 'ALL', query = '';
  const hasOwn = Object.prototype.hasOwnProperty;

  function esc(s){{ return String(s ?? '').replace(/[&<>"']/g, c => ({{'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}}[c])); }}
  function colorFor(b){{ return hasOwn.call(D.colors, b) ? D.colors[b] : '#94a3b8'; }}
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
  function draw(){{
    const dpr = window.devicePixelRatio || 1;
    const w = cv.width / dpr, h = cv.height / dpr;
    ctx.clearRect(0, 0, w, h);
    if (!D.nodes.length){{
      ctx.fillStyle = '#94a3b8'; ctx.font = '13px ui-sans-serif,sans-serif'; ctx.textAlign = 'center';
      ctx.fillText('No indexed code nodes to display.', w / 2, h / 2);
      ctx.textAlign = 'start';
      return;
    }}
    ctx.save(); ctx.translate(ox, oy); ctx.scale(scale, scale);
    ctx.lineWidth = 1 / scale;
    for (const e of D.edges){{
      const a = nodeMap.get(e.s), b = nodeMap.get(e.t);
      if (!a || !b || !visible(a) || !visible(b)) continue;
      const hi = selected && (selected.path === a.path || selected.path === b.path);
      ctx.strokeStyle = hi ? '#38bdf8' : 'rgba(148,163,184,0.22)';
      ctx.beginPath(); ctx.moveTo(a.x, a.y); ctx.lineTo(b.x, b.y); ctx.stroke();
    }}
    for (const n of D.nodes){{
      if (!visible(n)) continue;
      const sx = n.x * scale + ox, sy = n.y * scale + oy;
      if (sx < -40 || sx > w + 40 || sy < -40 || sy > h + 40) continue;
      const rad = Math.min(16, 5 + Math.sqrt(n.deg + 1) * 2.1);
      ctx.beginPath(); ctx.arc(n.x, n.y, rad, 0, Math.PI * 2);
      ctx.fillStyle = colorFor(n.badge); ctx.fill();
      if (selected && selected.path === n.path){{ ctx.lineWidth = 2.5 / scale; ctx.strokeStyle = '#f8fafc'; ctx.stroke(); }}
      if (scale > 0.55 || n.deg >= 3 || (selected && selected.path === n.path)){{
        ctx.fillStyle = '#e2e8f0'; ctx.font = (11 / scale) + 'px ui-sans-serif,sans-serif';
        ctx.fillText(n.label, n.x + rad + 3 / scale, n.y + 3 / scale);
      }}
    }}
    ctx.restore();
  }}
  function showOverview(){{
    let h = '<h2>Start Here (Reading Order)</h2><ul>';
    for (const s of D.start_here) h += '<li><code>' + esc(s.file) + '</code> <span class="muted">(' + esc(s.role) + ', ' + esc(s.badge) + ')</span></li>';
    h += '</ul><h2>Louvain Communities (' + esc(D.communities.length) + ')</h2><ul>';
    for (const c of D.communities.slice(0, 12)) h += '<li><b>C' + esc(c.id) + '</b> ' + esc(c.label) + ' <span class="muted">(' + esc(c.count) + ' files, coh=' + esc(c.cohesion) + ')</span></li>';
    h += '</ul>';
    if (D.articulation_points.length){{
      h += '<h2>Bridge / Articulation Hotspots</h2><ul>' + D.articulation_points.slice(0, 8).map(p => '<li><code>' + esc(p) + '</code></li>').join('') + '</ul>';
    }}
    h += '<p class="muted">Click any node to inspect symbols, ADRs, tasks, findings &amp; verification proof. Skipped files: ' + esc(D.skipped_files) + '. Offline CSP-safe zero-CDN viewer.</p>';
    insp.innerHTML = h;
  }}
  function showNode(n){{
    if (!n){{ showOverview(); return; }}
    const col = esc(colorFor(n.badge));
    let h = '<h2>' + esc(n.path) + '</h2>'
      + '<span class="badge" style="background:' + col + '">' + esc(n.badge) + '</span> '
      + '<code>' + esc(n.constituent) + '</code> · C' + esc(n.community) + ' · ' + esc(n.loc) + ' LOC · in=' + esc(n.indeg) + ' out=' + esc(n.outdeg)
      + '<p class="muted">' + esc(n.reason) + '</p>';
    const sec = (t, arr) => arr && arr.length ? '<h2>' + esc(t) + '</h2><ul>' + arr.map(x => '<li><code>' + esc(x) + '</code></li>').join('') + '</ul>' : '';
    h += sec('Symbols', n.symbols) + sec('Governing ADRs', n.adrs) + sec('Active Tasks', n.tasks) + sec('Open Findings', n.findings) + sec('Lessons', n.lessons) + sec('Covering Tests', n.tests);
    insp.innerHTML = h;
  }}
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
  window.addEventListener('resize', fit);
  showOverview(); fit();
}})();
</script>
</body>
</html>
"""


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
    interactive HTML5 Canvas 2D architecture graph, filterable Task Board, and Findings/Lessons."""
    app = appendix_data or S.build_codebase_appendix("", offline=True, include_symbols=False)
    freshness = app.get("constituents") or {}
    summary = app.get("summary") or {}
    struct = struct_data if struct_data is not None else (G.analyze_graph_structure(conn) if conn is not None else {})

    # Collect graph nodes/edges safely when SQLite DB is available
    nodes_out: list[dict] = []
    edges_out: list[dict] = []
    if conn is not None:
        code_rows = conn.execute("SELECT id, path, community_id, meta_json FROM nodes WHERE node_type = 'code' ORDER BY path").fetchall()
        indeg_m = {x["file"]: x["indeg"] for x in (struct.get("fan_in") or [])}
        outdeg_m = {x["file"]: x["outdeg"] for x in (struct.get("fan_out") or [])}
        node_inputs = []
        for r in code_rows:
            fp = r["path"]
            meta = json.loads(r["meta_json"] or "{}")
            cid = meta.get("constituent") or ""
            tr = freshness.get(cid) or {}
            node_inputs.append({
                "path": fp,
                "label": Path(fp).name,
                "community": int(r["community_id"]),
                "constituent": cid or "unowned",
                "badge": str(tr.get("truth_badge") or "UNMAPPED"),
                "reason": S.redact_secrets(str(tr.get("reason") or "Not mapped in PROJECT-MAP.md"))[:140],
                "deg": indeg_m.get(fp, 0) + outdeg_m.get(fp, 0),
                "loc": int(meta.get("loc") or 0),
            })
        _compute_packed_layout(node_inputs, struct.get("communities") or [])
        nodes_out = node_inputs
        node_set = {n["path"] for n in nodes_out}
        for e in conn.execute("SELECT src, dst, rel FROM edges WHERE rel IN ('imports', 'calls')").fetchall():
            u, v = e["src"].removeprefix("file:"), e["dst"].removeprefix("file:")
            if u in node_set and v in node_set and u != v:
                edges_out.append({"s": u, "t": v, "r": e["rel"]})

    # Collect tasks from tasks/T-*.md
    tasks_out: list[dict] = []
    tdir = root_dir / "tasks"
    if tdir.is_dir():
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
        },
        "colors": BADGE_COLORS,
        "constituents": consts_out,
        "tasks": tasks_out,
        "findings": findings_out,
        "lessons": lessons_out,
        "audit_gaps": gaps_out,
        "nodes": nodes_out[:1200],
        "edges": edges_out[:3500],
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
  :root {{ --bg:#0f172a; --panel:#1e293b; --line:#334155; --fg:#e2e8f0; --muted:#94a3b8; --accent:#38bdf8; }}
  * {{ box-sizing:border-box; }}
  body {{ margin:0; font:13px/1.45 ui-sans-serif,system-ui,-apple-system,sans-serif; background:var(--bg); color:var(--fg); }}
  header {{ display:flex; align-items:center; justify-content:space-between; gap:12px; padding:10px 16px; background:var(--panel); border-bottom:1px solid var(--line); flex-wrap:wrap; }}
  header h1 {{ margin:0; font-size:15px; }}
  nav {{ display:flex; gap:6px; }}
  .tab {{ padding:5px 11px; border-radius:6px; border:1px solid var(--line); background:#0b1220; color:var(--fg); cursor:pointer; font-size:12px; }}
  .tab.active {{ border-color:var(--accent); color:var(--accent); background:#172554; }}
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
  input {{ background:#0b1220; color:var(--fg); border:1px solid var(--line); border-radius:6px; padding:5px 9px; margin-bottom:10px; min-width:240px; }}
  #gwrap {{ display:grid; grid-template-columns:1fr 300px; gap:12px; height:560px; }}
  canvas {{ width:100%; height:100%; background:#0b1220; border:1px solid var(--line); border-radius:8px; cursor:grab; }}
  #ginsp {{ background:var(--panel); border:1px solid var(--line); border-radius:8px; padding:12px; overflow:auto; }}
  code {{ font-family:ui-monospace,SFMono-Regular,Menlo,monospace; font-size:11.5px; color:#cbd5e1; }}
</style>
</head>
<body>
<header>
  <h1>{safe_title}</h1>
  <nav id="tabs">
    <button class="tab active" data-t="overview">Living Appendix</button>
    <button class="tab" data-t="graph">Architecture Graph</button>
    <button class="tab" data-t="tasks">Tasks</button>
    <button class="tab" data-t="findings">Findings &amp; Lessons</button>
  </nav>
</header>
<main>
  <div class="kpis" id="kpis"></div>
  <section class="panel active" id="p-overview"></section>
  <section class="panel" id="p-graph">
    <div id="gwrap"><canvas id="cv"></canvas><aside id="ginsp"></aside></div>
  </section>
  <section class="panel" id="p-tasks">
    <input id="tq" type="search" placeholder="Filter tasks by ID, status, lane, title...">
    <div id="tbox"></div>
  </section>
  <section class="panel" id="p-findings"></section>
</main>
<script type="application/json" id="smort-dash-data">{data_js}</script>
<script>
(() => {{
  const D = JSON.parse(document.getElementById('smort-dash-data').textContent);
  const hasOwn = Object.prototype.hasOwnProperty;
  const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({{'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}}[c]));
  const colorFor = b => hasOwn.call(D.colors, b) ? D.colors[b] : '#94a3b8';
  const badge = b => '<span class="badge" style="background:' + esc(colorFor(b)) + '">' + esc(b) + '</span>';
  const S = D.summary;
  document.getElementById('kpis').innerHTML = [
    ['Working', S.working + '/' + S.total, '#22c55e'],
    ['Stale', S.stale, '#f59e0b'],
    ['Degraded', S.degraded, '#ef4444'],
    ['In Progress', S.in_progress, '#3b82f6'],
    ['Lacking', S.lacking, '#64748b'],
    ['Active Tasks', S.tasks_total, '#38bdf8'],
    ['Open Findings', S.findings_total, '#ef4444']
  ].map(([l,v,c]) => '<div class="kpi"><div class="v" style="color:'+c+'">'+esc(v)+'</div><div class="l">'+esc(l)+'</div></div>').join('');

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

  const cv = document.getElementById('cv'), ctx = cv.getContext('2d'), ginsp = document.getElementById('ginsp');
  const nmap = new Map(D.nodes.map(n => [n.path, n]));
  let scale = 1, ox = 0, oy = 0, sel = null;
  function showDashOverview() {{
    ginsp.innerHTML = '<h3>Communities (' + esc(D.communities.length) + ')</h3><ul>' + D.communities.slice(0, 15).map(c => '<li><b>C'+esc(c.id)+'</b> '+esc(c.label)+' ('+esc(c.count)+')</li>').join('') + '</ul><p class="muted">Click any node to inspect.</p>';
  }}
  function fit() {{
    const r = cv.getBoundingClientRect(); if (r.width < 10 || r.height < 10) return;
    const dpr = window.devicePixelRatio || 1;
    cv.width = Math.round(r.width * dpr); cv.height = Math.round(r.height * dpr);
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    if (!D.nodes.length) {{ scale = 1; ox = r.width / 2; oy = r.height / 2; draw(); return; }}
    let minX=1e9,maxX=-1e9,minY=1e9,maxY=-1e9;
    for (const n of D.nodes) {{ if(n.x<minX)minX=n.x; if(n.x>maxX)maxX=n.x; if(n.y<minY)minY=n.y; if(n.y>maxY)maxY=n.y; }}
    scale = Math.max(0.05, Math.min(r.width / Math.max(120, maxX - minX + 120), r.height / Math.max(120, maxY - minY + 120), 1.8));
    ox = r.width / 2 - ((minX + maxX) / 2) * scale; oy = r.height / 2 - ((minY + maxY) / 2) * scale;
    draw();
  }}
  function draw() {{
    const dpr = window.devicePixelRatio || 1;
    const w = cv.width / dpr, h = cv.height / dpr;
    ctx.clearRect(0, 0, w, h);
    if (!D.nodes.length) {{
      ctx.fillStyle = '#94a3b8'; ctx.font = '13px ui-sans-serif,sans-serif'; ctx.textAlign = 'center';
      ctx.fillText('No indexed code nodes to display.', w / 2, h / 2);
      ctx.textAlign = 'start';
      return;
    }}
    ctx.save(); ctx.translate(ox, oy); ctx.scale(scale, scale);
    ctx.strokeStyle = 'rgba(148,163,184,0.22)'; ctx.lineWidth = 1 / scale;
    for (const e of D.edges) {{
      const a = nmap.get(e.s), b = nmap.get(e.t); if (!a || !b) continue;
      ctx.beginPath(); ctx.moveTo(a.x, a.y); ctx.lineTo(b.x, b.y); ctx.stroke();
    }}
    for (const n of D.nodes) {{
      const rad = Math.min(14, 5 + Math.sqrt(n.deg + 1) * 2);
      ctx.beginPath(); ctx.arc(n.x, n.y, rad, 0, Math.PI * 2);
      ctx.fillStyle = colorFor(n.badge); ctx.fill();
      if (sel && sel.path === n.path) {{ ctx.lineWidth = 2.5 / scale; ctx.strokeStyle = '#f8fafc'; ctx.stroke(); }}
    }}
    ctx.restore();
  }}
  showDashOverview();
  cv.addEventListener('click', e => {{
    if (!D.nodes.length) return;
    const r = cv.getBoundingClientRect(), wx = (e.clientX - r.left - ox) / scale, wy = (e.clientY - r.top - oy) / scale;
    let best = null, bd = 24 / scale;
    for (const n of D.nodes) {{ const d = Math.hypot(n.x - wx, n.y - wy); if (d < bd) {{ bd = d; best = n; }} }}
    sel = best; draw();
    if (best) ginsp.innerHTML = '<h3>' + esc(best.path) + '</h3>' + badge(best.badge) + ' <code>' + esc(best.constituent) + '</code> · C' + esc(best.community) + ' · ' + esc(best.loc) + ' LOC<p class="muted">' + esc(best.reason) + '</p>';
    else showDashOverview();
  }});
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

