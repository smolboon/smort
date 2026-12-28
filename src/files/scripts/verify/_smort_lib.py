#!/usr/bin/env python3
"""Shared zero-dependency core for all smort verification & coordination scripts (Python 3 stdlib + git only)."""
from __future__ import annotations
import datetime, hashlib, io, json, math, os, posixpath, re, secrets, subprocess, sys, tempfile, threading, time
from pathlib import Path
try:
    import fcntl
except ImportError:
    fcntl = None

sys.dont_write_bytecode = True
if __name__ == "__main__":
    sys.modules["_smort_lib"] = sys.modules["__main__"]

SECRET_RE = re.compile(
    r"(?s:-----BEGIN [A-Z0-9 ]*PRIVATE KEY(?: BLOCK)?-----"
    r"(?:.*?-----END [A-Z0-9 ]*PRIVATE KEY(?: BLOCK)?-----|(?:[^\n]*\n){0,40}[^\n]*))"
    r"|(?<![A-Za-z0-9])(?:AKIA|ASIA)[0-9A-Z]{16}(?![A-Za-z0-9])"
    r"|(?<![A-Za-z0-9])gh[pousr]_[A-Za-z0-9]{36,}"
    r"|(?<![A-Za-z0-9])github_pat_[A-Za-z0-9_]{22,}"
    r"|(?<![A-Za-z0-9])xox[abeoprs]-[A-Za-z0-9-]{10,}"
    r"|(?<![A-Za-z0-9])[sr]k_(?:live|test)_[A-Za-z0-9]{10,}"
    r"|(?<![A-Za-z0-9])sk-(?:ant-|proj-)?(?=[A-Za-z0-9_-]*[0-9])[A-Za-z0-9_-]{20,}"
    r"|(?<![A-Za-z0-9])AIza[0-9A-Za-z_-]{35}"
    r"|(?<![A-Za-z0-9])npm_[A-Za-z0-9]{36}(?![A-Za-z0-9])"
    r"|(?<![A-Za-z0-9])pypi-[A-Za-z0-9_-]{30,}"
    r"|(?<![A-Za-z0-9])hf_[A-Za-z0-9]{30,}(?![A-Za-z0-9])"
    r"|(?<![A-Za-z0-9])SG\.[A-Za-z0-9_-]{22}\.[A-Za-z0-9_-]{43}"
    r"|(?<![A-Za-z0-9])SK[0-9a-f]{32}(?![0-9a-f])"
    r"|https://hooks\.slack\.com/services/T[A-Z0-9]+/B[A-Z0-9]+/[A-Za-z0-9]+"
    r"|(?<![A-Za-z0-9])eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{2,}\.[A-Za-z0-9_-]{10,}"
    r"|(?<=\bBearer )[A-Za-z0-9._~+/=-]{16,}"
    r"|(?<=://)[^\s/:@]*:[^\s/?#@]+(?=@[^\s@/?#]+)"
)

A1_SENSITIVE_DEFAULT = (
    "auth", "oauth", "rbac", "billing", "payment", "migration", "schema",
    "infra", "terraform", ".github", "security", "crypto", "secret",
)
META_PREFIXES = ("tasks/", "changes/", "handoffs/", "verify/")
CODE_ATTEST_DIR_EXCLUDES = ("tasks/", "handoffs/", "changes/")
CODE_ATTEST_EXCLUDES = ("tasks/", "handoffs/", "changes/", "verify/events/")
BUILDER_FORBIDDEN_EVENT_TYPES = frozenset({
    "verify_attested",
    "task_merged",
    "task_staged",
    "slot_applied",
    "ticket_promoted",
    "claim_parked",
})
PROJECT_CHECKS_BOOTSTRAP_MARKER = "project-checks.sh is not wired yet"
ATTEST_NOTES_REF = "refs/notes/smort-verify"
TASK_STAGE_WEIGHTS = {
    "draft": 0.0, "ready": 0.0, "needs-approval": 0.0, "blocked": 0.0,
    "parked": 0.05, "rejected": 0.0, "malformed": 0.0,
    "claimed": 0.10, "in-progress": 0.35, "in-review": 0.65,
    "verified": 0.85, "awaiting-slot": 0.85, "staged": 0.95,
    "merged": 1.0, "archived": 1.0,
}
DEP_MANIFEST_NAMES = frozenset({
    "package.json", "pyproject.toml", "requirements.txt", "requirements-prod.txt",
    "requirements.in", "cargo.toml", "go.mod", "pom.xml", "build.gradle",
    "build.gradle.kts", "gemfile", "composer.json", "deno.json", "deno.jsonc",
    "directory.packages.props",
    "workspace.blood", "blood.toml", "package.blood",
    "build.zig.zon", "ftlc.toml", "vcpkg.json",
})
NON_RUNTIME_EDGE_TYPES = frozenset({"type-only", "type_only", "deferred"})
IMMUTABLE_VERIFY_PREFIXES = ("scripts/verify/", ".githooks/")
IMMUTABLE_VERIFY_FILES = (
    "verify/ratchet.json",
    "verify/claims.json",
    "verify/budgets.json",
    "verify/baseline.json",
    "verify/flaky.json",
    "verify/review-rules.json",
    "verify/smort-manifest.json",
    "verify/allowed_signers",
    "verify/lessons/human.jsonl",
    ".gitattributes",
    ".gitmodules",
)
POLICY_FILES_IMMUTABLE = frozenset({"AGENTS.md", "PROGRAM.md", "PRD.md"})
SKIP_SECRET_SCAN_FILES = ("smort.md", "scripts/verify/_smort_lib.py", "scripts/verify/fake-work-scan")
_IMMUTABLE_VERIFY_PREFIXES_LOW = tuple(p.lower() for p in IMMUTABLE_VERIFY_PREFIXES)
_IMMUTABLE_VERIFY_DIRS_LOW = frozenset(p.rstrip("/").lower() for p in IMMUTABLE_VERIFY_PREFIXES)
_IMMUTABLE_VERIFY_FILES_LOW = frozenset(p.lower() for p in IMMUTABLE_VERIFY_FILES)
_POLICY_FILES_LOW = frozenset(p.lower() for p in POLICY_FILES_IMMUTABLE)
_IMMUTABLE_ANCESTOR_DIRS_LOW = frozenset({
    "scripts", "scripts/verify", ".githooks", "verify", "verify/lessons", "docs", "docs/decisions",
})
_AGENT_SLUG_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._@/-]{0,63}$")
LOCKFILE_EXCLUDES = (
    ":(exclude)*-lock.*", ":(exclude)*.lock", ":(exclude)package-lock.json",
    ":(exclude)pnpm-lock.yaml", ":(exclude)yarn.lock", ":(exclude)Cargo.lock",
    ":(exclude)poetry.lock", ":(exclude)uv.lock", ":(exclude)go.sum",
    ":(exclude)Gemfile.lock", ":(exclude)composer.lock",
)
GIT_SAFE_DIFF_FLAGS = (
    "-c", "core.quotepath=false",
    "-c", "diff.noprefix=false",
    "-c", "diff.mnemonicPrefix=false",
    "-c", "color.ui=never",
    "-c", "color.diff=never",
)
REVIEW_DIFF_FLAGS = ("--no-textconv", "--no-ext-diff", "--no-color")
REVIEW_TOO_LARGE_LINES = 5000
REVIEW_TOO_LARGE_BYTES = 1_000_000
_SECRET_REVIEW_NAMES = frozenset({
    ".netrc", ".npmrc", ".pypirc", ".dockercfg", ".git-credentials",
    ".pgpass", ".htpasswd", ".htdigest",
})
_SSH_KEY_NAME_RE = re.compile(r"^id_(?:rsa|dsa|ecdsa|ed25519|xmss)(?:_sk)?(?:\.pub)?$", re.I)
_UNTRUSTED_SENTINEL_RE = re.compile(r"(?i)(<\s*/?\s*untrusted_source\b|<\|im_start\|>|<\|im_end\|>|\[/?INST\])")
_UNICODE_NL_RE = re.compile(r"[\r\n\x0b\x0c\x1c-\x1e\x85\u2028\u2029]+")

SECRET_ASSIGN_RE = re.compile(
    r"""(?i)(?<![A-Za-z0-9_-])[A-Za-z0-9_-]*(?:api[_-]?key|api[_-]?secret|auth[_-]?token|access[_-]?token|refresh[_-]?token|access[_-]?key|secret[_-]?key|client[_-]?secret|signing[_-]?key|encryption[_-]?key|private[_-]?key|master[_-]?key|jwt[_-]?secret|session[_-]?secret|stripe[_-]?secret|webhook[_-]?secret|aws[_-]?secret[_-]?access[_-]?key|db[_-]?password|password|passwd)\b["']?\]?\s*[:=]\s*["']?([^\s"'`#,;{}\[\]]{20,})["']?"""
)
PLACEHOLDER_VAL_RE = re.compile(
    r"(?i)(?:example|dummy|placeholder|redacted|changeme|your[_-]|xxxx|0000|1234|test|fake|sample|mock|\{\{|\$\{)"
)
HEX64_RE = re.compile(r"^[0-9a-f]{64}$")
HUNK_RE = re.compile(r"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@")
TEST_PATH_RE = re.compile(r"(^|/)(?:tests?|__tests__)(/|$)|(^|/)test_[^/]+\.py$|(\.test\.|\.spec\.|_test\.)", re.I)

def validate_agent_slug(agent: str) -> tuple[bool, str]:
    """Validate unified --agent slug ([A-Za-z0-9._@/-]+, starting with alphanumeric, no '..' or leading/trailing '/')."""
    s = (agent or "").strip()
    if not s:
        return False, "agent slug must be non-empty"
    if ".." in s or s.startswith("/") or s.endswith("/") or "//" in s:
        return False, f"invalid agent slug '{s}' (path traversal or leading/trailing slashes forbidden)"
    if not _AGENT_SLUG_RE.fullmatch(s):
        return False, f"invalid agent slug '{s}' (allowed: [A-Za-z0-9._@/-], 1..64 chars starting with alphanumeric)"
    return True, s

def safe_shard_slug(agent: str) -> str:
    """Convert an agent slug into a filesystem-safe shard stem without '/', '@', or '..'."""
    s = re.sub(r"[^A-Za-z0-9._-]+", "-", (agent or "").strip()).strip(".-")
    while ".." in s:
        s = s.replace("..", "-")
    return s.strip(".-") or "agent"

def as_list(val) -> list[str]:
    if isinstance(val, list):
        return [str(x).strip() for x in val if str(x).strip()]
    return [str(val).strip()] if val and str(val).strip() else []

def strip_origin(ref: str) -> str:
    return ref[len("origin/"):] if ref.startswith("origin/") else ref

def is_test_path(path: str) -> bool:
    return bool(TEST_PATH_RE.search(path.lower()))

def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()

def read_template_version(path: Path) -> str:
    if not path.is_file():
        return ""
    m = re.search(r"Template version:\s*`?([0-9A-Za-z._-]+)`?", path.read_text(encoding="utf-8", errors="replace"))
    return m.group(1).rstrip(".") if m else ""

_TPL_VER_RE = re.compile(r"^(\d{4})-(\d{2})-(\d{2})\.v(\d+)$")

def parse_template_version(value: str) -> tuple[int, int, int, int] | None:
    """Parse YYYY-MM-DD.vN. None when the stamp is empty or not that shape."""
    m = _TPL_VER_RE.fullmatch((value or "").strip().rstrip("."))
    return tuple(int(x) for x in m.groups()) if m else None

def cmp_template_version(installed: str, latest: str) -> int | None:
    """-1 if installed is older, 0 if same, 1 if installed is newer. None if either side does not parse."""
    a, b = parse_template_version(installed), parse_template_version(latest)
    if a is None or b is None:
        if installed and latest and installed.strip().rstrip(".") == latest.strip().rstrip("."):
            return 0
        return None
    return (a > b) - (a < b)

def read_repo_template_version(text: str) -> str:
    m = re.search(r"Repo template version:\s*`?([0-9A-Za-z._-]+)`?", text or "")
    return m.group(1).rstrip(".") if m else ""

def read_repo_edition(text: str) -> str:
    m = re.search(r"Repo edition:\s*`?(v\d+)`?", text or "")
    if m:
        return m.group(1)
    m = re.search(r"(?m)^smort (v\d+)\b", text or "")
    return m.group(1) if m else ""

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

def defang_untrusted(text: str) -> str:
    """Insert a zero-width space after char 1 of prompt/delimiter sentinels inside <untrusted_source>."""
    return _UNTRUSTED_SENTINEL_RE.sub(lambda m: m.group(1)[0] + "\u200b" + m.group(1)[1:], text or "")

def compact_escape(text: str) -> str:
    """Make an inline field safe for single-line --compact key=\"...\" output."""
    s = _UNICODE_NL_RE.sub(" ", str(text or "")).strip()
    return s.replace('"', "'")

def safe_repo_path(rel: str | Path, root: Path | None = None, *, allow_secret: bool = False) -> Path | None:
    """Resolve a path strictly inside repo root (rejecting traversal, .git/, and optionally secrets)."""
    base = (root or Path.cwd()).resolve()
    raw = str(rel or "").strip()
    if not raw:
        return None
    p = Path(raw)
    if p.is_absolute():
        return None
    try:
        resolved = (base / p).resolve()
    except OSError:
        return None
    if not resolved.is_relative_to(base):
        return None
    try:
        rel_posix = resolved.relative_to(base).as_posix()
    except ValueError:
        return None
    parts_low = [seg.lower() for seg in rel_posix.split("/") if seg]
    if ".git" in parts_low:
        return None
    if not allow_secret and (is_env_file(rel_posix) or is_secret_review_path(rel_posix)):
        return None
    return resolved

def gitignore_missing_entries(gi_path: Path = Path(".gitignore"), required: tuple[str, ...] = ("verify/logs/", "verify/code-index*.json")) -> list[str]:
    """Return required .gitignore patterns absent from active (non-comment, non-negated) lines."""
    if not gi_path.is_file():
        return list(required)
    active = {
        ln.strip().rstrip("/")
        for ln in gi_path.read_text(encoding="utf-8", errors="replace").splitlines()
        if ln.strip() and not ln.strip().startswith(("#", "!"))
    }
    return [pat for pat in required if pat.rstrip("/") not in active]

def version_report(smort_path: Path | None = None) -> dict[str, str]:
    """Installed identity (manifest, else AGENTS.md) vs the smort.md in use (latest)."""
    installed, edition = "", ""
    mf = Path("verify/smort-manifest.json")
    if mf.is_file():
        try:
            data = json.loads(mf.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                installed = str(data.get("version") or "")
                edition = str(data.get("edition") or "")
        except Exception:
            pass
    agents_txt = Path("AGENTS.md").read_text(encoding="utf-8", errors="replace") if Path("AGENTS.md").is_file() else ""
    if not installed and agents_txt:
        m_av = re.search(r"Template version:\s*`?([0-9A-Za-z._-]+)`?", agents_txt)
        installed = m_av.group(1).rstrip(".") if m_av else ""
    if not edition and agents_txt:
        em = re.search(r"smort edition:\s*`?(v\d+)`?", agents_txt)
        edition = em.group(1) if em else ""
    latest, latest_edition = "", ""
    src = smort_path or Path("smort.md")
    if src.is_file():
        try:
            with src.open("rb") as fh:
                head_txt = fh.read(4096).decode("utf-8", errors="replace")
        except OSError:
            head_txt = ""
        latest = read_repo_template_version(head_txt)
        latest_edition = read_repo_edition(head_txt)
    if not edition:
        edition = latest_edition
    rel = cmp_template_version(installed, latest)
    if rel == 0:
        mode = "resume"
    elif rel == 1:
        mode = "stop"
    elif rel == -1:
        mode = "upgrade"
    elif not latest:
        mode = "resume"
    elif not installed:
        mode = "bootstrap"
    else:
        mode = "unknown"
    return {
        "installed_version": installed or "unknown",
        "latest_version": latest or "unknown",
        "edition": edition or "unknown",
        "version_mode": mode,
    }

def read_first_bytes(path: str | Path = "smort.md") -> int | None:
    """UTF-8 bytes of the read-first manual (§0–§6, before the stop marker).

    None only when the file is absent. The size is informational and never a failure.
    """
    p = Path(path)
    if not p.is_file():
        return None
    text = p.read_text(encoding="utf-8", errors="replace")
    marker = "\n<!-- SMORT-STOP-READING-HERE -->"
    at = text.find(marker)
    head = text if at < 0 else text[:at]
    return len(head.encode("utf-8"))

def is_code_attest_excluded(path: str) -> bool:
    """Exclude task/handoff/change metadata and ONLY top-level verify/events/*.jsonl shards from code attestation."""
    p = norm_rel_path(path)
    if not p:
        return False
    if p.startswith(CODE_ATTEST_DIR_EXCLUDES):
        return True
    if p.startswith("verify/events/"):
        rest = p[len("verify/events/"):]
        return bool(rest) and "/" not in rest and rest.endswith(".jsonl")
    return False

def is_project_checks_bootstrap(base_ref: str = "") -> bool:
    """Return True when base_ref:scripts/verify/project-checks.sh (or local file if base_ref empty) still contains the Day-1 stub."""
    if base_ref:
        if not ref_exists(base_ref):
            return False
        txt = git_show_text(base_ref, "scripts/verify/project-checks.sh")
    else:
        p = Path("scripts/verify/project-checks.sh")
        txt = p.read_text(encoding="utf-8", errors="replace") if p.is_file() else ""
    return bool(txt and PROJECT_CHECKS_BOOTSTRAP_MARKER in txt)

def is_allowed_bootstrap_path(path: str, base_ref: str = "") -> bool:
    """True when wiring scripts/verify/project-checks.sh while base_ref still holds the Day-1 stub."""
    return norm_rel_path(path).lower() == "scripts/verify/project-checks.sh" and bool(base_ref) and is_project_checks_bootstrap(base_ref)

def is_immutable_verify(path: str, *, base_ref: str = "") -> bool:
    p = norm_rel_path(path).lower()
    if not p:
        return False
    if base_ref and is_allowed_bootstrap_path(p, base_ref):
        return False
    p_nodir = p.rstrip("/")
    if p.startswith(_IMMUTABLE_VERIFY_PREFIXES_LOW) or p_nodir in _IMMUTABLE_VERIFY_DIRS_LOW or p in _IMMUTABLE_VERIFY_FILES_LOW:
        return True
    if p.startswith("verify/") and p.endswith(".json") and "/" not in p[len("verify/"):]:
        return True
    return Path(p).name == ".gitattributes"

def is_policy_or_immutable(path: str, *, base_ref: str = "") -> bool:
    p = norm_rel_path(path).lower()
    if not p:
        return False
    if base_ref and is_allowed_bootstrap_path(p, base_ref):
        return False
    if is_immutable_verify(p) or p in _POLICY_FILES_LOW:
        return True
    p_nodir = p.rstrip("/")
    if p_nodir == "docs/decisions" or p.startswith("docs/decisions/"):
        return True
    return False

def is_immutable_or_ancestor(path: str) -> bool:
    """Return True if path is an immutable/policy path OR an ancestor directory of immutable/policy paths."""
    p = norm_rel_path(path).lower().rstrip("/")
    if not p:
        return False
    return is_policy_or_immutable(p) or p in _IMMUTABLE_ANCESTOR_DIRS_LOW

def is_env_file(path: str) -> bool:
    name = Path(norm_rel_path(path)).name.lower()
    if name in (".env", ".envrc"):
        return True
    if name.endswith((".example", ".sample", ".template")):
        return False
    return name.startswith((".env.", ".env-", ".env_", ".envrc.")) or name.endswith(".env")

def unquote_git_path(raw: str) -> str:
    """Decode Git C-quoted pathnames (used even under core.quotepath=false for quotes/backslashes)."""
    s = raw.rstrip("\r\n")
    if len(s) >= 2 and s[0] == '"' and s[-1] == '"':
        inner = s[1:-1]
        out = bytearray()
        i, n = 0, len(inner)
        esc = {"a": 7, "b": 8, "t": 9, "n": 10, "v": 11, "f": 12, "r": 13, '"': 34, "\\": 92}
        while i < n:
            ch = inner[i]
            if ch == "\\" and i + 1 < n:
                nxt = inner[i + 1]
                if nxt in esc:
                    out.append(esc[nxt])
                    i += 2
                    continue
                if "0" <= nxt <= "7" and i + 3 < n and all("0" <= c <= "7" for c in inner[i + 1 : i + 4]):
                    out.append(int(inner[i + 1 : i + 4], 8))
                    i += 4
                    continue
            out.extend(ch.encode("utf-8"))
            i += 1
        return out.decode("utf-8", errors="replace")
    return s

def _parse_diff_header_path(raw: str, prefix: str) -> str:
    """Extract path from '--- a/...' or '+++ b/...' handling C-quoted '\"b/...\"'."""
    rest = raw[len(prefix):].rstrip("\r\n")
    if "\t" in rest:
        rest = rest.split("\t", 1)[0]
    unq = unquote_git_path(rest)
    if unq == "/dev/null":
        return "/dev/null"
    if unq.startswith(("a/", "b/")):
        return unq[2:]
    return unq

def _parse_diff_git_b_path(raw: str) -> str:
    """Extract b/<path> from 'diff --git ...' handling C-quoted paths and spaces under --no-renames."""
    rest = raw[len("diff --git "):].rstrip("\r")
    if rest.startswith("a/") and (len(rest) - 1) % 2 == 0:
        half = (len(rest) - 1) // 2
        if rest[half] == " " and rest[half + 1 : half + 3] == "b/" and rest[2:half] == rest[half + 3 :]:
            return rest[half + 3 :]
    m = re.match(r'^(?:"(?:\\.|[^"\\])*"|\S+) ("(?:\\.|[^"\\])*"|b/.+)$', rest)
    if m:
        return _parse_diff_header_path("+++ " + m.group(1), "+++ ")
    idx = rest.rfind(" b/")
    if idx != -1:
        return rest[idx + 3 :]
    return ""

def _iter_unified_diff_lines(lines_iter, commit_marker: str = "SMORT_COMMIT:", diff_marker: str = ""):
    """Streaming LF-only hunk-counted unified diff parser immune to commit-msg spoofing & \\r/\\u2028 desync."""
    cur_sha, cur_file, prev_file = "", "", ""
    rem_del, rem_add, line_no = 0, 0, 0
    in_msg = False
    emitted_del_file = False
    for raw in lines_iter:
        if rem_del == 0 and rem_add == 0:
            hdr = raw[:-1] if raw.endswith("\r") else raw
            if commit_marker and hdr.startswith(commit_marker):
                cur_sha = hdr[len(commit_marker):].strip()
                cur_file, prev_file, line_no, in_msg, emitted_del_file = "", "", 0, True, False
                yield ("commit", cur_sha, 0, "")
                continue
            if diff_marker and in_msg:
                if hdr == diff_marker:
                    in_msg = False
                else:
                    yield ("msg", cur_sha, 0, raw)
                continue
            if hdr.startswith("diff --git "):
                in_msg = False
                prev_file, cur_file, line_no, emitted_del_file = "", "", 0, False
                b_path = _parse_diff_git_b_path(hdr)
                cur_file = b_path
                yield ("diff", b_path, 0, hdr)
                continue
            if in_msg:
                yield ("msg", cur_sha, 0, raw)
                continue
            if hdr.startswith("deleted file mode "):
                if cur_file and not emitted_del_file:
                    emitted_del_file = True
                    yield ("file", cur_file, 0, "/dev/null")
                continue
            if hdr.startswith("--- "):
                p = _parse_diff_header_path(hdr, "--- ")
                prev_file = "" if p == "/dev/null" else p
                continue
            if hdr.startswith("+++ "):
                p = _parse_diff_header_path(hdr, "+++ ")
                cur_file = prev_file if p == "/dev/null" else p
                if p == "/dev/null" and emitted_del_file:
                    continue
                yield ("file", cur_file, 0, "/dev/null" if p == "/dev/null" else prev_file)
                continue
            if hdr.startswith("Binary files ") and hdr.endswith(" differ"):
                yield ("binary", cur_file, 0, hdr)
                continue
            hm = HUNK_RE.match(hdr)
            if hm:
                rem_del = int(hm.group(2)) if hm.group(2) is not None else 1
                line_no = int(hm.group(3)) - 1
                rem_add = int(hm.group(4)) if hm.group(4) is not None else 1
                yield ("hunk", cur_file, line_no + 1, hdr)
                continue
            continue
        if raw.startswith("\\ No newline"):
            continue
        if raw.startswith("+"):
            rem_add = max(0, rem_add - 1)
            line_no += 1
            yield ("add", cur_file, line_no, raw[1:])
        elif raw.startswith("-"):
            rem_del = max(0, rem_del - 1)
            yield ("del", cur_file, 0, raw[1:])
        elif raw.startswith(" "):
            rem_del = max(0, rem_del - 1)
            rem_add = max(0, rem_add - 1)
            line_no += 1

def iter_unified_diff(diff_data: str | bytes, commit_marker: str = "SMORT_COMMIT:", diff_marker: str = ""):
    """LF-only hunk-counted unified diff parser immune to commit-msg spoofing, \\r/\\u2028 desync, and spaced/C-quoted paths.
    Yields tuples: ('commit', sha, 0, ''), ('msg', sha, 0, line), ('diff', path, 0, raw),
    ('file', cur_file, 0, prev_file), ('hunk', cur_file, start_ln, raw),
    ('add', cur_file, line_no, code), ('del', cur_file, 0, code), ('binary', cur_file, 0, raw).
    """
    text = diff_data.decode("utf-8", errors="replace") if isinstance(diff_data, (bytes, bytearray)) else diff_data
    yield from _iter_unified_diff_lines(text.split("\n"), commit_marker=commit_marker, diff_marker=diff_marker)

def shannon_entropy(s: str) -> float:
    if not s:
        return 0.0
    freq: dict[str, int] = {}
    for ch in s:
        freq[ch] = freq.get(ch, 0) + 1
    n = len(s)
    return -sum((c / n) * math.log2(c / n) for c in freq.values())

def high_entropy_secret_hit(line: str) -> bool:
    for m in SECRET_ASSIGN_RE.finditer(line or ""):
        val = m.group(1)
        if PLACEHOLDER_VAL_RE.search(val) or val.startswith(("http://", "https://", "/")):
            continue
        if HEX64_RE.match(val):
            continue
        classes = sum(bool(re.search(pat, val)) for pat in (r"[a-z]", r"[A-Z]", r"[0-9]", r"[^A-Za-z0-9]"))
        if classes >= 2 and shannon_entropy(val) >= 3.8:
            return True
    return False

def redact_secrets(text: str) -> str:
    out = SECRET_RE.sub("[redacted]", text or "")
    def _sub_assign(m: re.Match) -> str:
        if high_entropy_secret_hit(m.group(0)):
            s0 = m.start(0)
            return m.group(0)[: m.start(1) - s0] + "[redacted]" + m.group(0)[m.end(1) - s0 :]
        return m.group(0)
    return SECRET_ASSIGN_RE.sub(_sub_assign, out)

def scan_commit_history_secrets(base: str, head: str = "HEAD", skip_files: tuple[str, ...] = ()) -> tuple[list[str], str]:
    """Stream all commits in base..head (incl. merge commits -m, commit messages, & .env files) for secrets."""
    nonce = secrets.token_hex(16)
    c_mark = f"SMORT_COMMIT_{nonce}:"
    d_mark = f"SMORT_DIFF_{nonce}"
    hits: list[str] = []
    seen_env: set[tuple[str, str]] = set()
    seen_msg_sha: set[str] = set()
    skip_norm = {norm_rel_path(p) for p in skip_files if p}
    cur_sha = ""
    pending_env: tuple[str, str] | None = None
    def _flush_env():
        nonlocal pending_env
        if pending_env and pending_env not in seen_env:
            seen_env.add(pending_env)
            hits.append(f"history:{pending_env[0]}:{pending_env[1]}:0: .env file committed in branch history (rewrite branch before push & rotate)")
        pending_env = None
    def _stream_lf(fh):
        for raw_b in fh:
            if raw_b.endswith(b"\n"):
                raw_b = raw_b[:-1]
            yield raw_b.decode("utf-8", errors="replace")
    with tempfile.SpooledTemporaryFile(max_size=65536) as err_fh:
        proc = subprocess.Popen(
            ["git", *GIT_SAFE_DIFF_FLAGS, "log", "-p", "-m", "--no-renames", *REVIEW_DIFF_FLAGS, "-U0",
             f"--format={c_mark}%h%n%B%n{d_mark}", f"{base}..{head}"],
            stdout=subprocess.PIPE,
            stderr=err_fh,
        )
        assert proc.stdout is not None
        try:
            for ev, path, ln, body in _iter_unified_diff_lines(_stream_lf(proc.stdout), commit_marker=c_mark, diff_marker=d_mark):
                if ev == "commit":
                    _flush_env()
                    cur_sha = path
                elif ev == "msg":
                    if cur_sha not in seen_msg_sha and (SECRET_RE.search(body) or high_entropy_secret_hit(body)):
                        seen_msg_sha.add(cur_sha)
                        hits.append(f"history:{cur_sha}:<commit-msg>:0: secret detected in commit message (rewrite branch before push & rotate)")
                elif ev == "diff":
                    _flush_env()
                    if path and is_env_file(path):
                        pending_env = (cur_sha, path)
                elif ev == "file":
                    if body == "/dev/null":
                        pending_env = None
                    elif path and is_env_file(path):
                        pending_env = (cur_sha, path)
                        _flush_env()
                elif ev == "add":
                    if not path or norm_rel_path(path) in skip_norm:
                        continue
                    if SECRET_RE.search(body):
                        hits.append(f"history:{cur_sha}:{path}:{ln}: secret literal in branch commit history (rewrite branch before push & rotate)")
                    elif high_entropy_secret_hit(body):
                        hits.append(f"history:{cur_sha}:{path}:{ln}: high-entropy secret assignment in branch commit history (rewrite branch before push & rotate)")
                elif ev == "binary" and path and is_env_file(path):
                    pending_env = (cur_sha, path)
                    _flush_env()
        finally:
            proc.stdout.close()
            rc = proc.wait()
        if rc != 0:
            err_fh.seek(0)
            err = err_fh.read().decode("utf-8", errors="replace").strip()
            return [], (err or f"git log failed for {base}..{head}")
    _flush_env()
    return hits, ""

def step_fence(line: str, fence_ch: str, fence_len: int) -> tuple[str, int, bool]:
    """CommonMark §4.5 code-fence tracker (0-3 spaces only; backtick info strings cannot contain backticks).
    Returns (new_ch, new_len, toggled_fence_line).
    """
    m = re.match(r"^ {0,3}(`{3,}|~{3,})", line)
    if not m:
        return fence_ch, fence_len, False
    tok = m.group(1)
    rest = line[m.end():].rstrip("\r\n")
    if not fence_ch:
        if tok[0] == "`" and "`" in rest:
            return "", 0, False
        return tok[0], len(tok), True
    if tok[0] == fence_ch and len(tok) >= fence_len and not rest.strip():
        return "", 0, True
    return fence_ch, fence_len, False

def atomic_write_text(path: Path, content: str) -> None:
    """Atomically write UTF-8 LF text preserving existing permissions (or 0644 for new files)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    mode = (path.stat().st_mode & 0o777) if path.exists() else 0o644
    fd, tmp_name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(content)
        os.chmod(tmp_name, mode)
        os.replace(tmp_name, path)
    except BaseException:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise

def est_tokens(text: str, raw_bytes: int) -> int:
    words = len(re.findall(r"\S+", text))
    return max(int(math.ceil(words * 1.3)), int(math.ceil(raw_bytes / 4.0)))

def configure_ephemeral_pycache(repo_root: Path | None = None) -> bool:
    """Opt-in zero-pollution bytecode cache under verify/logs/pycache (ONLY when SMORT_PYCACHE=1).

    Verifies verify, verify/logs, and verify/logs/pycache are non-symlinks resolving inside repo_root.
    Never modifies sys.dont_write_bytecode when disabled or refused, and never writes scripts/verify/__pycache__.
    """
    if os.environ.get("SMORT_PYCACHE") != "1":
        return False
    try:
        root = (Path(repo_root) if repo_root is not None else Path.cwd()).resolve()
        if not root.is_dir():
            return False
        verify_dir = root / "verify"
        logs_dir = verify_dir / "logs"
        cache_dir = logs_dir / "pycache"
        for d in (verify_dir, logs_dir, cache_dir):
            if d.is_symlink():
                return False
            if d.exists() and not d.is_dir():
                return False
        for d in (verify_dir, logs_dir, cache_dir):
            if not d.exists():
                d.mkdir(mode=0o755, exist_ok=True)
            if d.is_symlink() or not d.is_dir():
                return False
            if not d.resolve().is_relative_to(root):
                return False
        resolved_cache = cache_dir.resolve()
        if not resolved_cache.is_relative_to(root):
            return False
    except OSError:
        return False
    sys.pycache_prefix = str(resolved_cache)
    sys.dont_write_bytecode = False
    return True

_GIT_MEMO: dict[tuple, object] = {}
_GIT_MEMO_STATE: dict[str, object] = {}
_GIT_MEMO_LOCK = threading.Lock()
_GIT_MEMO_MISS = object()
_GIT_SIG_UNCACHEABLE = object()
_GIT_MEMO_MAX_ENTRIES = 4096
_GIT_MEMO_MAX_CWDS = 256
_GIT_SHOW_MAX_CACHE_CHARS = 2_000_000

def _git_cache_enabled() -> bool:
    return os.environ.get("SMORT_NO_GIT_CACHE") != "1"

def invalidate_git_cache() -> None:
    """Clear the process-local read-only Git memoization cache."""
    with _GIT_MEMO_LOCK:
        _GIT_MEMO.clear()
        _GIT_MEMO_STATE.clear()

def _stat_sig(path: str) -> tuple[int, int, int] | None:
    try:
        st = os.stat(path)
        return (st.st_ino, st.st_mtime_ns, st.st_size)
    except OSError:
        return None

def _refs_tree_sig(refs_root: str) -> tuple | object | None:
    """Bounded recursive scandir fingerprint of loose refs under a refs/ directory."""
    root_st = _stat_sig(refs_root)
    if root_st is None:
        return None
    parts: list[tuple] = [("", root_st)]
    stack: list[tuple[str, str]] = [("", refs_root)]
    seen_entries = 0
    while stack:
        rel_dir, cur_dir = stack.pop()
        try:
            with os.scandir(cur_dir) as it:
                entries = sorted(it, key=lambda e: e.name)
        except OSError:
            continue
        subdirs: list[tuple[str, str]] = []
        for ent in entries:
            seen_entries += 1
            if seen_entries > 4096:
                return _GIT_SIG_UNCACHEABLE
            rel_name = f"{rel_dir}/{ent.name}" if rel_dir else ent.name
            try:
                is_dir = ent.is_dir(follow_symlinks=False)
            except OSError:
                continue
            if is_dir:
                dst = _stat_sig(ent.path)
                if dst is not None:
                    parts.append((rel_name + "/", dst))
                    subdirs.append((rel_name, ent.path))
            else:
                if seen_entries <= 512:
                    try:
                        st = ent.stat(follow_symlinks=False)
                        parts.append((rel_name, st.st_ino, st.st_mtime_ns, st.st_size))
                    except OSError:
                        parts.append((rel_name, ent.inode()))
                else:
                    parts.append((rel_name, ent.inode()))
        for sub in reversed(subdirs):
            stack.append(sub)
    return tuple(parts)

def _find_git_dirs(cwd: str) -> tuple[str, str] | None:
    """Locate (git_dir, common_dir) for cwd without spawning a git subprocess."""
    env_gd = os.environ.get("GIT_DIR", "").strip()
    env_cd = os.environ.get("GIT_COMMON_DIR", "").strip()
    if env_gd:
        gd = os.path.normpath(env_gd if os.path.isabs(env_gd) else os.path.join(cwd, env_gd))
        if not os.path.isdir(gd):
            return None
        if env_cd:
            cd = os.path.normpath(env_cd if os.path.isabs(env_cd) else os.path.join(cwd, env_cd))
        else:
            cd_file = os.path.join(gd, "commondir")
            cd = gd
            if os.path.isfile(cd_file):
                try:
                    rel = Path(cd_file).read_text(encoding="utf-8", errors="replace").strip()
                    if rel:
                        cd = os.path.realpath(os.path.join(gd, rel))
                except OSError:
                    pass
        return gd, cd
    cur = os.path.abspath(cwd)
    while True:
        dot = os.path.join(cur, ".git")
        if os.path.isdir(dot):
            cd = os.path.normpath(env_cd if (env_cd and os.path.isabs(env_cd)) else (os.path.join(cwd, env_cd) if env_cd else dot))
            return dot, cd
        if os.path.isfile(dot):
            try:
                first = Path(dot).read_text(encoding="utf-8", errors="replace").splitlines()[0].strip()
            except (OSError, IndexError):
                return None
            if not first.lower().startswith("gitdir:"):
                return None
            raw = first.split(":", 1)[1].strip()
            gd = os.path.normpath(raw if os.path.isabs(raw) else os.path.join(cur, raw))
            if env_cd:
                cd = os.path.normpath(env_cd if os.path.isabs(env_cd) else os.path.join(cwd, env_cd))
            else:
                cd_file = os.path.join(gd, "commondir")
                cd = gd
                if os.path.isfile(cd_file):
                    try:
                        rel = Path(cd_file).read_text(encoding="utf-8", errors="replace").strip()
                        if rel:
                            cd = os.path.realpath(os.path.join(gd, rel))
                    except OSError:
                        pass
            return gd, cd
        if os.path.isfile(os.path.join(cur, "HEAD")) and os.path.isdir(os.path.join(cur, "objects")):
            return cur, cur
        parent = os.path.dirname(cur)
        if parent == cur:
            return None
        cur = parent

def _git_state_sig(cwd: str) -> tuple | object | None:
    """Zero-subprocess stat/scandir fingerprint of git refs/HEAD so external git writes auto-invalidate _GIT_MEMO."""
    dirs = _find_git_dirs(cwd)
    if dirs is None:
        return None
    gd, cd = dirs
    head_path = os.path.join(gd, "HEAD")
    head_txt = ""
    try:
        with open(head_path, "r", encoding="utf-8", errors="replace") as fh:
            head_txt = fh.read(256).strip()
    except OSError:
        pass
    sym_sig = None
    sym_txt = ""
    if head_txt.startswith("ref:"):
        ref_rel = head_txt[4:].strip()
        if ref_rel and not ref_rel.startswith(("/", "\\")) and ".." not in ref_rel.split("/"):
            rp = os.path.join(gd, ref_rel) if (gd != cd and os.path.exists(os.path.join(gd, ref_rel))) else os.path.join(cd, ref_rel)
            sym_sig = _stat_sig(rp)
            if sym_sig is not None:
                try:
                    with open(rp, "r", encoding="utf-8", errors="replace") as fh:
                        sym_txt = fh.read(128).strip()
                except OSError:
                    pass
    cd_refs_sig = _refs_tree_sig(os.path.join(cd, "refs"))
    if cd_refs_sig is _GIT_SIG_UNCACHEABLE:
        return _GIT_SIG_UNCACHEABLE
    gd_refs_sig = _refs_tree_sig(os.path.join(gd, "refs")) if gd != cd else None
    if gd_refs_sig is _GIT_SIG_UNCACHEABLE:
        return _GIT_SIG_UNCACHEABLE
    return (
        gd,
        cd,
        head_txt,
        _stat_sig(head_path),
        sym_sig,
        sym_txt,
        _stat_sig(os.path.join(cd, "packed-refs")),
        _stat_sig(os.path.join(gd, "logs", "HEAD")),
        cd_refs_sig,
        gd_refs_sig,
        _stat_sig(os.path.join(gd, "FETCH_HEAD")),
        _stat_sig(os.path.join(cd, "reftable", "tables.list")),
    )

def _sync_git_memo_state(cwd: str) -> None:
    sig = _git_state_sig(cwd)
    with _GIT_MEMO_LOCK:
        prev = _GIT_MEMO_STATE.get(cwd, _GIT_MEMO_MISS)
        if sig is _GIT_SIG_UNCACHEABLE or (prev is not _GIT_MEMO_MISS and prev != sig):
            for k in [k for k in _GIT_MEMO if k and k[0] == cwd]:
                _GIT_MEMO.pop(k, None)
        if sig is not _GIT_SIG_UNCACHEABLE:
            _GIT_MEMO_STATE[cwd] = sig
        else:
            _GIT_MEMO_STATE.pop(cwd, None)

def _git_memo_get(op: str, args: tuple, *, cwd: str | None = None):
    if not _git_cache_enabled():
        return _GIT_MEMO_MISS
    c = cwd if cwd is not None else os.getcwd()
    sig = _git_state_sig(c)
    if sig is _GIT_SIG_UNCACHEABLE:
        with _GIT_MEMO_LOCK:
            for k in [k for k in _GIT_MEMO if k and k[0] == c]:
                _GIT_MEMO.pop(k, None)
            _GIT_MEMO_STATE.pop(c, None)
        return _GIT_MEMO_MISS
    try:
        key = (c, op, args)
        hash(key)
    except TypeError:
        return _GIT_MEMO_MISS
    with _GIT_MEMO_LOCK:
        prev = _GIT_MEMO_STATE.get(c, _GIT_MEMO_MISS)
        if prev is _GIT_MEMO_MISS:
            _GIT_MEMO_STATE[c] = sig
            val = _GIT_MEMO_MISS
        elif prev != sig:
            for k in [k for k in _GIT_MEMO if k and k[0] == c]:
                _GIT_MEMO.pop(k, None)
            _GIT_MEMO_STATE[c] = sig
            val = _GIT_MEMO_MISS
        else:
            val = _GIT_MEMO.get(key, _GIT_MEMO_MISS)
    if val is _GIT_MEMO_MISS:
        return _GIT_MEMO_MISS
    if isinstance(val, set):
        return set(val)
    if isinstance(val, list):
        return list(val)
    if isinstance(val, dict):
        return dict(val)
    return val

def _git_memo_set(op: str, args: tuple, val, *, cwd: str | None = None, expected_sig: object = _GIT_MEMO_MISS) -> None:
    if not _git_cache_enabled():
        return
    c = cwd if cwd is not None else os.getcwd()
    if isinstance(val, set):
        stored = set(val)
    elif isinstance(val, list):
        stored = list(val)
    elif isinstance(val, dict):
        stored = dict(val)
    else:
        stored = val
    sig = _git_state_sig(c)
    if sig is _GIT_SIG_UNCACHEABLE:
        with _GIT_MEMO_LOCK:
            for k in [k for k in _GIT_MEMO if k and k[0] == c]:
                _GIT_MEMO.pop(k, None)
            _GIT_MEMO_STATE.pop(c, None)
        return
    try:
        key = (c, op, args)
        hash(key)
    except TypeError:
        return
    with _GIT_MEMO_LOCK:
        prev = _GIT_MEMO_STATE.get(c, _GIT_MEMO_MISS)
        if prev is not _GIT_MEMO_MISS and prev != sig:
            for k in [k for k in _GIT_MEMO if k and k[0] == c]:
                _GIT_MEMO.pop(k, None)
        _GIT_MEMO_STATE[c] = sig
        if expected_sig is not _GIT_MEMO_MISS and expected_sig != sig:
            return
        if len(_GIT_MEMO) >= _GIT_MEMO_MAX_ENTRIES or len(_GIT_MEMO_STATE) > _GIT_MEMO_MAX_CWDS:
            _GIT_MEMO.clear()
            _GIT_MEMO_STATE.clear()
            _GIT_MEMO_STATE[c] = sig
        _GIT_MEMO[key] = stored

def rev_sha(ref: str) -> str:
    if not ref or not isinstance(ref, str):
        return ""
    cwd = os.getcwd()
    cached = _git_memo_get("rev_sha", (ref,), cwd=cwd)
    if cached is not _GIT_MEMO_MISS:
        return str(cached)
    sig_before = _git_state_sig(cwd) if _git_cache_enabled() else _GIT_MEMO_MISS
    res = subprocess.run(["git", "rev-parse", "--verify", "--quiet", f"{ref}^{{commit}}"], capture_output=True, text=True)
    val = res.stdout.strip() if res.returncode == 0 else ""
    _git_memo_set("rev_sha", (ref,), val, cwd=cwd, expected_sig=sig_before)
    return val

def ref_exists(ref: str) -> bool:
    if not ref or not isinstance(ref, str):
        return False
    cwd = os.getcwd()
    cached = _git_memo_get("ref_exists", (ref,), cwd=cwd)
    if cached is not _GIT_MEMO_MISS:
        return bool(cached)
    sig_before = _git_state_sig(cwd) if _git_cache_enabled() else _GIT_MEMO_MISS
    val = bool(rev_sha(ref))
    _git_memo_set("ref_exists", (ref,), val, cwd=cwd, expected_sig=sig_before)
    return val

def short_sha(ref: str = "HEAD", length: int = 12) -> str:
    sha = rev_sha(ref)
    return sha[:length] if sha else ""

def has_origin(remote: str = "origin") -> bool:
    return subprocess.run(["git", "remote", "get-url", remote], capture_output=True).returncode == 0

def is_dirty_tree(untracked: str = "normal") -> list[str]:
    res = subprocess.run(["git", "status", "--porcelain", f"--untracked-files={untracked}"], capture_output=True, text=True)
    return [ln for ln in res.stdout.splitlines() if ln.strip()] if res.returncode == 0 else []

def git_repo_snapshot(untracked: str = "normal", *, populate_cache: bool = True) -> dict:
    """Single-subprocess repo snapshot via `git status --porcelain=v2 --branch`.

    Returns head_sha, branch, detached, dirty_files, dirty, upstream, ahead, behind, ok,
    and optionally populates _GIT_MEMO for current_branch and rev_sha("HEAD").
    """
    cwd = os.getcwd()
    sig_before = _git_state_sig(cwd) if (populate_cache and _git_cache_enabled()) else _GIT_MEMO_MISS
    res = subprocess.run(
        ["git", "-c", "core.quotepath=false", "status", "--porcelain=v2", "--branch", f"--untracked-files={untracked}"],
        capture_output=True, text=True, errors="replace",
    )
    if res.returncode != 0:
        return {
            "ok": False,
            "head_sha": "",
            "branch": "",
            "detached": False,
            "dirty_files": [],
            "dirty": False,
            "upstream": "",
            "ahead": 0,
            "behind": 0,
        }
    head_sha = ""
    branch = ""
    detached = False
    upstream = ""
    ahead = 0
    behind = 0
    dirty_files: list[str] = []
    for raw in res.stdout.splitlines():
        if not raw:
            continue
        if raw.startswith("# branch.oid "):
            oid = raw[len("# branch.oid "):].strip()
            head_sha = "" if oid == "(initial)" else oid
        elif raw.startswith("# branch.head "):
            bh = raw[len("# branch.head "):].strip()
            if bh == "(detached)":
                detached = True
                branch = "HEAD"
            else:
                branch = bh
        elif raw.startswith("# branch.upstream "):
            upstream = raw[len("# branch.upstream "):].strip()
        elif raw.startswith("# branch.ab "):
            parts = raw[len("# branch.ab "):].split()
            if len(parts) >= 2:
                try:
                    ahead = abs(int(parts[0]))
                    behind = abs(int(parts[1]))
                except ValueError:
                    pass
        elif raw.startswith("#"):
            continue
        elif raw.startswith("1 "):
            parts = raw.split(" ", 8)
            if len(parts) == 9:
                dirty_files.append(unquote_git_path(parts[8]))
        elif raw.startswith("2 "):
            parts = raw.split(" ", 9)
            if len(parts) == 10:
                dirty_files.append(unquote_git_path(parts[9].split("\t", 1)[0]))
        elif raw.startswith("u "):
            parts = raw.split(" ", 10)
            if len(parts) == 11:
                dirty_files.append(unquote_git_path(parts[10]))
        elif raw.startswith("? "):
            dirty_files.append(unquote_git_path(raw[2:]))
    if populate_cache:
        _git_memo_set("current_branch", (), branch, cwd=cwd, expected_sig=sig_before)
        _git_memo_set("rev_sha", ("HEAD",), head_sha, cwd=cwd, expected_sig=sig_before)
        _git_memo_set("ref_exists", ("HEAD",), bool(head_sha), cwd=cwd, expected_sig=sig_before)
    return {
        "ok": True,
        "head_sha": head_sha,
        "branch": branch,
        "detached": detached,
        "dirty_files": dirty_files,
        "dirty": bool(dirty_files),
        "upstream": upstream,
        "ahead": ahead,
        "behind": behind,
    }

def git_diff_names(base: str = "", head: str = "HEAD", three_dot: bool = True, staged: bool = False) -> tuple[list[str], str]:
    cmd = ["git", *GIT_SAFE_DIFF_FLAGS, "diff", "--no-renames", "--name-only", "-z"]
    if staged:
        cmd.append("--cached")
    else:
        cmd.append(f"{base}...{head}" if three_dot else f"{base}..{head}")
    res = subprocess.run(cmd, capture_output=True)
    if res.returncode != 0:
        return [], res.stderr.decode("utf-8", errors="replace").strip()
    return [p.decode("utf-8", errors="replace") for p in res.stdout.split(b"\0") if p], ""

def git_diff_name_status(base: str = "", head: str = "HEAD", three_dot: bool = True, staged: bool = False) -> tuple[list[tuple[str, str]], str]:
    cmd = ["git", *GIT_SAFE_DIFF_FLAGS, "diff", "--no-renames", "--name-status", "-z"]
    if staged:
        cmd.append("--cached")
    else:
        cmd.append(f"{base}...{head}" if three_dot else f"{base}..{head}")
    res = subprocess.run(cmd, capture_output=True)
    if res.returncode != 0:
        return [], res.stderr.decode("utf-8", errors="replace").strip()
    toks = res.stdout.split(b"\0")
    out: list[tuple[str, str]] = []
    i = 0
    while i + 1 < len(toks):
        st = toks[i].decode("utf-8", errors="replace")
        if not st:
            i += 1
            continue
        p1 = toks[i + 1].decode("utf-8", errors="replace")
        out.append((st, p1))
        i += 2
    return out, ""

def _review_path_parts(path: str) -> list[str]:
    raw = (path or "").strip().replace("\\", "/").removeprefix("./").lstrip("/")
    return [p for p in raw.split("/") if p and p not in (".", "..")]

def is_secret_review_path(path: str) -> bool:
    """Credential and private-key paths. Review classifies them by name and does not open them."""
    if is_env_file(path):
        return True
    parts = _review_path_parts(path)
    if not parts:
        return False
    lowered = [p.lower() for p in parts]
    if any(p in {".ssh", ".gnupg", ".aws"} for p in lowered):
        return True
    name = lowered[-1]
    if name in _SECRET_REVIEW_NAMES or _SSH_KEY_NAME_RE.fullmatch(name):
        return True
    if name.endswith((".pem", ".key", ".p12", ".pfx")):
        return True
    if ".docker" in lowered and name in {"config.json", ".dockercfg"}:
        return True
    return False

def is_vendored_review_path(path: str) -> bool:
    parts = [p.lower() for p in _review_path_parts(path)]
    return any(p in {"vendor", "vendored", "third_party", "third-party", "node_modules"} for p in parts)

def is_generated_review_path(path: str) -> bool:
    parts = _review_path_parts(path)
    if not parts:
        return False
    lowered = [p.lower() for p in parts]
    if any(p in {"generated", "__generated__"} for p in lowered[:-1]):
        return True
    if len(lowered) >= 2 and lowered[0] in {"dist", "build"}:
        return True
    name = lowered[-1]
    if name.endswith((".min.js", ".min.css", ".pb.go", ".pb.py", ".pb.cc")):
        return True
    return ".generated." in name or "_generated." in name

def review_exclusion_reason(path: str, added: int, deleted: int, binary: bool, blob_bytes: int = 0) -> str:
    """Exclusion reason for a review read. Empty means the path stays in the review diff.
    Order is secret-path, then binary, vendored, generated, too-large.
    """
    if is_secret_review_path(path):
        return "secret-path"
    if binary:
        return "binary"
    if is_vendored_review_path(path):
        return "vendored"
    if is_generated_review_path(path):
        return "generated"
    if (added + deleted) >= REVIEW_TOO_LARGE_LINES or blob_bytes >= REVIEW_TOO_LARGE_BYTES:
        return "too-large"
    return ""

def _review_numstat_map(base: str, head: str, three_dot: bool = True) -> tuple[dict[str, tuple[int, int, bool]], str]:
    spec = f"{base}...{head}" if three_dot else f"{base}..{head}"
    res = subprocess.run(
        ["git", *GIT_SAFE_DIFF_FLAGS, "diff", "--no-renames", "--numstat", "-z", *REVIEW_DIFF_FLAGS, spec],
        capture_output=True,
    )
    if res.returncode != 0:
        return {}, res.stderr.decode("utf-8", errors="replace").strip()
    out: dict[str, tuple[int, int, bool]] = {}
    for rec in res.stdout.split(b"\0"):
        if not rec:
            continue
        parts = rec.decode("utf-8", errors="replace").split("\t", 2)
        if len(parts) != 3:
            continue
        add_s, del_s, path = parts
        binary = add_s == "-" or del_s == "-"
        added = int(add_s) if add_s.isdigit() else 0
        deleted = int(del_s) if del_s.isdigit() else 0
        out[path] = (added, deleted, binary)
    return out, ""

def _batch_blob_nbytes(specs: list[str]) -> dict[str, int]:
    """Read Git blob sizes for multiple <rev>:<path> specs in a single git cat-file --batch-check call."""
    if not specs:
        return {}
    safe_specs = [s for s in specs if "\n" not in s and "\r" not in s]
    out: dict[str, int] = {}
    if safe_specs:
        proc = subprocess.Popen(
            ["git", "cat-file", "--batch-check=%(objecttype) %(objectsize)"],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
        )
        raw_out, _ = proc.communicate(("\n".join(safe_specs) + "\n").encode("utf-8"))
        if proc.returncode == 0:
            lines = raw_out.decode("utf-8", errors="replace").splitlines()
            for spec, line in zip(safe_specs, lines):
                cols = line.strip().split()
                if len(cols) == 2 and cols[0] == "blob" and cols[1].isdigit():
                    out[spec] = int(cols[1])
    for spec in specs:
        if spec not in safe_specs:
            res = subprocess.run(["git", "cat-file", "-s", spec], capture_output=True, text=True)
            if res.returncode == 0 and res.stdout.strip().isdigit():
                out[spec] = int(res.stdout.strip())
    return out

def review_file_list(base: str, head: str = "HEAD", three_dot: bool = True) -> tuple[list[dict], str]:
    """One record per changed path. `reason` is empty when the path is included.
    Secret paths are named, not opened.
    """
    pairs, err = git_diff_name_status(base, head, three_dot=three_dot)
    if err:
        return [], err
    stats, serr = _review_numstat_map(base, head, three_dot=three_dot)
    if serr:
        return [], serr
    size_ref = base
    if three_dot:
        mb = subprocess.run(["git", "merge-base", base, head], capture_output=True, text=True)
        if mb.returncode == 0 and mb.stdout.strip():
            size_ref = mb.stdout.strip()
    specs: list[str] = []
    for st, path in pairs:
        if is_secret_review_path(path):
            continue
        if not st.startswith("D"):
            specs.append(f"{head}:{path}")
        if not st.startswith("A") and size_ref:
            specs.append(f"{size_ref}:{path}")
    sizes = _batch_blob_nbytes(specs)
    rows: list[dict] = []
    for st, path in pairs:
        added, deleted, binary = stats.get(path, (0, 0, False))
        secret = is_secret_review_path(path)
        nbytes = 0 if secret else max(sizes.get(f"{head}:{path}", 0), sizes.get(f"{size_ref}:{path}", 0))
        rows.append({
            "path": path,
            "git_status": st[:1] if st else "",
            "reason": review_exclusion_reason(path, added, deleted, binary, nbytes),
            "added": added,
            "deleted": deleted,
            "blob_bytes": nbytes,
        })
    return rows, ""

def review_diff_argv(base: str, head: str, paths: list[str], three_dot: bool = True) -> list[str]:
    spec = f"{base}...{head}" if three_dot else f"{base}..{head}"
    cmd = ["git", "--literal-pathspecs", *GIT_SAFE_DIFF_FLAGS, "diff", "--no-renames", *REVIEW_DIFF_FLAGS, spec]
    if paths:
        cmd.extend(["--", *paths])
    return cmd

def git_review_diff(base: str, head: str = "HEAD", three_dot: bool = True) -> tuple[str, str]:
    """Review diff with textconv and external drivers disabled. Excluded paths are omitted."""
    rows, err = review_file_list(base, head, three_dot=three_dot)
    if err:
        return "", err
    include = [r["path"] for r in rows if not r["reason"] and not is_secret_review_path(r["path"])]
    if not include:
        return "", ""
    chunks: list[str] = []
    for i in range(0, len(include), 200):
        res = subprocess.run(review_diff_argv(base, head, include[i : i + 200], three_dot=three_dot), capture_output=True)
        if res.returncode != 0:
            return "", res.stderr.decode("utf-8", errors="replace").strip()
        chunks.append(res.stdout.decode("utf-8", errors="replace"))
    return "".join(chunks), ""

def load_review_manifest(path: str) -> tuple[list[dict], str]:
    """One entry per file: path, status reviewed|skipped, reason, lines_read, total."""
    p = Path(path)
    if not p.is_file():
        return [], f"review manifest not found: {path}"
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except Exception as exc:
        return [], f"review manifest: {exc}"
    entries = data.get("files") if isinstance(data, dict) else data
    if not isinstance(entries, list):
        return [], "review manifest must be a JSON list or an object with files"
    out: list[dict] = []
    seen: set[str] = set()
    for i, ent in enumerate(entries):
        if not isinstance(ent, dict) or not str(ent.get("path") or "").strip():
            return [], f"review manifest entry {i} is missing path"
        norm_p = norm_rel_path(str(ent["path"]))
        if norm_p in seen:
            return [], f"review manifest duplicate path: {norm_p}"
        seen.add(norm_p)
        status = str(ent.get("status") or "").strip().lower()
        if status not in {"reviewed", "skipped"}:
            return [], f"review manifest {ent.get('path')}: status must be reviewed or skipped"
        try:
            lines_read = int(ent.get("lines_read") or 0)
            total = int(ent.get("total") or 0)
        except (TypeError, ValueError):
            return [], f"review manifest {ent.get('path')}: lines_read and total must be integers"
        if lines_read < 0 or total < 0:
            return [], f"review manifest {ent.get('path')}: lines_read and total must be non-negative"
        out.append({
            "path": norm_p,
            "status": status,
            "reason": str(ent.get("reason") or "").strip(),
            "lines_read": lines_read,
            "total": total,
        })
    return out, ""

def apply_review_manifest(
    scope_rows: list[dict],
    manifest: list[dict],
    blob_lines: dict[str, int] | None = None,
) -> tuple[list[dict], list[str], float]:
    """Match a manifest to files in scope. A missing file, incomplete read, or skip without reason is a problem."""
    by_path = {ent["path"]: ent for ent in manifest}
    problems: list[str] = []
    cov: list[dict] = []
    reviewed = 0
    reviewable = 0
    for row in scope_rows:
        path = row["path"]
        excluded = str(row.get("reason") or "")
        is_deleted = str(row.get("git_status") or "").startswith("D")
        if not excluded and not is_deleted:
            reviewable += 1
        ent = by_path.get(path)
        if ent is None:
            problems.append(f"missing file: {path}")
            cov.append({"path": path, "lines": 0, "lines_read": 0, "total": 0, "status": "missing", "reason": ""})
            continue
        reason = ent["reason"]
        if ent["status"] == "skipped" and not reason:
            problems.append(f"skip without a reason: {path}")
        elif ent["status"] == "skipped" and not excluded and not is_deleted:
            problems.append(f"cannot skip reviewable file: {path} ({reason})")
        if excluded and ent["status"] == "reviewed":
            problems.append(f"{path}: excluded ({excluded}) was marked reviewed")
        if ent["status"] == "reviewed" and not excluded:
            if not is_deleted:
                actual = (blob_lines or {}).get(path)
                if actual is not None and actual > 0:
                    if ent["total"] < actual or ent["lines_read"] < actual:
                        problems.append(f"incomplete review: {path} ({ent['lines_read']}/{actual})")
                elif ent["total"] > 0 and ent["lines_read"] < ent["total"]:
                    problems.append(f"incomplete review: {path} ({ent['lines_read']}/{ent['total']})")
                elif ent["total"] == 0 and int(row.get("added") or 0) > 0:
                    problems.append(f"incomplete review: {path} (0/0 on non-empty diff)")
                reviewed += 1
            status = f"reviewed {ent['lines_read']}/{ent['total']}"
        else:
            status = f"skipped ({reason or 'no reason'})"
        cov.append({
            "path": path,
            "lines": ent["total"],
            "lines_read": ent["lines_read"],
            "total": ent["total"],
            "status": status,
            "reason": reason,
        })
    if reviewable > 0 and reviewed == 0 and not problems:
        problems.append("no reviewable files were reviewed (0% coverage)")
    rate = min(1.0, reviewed / reviewable) if reviewable else 1.0
    return cov, problems, rate

_FINDING_KEYS = (
    "path", "existing_code", "severity", "domain", "evidence", "status",
    "anchor", "dismissal", "ground", "cite", "category", "waiver",
)
_PROTECTED_FINDING_CATEGORIES = frozenset({
    "memory safety",
    "concurrency",
    "declaration consistency",
    "behaviour/compatibility change",
    "behavior/compatibility change",
    "unused parameters",
    "security",
    "auth",
    "injection",
    "data-loss",
    "data loss",
    "crypto",
    "privilege",
})

def load_findings_file(path: str) -> tuple[list[dict], str]:
    """JSONL, a JSON list, a single JSON finding object, or {"findings": [...]}."""
    p = Path(path)
    if not p.is_file():
        return [], f"findings file not found: {path}"
    raw = p.read_text(encoding="utf-8")
    stripped = raw.strip()
    if not stripped:
        return [], ""
    if stripped.startswith("[") or stripped.startswith("{"):
        try:
            data = json.loads(stripped)
        except json.JSONDecodeError:
            data = None
        if isinstance(data, dict):
            if "findings" in data and isinstance(data.get("findings"), list):
                return [
                    x if isinstance(x, dict) else {"path": "", "existing_code": str(x), "severity": "P1", "domain": 0, "evidence": "unparseable finding", "status": "open"}
                    for x in data["findings"]
                ], ""
            if any(k in data for k in ("path", "existing_code", "severity", "evidence")):
                return [data], ""
            if not data:
                return [], ""
        if isinstance(data, list):
            return [
                x if isinstance(x, dict) else {"path": "", "existing_code": str(x), "severity": "P1", "domain": 0, "evidence": "unparseable finding", "status": "open"}
                for x in data
            ], ""
    return parse_findings_jsonl(raw), ""

def parse_findings_jsonl(blob: str) -> list[dict]:
    """Parse one finding per line. Unparseable or non-object lines stay on the list."""
    out: list[dict] = []
    for line in (blob or "").splitlines():
        line = line.strip()
        if not line or line == "(none)" or line.startswith("#"):
            continue
        if not line.startswith("{"):
            out.append({
                "path": "", "existing_code": line, "severity": "P1", "domain": 0,
                "evidence": "unparseable finding", "status": "open",
            })
            continue
        try:
            obj = json.loads(line)
        except json.JSONDecodeError:
            out.append({
                "path": "", "existing_code": line, "severity": "P1", "domain": 0,
                "evidence": "unparseable finding", "status": "open",
            })
            continue
        if isinstance(obj, dict):
            out.append(obj)
        else:
            out.append({
                "path": "", "existing_code": line, "severity": "P1", "domain": 0,
                "evidence": "unparseable finding", "status": "open",
            })
    return out

def parse_findings_block(text: str) -> list[dict]:
    """Collect findings across all non-fenced ## Findings sections (CRLF-safe, immune to decoy blocks)."""
    out: list[dict] = []
    fence_ch, fence_len = "", 0
    in_findings = False
    buf: list[str] = []
    for raw in (text or "").splitlines():
        fence_ch, fence_len, toggled = step_fence(raw, fence_ch, fence_len)
        if not fence_ch and not toggled:
            if re.match(r"^## Findings[ \t]*$", raw):
                if buf:
                    out.extend(parse_findings_jsonl("\n".join(buf)))
                    buf = []
                in_findings = True
                continue
            if in_findings and re.match(r"^## ", raw):
                if buf:
                    out.extend(parse_findings_jsonl("\n".join(buf)))
                    buf = []
                in_findings = False
                continue
        if in_findings:
            buf.append(raw)
    if buf:
        out.extend(parse_findings_jsonl("\n".join(buf)))
    return out

def _finding_diff(base: str, head: str, path: str) -> str:
    if not path or is_secret_review_path(path):
        return ""
    res = subprocess.run(review_diff_argv(base, head, [path]), capture_output=True)
    if res.returncode != 0:
        return ""
    return res.stdout.decode("utf-8", errors="replace")

def _diff_code_texts(diff_text: str) -> tuple[str, str]:
    """Extract (diff_code_incl_deletions, added_only_code) from a unified diff (never metadata headers)."""
    all_code: list[str] = []
    add_only: list[str] = []
    rem_del = rem_add = 0
    for raw in (diff_text or "").split("\n"):
        if rem_del == 0 and rem_add == 0:
            hdr = raw[:-1] if raw.endswith("\r") else raw
            hm = HUNK_RE.match(hdr)
            if hm:
                rem_del = int(hm.group(2)) if hm.group(2) is not None else 1
                rem_add = int(hm.group(4)) if hm.group(4) is not None else 1
            continue
        if raw.startswith("\\ No newline"):
            continue
        if raw.startswith("+"):
            rem_add = max(0, rem_add - 1)
            line = raw[1:]
            all_code.append(line)
            add_only.append(line)
        elif raw.startswith("-"):
            rem_del = max(0, rem_del - 1)
            all_code.append(raw[1:])
        elif raw.startswith(" "):
            rem_del = max(0, rem_del - 1)
            rem_add = max(0, rem_add - 1)
            all_code.append(raw[1:])
    return "\n".join(all_code), "\n".join(add_only)

def _cited_line(head: str, cite: str, cache: dict[str, list[str]] | None = None) -> str:
    m = re.fullmatch(r"(.+):(\d+)", (cite or "").strip())
    if not m:
        return ""
    path, n = norm_rel_path(m.group(1)), int(m.group(2))
    if not path or is_secret_review_path(path):
        return ""
    if cache is not None and path in cache:
        lines = cache[path]
    else:
        lines = git_show_text(head, path).splitlines()
        if cache is not None:
            cache[path] = lines
    if n < 1 or n > len(lines):
        return ""
    return lines[n - 1]

def _base_has_decision(base_ref: str, decision_id: str) -> bool:
    if not base_ref or not ref_exists(base_ref):
        return False
    return decision_status(decision_id, ref=base_ref) == "accepted"

def _waiver_ok(waiver: str, base_ref: str = "", adr_cache: dict[str, bool] | None = None) -> tuple[bool, bool]:
    """Return (valid_waiver, is_verified_base_adr). Requires an accepted D-nnn ADR on base_ref (no unauthenticated 'owner' bypass)."""
    w = (waiver or "").strip().upper()
    if re.fullmatch(r"D-0*[1-9]\d*", w):
        if adr_cache is not None and w in adr_cache:
            ok = adr_cache[w]
        else:
            ok = _base_has_decision(base_ref, w) if base_ref else (decision_status(w, ref="") == "accepted")
            if adr_cache is not None:
                adr_cache[w] = ok
        return ok, ok
    return False, False

def evaluate_findings(raw_findings: list[dict], base: str, head: str) -> list[dict]:
    """Anchor each quote to parsed review-diff code lines. Invalid dismissals & unfixed claims go back to open."""
    out: list[dict] = []
    diff_cache: dict[str, tuple[str, str]] = {}
    file_cache: dict[str, list[str]] = {}
    adr_cache: dict[str, bool] = {}
    for raw in raw_findings:
        path = norm_rel_path(str(raw.get("path") or ""))
        existing = str(raw.get("existing_code") if raw.get("existing_code") is not None else "")
        sev = str(raw.get("severity") or "").strip().upper()
        try:
            domain = int(raw.get("domain") or 0)
        except (TypeError, ValueError):
            domain = 0
        evidence = str(raw.get("evidence") or "")
        status = str(raw.get("status") or "open").strip().lower()
        if status not in {"open", "fixed", "dismissed"}:
            status = "open"
        ground = str(raw.get("ground") or "").strip().upper()
        cite = str(raw.get("cite") or raw.get("citation") or "").strip()
        category = str(raw.get("category") or "").strip().lower()
        waiver = str(raw.get("waiver") or "").strip()
        if path in diff_cache:
            code_text, add_text = diff_cache[path]
        else:
            code_text, add_text = _diff_code_texts(_finding_diff(base, head, path))
            diff_cache[path] = (code_text, add_text)
        anchor = "anchored" if existing and existing in code_text else "unanchored"
        dismissal = ""
        if status == "fixed" and existing and existing in add_text:
            status = "open"
        if status == "dismissed":
            ground_ok = False
            if ground == "A":
                ground_ok = bool(existing) and existing not in code_text
            elif ground == "B":
                line = _cited_line(head, cite, cache=file_cache)
                stripped_line = line.strip()
                ground_ok = (
                    bool(stripped_line)
                    and bool(re.search(r"[A-Za-z0-9_]", stripped_line))
                    and line in evidence
                    and stripped_line != existing.strip()
                )
            protected = category in _PROTECTED_FINDING_CATEGORIES
            if protected:
                w_ok, is_adr = _waiver_ok(waiver, base_ref=base, adr_cache=adr_cache)
                dismissal = "valid" if (is_adr or (w_ok and ground_ok)) else "invalid"
            else:
                dismissal = "valid" if ground_ok else "invalid"
            if dismissal != "valid":
                status = "open"
        out.append({
            "path": path,
            "existing_code": redact_secrets(existing),
            "severity": sev,
            "domain": domain,
            "evidence": redact_secrets(evidence),
            "status": status,
            "anchor": anchor,
            "dismissal": dismissal,
            "ground": ground,
            "cite": cite,
            "category": category,
            "waiver": waiver,
        })
    return out

def format_findings_jsonl(findings: list[dict]) -> str:
    return "\n".join(
        json.dumps({k: f.get(k, "") for k in _FINDING_KEYS}, ensure_ascii=False) for f in findings
    )

def findings_precision(findings: list[dict]) -> float | None:
    """confirmed / (confirmed + dismissed). Unanchored quotes stay out of the ratio."""
    confirmed = dismissed = 0
    for finding in findings:
        status = str(finding.get("status") or "")
        if status in {"open", "fixed"} and str(finding.get("anchor") or "") != "unanchored":
            confirmed += 1
        elif status == "dismissed" and finding.get("dismissal") == "valid":
            dismissed += 1
    denom = confirmed + dismissed
    if denom == 0:
        return None
    return confirmed / denom

def is_blocking_finding(finding: dict) -> bool:
    if str(finding.get("severity") or "").upper() not in {"P0", "P1"}:
        return False
    if finding.get("status") == "fixed":
        return False
    if finding.get("status") == "dismissed" and finding.get("dismissal") == "valid":
        return False
    return True

def _blocker_label(finding: dict) -> str:
    return (
        f"{finding.get('path') or '?'} {finding.get('severity') or '?'} "
        f"({finding.get('status') or 'open'}, {finding.get('anchor') or 'unanchored'})"
    )

def blocking_findings_in_text(text: str, base: str, head: str) -> list[str]:
    evaluated = evaluate_findings(parse_findings_block(text), base, head)
    return [_blocker_label(f) for f in evaluated if is_blocking_finding(f)]

def blocking_findings_for_item(item: dict, base: str, head: str, note: dict | None = None) -> str:
    """Open P0/P1 on the task being merged (checking both task file and Git Note for --notes-only). M0 scans changed task files."""
    texts: list[str] = []
    tid = str(item.get("task_id") or "").strip()
    if tid:
        _, _, txt = read_task_on_ref(head, tid)
        if txt:
            texts.append(txt)
    else:
        pairs, err = git_diff_name_status(base, head)
        if err:
            return f"open P0/P1 findings: unable to list tasks ({err})"
        task_paths = [path for st, path in pairs if not st.startswith("D") and path.startswith("tasks/") and path.endswith(".md")]
        if task_paths:
            blobs = batch_git_cat_files([f"{head}:{p}" for p in task_paths])
            for p in task_paths:
                txt = blobs.get(f"{head}:{p}", "")
                if txt and "## Findings" in txt:
                    texts.append(txt)
    blockers: list[str] = []
    for txt in texts:
        blockers.extend(blocking_findings_in_text(txt, base, head))
    note_obj = note if note is not None else read_verify_note(rev_sha(head))
    if isinstance(note_obj, dict) and isinstance(note_obj.get("findings"), list) and note_obj["findings"]:
        eval_note = evaluate_findings([x for x in note_obj["findings"] if isinstance(x, dict)], base, head)
        for f in eval_note:
            if is_blocking_finding(f):
                lbl = _blocker_label(f)
                if lbl not in blockers:
                    blockers.append(lbl)
    if blockers:
        return "open P0/P1 findings: " + "; ".join(blockers)
    return ""

RISK_FILE_LINES = 50
RISK_GROUP_LINES = 100

def review_risk_list(base: str, head: str = "HEAD", three_dot: bool = True, rows: list[dict] | None = None) -> tuple[list[dict], str]:
    """High-to-low risk list when one file changes by 50+ lines or one directory by 100+."""
    if rows is None:
        stats, serr = _review_numstat_map(base, head, three_dot=three_dot)
        if serr:
            return [], serr
        rows = [{"path": p, "added": a, "deleted": d} for p, (a, d, _b) in stats.items()]
    sens = load_a1_sensitive_paths(base_ref=base)
    items: list[dict] = []
    groups: dict[str, int] = {}
    for row in rows:
        path = row["path"]
        if is_code_attest_excluded(path):
            continue
        changed = int(row.get("added") or 0) + int(row.get("deleted") or 0)
        group = path.rsplit("/", 1)[0] if "/" in path else "(root)"
        groups[group] = groups.get(group, 0) + changed
        items.append({
            "path": path,
            "lines": changed,
            "group": group,
            "sensitive": bool(hits_sensitive_path(path, sens)),
        })
    triggered = any(it["lines"] >= RISK_FILE_LINES for it in items) or any(n >= RISK_GROUP_LINES for n in groups.values())
    if not triggered:
        return [], ""
    items.sort(key=lambda it: (not it["sensitive"], -it["lines"], it["path"]))
    return items, ""

def _brief_field(text: str, label: str) -> str:
    m = re.search(rf"(?mi)^[ \t]*[-*]?[ \t]*\**{re.escape(label)}\**:?[ \t]*\**[ \t]*([^\r\n]+)$", text or "")
    return m.group(1).strip() if m else ""

def format_change_brief(text: str) -> str:
    """One line from a change fragment. Empty or unstructured text is none recorded."""
    if not (text or "").strip():
        return "none recorded"
    workflow = _brief_field(text, "Workflow")
    before = _brief_field(text, "Before")
    after = _brief_field(text, "After")
    loc = _brief_field(text, "Location")
    required = _brief_field(text, "Required fix")
    acceptance = _brief_field(text, "Acceptance check")
    owner = _brief_field(text, "Owner choice")
    if not any((workflow, before, after, loc, required, acceptance, owner)):
        return "none recorded"
    return (
        f"{workflow or 'unspecified'}; {before or 'unspecified'} → {after or 'unspecified'} @ {loc or 'unspecified'}; "
        f"required fix: {required or 'none'}; acceptance: {acceptance or 'none'}; owner: {owner or 'none'}"
    )

def change_brief_for_ref(ref: str, tid: str = "", since_ref: str = "") -> str:
    """Read changes/T-nnn.md from a git ref (bounded by since_ref when provided). Missing brief is none recorded."""
    if not ref or not ref_exists(ref):
        return "none recorded"
    if since_ref and ref_exists(since_ref) and not tid:
        diff_names, err = git_diff_names(since_ref, ref, three_dot=True)
        if err:
            return "none recorded"
        paths = sorted(p for p in diff_names if p.startswith("changes/") and p.endswith(".md"))
    else:
        listed = subprocess.run(
            ["git", "-c", "core.quotepath=false", "ls-tree", "-r", "--name-only", "-z", ref, "changes/"],
            capture_output=True,
        )
        if listed.returncode != 0:
            return "none recorded"
        paths = sorted(
            p.decode("utf-8", errors="replace").strip()
            for p in listed.stdout.split(b"\0")
            if p and p.decode("utf-8", errors="replace").strip().endswith(".md")
        )
    if tid:
        paths = [p for p in paths if task_file_matches(p, tid)]
    if not paths:
        return "none recorded"
    blobs = batch_git_cat_files([f"{ref}:{p}" for p in paths])
    parts: list[str] = []
    for path in paths:
        line = format_change_brief(blobs.get(f"{ref}:{path}", ""))
        if line != "none recorded":
            parts.append(line if tid else f"{path}: {line}")
    return " | ".join(parts) if parts else "none recorded"

DEFAULT_REVIEW_CHECKLIST = (
    "favor precision; stay silent when context is unclear. "
    "Domains: 1 Correctness & Soundness; 2 Architecture & Dependencies; "
    "3 Security & Safety; 4 Performance & Footprint; 5 Code Quality & Anti-Slop; "
    "6 Verifiability & Rigor; 7 Operational Readiness & UX; 8 Delivery & Coordination."
)
DEFAULT_REVIEW_RULE = {"glob": "(default)", "checklist": DEFAULT_REVIEW_CHECKLIST, "merge_default": "review"}

def load_review_rules(path: str = "verify/review-rules.json", base_ref: str = "", head_ref: str = "HEAD") -> tuple[list[dict], str]:
    """Optional path-glob checklist. Authoritative from base_ref when supplied; never falls back to uncommitted tree when base_ref is valid."""
    raw_text: str | None = None
    rel = norm_rel_path(path)
    if base_ref and base_ref != "unknown" and ref_exists(base_ref):
        base_txt = git_show_text(base_ref, rel)
        if base_txt:
            raw_text = base_txt
        else:
            if head_ref and ref_exists(head_ref) and git_show_text(head_ref, rel):
                return [], f"review rules: ignoring untrusted branch-only {rel} (must exist on {base_ref})"
            return [], ""
    if raw_text is None:
        p = Path(path)
        if not p.is_file():
            return [], ""
        try:
            raw_text = p.read_text(encoding="utf-8")
        except OSError as exc:
            return [], f"review rules: {exc}"
    try:
        data = json.loads(raw_text)
    except Exception as exc:
        return [], f"review rules: {exc}"
    rules = data.get("rules") if isinstance(data, dict) else data
    if not isinstance(rules, list):
        return [], "review rules must be a list or an object with rules"
    out: list[dict] = []
    for i, rule in enumerate(rules):
        if not isinstance(rule, dict) or not str(rule.get("glob") or "").strip():
            return [], f"review rules entry {i} needs a glob"
        cl_raw = rule.get("checklist")
        if isinstance(cl_raw, list):
            cl_str = "; ".join(str(x).strip() for x in cl_raw if str(x).strip()) or DEFAULT_REVIEW_CHECKLIST
        else:
            cl_str = str(cl_raw or DEFAULT_REVIEW_CHECKLIST)
        out.append({
            "id": _UNICODE_NL_RE.sub(" ", str(rule.get("id") or "")).strip(),
            "glob": _UNICODE_NL_RE.sub(" ", str(rule["glob"])).strip(),
            "checklist": _UNICODE_NL_RE.sub(" ", cl_str).strip(),
            "merge_default": _UNICODE_NL_RE.sub(" ", str(rule.get("merge_default") or "review")).strip() or "review",
        })
    return out, ""

def rule_for_path(path: str, rules: list[dict]) -> dict:
    pl = norm_rel_path(path).lower()
    for rule in rules:
        if matches_glob(pl, rule["glob"].lower()):
            return rule
    return dict(DEFAULT_REVIEW_RULE)

def verifier_rule_lines(base: str, head: str = "HEAD") -> list[str]:
    """One line per changed file. First matching glob wins; otherwise the default checklist."""
    rules, err = load_review_rules(base_ref=base, head_ref=head)
    if err:
        return [redact_secrets(_UNICODE_NL_RE.sub(" ", err).strip())]
    rows: list[dict] = []
    if base and base != "unknown" and ref_exists(base):
        rows, rerr = review_file_list(base, head)
        if rerr:
            return [redact_secrets(f"review rules: {rerr}")]
    visible = [r for r in rows if not is_code_attest_excluded(r["path"])]
    if not visible:
        rule = DEFAULT_REVIEW_RULE
        return [f"(no changed files) glob={rule['glob']} merge_default={rule['merge_default']} {rule['checklist']}"]
    lines: list[str] = []
    for row in visible:
        if row.get("reason"):
            lines.append(redact_secrets(f"{row['path']}: excluded ({row['reason']})"))
            continue
        rule = rule_for_path(row["path"], rules)
        lines.append(redact_secrets(f"{row['path']}: glob={rule['glob']} merge_default={rule['merge_default']} {rule['checklist']}"))
    return lines

def resolve_source_ref(tid: str, explicit_branch: str = "") -> str:
    if explicit_branch:
        return explicit_branch if ref_exists(explicit_branch) else ""
    for cand in (f"origin/smort/{tid}", f"smort/{tid}"):
        if ref_exists(cand):
            return cand
    return ""

def find_smort_new(root: Path = Path(".")) -> list[Path]:
    skip = {".git", "node_modules", ".venv", "venv", "target", "dist", "build", "__pycache__"}
    hits: list[Path] = []
    for cur, dirs, files in os.walk(root):
        dirs[:] = sorted(d for d in dirs if d not in skip)
        for fn in sorted(files):
            if fn.endswith(".smort-new"):
                p = Path(cur) / fn
                try:
                    hits.append(p.relative_to(root))
                except ValueError:
                    hits.append(p)
    return hits

def feature_progress(pm_path: Path = Path("PROJECT-MAP.md")) -> tuple[int, int, int] | None:
    if not pm_path.is_file():
        return None
    rows = parse_pm_table(pm_path.read_text(encoding="utf-8", errors="replace"), "<!-- PROJECT-MAP:FEATURES:START -->", "<!-- PROJECT-MAP:FEATURES:END -->")
    must = [r for r in rows if r.get("MoSCoW", "").lower() == "must"]
    done = sum(1 for r in must if r.get("Status", "").lower() == "verified")
    pct = int(round(100 * done / len(must))) if must else 0
    return done, len(must), pct

def format_feature_progress(pm_path: Path = Path("PROJECT-MAP.md")) -> str:
    fp = feature_progress(pm_path)
    if fp is None:
        return "unknown"
    return f"{fp[0]}/{fp[1]} Must verified ({fp[2]}%)"

def code_index_age_days(idx_path: Path = Path("verify/code-index.json")) -> float | None:
    """Fast O(1) header peek for verify/code-index.json age in days without parsing multi-MB JSON."""
    if not idx_path.is_file():
        return None
    try:
        with idx_path.open("rb") as fh:
            head = fh.read(2048).decode("utf-8", errors="replace")
        m = re.search(r'"built_at_utc"\s*:\s*"([^"]+)"', head)
        if not m:
            return None
        dt = datetime.datetime.fromisoformat(m.group(1).replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=datetime.timezone.utc)
        return max(0.0, (datetime.datetime.now(datetime.timezone.utc) - dt).total_seconds() / 86400.0)
    except Exception:
        return None

def git_show_text(ref: str, rel_path: str) -> str:
    if not ref or not rel_path or not isinstance(ref, str) or not isinstance(rel_path, str):
        return ""
    cwd = os.getcwd()
    cached = _git_memo_get("git_show_text", (ref, rel_path), cwd=cwd)
    if cached is not _GIT_MEMO_MISS:
        return str(cached)
    sig_before = _git_state_sig(cwd) if _git_cache_enabled() else _GIT_MEMO_MISS
    res = subprocess.run(["git", "show", f"{ref}:{rel_path}"], capture_output=True, text=True, errors="replace")
    ok = res.returncode == 0
    val = res.stdout if ok else ""
    _git_memo_set("git_ls_tree_has", (ref, rel_path), ok, cwd=cwd, expected_sig=sig_before)
    if len(val) <= _GIT_SHOW_MAX_CACHE_CHARS:
        _git_memo_set("git_show_text", (ref, rel_path), val, cwd=cwd, expected_sig=sig_before)
    return val

def batch_git_cat_bytes(specs: list[str]) -> dict[str, bytes]:
    """Read raw bytes of multiple Git objects (<rev>:<path>) in a single deadlock-free git cat-file --batch call."""
    if not specs:
        return {}
    safe_specs = [s for s in specs if "\n" not in s and "\r" not in s]
    out: dict[str, bytes] = {}
    if safe_specs:
        proc = subprocess.Popen(
            ["git", "cat-file", "--batch"],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
        )
        raw_out, _ = proc.communicate(("\n".join(safe_specs) + "\n").encode("utf-8"))
        if proc.returncode == 0:
            buf = io.BytesIO(raw_out)
            for spec in safe_specs:
                hdr = buf.readline()
                if not hdr:
                    break
                parts = hdr.decode("utf-8", errors="replace").strip().split()
                if len(parts) == 3 and parts[1] in ("blob", "tree", "commit", "tag") and parts[2].isdigit():
                    size = int(parts[2])
                    out[spec] = buf.read(size)
                    buf.read(1)  # trailing LF
    for spec in specs:
        if spec not in safe_specs:
            res = subprocess.run(["git", "cat-file", "-p", spec], capture_output=True)
            if res.returncode == 0:
                out[spec] = res.stdout
    return out

def batch_git_cat_files(specs: list[str]) -> dict[str, str]:
    """Read UTF-8 text of multiple Git objects (<rev>:<path>) in a single deadlock-free git cat-file --batch call."""
    return {k: v.decode("utf-8", errors="replace") for k, v in batch_git_cat_bytes(specs).items()}

def load_tasks_from_ref(ref: str, include_archive: bool = False) -> tuple[dict[str, dict], set[str], set[str]]:
    """Batch-read tasks/T-*.md (and optional tasks/archive/T-*.md) directly from a Git ref via ls-tree + cat-file."""
    ls = subprocess.run(["git", "-c", "core.quotepath=false", "ls-tree", "-r", "--name-only", "-z", ref, "tasks/"], capture_output=True)
    if ls.returncode != 0:
        return {}, set(), set()
    active_paths, arch_paths = [], []
    for raw in ls.stdout.split(b"\0"):
        if not raw:
            continue
        p = raw.decode("utf-8", errors="replace")
        if re.match(r"^tasks/T-[^/]+\.md$", p):
            active_paths.append(p)
        elif include_archive and re.match(r"^tasks/archive/T-[^/]+\.md$", p):
            arch_paths.append(p)
    specs = [f"{ref}:{p}" for p in sorted(active_paths) + sorted(arch_paths)]
    blobs = batch_git_cat_files(specs)
    tasks: dict[str, dict] = {}
    for p in sorted(active_paths):
        txt = blobs.get(f"{ref}:{p}", "")
        if not txt:
            continue
        d = parse_fm(txt, f"{ref}:{p}", require=False)
        if d.get("id"):
            tasks[d["id"]] = d
    archived, archived_consts = set(), set()
    for p in sorted(arch_paths):
        txt = blobs.get(f"{ref}:{p}", "")
        if not txt:
            continue
        ad = parse_fm(txt, f"{ref}:{p}", require=False)
        if ad.get("id"):
            archived.add(ad["id"])
        for c in as_list(ad.get("constituents")):
            archived_consts.add(c)
    return tasks, archived, archived_consts

def task_file_matches(name: str, tid: str) -> bool:
    """Exact task-ID boundary match so 'T-10' matches 'T-10.md' or 'T-10-slug.md' but NEVER 'T-100-slug.md'."""
    base = Path(name).name
    return bool(tid) and base.endswith(".md") and bool(re.match(rf"^{re.escape(tid)}(?:[-.]|$)", base))

def find_task_files(ref: str, tasks_dir: Path = Path("tasks")) -> list[Path]:
    """Resolve a task file path or task ID unambiguously without prefix collisions or root-file shadowing."""
    if "/" in ref or "\\" in ref or ref.endswith(".md"):
        p = Path(ref)
        if p.is_file():
            return [p]
    if not tasks_dir.is_dir():
        return []
    return sorted(f for f in tasks_dir.iterdir() if f.is_file() and task_file_matches(f.name, ref))

def find_task_file(ref: str, tasks_dir: Path = Path("tasks")) -> Path | None:
    hits = find_task_files(ref, tasks_dir)
    return hits[0] if len(hits) == 1 else None

def read_task_on_ref(ref: str, tid_or_path: str) -> tuple[str, dict, str]:
    """Read authoritative task file (rel_path, frontmatter, raw_text) from a Git ref."""
    if not ref or not tid_or_path:
        return "", {}, ""
    if tid_or_path.endswith(".md") and "/" in tid_or_path:
        rel = tid_or_path.removeprefix("./").lstrip("/")
        txt = git_show_text(ref, rel)
        if txt:
            return rel, parse_fm(txt, f"{ref}:{rel}", require=False), txt
    ls = subprocess.run(
        ["git", "-c", "core.quotepath=false", "ls-tree", "--name-only", ref, "tasks/"],
        capture_output=True, text=True,
    )
    if ls.returncode != 0:
        return "", {}, ""
    m_tid = re.match(r"^(T-\d+)", Path(tid_or_path).name)
    tid = m_tid.group(1) if m_tid else tid_or_path
    hits = sorted(p.strip() for p in ls.stdout.splitlines() if task_file_matches(p.strip(), tid))
    if len(hits) != 1:
        return "", {}, ""
    txt = git_show_text(ref, hits[0])
    if not txt:
        return "", {}, ""
    return hits[0], parse_fm(txt, f"{ref}:{hits[0]}", require=False), txt

def update_frontmatter(text: str, updates: dict[str, str]) -> str:
    """Update or append key: value fields inside YAML frontmatter without disturbing body or leaving orphan list items."""
    m = re.match(r"^(---[ \t]*\r?\n)(.*?)(\r?\n---[ \t]*(?:\r?\n|$))", text, re.S)
    if not m:
        raise ValueError("missing YAML frontmatter")
    clean_updates: dict[str, str] = {}
    for k, v in updates.items():
        sv = _UNICODE_NL_RE.sub(" ", str(v)).strip()
        clean_updates[k] = sv
    lines = re.split(r"\r\n|\n|\r", m.group(2))
    seen: set[str] = set()
    out: list[str] = []
    skip_list = False
    for ln in lines:
        km = re.match(r"^([A-Za-z_][A-Za-z0-9_]*)\s*:", ln)
        if km:
            skip_list = False
            k = km.group(1)
            if k in clean_updates:
                if k not in seen:
                    out.append(f"{k}: {clean_updates[k]}")
                    seen.add(k)
                skip_list = True
                continue
        elif skip_list and re.match(r"^\s*-\s+", ln):
            continue
        else:
            skip_list = False
        out.append(ln)
    for k, v in clean_updates.items():
        if k not in seen:
            out.append(f"{k}: {v}")
    return m.group(1) + "\n".join(out) + m.group(3) + text[m.end():]

def compute_code_tree_hash(ref: str = "HEAD") -> str:
    """Deterministic SHA-256 over all Git tree blobs & file modes at <ref> excluding tasks/, handoffs/, changes/, verify/events/*.jsonl."""
    res = subprocess.run(
        ["git", "-c", "core.quotepath=false", "ls-tree", "-r", "-z", "--full-tree", ref],
        capture_output=True,
    )
    if res.returncode != 0:
        err = res.stderr.decode("utf-8", errors="replace").strip()
        raise ValueError(f"unable to inspect git tree for '{ref}': {err}")
    entries = []
    for raw in res.stdout.split(b"\0"):
        if b"\t" not in raw:
            continue
        meta_b, path_b = raw.split(b"\t", 1)
        path = path_b.decode("utf-8", errors="replace")
        if is_code_attest_excluded(path):
            continue
        entries.append(f"{meta_b.decode('utf-8', errors='replace')}\t{path}")
    entries.sort()
    return hashlib.sha256("\n".join(entries).encode("utf-8")).hexdigest()

def canonical_attest_payload(note: dict) -> bytes:
    body = {k: v for k, v in note.items() if k != "sig"}
    return json.dumps(body, sort_keys=True, separators=(",", ":")).encode("utf-8")

def _notes_merge_cmd(strategy: str, src_ref: str) -> list[str]:
    return [
        "git", "-c", "user.name=smort", "-c", "user.email=smort@local",
        "notes", f"--ref={ATTEST_NOTES_REF}", "merge", "-s", strategy, src_ref,
    ]

def fetch_verify_notes(remote: str = "origin") -> bool:
    """Fetch remote verification notes to a staging ref and merge into local notes without losing unpushed local notes."""
    if not has_origin(remote):
        return False
    staging = f"refs/notes/{remote}/smort-verify"
    fr = subprocess.run(
        ["git", "fetch", "--quiet", remote, f"+{ATTEST_NOTES_REF}:{staging}"],
        capture_output=True, text=True,
    )
    invalidate_git_cache()
    if fr.returncode != 0 or not ref_exists(staging):
        return False
    if ref_exists(ATTEST_NOTES_REF):
        mr = subprocess.run(_notes_merge_cmd("theirs", staging), capture_output=True, text=True)
        invalidate_git_cache()
        return mr.returncode == 0
    ur = subprocess.run(["git", "update-ref", ATTEST_NOTES_REF, staging], capture_output=True, text=True)
    invalidate_git_cache()
    return ur.returncode == 0

def push_verify_notes(remote: str = "origin", retries: int = 4) -> tuple[bool, str]:
    """Concurrency-safe push for refs/notes/smort-verify: retries on non-FF by fetching staging + merging (-s ours)."""
    if not has_origin(remote):
        return False, f"remote '{remote}' not configured"
    staging = f"refs/notes/{remote}/smort-verify"
    last_err = ""
    for attempt in range(max(1, retries)):
        pr = subprocess.run(
            ["git", "push", remote, f"{ATTEST_NOTES_REF}:{ATTEST_NOTES_REF}"],
            capture_output=True, text=True,
        )
        invalidate_git_cache()
        if pr.returncode == 0:
            return True, ""
        last_err = pr.stderr.strip() or pr.stdout.strip()
        if attempt + 1 >= retries:
            break
        fr = subprocess.run(
            ["git", "fetch", "--quiet", remote, f"+{ATTEST_NOTES_REF}:{staging}"],
            capture_output=True, text=True,
        )
        invalidate_git_cache()
        if fr.returncode != 0 or not ref_exists(staging):
            break
        mr = subprocess.run(_notes_merge_cmd("ours", staging), capture_output=True, text=True)
        invalidate_git_cache()
        if mr.returncode != 0:
            last_err = mr.stderr.strip() or mr.stdout.strip() or last_err
            break
    return False, last_err or f"git push {remote} {ATTEST_NOTES_REF} failed"

def has_active_allowed_signers(signers_text: str) -> bool:
    return any(ln.strip() and not ln.strip().startswith("#") for ln in (signers_text or "").splitlines())

def sign_attest_payload(payload: bytes, sign_key_path: str) -> str:
    """Zero-dep OpenSSH signing via `ssh-keygen -Y sign -n smort-verify`."""
    with tempfile.TemporaryDirectory(prefix="smort-sign-") as td:
        p = Path(td) / "payload.json"
        p.write_bytes(payload)
        env = {**os.environ, "SSH_ASKPASS_REQUIRE": "never"}
        try:
            res = subprocess.run(
                ["ssh-keygen", "-Y", "sign", "-f", sign_key_path, "-n", "smort-verify", str(p)],
                stdin=subprocess.DEVNULL, capture_output=True, text=True, env=env,
            )
        except FileNotFoundError:
            raise ValueError("ssh-keygen not found in PATH (install OpenSSH to sign attestations)")
        if res.returncode != 0:
            raise ValueError(f"ssh-keygen sign failed: {res.stderr.strip() or res.stdout.strip()}")
        return (Path(td) / "payload.json.sig").read_text(encoding="utf-8")

def verify_attest_signature(payload: bytes, sig: str, verifier: str, allowed_signers_text: str) -> tuple[bool, str]:
    """Verify OpenSSH signature against immutable base:verify/allowed_signers (wildcards forbidden)."""
    if not sig or not verifier:
        return False, "missing SSH signature in verifier attestation note"
    if any(ch in verifier for ch in ("\x00", "\n", "\r")):
        return False, "invalid verifier principal containing control characters"
    for raw in allowed_signers_text.splitlines():
        s = raw.strip()
        if not s or s.startswith("#"):
            continue
        principal = s.split()[0]
        if "*" in principal or "?" in principal:
            return False, f"wildcard principal '{principal}' forbidden in verify/allowed_signers (bind explicit verifier IDs)"
    with tempfile.TemporaryDirectory(prefix="smort-vsig-") as td:
        signers_f = Path(td) / "allowed_signers"
        sig_f = Path(td) / "payload.sig"
        signers_f.write_text(allowed_signers_text, encoding="utf-8")
        sig_f.write_text(sig, encoding="utf-8")
        try:
            res = subprocess.run(
                ["ssh-keygen", "-Y", "verify", "-f", str(signers_f), "-I", verifier, "-n", "smort-verify", "-s", str(sig_f)],
                input=payload, capture_output=True,
            )
        except FileNotFoundError:
            return False, "ssh-keygen not found in PATH; cannot verify verify/allowed_signers signature"
        if res.returncode != 0:
            err = res.stderr.decode("utf-8", errors="replace").strip() or res.stdout.decode("utf-8", errors="replace").strip()
            return False, f"SSH signature verification failed for '{verifier}': {err}"
        return True, ""

def write_verify_note(commit_sha: str, note: dict, sign_key: str = "") -> dict:
    """Attach out-of-band verifier attestation JSON to refs/notes/smort-verify on commit_sha."""
    data = dict(note)
    if sign_key:
        data["sig"] = sign_attest_payload(canonical_attest_payload(data), sign_key)
    msg = json.dumps(data, sort_keys=True, indent=2)
    res = subprocess.run(
        ["git", "-c", "user.name=smort", "-c", "user.email=smort@local", "notes", f"--ref={ATTEST_NOTES_REF}", "add", "-f", "-m", msg, commit_sha],
        capture_output=True, text=True,
    )
    invalidate_git_cache()
    if res.returncode != 0:
        raise ValueError(f"git notes add failed: {res.stderr.strip() or res.stdout.strip()}")
    return data

def read_verify_note(commit_sha: str) -> dict | None:
    if not commit_sha:
        return None
    res = subprocess.run(
        ["git", "notes", f"--ref={ATTEST_NOTES_REF}", "show", commit_sha],
        capture_output=True, text=True,
    )
    if res.returncode != 0:
        return None
    try:
        obj = json.loads(res.stdout)
        return obj if isinstance(obj, dict) else None
    except json.JSONDecodeError:
        return None

def tier_rank(tier: str) -> int:
    """Return numeric policy tier rank (T1->1, T2->2, T3->3, else 0)."""
    return {"T1": 1, "T2": 2, "T3": 3}.get(str(tier or "").strip().upper(), 0)

def verify_attestation(
    source_sha: str,
    task_id: str,
    expected_approval: str = "",
    base_ref: str = "",
    claimant: str = "",
    require_note: bool = True,
    fallback_hash: str = "",
    main_ref: str = "",
    enforce_policy: bool = False,
    target_ref: str = "",
) -> tuple[bool, str, dict | None]:
    """Verify out-of-band Git Notes attestation (+ base/main allowed_signers SSH sig, code-tree hash, & optional schema-v2 policy)."""
    live_hash = compute_code_tree_hash(source_sha)
    note = read_verify_note(source_sha)
    if note is None:
        if fallback_hash and live_hash != fallback_hash:
            return False, f"POST-VERIFICATION TAMPERING DETECTED (and missing Git Note on {ATTEST_NOTES_REF} for {source_sha[:12]}): live code-tree hash ({live_hash[:12]}) != verified_code_hash ({fallback_hash[:12]})", None
        if require_note:
            return False, f"MISSING OUT-OF-BAND ATTESTATION: no Git Note on {ATTEST_NOTES_REF} for {source_sha[:12]} (run smort-verify --execute [--push] or pass --allow-unverified)", None
        return True, "", None
    if note.get("task") != task_id:
        return False, f"ATTESTATION MISMATCH: note task '{note.get('task')}' != '{task_id}'", note
    note_sha = str(note.get("source_sha") or "").strip()
    if not note_sha or note_sha != source_sha:
        return False, f"ATTESTATION MISMATCH: note source_sha '{note_sha[:12] or '<missing>'}' != '{source_sha[:12]}'", note
    note_hash = str(note.get("verified_code_hash") or "")
    if not note_hash or live_hash != note_hash:
        return False, f"POST-VERIFICATION TAMPERING DETECTED: live code-tree hash ({live_hash[:12]}) != attested note hash ({note_hash[:12]})", note
    note_appr = str(note.get("approval") or "").strip().upper()
    if expected_approval and note_appr != expected_approval.upper():
        return False, f"ATTESTATION POLICY MISMATCH: note approval '{note_appr or '<missing>'}' != '{expected_approval}'", note
    verifier = str(note.get("verifier") or "").strip()
    if not verifier:
        return False, "ATTESTATION INVALID: missing verifier ID in attestation note", note
    mode = str(note.get("mode") or "different-model").strip()
    claimants = [c.strip().lower() for c in str(claimant or "").split(",") if c.strip() and c.strip().lower() != "none"]
    if claimants and verifier.lower() in claimants and mode != "fresh-session-same-model":
        return False, f"SELF-VERIFICATION BLOCKED: verifier '{verifier}' matches claimant '{claimant}' without fresh-session mode", note

    sig_verified = False
    checked_signer_blobs: set[str] = set()
    sig_str = str(note.get("sig") or "")
    payload_bytes: bytes | None = None
    for ref_label, sref in (("base", base_ref), ("main", main_ref)):
        if not sref:
            continue
        if not ref_exists(sref):
            return False, f"ATTESTATION SIGNATURE CHECK UNVERIFIABLE: {ref_label} ref '{sref}' not found", note
        signers_txt = git_show_text(sref, "verify/allowed_signers")
        if has_active_allowed_signers(signers_txt):
            if signers_txt not in checked_signer_blobs:
                checked_signer_blobs.add(signers_txt)
                if payload_bytes is None:
                    payload_bytes = canonical_attest_payload(note)
                ok_sig, sig_err = verify_attest_signature(payload_bytes, sig_str, verifier, signers_txt)
                if not ok_sig:
                    return False, f"ATTESTATION SIGNATURE INVALID ({ref_label}={sref}): {sig_err}", note
            sig_verified = True

    if enforce_policy:
        note_status = str(note.get("status") or "").strip().lower()
        if note_status not in ("verified", "awaiting-slot"):
            return False, f"ATTESTATION STATUS INVALID: note status '{note_status or '<missing>'}' must be 'verified' or 'awaiting-slot'", note
        pol_ref = target_ref or base_ref
        if not pol_ref or not ref_exists(pol_ref):
            return False, f"ATTESTATION POLICY CHECK UNVERIFIABLE: target/base ref '{pol_ref or '<missing>'}' not found", note
        _, t_fm, t_txt = read_task_on_ref(pol_ref, task_id)
        if not t_fm:
            _, t_fm, t_txt = read_task_on_ref(source_sha, task_id)
        target_policy = resolve_gate_policy(t_fm, base_ref=pol_ref, head_ref=source_sha, task_text=t_txt)
        if target_policy.get("review_rules_error"):
            return False, f"ATTESTATION POLICY ERROR: {target_policy['review_rules_error']}", note
        note_tier = str(note.get("policy_tier") or "T1").strip().upper()
        if tier_rank(note_tier) < tier_rank(target_policy["tier"]):
            return False, f"ATTESTATION POLICY TIER INSUFFICIENT: note tier '{note_tier}' < required '{target_policy['tier']}' (target={target_policy['maturity_target']})", note
        if target_policy["tier"] == "T3":
            if not sig_str or not sig_verified:
                return False, "ATTESTATION T3 SIGNATURE REQUIRED: hardened (T3) requires a valid OpenSSH signature verified against verify/allowed_signers", note
        cov_raw = note.get("coverage_rate")
        if cov_raw is None:
            if tier_rank(target_policy["tier"]) >= 2:
                return False, f"ATTESTATION COVERAGE MISSING: {target_policy['tier']} requires coverage_rate >= 1.0", note
        else:
            if isinstance(cov_raw, bool):
                return False, f"ATTESTATION COVERAGE INVALID: boolean coverage_rate {cov_raw!r}", note
            try:
                cov_f = float(cov_raw)
            except (TypeError, ValueError):
                return False, f"ATTESTATION COVERAGE INVALID: non-numeric coverage_rate {cov_raw!r}", note
            if not math.isfinite(cov_f) or cov_f < 1.0:
                return False, f"ATTESTATION COVERAGE INCOMPLETE: coverage_rate {cov_f:.2f} < 1.0", note
        if target_policy["requires_ac_pass"]:
            auto_ids = [c["id"] for c in parse_acceptance_checks(t_txt) if c["type"] == "auto"]
            ac_res = note.get("ac_results")
            if not isinstance(ac_res, list):
                return False, "ATTESTATION AC RESULTS MISSING: target policy requires passing auto acceptance checks", note
            ac_map = {str(r.get("id") or ""): (r.get("passed") is True) for r in ac_res if isinstance(r, dict)}
            missing_or_failed = [aid for aid in auto_ids if not ac_map.get(aid, False)]
            failed_any = [str(r.get("id") or "?") for r in ac_res if isinstance(r, dict) and r.get("passed") is not True]
            if missing_or_failed or failed_any:
                bad_ac = sorted(set(missing_or_failed + failed_any))
                return False, f"ATTESTATION AC CHECK FAILED: missing/failed auto AC(s): {', '.join(bad_ac)}", note
        if target_policy["requires_red_green"]:
            rg = note.get("red_green")
            if not isinstance(rg, dict):
                return False, f"ATTESTATION RED->GREEN MISSING: {target_policy['tier']} requires verified red->green proof", note
            verified_cmd = rg.get("verified_cmd") is True
            allow_no_red = rg.get("allow_no_red") is True
            if not verified_cmd and not allow_no_red:
                return False, f"ATTESTATION RED->GREEN INCOMPLETE: {target_policy['tier']} requires verified_cmd or authorized allow_no_red", note
            if target_policy["tier"] == "T3" and allow_no_red and not verified_cmd:
                no_red_dec = str(rg.get("decision") or rg.get("no_red_decision") or note.get("no_red_decision") or "").strip().upper()
                if not no_red_dec or decision_status(no_red_dec, ref=pol_ref) != "accepted":
                    return False, "ATTESTATION T3 RED->GREEN VIOLATION: allow_no_red at T3 requires an accepted D-nnn ADR on base", note
        if target_policy["requires_review_rules"]:
            checked_raw = note.get("review_rules_checked")
            if not isinstance(checked_raw, list):
                return False, "ATTESTATION REVIEW RULES MISSING: target policy requires review_rules_checked acknowledgement", note
            ack_globs: set[str] = set()
            ack_rules: set[str] = set()
            for entry in checked_raw:
                if isinstance(entry, dict) and entry.get("checked") is True:
                    g = str(entry.get("glob") or "").strip()
                    r = str(entry.get("rule") or "").strip()
                    if g:
                        ack_globs.add(g)
                    if r:
                        ack_rules.add(r)
            unacked = [
                mr.get("rule") or mr.get("glob") or "?"
                for mr in target_policy["matched_review_rules"]
                if (mr.get("glob") not in ack_globs) and (mr.get("rule") not in ack_rules)
            ]
            if unacked:
                return False, f"ATTESTATION REVIEW RULES UNACKNOWLEDGED: {', '.join(unacked)}", note
    return True, "", note

def _tree_symlink_map(ref: str, staged: bool = False) -> dict[str, str]:
    """Return {posix_path: target} for all mode-120000 symlinks in the tree/index."""
    if staged:
        res = subprocess.run(["git", "-c", "core.quotepath=false", "ls-files", "-s", "-z"], capture_output=True)
    else:
        res = subprocess.run(["git", "-c", "core.quotepath=false", "ls-tree", "-r", "-z", "--full-tree", ref], capture_output=True)
    if res.returncode != 0:
        return {}
    links: list[str] = []
    for raw in res.stdout.split(b"\0"):
        if b"\t" not in raw:
            continue
        meta_b, path_b = raw.split(b"\t", 1)
        if meta_b.startswith(b"120000 "):
            links.append(path_b.decode("utf-8", errors="replace"))
    if not links:
        return {}
    specs = [f":{p}" if staged else f"{ref}:{p}" for p in links]
    blobs = batch_git_cat_files(specs)
    return {p: blobs.get(sp, "").strip() for p, sp in zip(links, specs)}

def _resolve_symlink_chain(fpath: str, target: str, all_links: dict[str, str], max_hops: int = 16) -> tuple[str, str]:
    """Iteratively resolve relative symlink components against tree symlinks (case-insensitive); returns (norm_path, error)."""
    if not target:
        return "", "empty symlink target forbidden"
    if target.startswith(("/", "~", "\\")) or re.match(r"^[A-Za-z]:", target):
        return "", "absolute symlink forbidden"
    links_low = {k.lower(): v for k, v in all_links.items()}
    pending = [seg for seg in target.replace("\\", "/").split("/") if seg]
    cur: list[str] = [seg for seg in posixpath.dirname(fpath).split("/") if seg and seg != "."]
    hops = 0
    while pending:
        seg = pending.pop(0)
        if seg == ".":
            continue
        if seg == "..":
            if not cur:
                return "", "symlink escapes repository root or targets .git"
            cur.pop()
            continue
        if seg.lower() == ".git":
            return "", "symlink escapes repository root or targets .git"
        cur.append(seg)
        cand = "/".join(cur)
        cand_low = cand.lower()
        if cand_low in links_low:
            hops += 1
            if hops > max_hops:
                return "", "symlink chain loop or depth exceeded"
            nxt = links_low[cand_low]
            if not nxt or nxt.startswith(("/", "~", "\\")) or re.match(r"^[A-Za-z]:", nxt):
                return "", "chained symlink targets absolute or empty path"
            cur.pop()
            pending = [s for s in nxt.replace("\\", "/").split("/") if s] + pending
    if not cur:
        return "", "symlink escapes repository root or targets .git"
    return "/".join(cur), ""

def check_symlinks_and_gitlinks(
    base: str,
    head: str = "HEAD",
    dnt: list[str] | None = None,
    touch_set: list[str] | None = None,
    sens: list[str] | None = None,
    approval: str = "",
    staged: bool = False,
) -> list[str]:
    """Block mode 160000 gitlinks/submodules and mode 120000 symlink escapes (incl. multi-hop chains & case-insensitive .git)."""
    cmd = ["git", *GIT_SAFE_DIFF_FLAGS, "diff", "--no-renames", "--raw", "-z"]
    cmd.append("--cached" if staged else f"{base}...{head}")
    res = subprocess.run(cmd, capture_output=True)
    if res.returncode != 0:
        return [f"unable to inspect tree modes: {res.stderr.decode('utf-8', errors='replace').strip()}"]
    parts = res.stdout.split(b"\0")
    hits: list[str] = []
    all_links: dict[str, str] | None = None
    i = 0
    while i + 1 < len(parts):
        hdr = parts[i].decode("utf-8", errors="replace").lstrip(":")
        fpath = parts[i + 1].decode("utf-8", errors="replace")
        i += 2
        cols = hdr.split()
        if len(cols) < 5 or cols[4].startswith("D"):
            continue
        new_mode = cols[1]
        if new_mode == "160000":
            hits.append(f"{fpath} (gitlink/submodule mode 160000 forbidden)")
            continue
        if new_mode != "120000":
            continue
        if all_links is None:
            all_links = _tree_symlink_map(head, staged=staged)
        target = all_links.get(fpath, "")
        if not target:
            if staged:
                target = subprocess.run(["git", "show", f":{fpath}"], capture_output=True, text=True, errors="replace").stdout.strip()
            else:
                target = git_show_text(head, fpath).strip()
        norm, err = _resolve_symlink_chain(fpath, target, all_links)
        if err:
            hits.append(f"{fpath} -> {target} ({err})")
            continue
        if is_immutable_or_ancestor(norm):
            hits.append(f"{fpath} -> {norm} (symlink targets immutable verification/control-plane file or ancestor directory)")
        if is_env_file(norm):
            hits.append(f"{fpath} -> {norm} (symlink targets .env file)")
        if dnt and any(matches_glob(norm.lower(), pat.lower()) for pat in dnt):
            hits.append(f"{fpath} -> {norm} (symlink targets DO_NOT_TOUCH)")
        if touch_set is not None and not any(matches_glob(norm, pat) for pat in touch_set):
            hits.append(f"{fpath} -> {norm} (symlink targets outside touch_set)")
        if approval == "A0" and sens and hits_sensitive_path(norm, sens):
            hits.append(f"{fpath} -> {norm} (symlink targets A1 sensitive path)")
    return hits

def current_branch() -> str:
    cwd = os.getcwd()
    cached = _git_memo_get("current_branch", (), cwd=cwd)
    if cached is not _GIT_MEMO_MISS:
        return str(cached)
    sig_before = _git_state_sig(cwd) if _git_cache_enabled() else _GIT_MEMO_MISS
    sr = subprocess.run(["git", "symbolic-ref", "--quiet", "--short", "HEAD"], capture_output=True, text=True)
    if sr.returncode == 0 and sr.stdout.strip():
        val = sr.stdout.strip()
    else:
        res = subprocess.run(["git", "rev-parse", "--abbrev-ref", "HEAD"], capture_output=True, text=True)
        val = res.stdout.strip() if res.returncode == 0 else ""
    _git_memo_set("current_branch", (), val, cwd=cwd, expected_sig=sig_before)
    return val

def read_program_setting(label_pat: str, ref: str = "", text: str | None = None) -> str:
    if text is None:
        if ref and ref_exists(ref):
            text = git_show_text(ref, "PROGRAM.md")
            if not text:
                return ""
        else:
            p = Path("PROGRAM.md")
            if not p.is_file():
                return ""
            text = p.read_text(encoding="utf-8", errors="replace")
    fence_ch, fence_len = "", 0
    for line in text.splitlines():
        fence_ch, fence_len, toggled = step_fence(line, fence_ch, fence_len)
        if fence_ch or toggled:
            continue
        if line.strip().startswith("|"):
            cols = split_md_row(line)
            if len(cols) >= 2 and re.search(label_pat, cols[0], re.I):
                val = re.sub(r"[`*_]", "", cols[1]).strip()
                if "{{" not in val:
                    return val
    return ""

def check_program_pause(ref: str = "") -> tuple[str, str]:
    """Fail-closed additive check of Lifecycle mode & Release freeze across base ref and local PROGRAM.md."""
    texts: list[str] = []
    if ref:
        bt = git_show_text(ref, "PROGRAM.md")
        if bt:
            texts.append(bt)
    p = Path("PROGRAM.md")
    if p.is_file():
        texts.append(p.read_text(encoding="utf-8", errors="replace"))
    if not texts:
        return "", ""
    lcs = [read_program_setting(r"Lifecycle mode", text=t).lower() for t in texts]
    frzs = [read_program_setting(r"Release freeze", text=t).lower() for t in texts]
    lc = next((v for v in lcs if v.startswith(("maintenance", "completed"))), lcs[0])
    frz = next((v for v in frzs if v.startswith("on")), frzs[0])
    return lc, frz

def _parse_dnt_from_text(text: str) -> list[str]:
    m = re.search(r"Do not touch these PRs, branches, or paths in any way:\s*`([^`]+)`", text)
    if not m:
        return []
    raw = m.group(1).strip()
    if not raw or raw.lower() == "none" or "{{" in raw:
        return []
    return [x.strip() for x in raw.split(",") if x.strip()]

def load_do_not_touch(cli_val: str = "", base_ref: str = "") -> list[str]:
    """Strictly union Owner Hard Rules (base:AGENTS.md + AGENTS.md §1.0 DO_NOT_TOUCH) with CLI/env."""
    vals: list[str] = []
    for src in (cli_val, os.environ.get("DO_NOT_TOUCH", "")):
        if src:
            vals.extend(x.strip() for x in src.split(",") if x.strip() and x.strip().lower() != "none" and "{{" not in x)
    if base_ref:
        vals.extend(_parse_dnt_from_text(git_show_text(base_ref, "AGENTS.md")))
    ag = Path("AGENTS.md")
    if ag.is_file():
        vals.extend(_parse_dnt_from_text(ag.read_text(encoding="utf-8", errors="replace")))
    return sorted(set(vals))

def _parse_a1_sens_from_text(text: str) -> list[str]:
    pat = r"\|\s*`?A1`?\s+sensitive\s+path(?:\s+patterns?|s)\s*\|\s*([^|]+)\|"
    m = re.search(pat, text, re.I)
    if not m or "{{" in m.group(1):
        return []
    raw = re.sub(r"`|\([^)]*\)", "", m.group(1)).strip()
    return [x.strip() for x in raw.split(",") if x.strip() and x.strip().lower() != "none"]

def load_a1_sensitive_paths(cli_val: str = "", base_ref: str = "") -> list[str]:
    """Seed A1 sensitive paths from base ref (or defaults); local files, CLI, and env are strictly additive."""
    base_vals: list[str] = []
    if base_ref:
        for fn in ("AGENTS.md", "PROGRAM.md"):
            base_vals.extend(_parse_a1_sens_from_text(git_show_text(base_ref, fn)))
    local_vals: list[str] = []
    for doc in (Path("AGENTS.md"), Path("PROGRAM.md")):
        if doc.is_file():
            local_vals.extend(_parse_a1_sens_from_text(doc.read_text(encoding="utf-8", errors="replace")))
    if base_ref:
        vals = list(base_vals) if base_vals else list(A1_SENSITIVE_DEFAULT)
        vals.extend(local_vals)
    else:
        vals = list(local_vals) if local_vals else list(A1_SENSITIVE_DEFAULT)
    for src in (cli_val, os.environ.get("A1_SENSITIVE_PATHS", "")):
        if src and "{{" not in src:
            vals.extend(x.strip() for x in src.split(",") if x.strip() and x.strip().lower() != "none")
    return sorted(set(vals))

def hits_sensitive_path(path: str, tokens: list[str] | tuple[str, ...]) -> str:
    low = path.lower()
    norm = re.sub(r"([A-Z]+)([A-Z][a-z])", r"\1_\2", path)
    norm = re.sub(r"([a-z0-9])([A-Z])", r"\1_\2", norm).lower()
    for tok in tokens:
        t = tok.strip().lower()
        if not t:
            continue
        if any(c in t for c in "*?/"):
            if matches_glob(low, t):
                return tok
        elif re.search(rf"(^|[/._-]){re.escape(t)}(?:s|es|z|n|enticat\w*|oriz\w*|structure|\d+)?($|[/._-])", norm):
            return tok
    return ""

def code_diff_lines(base: str, ref: str) -> int:
    res = subprocess.run(
        ["git", *GIT_SAFE_DIFF_FLAGS, "diff", "--numstat", f"{base}...{ref}", "--", ".",
         ":(exclude)*.md", ":(exclude)tasks/**", ":(exclude)changes/**", ":(exclude)handoffs/**",
         ":(exclude)verify/**", ":(exclude)bindings/**", *LOCKFILE_EXCLUDES],
        capture_output=True, text=True,
    )
    if res.returncode != 0:
        raise ValueError(res.stderr.strip() or f"git diff failed for {base}...{ref}")
    total = 0
    for line in res.stdout.splitlines():
        parts = line.split("\t")
        if len(parts) >= 2 and parts[0].isdigit() and parts[1].isdigit():
            total += int(parts[0]) + int(parts[1])
    return total

def inspect_live_task_branches(
    base: str,
    with_diff_files: bool = True,
    with_diff_lines: bool = False,
    include_merged: bool = False,
    local_only: bool = False,
) -> list[dict]:
    """Inspect active smort/T-* branches (origin/ or local fallback if offline) in parallel using --no-merged and cat-file --batch."""
    ref_glob = "refs/heads/smort/T-*" if (local_only or not has_origin()) else "refs/remotes/origin/smort/T-*"
    cmd = ["git", "for-each-ref", "--format=%(refname:short)\t%(committerdate:unix)\t%(objectname)"]
    filter_unmerged = bool(base and not include_merged and ref_exists(base))
    if filter_unmerged:
        cmd.append(f"--no-merged={base}")
    cmd.append(ref_glob)
    res = subprocess.run(cmd, capture_output=True, text=True)
    if res.returncode != 0:
        return []
    now = time.time()
    raw_refs = []
    for line in res.stdout.splitlines():
        parts = line.split("\t")
        if len(parts) < 3:
            continue
        ref, ts_s, sha = parts[0], parts[1], parts[2]
        tid = ref.split("/")[-1]
        age_h = (now - int(ts_s)) / 3600.0
        raw_refs.append((ref, tid, age_h, sha))
    if not raw_refs:
        return []

    def probe_branch(item: tuple[str, str, float, str]) -> dict:
        ref, tid, age_h, sha = item
        merged_into_base = False
        if not filter_unmerged and base:
            merged_into_base = subprocess.run(["git", "merge-base", "--is-ancestor", ref, base], capture_output=True).returncode == 0
        ls = subprocess.run(["git", "-c", "core.quotepath=false", "ls-tree", "--name-only", ref, "tasks/"], capture_output=True, text=True)
        tfiles = [p.strip() for p in ls.stdout.splitlines() if task_file_matches(p.strip(), tid)]
        spec = f"{ref}:{tfiles[0]}" if tfiles else ""
        changed: list[str] = []
        if with_diff_files:
            diff = subprocess.run(["git", "-c", "core.quotepath=false", "diff", "--no-renames", "--name-only", "-z", f"{base}...{ref}"], capture_output=True)
            changed = [f.decode("utf-8", errors="replace") for f in diff.stdout.split(b"\0") if f and not f.decode("utf-8", errors="replace").startswith(META_PREFIXES)]
        diff_lines = code_diff_lines(base, ref) if with_diff_lines else 0
        return {"ref": ref, "tid": tid, "sha": sha, "age_h": age_h, "spec": spec, "changed": changed, "code_lines": diff_lines, "merged_into_base": merged_into_base}

    workers = max(1, min(8, os.cpu_count() or 4, len(raw_refs)))
    if workers > 1 and len(raw_refs) > 1:
        from concurrent.futures import ThreadPoolExecutor
        with ThreadPoolExecutor(max_workers=workers) as ex:
            metas = list(ex.map(probe_branch, raw_refs))
    else:
        metas = [probe_branch(x) for x in raw_refs]

    specs = [m["spec"] for m in metas if m["spec"]]
    blobs = batch_git_cat_files(specs)
    for m in metas:
        m["blob"] = blobs.get(m["spec"], "")
    return metas

def _known_branch_refs() -> set[str]:
    """Single git for-each-ref call replacing 4-8 sequential rev-parse probes."""
    cwd = os.getcwd()
    cached = _git_memo_get("_known_branch_refs", (), cwd=cwd)
    if cached is not _GIT_MEMO_MISS:
        return set(cached)
    sig_before = _git_state_sig(cwd) if _git_cache_enabled() else _GIT_MEMO_MISS
    res = subprocess.run(
        ["git", "for-each-ref", "--format=%(refname:short)", "refs/heads", "refs/remotes/origin"],
        capture_output=True, text=True,
    )
    val = {ln.strip() for ln in res.stdout.splitlines() if ln.strip()} if res.returncode == 0 else set()
    _git_memo_set("_known_branch_refs", (), val, cwd=cwd, expected_sig=sig_before)
    return set(val)

def detect_a0_flow(ref: str = "", known_refs: set[str] | None = None) -> str:
    val = read_program_setting(r"A0.*flow", ref=ref)
    m = re.match(r"^\s*`?(auto-merge-main|stage-smort-dev)\b", val, re.I)
    if m:
        return m.group(1).lower()
    low = val.lower()
    if "auto-merge-main" in low and "stage-smort-dev" not in low:
        return "auto-merge-main"
    if "stage-smort-dev" in low and "auto-merge-main" not in low:
        return "stage-smort-dev"
    refs = known_refs if known_refs is not None else _known_branch_refs()
    if "origin/smort/dev" in refs or "smort/dev" in refs:
        return "stage-smort-dev"
    return "auto-merge-main"

def resolve_main_ref(known_refs: set[str] | None = None) -> str:
    refs = known_refs if known_refs is not None else _known_branch_refs()
    for cand in ("origin/main", "main", "origin/master", "master"):
        if cand in refs:
            return cand
    return ""

def resolve_base_ref(
    requested: str = "",
    prefer_main: bool = False,
    for_new_task: bool = False,
    allow_head_fallback: bool = False,
    known_refs: set[str] | None = None,
    cur_branch: str = "",
) -> str:
    req = (requested or "").strip()
    if req and req.lower() != "auto":
        if ref_exists(req):
            return req
        raise ValueError(f"invalid or missing git base ref '{req}'")
    refs = known_refs if known_refs is not None else _known_branch_refs()
    cur = cur_branch if cur_branch else current_branch()
    cands: list[str] = []
    if not prefer_main and detect_a0_flow(known_refs=refs) == "stage-smort-dev" and (for_new_task or cur != "smort/dev"):
        cands.extend(["origin/smort/dev", "smort/dev"])
    cands.extend(["origin/main", "main", "origin/master", "master"])
    for cand in cands:
        if cand in refs:
            return cand
    if allow_head_fallback:
        for cand in ("HEAD~1", "HEAD"):
            if ref_exists(cand):
                return cand
    raise ValueError("unable to resolve integration base ref (shallow clone missing main/master/smort/dev? Pass --base <ref>)")

def _strip_yaml_comment(raw: str) -> str:
    """Strip trailing '# comment' only outside quoted strings (respecting apostrophes and '\\\\\"') and preserving '#123'."""
    in_q = ""
    i, n = 0, len(raw)
    while i < n:
        ch = raw[i]
        if in_q == '"':
            if ch == "\\" and i + 1 < n:
                i += 2
                continue
            if ch == '"':
                in_q = ""
        elif in_q == "'":
            if ch == "'" and i + 1 < n and raw[i + 1] == "'":
                i += 2
                continue
            if ch == "'":
                in_q = ""
        elif ch in ("'", '"') and (i == 0 or raw[i - 1] in (" ", "\t", ":", "[", ",")):
            in_q = ch
        elif ch == "#" and (i == 0 or raw[i - 1].isspace()):
            if i > 0 and re.match(r"^#\d+\b", raw[i:]):
                i += 1
                continue
            return raw[:i].rstrip()
        i += 1
    return raw.rstrip()

def _split_yaml_inline_list(inner: str) -> list[str]:
    """Split a YAML inline list [...] respecting single/double quotes and ignoring empty quoted items."""
    items, cur, in_q, i, n = [], [], "", 0, len(inner)
    while i < n:
        ch = inner[i]
        if in_q == '"':
            if ch == "\\" and i + 1 < n:
                cur.append(inner[i + 1])
                i += 2
                continue
            if ch == '"':
                in_q = ""
            else:
                cur.append(ch)
        elif in_q == "'":
            if ch == "'" and i + 1 < n and inner[i + 1] == "'":
                cur.append("'")
                i += 2
                continue
            if ch == "'":
                in_q = ""
            else:
                cur.append(ch)
        elif ch in ("'", '"') and not "".join(cur).strip():
            in_q = ch
        elif ch == ",":
            tok = "".join(cur).strip()
            if tok:
                items.append(tok)
            cur = []
        else:
            cur.append(ch)
        i += 1
    tok = "".join(cur).strip()
    if tok:
        items.append(tok)
    return items

def parse_fm(text: str, label: str = "<input>", require: bool = False) -> dict:
    m = re.match(r"^---[ \t]*\r?\n(.*?)\r?\n---[ \t]*(?:\r?\n|$)", text, re.S)
    if not m:
        if require:
            raise ValueError(f"missing YAML frontmatter in {label}")
        return {}
    data: dict = {}
    key: str | None = None
    flow_key: str | None = None
    flow_buf: list[str] = []
    for raw in re.split(r"\r\n|\n|\r", m.group(1)):
        line = _strip_yaml_comment(raw)
        if not line:
            continue
        if flow_key is not None:
            flow_buf.append(line)
            joined = " ".join(flow_buf).strip()
            if joined.endswith("]"):
                data[flow_key] = _split_yaml_inline_list(joined[1:-1])
                flow_key = None
                flow_buf = []
            continue
        if re.match(r"^[A-Za-z_][A-Za-z0-9_]*\s*:", line):
            k, v = line.split(":", 1)
            k, v = k.strip(), v.strip()
            if require and k in data:
                raise ValueError(f"duplicate YAML frontmatter key '{k}' in {label}")
            if v.startswith("[") and v.endswith("]"):
                data[k] = _split_yaml_inline_list(v[1:-1])
                key = None
            elif v.startswith("["):
                flow_key = k
                flow_buf = [v]
                data[k] = []
                key = None
            elif v == "":
                data[k] = []
                key = k
            else:
                data[k] = v.strip("\"'")
                key = None
        elif key and re.match(r"^\s*-\s+", line):
            val = re.sub(r"^\s*-\s+", "", line).strip().strip("\"'")
            if val:
                data[key].append(val)
    if flow_key is not None and require:
        raise ValueError(f"unclosed flow list for key '{flow_key}' in {label}")
    return data

def split_md_row(line: str) -> list[str]:
    """Split a Markdown table row on unescaped '|' outside backtick code spans."""
    s = line.strip()
    if s.startswith("|"):
        s = s[1:]
    if s.endswith("|") and not s.endswith(r"\|"):
        s = s[:-1]
    cells, cur, in_code, i = [], [], False, 0
    while i < len(s):
        ch = s[i]
        if ch == "\\" and not in_code and i + 1 < len(s) and s[i + 1] == "|":
            cur.append("|")
            i += 2
            continue
        if ch == "`":
            in_code = not in_code
            cur.append(ch)
        elif ch == "|" and not in_code:
            cells.append("".join(cur).strip())
            cur = []
        else:
            cur.append(ch)
        i += 1
    cells.append("".join(cur).strip())
    return cells

def parse_pm_table(text: str, start: str, end: str, optional: bool = True) -> list[dict]:
    m = re.search(rf"{re.escape(start)}\s*(.*?)\s*{re.escape(end)}", text, re.S)
    if not m:
        if optional:
            return []
        raise ValueError(f"missing markers {start} / {end} in PROJECT-MAP.md")
    lines = [l.strip() for l in m.group(1).splitlines() if l.strip().startswith("|")]
    if len(lines) < 2:
        return []
    headers = split_md_row(lines[0])
    rows = []
    for l in lines[2:]:
        cells = [c.strip("`") for c in split_md_row(l)]
        if len(cells) == len(headers) and not cells[0].startswith("{{"):
            rows.append(dict(zip(headers, cells)))
    return rows

def load_constituent_leaves(pm_path: Path = Path("PROJECT-MAP.md"), ref: str = "") -> tuple[dict, list[dict], list[dict], dict[str, int]]:
    text = git_show_text(ref, pm_path.as_posix()) if ref else ""
    if not text:
        if not pm_path.is_file():
            return {}, [], [], {}
        text = pm_path.read_text(encoding="utf-8", errors="replace")
    feats = parse_pm_table(text, "<!-- PROJECT-MAP:FEATURES:START -->", "<!-- PROJECT-MAP:FEATURES:END -->")
    consts = {r["ID"]: r for r in parse_pm_table(text, "<!-- PROJECT-MAP:CONSTITUENTS:START -->", "<!-- PROJECT-MAP:CONSTITUENTS:END -->") if r.get("ID")}
    edges = parse_pm_table(text, "<!-- PROJECT-MAP:EDGES:START -->", "<!-- PROJECT-MAP:EDGES:END -->")
    order_rows = parse_pm_table(text, "<!-- PROJECT-MAP:ORDER:START -->", "<!-- PROJECT-MAP:ORDER:END -->")
    build_order = {}
    for r in order_rows:
        cid = r.get("Constituent", "")
        if cid and str(r.get("Order", "")).isdigit():
            build_order[cid] = int(r["Order"])
    has_ch = {cid: any(o.startswith(cid + ".") for o in consts) for cid in consts}
    leaves = {cid: c for cid, c in consts.items() if not has_ch[cid] and c.get("Level", "").lower() not in ("system", "subsystem")} or consts
    return leaves, edges, feats, build_order

def file_to_leaf(path: str, leaves: dict) -> str:
    best, best_len = "", -1
    for cid, c in leaves.items():
        for sp in [x.strip().strip("`").removeprefix("./").lstrip("/").rstrip("/") for x in c.get("Source path", "").split(",") if x.strip()]:
            if (path == sp or path.startswith(sp + "/")) and len(sp) > best_len:
                best, best_len = cid, len(sp)
    return best

def resolve_code_index_path(cache_arg: str = "verify/code-index.json", worktree_mode: str = "") -> Path:
    if not worktree_mode:
        return Path(cache_arg)
    if worktree_mode == "shared":
        dirs = _find_git_dirs(os.getcwd())
        if dirs is not None:
            common = Path(dirs[1]).resolve()
            if common.name == ".git":
                return common.parent / cache_arg
            return Path(cache_arg)
        res = subprocess.run(["git", "rev-parse", "--git-common-dir"], capture_output=True, text=True)
        if res.returncode == 0 and res.stdout.strip():
            common = Path(res.stdout.strip()).resolve()
            if common.name == ".git":
                return common.parent / cache_arg
        return Path(cache_arg)
    if worktree_mode == "isolated":
        slug = re.sub(r"[^A-Za-z0-9._-]+", "-", Path.cwd().resolve().name).strip("-") or "wt"
        p = Path(cache_arg)
        return p.with_name(f"{p.stem}-{slug}{p.suffix}")
    return Path(cache_arg)

def resolve_code_index_db_path(cache_arg: str = "verify/code-index.json", worktree_mode: str = "") -> Path:
    """Resolve companion SQLite WAL+FTS5 DB path inside already-gitignored verify/logs/."""
    p = resolve_code_index_path(cache_arg, worktree_mode)
    if p.parent.name == "verify":
        return p.parent / "logs" / (p.stem + ".db")
    return p.with_suffix(".db")

def find_existing_code_index_path(cache_arg: str = "verify/code-index.json") -> Path | None:
    """Locate verify/code-index.json or an isolated worktree code-index-<slug>.json cache."""
    for mode in ("", "isolated", "shared"):
        cand = resolve_code_index_path(cache_arg, mode)
        if cand.is_file():
            return cand
    return None

def _norm_glob_str(raw: str) -> str:
    p = norm_rel_path(raw)
    if not p:
        return ""
    trail = p.endswith("/")
    np = posixpath.normpath(p)
    if np == ".":
        return "."
    return np + "/" if trail and not np.endswith("/") else np

def _glob_nfa_match(norm_path: str, p: str) -> bool:
    """Guaranteed O(len(path) * len(pattern)) Thompson NFA glob matcher (zero regex backtracking)."""
    toks: list[tuple[str, str]] = []
    i, n = 0, len(p)
    while i < n:
        if p.startswith("**/", i):
            toks.append(("**/", ""))
            i += 3
        elif p.startswith("**", i):
            toks.append(("**", ""))
            i += 2
        elif p[i] == "*":
            toks.append(("*", ""))
            i += 1
        elif p[i] == "?":
            toks.append(("?", ""))
            i += 1
        else:
            toks.append(("lit", p[i]))
            i += 1
    m = len(toks)
    def _eps_close(raw_states: set[tuple[int, bool]]) -> set[tuple[int, bool]]:
        closed = set(raw_states)
        stack = list(raw_states)
        while stack:
            idx, scanning = stack.pop()
            if scanning or idx >= m:
                continue
            if toks[idx][0] in ("*", "**", "**/"):
                nxt = (idx + 1, False)
                if nxt not in closed:
                    closed.add(nxt)
                    stack.append(nxt)
        return closed
    states = _eps_close({(0, False)})
    for ch in norm_path:
        if not states:
            return False
        nxt_states: set[tuple[int, bool]] = set()
        for idx, scanning in states:
            if idx >= m:
                continue
            kind, val = toks[idx]
            if scanning:
                nxt_states.add((idx, True))
                if ch == "/":
                    nxt_states.add((idx + 1, False))
            elif kind == "**/":
                nxt_states.add((idx, True))
                if ch == "/":
                    nxt_states.add((idx + 1, False))
            elif kind == "**":
                nxt_states.add((idx, False))
            elif kind == "*":
                if ch != "/":
                    nxt_states.add((idx, False))
            elif kind == "?":
                if ch != "/":
                    nxt_states.add((idx + 1, False))
            elif ch == val:
                nxt_states.add((idx + 1, False))
        states = _eps_close(nxt_states)
    return (m, False) in states

def matches_glob(path: str, pattern: str) -> bool:
    """Path-aware ReDoS-safe glob matcher where '*' NEVER crosses '/' and '**' matches across directories."""
    p = _norm_glob_str(pattern)
    if not p:
        return False
    norm_path = _norm_glob_str(path).rstrip("/")
    if not norm_path:
        return False
    if p == ".":
        return True
    if p.endswith("/"):
        if not any(c in p for c in "*?"):
            return norm_path == p.rstrip("/") or norm_path.startswith(p)
        p = p + "**"
    if any(c in p for c in "*?"):
        p = re.sub(r"\*{2,}", "**", p)
        p = re.sub(r"(?:\*\*/)+", "**/", p)
        return _glob_nfa_match(norm_path, p)
    return norm_path == p or norm_path.startswith(p + "/")

def glob_prefix(pat: str) -> str:
    """Return longest concrete directory/file prefix before any wildcard character."""
    p = _norm_glob_str(pat)
    if not p or p == ".":
        return ""
    idx = min([i for i in (p.find("*"), p.find("?"), p.find("["), p.find("{")) if i != -1], default=len(p))
    pref = p[:idx]
    if idx < len(p) and "/" in pref and not pref.endswith("/"):
        pref = pref.rsplit("/", 1)[0] + "/"
    elif idx < len(p) and "/" not in pref:
        return ""
    return pref.rstrip("/")

def patterns_overlap(p1: str, p2: str) -> bool:
    """Conservative sound check whether two file/glob patterns can match a common path."""
    a = _norm_glob_str(p1)
    b = _norm_glob_str(p2)
    if not a or not b:
        return False
    if a == "." or b == ".":
        return True
    if a == b or matches_glob(a, b) or matches_glob(b, a):
        return True
    pa, pb = glob_prefix(a), glob_prefix(b)
    if not pa or not pb:
        return True
    return pa == pb or pa.startswith(pb + "/") or pb.startswith(pa + "/")

_LOCKFILE_BASENAMES = frozenset({
    "package-lock.json", "pnpm-lock.yaml", "yarn.lock", "cargo.lock",
    "poetry.lock", "uv.lock", "go.sum", "gemfile.lock", "composer.lock",
})

def _is_code_line_excluded(path: str) -> bool:
    low = path.lower()
    if low.endswith(".md") or low.startswith(("tasks/", "changes/", "handoffs/", "verify/", "bindings/")):
        return True
    name = Path(low).name
    return name in _LOCKFILE_BASENAMES or name.endswith(".lock") or "-lock." in name

def _gate_meta(requested_base: str, compute_sens: bool = False) -> None:
    base = resolve_base_ref(requested_base)
    base_sha = rev_sha(base)
    res = subprocess.run(
        ["git", *GIT_SAFE_DIFF_FLAGS, "diff", "--no-renames", "--numstat", "-z", f"{base}...HEAD"],
        capture_output=True,
    )
    if res.returncode != 0:
        err = res.stderr.decode("utf-8", errors="replace").strip()
        raise ValueError(err or f"git diff --numstat failed for {base}...HEAD")
    changed: list[str] = []
    code_lines = 0
    for rec in res.stdout.split(b"\0"):
        if not rec:
            continue
        parts = rec.decode("utf-8", errors="replace").split("\t", 2)
        if len(parts) == 3:
            add_s, del_s, path = parts
            changed.append(path)
            if add_s.isdigit() and del_s.isdigit() and not _is_code_line_excluded(path):
                code_lines += int(add_s) + int(del_s)
    wf_touched = 1 if any(p.startswith(".github/workflows/") for p in changed) else 0
    immut = [p for p in changed if is_policy_or_immutable(p, base_ref=base)]
    sens_cnt = 0
    if compute_sens and changed:
        toks = load_a1_sensitive_paths(base_ref=base)
        sens_cnt = sum(1 for p in changed if hits_sensitive_path(p, toks))
    print(f"BASE={base}")
    print(f"BASE_SHA={base_sha}")
    print(f"CODE_LINES={code_lines}")
    print(f"FILE_CNT={len(changed)}")
    print(f"WORKFLOW_TOUCHED={wf_touched}")
    print(f"SENS_CNT={sens_cnt}")
    for p in immut:
        print(f"IMMUT={p.replace(chr(10), ' ').replace(chr(13), ' ')}")

# ---------------------------------------------------------------------------
# Policy, ADR dependencies, new-dep detection, AC runner, Event Log & Progress
# ---------------------------------------------------------------------------

def detect_maturity_target(ref: str = "") -> str:
    """Resolve Maturity target (mvp | production | hardened) from ref:PROGRAM.md (else ref:AGENTS.md; local only when ref unset)."""
    val = read_program_setting(r"Maturity target", ref=ref)
    if not val:
        if ref and ref_exists(ref):
            ag_txt = git_show_text(ref, "AGENTS.md")
        else:
            ag_txt = Path("AGENTS.md").read_text(encoding="utf-8", errors="replace") if Path("AGENTS.md").is_file() else ""
        if ag_txt:
            val = read_program_setting(r"Maturity target", text=ag_txt)
    low = re.sub(r"[`*_]", "", (val or "")).strip().lower()
    low = re.sub(r"^assumption\s*:\s*", "", low).strip()
    for pat, target in (
        (r"^(?:hardened|t3)\b", "hardened"),
        (r"^(?:production|t2)\b", "production"),
        (r"^(?:mvp|t1)\b", "mvp"),
    ):
        if re.search(pat, low):
            return target
    return "mvp"

def maturity_tier(target: str) -> str:
    return {"hardened": "T3", "production": "T2", "mvp": "T1"}.get((target or "").strip().lower(), "T1")

def parse_decision_deps(fm: dict) -> list[str]:
    """Extract D-nnn ADR prerequisites from depends_on and requires_decisions."""
    seen: list[str] = []
    for key in ("depends_on", "requires_decisions"):
        for item in as_list(fm.get(key)):
            m = re.match(r"^(D-\d+)\b", item.strip(), re.I)
            if m:
                did = m.group(1).upper()
                if did not in seen:
                    seen.append(did)
    return seen

def parse_task_deps(fm: dict) -> list[str]:
    """Extract T-nnn task prerequisites from depends_on (excluding D-nnn ADR dependencies)."""
    seen: list[str] = []
    for item in as_list(fm.get("depends_on")):
        m = re.match(r"^(T-\d+)\b", item.strip(), re.I)
        if m:
            tid = m.group(1).upper()
            if tid not in seen:
                seen.append(tid)
    return seen

_ADR_STATUS_RE = re.compile(
    r"(?:^|[·|•]\s*)(?:[-*]\s+)?(?:\*\*)?Status(?::\*\*|\*\*:\s*|:\s*)\s*(?:\*\*)?`?([A-Za-z_-]+|\{\{[^}]*\}\})`?",
    re.I,
)

def read_decision_text(did: str, ref: str = "") -> tuple[str, str]:
    """Return (rel_path, raw_text) for docs/decisions/<D-nnn>*.md on ref (or local tree when ref is empty)."""
    did_u = (did or "").strip().upper()
    if not re.fullmatch(r"D-\d+", did_u):
        return "", ""
    if ref:
        if not ref_exists(ref):
            return "", ""
        ls = subprocess.run(["git", "-c", "core.quotepath=false", "ls-tree", "--name-only", ref, "docs/decisions/"], capture_output=True, text=True)
        if ls.returncode != 0:
            return "", ""
        pat = re.compile(rf"^docs/decisions/{re.escape(did_u)}(?:[-.]|$)", re.I)
        matches = sorted(ln.strip() for ln in ls.stdout.splitlines() if ln.strip().endswith(".md") and pat.match(ln.strip()))
        if not matches:
            return "", ""
        return matches[0], git_show_text(ref, matches[0])
    ddir = Path("docs/decisions")
    if ddir.is_dir():
        pat = re.compile(rf"^{re.escape(did_u)}(?:[-.]|$)", re.I)
        for p in sorted(ddir.glob("D-*.md")):
            if p.is_file() and pat.match(p.name):
                return p.as_posix(), p.read_text(encoding="utf-8", errors="replace")
    return "", ""

def decision_status(did: str, ref: str = "") -> str:
    """Fail-closed status of docs/decisions/<D-nnn>*.md on ref (or local tree): accepted | proposed | rejected | superseded | missing."""
    did_u = (did or "").strip().upper()
    if not re.fullmatch(r"D-\d+", did_u):
        return "invalid"
    path, text = read_decision_text(did_u, ref=ref)
    if not path:
        return "missing"
    fence_ch, fence_len = "", 0
    for line in (text or "").splitlines():
        fence_ch, fence_len, toggled = step_fence(line, fence_ch, fence_len)
        if fence_ch or toggled:
            continue
        m = _ADR_STATUS_RE.search(line)
        if m:
            st = m.group(1).strip().lower()
            if st and "{{" not in st:
                return st
            return "proposed"
    return "proposed"

def unmet_decision_deps(fm: dict, ref: str = "") -> list[str]:
    """Return list of 'D-nnn(status)' for any required ADR that is not accepted."""
    out: list[str] = []
    for did in parse_decision_deps(fm):
        st = decision_status(did, ref=ref)
        if st != "accepted":
            out.append(f"{did}({st})")
    return out

# (13-manifest runtime dependency parser moved to _smort_deps.py and re-exported below)

def parse_acceptance_checks(task_text: str) -> list[dict]:
    """Parse ## Acceptance checks Markdown table from a task file (ignoring template placeholders)."""
    if not task_text:
        return []
    lines = task_text.splitlines()
    in_sec = False
    headers: list[str] = []
    rows: list[dict] = []
    fence_ch, fence_len = "", 0
    for line in lines:
        fence_ch, fence_len, toggled = step_fence(line, fence_ch, fence_len)
        if fence_ch or toggled:
            continue
        hm = re.match(r"^(#{1,6})\s+(.+?)\s*$", line)
        if hm:
            if in_sec and len(hm.group(1)) <= 2:
                break
            if hm.group(2).lower().startswith("acceptance checks"):
                in_sec = True
                headers = []
            continue
        if not in_sec or not line.strip().startswith("|"):
            continue
        cols = split_md_row(line)
        if not headers:
            headers = [c.strip().lower() for c in cols]
            continue
        if all(re.fullmatch(r":?-+:?", c.strip()) for c in cols if c.strip()):
            continue
        if len(cols) < 4:
            continue
        row = dict(zip(headers, cols))
        ac_id = (row.get("id") or cols[0]).strip().strip("`")
        if not ac_id or "{{" in ac_id:
            continue
        check_raw = (row.get("check (command or test)") or row.get("check") or cols[2]).strip()
        check_cmd = check_raw[1:-1].strip() if (check_raw.startswith("`") and check_raw.endswith("`") and len(check_raw) >= 2) else check_raw
        expected = (row.get("expected") or cols[3]).strip().strip("`")
        ac_type = (row.get("type") or (cols[4] if len(cols) > 4 else "auto")).strip().strip("`").lower()
        criterion = (row.get("criterion (given/when/then)") or row.get("criterion") or cols[1]).strip()
        if "{{" in check_cmd:
            continue
        rows.append({
            "id": ac_id,
            "criterion": criterion,
            "check": check_cmd,
            "expected": expected or "exit 0",
            "type": ac_type or "auto",
        })
    return rows

_AC_NEG_EXP_RE = re.compile(r"\bnon-?zero\b|\bexit\s*!=\s*0\b|\bmust\s+fail\b", re.I)

def _ac_exit_matches(rc: int, expected: str) -> bool:
    exp = (expected or "exit 0").strip().lower()
    m = re.search(r"\bexit\s+(\d+)\b", exp)
    if m:
        return rc == int(m.group(1))
    if _AC_NEG_EXP_RE.search(exp):
        return rc != 0 and rc not in (126, 127)
    return rc == 0

def run_acceptance_checks(
    task_text: str,
    cwd: str | Path | None = None,
    env: dict[str, str] | None = None,
    timeout: int = 120,
) -> list[dict]:
    """Execute all auto Acceptance checks from a task file and return structured redacted results."""
    checks = parse_acceptance_checks(task_text)
    results: list[dict] = []
    for c in checks:
        ctype = str(c.get("type") or "").strip().lower()
        if ctype == "manual":
            results.append({"id": c["id"], "type": "manual", "check": c["check"], "expected": c["expected"], "rc": None, "passed": True, "skipped": "manual"})
            continue
        if ctype != "auto":
            results.append({"id": c["id"], "type": ctype, "check": c["check"], "expected": c["expected"], "rc": None, "passed": False, "error": f"unknown acceptance check type '{ctype}' (must be 'auto' or 'manual')"})
            continue
        cmd = c["check"].strip()
        if not cmd or cmd.lower() in ("n/a", "none", "manual"):
            results.append({"id": c["id"], "type": "auto", "check": cmd, "expected": c["expected"], "rc": None, "passed": False, "error": "empty auto check command"})
            continue
        try:
            proc = subprocess.run(
                ["bash", "-c", cmd],
                cwd=str(cwd) if cwd else None,
                env=env,
                stdin=subprocess.DEVNULL,
                capture_output=True,
                text=True,
                timeout=timeout,
            )
            rc = proc.returncode
            ok = _ac_exit_matches(rc, c["expected"])
            snip = redact_secrets(((proc.stdout or "") + "\n" + (proc.stderr or "")).strip())[:300]
            results.append({"id": c["id"], "type": "auto", "check": cmd, "expected": c["expected"], "rc": rc, "passed": ok, "output_snippet": snip})
        except subprocess.TimeoutExpired:
            results.append({"id": c["id"], "type": "auto", "check": cmd, "expected": c["expected"], "rc": 124, "passed": False, "output_snippet": f"timeout after {timeout}s"})
        invalidate_git_cache()
    return results

def resolve_gate_policy(
    task_fm: dict | None,
    base_ref: str = "",
    head_ref: str = "HEAD",
    changed_files: list[str] | None = None,
    task_text: str = "",
) -> dict:
    """Deterministic Policy & Gate Dependency Resolver uniting maturity target, approval triggers, ADR deps, and eval requirements."""
    fm = task_fm if isinstance(task_fm, dict) else {}
    target = detect_maturity_target(ref=base_ref)
    tier = maturity_tier(target)
    declared_appr = str(fm.get("approval", "A1")).strip().upper() or "A1"
    if declared_appr not in ("A0", "A1", "A2"):
        declared_appr = "A1"
    contract_only = str(fm.get("contract_only", "false")).strip().lower() == "true"

    files = [norm_rel_path(p) for p in changed_files if norm_rel_path(p)] if changed_files is not None else []
    if changed_files is None and base_ref:
        diff_f, err = git_diff_names(base_ref, head_ref)
        if not err:
            files = [norm_rel_path(p) for p in diff_f if norm_rel_path(p)]
    non_meta = [p for p in files if not p.startswith(META_PREFIXES)]
    code_files = [p for p in non_meta if not _is_code_line_excluded(p)]

    sens_tokens = load_a1_sensitive_paths(base_ref=base_ref)
    sens_hits = [f"{p}({hit})" for p in non_meta if (hit := hits_sensitive_path(p, sens_tokens))]
    new_deps = _resolve_lazy("detect_new_runtime_deps")(base_ref, head_ref, changed_files=files) if base_ref else []
    unmet_adrs = unmet_decision_deps(fm, ref=base_ref)

    escalations: list[str] = []
    for h in sens_hits:
        escalations.append(f"sensitive_path:{h}")
    for d in new_deps:
        escalations.append(f"new_dep:{d}")

    matched_rules: list[dict] = []
    review_rules_err = ""
    merge_blocked = False
    if base_ref and files:
        rules, review_rules_err = load_review_rules(base_ref=base_ref, head_ref=head_ref)
        if rules:
            seen_rule: set[str] = set()
            for f in non_meta:
                fl = norm_rel_path(f).lower()
                for rule in rules:
                    if matches_glob(fl, rule["glob"].lower()):
                        if rule["glob"] not in seen_rule:
                            seen_rule.add(rule["glob"])
                            md = str(rule.get("merge_default") or "review").strip().lower()
                            matched_rules.append({
                                "glob": rule["glob"],
                                "rule": rule.get("id") or rule["checklist"] or rule["glob"],
                                "checklist": rule["checklist"],
                                "merge_default": md,
                                "sample_path": f,
                            })
                            if md == "block":
                                merge_blocked = True
                                escalations.append(f"review_rule_block:{rule['glob']}")
                        break

    effective_appr = declared_appr
    if declared_appr == "A0" and escalations:
        effective_appr = "A1"

    ac_rows = parse_acceptance_checks(task_text) if task_text else []
    auto_ac = [c for c in ac_rows if c["type"] == "auto"]

    signers_txt = git_show_text(base_ref, "verify/allowed_signers") if base_ref else ""
    if not signers_txt and not base_ref and Path("verify/allowed_signers").is_file():
        signers_txt = Path("verify/allowed_signers").read_text(encoding="utf-8", errors="replace")
    signers_active = has_active_allowed_signers(signers_txt)

    return {
        "maturity_target": target,
        "tier": tier,
        "declared_approval": declared_appr,
        "effective_approval": effective_appr,
        "escalation_reasons": escalations,
        "unmet_decisions": unmet_adrs,
        "new_runtime_deps": new_deps,
        "sensitive_hits": sens_hits,
        "matched_review_rules": matched_rules,
        "review_rules_error": review_rules_err,
        "merge_blocked": merge_blocked,
        "code_files_changed": len(code_files),
        "auto_ac_count": len(auto_ac),
        "requires_ac_pass": bool(auto_ac) and tier in ("T2", "T3"),
        "requires_red_green": len(code_files) > 0 and tier in ("T2", "T3"),
        "requires_verify_docs": contract_only or tier in ("T2", "T3"),
        "requires_review_rules": bool(matched_rules) and tier in ("T2", "T3"),
        "requires_signed_note": signers_active or tier == "T3",
        "requires_external_secret_scan": tier == "T3",
        "requires_tighten_ratchet": tier == "T3",
    }

def _redact_obj(obj):
    if isinstance(obj, str):
        return redact_secrets(obj)
    if isinstance(obj, list):
        return [_redact_obj(x) for x in obj]
    if isinstance(obj, dict):
        return {str(k): _redact_obj(v) for k, v in obj.items()}
    return obj

def append_event(
    event_type: str,
    *,
    task: str = "",
    agent: str = "",
    lane: str = "",
    branch: str = "",
    sha: str = "",
    ok: bool = True,
    rc: int = 0,
    reason: str = "",
    metrics: dict | None = None,
    ref: str = "",
    extra: dict | None = None,
    events_dir: Path | None = None,
    shard: str = "",
    wall_s: float | None = None,
    tokens_in: int | None = None,
    tokens_out: int | None = None,
    cost_usd: float | None = None,
) -> dict | None:
    """Append a secret-redacted, flock-safe JSONL lifecycle event into verify/events/<shard>.jsonl."""
    if os.environ.get("SMORT_NO_EVENTS") == "1":
        return None
    edir = events_dir if events_dir is not None else Path("verify/events")
    raw_shard = (shard or task or agent or "repo").strip()
    safe_shard = re.sub(r"[^A-Za-z0-9._-]+", "-", raw_shard).strip("-.") or "repo"
    ts = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    rec: dict = {
        "ts": ts,
        "type": str(event_type).strip(),
        "task": str(task or "").strip(),
        "agent": str(agent or "").strip(),
        "lane": str(lane or "").strip(),
        "branch": str(branch or "").strip(),
        "sha": str(sha or "").strip(),
        "ok": bool(ok),
        "rc": int(rc),
        "reason": str(reason or "").strip(),
    }
    if metrics:
        rec["metrics"] = metrics
    if ref:
        rec["ref"] = str(ref)
    if extra:
        rec["extra"] = extra
    usage: dict = {}
    if wall_s is not None and not isinstance(wall_s, bool):
        usage["wall_s"] = round(float(wall_s), 3)
    if tokens_in is not None and not isinstance(tokens_in, bool):
        usage["tokens_in"] = int(tokens_in)
    if tokens_out is not None and not isinstance(tokens_out, bool):
        usage["tokens_out"] = int(tokens_out)
    if cost_usd is not None and not isinstance(cost_usd, bool):
        usage["cost_usd"] = round(float(cost_usd), 6)
    if usage:
        rec["usage"] = usage
    rec = _redact_obj(rec)
    sig_src = json.dumps(rec, sort_keys=True, separators=(",", ":"))
    rec["id"] = "ev-" + hashlib.sha256((sig_src + "|" + secrets.token_hex(4)).encode("utf-8")).hexdigest()[:12]
    try:
        edir.mkdir(parents=True, exist_ok=True)
        out = edir / f"{safe_shard}.jsonl"
        line_bytes = (json.dumps(rec, sort_keys=True) + "\n").encode("utf-8")
        fd = os.open(str(out), os.O_CREAT | os.O_APPEND | os.O_WRONLY, 0o644)
        try:
            if fcntl is not None:
                fcntl.flock(fd, fcntl.LOCK_EX)
            view = memoryview(line_bytes)
            written = 0
            while written < len(line_bytes):
                n = os.write(fd, view[written:])
                if n <= 0:
                    break
                written += n
            os.fsync(fd)
        finally:
            if fcntl is not None:
                try:
                    fcntl.flock(fd, fcntl.LOCK_UN)
                except OSError:
                    pass
            os.close(fd)
        return rec
    except OSError:
        return None

_SHARED_EVENT_SHARDS = frozenset({"slot.jsonl", "triage.jsonl", "repo.jsonl", "gate-roi.jsonl", "ci-heal.jsonl", "prod-heal.jsonl", "deploy.jsonl"})

def _event_shard_selected(filename: str, task: str) -> bool:
    if not task:
        return True
    fn = Path(filename).name.lower()
    if fn in _SHARED_EVENT_SHARDS:
        return True
    t_slug = safe_shard_slug(task).lower()
    return fn in {f"{task.strip().lower()}.jsonl", f"{t_slug}.jsonl"}

def load_events(
    event_type: str = "",
    task: str = "",
    since_days: float | None = None,
    ref: str = "",
    include_local_log: bool = True,
    events_dir: Path | None = None,
) -> list[dict]:
    """Load deduplicated chronological lifecycle events from verify/events/*.jsonl (ref-aware & task-shard-filtered)."""
    raw_texts: list[str] = []
    if events_dir is not None:
        edir = Path(events_dir)
        if edir.is_dir():
            for jf in sorted(edir.glob("*.jsonl")):
                if jf.is_file() and _event_shard_selected(jf.name, task):
                    raw_texts.append(jf.read_text(encoding="utf-8", errors="replace"))
    else:
        def _read_ref_events() -> None:
            cwd = os.getcwd()
            cached_shards = _git_memo_get("_ref_event_shards", (ref,), cwd=cwd)
            if cached_shards is not _GIT_MEMO_MISS and isinstance(cached_shards, tuple):
                for p, txt in cached_shards:
                    if _event_shard_selected(p, task):
                        raw_texts.append(txt)
                return
            sig_before = _git_state_sig(cwd) if _git_cache_enabled() else _GIT_MEMO_MISS
            ls = subprocess.run(["git", "-c", "core.quotepath=false", "ls-tree", "--name-only", ref, "verify/events/"], capture_output=True, text=True)
            if ls.returncode == 0:
                all_paths = [p.strip() for p in sorted(ls.stdout.splitlines()) if p.strip().endswith(".jsonl")]
                rel_paths = [p for p in all_paths if _event_shard_selected(p, task)]
                fetch_paths = all_paths if not task else rel_paths
                specs = [f"{ref}:{p}" for p in fetch_paths]
                blobs = batch_git_cat_files(specs) if specs else {}
                fetched_pairs: list[tuple[str, str]] = []
                for p in fetch_paths:
                    txt = blobs.get(f"{ref}:{p}", "")
                    fetched_pairs.append((p, txt))
                    if _event_shard_selected(p, task):
                        raw_texts.append(txt)
                    if len(txt) <= _GIT_SHOW_MAX_CACHE_CHARS:
                        _git_memo_set("git_show_text", (ref, p), txt, cwd=cwd, expected_sig=sig_before)
                if not task:
                    _git_memo_set("_ref_event_shards", (ref,), tuple(fetched_pairs), cwd=cwd, expected_sig=sig_before)
                    rel_set = set(fetch_paths)
                    for sh in ("verify/events/ci-heal.jsonl", "verify/events/prod-heal.jsonl"):
                        if sh not in rel_set:
                            _git_memo_set("git_show_text", (ref, sh), "", cwd=cwd, expected_sig=sig_before)
        if ref and ref_exists(ref):
            _read_ref_events()
        elif not ref:
            edir = Path("verify/events")
            if edir.is_dir():
                for jf in sorted(edir.glob("*.jsonl")):
                    if jf.is_file() and _event_shard_selected(jf.name, task):
                        raw_texts.append(jf.read_text(encoding="utf-8", errors="replace"))
        if include_local_log and not ref:
            local_ev = Path("verify/logs/events.jsonl")
            if local_ev.is_file():
                raw_texts.append(local_ev.read_text(encoding="utf-8", errors="replace"))
    cutoff: datetime.datetime | None = None
    if since_days is not None and since_days > 0:
        cutoff = datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(days=float(since_days))
    seen: set[str] = set()
    out: list[dict] = []
    for txt in raw_texts:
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
            if eid and eid in seen:
                continue
            if eid:
                seen.add(eid)
            if task and str(obj.get("task", "")).upper() != task.upper():
                continue
            if event_type and str(obj.get("type", "")) != event_type:
                continue
            if cutoff is not None:
                dt = _parse_iso_utc(str(obj.get("ts") or ""))
                if dt is None or dt < cutoff:
                    continue
            out.append(obj)
    out.sort(key=lambda e: (str(e.get("ts", "")), str(e.get("id", ""))))
    return out

def summarize_usage_7d(ref: str = "", *, events_dir: Path | None = None, since_days: float = 7.0) -> dict:
    """Aggregate optional wall_s, tokens_in, tokens_out, and cost_usd telemetry from lifecycle events over the last 7d."""
    evs = load_events(since_days=since_days, ref=ref, include_local_log=not bool(ref), events_dir=events_dir)
    wall_s, tok_in, tok_out, cost_usd = 0.0, 0, 0, 0.0
    ev_n = 0
    by_task: dict[str, dict] = {}
    for e in evs:
        u = e.get("usage")
        if not isinstance(u, dict) or not u:
            continue
        ev_n += 1
        w = float(u.get("wall_s") or 0.0) if not isinstance(u.get("wall_s"), bool) else 0.0
        ti = int(u.get("tokens_in") or 0) if not isinstance(u.get("tokens_in"), bool) else 0
        to = int(u.get("tokens_out") or 0) if not isinstance(u.get("tokens_out"), bool) else 0
        cu = float(u.get("cost_usd") or 0.0) if not isinstance(u.get("cost_usd"), bool) else 0.0
        wall_s += w
        tok_in += ti
        tok_out += to
        cost_usd += cu
        tk = str(e.get("task") or "none").strip() or "none"
        slot = by_task.setdefault(tk, {"wall_s": 0.0, "tokens_in": 0, "tokens_out": 0, "cost_usd": 0.0, "events": 0})
        slot["wall_s"] = round(slot["wall_s"] + w, 3)
        slot["tokens_in"] += ti
        slot["tokens_out"] += to
        slot["cost_usd"] = round(slot["cost_usd"] + cu, 6)
        slot["events"] += 1
    return {
        "window_days": since_days,
        "events_with_usage": ev_n,
        "wall_s": round(wall_s, 3),
        "tokens_in": tok_in,
        "tokens_out": tok_out,
        "tokens_total": tok_in + tok_out,
        "cost_usd": round(cost_usd, 6),
        "by_task": by_task,
    }

def append_task_log_entry(task_text: str, entry: str) -> str:
    """Append a single UTC-timestamped line under ## Log in a task markdown file (idempotent against placeholders)."""
    ts = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    clean = re.sub(r"[\r\n]+", " ", redact_secrets(entry)).strip()
    bullet = f"- {ts} {clean}"
    lines = task_text.splitlines()
    log_idx = -1
    for i, ln in enumerate(lines):
        if re.match(r"^##\s+Log\s*$", ln.strip(), re.I):
            log_idx = i
            break
    if log_idx < 0:
        return task_text.rstrip() + "\n\n## Log\n" + bullet + "\n"
    end_idx = len(lines)
    for i in range(log_idx + 1, len(lines)):
        if re.match(r"^##\s+", lines[i]):
            end_idx = i
            break
    sec = [ln for ln in lines[log_idx + 1 : end_idx] if not re.match(r"^-\s*\{\{YYYY-MM-DD", ln.strip())]
    while sec and not sec[-1].strip():
        sec.pop()
    sec.append(bullet)
    new_lines = lines[: log_idx + 1] + sec + ([""] if end_idx < len(lines) else []) + lines[end_idx:]
    return "\n".join(new_lines) + "\n"

# ---------------------------------------------------------------------------
# Self-Fixing CI & Self-Healing Prod shared policy, framing & circuit breaker
# ---------------------------------------------------------------------------
HEAL_POLICY_PATH = "verify/heal-policy.json"
VALID_CI_HEAL_MODES = frozenset({"observe", "pr-autofix", "full"})
VALID_PROD_HEAL_MODES = frozenset({"observe", "owner-confirm", "mitigate-reversible"})
VALID_HEAL_TIERS = frozenset({"H0", "H1", "H2"})
VALID_HEAL_ADAPTERS = frozenset({"webhook", "argv"})
_ENV_NAME_RE = re.compile(r"^[A-Z][A-Z0-9_]{0,127}$")
_SAFE_BRANCH_RE = re.compile(r"^[A-Za-z0-9._/-]{1,120}$")
_SHELL_META_RE = re.compile(r"[;&|`$<>\n\r]")
_DISALLOWED_ARGV_BINS = frozenset({"sh", "bash", "zsh", "dash", "ksh", "csh", "cmd", "cmd.exe", "powershell", "pwsh", "eval", "exec"})

def default_heal_policy() -> dict:
    """Return a fresh, safe Day-0 observe-only healing policy."""
    return {
        "schema_version": 1,
        "ci_healing": {
            "mode": "observe",
            "max_infra_reruns": 2,
            "max_fix_attempts_per_fingerprint": 2,
            "max_fix_attempts_per_pr": 3,
            "flaky_quarantine_ttl_days": 7,
            "allow_auto_revert_branches": ["smort/dev"],
            "allow_workflow_edits": False,
            "breaker": {"window_minutes": 60, "max_actions": 6},
        },
        "prod_healing": {
            "mode": "observe",
            "deploy_window_hours": 6,
            "quorum": {"consecutive_failures": 3, "interval_seconds": 30, "min_duration_seconds": 180},
            "cooldown_minutes": 30,
            "post_verify_seconds": 120,
            "migration_paths": [
                "migrations/**",
                "alembic/**",
                "prisma/migrations/**",
                "db/migrate/**",
                "sql/migrations/**",
            ],
            "probes": [],
            "actions": {},
            "breaker": {"window_minutes": 60, "max_mitigations": 2},
        },
    }

def _check_int_range(val: object, field: str, lo: int, hi: int, errs: list[str], default: int) -> int:
    if val is None:
        return default
    if isinstance(val, bool) or not isinstance(val, int) or val < lo or val > hi:
        errs.append(f"{field}: expected integer in [{lo}, {hi}], got {val!r}")
        return default
    return val

_PROBE_FORBIDDEN_KEYS = frozenset({"token", "secret", "password", "api_key", "authorization"})
_ACTION_FORBIDDEN_KEYS = frozenset({"token", "secret", "password", "api_key", "authorization", "shell", "cmd"})

def _check_bool(val: object, field: str, errs: list[str], default: bool) -> bool:
    if val is None:
        return default
    if not isinstance(val, bool):
        errs.append(f"{field}: expected boolean, got {val!r}")
        return default
    return val

def _validate_heal_http_url(url: str, field: str, errs: list[str]) -> bool:
    from urllib.parse import urlsplit
    if not url.startswith(("https://", "http://")):
        errs.append(f"{field} must start with https:// or http://")
        return False
    if any(ord(ch) <= 0x20 or ord(ch) == 0x7F for ch in url):
        errs.append(f"{field} must not contain whitespace or control characters")
        return False
    try:
        parsed = urlsplit(url)
    except ValueError as exc:
        errs.append(f"{field}: malformed URL ({exc})")
        return False
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        errs.append(f"{field} must include a valid hostname")
        return False
    if parsed.username is not None or parsed.password is not None or SECRET_RE.search(url):
        errs.append(f"{field}: literal credentials forbidden in URL; use url_env/token_env")
        return False
    return True

def _has_local_symlink_escape(path: Path) -> bool:
    """Return True if path itself is a symlink or (for relative paths) any parent component under cwd is a symlink or escapes cwd."""
    if path.is_symlink():
        return True
    if not path.is_absolute():
        cwd = Path.cwd()
        cur = cwd
        for part in path.parts:
            if part in ("", "."):
                continue
            cur = cur / part
            if cur.is_symlink():
                return True
        try:
            if not (cwd / path).resolve().is_relative_to(cwd.resolve()):
                return True
        except OSError:
            return True
    return False

def validate_heal_policy(raw: object) -> tuple[dict, list[str]]:
    """Fail-closed validator for verify/heal-policy.json. Rejects literal secrets and shell-eval adapters."""
    errs: list[str] = []
    out = default_heal_policy()
    if not isinstance(raw, dict):
        return out, ["heal-policy root must be a JSON object"]
    sv = raw.get("schema_version")
    if sv != 1 or isinstance(sv, bool):
        errs.append(f"schema_version: expected 1, got {sv!r}")

    ci_raw = raw.get("ci_healing")
    if ci_raw is not None:
        if not isinstance(ci_raw, dict):
            errs.append("ci_healing must be a JSON object")
        else:
            ci = out["ci_healing"]
            mode_raw = ci_raw.get("mode", ci["mode"])
            mode = mode_raw.strip() if isinstance(mode_raw, str) else ""
            if mode not in VALID_CI_HEAL_MODES:
                errs.append(f"ci_healing.mode: invalid '{mode_raw}' (expected one of {sorted(VALID_CI_HEAL_MODES)})")
            else:
                ci["mode"] = mode
            ci["max_infra_reruns"] = _check_int_range(ci_raw.get("max_infra_reruns"), "ci_healing.max_infra_reruns", 0, 10, errs, ci["max_infra_reruns"])
            ci["max_fix_attempts_per_fingerprint"] = _check_int_range(
                ci_raw.get("max_fix_attempts_per_fingerprint"), "ci_healing.max_fix_attempts_per_fingerprint", 0, 10, errs, ci["max_fix_attempts_per_fingerprint"]
            )
            ci["max_fix_attempts_per_pr"] = _check_int_range(
                ci_raw.get("max_fix_attempts_per_pr"), "ci_healing.max_fix_attempts_per_pr", 0, 20, errs, ci["max_fix_attempts_per_pr"]
            )
            ci["flaky_quarantine_ttl_days"] = _check_int_range(
                ci_raw.get("flaky_quarantine_ttl_days"), "ci_healing.flaky_quarantine_ttl_days", 1, 90, errs, ci["flaky_quarantine_ttl_days"]
            )
            awe = ci_raw.get("allow_workflow_edits", False)
            if not isinstance(awe, bool):
                errs.append(f"ci_healing.allow_workflow_edits: expected boolean, got {awe!r}")
            else:
                ci["allow_workflow_edits"] = awe
            brs = ci_raw.get("allow_auto_revert_branches")
            if brs is not None:
                if not isinstance(brs, list):
                    errs.append("ci_healing.allow_auto_revert_branches must be a list of branch names")
                else:
                    clean_brs: list[str] = []
                    for b in brs:
                        if not isinstance(b, str):
                            errs.append(f"ci_healing.allow_auto_revert_branches: unsafe branch name {b!r}")
                            continue
                        bs = b.strip()
                        if (
                            not bs
                            or not _SAFE_BRANCH_RE.fullmatch(bs)
                            or ".." in bs
                            or "//" in bs
                            or bs.startswith(("-", "/"))
                            or bs.endswith("/")
                        ):
                            errs.append(f"ci_healing.allow_auto_revert_branches: unsafe branch name {b!r}")
                        else:
                            clean_brs.append(bs)
                    ci["allow_auto_revert_branches"] = clean_brs
            brk = ci_raw.get("breaker")
            if brk is not None:
                if not isinstance(brk, dict):
                    errs.append("ci_healing.breaker must be a JSON object")
                else:
                    ci["breaker"] = {
                        "window_minutes": _check_int_range(brk.get("window_minutes"), "ci_healing.breaker.window_minutes", 1, 1440, errs, 60),
                        "max_actions": _check_int_range(brk.get("max_actions"), "ci_healing.breaker.max_actions", 1, 100, errs, 6),
                    }

    pr_raw = raw.get("prod_healing")
    if pr_raw is not None:
        if not isinstance(pr_raw, dict):
            errs.append("prod_healing must be a JSON object")
        else:
            pr = out["prod_healing"]
            mode_raw = pr_raw.get("mode", pr["mode"])
            mode = mode_raw.strip() if isinstance(mode_raw, str) else ""
            if mode not in VALID_PROD_HEAL_MODES:
                errs.append(f"prod_healing.mode: invalid '{mode_raw}' (expected one of {sorted(VALID_PROD_HEAL_MODES)})")
            else:
                pr["mode"] = mode
            pr["deploy_window_hours"] = _check_int_range(pr_raw.get("deploy_window_hours"), "prod_healing.deploy_window_hours", 1, 168, errs, pr["deploy_window_hours"])
            pr["cooldown_minutes"] = _check_int_range(pr_raw.get("cooldown_minutes"), "prod_healing.cooldown_minutes", 1, 1440, errs, pr["cooldown_minutes"])
            pr["post_verify_seconds"] = _check_int_range(pr_raw.get("post_verify_seconds"), "prod_healing.post_verify_seconds", 0, 1800, errs, pr["post_verify_seconds"])
            q_raw = pr_raw.get("quorum")
            if q_raw is not None:
                if not isinstance(q_raw, dict):
                    errs.append("prod_healing.quorum must be a JSON object")
                else:
                    pr["quorum"] = {
                        "consecutive_failures": _check_int_range(q_raw.get("consecutive_failures"), "prod_healing.quorum.consecutive_failures", 1, 20, errs, 3),
                        "interval_seconds": _check_int_range(q_raw.get("interval_seconds"), "prod_healing.quorum.interval_seconds", 1, 600, errs, 30),
                        "min_duration_seconds": _check_int_range(q_raw.get("min_duration_seconds"), "prod_healing.quorum.min_duration_seconds", 0, 3600, errs, 180),
                    }
            mpaths = pr_raw.get("migration_paths")
            if mpaths is not None:
                if not isinstance(mpaths, list) or not all(isinstance(x, str) and x.strip() for x in mpaths):
                    errs.append("prod_healing.migration_paths must be a list of non-empty glob strings")
                else:
                    pr["migration_paths"] = [x.strip() for x in mpaths]
            probes = pr_raw.get("probes")
            if probes is not None:
                if not isinstance(probes, list):
                    errs.append("prod_healing.probes must be a list")
                else:
                    clean_probes: list[dict] = []
                    for idx, pb in enumerate(probes):
                        if not isinstance(pb, dict):
                            errs.append(f"prod_healing.probes[{idx}] must be an object")
                            continue
                        err_before = len(errs)
                        pname = pb.get("name").strip() if isinstance(pb.get("name"), str) else ""
                        purl = pb.get("url").strip() if isinstance(pb.get("url"), str) else ""
                        purl_env = pb.get("url_env").strip() if isinstance(pb.get("url_env"), str) else ""
                        if not pname:
                            errs.append(f"prod_healing.probes[{idx}].name is required")
                        if pb.get("url") is not None and not isinstance(pb.get("url"), str):
                            errs.append(f"prod_healing.probes[{idx}].url must be a string")
                        elif purl:
                            _validate_heal_http_url(purl, f"prod_healing.probes[{idx}].url", errs)
                        if purl_env and not _ENV_NAME_RE.fullmatch(purl_env):
                            errs.append(f"prod_healing.probes[{idx}].url_env must be an uppercase env var name")
                        if not purl and not purl_env:
                            errs.append(f"prod_healing.probes[{idx}] requires 'url' or 'url_env'")
                        if any(str(k).lower() in _PROBE_FORBIDDEN_KEYS for k in pb):
                            errs.append(f"prod_healing.probes[{idx}]: literal credentials forbidden; use token_env")
                        tok_env = pb.get("token_env").strip() if isinstance(pb.get("token_env"), str) else ""
                        if pb.get("token_env") is not None and not isinstance(pb.get("token_env"), str):
                            errs.append(f"prod_healing.probes[{idx}].token_env must be a string")
                        elif tok_env and not _ENV_NAME_RE.fullmatch(tok_env):
                            errs.append(f"prod_healing.probes[{idx}].token_env must be an uppercase env var name")
                        exp_status = _check_int_range(pb.get("expect_status"), f"prod_healing.probes[{idx}].expect_status", 100, 599, errs, 200)
                        max_ms = _check_int_range(pb.get("max_latency_ms"), f"prod_healing.probes[{idx}].max_latency_ms", 50, 60000, errs, 5000)
                        t_sec = _check_int_range(pb.get("timeout_seconds"), f"prod_healing.probes[{idx}].timeout_seconds", 1, 60, errs, 10)
                        allow_loop = _check_bool(pb.get("allow_loopback"), f"prod_healing.probes[{idx}].allow_loopback", errs, False)
                        if len(errs) == err_before:
                            clean_probes.append({
                                "name": pname,
                                "url": purl,
                                "url_env": purl_env,
                                "token_env": tok_env,
                                "expect_status": exp_status,
                                "expect_json_key": str(pb.get("expect_json_key") or "").strip(),
                                "expect_json_value": pb.get("expect_json_value"),
                                "max_latency_ms": max_ms,
                                "timeout_seconds": t_sec,
                                "allow_loopback": allow_loop,
                            })
                    pr["probes"] = clean_probes
            acts = pr_raw.get("actions")
            if acts is not None:
                if not isinstance(acts, dict):
                    errs.append("prod_healing.actions must be a JSON object")
                else:
                    clean_acts: dict[str, dict] = {}
                    for aname, acfg in acts.items():
                        if not isinstance(aname, str) or not re.fullmatch(r"[a-z][a-z0-9_-]{0,63}", aname):
                            errs.append(f"prod_healing.actions: invalid action name {aname!r}")
                            continue
                        if not isinstance(acfg, dict):
                            errs.append(f"prod_healing.actions.{aname} must be a JSON object")
                            continue
                        err_before = len(errs)
                        for raw_k in acfg:
                            if str(raw_k).lower() in _ACTION_FORBIDDEN_KEYS:
                                errs.append(f"prod_healing.actions.{aname}.{raw_k}: forbidden key (use *_env or allowlisted argv)")
                        tier_raw = acfg.get("tier", "H2")
                        tier = tier_raw.strip().upper() if isinstance(tier_raw, str) else ""
                        if tier not in VALID_HEAL_TIERS:
                            errs.append(f"prod_healing.actions.{aname}.tier: invalid '{tier_raw}' (expected H0|H1|H2)")
                        adapter_raw = acfg.get("adapter", "webhook")
                        adapter = adapter_raw.strip().lower() if isinstance(adapter_raw, str) else ""
                        if adapter not in VALID_HEAL_ADAPTERS:
                            errs.append(f"prod_healing.actions.{aname}.adapter: invalid '{adapter_raw}' (expected webhook|argv)")
                        entry: dict = {
                            "tier": tier,
                            "adapter": adapter,
                            "timeout_seconds": _check_int_range(acfg.get("timeout_seconds"), f"prod_healing.actions.{aname}.timeout_seconds", 1, 120, errs, 30),
                            "require_migration_safe": _check_bool(
                                acfg.get("require_migration_safe"),
                                f"prod_healing.actions.{aname}.require_migration_safe",
                                errs,
                                aname == "rollback_release",
                            ),
                            "allow_loopback": _check_bool(acfg.get("allow_loopback"), f"prod_healing.actions.{aname}.allow_loopback", errs, False),
                        }
                        if "max_per_window" in acfg:
                            entry["max_per_window"] = _check_int_range(acfg.get("max_per_window"), f"prod_healing.actions.{aname}.max_per_window", 1, 10, errs, 1)
                        if adapter == "webhook":
                            url_env = acfg.get("url_env").strip() if isinstance(acfg.get("url_env"), str) else ""
                            url_lit = acfg.get("url").strip() if isinstance(acfg.get("url"), str) else ""
                            tok_env = acfg.get("token_env").strip() if isinstance(acfg.get("token_env"), str) else ""
                            if not url_env and not url_lit:
                                errs.append(f"prod_healing.actions.{aname}: webhook requires url_env (or url)")
                            if url_env and not _ENV_NAME_RE.fullmatch(url_env):
                                errs.append(f"prod_healing.actions.{aname}.url_env must be an uppercase env var name")
                            if acfg.get("url") is not None and not isinstance(acfg.get("url"), str):
                                errs.append(f"prod_healing.actions.{aname}.url must be a string")
                            elif url_lit:
                                _validate_heal_http_url(url_lit, f"prod_healing.actions.{aname}.url", errs)
                            if tok_env and not _ENV_NAME_RE.fullmatch(tok_env):
                                errs.append(f"prod_healing.actions.{aname}.token_env must be an uppercase env var name")
                            entry["url_env"] = url_env
                            entry["url"] = url_lit
                            entry["token_env"] = tok_env
                        elif adapter == "argv":
                            argv = acfg.get("argv")
                            if not isinstance(argv, list) or not argv or not all(isinstance(x, str) and x.strip() for x in argv):
                                errs.append(f"prod_healing.actions.{aname}.argv must be a non-empty list of strings")
                            else:
                                bin_name = Path(argv[0].strip()).name.lower()
                                if bin_name in _DISALLOWED_ARGV_BINS:
                                    errs.append(f"prod_healing.actions.{aname}.argv: shell interpreter '{bin_name}' forbidden")
                                for aidx, tok in enumerate(argv):
                                    if "\x00" in tok or _SHELL_META_RE.search(tok):
                                        errs.append(f"prod_healing.actions.{aname}.argv[{aidx}]: shell metacharacters forbidden")
                                    if SECRET_RE.search(tok) or high_entropy_secret_hit(tok):
                                        errs.append(f"prod_healing.actions.{aname}.argv[{aidx}]: literal credentials forbidden; use env_vars")
                                entry["argv"] = [x.strip() for x in argv]
                            env_allow = acfg.get("env_vars", [])
                            if not isinstance(env_allow, list) or not all(isinstance(x, str) and _ENV_NAME_RE.fullmatch(x.strip()) for x in env_allow):
                                errs.append(f"prod_healing.actions.{aname}.env_vars must be a list of uppercase env var names")
                            else:
                                entry["env_vars"] = [x.strip() for x in env_allow]
                        if len(errs) == err_before:
                            clean_acts[aname] = entry
                    pr["actions"] = clean_acts
            brk = pr_raw.get("breaker")
            if brk is not None:
                if not isinstance(brk, dict):
                    errs.append("prod_healing.breaker must be a JSON object")
                else:
                    pr["breaker"] = {
                        "window_minutes": _check_int_range(brk.get("window_minutes"), "prod_healing.breaker.window_minutes", 1, 1440, errs, 60),
                        "max_mitigations": _check_int_range(brk.get("max_mitigations"), "prod_healing.breaker.max_mitigations", 1, 20, errs, 2),
                    }

    if errs:
        return default_heal_policy(), errs
    return out, errs

def load_heal_policy(base_ref: str = "", path: str = HEAL_POLICY_PATH) -> tuple[dict, list[str], str]:
    """Load and validate verify/heal-policy.json from authoritative base_ref (or local file if base_ref omitted)."""
    raw_txt = ""
    source = "default"
    if base_ref:
        if not ref_exists(base_ref):
            return default_heal_policy(), [f"invalid base ref '{base_ref}' for heal-policy"], "error"
        rel = norm_rel_path(path)
        raw_txt = git_show_text(base_ref, rel) if rel else ""
        if raw_txt:
            source = f"{base_ref}:{rel}"
    else:
        p = Path(path)
        if _has_local_symlink_escape(p):
            return default_heal_policy(), [f"{path}: symlink rejected for immutable heal-policy"], "error"
        if p.is_file():
            try:
                raw_txt = p.read_text(encoding="utf-8")
                source = p.as_posix()
            except OSError as exc:
                return default_heal_policy(), [f"failed to read {path}: {exc}"], "error"
    if not raw_txt.strip():
        if source != "default":
            return default_heal_policy(), [f"{source}: empty heal-policy file"], source
        return default_heal_policy(), [], source
    def _no_nan(tok: str):
        raise ValueError(f"non-standard JSON constant {tok!r} forbidden")
    try:
        parsed = json.loads(raw_txt, parse_constant=_no_nan)
    except (json.JSONDecodeError, ValueError) as exc:
        return default_heal_policy(), [f"{source}: invalid JSON ({exc})"], source
    pol, errs = validate_heal_policy(parsed)
    return (default_heal_policy() if errs else pol), errs, source

def frame_untrusted_evidence(text: str, source: str, *, max_bytes: int = 16384) -> str:
    """Redact secrets, bound size, defang prompt-injection sentinels, and frame in <untrusted_source>."""
    redacted_src = redact_secrets(str(source or "external"))
    safe_src = re.sub(r'[^A-Za-z0-9._:/@#+-]+', "_", redacted_src).strip("_") or "external"
    redacted = redact_secrets(str(text or ""))
    raw_bytes = redacted.encode("utf-8", errors="replace")
    truncated = False
    if max_bytes > 0 and len(raw_bytes) > max_bytes:
        raw_bytes = raw_bytes[:max_bytes]
        redacted = raw_bytes.decode("utf-8", errors="ignore")
        truncated = True
    digest = hashlib.sha256(redacted.encode("utf-8", errors="replace")).hexdigest()[:16]
    defanged = defang_untrusted(redacted)
    if truncated:
        defanged = defanged.rstrip() + "\n[truncated to max_bytes]"
    return f'<untrusted_source source="{safe_src}" sha256="{digest}">\n{defanged}\n</untrusted_source>'

def _parse_iso_utc(ts: str) -> datetime.datetime | None:
    s = str(ts or "").strip()
    if not s:
        return None
    if s.endswith(("Z", "z")):
        s = s[:-1] + "+00:00"
    try:
        dt = datetime.datetime.fromisoformat(s)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=datetime.timezone.utc)
        return dt.astimezone(datetime.timezone.utc)
    except ValueError:
        return None

def eval_circuit_breaker(
    shard: str,
    *,
    window_minutes: int,
    max_actions: int,
    action_types: tuple[str, ...] | set[str] | frozenset[str],
    fingerprint: str = "",
    max_per_fingerprint: int = 0,
    cooldown_minutes: int = 0,
    now_utc: datetime.datetime | None = None,
    ref: str = "",
    events_dir: Path | None = None,
) -> dict:
    """Evaluate sliding-window circuit breaker, per-fingerprint attempt cap, and cooldown over verify/events/<shard>.jsonl."""
    if now_utc is None:
        now = datetime.datetime.now(datetime.timezone.utc)
    elif now_utc.tzinfo is None:
        now = now_utc.replace(tzinfo=datetime.timezone.utc)
    else:
        now = now_utc.astimezone(datetime.timezone.utc)
    cutoff = now - datetime.timedelta(minutes=max(1, int(window_minutes)))
    skew_horizon = now + datetime.timedelta(seconds=60)
    atypes = set(action_types)
    evs: list[dict] = []
    safe_shard = re.sub(r"[^A-Za-z0-9._-]+", "-", str(shard or "repo")).strip("-.") or "repo"
    target_name = f"{safe_shard}.jsonl"
    raw_txt = ""
    if events_dir is not None:
        jf = Path(events_dir) / target_name
        if jf.is_file() and not jf.is_symlink():
            raw_txt = jf.read_text(encoding="utf-8", errors="replace")
    else:
        rel_ev = f"verify/events/{target_name}"
        if ref and ref_exists(ref):
            raw_txt = git_show_text(ref, rel_ev)
        elif not ref:
            jf = Path(rel_ev)
            if jf.is_file() and not jf.is_symlink():
                raw_txt = jf.read_text(encoding="utf-8", errors="replace")
    seen_ids: set[str] = set()
    for ln in raw_txt.splitlines():
        ln = ln.strip()
        if not ln:
            continue
        try:
            obj = json.loads(ln)
        except json.JSONDecodeError:
            continue
        if not isinstance(obj, dict) or not obj.get("type"):
            continue
        eid = str(obj.get("id") or "")
        if eid:
            if eid in seen_ids:
                continue
            seen_ids.add(eid)
        evs.append(obj)

    matched: list[tuple[datetime.datetime, dict]] = []
    for ev in evs:
        if str(ev.get("type") or "") not in atypes:
            continue
        dt = _parse_iso_utc(str(ev.get("ts") or ""))
        if dt is None:
            continue
        matched.append((dt, ev))
    matched.sort(key=lambda pair: pair[0])

    window_events = [(dt, ev) for dt, ev in matched if cutoff <= dt <= skew_horizon]
    window_count = len(window_events)
    window_limit = max(0, int(max_actions))
    breaker_open = window_count >= window_limit

    fp_norm = str(fingerprint or "").strip().lower()
    fp_count = 0
    if fp_norm:
        for _, ev in matched:
            ex = ev.get("extra") if isinstance(ev.get("extra"), dict) else {}
            ev_fp = str(ex.get("fingerprint") or "").strip().lower()
            if ev_fp == fp_norm:
                fp_count += 1
    fp_exhausted = bool(fp_norm and max_per_fingerprint > 0 and fp_count >= max_per_fingerprint)

    cooldown_active = False
    cooldown_remaining_s = 0
    if cooldown_minutes > 0 and matched:
        elig_dts = [dt for dt, _ in matched if dt <= skew_horizon]
        if elig_dts:
            last_dt = elig_dts[-1]
            elapsed_s = (now - last_dt).total_seconds()
            need_s = float(cooldown_minutes) * 60.0
            if elapsed_s < need_s:
                cooldown_active = True
                cooldown_remaining_s = int(math.ceil(need_s - max(0.0, elapsed_s)))

    blocked_reasons: list[str] = []
    if breaker_open:
        blocked_reasons.append(f"circuit_breaker_open ({window_count}/{window_limit} actions in {window_minutes}m)")
    if fp_exhausted:
        blocked_reasons.append(f"attempt_cap_reached ({fp_count}/{max_per_fingerprint} for fingerprint {fp_norm})")
    if cooldown_active:
        blocked_reasons.append(f"cooldown_active ({cooldown_remaining_s}s remaining of {cooldown_minutes}m)")

    return {
        "allowed": not blocked_reasons,
        "breaker_open": breaker_open,
        "window_count": window_count,
        "window_limit": window_limit,
        "window_minutes": int(window_minutes),
        "fingerprint": fp_norm,
        "fingerprint_count": fp_count,
        "fingerprint_limit": int(max_per_fingerprint),
        "fingerprint_exhausted": fp_exhausted,
        "cooldown_active": cooldown_active,
        "cooldown_remaining_s": cooldown_remaining_s,
        "blocked_reasons": blocked_reasons,
    }

def format_a2_escalation(
    project: str,
    what: str,
    impact: str,
    done_so_far: str,
    need: str,
    *,
    since_hhmm: str = "",
) -> str:
    """Format a secret-redacted single-line A2 [ESCALATION] message per docs/OPERATIONS.md §6.3."""
    def _one(s: str) -> str:
        clean = str(s or "").replace("\x00", "")
        return _UNICODE_NL_RE.sub(" ", defang_untrusted(redact_secrets(clean))).strip()
    hhmm = _one(since_hhmm) or datetime.datetime.now(datetime.timezone.utc).strftime("%H:%M UTC")
    return (
        f"[ESCALATION] {_one(project) or 'repo'}: {_one(what)} since {hhmm}. "
        f"Impact: {_one(impact)}. Done so far: {_one(done_so_far)}. Need: {_one(need)}."
    )

def summarize_heal_state(
    *,
    base_ref: str = "",
    events_dir: Path | None = None,
    since_days: float = 7.0,
) -> dict:
    """Summarize CI/Prod self-healing policy modes, recent recovery counts, open breakers, and active packets/incidents."""
    pol, pol_errs, pol_src = load_heal_policy(base_ref=base_ref)
    ci_cfg = pol["ci_healing"]
    pr_cfg = pol["prod_healing"]
    use_ref_files = bool(events_dir is None and base_ref and ref_exists(base_ref) and rev_sha(base_ref) != rev_sha("HEAD"))
    evs = load_events(since_days=since_days, ref=("" if events_dir is not None else base_ref), include_local_log=False, events_dir=events_dir)
    local_ev_dir = Path("verify/events")
    merge_local_heal = bool(
        events_dir is None
        and not use_ref_files
        and base_ref
        and (
            (local_ev_dir / "ci-heal.jsonl").is_file()
            or (local_ev_dir / "prod-heal.jsonl").is_file()
        )
    )
    if merge_local_heal:
        seen_ids = {str(e.get("id") or "") for e in evs if e.get("id")}
        for lev in load_events(since_days=since_days, ref="", include_local_log=False, events_dir=local_ev_dir):
            lid = str(lev.get("id") or "")
            if lid and lid in seen_ids:
                continue
            if lid:
                seen_ids.add(lid)
            evs.append(lev)
    ci_reruns = ci_fixes = ci_reverts = ci_escalations = 0
    prod_mitigations = prod_escalations = 0
    blocked_shas: list[str] = []
    for ev in evs:
        et = str(ev.get("type") or "")
        if et == "ci_rerun":
            ci_reruns += 1
        elif et in ("ci_healed", "ci_repair_packet", "ci_rebased"):
            ci_fixes += 1
        elif et == "ci_revert":
            ci_reverts += 1
        elif et == "ci_escalation":
            ci_escalations += 1
        elif et == "prod_mitigation":
            prod_mitigations += 1
            ex = ev.get("extra") if isinstance(ev.get("extra"), dict) else {}
            bsha = str(ex.get("blocked_sha") or ev.get("sha") or "").strip()
            if bsha and bsha not in blocked_shas:
                blocked_shas.append(bsha)
        elif et == "prod_escalation":
            prod_escalations += 1
    ci_brk = eval_circuit_breaker(
        "ci-heal",
        window_minutes=ci_cfg["breaker"]["window_minutes"],
        max_actions=ci_cfg["breaker"]["max_actions"],
        action_types=("ci_rerun", "ci_healed", "ci_revert", "ci_rebased"),
        ref=("" if events_dir is not None else base_ref),
        events_dir=events_dir,
    )
    pr_brk = eval_circuit_breaker(
        "prod-heal",
        window_minutes=pr_cfg["breaker"]["window_minutes"],
        max_actions=pr_cfg["breaker"]["max_mitigations"],
        action_types=("prod_mitigation",),
        cooldown_minutes=pr_cfg["cooldown_minutes"],
        ref=("" if events_dir is not None else base_ref),
        events_dir=events_dir,
    )
    if merge_local_heal:
        if (local_ev_dir / "ci-heal.jsonl").is_file():
            ci_loc = eval_circuit_breaker(
                "ci-heal",
                window_minutes=ci_cfg["breaker"]["window_minutes"],
                max_actions=ci_cfg["breaker"]["max_actions"],
                action_types=("ci_rerun", "ci_healed", "ci_revert", "ci_rebased"),
                events_dir=local_ev_dir,
            )
            ci_brk["breaker_open"] = bool(ci_brk["breaker_open"] or ci_loc["breaker_open"])
        if (local_ev_dir / "prod-heal.jsonl").is_file():
            pr_loc = eval_circuit_breaker(
                "prod-heal",
                window_minutes=pr_cfg["breaker"]["window_minutes"],
                max_actions=pr_cfg["breaker"]["max_mitigations"],
                action_types=("prod_mitigation",),
                cooldown_minutes=pr_cfg["cooldown_minutes"],
                events_dir=local_ev_dir,
            )
            pr_brk["breaker_open"] = bool(pr_brk["breaker_open"] or pr_loc["breaker_open"])
            pr_brk["cooldown_active"] = bool(pr_brk["cooldown_active"] or pr_loc["cooldown_active"])
    if use_ref_files:
        repair_packets: list[str] = []
        incidents: list[str] = []
        ls = subprocess.run(
            ["git", "-c", "core.quotepath=false", "ls-tree", "-r", "--name-only", "-z", base_ref, "handoffs/", "verify/incidents/"],
            capture_output=True,
        )
        if ls.returncode == 0:
            for raw in ls.stdout.split(b"\0"):
                if not raw:
                    continue
                p = raw.decode("utf-8", errors="replace")
                if re.fullmatch(r"handoffs/ci-heal-[^/]+\.md", p):
                    repair_packets.append(p)
                elif re.fullmatch(r"verify/incidents/INC-[^/]+\.md", p):
                    incidents.append(p)
            repair_packets.sort()
            incidents.sort()
    else:
        repair_packets = sorted(p.as_posix() for p in Path("handoffs").glob("ci-heal-*.md")) if Path("handoffs").is_dir() else []
        incidents = sorted(p.as_posix() for p in Path("verify/incidents").glob("INC-*.md")) if Path("verify/incidents").is_dir() else []
    return {
        "policy_source": pol_src,
        "policy_errors": pol_errs,
        "ci_mode": ci_cfg["mode"],
        "prod_mode": pr_cfg["mode"],
        "ci_reruns": ci_reruns,
        "ci_fixes": ci_fixes,
        "ci_reverts": ci_reverts,
        "ci_escalations": ci_escalations,
        "ci_breaker_open": ci_brk["breaker_open"],
        "prod_mitigations": prod_mitigations,
        "prod_escalations": prod_escalations,
        "prod_breaker_open": pr_brk["breaker_open"],
        "prod_cooldown_active": pr_brk["cooldown_active"],
        "blocked_shas": blocked_shas,
        "open_repair_packets": repair_packets,
        "incidents": incidents,
    }

# ---------------------------------------------------------------------------
# Lazy PEP 562 re-exports from focused sub-modules (keeps `import _smort_lib as S`
# 100% stable without eager-import startup overhead or circular-import failures)
# ---------------------------------------------------------------------------
_LAZY_EXPORTS: dict[str, str] = {
    "_is_dep_manifest": "_smort_deps",
    "_parse_pep508_name": "_smort_deps",
    "_strip_jsonc": "_smort_deps",
    "_strip_toml_comment": "_smort_deps",
    "_scan_toml_array_strings": "_smort_deps",
    "_bracket_delta_outside_strings": "_smort_deps",
    "_parse_pyproject_fallback": "_smort_deps",
    "_parse_cargo_fallback": "_smort_deps",
    "_extract_manifest_deps": "_smort_deps",
    "detect_new_runtime_deps": "_smort_deps",
    "_derived_rollup_status": "_smort_truth",
    "compute_dynamic_progress": "_smort_truth",
    "check_contract_invalidation": "_smort_truth",
    "check_flaky_quarantine": "_smort_truth",
    "_classify_spdx_token": "_smort_truth",
    "detect_spdx_license": "_smort_truth",
    "_list_all_verify_notes": "_smort_truth",
    "_split_map_paths": "_smort_truth",
    "_collect_open_findings_summary": "_smort_truth",
    "_collect_audit_domain_gaps": "_smort_truth",
    "compute_constituent_freshness": "_smort_truth",
    "git_ls_tree_has": "_smort_truth",
    "build_codebase_appendix": "_smort_truth",
    "render_codebase_appendix_md": "_smort_truth",
}


def __getattr__(name: str):
    mod_name = _LAZY_EXPORTS.get(name)
    if mod_name is None:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    self_dir = str(Path(__file__).resolve().parent)
    if self_dir not in sys.path:
        sys.path.insert(0, self_dir)
    import importlib
    mod = importlib.import_module(mod_name)
    val = getattr(mod, name)
    globals()[name] = val
    return val


def __dir__() -> list[str]:
    return sorted(set(globals()) | set(_LAZY_EXPORTS))


def _resolve_lazy(name: str):
    val = globals().get(name)
    if val is not None:
        return val
    return __getattr__(name)


def main():
    import argparse
    ap = argparse.ArgumentParser(description="smort shared helper CLI")
    ap.add_argument("--resolve-base", nargs="?", const="", default=None, help="Resolve integration base ref")
    ap.add_argument("--resolve-main", action="store_true", help="Resolve main/master ref")
    ap.add_argument("--base", default="", help="Optional base ref for --a1-sensitive / --gate-policy / --run-ac / --check-flaky")
    ap.add_argument("--head", default="HEAD", help="Optional head ref for --check-immutable")
    ap.add_argument("--a1-sensitive", action="store_true", help="Print effective comma-separated A1 sensitive path patterns")
    ap.add_argument("--code-hash", nargs="?", const="HEAD", default=None, help="Compute tamper-evident SHA-256 code-tree hash for ref")
    ap.add_argument("--code-lines", default=None, help="Print changed non-doc/non-lockfile code lines vs <base>")
    ap.add_argument("--check-immutable", default=None, help="Print immutable/policy files modified vs <base> (to --head)")
    ap.add_argument("--gate-meta", nargs="?", const="", default=None, help="Single-pass base/numstat/immutable preflight for gate")
    ap.add_argument("--with-sens", action="store_true", help="Include A1 sensitive file count in --gate-meta")
    ap.add_argument("--review-files", default=None, help="JSON review file list with exclusion reasons vs <base>")
    ap.add_argument("--review-diff", default=None, help="Review diff vs <base> (no textconv, excluded paths omitted)")
    ap.add_argument("--gate-policy", default=None, help="Print JSON GatePolicy for task ID (or '' for repo-level) vs --base")
    ap.add_argument("--run-ac", default=None, help="Run auto Acceptance checks for task ID (authoritative on --base when given) and print JSON results")
    ap.add_argument("--check-flaky", action="store_true", help="Validate verify/flaky.json quarantine ledger vs --base")
    ap.add_argument("--heal-policy", action="store_true", help="Validate & print verify/heal-policy.json vs --base")
    ap.add_argument("--log-event", default=None, help="Append JSON event payload (JSON string) into verify/events/ (or --events-dir)")
    ap.add_argument("--events-dir", default="", help="Optional target directory for --log-event (e.g. verify/logs)")
    ap.add_argument("--progress", action="store_true", help="Print JSON dynamic progress rollup")
    ap.add_argument("--appendix", action="store_true", help="Print JSON Living Codebase Appendix (freshness truth overlay + symbols)")
    ap.add_argument("--offline", action="store_true", help="Offline mode for --progress / --appendix")
    args = ap.parse_args()
    if args.check_flaky:
        active_q, q_errs = _resolve_lazy("check_flaky_quarantine")("verify/flaky.json", base_ref=args.base)
        print(json.dumps({"ok": not q_errs, "active": len(active_q), "entries": active_q, "errors": q_errs}, indent=2))
        sys.exit(1 if q_errs else 0)
    if args.heal_policy:
        pol, p_errs, p_src = load_heal_policy(base_ref=args.base)
        print(json.dumps({"ok": not p_errs, "source": p_src, "errors": p_errs, "policy": pol}, indent=2))
        sys.exit(1 if p_errs else 0)
    if args.gate_policy is not None:
        base_r = args.base
        if not base_r:
            try:
                base_r = resolve_base_ref("")
            except ValueError:
                base_r = ""
        tid_arg = args.gate_policy.strip()
        fm_p, txt_p = {}, ""
        if tid_arg:
            _, fm_p, txt_p = read_task_on_ref(base_r, tid_arg) if base_r else ("", {}, "")
            if not txt_p:
                tf = find_task_file(tid_arg)
                if tf and tf.is_file():
                    txt_p = tf.read_text(encoding="utf-8", errors="replace")
                    if not fm_p:
                        fm_p = parse_fm(txt_p)
        print(json.dumps(resolve_gate_policy(fm_p, base_ref=base_r, head_ref="HEAD", task_text=txt_p), indent=2))
        return
    if args.run_ac is not None:
        tid_arg = args.run_ac.strip()
        task_txt = ""
        if args.base:
            if not ref_exists(args.base):
                print(json.dumps({"ok": False, "error": f"invalid base ref '{args.base}'", "results": []}, indent=2))
                sys.exit(2)
            _, _, task_txt = read_task_on_ref(args.base, tid_arg)
            if not task_txt:
                print(json.dumps({"ok": False, "error": f"task '{tid_arg}' not found on authoritative base '{args.base}'", "results": []}, indent=2))
                sys.exit(2)
        else:
            tf = find_task_file(tid_arg)
            if not tf or not tf.is_file():
                print(json.dumps({"ok": False, "error": f"task '{tid_arg}' not found", "results": []}, indent=2))
                sys.exit(2)
            task_txt = tf.read_text(encoding="utf-8", errors="replace")
        res_ac = run_acceptance_checks(task_txt)
        ok_ac = all(r.get("passed", False) for r in res_ac)
        print(json.dumps({"ok": ok_ac, "results": res_ac}, indent=2))
        sys.exit(0 if ok_ac else 1)
    if args.log_event is not None:
        try:
            ev_in = json.loads(args.log_event)
            if not isinstance(ev_in, dict) or not ev_in.get("type"):
                raise ValueError("event JSON must be an object with 'type'")
        except Exception as exc:
            print(f"ERROR: {exc}", file=sys.stderr)
            sys.exit(2)
        ev_type = str(ev_in.pop("type"))
        known = {"task", "agent", "lane", "branch", "sha", "ok", "rc", "reason", "metrics", "ref", "extra", "shard", "wall_s", "tokens_in", "tokens_out", "cost_usd"}
        kw = {k: v for k, v in ev_in.items() if k in known}
        if args.events_dir:
            kw["events_dir"] = Path(args.events_dir)
        saved = append_event(ev_type, **kw)
        print(json.dumps(saved or {}, indent=2))
        return
    if args.progress:
        print(json.dumps(_resolve_lazy("compute_dynamic_progress")(args.base, live=True, offline=args.offline), indent=2))
        return
    if args.appendix:
        print(json.dumps(_resolve_lazy("build_codebase_appendix")(args.base, offline=args.offline), indent=2))
        return
    if args.review_files is not None:
        rows, err = review_file_list(args.review_files, "HEAD")
        if err:
            print(f"ERROR: {err}", file=sys.stderr)
            sys.exit(2)
        print(json.dumps(rows, indent=2))
        return
    if args.review_diff is not None:
        text, err = git_review_diff(args.review_diff, "HEAD")
        if err:
            print(f"ERROR: {err}", file=sys.stderr)
            sys.exit(2)
        sys.stdout.write(text if text.endswith("\n") or not text else text + "\n")
        return
    if args.gate_meta is not None:
        try:
            _gate_meta(args.gate_meta, compute_sens=args.with_sens)
        except ValueError as exc:
            print(f"ERROR: {exc}", file=sys.stderr)
            sys.exit(2)
        return
    if args.resolve_main:
        ref = resolve_main_ref()
        if not ref:
            sys.exit(2)
        print(ref)
        return
    if args.a1_sensitive:
        print(",".join(load_a1_sensitive_paths(base_ref=args.base)))
        return
    if args.code_lines is not None:
        try:
            print(code_diff_lines(args.code_lines, "HEAD"))
        except ValueError as exc:
            print(f"ERROR: {exc}", file=sys.stderr)
            sys.exit(2)
        return
    if args.check_immutable is not None:
        names, err = git_diff_names(args.check_immutable, args.head)
        if err:
            print(f"ERROR: {err}", file=sys.stderr)
            sys.exit(2)
        for p in names:
            if is_policy_or_immutable(p, base_ref=args.check_immutable):
                print(p)
        return
    if args.code_hash is not None:
        try:
            print(compute_code_tree_hash(args.code_hash))
        except ValueError as exc:
            print(f"ERROR: {exc}", file=sys.stderr)
            sys.exit(2)
        return
    if args.resolve_base is not None:
        try:
            print(resolve_base_ref(args.resolve_base))
        except ValueError as exc:
            print(f"ERROR: {exc}", file=sys.stderr)
            sys.exit(2)
        return
    ap.print_help()

if __name__ == "__main__":
    main()
