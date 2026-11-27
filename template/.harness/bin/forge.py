"""Where PRs live, behind one interface: ``GitHubForge`` (through ``gh``) and ``LocalForge``
(``[review] forge = "none"``: the local branch against the default branch, nothing posted).

The review reads a PR (``view``, ``diff``, ``merged``) and publishes to it (``find_review``,
``post_review``, ``find_comment``, ``post_comment``); every comment carries a hidden marker, and
only markers from the forge's own account count. ``h fleet prs`` asks a forge that hosts PRs
(``hosts_prs``) for a PR's status (``pr_status``), and one that does not for a branch's
(``branch_status``).

``for_config`` builds the configured forge, once per command; tests pass a fake instead.
A forge that cannot answer raises ``BlockedError``: what relies on it is blocked, never "clean".
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess

import proc
import receipt as receipt_mod

MARKER_RE = re.compile(r"<!-- harness-review:([0-9a-f]{40}):([A-Za-z0-9-]+) -->")
_PR_URL_RE = re.compile(r"^https://github\.com/([^/]+/[^/]+)/pull/\d+")
PR_STATUS_FIELDS = "number,state,mergeStateStatus,url,statusCheckRollup"


class BlockedError(Exception):
    """A step that must fail closed cannot complete. Never converted into "no findings"."""


def marker(sha: str, key: str) -> str:
    """The hidden marker a published comment carries, so a restart finds it and never re-posts."""
    return f"<!-- harness-review:{sha}:{key} -->"


class GitHubForge:
    """Everything that touches GitHub, through ``gh``. Only its own markers count."""

    name = "github"
    hosts_prs = True

    def __init__(self, cfg):
        self.cfg = cfg

    def _gh(self, *args: str, stdin: str | None = None) -> str:
        if shutil.which("gh") is None:
            raise BlockedError("gh is not installed")
        try:
            res = subprocess.run(["gh", *args], input=stdin or "", capture_output=True, text=True,  # noqa: S603,S607
                                 timeout=120, cwd=self.cfg.root, check=False)
        except subprocess.TimeoutExpired as exc:
            raise BlockedError(f"gh {' '.join(args[:2])} timed out") from exc
        if res.returncode != 0:
            raise BlockedError(f"gh {' '.join(args[:2])} failed: {(res.stderr or '').strip()[:300]}")
        return res.stdout

    def _json(self, *args: str, stdin: str | None = None):
        try:
            return json.loads(self._gh(*args, stdin=stdin))
        except json.JSONDecodeError as exc:
            raise BlockedError(f"gh {' '.join(args[:2])} returned non-JSON output") from exc

    def _list(self, endpoint: str) -> list[dict]:
        return [item for page in self._json("api", "--paginate", "--slurp", endpoint) for item in page]

    def view(self, pr: int) -> dict:
        view = self._json("pr", "view", str(pr), "--json",
                          "number,url,state,isDraft,baseRefOid,headRefOid,headRefName,mergeCommit")
        match = _PR_URL_RE.match(view.get("url") or "")
        if not match:
            raise BlockedError(f"cannot tell the repository from PR url {view.get('url')!r}")
        return {**view, "repo": match.group(1)}

    def diff(self, pr: int, view: dict) -> str:
        return self._gh("pr", "diff", str(pr))

    def pr_status(self, ref: str) -> dict | None:
        """A PR's state, merge state, URL and checks, by number or branch; ``None`` when there is no
        PR or ``gh`` cannot say. Read by ``h fleet prs``."""
        try:
            return self._json("pr", "view", ref, "--json", PR_STATUS_FIELDS)
        except BlockedError:
            return None

    def merged(self, receipt: dict) -> tuple[bool, str | None]:
        view = self.view(receipt["pr"])
        return view.get("state") == "MERGED", (view.get("mergeCommit") or {}).get("oid")

    def _viewer(self) -> str:
        login = (self._json("api", "user") or {}).get("login")
        if not login:
            raise BlockedError("cannot tell which GitHub account gh is authenticated as")
        return login

    def find_review(self, receipt: dict) -> tuple[int, dict[str, int]] | None:
        repo, pr, sha = receipt["repo"], receipt["pr"], receipt["reviewed_sha"]
        login, summary = self._viewer(), marker(sha, "summary")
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
    hosts_prs = False

    def __init__(self, cfg):
        self.cfg = cfg

    def _git(self, *args: str) -> str:
        rc, out = proc.git(self.cfg.root, *args)
        if rc != 0:
            raise BlockedError(f"git {' '.join(args[:2])} failed: {out.strip()[:300]}")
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
        head = receipt_mod.merge_head(receipt)
        if proc.git(self.cfg.root, "merge-base", "--is-ancestor", head, target)[0] != 0:
            return False, None
        return True, self._git("rev-parse", target)

    def branch_status(self, branch: str, default: str) -> str:
        """Where ``origin/<branch>`` stands against ``origin/<default>``: ``not pushed``, ``merged``,
        ``fast-forward``, ``behind`` (merges cleanly) or ``conflict``. Read by ``h fleet prs``."""
        remote, base = f"origin/{branch}", f"origin/{default}"
        root = self.cfg.root
        if proc.git(root, "rev-parse", "--verify", "--quiet", remote)[0] != 0:
            return "not pushed"
        if proc.git(root, "merge-base", "--is-ancestor", remote, base)[0] == 0:
            return "merged"
        if proc.git(root, "merge-base", "--is-ancestor", base, remote)[0] == 0:
            return "fast-forward"
        return "behind" if proc.git(root, "merge-tree", "--write-tree", base, remote)[0] == 0 else "conflict"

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


FORGES = {"github": GitHubForge, "none": LocalForge}


def for_config(cfg):
    """The forge ``[review] forge`` names (default ``github``). ``h config`` refuses an unknown one."""
    name = (cfg.raw.get("review") or {}).get("forge", "github")
    if name not in FORGES:
        raise ValueError(f"review.forge must be one of {tuple(FORGES)}")
    return FORGES[name](cfg)
