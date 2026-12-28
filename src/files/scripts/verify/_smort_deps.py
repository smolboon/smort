#!/usr/bin/env python3
"""Zero-dependency multi-manifest runtime dependency parser & new-dependency detector for smort.
Re-exported via _smort_lib.py so all scripts keep stable `import _smort_lib as S` compatibility."""
from __future__ import annotations
import json, posixpath, re, subprocess, sys
from pathlib import Path

sys.dont_write_bytecode = True
try:
    import tomllib
except ImportError:
    tomllib = None

_BASE_DEP_MANIFEST_NAMES = frozenset({
    "package.json", "pyproject.toml", "requirements.txt", "requirements-prod.txt",
    "requirements.in", "cargo.toml", "go.mod", "pom.xml", "build.gradle",
    "build.gradle.kts", "gemfile", "composer.json", "deno.json", "deno.jsonc",
    "directory.packages.props",
})
EXTRA_DEP_MANIFEST_NAMES = frozenset({
    "workspace.blood", "blood.toml", "package.blood",
    "build.zig.zon",
    "ftlc.toml", "vcpkg.json",
})
DEP_MANIFEST_NAMES = _BASE_DEP_MANIFEST_NAMES | EXTRA_DEP_MANIFEST_NAMES

def _lib():
    """Lazily import _smort_lib on demand to eliminate top-level circular imports."""
    self_dir = str(Path(__file__).resolve().parent)
    if self_dir not in sys.path:
        sys.path.insert(0, self_dir)
    import _smort_lib
    return _smort_lib

def norm_rel_path(path: str) -> str:
    """Normalize a repository-relative POSIX path without stripping leading dots from dotfiles."""
    p = (path or "").strip().replace("\\", "/")
    if not p:
        return ""
    trail = p.endswith("/")
    while p.startswith("./"):
        p = p[2:]
    p = p.lstrip("/")
    if not p:
        return ""
    np = posixpath.normpath(p)
    if np == ".":
        return "" if trail else "."
    np = np.lstrip("/")
    return (np + "/") if (trail and not np.endswith("/")) else np

def _is_dep_manifest(path: str) -> bool:
    norm = norm_rel_path(path).lower()
    if not norm:
        return False
    name = Path(norm).name
    lib_mod = sys.modules.get("_smort_lib")
    lib_names = getattr(lib_mod, "DEP_MANIFEST_NAMES", ()) if lib_mod is not None else ()
    if name in DEP_MANIFEST_NAMES or name in lib_names or name.endswith(".csproj"):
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
            out.append(" ")
            while i + 1 < n and not (text[i] == "*" and text[i + 1] == "/"):
                i += 1
            i = min(n, i + 2)
            continue
        out.append(ch)
        i += 1
    cleaned = "".join(out)
    res: list[str] = []
    i, n = 0, len(cleaned)
    in_str = False
    while i < n:
        ch = cleaned[i]
        if in_str:
            res.append(ch)
            if ch == "\\" and i + 1 < n:
                res.append(cleaned[i + 1])
                i += 2
                continue
            if ch == '"':
                in_str = False
            i += 1
            continue
        if ch == '"':
            in_str = True
            res.append(ch)
            i += 1
            continue
        if ch == ",":
            j = i + 1
            while j < n and cleaned[j].isspace():
                j += 1
            if j < n and cleaned[j] in ("}", "]"):
                i += 1
                continue
        res.append(ch)
        i += 1
    return "".join(res)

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
    brace_depth = 0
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
        if brace_depth > 0:
            brace_depth = max(0, brace_depth + _brace_delta_outside_strings(s))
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
            km = re.match(r"""^(?:["']([^"']+)["']|([A-Za-z0-9_-]+)(?:\.[A-Za-z0-9._-]+)?)\s*=""", s)
            if km:
                k = (km.group(1) or km.group(2) or "").strip().lower()
                if k and k != "python":
                    deps.add(k)
                rhs = s.split("=", 1)[1]
                brace_depth = max(0, _brace_delta_outside_strings(rhs))
    if array_mode and array_buf:
        _flush_array()
    return deps

def _split_toml_table_key(hdr: str) -> list[str]:
    """Split a TOML table header (without surrounding []) on dots outside single/double quotes."""
    parts: list[str] = []
    cur: list[str] = []
    in_q = ""
    i, n = 0, len(hdr)
    while i < n:
        ch = hdr[i]
        if in_q == '"':
            if ch == "\\" and i + 1 < n:
                cur.append(hdr[i + 1])
                i += 2
                continue
            if ch == '"':
                in_q = ""
            else:
                cur.append(ch)
        elif in_q == "'":
            if ch == "'":
                in_q = ""
            else:
                cur.append(ch)
        elif ch in ('"', "'"):
            in_q = ch
        elif ch == ".":
            tok = "".join(cur).strip()
            if tok:
                parts.append(tok)
            cur = []
        else:
            cur.append(ch)
        i += 1
    tok = "".join(cur).strip()
    if tok:
        parts.append(tok)
    return parts

def _parse_cargo_fallback(text: str) -> set[str]:
    deps: set[str] = set()
    in_dep_table = False
    brace_depth = 0
    for raw in text.splitlines():
        s = _strip_toml_comment(raw).strip()
        if not s:
            continue
        if brace_depth > 0:
            brace_depth = max(0, brace_depth + _brace_delta_outside_strings(s))
            continue
        if s.startswith("[") and s.endswith("]") and not s.startswith("[["):
            parts = _split_toml_table_key(s[1:-1].strip())
            parts_l = [p.lower() for p in parts]
            in_dep_table = False
            if parts_l in (["dependencies"], ["build-dependencies"], ["workspace", "dependencies"]):
                in_dep_table = True
            elif len(parts_l) == 3 and parts_l[0] == "target" and parts_l[2] in ("dependencies", "build-dependencies"):
                in_dep_table = True
            elif (
                (len(parts_l) == 2 and parts_l[0] in ("dependencies", "build-dependencies"))
                or (len(parts_l) == 3 and parts_l[0] == "workspace" and parts_l[1] == "dependencies")
                or (len(parts_l) == 4 and parts_l[0] == "target" and parts_l[2] in ("dependencies", "build-dependencies"))
            ):
                crate = parts[-1].strip().lower()
                if crate:
                    deps.add(crate)
            continue
        if in_dep_table:
            km = re.match(r"""^(?:["']([^"']+)["']|([A-Za-z0-9_-]+)(?:\.[A-Za-z0-9._-]+)?)\s*=""", s)
            if km:
                crate = (km.group(1) or km.group(2) or "").strip().lower()
                if crate:
                    deps.add(crate)
                rhs = s.split("=", 1)[1]
                brace_depth = max(0, _brace_delta_outside_strings(rhs))
    return deps

_BLOOD_RUNTIME_SECTIONS = frozenset({"deps", "dependencies"})
_BLOOD_IGNORED_SECTIONS = frozenset({
    "dev_dependencies", "dev-dependencies", "dev_deps", "dev-deps",
    "test_dependencies", "test-dependencies", "test_deps", "test-deps",
    "devdependencies", "testdependencies",
})
_BLOOD_CONTAINER_BLOCKS = frozenset({
    "workspace", "package", "project", "manifest", "module", "target",
})

def _clean_dep_token(raw: str) -> str:
    s = (raw or "").strip()
    if not s:
        return ""
    m = re.match(r"^(@?[A-Za-z0-9][A-Za-z0-9._/-]*)", s)
    if not m:
        return ""
    name = m.group(1)
    at_idx = name.find("@", 1)
    if at_idx != -1:
        name = name[:at_idx]
    return name.strip().lower()

def _brace_delta_outside_strings(s: str) -> int:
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
        elif ch == "{":
            delta += 1
        elif ch == "}":
            delta -= 1
        i += 1
    return delta

def _strip_blood_comments(text: str, *, strip_hash: bool = True, toml_literal_single_quotes: bool = False) -> str:
    """Strip //, /* */, and optionally # comments outside string literals while preserving newlines."""
    out: list[str] = []
    i, n = 0, len(text)
    while i < n:
        ch = text[i]
        if ch in ('"', "'") and text[i : i + 3] == ch * 3:
            q3 = ch * 3
            out.append(q3)
            i += 3
            while i < n:
                if ch == '"' and text[i] == "\\" and i + 1 < n:
                    out.append(text[i : i + 2])
                    i += 2
                    continue
                if text[i : i + 3] == q3 and text[i + 3 : i + 4] != ch:
                    out.append(q3)
                    i += 3
                    break
                out.append(text[i])
                i += 1
            continue
        if ch in ('"', "'"):
            q = ch
            out.append(q)
            i += 1
            while i < n:
                c = text[i]
                if c == "\\" and i + 1 < n and (q == '"' or (not toml_literal_single_quotes and text[i + 1] in ("'", "\\"))):
                    out.append(text[i : i + 2])
                    i += 2
                    continue
                out.append(c)
                i += 1
                if c == q or c == "\n":
                    break
            continue
        if ch == "/" and i + 1 < n and text[i + 1] == "/":
            i += 2
            while i < n and text[i] != "\n":
                i += 1
            continue
        if ch == "/" and i + 1 < n and text[i + 1] == "*":
            i += 2
            out.append(" ")
            while i + 1 < n and not (text[i] == "*" and text[i + 1] == "/"):
                if text[i] == "\n":
                    out.append("\n")
                i += 1
            i = min(n, i + 2)
            continue
        if strip_hash and ch == "#":
            i += 1
            while i < n and text[i] != "\n":
                i += 1
            continue
        out.append(ch)
        i += 1
    return "".join(out)

def _tokenize_blood(text: str) -> list[tuple[str, str]]:
    cleaned = _strip_blood_comments(text, strip_hash=True)
    toks: list[tuple[str, str]] = []
    i, n = 0, len(cleaned)
    while i < n:
        ch = cleaned[i]
        if ch == "\n":
            toks.append(("NL", "\n"))
            i += 1
            continue
        if ch in (" ", "\t", "\r", "\f", "\v"):
            i += 1
            continue
        if ch in ('"', "'") and cleaned[i : i + 3] == ch * 3:
            q3 = ch * 3
            i += 3
            buf: list[str] = []
            while i < n:
                if ch == '"' and cleaned[i] == "\\" and i + 1 < n:
                    buf.append(cleaned[i + 1])
                    i += 2
                    continue
                if cleaned[i : i + 3] == q3 and cleaned[i + 3 : i + 4] != ch:
                    i += 3
                    break
                buf.append(cleaned[i])
                i += 1
            toks.append(("STR", "".join(buf)))
            continue
        if ch in ('"', "'"):
            q = ch
            i += 1
            buf = []
            while i < n:
                c = cleaned[i]
                if c == "\\" and i + 1 < n and (q == '"' or cleaned[i + 1] in ("'", "\\")):
                    buf.append(cleaned[i + 1])
                    i += 2
                    continue
                if c == q:
                    i += 1
                    break
                if c == "\n":
                    break
                buf.append(c)
                i += 1
            toks.append(("STR", "".join(buf)))
            continue
        if ch in ("{", "}", "[", "]", "(", ")", "=", ":", ",", ";", "."):
            toks.append(("SYM", ch))
            i += 1
            continue
        if ch.isalpha() or ch == "_":
            start = i
            i += 1
            while i < n and (cleaned[i].isalnum() or cleaned[i] in ("_", "-")):
                i += 1
            toks.append(("IDENT", cleaned[start:i]))
            continue
        start = i
        i += 1
        while i < n and not cleaned[i].isspace() and cleaned[i] not in ('"', "'", "{", "}", "[", "]", "(", ")", "=", ":", ",", ";", "."):
            i += 1
        toks.append(("OTHER", cleaned[start:i]))
    return toks

def _skip_balanced_tokens(toks: list[tuple[str, str]], i: int, open_ch: str, close_ch: str) -> int:
    n = len(toks)
    if i >= n or toks[i] != ("SYM", open_ch):
        return i
    depth = 1
    i += 1
    while i < n and depth > 0:
        if toks[i] == ("SYM", open_ch):
            depth += 1
        elif toks[i] == ("SYM", close_ch):
            depth -= 1
        i += 1
    return i

def _skip_blood_value(toks: list[tuple[str, str]], i: int) -> int:
    n = len(toks)
    while i < n:
        kind, val = toks[i]
        if kind == "NL" or (kind == "SYM" and val in (",", ";", "}", "]", ")")):
            break
        if kind == "SYM" and val == "{":
            return _skip_balanced_tokens(toks, i, "{", "}")
        if kind == "SYM" and val == "[":
            return _skip_balanced_tokens(toks, i, "[", "]")
        if kind == "SYM" and val == "(":
            i = _skip_balanced_tokens(toks, i, "(", ")")
            continue
        i += 1
    return i

def _extract_blood_array_deps(toks: list[tuple[str, str]], i: int, deps: set[str]) -> int:
    n = len(toks)
    if i >= n or toks[i] != ("SYM", "["):
        return i
    i += 1
    while i < n:
        kind, val = toks[i]
        if kind == "SYM" and val == "]":
            return i + 1
        if kind == "STR":
            nm = _clean_dep_token(val)
            if nm:
                deps.add(nm)
            i += 1
            continue
        if kind == "SYM" and val == "{":
            end_i = _skip_balanced_tokens(toks, i, "{", "}")
            obj_depth = 0
            j = i + 1
            while j < end_i - 1:
                tk, tv = toks[j]
                if tk == "SYM" and tv == "{":
                    obj_depth += 1
                    j += 1
                    continue
                if tk == "SYM" and tv == "}":
                    obj_depth = max(0, obj_depth - 1)
                    j += 1
                    continue
                if (
                    obj_depth == 0
                    and tk in ("IDENT", "STR")
                    and tv.lower() == "name"
                    and j + 2 < end_i - 1
                    and toks[j + 1][0] == "SYM"
                    and toks[j + 1][1] in ("=", ":")
                    and toks[j + 2][0] == "STR"
                ):
                    nm = _clean_dep_token(toks[j + 2][1])
                    if nm:
                        deps.add(nm)
                    j += 3
                    continue
                j += 1
            i = end_i
            continue
        if kind == "SYM" and val == "[":
            i = _skip_balanced_tokens(toks, i, "[", "]")
            continue
        i += 1
    return i

def _extract_blood_toml_dict(data: dict) -> set[str]:
    deps: set[str] = set()
    def _collect(val) -> None:
        if isinstance(val, dict):
            for k in val:
                ks = str(k).strip().lower()
                if ks:
                    deps.add(ks)
        elif isinstance(val, list):
            for item in val:
                if isinstance(item, str):
                    nm = _clean_dep_token(item)
                    if nm:
                        deps.add(nm)
                elif isinstance(item, dict):
                    nm_raw = item.get("name")
                    if isinstance(nm_raw, str):
                        nm = _clean_dep_token(nm_raw)
                        if nm:
                            deps.add(nm)
    for sec in ("dependencies", "deps"):
        _collect(data.get(sec))
    for parent in ("workspace", "package"):
        sub = data.get(parent)
        if isinstance(sub, dict):
            for sec in ("dependencies", "deps"):
                _collect(sub.get(sec))
    tgt = data.get("target")
    if isinstance(tgt, dict):
        for cfg_v in tgt.values():
            if isinstance(cfg_v, dict):
                for sec in ("dependencies", "deps"):
                    _collect(cfg_v.get(sec))
    return deps

def _parse_blood_dsl(text: str) -> set[str]:
    """Parse workspace.blood, package.blood, or blood.toml (brace blocks, TOML sections, dep declarations)."""
    toks = _tokenize_blood(text)
    deps: set[str] = set()
    block_stack: list[str] = []
    toml_section_mode = "none"
    at_line_start = True
    i, n = 0, len(toks)
    while i < n:
        kind, val = toks[i]
        if kind == "NL":
            at_line_start = True
            i += 1
            continue
        if kind == "SYM" and val in (",", ";"):
            at_line_start = False
            i += 1
            continue
        if kind == "SYM" and val == "}":
            if block_stack:
                block_stack.pop()
            at_line_start = False
            i += 1
            continue
        cur_block = block_stack[-1] if block_stack else None
        if cur_block in ("ignored", "value"):
            if kind == "SYM" and val == "{":
                i = _skip_balanced_tokens(toks, i, "{", "}")
            else:
                i += 1
            at_line_start = False
            continue
        if not block_stack and at_line_start and kind == "SYM" and val == "[":
            if i + 1 < n and toks[i + 1] == ("SYM", "["):
                toml_section_mode = "none"
                while i < n and toks[i][0] != "NL":
                    i += 1
                at_line_start = False
                continue
            parts: list[str] = []
            j = i + 1
            valid_hdr = False
            while j < n and toks[j][0] != "NL":
                if toks[j] == ("SYM", "]"):
                    valid_hdr = True
                    break
                if toks[j][0] in ("IDENT", "STR") or (
                    toks[j][0] == "OTHER" and re.fullmatch(r"[A-Za-z0-9_-]+", toks[j][1])
                ):
                    parts.append(toks[j][1])
                elif toks[j] != ("SYM", "."):
                    break
                j += 1
            if valid_hdr and parts:
                parts_l = [p.lower() for p in parts]
                if any(p in _BLOOD_IGNORED_SECTIONS for p in parts_l):
                    toml_section_mode = "ignored"
                elif parts_l in (
                    ["dependencies"], ["deps"],
                    ["workspace", "dependencies"], ["workspace", "deps"],
                    ["package", "dependencies"], ["package", "deps"],
                ) or (len(parts_l) == 3 and parts_l[0] == "target" and parts_l[2] in _BLOOD_RUNTIME_SECTIONS):
                    toml_section_mode = "runtime"
                elif len(parts_l) >= 2 and parts_l[-2] in _BLOOD_RUNTIME_SECTIONS and (
                    len(parts_l) == 2 or parts_l[0] in ("workspace", "package", "target")
                ):
                    nm = _clean_dep_token(parts[-1])
                    if nm:
                        deps.add(nm)
                    toml_section_mode = "subtable"
                else:
                    toml_section_mode = "none"
                i = j + 1
                at_line_start = False
                continue
        if cur_block == "runtime" or (cur_block is None and toml_section_mode == "runtime"):
            mode = "runtime"
        elif cur_block is None and toml_section_mode in ("ignored", "subtable"):
            mode = "ignored"
        else:
            mode = "root"
        if mode == "ignored":
            if kind == "SYM" and val == "{":
                i = _skip_balanced_tokens(toks, i, "{", "}")
            elif kind == "SYM" and val == "[":
                i = _skip_balanced_tokens(toks, i, "[", "]")
            else:
                i += 1
            at_line_start = False
            continue
        at_line_start = False
        # Handle explicit `dep "name" ...` / `dep("name", ...)` / `dep name ...` declarations
        if kind == "IDENT" and val.lower() == "dep":
            nxt = toks[i + 1] if i + 1 < n else None
            if nxt is not None and nxt not in (("SYM", "="), ("SYM", ":"), ("SYM", ".")):
                j = i + 1
                if toks[j] == ("SYM", "("):
                    if j + 1 < n and toks[j + 1][0] in ("STR", "IDENT"):
                        nm = _clean_dep_token(toks[j + 1][1])
                        if nm:
                            deps.add(nm)
                    i = _skip_balanced_tokens(toks, j, "(", ")")
                    continue
                if toks[j][0] in ("STR", "IDENT"):
                    nm = _clean_dep_token(toks[j][1])
                    if nm:
                        deps.add(nm)
                    i = _skip_blood_value(toks, j + 1)
                    continue
        if mode == "runtime":
            if kind in ("IDENT", "STR") or (kind == "OTHER" and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]*", val)):
                j = i + 1
                while j + 1 < n and toks[j] == ("SYM", ".") and toks[j + 1][0] in ("IDENT", "STR", "OTHER"):
                    j += 2
                if j < n and toks[j][0] == "SYM" and toks[j][1] in ("=", ":"):
                    nm = _clean_dep_token(val)
                    if nm:
                        deps.add(nm)
                    i = _skip_blood_value(toks, j + 1)
                    continue
                if j < n and toks[j] == ("SYM", "{"):
                    nm = _clean_dep_token(val)
                    if nm:
                        deps.add(nm)
                    i = _skip_balanced_tokens(toks, j, "{", "}")
                    continue
                if kind == "STR":
                    nm = _clean_dep_token(val)
                    if nm:
                        deps.add(nm)
                    i = _skip_blood_value(toks, i + 1)
                    continue
            if kind == "SYM" and val == "{":
                i = _skip_balanced_tokens(toks, i, "{", "}")
                continue
            i += 1
            continue
        # mode == "root"
        if kind in ("IDENT", "STR"):
            parts = [val]
            j = i + 1
            while j + 1 < n and toks[j] == ("SYM", ".") and toks[j + 1][0] in ("IDENT", "STR"):
                parts.append(toks[j + 1][1])
                j += 2
            last_l = parts[-1].lower()
            any_ignored = any(p.lower() in _BLOOD_IGNORED_SECTIONS for p in parts)
            has_assign = j < n and toks[j][0] == "SYM" and toks[j][1] in ("=", ":")
            k = j + 1 if has_assign else j
            if any_ignored or last_l in _BLOOD_RUNTIME_SECTIONS:
                k_nl = k
                while k_nl < n and toks[k_nl][0] == "NL":
                    k_nl += 1
                if k_nl < n and toks[k_nl] in (("SYM", "{"), ("SYM", "[")):
                    k = k_nl
            if any_ignored:
                if k < n and toks[k] == ("SYM", "{"):
                    block_stack.append("ignored")
                    i = k + 1
                    continue
                if k < n and toks[k] == ("SYM", "["):
                    i = _skip_balanced_tokens(toks, k, "[", "]")
                    continue
                if has_assign:
                    i = _skip_blood_value(toks, k)
                    continue
                i = k
                continue
            if last_l in _BLOOD_RUNTIME_SECTIONS:
                if k < n and toks[k] == ("SYM", "{"):
                    block_stack.append("runtime")
                    i = k + 1
                    continue
                if k < n and toks[k] == ("SYM", "["):
                    i = _extract_blood_array_deps(toks, k, deps)
                    continue
                if has_assign:
                    i = _skip_blood_value(toks, k)
                    continue
                i = k
                continue
            if len(parts) == 1 and parts[0].lower() in _BLOOD_CONTAINER_BLOCKS:
                m = k
                while m < n and toks[m][0] != "NL" and toks[m] not in (("SYM", "{"), ("SYM", "}")):
                    if toks[m] == ("SYM", "("):
                        m = _skip_balanced_tokens(toks, m, "(", ")")
                    elif toks[m] == ("SYM", "["):
                        m = _skip_balanced_tokens(toks, m, "[", "]")
                    else:
                        m += 1
                m_nl = m
                while m_nl < n and toks[m_nl][0] == "NL":
                    m_nl += 1
                if m_nl < n and toks[m_nl] == ("SYM", "{"):
                    block_stack.append("root")
                    i = m_nl + 1
                    continue
                i = m
                continue
            if has_assign:
                i = _skip_blood_value(toks, k)
                continue
            if k < n and toks[k] == ("SYM", "{"):
                block_stack.append("value")
                i = k + 1
                continue
            if k + 1 < n and toks[k][0] in ("STR", "IDENT") and toks[k + 1] == ("SYM", "{"):
                block_stack.append("value")
                i = k + 2
                continue
        if kind == "SYM" and val == "{":
            block_stack.append("value")
            i += 1
            continue
        i += 1
    return deps

def _tokenize_zig_zon(text: str) -> list[tuple[str, str]]:
    """Tokenize Zig ZON text, stripping // comments and handling strings, \\\\ multiline strings, and @\"...\" idents."""
    toks: list[tuple[str, str]] = []
    i, n = 0, len(text)
    while i < n:
        ch = text[i]
        if ch.isspace():
            i += 1
            continue
        if ch == "/" and i + 1 < n and text[i + 1] == "/":
            i += 2
            while i < n and text[i] != "\n":
                i += 1
            continue
        if ch == "\\" and i + 1 < n and text[i + 1] == "\\":
            i += 2
            start = i
            while i < n and text[i] != "\n":
                i += 1
            toks.append(("STR", text[start:i]))
            continue
        if ch == "@" and i + 1 < n and text[i + 1] == '"':
            i += 2
            buf: list[str] = []
            while i < n:
                c = text[i]
                if c == "\\" and i + 1 < n:
                    buf.append(text[i + 1])
                    i += 2
                    continue
                if c == '"':
                    i += 1
                    break
                buf.append(c)
                i += 1
            toks.append(("QIDENT", "".join(buf)))
            continue
        if ch == '"':
            i += 1
            buf = []
            while i < n:
                c = text[i]
                if c == "\\" and i + 1 < n:
                    buf.append(text[i + 1])
                    i += 2
                    continue
                if c == '"':
                    i += 1
                    break
                buf.append(c)
                i += 1
            toks.append(("STR", "".join(buf)))
            continue
        if ch == "'":
            i += 1
            while i < n:
                c = text[i]
                if c == "\\" and i + 1 < n:
                    i += 2
                    continue
                i += 1
                if c == "'":
                    break
            toks.append(("CHAR", ""))
            continue
        if ch in (".", "{", "}", "=", ","):
            toks.append(("SYM", ch))
            i += 1
            continue
        if ch.isalpha() or ch == "_":
            start = i
            i += 1
            while i < n and (text[i].isalnum() or text[i] == "_"):
                i += 1
            toks.append(("IDENT", text[start:i]))
            continue
        start = i
        i += 1
        while i < n and not text[i].isspace() and text[i] not in (".", "{", "}", "=", ",", '"', "'", "/", "\\", "@"):
            i += 1
        toks.append(("OTHER", text[start:i]))
    return toks

def _parse_zig_zon(text: str) -> set[str]:
    """Extract top-level dependency keys inside `.dependencies = .{ ... }` of build.zig.zon."""
    toks = _tokenize_zig_zon((text or "").lstrip("\ufeff"))
    deps: set[str] = set()
    n = len(toks)
    if not n:
        return deps
    root_depth = 1 if (n >= 2 and toks[0] == ("SYM", ".") and toks[1] == ("SYM", "{")) else 0
    brace_depth = 0
    i = 0
    while i < n:
        kind, val = toks[i]
        if kind == "SYM" and val == "{":
            brace_depth += 1
            i += 1
            continue
        if kind == "SYM" and val == "}":
            brace_depth = max(0, brace_depth - 1)
            i += 1
            continue
        if (
            brace_depth == root_depth
            and kind == "SYM"
            and val == "."
            and i + 2 < n
            and toks[i + 1][0] in ("IDENT", "QIDENT")
            and toks[i + 1][1] == "dependencies"
            and toks[i + 2] == ("SYM", "=")
        ):
            j = i + 3
            if j < n and toks[j] == ("SYM", "."):
                j += 1
            if j < n and toks[j] == ("SYM", "{"):
                brace_depth += 1
                dep_depth = brace_depth
                j += 1
                while j < n and brace_depth >= dep_depth:
                    tk, tv = toks[j]
                    if tk == "SYM" and tv == "{":
                        brace_depth += 1
                        j += 1
                        continue
                    if tk == "SYM" and tv == "}":
                        brace_depth -= 1
                        j += 1
                        if brace_depth < dep_depth:
                            break
                        continue
                    if (
                        brace_depth == dep_depth
                        and tk == "SYM"
                        and tv == "."
                        and j + 2 < n
                        and toks[j + 1][0] in ("IDENT", "QIDENT", "STR")
                        and toks[j + 2] == ("SYM", "=")
                    ):
                        pkg = toks[j + 1][1].strip().lower()
                        if pkg:
                            deps.add(pkg)
                        j += 3
                        continue
                    j += 1
                i = j
                continue
        i += 1
    return deps

def _parse_ftlc_fallback(text: str) -> set[str]:
    deps: set[str] = set()
    in_dep_table = False
    brace_depth = 0
    for raw in text.splitlines():
        s = _strip_toml_comment(raw).strip()
        if not s:
            continue
        if brace_depth > 0:
            brace_depth = max(0, brace_depth + _brace_delta_outside_strings(s))
            continue
        if s.startswith("[") and s.endswith("]") and not s.startswith("[["):
            hdr = re.sub(r"\s+", "", s[1:-1]).strip()
            hdr_l = hdr.lower()
            in_dep_table = False
            if hdr_l in ("dependencies", "workspace.dependencies"):
                in_dep_table = True
            else:
                sm = re.match(
                    r"""^(?:workspace\.)?dependencies\.(?:["']([^"']+)["']|([A-Za-z0-9._-]+))$""",
                    hdr,
                    re.I,
                )
                if sm:
                    pkg = (sm.group(1) or sm.group(2) or "").strip().lower()
                    if pkg:
                        deps.add(pkg)
            continue
        if in_dep_table:
            km = re.match(r"""^(?:["']([^"']+)["']|([A-Za-z0-9_-]+)(?:\.[A-Za-z0-9._-]+)?)\s*=""", s)
            if km:
                pkg = (km.group(1) or km.group(2) or "").strip().lower()
                if pkg:
                    deps.add(pkg)
                rhs = s.split("=", 1)[1]
                brace_depth = max(0, _brace_delta_outside_strings(rhs))
    return deps

def _extract_manifest_deps(path: str, text: str) -> set[str]:
    """Extract direct runtime dependency names from all 13+ ecosystem manifests (stdlib only)."""
    text = (text or "").lstrip("\ufeff")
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
        def _unq_go(tok: str) -> str:
            t = tok.strip()
            if len(t) >= 2 and t[0] == t[-1] and t[0] in ('"', "`"):
                return t[1:-1].strip().lower()
            return t.lower()
        def _add_go_entry(kind: str, body: str) -> None:
            b = body.strip()
            if not b:
                return
            if kind == "require":
                parts = b.split()
                if parts:
                    nm = _unq_go(parts[0])
                    if nm:
                        deps.add(nm)
            elif kind == "replace":
                if "=>" in b:
                    lhs, rhs = b.split("=>", 1)
                    lt = lhs.strip().split()
                    rt = rhs.strip().split()
                    if lt and rt:
                        deps.add(f"replace:{_unq_go(lt[0])}->{_unq_go(rt[0])}")
            elif kind == "tool":
                parts = b.split()
                if parts:
                    nm = _unq_go(parts[0])
                    if nm:
                        deps.add(f"tool:{nm}")
        block = ""
        for raw in text.splitlines():
            s = raw.split("//", 1)[0].strip()
            if not s:
                continue
            m_one = re.match(r"^(require|replace|tool)\s*\((.+)\)$", s)
            if m_one:
                _add_go_entry(m_one.group(1), m_one.group(2))
                continue
            m_blk = re.match(r"^(require|replace|tool)\s*\($", s)
            if m_blk:
                block = m_blk.group(1)
                continue
            if block:
                if s.startswith(")"):
                    block = ""
                    continue
                _add_go_entry(block, s)
                continue
            m_req = re.match(r"^require\s+(.+)$", s)
            if m_req:
                _add_go_entry("require", m_req.group(1))
                continue
            m_rep = re.match(r"^replace\s+(.+)$", s)
            if m_rep:
                _add_go_entry("replace", m_rep.group(1))
                continue
            m_tool = re.match(r"^tool\s+(.+)$", s)
            if m_tool:
                _add_go_entry("tool", m_tool.group(1))
    elif name.endswith(".csproj") or name == "directory.packages.props":
        no_cmt = re.sub(r"<!--.*?-->", "", text, flags=re.S)
        for m in re.finditer(r"""<(?:PackageReference|PackageVersion)\b[^>]*\b(?:Include|Update)\s*=\s*(["'])([^"']+)\1""", no_cmt, re.I):
            val = m.group(2).strip().lower()
            if val:
                deps.add(val)
    elif name == "pom.xml":
        no_cmt = re.sub(r"<!--.*?-->", "", text, flags=re.S)
        for dm in re.finditer(r"<dependency\b[^>]*>(.*?)</dependency>", no_cmt, re.S | re.I):
            blk = re.sub(r"<exclusions\b[^>]*>.*?</exclusions>", "", dm.group(1), flags=re.S | re.I)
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
        cfg_re = re.compile(cfg_pat)
        grp_re = re.compile(r"""\bgroup\s*[:=]\s*(["'])([^"']+)\1""")
        nam_re = re.compile(r"""\bname\s*[:=]\s*(["'])([^"']+)\1""")
        for stmt in re.split(r"[\n;]", no_cmt):
            mc = cfg_re.search(stmt)
            if not mc:
                continue
            tail = stmt[mc.end():]
            mg = grp_re.search(tail)
            mn = nam_re.search(tail)
            if mg and mn:
                deps.add(f"{mg.group(2).strip().lower()}:{mn.group(2).strip().lower()}")
    elif name == "gemfile":
        dev_depth = 0
        for raw in text.splitlines():
            s = _strip_toml_comment(raw).strip()
            if not s:
                continue
            if dev_depth > 0:
                if re.match(r"^end\b", s):
                    dev_depth = max(0, dev_depth - 1)
                elif re.search(r"\bdo\b(?:\s*\|[^|]*\|)?\s*$", s) or (
                    re.match(r"^(?:if|unless|case|begin|while|until|for|def|class|module)\b", s)
                    and not re.search(r"\bend\s*$", s)
                ):
                    dev_depth += 1
                continue
            if re.match(r"^group\b.*\bdo\b", s):
                if re.search(r":(?:development|test)\b|['\"](?:development|test)['\"]", s) and not re.search(r":production\b|['\"]production['\"]", s):
                    dev_depth += 1
                continue
            gm = re.match(r"""^gem\s*\(?\s*(["'])([^"']+)\1(.*)$""", s)
            if gm:
                tail = gm.group(3)
                m_grp = re.search(r"""(?:^|,)\s*(?::groups?\s*=>|groups?\s*:)\s*(\[[^\]]*\]|:[A-Za-z0-9_]+|["'][^"']+["'])""", tail)
                if m_grp:
                    g_spec = m_grp.group(1)
                    if re.search(r":(?:development|test)\b|['\"](?:development|test)['\"]", g_spec) and not re.search(r":production\b|['\"]production['\"]", g_spec):
                        continue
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
    elif name == "blood.toml":
        parsed_toml = None
        if tomllib is not None:
            try:
                parsed_toml = tomllib.loads(text)
            except Exception:
                cleaned = _strip_blood_comments(text, strip_hash=False, toml_literal_single_quotes=True)
                try:
                    parsed_toml = tomllib.loads(cleaned)
                except Exception:
                    parsed_toml = None
        if isinstance(parsed_toml, dict):
            deps |= _extract_blood_toml_dict(parsed_toml)
        else:
            deps |= _parse_blood_dsl(text)
    elif name in ("workspace.blood", "package.blood"):
        deps |= _parse_blood_dsl(text)
    elif name == "build.zig.zon":
        deps |= _parse_zig_zon(text)
    elif name == "ftlc.toml":
        if tomllib is not None:
            try:
                data = tomllib.loads(text)
            except Exception:
                return {"<parse-error>"}
            raw_deps = data.get("dependencies")
            if isinstance(raw_deps, dict):
                deps |= {str(k).strip().lower() for k in raw_deps if str(k).strip()}
            elif isinstance(raw_deps, list):
                for item in raw_deps:
                    if isinstance(item, str):
                        nm = _clean_dep_token(item)
                        if nm:
                            deps.add(nm)
            ws = data.get("workspace")
            if isinstance(ws, dict) and isinstance(ws.get("dependencies"), dict):
                deps |= {str(k).strip().lower() for k in ws["dependencies"] if str(k).strip()}
        else:
            deps |= _parse_ftlc_fallback(text)
    elif name == "vcpkg.json":
        try:
            obj = json.loads(text)
            if not isinstance(obj, dict):
                return {"<parse-error>"}
            raw_deps = obj.get("dependencies")
            if isinstance(raw_deps, list):
                for item in raw_deps:
                    if isinstance(item, str):
                        s = item.strip().lower()
                        if s:
                            deps.add(s)
                    elif isinstance(item, dict):
                        nm = item.get("name")
                        if isinstance(nm, str) and nm.strip():
                            deps.add(nm.strip().lower())
        except Exception:
            return {"<parse-error>"}
    return deps

def detect_new_runtime_deps(base: str, head: str = "HEAD", changed_files: list[str] | None = None) -> list[str]:
    """Detect newly added direct runtime dependencies in manifest files between merge-base(base, head) and head."""
    if not base:
        return []
    files = changed_files
    if files is None:
        files, err = _lib().git_diff_names(base, head)
        if err:
            return [f"<git-diff-error>:{err}"]
    manifests = list(dict.fromkeys(norm_rel_path(p) for p in files if _is_dep_manifest(p) and norm_rel_path(p)))
    if not manifests:
        return []
    compare_base = base
    mb = subprocess.run(["git", "merge-base", base, head], capture_output=True, text=True)
    if mb.returncode == 0 and mb.stdout.strip():
        compare_base = mb.stdout.strip()
    specs = [f"{compare_base}:{p}" for p in manifests] + [f"{head}:{p}" for p in manifests]
    blobs = _lib().batch_git_cat_files(specs)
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
