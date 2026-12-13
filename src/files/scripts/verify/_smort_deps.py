#!/usr/bin/env python3
"""Zero-dependency 13-manifest runtime dependency parser & new-dependency detector for smort.
Re-exported via _smort_lib.py so all scripts keep stable `import _smort_lib as S` compatibility."""
from __future__ import annotations
import json, re, subprocess, sys
from pathlib import Path

sys.dont_write_bytecode = True
try:
    import tomllib
except ImportError:
    tomllib = None

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _smort_lib import (
    DEP_MANIFEST_NAMES,
    batch_git_cat_files,
    git_diff_names,
    norm_rel_path,
)

def _is_dep_manifest(path: str) -> bool:
    norm = norm_rel_path(path).lower()
    if not norm:
        return False
    name = Path(norm).name
    if name in DEP_MANIFEST_NAMES or name.endswith(".csproj"):
        return True
    if re.fullmatch(r"requirements(?:[-_.].+)?\.(?:txt|in)", name):
        return True
    parent = Path(norm).parent.name
    return parent == "requirements" and name.endswith((".txt", ".in"))

def _parse_pep508_name(spec: str) -> str:
    s = (spec or "").strip()
    if not s:
        return ""
    if re.match(r"^(?:git\+|hg\+|svn\+|bzr\+|https?://|file:)", s, re.I):
        return re.sub(r"\s+", "", s).lower()
    m = re.match(r"^([A-Za-z0-9][A-Za-z0-9._-]*)", s)
    if not m:
        return ""
    return m.group(1).lower()

def _strip_jsonc(text: str) -> str:
    """Strip // and /* */ comments outside JSON strings and remove trailing commas before ] or }."""
    out: list[str] = []
    i, n = 0, len(text)
    in_str = False
    while i < n:
        ch = text[i]
        if in_str:
            out.append(ch)
            if ch == "\\" and i + 1 < n:
                out.append(text[i + 1])
                i += 2
                continue
            if ch == '"':
                in_str = False
            i += 1
            continue
        if ch == '"':
            in_str = True
            out.append(ch)
            i += 1
            continue
        if ch == "/" and i + 1 < n and text[i + 1] == "/":
            i += 2
            while i < n and text[i] not in ("\n", "\r"):
                i += 1
            continue
        if ch == "/" and i + 1 < n and text[i + 1] == "*":
            i += 2
            while i + 1 < n and not (text[i] == "*" and text[i + 1] == "/"):
                i += 1
            i += 2
            continue
        out.append(ch)
        i += 1
    cleaned = "".join(out)
    return re.sub(r",(\s*[}\]])", r"\1", cleaned)

def _strip_toml_comment(line: str) -> str:
    in_q = ""
    i, n = 0, len(line)
    while i < n:
        ch = line[i]
        if in_q == '"':
            if ch == "\\" and i + 1 < n:
                i += 2
                continue
            if ch == '"':
                in_q = ""
        elif in_q == "'":
            if ch == "'":
                in_q = ""
        elif ch in ('"', "'"):
            in_q = ch
        elif ch == "#":
            return line[:i]
        i += 1
    return line

def _scan_toml_array_strings(raw_array: str) -> list[str]:
    """Extract top-level string literals from a TOML array fragment without being fooled by nested [...] extras."""
    items: list[str] = []
    i, n = 0, len(raw_array)
    while i < n:
        ch = raw_array[i]
        if ch in ('"', "'"):
            q = ch
            i += 1
            buf: list[str] = []
            while i < n:
                c = raw_array[i]
                if q == '"' and c == "\\" and i + 1 < n:
                    buf.append(raw_array[i + 1])
                    i += 2
                    continue
                if c == q:
                    i += 1
                    break
                buf.append(c)
                i += 1
            items.append("".join(buf))
            continue
        i += 1
    return items

def _bracket_delta_outside_strings(s: str) -> int:
    delta, in_q, i, n = 0, "", 0, len(s)
    while i < n:
        ch = s[i]
        if in_q == '"':
            if ch == "\\" and i + 1 < n:
                i += 2
                continue
            if ch == '"':
                in_q = ""
        elif in_q == "'":
            if ch == "'":
                in_q = ""
        elif ch in ('"', "'"):
            in_q = ch
        elif ch == "[":
            delta += 1
        elif ch == "]":
            delta -= 1
        i += 1
    return delta

def _parse_pyproject_fallback(text: str) -> set[str]:
    deps: set[str] = set()
    section = ""
    array_mode = False
    array_depth = 0
    array_buf: list[str] = []
    def _flush_array():
        nonlocal array_mode, array_depth, array_buf
        for s_item in _scan_toml_array_strings("\n".join(array_buf)):
            nm = _parse_pep508_name(s_item)
            if nm:
                deps.add(nm)
        array_mode = False
        array_depth = 0
        array_buf = []
    for raw in text.splitlines():
        s = _strip_toml_comment(raw).strip()
        if not s:
            continue
        if array_mode:
            array_buf.append(s)
            array_depth += _bracket_delta_outside_strings(s)
            if array_depth <= 0:
                _flush_array()
            continue
        if s.startswith("[") and s.endswith("]") and not s.startswith("[["):
            section = re.sub(r"\s+", "", s[1:-1]).strip().lower()
            continue
        if section == "project" and re.match(r"^dependencies\s*=\s*\[", s):
            rest = s.split("=", 1)[1].strip()
            array_mode = True
            array_depth = _bracket_delta_outside_strings(rest)
            array_buf = [rest]
            if array_depth <= 0:
                _flush_array()
        elif section in ("project.optional-dependencies", "dependency-groups") and "=" in s:
            rest = s.split("=", 1)[1].strip()
            if rest.startswith("["):
                array_mode = True
                array_depth = _bracket_delta_outside_strings(rest)
                array_buf = [rest]
                if array_depth <= 0:
                    _flush_array()
        elif section in ("tool.poetry.dependencies", "tool.pdm.dependencies"):
            if section == "tool.pdm.dependencies" and re.match(r"^dependencies\s*=\s*\[", s):
                rest = s.split("=", 1)[1].strip()
                array_mode = True
                array_depth = _bracket_delta_outside_strings(rest)
                array_buf = [rest]
                if array_depth <= 0:
                    _flush_array()
                continue
            km = re.match(r"""^(?:["']([^"']+)["']|([A-Za-z0-9._-]+))\s*=""", s)
            if km:
                k = (km.group(1) or km.group(2) or "").strip().lower()
                if k and k != "python":
                    deps.add(k)
    if array_mode and array_buf:
        _flush_array()
    return deps

def _parse_cargo_fallback(text: str) -> set[str]:
    deps: set[str] = set()
    in_dep_table = False
    for raw in text.splitlines():
        s = _strip_toml_comment(raw).strip()
        if not s:
            continue
        if s.startswith("[") and s.endswith("]") and not s.startswith("[["):
            hdr = re.sub(r"\s+", "", s[1:-1]).strip()
            hdr_l = hdr.lower()
            in_dep_table = False
            if hdr_l in ("dependencies", "build-dependencies", "workspace.dependencies"):
                in_dep_table = True
            elif re.fullmatch(r"target\.[^.]+\.(?:dependencies|build-dependencies)", hdr_l):
                in_dep_table = True
            else:
                sm = re.match(r"""^(?:(?:workspace|target\.[^.]+)\.)?(?:dependencies|build-dependencies)\.(?:["']([^"']+)["']|([A-Za-z0-9._-]+))$""", hdr, re.I)
                if sm:
                    crate = (sm.group(1) or sm.group(2) or "").strip().lower()
                    if crate:
                        deps.add(crate)
            continue
        if in_dep_table:
            km = re.match(r"""^(?:["']([^"']+)["']|([A-Za-z0-9._-]+))\s*=""", s)
            if km:
                crate = (km.group(1) or km.group(2) or "").strip().lower()
                if crate:
                    deps.add(crate)
    return deps

def _extract_manifest_deps(path: str, text: str) -> set[str]:
    """Extract direct runtime dependency names from all 13+ ecosystem manifests (stdlib only)."""
    if not text.strip():
        return set()
    norm = norm_rel_path(path).lower()
    name = Path(norm).name
    deps: set[str] = set()
    if name == "package.json":
        try:
            obj = json.loads(text)
            if not isinstance(obj, dict):
                return {"<parse-error>"}
            for sec in ("dependencies", "optionalDependencies", "peerDependencies", "overrides", "resolutions"):
                val = obj.get(sec)
                if isinstance(val, dict):
                    deps |= {str(k).strip().lower() for k in val if str(k).strip()}
            for sec in ("bundleDependencies", "bundledDependencies"):
                val = obj.get(sec)
                if isinstance(val, list):
                    deps |= {str(x).strip().lower() for x in val if isinstance(x, str) and x.strip()}
            ws = obj.get("workspaces")
            if isinstance(ws, dict):
                if isinstance(ws.get("catalog"), dict):
                    deps |= {str(k).strip().lower() for k in ws["catalog"] if str(k).strip()}
                if isinstance(ws.get("catalogs"), dict):
                    for cat in ws["catalogs"].values():
                        if isinstance(cat, dict):
                            deps |= {str(k).strip().lower() for k in cat if str(k).strip()}
        except Exception:
            return {"<parse-error>"}
    elif name == "pyproject.toml":
        if tomllib is not None:
            try:
                data = tomllib.loads(text)
            except Exception:
                return {"<parse-error>"}
            proj = data.get("project") if isinstance(data.get("project"), dict) else {}
            if isinstance(proj.get("dependencies"), list):
                for item in proj["dependencies"]:
                    if isinstance(item, str):
                        nm = _parse_pep508_name(item)
                        if nm:
                            deps.add(nm)
            if isinstance(proj.get("optional-dependencies"), dict):
                for grp in proj["optional-dependencies"].values():
                    if isinstance(grp, list):
                        for item in grp:
                            if isinstance(item, str):
                                nm = _parse_pep508_name(item)
                                if nm:
                                    deps.add(nm)
            if isinstance(data.get("dependency-groups"), dict):
                for grp in data["dependency-groups"].values():
                    if isinstance(grp, list):
                        for item in grp:
                            if isinstance(item, str):
                                nm = _parse_pep508_name(item)
                                if nm:
                                    deps.add(nm)
            tool = data.get("tool") if isinstance(data.get("tool"), dict) else {}
            poetry = tool.get("poetry") if isinstance(tool.get("poetry"), dict) else {}
            if isinstance(poetry.get("dependencies"), dict):
                for k in poetry["dependencies"]:
                    ks = str(k).strip().lower()
                    if ks and ks != "python":
                        deps.add(ks)
            pdm = tool.get("pdm") if isinstance(tool.get("pdm"), dict) else {}
            pdm_deps = pdm.get("dependencies")
            if isinstance(pdm_deps, list):
                for item in pdm_deps:
                    if isinstance(item, str):
                        nm = _parse_pep508_name(item)
                        if nm:
                            deps.add(nm)
            elif isinstance(pdm_deps, dict):
                for k in pdm_deps:
                    ks = str(k).strip().lower()
                    if ks and ks != "python":
                        deps.add(ks)
        else:
            deps |= _parse_pyproject_fallback(text)
    elif re.fullmatch(r"requirements(?:[-_.].+)?\.(?:txt|in)", name) or (Path(norm).parent.name == "requirements" and name.endswith((".txt", ".in"))):
        merged_lines: list[str] = []
        buf = ""
        for raw in text.splitlines():
            s = raw.strip()
            if s.endswith("\\"):
                buf += s[:-1].strip() + " "
                continue
            merged_lines.append((buf + s).strip())
            buf = ""
        if buf.strip():
            merged_lines.append(buf.strip())
        for line in merged_lines:
            s = re.sub(r"(?:^|\s)#.*$", "", line).strip()
            if not s:
                continue
            m_inc = re.match(r"^(?:-r|--requirement|-c|--constraint)(?:=|\s+)(\S+)", s)
            if m_inc:
                deps.add(f"include:{m_inc.group(1).strip().lower()}")
                continue
            m_ed = re.match(r"^(?:-e|--editable)(?:=|\s+)(.+)$", s)
            if m_ed:
                target = m_ed.group(1).strip().strip("\"'")
                nm = _parse_pep508_name(target) or re.sub(r"\s+", "", target).lower()
                if nm:
                    deps.add(nm)
                continue
            if s.startswith("-"):
                continue
            nm = _parse_pep508_name(s)
            if nm:
                deps.add(nm)
    elif name == "cargo.toml":
        if tomllib is not None:
            try:
                data = tomllib.loads(text)
            except Exception:
                return {"<parse-error>"}
            for sec in ("dependencies", "build-dependencies"):
                val = data.get(sec)
                if isinstance(val, dict):
                    deps |= {str(k).strip().lower() for k in val if str(k).strip()}
            ws = data.get("workspace")
            if isinstance(ws, dict) and isinstance(ws.get("dependencies"), dict):
                deps |= {str(k).strip().lower() for k in ws["dependencies"] if str(k).strip()}
            tgt = data.get("target")
            if isinstance(tgt, dict):
                for cfg_v in tgt.values():
                    if isinstance(cfg_v, dict):
                        for sec in ("dependencies", "build-dependencies"):
                            if isinstance(cfg_v.get(sec), dict):
                                deps |= {str(k).strip().lower() for k in cfg_v[sec] if str(k).strip()}
        else:
            deps |= _parse_cargo_fallback(text)
    elif name == "go.mod":
        block = ""
        for raw in text.splitlines():
            s = raw.split("//", 1)[0].strip()
            if not s:
                continue
            m_blk = re.match(r"^(require|replace|tool)\s*\($", s)
            if m_blk:
                block = m_blk.group(1)
                continue
            if block:
                if s.startswith(")"):
                    block = ""
                    continue
                if block == "require":
                    parts = s.split()
                    if parts:
                        deps.add(parts[0].lower())
                elif block == "replace":
                    if "=>" in s:
                        lhs, rhs = s.split("=>", 1)
                        lt = lhs.strip().split()
                        rt = rhs.strip().split()
                        if lt and rt:
                            deps.add(f"replace:{lt[0].lower()}->{rt[0].lower()}")
                elif block == "tool":
                    parts = s.split()
                    if parts:
                        deps.add(f"tool:{parts[0].lower()}")
                continue
            m_req = re.match(r"^require\s+(\S+)", s)
            if m_req:
                deps.add(m_req.group(1).lower())
                continue
            m_rep = re.match(r"^replace\s+(.+?)=>(.+)$", s)
            if m_rep:
                lt = m_rep.group(1).strip().split()
                rt = m_rep.group(2).strip().split()
                if lt and rt:
                    deps.add(f"replace:{lt[0].lower()}->{rt[0].lower()}")
                continue
            m_tool = re.match(r"^tool\s+(\S+)", s)
            if m_tool:
                deps.add(f"tool:{m_tool.group(1).lower()}")
    elif name.endswith(".csproj") or name == "directory.packages.props":
        for m in re.finditer(r"""<(?:PackageReference|PackageVersion)\b[^>]*\b(?:Include|Update)\s*=\s*(["'])([^"']+)\1""", text, re.I):
            val = m.group(2).strip().lower()
            if val:
                deps.add(val)
    elif name == "pom.xml":
        no_cmt = re.sub(r"<!--.*?-->", "", text, flags=re.S)
        for dm in re.finditer(r"<dependency\b[^>]*>(.*?)</dependency>", no_cmt, re.S | re.I):
            blk = dm.group(1)
            sc = re.search(r"<scope>\s*([^<\s]+)\s*</scope>", blk, re.I)
            if sc and sc.group(1).strip().lower() == "test":
                continue
            gm = re.search(r"<groupId>\s*([^<\s]+)\s*</groupId>", blk, re.I)
            am = re.search(r"<artifactId>\s*([^<\s]+)\s*</artifactId>", blk, re.I)
            if am:
                g = gm.group(1).strip().lower() if gm else ""
                a = am.group(1).strip().lower()
                deps.add(f"{g}:{a}" if g else a)
    elif name in ("build.gradle", "build.gradle.kts"):
        no_cmt = re.sub(r'("(?:\\.|[^"\\])*"|\'(?:\\.|[^\'\\])*\')|//[^\n]*|/\*.*?\*/', lambda m: m.group(1) or " ", text, flags=re.S)
        cfg_pat = r"\b(?:implementation|api|compile|compileOnly|runtimeOnly|runtime|classpath|ksp|kapt|annotationProcessor)\b"
        for m in re.finditer(cfg_pat + r"""\s*(?:\(\s*|\s+)(["'])([^"'\n]+)\1""", no_cmt):
            coord = m.group(2).strip().lower()
            parts = coord.split(":")
            deps.add(f"{parts[0]}:{parts[1]}" if len(parts) >= 2 else coord)
        for m in re.finditer(cfg_pat + r"""\s*(?:\(\s*|\s+)libs\.([A-Za-z0-9._-]+)""", no_cmt):
            deps.add("libs." + m.group(1).strip().lower())
        for m in re.finditer(cfg_pat + r"""\s*\(?[^;\n]*\bgroup\s*[:=]\s*(["'])([^"']+)\1[^;\n]*\bname\s*[:=]\s*(["'])([^"']+)\3""", no_cmt):
            deps.add(f"{m.group(2).strip().lower()}:{m.group(4).strip().lower()}")
    elif name == "gemfile":
        dev_depth = 0
        for raw in text.splitlines():
            s = _strip_toml_comment(raw).strip()
            if not s:
                continue
            if re.match(r"^group\b.*\bdo\b", s):
                if re.search(r":(?:development|test)\b|['\"](?:development|test)['\"]", s) and not re.search(r":production\b|['\"]production['\"]", s):
                    dev_depth += 1
                continue
            if dev_depth > 0:
                if re.search(r"\bdo\b(?:\s*\|[^|]*\|)?\s*$", s):
                    dev_depth += 1
                elif re.match(r"^end\b", s):
                    dev_depth = max(0, dev_depth - 1)
                continue
            gm = re.match(r"""^gem\s*\(?\s*(["'])([^"']+)\1""", s)
            if gm:
                gname = gm.group(2).strip().lower()
                if gname:
                    deps.add(gname)
    elif name == "composer.json":
        try:
            obj = json.loads(text)
            if not isinstance(obj, dict):
                return {"<parse-error>"}
            req = obj.get("require")
            if isinstance(req, dict):
                for k in req:
                    ks = str(k).strip().lower()
                    if ks and ks != "php":
                        deps.add(ks)
        except Exception:
            return {"<parse-error>"}
    elif name in ("deno.json", "deno.jsonc"):
        try:
            obj = json.loads(_strip_jsonc(text))
            if not isinstance(obj, dict):
                return {"<parse-error>"}
            imps = obj.get("imports")
            if isinstance(imps, dict):
                deps |= {str(k).strip().lower() for k in imps if str(k).strip()}
            scopes = obj.get("scopes")
            if isinstance(scopes, dict):
                for sc_val in scopes.values():
                    if isinstance(sc_val, dict):
                        deps |= {str(k).strip().lower() for k in sc_val if str(k).strip()}
        except Exception:
            return {"<parse-error>"}
    return deps

def detect_new_runtime_deps(base: str, head: str = "HEAD", changed_files: list[str] | None = None) -> list[str]:
    """Detect newly added direct runtime dependencies in manifest files between merge-base(base, head) and head."""
    if not base:
        return []
    files = changed_files
    if files is None:
        files, err = git_diff_names(base, head)
        if err:
            return [f"<git-diff-error>:{err}"]
    manifests = [p for p in files if _is_dep_manifest(p)]
    if not manifests:
        return []
    compare_base = base
    mb = subprocess.run(["git", "merge-base", base, head], capture_output=True, text=True)
    if mb.returncode == 0 and mb.stdout.strip():
        compare_base = mb.stdout.strip()
    specs = [f"{compare_base}:{p}" for p in manifests] + [f"{head}:{p}" for p in manifests]
    blobs = batch_git_cat_files(specs)
    added: list[str] = []
    for p in manifests:
        old_raw = blobs.get(f"{compare_base}:{p}", "")
        new_raw = blobs.get(f"{head}:{p}", "")
        if old_raw == new_raw:
            continue
        old_d = _extract_manifest_deps(p, old_raw)
        new_d = _extract_manifest_deps(p, new_raw)
        for dep in sorted(new_d - old_d):
            added.append(f"{p}:{dep}")
    return added
