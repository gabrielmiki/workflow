"""Cross-family PR review for ``/ticket-pr-review``: the mechanical part, so judgement is never
trusted for what a script can do.

A model from another family reviews the PR head once; the implementer judges each finding.

* ``review``   check out the exact head SHA in a throwaway worktree, run the configured reviewer
  (``[review] command``, read-only) against ``.harness/review/review-schema.json``, validate the
  output, scan it for secrets and configured personal-data patterns, publish ONE comment-only
  review. Never approves, never requests changes.
* ``shadow``   optional (``[review.shadow] enabled``): the vendored six-lens ``pr-review`` skill over
  the same frozen head, read-only, publishing nothing. Its findings go to the receipt under
  ``shadow``; the implementer judges each one in the dispositions file. A blocked shadow is
  recorded and never blocks the ticket.
* ``dispose``  validate the per-finding dispositions (``fixed`` · ``rejected_with_evidence`` ·
  ``escalated``), enforce the escalation rules, post one summary comment.
* ``finalize`` after the human merged: verify the merge, set ``done``, release the ticket.
* ``show``     print the receipt.

Fail closed everywhere. A failed, invalid, incomplete or unavailable review is *blocked*, never
"no findings". A head that moved between review and publish means nothing is published. Every
comment carries a hidden ``<!-- harness-review:<sha>:<key> -->`` marker, and only markers posted
by the forge account itself count, so a restart finds what is already published and never posts
it twice. Everything the reviewer returns is untrusted data: scanned, neutralised, quoted, never
followed.

Forges: ``github`` (through ``gh``) and ``none`` (no PR host: the review is of the local branch
against the default branch, recorded in the state and printed, never posted).

The receipt lives in the ticket state under ``review``, written through ``state.record_review``.

Exit codes: 0 ok · 2 usage/state error · 3 review blocked · 4 paused for the human.
"""

from __future__ import annotations

import argparse
import datetime
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import proc
import signals
import state as state_mod

EXIT_OK, EXIT_USAGE, EXIT_BLOCKED, EXIT_NEEDS_USER = 0, 2, 3, 4
SEVERITIES = ("blocking", "major", "minor")
DISPOSITIONS = frozenset({"fixed", "rejected_with_evidence", "escalated"})
MIN_REJECTION_CHARS = 40
DEFAULTS = {"forge": "github", "model": "", "timeout": 1200, "attempts": 2,
            "always_escalate": ["security", "data_loss"], "scan_patterns": {}}
FORGES = ("github", "none")
LENSES = ("security", "requirements", "architecture", "test-coverage", "regression", "performance")
SHADOW_SEVERITIES = ("critical", "security", "major", "minor")
SHADOW_JUDGEMENTS = frozenset({"confirmed_new", "duplicate_of_primary", "not_reproduced"})
SHADOW_RUNTIMES = ("codex", "claude")
SHADOW_DEFAULTS = {"enabled": False, "command": "", "model": "", "runtime": "codex", "timeout": None,
                   "attempts": None, "min_confidence": 80, "node": "node", "builder_timeout": 300,
                   "lenses": {}, "sources": [], "layers": {}}

MARKER_RE = re.compile(r"<!-- harness-review:([0-9a-f]{40}):([A-Za-z0-9-]+) -->")
_COMMIT_RE = re.compile(r"^[0-9a-f]{7,40}$")
_PR_URL_RE = re.compile(r"^https://github\.com/([^/]+/[^/]+)/pull/\d+")
_HUNK_RE = re.compile(r"^@@ -\d+(?:,\d+)? \+(\d+)(?:,(\d+))? @@")

#: Credential shapes that must never reach a comment. Deliberately narrow and literal; people's
#: data is the project's ``[review] scan_patterns``.
SECRET_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("private key", re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----")),
    ("GitHub token", re.compile(r"\b(?:gh[pousr]_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{20,})")),
    ("AWS access key", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    ("Google API key", re.compile(r"\bAIza[0-9A-Za-z_-]{35}\b")),
    ("Slack token", re.compile(r"\bxox[abprs]-[A-Za-z0-9-]{10,}")),
    ("API secret key", re.compile(r"\bsk-[A-Za-z0-9_-]{20,}")),
    ("service-account JSON", re.compile(r"\"type\"\s*:\s*\"service_account\"")),
)
#: Environment never handed to the reviewer: no paid-API fallback, no forge write credential.
_ENV_DENY = re.compile(
    r"(TOKEN|SECRET|PASSWORD|PASSWD|CREDENTIAL|API_KEY|_KEY$|^GH_|^GITHUB_|^OPENAI_|^ANTHROPIC_)", re.I
)


class ReviewBlockedError(Exception):
    """The review cannot be trusted or completed. Never converted into 'no findings'."""


def _now() -> str:
    return datetime.datetime.now(datetime.UTC).isoformat(timespec="seconds")


def _marker(sha: str, key: str) -> str:
    return f"<!-- harness-review:{sha}:{key} -->"


def review_dir(cfg) -> Path:
    return cfg.root / ".harness" / "review"


def schema(cfg) -> dict:
    return json.loads((review_dir(cfg) / "review-schema.json").read_text(encoding="utf-8"))


def categories(cfg) -> list[str]:
    return schema(cfg)["properties"]["findings"]["items"]["properties"]["category"]["enum"]


def settings(cfg) -> dict:
    raw = {**DEFAULTS, **{k: v for k, v in (cfg.raw.get("review") or {}).items() if k != "shadow"}}
    if raw["forge"] not in FORGES:
        raise state_mod.StateError(f"review.forge must be one of {FORGES}")
    unknown = sorted(set(raw["always_escalate"]) - set(categories(cfg)))
    if unknown:
        raise state_mod.StateError(f"review.always_escalate has categories the schema lacks: {unknown}")
    return raw


def shadow_settings(cfg) -> dict:
    """``[review.shadow]``: the six-lens read-only shadow review. Off unless enabled."""
    base = settings(cfg)
    raw = {**SHADOW_DEFAULTS, **((cfg.raw.get("review") or {}).get("shadow") or {})}
    raw["model"] = raw["model"] or base["model"]
    raw["timeout"] = raw["timeout"] or base["timeout"]
    raw["attempts"] = raw["attempts"] or base["attempts"]
    if raw["runtime"] not in SHADOW_RUNTIMES:
        raise state_mod.StateError(f"review.shadow.runtime must be one of {SHADOW_RUNTIMES}")
    if not 0 <= int(raw["min_confidence"]) <= 100:
        raise state_mod.StateError("review.shadow.min_confidence must be 0..100")
    lenses = raw["lenses"]
    if not isinstance(lenses, dict) or set(lenses) - set(LENSES):
        raise state_mod.StateError(f"review.shadow.lenses: unknown lens {sorted(set(lenses) - set(LENSES))}; "
                                   f"lenses are {list(LENSES)}")
    rules = [(f"lenses.{lens}.{kind}.{rid}", rx) for lens, extra in lenses.items()
             for kind in ("paths", "hunks") for rid, rx in (extra.get(kind) or {}).items()]
    rules += [(f"layers.{name}", rx) for name, rx in raw["layers"].items()]
    for i, src in enumerate(raw["sources"]):
        if src.get("lens") not in (*LENSES, "all") or not src.get("source"):
            raise state_mod.StateError(f"review.shadow.sources[{i}] needs a lens (or 'all'), paths and source")
        rules.append((f"sources[{i}].paths", src.get("paths")))
    for where, rx in rules:
        try:
            re.compile(rx)
        except (re.error, TypeError) as exc:
            raise state_mod.StateError(f"review.shadow.{where}: invalid regex: {exc}") from None
    return raw


def lens_config(conf: dict) -> dict:
    """The builder's ``--lens-config`` document, from ``[review.shadow]``."""
    return {"lenses": {lens: {k: extra[k] for k in ("notes", "contract_sources", "paths", "hunks") if k in extra}
                       for lens, extra in conf["lenses"].items()},
            "sources": [{"lens": s["lens"], "paths": s["paths"], "source": s["source"]} for s in conf["sources"]],
            "layers": dict(conf["layers"])}


# ── pure helpers ──────────────────────────────────────────────────────────────────────


def commentable_lines(diff: str) -> dict[str, set[int]]:
    """New-side line numbers a forge accepts an inline comment on (added + context lines)."""
    lines: dict[str, set[int]] = {}
    path, new_line = None, 0
    for raw in diff.splitlines():
        if raw.startswith("diff --git "):
            path = None
            continue
        if raw.startswith("+++ "):
            target = raw[4:].strip()
            path = None if target == "/dev/null" else target.removeprefix("b/")
            if path is not None:
                lines.setdefault(path, set())
            continue
        if raw.startswith("--- "):
            continue
        hunk = _HUNK_RE.match(raw)
        if hunk:
            new_line = int(hunk.group(1))
            continue
        if path is None or not new_line:
            continue
        if raw.startswith(("+", " ")):
            lines[path].add(new_line)
            new_line += 1
    return lines


_TYPES = {"null": lambda v: v is None, "string": lambda v: isinstance(v, str),
          "boolean": lambda v: isinstance(v, bool), "object": lambda v: isinstance(v, dict),
          "array": lambda v: isinstance(v, list),
          "integer": lambda v: isinstance(v, int) and not isinstance(v, bool)}


def check(value, spec: dict, where: str, problems: list[str]) -> None:
    """The subset of JSON Schema that review-schema.json uses. Stdlib only, by design."""
    if "type" in spec:
        kinds = spec["type"] if isinstance(spec["type"], list) else [spec["type"]]
        if not any(_TYPES[k](value) for k in kinds):
            problems.append(f"{where}: expected {spec['type']}")
            return
    if "enum" in spec and value not in spec["enum"]:
        problems.append(f"{where}: {value!r} not in {spec['enum']}")
    if isinstance(value, str):
        if "pattern" in spec and not re.search(spec["pattern"], value):
            problems.append(f"{where}: does not match {spec['pattern']}")
        if len(value) < spec.get("minLength", 0):
            problems.append(f"{where}: too short")
        if "maxLength" in spec and len(value) > spec["maxLength"]:
            problems.append(f"{where}: too long")
    if _TYPES["integer"](value) and value < spec.get("minimum", value):
        problems.append(f"{where}: below minimum")
    if isinstance(value, list):
        if "maxItems" in spec and len(value) > spec["maxItems"]:
            problems.append(f"{where}: too many items")
        for idx, item in enumerate(value):
            check(item, spec.get("items", {}), f"{where}[{idx}]", problems)
    if isinstance(value, dict):
        props = spec.get("properties", {})
        problems += [f"{where}.{k}: missing" for k in spec.get("required", []) if k not in value]
        if spec.get("additionalProperties") is False:
            problems += [f"{where}.{k}: not allowed" for k in value if k not in props]
        for key, sub in props.items():
            if key in value:
                check(value[key], sub, f"{where}.{key}", problems)


def validate_output(cfg, data, head_sha: str) -> list[str]:
    """Every reason this reviewer output cannot be trusted; empty when it can."""
    problems: list[str] = []
    check(data, schema(cfg), "$", problems)
    if problems:
        return problems
    if data["reviewed_sha"] != head_sha:
        problems.append(f"reviewed_sha {data['reviewed_sha'][:12]} is not the PR head {head_sha[:12]}")
    if not data["review_complete"]:
        problems.append(f"reviewer reports an incomplete review: {data['incomplete_reason'] or 'no reason given'}")
    ids = [f["id"] for f in data["findings"]]
    if len(ids) != len(set(ids)):
        problems.append("duplicate finding ids")
    return problems


def _strings(obj) -> list[str]:
    if isinstance(obj, str):
        return [obj]
    if isinstance(obj, dict):
        return [s for v in obj.values() for s in _strings(v)]
    if isinstance(obj, list):
        return [s for v in obj for s in _strings(v)]
    return []


def scan(cfg, text: str) -> list[str]:
    """What in ``text`` must not be published. Names the kind, never echoes the value."""
    hits = [label for label, pattern in SECRET_PATTERNS if pattern.search(text)]
    for name, pattern in sorted(settings(cfg)["scan_patterns"].items()):
        if re.search(pattern, text):
            hits.append(f"personal data ({name})")
    return hits


def _neutralise(text: str) -> str:
    """Reviewer text is data: it may not forge markers, open HTML comments or @-mention anyone."""
    text = text.replace("<!--", "&lt;!--").replace("-->", "--&gt;")
    return re.sub(r"@(?=[A-Za-z0-9_-])", "@\u200b", text)


def _cell(text: str) -> str:
    return _neutralise(text).replace("|", "\\|").replace("\n", " ")


# ── forges (replaced wholesale in tests) ──────────────────────────────────────────────


class GitHubForge:
    """Everything that touches GitHub, through ``gh``. Only its own markers count."""

    name = "github"

    def __init__(self, cfg):
        self.cfg = cfg

    def _gh(self, *args: str, stdin: str | None = None) -> str:
        if shutil.which("gh") is None:
            raise ReviewBlockedError("gh is not installed")
        try:
            res = subprocess.run(["gh", *args], input=stdin or "", capture_output=True, text=True,  # noqa: S603,S607
                                 timeout=120, cwd=self.cfg.root, check=False)
        except subprocess.TimeoutExpired as exc:
            raise ReviewBlockedError(f"gh {' '.join(args[:2])} timed out") from exc
        if res.returncode != 0:
            raise ReviewBlockedError(f"gh {' '.join(args[:2])} failed: {(res.stderr or '').strip()[:300]}")
        return res.stdout

    def _json(self, *args: str, stdin: str | None = None):
        try:
            return json.loads(self._gh(*args, stdin=stdin))
        except json.JSONDecodeError as exc:
            raise ReviewBlockedError(f"gh {' '.join(args[:2])} returned non-JSON output") from exc

    def _list(self, endpoint: str) -> list[dict]:
        return [item for page in self._json("api", "--paginate", "--slurp", endpoint) for item in page]

    def view(self, pr: int) -> dict:
        view = self._json("pr", "view", str(pr), "--json",
                          "number,url,state,isDraft,baseRefOid,headRefOid,headRefName,mergeCommit")
        match = _PR_URL_RE.match(view.get("url") or "")
        if not match:
            raise ReviewBlockedError(f"cannot tell the repository from PR url {view.get('url')!r}")
        return {**view, "repo": match.group(1)}

    def diff(self, pr: int, view: dict) -> str:
        return self._gh("pr", "diff", str(pr))

    def merged(self, receipt: dict) -> tuple[bool, str | None]:
        view = self.view(receipt["pr"])
        return view.get("state") == "MERGED", (view.get("mergeCommit") or {}).get("oid")

    def _viewer(self) -> str:
        login = (self._json("api", "user") or {}).get("login")
        if not login:
            raise ReviewBlockedError("cannot tell which GitHub account gh is authenticated as")
        return login

    def find_review(self, receipt: dict) -> tuple[int, dict[str, int]] | None:
        repo, pr, sha = receipt["repo"], receipt["pr"], receipt["reviewed_sha"]
        login, summary = self._viewer(), _marker(sha, "summary")
        mine = lambda item: ((item.get("user") or {}).get("login")) == login  # noqa: E731
        review_id = next((r["id"] for r in self._list(f"repos/{repo}/pulls/{pr}/reviews")
                          if mine(r) and summary in (r.get("body") or "")), None)
        if review_id is None:
            return None
        ids: dict[str, int] = {}
        for comment in self._list(f"repos/{repo}/pulls/{pr}/comments"):
            if mine(comment) and comment.get("pull_request_review_id") == review_id:
                for marker_sha, key in MARKER_RE.findall(comment.get("body") or ""):
                    if marker_sha == sha:
                        ids[key] = comment["id"]
        return review_id, ids

    def post_review(self, receipt: dict, body: str, comments: list[dict]) -> int:
        payload = {"commit_id": receipt["reviewed_sha"], "event": "COMMENT", "body": body, "comments": comments}
        return self._json("api", "-X", "POST", f"repos/{receipt['repo']}/pulls/{receipt['pr']}/reviews",
                          "--input", "-", stdin=json.dumps(payload))["id"]

    def find_comment(self, receipt: dict, marker: str) -> int | None:
        login = self._viewer()
        return next((c["id"] for c in self._list(f"repos/{receipt['repo']}/issues/{receipt['pr']}/comments")
                     if ((c.get("user") or {}).get("login")) == login and marker in (c.get("body") or "")), None)

    def post_comment(self, receipt: dict, body: str) -> int:
        return self._json("api", "-X", "POST", f"repos/{receipt['repo']}/issues/{receipt['pr']}/comments",
                          "--input", "-", stdin=json.dumps({"body": body}))["id"]


class LocalForge:
    """No PR host: the branch against the default branch; nothing is posted anywhere."""

    name = "none"

    def __init__(self, cfg):
        self.cfg = cfg

    def _git(self, *args: str) -> str:
        rc, out = proc.git(self.cfg.root, *args)
        if rc != 0:
            raise ReviewBlockedError(f"git {' '.join(args[:2])} failed: {out.strip()[:300]}")
        return out.strip()

    def view(self, pr: int) -> dict:
        import scopecheck

        target = scopecheck.default_base(self.cfg)
        head = self._git("rev-parse", "HEAD")
        base = self._git("merge-base", target, "HEAD")
        branch = self._git("rev-parse", "--abbrev-ref", "HEAD")
        return {"number": pr, "url": "", "repo": "local", "state": "OPEN",
                "baseRefOid": base, "headRefOid": head, "headRefName": branch}

    def merged(self, receipt: dict) -> tuple[bool, str | None]:
        """Merged when the final head is contained in the default branch."""
        import scopecheck

        target = scopecheck.default_base(self.cfg)
        head = receipt.get("final_head") or receipt["reviewed_sha"]
        if proc.git(self.cfg.root, "merge-base", "--is-ancestor", head, target)[0] != 0:
            return False, None
        return True, self._git("rev-parse", target)

    def diff(self, pr: int, view: dict) -> str:
        return self._git("diff", f"{view['baseRefOid']}...{view['headRefOid']}") + "\n"

    def find_review(self, receipt: dict):
        return None

    def post_review(self, receipt: dict, body: str, comments: list[dict]) -> str:
        print(body)
        return "local"

    def find_comment(self, receipt: dict, marker: str):
        return None

    def post_comment(self, receipt: dict, body: str) -> str:
        print(body)
        return "local"


FORGE_CLASSES = {"github": GitHubForge, "none": LocalForge}


def forge_for(cfg):
    return FORGE_CLASSES[settings(cfg)["forge"]](cfg)


# ── the review ────────────────────────────────────────────────────────────────────────


def _checkout(cfg, sha: str) -> Path:
    """A clean, detached worktree at exactly ``sha``, outside the repository."""
    worktree = Path(tempfile.mkdtemp(prefix="harness-review-")) / "head"
    proc.git(cfg.root, "fetch", "--quiet", "origin", sha)  # best effort: the sha may be local already
    rc, out = proc.git(cfg.root, "worktree", "add", "--detach", str(worktree), sha)
    if rc != 0:
        shutil.rmtree(worktree.parent, ignore_errors=True)
        raise ReviewBlockedError(f"cannot check out {sha[:12]}: {out.strip()[:300]}")
    return worktree


def _cleanup(cfg, worktree: Path) -> None:
    proc.git(cfg.root, "worktree", "remove", "--force", str(worktree))
    shutil.rmtree(worktree.parent, ignore_errors=True)


def _reviewer_env() -> dict[str, str]:
    return {k: v for k, v in os.environ.items() if not _ENV_DENY.search(k)}


def render_prompt(cfg, pr: int, base: str, head: str) -> str:
    text = (review_dir(cfg) / "reviewer-prompt.md").read_text(encoding="utf-8")
    return proc.fill(text, project=cfg.name, pr_number=str(pr), base_sha=base, head_sha=head)


def run_reviewer(cfg, worktree: Path, prompt: str, head_sha: str, *, conf: dict | None = None,
                 schema_name: str = "review-schema.json", validate=None, extra: dict | None = None) -> dict:
    conf = conf or settings(cfg)
    validate = validate or (lambda data, sha: validate_output(cfg, data, sha))
    if not conf.get("command"):
        raise ReviewBlockedError("the reviewer command is not configured: the review cannot run")
    errors: list[str] = []
    for attempt in range(1, int(conf["attempts"]) + 1):
        out = worktree.parent / f"review-out-{attempt}.json"
        command = proc.fill(conf["command"], model=conf["model"],
                            schema=proc.quote([review_dir(cfg) / schema_name]),
                            output=proc.quote([out]), worktree=proc.quote([worktree]), **(extra or {}))
        try:
            res = subprocess.run(command, shell=True, input=prompt, capture_output=True, text=True,  # noqa: S602
                                 timeout=conf["timeout"], cwd=worktree, env=_reviewer_env(), check=False)
        except subprocess.TimeoutExpired:
            errors.append(f"attempt {attempt}: timed out after {conf['timeout']}s")
            continue
        if res.returncode != 0:
            errors.append(f"attempt {attempt}: reviewer exited {res.returncode}")
            continue
        raw = out.read_text(encoding="utf-8") if "{output}" in conf["command"] and out.is_file() else (
            res.stdout if "{output}" not in conf["command"] else None)
        if raw is None:
            errors.append(f"attempt {attempt}: reviewer wrote no output")
            continue
        try:
            data = json.loads(raw)
        except json.JSONDecodeError:
            errors.append(f"attempt {attempt}: output is not JSON")
            continue
        problems = validate(data, head_sha)
        if problems:
            errors.append(f"attempt {attempt}: invalid output ({'; '.join(problems[:3])})")
            continue
        return data
    raise ReviewBlockedError("reviewer unavailable or untrustworthy: " + " | ".join(errors))


def read_input(path: Path) -> str:
    """A ``--file``/``--ac-file`` value; ``-`` is stdin, so an armed run needs no file to write."""
    return sys.stdin.read() if str(path) == "-" else Path(path).read_text(encoding="utf-8")


def fresh_review(cfg, forge, pr: int, view: dict, ac_file: Path | None) -> dict:
    head, base = view["headRefOid"], view["baseRefOid"]
    diff = forge.diff(pr, view)
    worktree = _checkout(cfg, head)
    try:
        inputs = worktree / ".review"
        inputs.mkdir(exist_ok=True)
        (inputs / "diff.patch").write_text(diff, encoding="utf-8")
        ac_text = (read_input(ac_file) if ac_file is not None
                   else "Acceptance criteria were not provided. Review for correctness against the diff.\n")
        (inputs / "ac.md").write_text(ac_text, encoding="utf-8")
        focus = cfg.root / ".harness" / "checklists" / "review-focus.md"
        (inputs / "focus.md").write_text(focus.read_text(encoding="utf-8") if focus.is_file()
                                         else "No project invariants are declared.\n", encoding="utf-8")
        data = run_reviewer(cfg, worktree, render_prompt(cfg, pr, base, head), head)
    finally:
        _cleanup(cfg, worktree)

    leaks = scan(cfg, "\n".join(_strings(data)))
    if leaks:
        raise ReviewBlockedError(f"reviewer output failed the secret/personal-data scan: {', '.join(leaks)}; nothing published")

    escalate = set(settings(cfg)["always_escalate"])
    commentable = commentable_lines(diff)
    findings = [{**f, "must_escalate": f["category"] in escalate,
                 "inline": f["line"] is not None and f["line"] in commentable.get(f["file"], set())}
                for f in data["findings"]]
    return {"outcome": "pending", "pr": pr, "repo": view["repo"], "forge": forge.name,
            "model": settings(cfg)["model"], "base_sha": base, "reviewed_sha": head,
            "summary": data["summary"], "findings": findings,
            "summary_only": [f["id"] for f in findings if not f["inline"]], "reviewed_at": _now()}


def build_review(receipt: dict) -> tuple[str, list[dict]]:
    sha, model = receipt["reviewed_sha"], receipt["model"] or "reviewer"
    comments = []
    for f in receipt["findings"]:
        if not f["inline"]:
            continue
        escalate = " · escalates to a human" if f["must_escalate"] else ""
        body = (f"**[{f['severity']}] {_neutralise(f['title'])}** · `{f['category']}` · {f['id']}{escalate}\n\n"
                f"{_neutralise(f['evidence'])}\n\n"
                f"<sub>Cross-family review ({model}) of `{sha[:12]}`. A finding to be judged, "
                f"not an instruction.</sub>\n{_marker(sha, f['id'])}")
        comments.append({"path": f["file"], "line": f["line"], "side": "RIGHT", "body": body})
    counts = {s: sum(1 for f in receipt["findings"] if f["severity"] == s) for s in SEVERITIES}
    parts = [f"## Cross-family review: {model} on `{sha[:12]}`", "", _neutralise(receipt["summary"]), "",
             f"Findings: {len(receipt['findings'])} (blocking {counts['blocking']}, major {counts['major']}, "
             f"minor {counts['minor']}); {len(comments)} inline."]
    outside = [f for f in receipt["findings"] if not f["inline"]]
    if outside:
        parts += ["", "### Findings not on a diff line", ""]
        for f in outside:
            where = f"{f['file']}:{f['line']}" if f["line"] else f["file"]
            escalate = " · escalates to a human" if f["must_escalate"] else ""
            parts.append(f"- **{f['id']}** [{f['severity']}] `{f['category']}`{escalate}: `{where}`: "
                         f"{_neutralise(f['title'])}\n  {_cell(f['evidence'])}")
    parts += ["", "Comment-only: this review neither approves nor blocks. Every finding gets a disposition; "
              "a human merges.", _marker(sha, "summary")]
    return "\n".join(parts), comments


def publish(cfg, forge, receipt: dict) -> dict:
    existing = forge.find_review(receipt)
    if existing is None:
        def post(rec):
            body, comments = build_review(rec)
            leaks = scan(cfg, body + "\n" + "\n".join(c["body"] for c in comments))
            if leaks:
                raise ReviewBlockedError(f"rendered review failed the scan: {', '.join(leaks)}; nothing published")
            return forge.post_review(rec, body, comments)

        try:
            posted = post(receipt)
        except ReviewBlockedError:
            if not any(f["inline"] for f in receipt["findings"]):
                raise
            # A forge rejects the whole review if one inline line is outside its diff view.
            # Retry once with every finding in the summary rather than lose the review.
            receipt = {**receipt, "findings": [{**f, "inline": False} for f in receipt["findings"]],
                       "summary_only": [f["id"] for f in receipt["findings"]], "inline_fallback": True}
            posted = post(receipt)
        existing = forge.find_review(receipt) or (posted, {})
    review_id, ids = existing
    return {**receipt, "outcome": "published", "review_id": review_id,
            "comment_ids": {k: v for k, v in ids.items() if k.startswith("F-")}, "published_at": _now()}


def _require_in_review(cfg, ticket: str) -> dict:
    st = state_mod.read(cfg, ticket)
    if st is None:
        raise state_mod.StateError(f"no state for {ticket}")
    if st.get("status") != "in_review":
        raise state_mod.StateError(f"{ticket} is {st.get('status')!r}; /ticket-pr-review runs only on a "
                                   "ticket in_review (PR open, gates green)")
    return st


def review(cfg, ticket: str, pr: int, ac_file: Path | None = None) -> int:
    st = _require_in_review(cfg, ticket)
    prior = st.get("review") or {}
    forge = forge_for(cfg)
    head = None
    try:
        view = forge.view(pr)
        head = view["headRefOid"]
        if view.get("state") != "OPEN":
            raise ReviewBlockedError(f"PR #{pr} is {view.get('state')}, not OPEN")
        if prior.get("outcome") == "published" and prior.get("pr") == pr:
            # One review per ticket. Re-running after corrections never reviews again.
            print(f"already reviewed: PR #{pr} at {prior['reviewed_sha'][:12]} (review {prior.get('review_id')})")
            return EXIT_OK
        if prior.get("outcome") == "pending" and prior.get("pr") == pr and prior.get("reviewed_sha") == head:
            receipt = prior
        else:
            receipt = fresh_review(cfg, forge, pr, view, ac_file)
            state_mod.record_review(cfg, ticket, receipt)
        now_head = forge.view(pr)["headRefOid"]
        if now_head != head:
            raise ReviewBlockedError(f"PR head moved from {head[:12]} to {now_head[:12]} during review; "
                                     "nothing published; re-run")
        receipt = publish(cfg, forge, receipt)
        state_mod.record_review(cfg, ticket, receipt)
    except ReviewBlockedError as exc:
        state_mod.record_review(cfg, ticket, {"outcome": "blocked", "pr": pr, "reviewed_sha": head,
                                              "reason": str(exc), "at": _now()})
        signals.emit(cfg, "review_verdict", ticket, phase="pr-review",
                     detail={"outcome": "blocked", "pr": pr, "sha": head or "", "reason": str(exc)})
        print(f"BLOCKED: {exc}", file=sys.stderr)
        return EXIT_BLOCKED

    findings = receipt["findings"]
    signals.emit(cfg, "review_verdict", ticket, phase="pr-review", detail={
        "outcome": "published", "pr": pr, "sha": receipt["reviewed_sha"], "model": receipt["model"],
        "findings": len(findings), "by_severity": {s: sum(1 for f in findings if f["severity"] == s) for s in SEVERITIES},
        "must_escalate": sum(1 for f in findings if f["must_escalate"]), "summary_only": len(receipt["summary_only"])})
    print(f"published review {receipt['review_id']} on PR #{pr} at {receipt['reviewed_sha'][:12]}: "
          f"{len(findings)} finding(s). Read them with: h review show {ticket}")
    return EXIT_OK


# ── shadow: the six-lens read-only review ─────────────────────────────────────────────


def validate_shadow(cfg, data, head_sha: str, min_confidence: int) -> list[str]:
    """Every reason the shadow output cannot be trusted; empty when it can."""
    problems: list[str] = []
    check(data, json.loads((review_dir(cfg) / "shadow-schema.json").read_text(encoding="utf-8")), "$", problems)
    if problems:
        return problems
    if data["reviewed_sha"] != head_sha:
        problems.append(f"reviewed_sha {data['reviewed_sha'][:12]} is not {head_sha[:12]}")
    if not data["review_complete"]:
        problems.append(f"incomplete shadow review: {data['incomplete_reason'] or 'no reason'}")
    lenses = sorted(entry["lens"] for entry in data["lenses"])
    if lenses != sorted(LENSES):
        problems.append(f"the six lenses must each report exactly once, got {lenses}")
    ids = [f["id"] for f in data["findings"]]
    if len(ids) != len(set(ids)):
        problems.append("duplicate shadow finding ids")
    low = [f["id"] for f in data["findings"] if f["confidence"] < min_confidence]
    if low:
        problems.append(f"findings below the {min_confidence}% floor: {', '.join(low)}")
    return problems


def skill_dir(cfg) -> Path:
    return cfg.root / ".claude" / "skills" / "pr-review"


def build_packets(cfg, conf: dict, workdir: Path, diff: str, base: str, head: str) -> Path:
    """Run the builder from this checkout's guarded skill copy, never the PR head's, on the diff."""
    import scopecheck

    evidence = workdir / "evidence"
    raw, lens_file = workdir / "pr.diff", workdir / "lens-config.json"
    raw.write_text(diff, encoding="utf-8")
    raw.chmod(0o600)
    lens_file.write_text(json.dumps(lens_config(conf), sort_keys=True), encoding="utf-8")
    argv = [conf["node"], str(skill_dir(cfg) / "scripts" / "build-evidence-packets.mjs"),
            "--diff", str(raw), "--output", str(evidence), "--branch", "pr-head", "--base", base,
            "--head", head, "--pr-body-sha256", "0" * 64, "--base-label", scopecheck.default_base(cfg),
            "--lens-config", str(lens_file)]
    focus = ".harness/checklists/review-focus.md"
    if proc.git(cfg.root, "cat-file", "-e", f"{base}:{focus}")[0] == 0:
        argv += ["--contract-source", f"all={focus}"]
    try:
        res = subprocess.run(argv, cwd=cfg.root, capture_output=True, text=True, check=False,
                             timeout=conf["builder_timeout"], env=_reviewer_env())
    except FileNotFoundError:
        raise ReviewBlockedError(f"evidence builder needs node ({conf['node']!r} not found)") from None
    except subprocess.TimeoutExpired:
        raise ReviewBlockedError("evidence builder timed out") from None
    finally:
        raw.unlink(missing_ok=True)
    if res.returncode != 0:
        raise ReviewBlockedError(f"evidence builder failed: {(res.stderr or res.stdout or '').strip()[-300:]}")
    return evidence


def render_shadow_prompt(cfg, conf: dict, pr: int, base: str, head: str, evidence: Path) -> str:
    text = (review_dir(cfg) / "shadow-prompt.md").read_text(encoding="utf-8")
    return proc.fill(text, project=cfg.name, pr_number=str(pr), base_sha=base, head_sha=head,
                     evidence_root=str(evidence), skill_dir=str(skill_dir(cfg)), runtime=conf["runtime"],
                     model=conf["model"] or "the runtime default", min_confidence=str(conf["min_confidence"]))


def shadow(cfg, ticket: str) -> int:
    """The six-lens ``pr-review`` skill over the cross-family-reviewed head. Publishes NOTHING.

    It runs after the primary review is published and before the correction batch, on the same
    frozen head. No forge write exists on this path, and the reviewer runs with every credential
    stripped from its environment. Results go to the receipt under ``shadow``, apart from the
    primary ``findings``; a blocked shadow never blocks the ticket.
    """
    st = _require_in_review(cfg, ticket)
    receipt = st.get("review") or {}
    if receipt.get("outcome") != "published":
        raise state_mod.StateError(f"{ticket}: the shadow review runs only after the primary review is published")
    conf = shadow_settings(cfg)
    if not conf["enabled"]:
        raise state_mod.StateError("the shadow review is off ([review.shadow] enabled = false)")
    sha, pr = receipt["reviewed_sha"], receipt["pr"]
    if (receipt.get("shadow") or {}).get("reviewed_sha") == sha:
        print(f"shadow already recorded for {sha[:12]}")
        return EXIT_OK
    forge = forge_for(cfg)
    try:
        view = forge.view(pr)
        if view["headRefOid"] != sha:
            raise ReviewBlockedError(f"head is {view['headRefOid'][:12]}, not the reviewed {sha[:12]}: the shadow "
                                     "review must run before any correction is pushed")
        diff = forge.diff(pr, view)
        worktree = _checkout(cfg, sha)
        try:
            evidence = build_packets(cfg, conf, worktree.parent, diff, view["baseRefOid"], sha)
            data = run_reviewer(
                cfg, worktree, render_shadow_prompt(cfg, conf, pr, view["baseRefOid"], sha, evidence), sha,
                conf=conf, schema_name="shadow-schema.json", extra={"evidence": proc.quote([evidence])},
                validate=lambda d, h: validate_shadow(cfg, d, h, int(conf["min_confidence"])))
        finally:
            _cleanup(cfg, worktree)
        leaks = scan(cfg, "\n".join(_strings(data)))
        if leaks:
            raise ReviewBlockedError(f"shadow output failed the secret/personal-data scan: {', '.join(leaks)}")
    except ReviewBlockedError as exc:
        state_mod.record_review(cfg, ticket, {**receipt, "shadow_blocked": {"reviewed_sha": sha, "reason": str(exc),
                                                                             "at": _now()}})
        signals.emit(cfg, "review_verdict", ticket, phase="pr-review",
                     detail={"outcome": "shadow_blocked", "pr": pr, "sha": sha, "reason": str(exc)})
        print(f"BLOCKED (shadow): {exc}", file=sys.stderr)
        return EXIT_BLOCKED

    findings = data["findings"]
    state_mod.record_review(cfg, ticket, {**receipt, "shadow": {
        "reviewed_sha": sha, "model": conf["model"], "summary": data["summary"], "lenses": data["lenses"],
        "findings": findings, "at": _now()}})
    signals.emit(cfg, "review_verdict", ticket, phase="pr-review", detail={
        "outcome": "shadow", "source": "pr-review-skill", "pr": pr, "sha": sha, "model": conf["model"],
        "findings": len(findings),
        "by_lens": {lens: sum(1 for f in findings if f["lens"] == lens) for lens in (*LENSES, "integration")},
        "by_severity": {s: sum(1 for f in findings if f["severity"] == s) for s in SHADOW_SEVERITIES},
        "dispatch": sorted({entry["dispatch"] for entry in data["lenses"]})})
    print(f"shadow review of {sha[:12]}: {len(findings)} finding(s), published nowhere. "
          "Judge each in the dispositions file under shadow_judgements.")
    return EXIT_OK


def validate_judgements(receipt: dict, items) -> list[dict]:
    """The implementer's verdict on each shadow finding: the shadow's value is measured here."""
    shadow_rec = receipt.get("shadow")
    if shadow_rec is None:
        if items:
            raise state_mod.StateError("shadow_judgements given, but no shadow review was recorded")
        return []
    items = items if isinstance(items, list) else []
    known = {f["id"] for f in shadow_rec["findings"]}
    seen: dict[str, dict] = {}
    for item in items:
        sid = (item or {}).get("id") if isinstance(item, dict) else None
        if sid not in known:
            raise state_mod.StateError(f"shadow judgement for an unknown finding: {item!r}")
        if sid in seen:
            raise state_mod.StateError(f"two shadow judgements for {sid}")
        if item.get("judgement") not in SHADOW_JUDGEMENTS:
            raise state_mod.StateError(f"{sid}: judgement {item.get('judgement')!r} not in {sorted(SHADOW_JUDGEMENTS)}")
        if not str(item.get("note") or "").strip():
            raise state_mod.StateError(f"{sid}: a shadow judgement needs a note")
        seen[sid] = {"id": sid, "judgement": item["judgement"], "note": str(item["note"]).strip()}
    missing = sorted(known - set(seen))
    if missing:
        raise state_mod.StateError("every shadow finding needs a judgement (confirmed_new · duplicate_of_primary · "
                                   f"not_reproduced); missing: {', '.join(missing)}")
    return [seen[f["id"]] for f in shadow_rec["findings"]]


# ── dispositions ──────────────────────────────────────────────────────────────────────


def validate_dispositions(receipt: dict, items) -> list[dict]:
    if not isinstance(items, list):
        raise state_mod.StateError("dispositions must be a list")
    by_id = {f["id"]: f for f in receipt["findings"]}
    seen: dict[str, dict] = {}
    for item in items:
        fid = (item or {}).get("id")
        if fid not in by_id:
            raise state_mod.StateError(f"disposition for unknown finding {fid!r}")
        if fid in seen:
            raise state_mod.StateError(f"two dispositions for {fid}")
        finding, kind, note = by_id[fid], item.get("disposition"), (item.get("note") or "").strip()
        if kind not in DISPOSITIONS:
            raise state_mod.StateError(f"{fid}: disposition {kind!r} not in {sorted(DISPOSITIONS)}")
        if finding["must_escalate"] and kind != "escalated":
            raise state_mod.StateError(f"{fid} is category {finding['category']!r}: it must be escalated "
                                       f"to the human, not {kind}")
        if kind == "fixed" and not _COMMIT_RE.match(item.get("commit") or ""):
            raise state_mod.StateError(f"{fid}: 'fixed' needs the commit SHA that fixes it")
        if kind == "rejected_with_evidence" and len(note) < MIN_REJECTION_CHARS:
            raise state_mod.StateError(f"{fid}: a rejection needs evidence (at least {MIN_REJECTION_CHARS} chars: "
                                       "the probe, test or code path that shows the finding is wrong)")
        seen[fid] = {"id": fid, "disposition": kind, "note": note, "commit": item.get("commit")}
    missing = sorted(set(by_id) - set(seen))
    if missing:
        raise state_mod.StateError(f"no disposition for {', '.join(missing)}: every finding needs one")
    return [seen[f["id"]] for f in receipt["findings"]]


def finding_records(receipt: dict, dispositions: list[dict], judgements: list[dict]) -> list[dict]:
    """One row per finding, primary and shadow, so a retro sees severity, source and outcome."""
    by_id = {f["id"]: f for f in receipt["findings"]}
    rows = [{"id": d["id"], "severity": by_id[d["id"]]["severity"], "category": by_id[d["id"]]["category"],
             "disposition": d["disposition"], "source": "primary"} for d in dispositions]
    shadow_by_id = {f["id"]: f for f in (receipt.get("shadow") or {}).get("findings", [])}
    rows += [{"id": j["id"], "severity": shadow_by_id[j["id"]]["severity"],
              "category": shadow_by_id[j["id"]]["rule_id"], "disposition": j["judgement"],
              "source": f"shadow:{shadow_by_id[j['id']]['lens']}"} for j in judgements]
    return rows


def dispose(cfg, ticket: str, path: Path) -> int:
    st = _require_in_review(cfg, ticket)
    receipt = st.get("review") or {}
    if receipt.get("outcome") != "published":
        raise state_mod.StateError(f"{ticket} has no published review (outcome {receipt.get('outcome')!r})")
    data = json.loads(read_input(path))
    dispositions = validate_dispositions(receipt, data.get("dispositions"))
    judgements = validate_judgements(receipt, data.get("shadow_judgements"))
    by_id = {f["id"]: f for f in receipt["findings"]}
    needs_user = [d["id"] for d in dispositions if d["disposition"] == "escalated"
                  or (d["disposition"] == "rejected_with_evidence" and by_id[d["id"]]["severity"] == "blocking")]
    forge = forge_for(cfg)
    sha, model = receipt["reviewed_sha"], receipt["model"] or "The reviewer"
    head = forge.view(receipt["pr"])["headRefOid"]
    rows = [f"| {d['id']} | {by_id[d['id']]['severity']} | {d['disposition']} | {_cell(d['note']) or '-'}"
            f"{' (' + d['commit'][:12] + ')' if d['commit'] else ''} |" for d in dispositions]
    lines = [f"## Dispositions: cross-family review of `{sha[:12]}`", "",
             "| Finding | Severity | Disposition | Note |", "|---|---|---|---|", *rows, "",
             f"{model} reviewed `{sha}` only. The current head `{head}` was not re-reviewed; the "
             "corrections were judged by the implementer."]
    if needs_user:
        lines += ["", f"Paused for a human decision on: {', '.join(needs_user)}."]
    marker = _marker(sha, "dispositions")
    lines.append(marker)
    body = "\n".join(lines)
    leaks = scan(cfg, body)
    if leaks:
        raise state_mod.StateError(f"disposition text failed the secret/personal-data scan: {', '.join(leaks)}")
    comment_id = forge.find_comment(receipt, marker)
    if comment_id is None:
        comment_id = forge.post_comment(receipt, body)
        signals.emit(cfg, "review_disposition", ticket, phase="pr-review", detail={
            "pr": receipt["pr"], "reviewed_sha": sha, "final_head": head,
            "counts": {k: sum(1 for d in dispositions if d["disposition"] == k) for k in sorted(DISPOSITIONS)},
            "needs_user": needs_user,
            "findings": finding_records(receipt, dispositions, judgements)})
    state_mod.record_review(cfg, ticket, {**receipt, "dispositions": dispositions,
                                          "shadow_judgements": judgements, "final_head": head,
                                          "disposition_comment_id": comment_id, "needs_user": needs_user})
    if needs_user:
        print(f"PAUSED: a human must decide on {', '.join(needs_user)} before merge", file=sys.stderr)
        return EXIT_NEEDS_USER
    print(f"dispositions recorded (comment {comment_id}); final head {head[:12]}")
    return EXIT_OK


# ── finalize ──────────────────────────────────────────────────────────────────────────


def finalize(cfg, ticket: str) -> int:
    st = _require_in_review(cfg, ticket)
    receipt = st.get("review") or {}
    if receipt.get("outcome") != "published" or "dispositions" not in receipt:
        raise state_mod.StateError(
            f"{ticket}: no published review with dispositions. If the human merged without one, record that "
            f"deliberately: h state set-status {ticket} --status done --reason '...'")
    merged, merge = forge_for(cfg).merged(receipt)
    if not merged:
        raise state_mod.StateError(f"PR #{receipt['pr']} is not merged; the human merges first")
    state_mod.record_review(cfg, ticket, {**receipt, "merge_commit": merge, "merged_verified_at": _now()})
    state_mod.set_status(cfg, ticket, "done", reason=f"PR #{receipt['pr']} merged as {merge}")
    released = state_mod.release(cfg, ticket)
    print(f"{ticket} -> done (PR #{receipt['pr']} merged as {(merge or '?')[:12]})"
          f"{'; guard released' if released else ''}")
    return EXIT_OK


def show(cfg, ticket: str) -> int:
    st = state_mod.read(cfg, ticket)
    receipt = (st or {}).get("review")
    if receipt is None:
        print(f"{ticket}: no review recorded", file=sys.stderr)
        return EXIT_USAGE
    print(json.dumps(receipt, indent=2, sort_keys=True))
    return EXIT_OK


def main(cfg, argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="h review", description="cross-family PR review")
    sub = parser.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("review", help="review the PR head once and publish it")
    p.add_argument("ticket")
    p.add_argument("--pr", type=int, default=0, help="the PR number (forge github); omit for forge none")
    p.add_argument("--ac-file", type=Path, default=None, help="the ACs in Gherkin; - reads stdin")
    sub.add_parser("shadow", help="six-lens read-only review of the reviewed head (posts nothing)").add_argument("ticket")
    p = sub.add_parser("dispose", help="validate and post the per-finding dispositions")
    p.add_argument("ticket")
    p.add_argument("--file", type=Path, required=True, help="the dispositions JSON; - reads stdin")
    for name in ("finalize", "show"):
        sub.add_parser(name).add_argument("ticket")
    try:
        args = parser.parse_args(argv)
    except SystemExit:
        return EXIT_USAGE
    try:
        if args.cmd == "review":
            if settings(cfg)["forge"] == "github" and args.pr <= 0:
                raise state_mod.StateError("--pr <number> is required with forge github")
            return review(cfg, args.ticket, args.pr, args.ac_file)
        if args.cmd == "shadow":
            return shadow(cfg, args.ticket)
        if args.cmd == "dispose":
            return dispose(cfg, args.ticket, args.file)
        if args.cmd == "finalize":
            return finalize(cfg, args.ticket)
        return show(cfg, args.ticket)
    except (state_mod.StateError, signals.SignalError) as exc:
        print(f"h review: {exc}", file=sys.stderr)
        return EXIT_USAGE
    except ReviewBlockedError as exc:
        print(f"BLOCKED: {exc}", file=sys.stderr)
        return EXIT_BLOCKED
    except (OSError, json.JSONDecodeError) as exc:
        print(f"h review: {exc}", file=sys.stderr)
        return EXIT_USAGE
