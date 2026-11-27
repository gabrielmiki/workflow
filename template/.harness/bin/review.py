"""Cross-family PR review for ``/ticket-pr-review``: the mechanical part, so judgement is never
trusted for what a script can do.

A model from another family reviews the PR head once; the implementer judges each finding.

* ``review``    check out the exact head SHA in a throwaway worktree and review it, then validate,
  scan for secrets and configured personal-data patterns, and publish ONE comment-only review.
  Never approves, never requests changes. Two modes (``[review] mode``):

  - ``lenses`` (default): build the vendored ``pr-review`` skill's evidence packets, stamp a
    random read receipt on the last line of each, and run **six independent lens sessions**
    concurrently (security, requirements, architecture, test-coverage, regression,
    performance), each its own read-only ``[review] command``. Findings under ``[review]
    min_confidence`` are dropped and counted. ONE organiser session, in an empty directory,
    sees only the findings and may only group duplicates and name a topic; the posted findings
    are composed here from the lenses' own text, so it cannot drop, invent, re-word or re-score
    anything. The summary has a section per lens; each inline comment is headed by its lens.
  - ``single``: one reviewer session over the whole diff (``reviewer-prompt.md``).

* ``dispose``   validate the per-finding dispositions (``fixed`` · ``rejected_with_evidence`` ·
  ``escalated``), each fix or rejection with the run that proves it, enforce the escalation
  rules, post one summary comment.
* ``final``     after the correction batch is pushed: record the head the human will merge.
* ``arbitrate`` record a question for the human (a ``human_pause``) and, when ``[review.arbiter]``
  is enabled, attach a second opinion from another model. Advice only: the human answers.
* ``canary``    the seeded-defect check of the lenses: plant known defects, run the lens pass the
  review runs, count what was caught. Publishes and records nothing.
* ``finalize``  after the human merged: verify the merge, set ``done``, release the ticket.
* ``show``      print the receipt.

Fail closed everywhere. A failed, invalid, incomplete or unavailable review is *blocked*, never
"no findings": in ``lenses`` mode one failed lens blocks the whole review. A head that moved
between review and publish means nothing is published. Every comment carries a hidden
``<!-- harness-review:<sha>:<key> -->`` marker, and only markers posted by the forge account
itself count, so a restart finds what is already published and never posts it twice.
Everything a reviewer returns is untrusted data: scanned, neutralised, quoted, never followed.

Forges: ``github`` (through ``gh``) and ``none`` (no PR host: the review is of the local branch
against the default branch, recorded in the state and printed, never posted).

The receipt lives in the ticket state under ``review``, written through ``state.record_review``.

Exit codes: 0 ok · 1 canary missed a defect · 2 usage/state error · 3 review blocked · 4 paused
for the human.
"""

from __future__ import annotations

import argparse
import datetime
import hashlib
import json
import os
import re
import secrets
import shutil
import subprocess
import sys
import tempfile
import tomllib
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

import proc
import signals
import state as state_mod

EXIT_OK, EXIT_MISSED, EXIT_USAGE, EXIT_BLOCKED, EXIT_NEEDS_USER = 0, 1, 2, 3, 4
SEVERITIES = ("blocking", "major", "minor")
_SEVERITY_RANK = {s: i for i, s in enumerate(SEVERITIES)}
DISPOSITIONS = frozenset({"fixed", "rejected_with_evidence", "escalated"})
MIN_REJECTION_CHARS = 40
#: Proof by run: a finding is ``fixed`` or rejected on a run, not on an argument. Where nothing
#: can run (a comment, a document, a name), the reason is the proof.
PROOF_DISPOSITIONS = frozenset({"fixed", "rejected_with_evidence"})
MIN_NO_RUN_CHARS = 20
PROOF_OUTPUT_CHARS = 1000
MODES = ("lenses", "single")
DEFAULTS = {"forge": "github", "mode": "lenses", "model": "", "timeout": 1200, "attempts": 2,
            "always_escalate": ["security", "data_loss"], "scan_patterns": {},
            "min_confidence": 60, "lens_workers": 6, "organiser_command": "", "node": "node",
            "builder_timeout": 300}
FORGES = ("github", "none")
LENSES = ("security", "requirements", "architecture", "test-coverage", "regression", "performance")
#: Pause classes the arbiter never sees: they are the human's by definition.
HUMAN_ONLY_CLASSES = frozenset({"merge", "foundation", "compliance", "adr"})
ARBITER_DEFAULTS = {"enabled": False, "command": "", "model": "", "timeout": 600, "attempts": 1}
#: A recorded question keeps its head and its tail: the options are at the end.
QUESTION_CHARS = 8000
QUESTION_TAIL = 2000
#: A canary checkout holding this directory could show the lenses the answers.
CANARY_REL = Path(".harness") / "review" / "canary"

MARKER_RE = re.compile(r"<!-- harness-review:([0-9a-f]{40}):([A-Za-z0-9-]+) -->")
_COMMIT_RE = re.compile(r"^[0-9a-f]{7,40}$")
_PR_URL_RE = re.compile(r"^https://github\.com/([^/]+/[^/]+)/pull/\d+")
_HUNK_RE = re.compile(r"^@@ -\d+(?:,\d+)? \+(\d+)(?:,(\d+))? @@")
_NONCE_RE = re.compile(r"packet-nonce: ([0-9a-f]{32})")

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
#: Environment never handed to a reviewer: no paid-API fallback, no forge write credential.
_ENV_DENY = re.compile(
    r"(TOKEN|SECRET|PASSWORD|PASSWD|CREDENTIAL|API_KEY|_KEY$|^GH_|^GITHUB_|^OPENAI_|^ANTHROPIC_)", re.I
)


class ReviewBlockedError(Exception):
    """The review cannot be trusted or completed. Never converted into 'no findings'."""


class CanaryError(ValueError):
    """The canary case cannot be run as written. Exit 2."""


def _now() -> str:
    return datetime.datetime.now(datetime.UTC).isoformat(timespec="seconds")


def _marker(sha: str, key: str) -> str:
    return f"<!-- harness-review:{sha}:{key} -->"


def review_dir(cfg) -> Path:
    return cfg.root / ".harness" / "review"


def _schema_file(cfg, name: str) -> dict:
    return json.loads((review_dir(cfg) / name).read_text(encoding="utf-8"))


def schema(cfg) -> dict:
    return _schema_file(cfg, "review-schema.json")


def categories(cfg, mode: str = "single") -> list[str]:
    if mode == "lenses":
        return _schema_file(cfg, "lens-schema.json")["properties"]["findings"]["items"]["properties"]["category"]["enum"]
    return schema(cfg)["properties"]["findings"]["items"]["properties"]["category"]["enum"]


def _review_raw(cfg) -> dict:
    return cfg.raw.get("review") or {}


def settings(cfg) -> dict:
    review_raw = _review_raw(cfg)
    if "shadow" in review_raw:
        raise state_mod.StateError(
            "[review.shadow] is retired: the six lenses are the review now. Move "
            "[review.shadow.lenses.*], [[review.shadow.sources]] and [review.shadow.layers] to "
            "[review.lenses.*], [[review.lenses.sources]] and [review.lenses.layers], and node / "
            "builder_timeout to [review]; delete enabled, runtime and the shadow command")
    raw = {**DEFAULTS, **{k: v for k, v in review_raw.items() if k not in ("lenses", "arbiter")}}
    if raw["forge"] not in FORGES:
        raise state_mod.StateError(f"review.forge must be one of {FORGES}")
    if raw["mode"] not in MODES:
        raise state_mod.StateError(f"review.mode must be one of {MODES}")
    if not isinstance(raw["min_confidence"], int) or not 0 <= raw["min_confidence"] <= 100:
        raise state_mod.StateError("review.min_confidence must be an integer 0..100")
    if not isinstance(raw["lens_workers"], int) or not 1 <= raw["lens_workers"] <= len(LENSES):
        raise state_mod.StateError(f"review.lens_workers must be an integer 1..{len(LENSES)}")
    unknown = sorted(set(raw["always_escalate"]) - set(categories(cfg, raw["mode"])))
    if unknown:
        raise state_mod.StateError(f"review.always_escalate has categories the schema lacks: {unknown}")
    return raw


def lens_settings(cfg) -> dict:
    """``[review.lenses]``: the project's lens selectors, handed to the evidence builder."""
    return parse_lens_rules(_review_raw(cfg).get("lenses") or {}, "review.lenses")


def parse_lens_rules(raw, where: str) -> dict:
    """Check lens selectors (``[review.lenses]``, or a canary case's ``lenses.toml``)."""
    if not isinstance(raw, dict):
        raise state_mod.StateError(f"[{where}] must be a table")
    sources, layers = raw.get("sources") or [], raw.get("layers") or {}
    lenses = {k: v for k, v in raw.items() if k not in ("sources", "layers")}
    unknown = sorted(set(lenses) - set(LENSES))
    if unknown:
        raise state_mod.StateError(f"{where}: unknown lens {unknown}; lenses are {list(LENSES)}")
    rules = [(f"{lens}.{kind}.{rid}", rx) for lens, extra in lenses.items()
             for kind in ("paths", "hunks") for rid, rx in ((extra or {}).get(kind) or {}).items()]
    rules += [(f"layers.{name}", rx) for name, rx in layers.items()]
    for i, src in enumerate(sources):
        if src.get("lens") not in (*LENSES, "all") or not src.get("source"):
            raise state_mod.StateError(f"{where}.sources[{i}] needs a lens (or 'all'), paths and source")
        rules.append((f"sources[{i}].paths", src.get("paths")))
    for rule_at, rx in rules:
        try:
            re.compile(rx)
        except (re.error, TypeError) as exc:
            raise state_mod.StateError(f"{where}.{rule_at}: invalid regex: {exc}") from None
    return {"lenses": lenses, "sources": sources, "layers": layers}


def arbiter_settings(cfg) -> dict:
    """``[review.arbiter]``: the second opinion on questions for the human. Off by default."""
    base = settings(cfg)
    raw = {**ARBITER_DEFAULTS, **(_review_raw(cfg).get("arbiter") or {})}
    if not isinstance(raw["enabled"], bool):
        raise state_mod.StateError("review.arbiter.enabled must be true or false")
    raw["command"] = raw["command"] or base.get("command", "")
    raw["model"] = raw["model"] or base["model"]
    return raw


def lens_config(conf: dict) -> dict:
    """The builder's ``--lens-config`` document, from ``[review.lenses]``."""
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
    """The subset of JSON Schema that the review schemas use. Stdlib only, by design."""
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
    if _TYPES["integer"](value) and value > spec.get("maximum", value):
        problems.append(f"{where}: above maximum")
    if isinstance(value, list):
        if "maxItems" in spec and len(value) > spec["maxItems"]:
            problems.append(f"{where}: too many items")
        if len(value) < spec.get("minItems", 0):
            problems.append(f"{where}: too few items")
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


# ── running a reviewer session ────────────────────────────────────────────────────────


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


def run_reviewer(cfg, cwd: Path, prompt: str, head_sha: str, *, conf: dict | None = None,
                 schema_name: str = "review-schema.json", validate=None, extra: dict | None = None,
                 command: str | None = None, out_dir: Path | None = None, tag: str = "review") -> dict:
    """One reviewer session: ``command`` (default ``conf["command"]``) with the prompt on stdin,
    in ``cwd``, without credentials. Up to ``attempts`` tries; every failure is named."""
    conf = conf or settings(cfg)
    validate = validate or (lambda data, sha: validate_output(cfg, data, sha))
    template = command if command is not None else conf.get("command")
    if not template:
        raise ReviewBlockedError(f"{tag}: the reviewer command is not configured: the review cannot run")
    out_dir = out_dir or cwd.parent
    errors: list[str] = []
    for attempt in range(1, int(conf["attempts"]) + 1):
        out = out_dir / f"{tag}-out-{attempt}.json"
        filled = proc.fill(template, model=conf["model"], schema=proc.quote([review_dir(cfg) / schema_name]),
                           output=proc.quote([out]), worktree=proc.quote([cwd]), **(extra or {}))
        try:
            res = subprocess.run(filled, shell=True, input=prompt, capture_output=True, text=True,  # noqa: S602
                                 timeout=conf["timeout"], cwd=cwd, env=_reviewer_env(), check=False)
        except subprocess.TimeoutExpired:
            errors.append(f"attempt {attempt}: timed out after {conf['timeout']}s")
            continue
        if res.returncode != 0:
            errors.append(f"attempt {attempt}: reviewer exited {res.returncode}{_stderr_tail(cfg, res.stderr)}")
            continue
        raw = out.read_text(encoding="utf-8") if "{output}" in template and out.is_file() else (
            res.stdout if "{output}" not in template else None)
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
    raise ReviewBlockedError(f"{tag}: reviewer unavailable or untrustworthy: " + " | ".join(errors))


def _stderr_tail(cfg, stderr: str | None) -> str:
    """The end of a failed session's stderr, so a block names its cause; withheld if it leaks."""
    tail = " ".join((stderr or "").split())[-400:]
    if not tail:
        return ""
    hits = scan(cfg, tail)
    return f" (stderr withheld: {', '.join(hits)})" if hits else f" (stderr: {tail})"


def read_input(path: Path) -> str:
    """A ``--file``/``--ac-file`` value; ``-`` is stdin, so an armed run needs no file to write."""
    return sys.stdin.read() if str(path) == "-" else Path(path).read_text(encoding="utf-8")


NO_AC_TEXT = "Acceptance criteria were not provided. Review for correctness against the diff.\n"
NO_FOCUS_TEXT = "No project invariants are declared.\n"


def _write_inputs(cfg, worktree: Path, diff: str, ac_text: str) -> None:
    inputs = worktree / ".review"
    inputs.mkdir(exist_ok=True)
    (inputs / "diff.patch").write_text(diff, encoding="utf-8")
    (inputs / "ac.md").write_text(ac_text, encoding="utf-8")
    focus = cfg.root / ".harness" / "checklists" / "review-focus.md"
    (inputs / "focus.md").write_text(focus.read_text(encoding="utf-8") if focus.is_file() else NO_FOCUS_TEXT,
                                     encoding="utf-8")


# ── lenses mode ───────────────────────────────────────────────────────────────────────


def skill_dir(cfg) -> Path:
    return cfg.root / ".claude" / "skills" / "pr-review"


def build_packets(cfg, conf: dict, lens_conf: dict, workdir: Path, diff: str, base: str, head: str) -> Path:
    """Run the builder from this checkout's guarded skill copy, never the PR head's, on the diff."""
    import scopecheck

    evidence = workdir / "evidence"
    raw, lens_file = workdir / "pr.diff", workdir / "lens-config.json"
    raw.write_text(diff, encoding="utf-8")
    raw.chmod(0o600)
    lens_file.write_text(json.dumps(lens_config(lens_conf), sort_keys=True), encoding="utf-8")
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


def stamp_nonces(evidence: Path) -> dict[str, str]:
    """Append a fresh random nonce as the last line of every lens packet: the read receipt.

    A lens that does not echo it never read its packet to the end, so its output, even an
    empty ``findings`` list, is not trusted. A missing packet blocks the review.
    """
    nonces: dict[str, str] = {}
    for lens in LENSES:
        packet = evidence / "packets" / f"{lens}.md"
        if not packet.is_file():
            raise ReviewBlockedError(f"evidence builder wrote no packet for lens {lens}")
        nonce = secrets.token_hex(16)
        body = packet.read_text(encoding="utf-8").rstrip("\n")
        packet.write_text(f"{body}\n\npacket-nonce: {nonce}\n", encoding="utf-8")
        nonces[lens] = nonce
    return nonces


def lens_validator(cfg, lens: str, packet_nonce: str | None):
    """The checks one lens's output must pass before any of it is used."""

    def validate(data, head_sha: str) -> list[str]:
        problems: list[str] = []
        check(data, _schema_file(cfg, "lens-schema.json"), "$", problems)
        if problems:
            return problems
        if packet_nonce is not None and data["packet_nonce"] != packet_nonce:
            problems.append(f"packet_nonce does not match the end of packets/{lens}.md: lens {lens} "
                            "did not read its packet")
        if data["lens"] != lens:
            problems.append(f"answered as lens {data['lens']!r}, asked for {lens!r}")
        if data["reviewed_sha"] != head_sha:
            problems.append(f"reviewed_sha {data['reviewed_sha'][:12]} is not the PR head {head_sha[:12]}")
        if not data["complete"]:
            problems.append(f"lens {lens} reports an incomplete review: {data['incomplete_reason'] or 'no reason given'}")
        return problems

    return validate


def _run_lens(cfg, conf: dict, lens: str, worktree: Path, evidence: Path, nonce: str,
              pr: int, base: str, head: str) -> dict:
    text = (review_dir(cfg) / "lens-prompt.md").read_text(encoding="utf-8")
    prompt = proc.fill(text, lens=lens, project=cfg.name, pr_number=str(pr), base_sha=base, head_sha=head,
                       evidence_root=str(evidence), skill_dir=str(skill_dir(cfg)),
                       min_confidence=str(conf["min_confidence"]))
    return run_reviewer(cfg, worktree, prompt, head, conf=conf, schema_name="lens-schema.json",
                        validate=lens_validator(cfg, lens, nonce), extra={"evidence": proc.quote([evidence])},
                        out_dir=evidence.parent, tag=f"lens {lens}")


def lens_pass(cfg, worktree: Path, diff: str, base: str, head: str, pr: int, ac_text: str,
              lens_conf: dict | None = None) -> dict[str, dict]:
    """The one way the lenses run: inputs in a checkout of ``head``, packets, six sessions.

    The review calls it, and so does the canary, so what the canary measures is what a review
    does. It publishes nothing and records nothing. Any failed lens blocks.
    """
    conf = settings(cfg)
    lens_conf = lens_settings(cfg) if lens_conf is None else lens_conf
    _write_inputs(cfg, worktree, diff, ac_text)
    evidence = build_packets(cfg, conf, lens_conf, worktree.parent, diff, base, head)
    nonces = stamp_nonces(evidence)
    results: dict[str, dict] = {}
    errors: list[str] = []
    with ThreadPoolExecutor(max_workers=conf["lens_workers"]) as pool:
        futures = {pool.submit(_run_lens, cfg, conf, lens, worktree, evidence, nonces[lens], pr, base, head): lens
                   for lens in LENSES}
        for future in as_completed(futures):
            try:
                results[futures[future]] = future.result()
            except ReviewBlockedError as exc:
                errors.append(str(exc))
    if errors:
        raise ReviewBlockedError(" | ".join(sorted(errors)))
    return results


def raw_findings(results: dict[str, dict], min_confidence: int) -> tuple[list[dict], list[dict]]:
    """Every lens finding with a ``raw_id``, the ones under the bar dropped; per-lens counts."""
    raw: list[dict] = []
    meta: list[dict] = []
    for lens in LENSES:
        kept = [f for f in results[lens]["findings"] if f["confidence"] >= min_confidence]
        meta.append({"lens": lens, "findings": len(kept),
                     "dropped_low_confidence": len(results[lens]["findings"]) - len(kept)})
        raw += [{"raw_id": f"{lens}:{n:02d}", "lens": lens, **f} for n, f in enumerate(kept, 1)]
    return raw, meta


def organiser_validator(cfg, raw_ids: list[str]):
    """The organiser may only partition the raw findings: each id in exactly one group."""

    def validate(data, head_sha: str) -> list[str]:
        problems: list[str] = []
        check(data, _schema_file(cfg, "organiser-schema.json"), "$", problems)
        if problems:
            return problems
        if data["reviewed_sha"] != head_sha:
            problems.append(f"reviewed_sha {data['reviewed_sha'][:12]} is not {head_sha[:12]}")
        seen = [rid for g in data["groups"] for rid in g["sources"]]
        unknown = sorted(set(seen) - set(raw_ids))
        twice = sorted({rid for rid in seen if seen.count(rid) > 1})
        missing = sorted(set(raw_ids) - set(seen))
        if unknown:
            problems.append(f"organiser invented findings: {', '.join(unknown)}")
        if twice:
            problems.append(f"organiser placed findings in two groups: {', '.join(twice)}")
        if missing:
            problems.append(f"organiser dropped findings: {', '.join(missing)}")
        return problems

    return validate


def organise(cfg, raw: list[dict], pr: int, head: str) -> dict:
    """Group duplicates and name topics, from the findings alone, in an empty directory."""
    if not raw:
        return {"summary": "None of the six lenses reported a finding.", "groups": []}
    conf = settings(cfg)
    keys = ("raw_id", "lens", "severity", "category", "file", "line", "title", "evidence")
    listing = json.dumps([{k: f[k] for k in keys} for f in raw], indent=1, ensure_ascii=False)
    text = (review_dir(cfg) / "organiser-prompt.md").read_text(encoding="utf-8")
    # The findings go in last, so text inside them cannot fill a placeholder of the prompt.
    prompt = proc.fill(text, pr_number=str(pr), head_sha=head).replace("{raw_findings}", listing)
    with tempfile.TemporaryDirectory(prefix="harness-organiser-") as tmp:
        empty = Path(tmp) / "empty"
        empty.mkdir()
        return run_reviewer(cfg, empty, prompt, head, conf=conf, schema_name="organiser-schema.json",
                            validate=organiser_validator(cfg, [f["raw_id"] for f in raw]),
                            command=conf["organiser_command"] or conf.get("command"),
                            out_dir=Path(tmp), tag="organiser")


def compose(raw: list[dict], groups: list[dict], escalate: set[str]) -> list[dict]:
    """The posted findings, built from the lenses' own text: one ``F-NN`` per organiser group."""
    by_id = {f["raw_id"]: f for f in raw}
    order = {f["raw_id"]: i for i, f in enumerate(raw)}

    def rank(f: dict) -> tuple[int, int, int]:
        return _SEVERITY_RANK[f["severity"]], LENSES.index(f["lens"]), order[f["raw_id"]]

    built = []
    for group in groups:
        sources = sorted((by_id[rid] for rid in group["sources"]), key=rank)
        lead = sources[0]
        built.append((rank(lead), {
            **{k: lead[k] for k in ("severity", "category", "rule_id", "file", "line", "title", "evidence",
                                    "confidence", "lens")},
            "lenses": sorted({f["lens"] for f in sources}, key=LENSES.index),
            "topic": group["topic"],
            "sources": [f["raw_id"] for f in sources],
            "must_escalate": any(f["category"] in escalate for f in sources),
        }))
    built.sort(key=lambda pair: pair[0])
    return [{"id": f"F-{n:02d}", **finding} for n, (_, finding) in enumerate(built, 1)]


# ── the review ────────────────────────────────────────────────────────────────────────


def _single_pass(cfg, worktree: Path, diff: str, pr: int, base: str, head: str, ac_text: str) -> dict:
    _write_inputs(cfg, worktree, diff, ac_text)
    data = run_reviewer(cfg, worktree, render_prompt(cfg, pr, base, head), head)
    leaks = scan(cfg, "\n".join(_strings(data)))
    if leaks:
        raise ReviewBlockedError(f"reviewer output failed the secret/personal-data scan: {', '.join(leaks)}; nothing published")
    escalate = set(settings(cfg)["always_escalate"])
    return {"summary": data["summary"],
            "findings": [{**f, "must_escalate": f["category"] in escalate} for f in data["findings"]]}


def _lens_review(cfg, worktree: Path, diff: str, pr: int, base: str, head: str, ac_text: str) -> dict:
    conf = settings(cfg)
    results = lens_pass(cfg, worktree, diff, base, head, pr, ac_text)
    raw, meta = raw_findings(results, conf["min_confidence"])
    leaks = scan(cfg, "\n".join(_strings(raw)))
    if leaks:
        raise ReviewBlockedError(f"lens output failed the secret/personal-data scan: {', '.join(leaks)}; nothing published")
    organised = organise(cfg, raw, pr, head)
    leaks = scan(cfg, "\n".join(_strings(organised)))
    if leaks:
        raise ReviewBlockedError(f"organiser output failed the scan: {', '.join(leaks)}; nothing published")
    return {"summary": organised["summary"], "lenses": meta, "min_confidence": conf["min_confidence"],
            "findings": compose(raw, organised["groups"], set(conf["always_escalate"]))}


def fresh_review(cfg, forge, pr: int, view: dict, ac_file: Path | None) -> dict:
    conf = settings(cfg)
    head, base = view["headRefOid"], view["baseRefOid"]
    diff = forge.diff(pr, view)
    ac_text = read_input(ac_file) if ac_file is not None else NO_AC_TEXT
    worktree = _checkout(cfg, head)
    try:
        run = _lens_review if conf["mode"] == "lenses" else _single_pass
        result = run(cfg, worktree, diff, pr, base, head, ac_text)
    finally:
        _cleanup(cfg, worktree)
    commentable = commentable_lines(diff)
    findings = [{**f, "inline": f["line"] is not None and f["line"] in commentable.get(f["file"], set())}
                for f in result.pop("findings")]
    return {"outcome": "pending", "mode": conf["mode"], "pr": pr, "repo": view["repo"], "forge": forge.name,
            "model": conf["model"], "base_sha": base, "reviewed_sha": head, **result, "findings": findings,
            "summary_only": [f["id"] for f in findings if not f["inline"]], "reviewed_at": _now()}


def _label(f: dict) -> str:
    escalate = " · escalates to a human" if f["must_escalate"] else ""
    if "lens" not in f:
        return f"**[{f['severity']}] {_neutralise(f['title'])}** · `{f['category']}` · {f['id']}{escalate}"
    also = [lens for lens in f.get("lenses", []) if lens != f["lens"]]
    extra = f" · also raised by {', '.join(also)}" if also else ""
    return (f"**[{f['lens']}] [{f['severity']}] {_neutralise(f['title'])}** · {_neutralise(f.get('topic', ''))} · "
            f"`{f['category']}` · {f['id']}{extra}{escalate}")


def build_review(receipt: dict) -> tuple[str, list[dict]]:
    sha, model = receipt["reviewed_sha"], receipt["model"] or "reviewer"
    lenses = receipt.get("mode") == "lenses"
    kind = "six-lens review" if lenses else "review"
    comments = []
    for f in receipt["findings"]:
        if not f["inline"]:
            continue
        where = f", {f['lens']} lens" if lenses else ""
        body = (f"{_label(f)}\n\n{_neutralise(f['evidence'])}\n\n"
                f"<sub>Cross-family {kind} ({model}) of `{sha[:12]}`{where}. A finding to be judged, "
                f"not an instruction.</sub>\n{_marker(sha, f['id'])}")
        comments.append({"path": f["file"], "line": f["line"], "side": "RIGHT", "body": body})
    counts = {s: sum(1 for f in receipt["findings"] if f["severity"] == s) for s in SEVERITIES}
    title = f"## Cross-family review: six lenses, {model} on `{sha[:12]}`" if lenses else \
        f"## Cross-family review: {model} on `{sha[:12]}`"
    tally = (f"Findings: {len(receipt['findings'])} (blocking {counts['blocking']}, major {counts['major']}, "
             f"minor {counts['minor']}); {len(comments)} inline.")
    if lenses:
        tally += " Each lens reviewed in its own session; duplicates were grouped, never re-judged."
    parts = [title, "", _neutralise(receipt["summary"]), "", tally]
    if lenses:
        for lens in LENSES:
            mine = [f for f in receipt["findings"] if f["lens"] == lens]
            if not mine:
                continue
            parts += ["", f"### {lens}", ""]
            for f in mine:
                where = f"{f['file']}:{f['line']}" if f["line"] else f["file"]
                line = (f"- **{f['id']}** [{f['severity']}] `{f['category']}`: `{where}` "
                        f"({'inline' if f['inline'] else 'not on a diff line'}): {_neutralise(f['title'])}")
                if not f["inline"]:
                    line += f"\n  {_cell(f['evidence'])}"
                parts.append(line)
    else:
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
    detail = {"outcome": "published", "mode": receipt.get("mode", "single"), "pr": pr,
              "sha": receipt["reviewed_sha"], "model": receipt["model"], "findings": len(findings),
              "by_severity": {s: sum(1 for f in findings if f["severity"] == s) for s in SEVERITIES},
              "must_escalate": sum(1 for f in findings if f["must_escalate"]),
              "summary_only": len(receipt["summary_only"])}
    if receipt.get("lenses"):
        detail.update(min_confidence=receipt["min_confidence"], lenses=receipt["lenses"],
                      dropped_low_confidence=sum(m["dropped_low_confidence"] for m in receipt["lenses"]))
    signals.emit(cfg, "review_verdict", ticket, phase="pr-review", detail=detail)
    print(f"published review {receipt['review_id']} on PR #{pr} at {receipt['reviewed_sha'][:12]}: "
          f"{len(findings)} finding(s). Read them with: h review show {ticket}")
    return EXIT_OK


# ── dispositions ──────────────────────────────────────────────────────────────────────


def _proof(fid: str, proof) -> dict:
    """The run that settles a finding: ``{command, output[, test]}``, or ``{no_run: reason}``.

    The harness cannot check that the command ran. It makes the claim explicit and public: the
    command is posted on the PR, and a retro can count runs against reasons.
    """
    how = (f"{fid}: a fix or a rejection needs a proof. Give "
           '"proof": {"command": "<what you ran>", "output": "<what it printed>"} (for a fix, the test '
           'that failed before and passes after: add "test": "<its id>"), or '
           '"proof": {"no_run": "<why nothing can be run>"} for a finding with no behaviour to run')
    if not isinstance(proof, dict):
        raise state_mod.StateError(how)
    text = {k: v.strip() for k, v in proof.items() if isinstance(v, str)}
    reason, command, output = text.get("no_run", ""), text.get("command", ""), text.get("output", "")
    if reason and (command or output):
        raise state_mod.StateError(f"{fid}: a proof is a run or a no_run reason, not both")
    if reason:
        if len(reason) < MIN_NO_RUN_CHARS:
            raise state_mod.StateError(f"{fid}: proof no_run needs the reason (at least {MIN_NO_RUN_CHARS} chars)")
        return {"no_run": reason}
    if not command or not output:
        raise state_mod.StateError(how)
    kept = {"command": command, "output": output[-PROOF_OUTPUT_CHARS:]}
    if text.get("test"):
        kept["test"] = text["test"]
    return kept


def _proof_kind(disposition: dict) -> str:
    proof = disposition.get("proof")
    if not proof:
        return "none"
    return "no_run" if "no_run" in proof else "run"


def _proof_cell(disposition: dict) -> str:
    proof = disposition.get("proof")
    if not proof:
        return "-"
    if "no_run" in proof:
        return f"no run: {_cell(proof['no_run'])}"
    test = f" ({_cell(proof['test'])})" if proof.get("test") else ""
    return f"`{_cell(proof['command']).replace('`', chr(39))}`{test}"


def validate_dispositions(receipt: dict, items, decisions: frozenset[str] = frozenset()) -> list[dict]:
    """``decisions``: ids of this ticket's answered ``human_pause`` records.

    A must-escalate finding (security, data loss) is ``escalated`` until the human answers. After
    that its outcome may be recorded, but only naming the answered question (``decision``): the
    agent never settles one on its own.
    """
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
        decision = item.get("decision")
        if finding["must_escalate"] and kind != "escalated" and decision not in decisions:
            raise state_mod.StateError(f"{fid} is category {finding['category']!r}: it must be escalated "
                                       f"to the human, not {kind}. Once the human has answered, record the "
                                       "outcome with \"decision\": \"<the answered human_pause id>\"")
        if kind == "fixed" and not _COMMIT_RE.match(item.get("commit") or ""):
            raise state_mod.StateError(f"{fid}: 'fixed' needs the commit SHA that fixes it")
        if kind == "rejected_with_evidence" and len(note) < MIN_REJECTION_CHARS:
            raise state_mod.StateError(f"{fid}: a rejection needs evidence (at least {MIN_REJECTION_CHARS} chars: "
                                       "what the run shows)")
        record = {"id": fid, "disposition": kind, "note": note, "commit": item.get("commit")}
        if decision and finding["must_escalate"] and kind != "escalated":
            record["decision"] = decision
        if kind in PROOF_DISPOSITIONS:
            record["proof"] = _proof(fid, item.get("proof"))
        seen[fid] = record
    missing = sorted(set(by_id) - set(seen))
    if missing:
        raise state_mod.StateError(f"no disposition for {', '.join(missing)}: every finding needs one")
    return [seen[f["id"]] for f in receipt["findings"]]


def finding_records(receipt: dict, dispositions: list[dict]) -> list[dict]:
    """One row per finding, so a retro sees lens, severity, category, outcome and proof."""
    by_id = {f["id"]: f for f in receipt["findings"]}
    rows = []
    for d in dispositions:
        f = by_id[d["id"]]
        lens = f.get("lens")
        rows.append({"id": d["id"], "severity": f["severity"], "category": f["category"],
                     "disposition": d["disposition"], "lens": lens or "single",
                     "lenses": f.get("lenses", [lens] if lens else []), "topic": f.get("topic", ""),
                     "source": f"lens:{lens}" if lens else "single", "proof": _proof_kind(d)})
    return rows


def _by_lens(rows: list[dict]) -> dict[str, dict[str, int]]:
    out: dict[str, dict[str, int]] = {}
    for row in rows:
        bucket = out.setdefault(row["lens"], {})
        bucket[row["disposition"]] = bucket.get(row["disposition"], 0) + 1
    return out


def dispose(cfg, ticket: str, path: Path) -> int:
    st = _require_in_review(cfg, ticket)
    receipt = st.get("review") or {}
    if receipt.get("outcome") != "published":
        raise state_mod.StateError(f"{ticket} has no published review (outcome {receipt.get('outcome')!r})")
    data = json.loads(read_input(path))
    if "shadow_judgements" in data:
        raise state_mod.StateError("shadow_judgements are retired with the shadow review; drop them")
    answered = frozenset(r["id"] for r in signals.load(cfg)
                         if r["type"] == "human_pause" and r.get("ticket") == ticket and r.get("resolved"))
    dispositions = validate_dispositions(receipt, data.get("dispositions"), answered)
    by_id = {f["id"]: f for f in receipt["findings"]}
    needs_user = [d["id"] for d in dispositions if d["disposition"] == "escalated"
                  or (d["disposition"] == "rejected_with_evidence" and by_id[d["id"]]["severity"] == "blocking")]
    forge = forge_for(cfg)
    sha, model = receipt["reviewed_sha"], receipt["model"] or "The reviewer"
    head = forge.view(receipt["pr"])["headRefOid"]
    # A later dispose (after the human answered) must not move the baseline ``final`` compares
    # against: the fixes between the two were never re-reviewed.
    disposed_head = receipt.get("disposed_head") or head
    rows = [f"| {d['id']} | {by_id[d['id']].get('lens', '-')} | {by_id[d['id']]['severity']} | {d['disposition']} | "
            f"{_cell(d['note']) or '-'}{' (' + d['commit'][:12] + ')' if d['commit'] else ''} | {_proof_cell(d)} |"
            for d in dispositions]
    lines = [f"## Dispositions: cross-family review of `{sha[:12]}`", "",
             "| Finding | Lens | Severity | Disposition | Note | Proof |", "|---|---|---|---|---|---|", *rows, "",
             f"{model} reviewed `{sha}` only. The current head `{head}` was not re-reviewed; the "
             "corrections were judged by the implementer."]
    if needs_user:
        lines += ["", f"Paused for a human decision on: {', '.join(needs_user)}."]
    # A changed second dispose (after the human answered) is a new comment and a new record; an
    # identical re-run finds the comment it already posted.
    prior = receipt.get("dispositions")
    if prior is None:
        key = "dispositions"
    elif prior == dispositions:
        key = receipt.get("disposition_key", "dispositions")
    else:
        key = "dispositions-" + hashlib.sha256(json.dumps(dispositions, sort_keys=True).encode()).hexdigest()[:12]
    marker = _marker(sha, key)
    lines.append(marker)
    body = "\n".join(lines)
    leaks = scan(cfg, body + "\n" + "\n".join(_strings(dispositions)))
    if leaks:
        raise state_mod.StateError(f"disposition text failed the secret/personal-data scan: {', '.join(leaks)}")
    comment_id = forge.find_comment(receipt, marker)
    if comment_id is None:
        comment_id = forge.post_comment(receipt, body)
        records = finding_records(receipt, dispositions)
        signals.emit(cfg, "review_disposition", ticket, phase="pr-review", detail={
            "pr": receipt["pr"], "reviewed_sha": sha, "final_head": head, "disposed_head": disposed_head,
            "counts": {k: sum(1 for d in dispositions if d["disposition"] == k) for k in sorted(DISPOSITIONS)},
            "needs_user": needs_user, "findings": records, "by_lens": _by_lens(records)})
    state_mod.record_review(cfg, ticket, {**receipt, "dispositions": dispositions, "final_head": head,
                                          "disposed_head": disposed_head, "disposition_comment_id": comment_id,
                                          "disposition_key": key, "needs_user": needs_user})
    if needs_user:
        print(f"PAUSED: a human must decide on {', '.join(needs_user)} before merge. Record each question "
              f"with: h review arbitrate {ticket} --class technical --question-file -", file=sys.stderr)
        return EXIT_NEEDS_USER
    print(f"dispositions recorded (comment {comment_id}); head {head[:12]}. When every fix is pushed: "
          f"h review final {ticket}")
    return EXIT_OK


def final(cfg, ticket: str) -> int:
    """After the correction batch is pushed: record the head the human will merge.

    ``dispose`` reads the head when it runs; when it pauses for the human, the fixes that follow
    the answer land later, so its head is stale. This records the real one.
    """
    st = _require_in_review(cfg, ticket)
    receipt = st.get("review") or {}
    if "dispositions" not in receipt:
        raise state_mod.StateError(f"{ticket}: record the dispositions first (h review dispose)")
    head = forge_for(cfg).view(receipt["pr"])["headRefOid"]
    moved = head != (receipt.get("disposed_head") or receipt.get("final_head"))
    state_mod.record_review(cfg, ticket, {**receipt, "final_head": head, "final_at": _now()})
    signals.emit(cfg, "review_final", ticket, phase="pr-review", detail={
        "pr": receipt["pr"], "reviewed_sha": receipt["reviewed_sha"], "final_head": head,
        "moved_after_dispose": moved,
        "dispositions": {k: sum(1 for d in receipt["dispositions"] if d["disposition"] == k)
                         for k in sorted(DISPOSITIONS)}})
    print(f"final head {head[:12]} recorded (reviewed {receipt['reviewed_sha'][:12]})")
    return EXIT_OK


# ── arbiter: a second opinion on a question for the human ──────────────────────────────


def _arbiter_brief(conf: dict, answer: dict) -> str:
    return "\n".join([
        f"Arbiter ({conf['model'] or 'another model'}, advice only): {answer['decision']} · confidence "
        f"{answer['confidence']} · option {_neutralise(answer['option'])}",
        f"- Recommendation: {_neutralise(answer['recommendation'])}",
        f"- Why: {_neutralise(answer['answer'])}",
        f"- Smallest compliant alternative: {_neutralise(answer['smallest_compliant_alternative'])}",
        f"- Consequences: {_neutralise(answer['consequences'])}",
    ])


def _handoff_for_arbiter(cfg, handoff: str | None) -> str:
    if not handoff:
        return "(no handoff recorded)"
    path = Path(handoff) if Path(handoff).is_absolute() else cfg.root / handoff
    if not path.is_file():
        return f"{handoff} (absent: the file does not exist yet; do not guess its content)"
    return handoff


def cut_question(question: str) -> tuple[str, int]:
    """``question`` within ``QUESTION_CHARS``: the head and the last ``QUESTION_TAIL`` characters.

    Returns the text and how many characters were cut (0 when none). The options sit at the
    end of a question, so a plain head cut would drop the one part the human must see.
    """
    if len(question) <= QUESTION_CHARS:
        return question, 0
    cut = len(question) - QUESTION_CHARS
    marker = f"\n… [{cut} characters cut] …\n"
    head = QUESTION_CHARS - QUESTION_TAIL - len(marker)
    return question[:head] + marker + question[-QUESTION_TAIL:], cut


def arbitrate(cfg, ticket: str, pause_class: str, question: str) -> int:
    """Record a question for the human, with a second opinion when the arbiter is on. Never blocks.

    Records one ``human_pause`` {class, question, arbiter | arbiter_status}, prints its id and,
    when there is one, a brief to attach to the question. The human answers in every class;
    afterwards ``h signal resolve --ref <id> --as '<the answer>'``.
    """
    if pause_class not in signals.PAUSE_CLASSES:
        raise state_mod.StateError(f"class {pause_class!r} not in {sorted(signals.PAUSE_CLASSES)}")
    question = question.strip()
    if not question:
        raise state_mod.StateError("the question is empty")
    leaks = scan(cfg, question)
    if leaks:
        raise state_mod.StateError(f"the question failed the secret/personal-data scan: {', '.join(leaks)}; "
                                   "reword it, never quote the flagged text")
    st = state_mod.read(cfg, ticket)
    conf = arbiter_settings(cfg)
    recorded, cut = cut_question(question)
    if cut:
        print(f"warning: the question is {len(question)} characters; {cut} were cut from its middle in the "
              f"record (the first and last parts are kept). Shorten it if the middle matters.", file=sys.stderr)
    detail: dict = {"class": pause_class, "question": recorded, "asked_at": _now()}
    brief = ""
    if pause_class in HUMAN_ONLY_CLASSES:
        detail["arbiter_status"] = "human_only"
    elif not conf["enabled"]:
        detail["arbiter_status"] = "off"
    elif st is None:
        detail["arbiter_status"] = "unavailable"
        detail["arbiter_reason"] = f"no ticket state for {ticket} (record a draft first: h state draft)"
    else:
        text = (review_dir(cfg) / "arbiter-prompt.md").read_text(encoding="utf-8")
        prompt = proc.fill(text, ticket=ticket, project=cfg.name, phase=str(st.get("phase") or "?"),
                           handoff=_handoff_for_arbiter(cfg, st.get("handoff")), pause_class=pause_class,
                           escalate_categories=", ".join(settings(cfg)["always_escalate"]))
        prompt = prompt.replace("{question}", question)
        try:
            with tempfile.TemporaryDirectory(prefix="harness-arbiter-") as tmp:
                answer = run_reviewer(cfg, cfg.root, prompt, "", conf=conf, schema_name="arbiter-schema.json",
                                      validate=lambda d, _: _arbiter_problems(cfg, d), out_dir=Path(tmp),
                                      tag="arbiter")
            leaks = scan(cfg, "\n".join(_strings(answer)))
            if leaks:
                raise ReviewBlockedError(f"arbiter output failed the scan: {', '.join(leaks)}")
            detail["arbiter"] = {k: v for k, v in answer.items() if k != "schema_version"}
            brief = _arbiter_brief(conf, answer)
        except ReviewBlockedError as exc:
            detail["arbiter_status"] = "unavailable"
            detail["arbiter_reason"] = str(exc)[:300]
    pause = signals.emit(cfg, "human_pause", ticket, phase=(st or {}).get("phase"), detail=detail)
    print(f"human_pause {pause['id']} ({pause_class})")
    if brief:
        print(brief)
        print("Attach this brief to the question. The human still decides.")
    else:
        print(f"No arbiter answer ({detail['arbiter_status']}). Ask the human without one.")
    print(f"After the answer: python3 .harness/bin/h signal resolve --ref {pause['id']} --as '<the answer>'")
    return EXIT_OK


def _arbiter_problems(cfg, data) -> list[str]:
    problems: list[str] = []
    check(data, _schema_file(cfg, "arbiter-schema.json"), "$", problems)
    return problems


# ── canary: do the lenses report a defect that is there? ───────────────────────────────


def _git_ok(cwd: Path, *args, env: dict | None = None) -> str:
    full_env = {**os.environ, **env} if env else None
    res = subprocess.run(["git", *[str(a) for a in args]], cwd=cwd, capture_output=True, text=True,  # noqa: S603,S607
                         timeout=300, check=False, env=full_env)
    if res.returncode != 0:
        raise CanaryError(f"git {args[0]} failed: {(res.stderr or res.stdout or '').strip()[:300]}")
    return res.stdout if args[0] == "diff" else res.stdout.strip()


_CANARY_IDENTITY = ("-c", "user.name=harness-canary", "-c", "user.email=canary@localhost.invalid")


def _tree_commit(cfg, tree: Path) -> str:
    """A commit of ``tree`` in this repository's object store, with no ref: the case's base."""
    git_dir = _git_ok(cfg.root, "rev-parse", "--absolute-git-dir")
    with tempfile.TemporaryDirectory(prefix="harness-canary-index-") as tmp:
        env = {"GIT_INDEX_FILE": str(Path(tmp) / "index"), "GIT_DIR": git_dir, "GIT_WORK_TREE": str(tree.resolve())}
        _git_ok(tree, "add", "-A", "--force", ".", env=env)
        tree_id = _git_ok(tree, "write-tree", env=env)
    return _git_ok(cfg.root, *_CANARY_IDENTITY, "commit-tree", tree_id, "-m", "base")


def score(expected: list[dict], results: dict[str, dict], min_confidence: int) -> dict:
    """Caught and missed per planted defect, what the bar hid, and every other finding."""

    def matches(defect: dict, lens: str, finding: dict) -> bool:
        if finding["file"] != defect["file"] or lens not in defect.get("lenses", LENSES):
            return False
        first, last = defect["lines"]
        return finding["line"] is None or first <= finding["line"] <= last

    rows = [{"id": d["id"], "what": d["what"], "caught": False, "lenses": [], "confidences": [], "below_bar": []}
            for d in expected]
    extra, dropped = [], 0
    for lens in LENSES:
        for finding in results[lens]["findings"]:
            kept = finding["confidence"] >= min_confidence
            dropped += 0 if kept else 1
            hit = False
            for defect, row in zip(expected, rows, strict=True):
                if not matches(defect, lens, finding):
                    continue
                hit = True
                if kept:
                    row["caught"] = True
                    row["confidences"].append(finding["confidence"])
                    if lens not in row["lenses"]:
                        row["lenses"].append(lens)
                else:
                    row["below_bar"].append({"lens": lens, "confidence": finding["confidence"]})
            if not hit:
                extra.append({"lens": lens, "file": finding["file"], "line": finding["line"],
                              "confidence": finding["confidence"], "title": finding["title"]})
    return {"min_confidence": min_confidence, "caught": sum(1 for r in rows if r["caught"]), "of": len(rows),
            "defects": rows, "extra": extra, "dropped_low_confidence": dropped}


def _load_case(case_dir: Path) -> dict:
    try:
        case = json.loads((case_dir / "case.json").read_text(encoding="utf-8"))
        case["ac_text"] = (case_dir / "ac.md").read_text(encoding="utf-8")
    except (OSError, json.JSONDecodeError) as exc:
        raise CanaryError(f"{case_dir} is not a case: {exc}") from exc
    has_tree, has_commits = (case_dir / "tree").is_dir(), bool(case.get("head"))
    if has_tree == has_commits:
        raise CanaryError(f"{case_dir}: a case has either a tree/ directory or base/head commits, not both or neither")
    if has_commits and not case.get("base"):
        raise CanaryError(f"{case_dir}: a commit case needs base and head")
    case["lens_rules"] = None
    rules_file = case_dir / "lenses.toml"
    if rules_file.is_file():
        if has_commits:
            raise CanaryError(f"{case_dir}: lenses.toml is for a tree/ case; a commit case is reviewed with the "
                              "project's own [review.lenses]")
        try:
            raw = tomllib.loads(rules_file.read_text(encoding="utf-8"))
            noted = sorted(lens for lens, extra in raw.items() if isinstance(extra, dict) and "notes" in extra)
            if noted:
                raise CanaryError(f"{case_dir}: lenses.toml gives notes for {noted}: a lens reads notes, so they "
                                  "could tell it the answer. Use path or hunk rules only")
            case["lens_rules"] = parse_lens_rules(raw, f"{case_dir.name}/lenses.toml")
        except (OSError, tomllib.TOMLDecodeError, state_mod.StateError) as exc:
            raise CanaryError(f"{case_dir}: {exc}") from None
    for i, d in enumerate(case.get("expected", [])):
        lines = d.get("lines")
        if not (d.get("id") and d.get("what") and d.get("file") and isinstance(lines, list) and len(lines) == 2):
            raise CanaryError(f"{case_dir}: expected[{i}] needs id, what, file and lines [first, last]")
        if set(d.get("lenses", LENSES)) - set(LENSES):
            raise CanaryError(f"{case_dir}: expected[{i}] names an unknown lens")
    return case


def canary(cfg, case_dir: Path) -> tuple[int, dict]:
    """Plant the case's defects, run the review's own lens pass on them, score the result.

    Blind by construction: the reviewed checkout holds no case (refused if it has
    ``.harness/review/canary``), a planted commit reuses the head's own message and author (or
    a neutral message for a tree case), and scoring happens here, outside what a lens reads.
    A ``tree/`` case is reviewed with its own ``lenses.toml`` rules, or with the builder's
    default selectors when it has none: the project's ``[review.lenses]`` rules are written for
    the project's paths, not the case's. A commit case uses the project's rules.
    """
    case_dir = Path(case_dir)
    case = _load_case(case_dir)
    patches = [case_dir / name for name in ("change.patch", "seeded.patch") if (case_dir / name).is_file()]
    tree_case = (case_dir / "tree").is_dir()
    if tree_case:
        base = _tree_commit(cfg, case_dir / "tree")
        head = base
    else:
        base, head = case["base"], case["head"]
    worktree = _checkout(cfg, head)
    started = datetime.datetime.now(datetime.UTC)
    try:
        if (worktree / CANARY_REL).exists():
            raise CanaryError(f"the checkout of {head[:12]} holds {CANARY_REL}: the lenses would not be blind. "
                              "Use a head from before the cases existed")
        if tree_case:
            for patch in patches:
                _git_ok(worktree, "apply", "--index", patch.resolve())
            if patches:
                _git_ok(worktree, *_CANARY_IDENTITY, "commit", "--quiet", "--no-verify", "-m", "change")
        elif (case_dir / "seeded.patch").is_file():
            _git_ok(worktree, "apply", "--index", (case_dir / "seeded.patch").resolve())
            # The head's own message and author: nothing in the history says "planted".
            _git_ok(worktree, "-c", "user.name=harness-canary", "-c", "user.email=canary@localhost.invalid",
                    "commit", "--quiet", "--no-verify", "-C", head)
        reviewed = _git_ok(worktree, "rev-parse", "HEAD")
        if reviewed == base:
            raise CanaryError(f"{case_dir}: the case changes nothing (give change.patch or seeded.patch)")
        diff = _git_ok(worktree, "diff", base, reviewed)
        lens_conf = None
        if tree_case:
            lens_conf = case["lens_rules"] or {"lenses": {}, "sources": [], "layers": {}}
        results = lens_pass(cfg, worktree, diff, base, reviewed, int(case.get("pr", 0)), case["ac_text"], lens_conf)
    finally:
        _cleanup(cfg, worktree)
    conf = settings(cfg)
    report = {"case": case.get("name") or case_dir.name, "base": base, "reviewed": reviewed,
              "planted": (case_dir / "seeded.patch").is_file(), "model": conf["model"],
              "lens_rules": ("case" if case["lens_rules"] else "default") if tree_case else "project",
              "seconds": round((datetime.datetime.now(datetime.UTC) - started).total_seconds()),
              **score(case.get("expected", []), results, conf["min_confidence"])}
    return (EXIT_OK if report["caught"] == report["of"] else EXIT_MISSED), report


# ── finalize ──────────────────────────────────────────────────────────────────────────


def finalize(cfg, ticket: str) -> int:
    st = _require_in_review(cfg, ticket)
    receipt = st.get("review") or {}
    if receipt.get("outcome") != "published" or "dispositions" not in receipt:
        raise state_mod.StateError(
            f"{ticket}: no published review with dispositions. If the human merged without one, record that "
            f"deliberately: h state set-status {ticket} --status done --reason '...'")
    if not receipt.get("final_at"):
        raise state_mod.StateError(f"{ticket}: record the head the human merges first: h review final {ticket}")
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
    p = sub.add_parser("dispose", help="validate and post the per-finding dispositions")
    p.add_argument("ticket")
    p.add_argument("--file", type=Path, required=True, help="the dispositions JSON; - reads stdin")
    p = sub.add_parser("arbitrate", help="record a question for the human, with a second opinion when enabled")
    p.add_argument("ticket")
    p.add_argument("--class", dest="pause_class", required=True, choices=sorted(signals.PAUSE_CLASSES))
    p.add_argument("--question-file", type=Path, required=True, help="the question as asked; - reads stdin")
    sub.add_parser("canary", help="seeded-defect check of the six lenses (records nothing)").add_argument(
        "case", type=Path, help="a case directory, e.g. .harness/review/canary/<case>")
    for name in ("final", "finalize", "show"):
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
        if args.cmd == "dispose":
            return dispose(cfg, args.ticket, args.file)
        if args.cmd == "final":
            return final(cfg, args.ticket)
        if args.cmd == "arbitrate":
            return arbitrate(cfg, args.ticket, args.pause_class, read_input(args.question_file))
        if args.cmd == "canary":
            code, report = canary(cfg, args.case)
            print(json.dumps(report, indent=2, ensure_ascii=False))
            return code
        if args.cmd == "finalize":
            return finalize(cfg, args.ticket)
        return show(cfg, args.ticket)
    except (state_mod.StateError, signals.SignalError, CanaryError) as exc:
        print(f"h review: {exc}", file=sys.stderr)
        return EXIT_USAGE
    except ReviewBlockedError as exc:
        print(f"BLOCKED: {exc}", file=sys.stderr)
        return EXIT_BLOCKED
    except (OSError, json.JSONDecodeError) as exc:
        print(f"h review: {exc}", file=sys.stderr)
        return EXIT_USAGE
