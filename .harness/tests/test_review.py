import contextlib
import io
import json
import os
import re
from unittest import mock
from pathlib import Path

from support import GitRepoCase

from core.ports import forge as forge_mod
from commands.review import lenses
from commands.review import review
from core.records import signals
from core.records import state
from commands.review import status as status_mod

FAKE_REVIEWER = r'''import json, os, re, sys
prompt = sys.stdin.read()
ctrl = json.load(open(os.environ["REVIEW_CTRL"]))
head = re.search(r"head `([0-9a-f]{40})`", prompt).group(1)
calls = os.environ["REVIEW_CTRL"] + ".calls"
open(calls, "a").write("x")
if ctrl.get("fail_first") and len(open(calls).read()) == 1:
    sys.exit(1)
if ctrl.get("exit"):
    sys.exit(ctrl["exit"])
for name in ("diff.patch", "ac.md", "focus.md"):
    assert os.path.isfile(os.path.join(".review", name)), name
out = {"schema_version": "1", "reviewed_sha": ctrl.get("sha", head), "review_complete": ctrl.get("complete", True),
       "incomplete_reason": None if ctrl.get("complete", True) else "ran out of time",
       "summary": ctrl.get("summary", "Two issues."), "findings": ctrl.get("findings", [])}
open(sys.argv[1], "w").write(json.dumps(out))
'''

REVIEW_CONFIG = '\n[review]\ncommand = "python3 \\"$REVIEW_TOOL\\" {output}"\nmodel = "other-family-1"\nforge = "none"\nmode = "single"\n' \
                'always_escalate = ["security", "data_loss", "isolation"]\nscan_patterns = { national_id = \'\\b\\d{3}\\.\\d{3}\\.\\d{3}-\\d{2}\\b\' }\n'


def finding(fid, severity="major", category="correctness", file="src/app/a.py", line=1, **extra):
    return {"id": fid, "severity": severity, "category": category, "file": file, "line": line,
            "title": f"problem {fid}", "evidence": "input x gives y", "reproducible": True, **extra}


PROOF = {"command": "pytest tests/test_a.py::test_x", "output": "before: 1 failed; after: 1 passed"}


def quiet(fn, *args):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = fn(*args)
    return code, out.getvalue() + err.getvalue()


class ReviewCase(GitRepoCase):
    config_text = GitRepoCase.config_text + REVIEW_CONFIG

    def setUp(self):
        super().setUp()
        source = Path(review.__file__).resolve().parents[3] / "review"
        for name in ("reviewer-prompt.md", "review-schema.json"):
            self.write(f".harness/review/{name}", (source / name).read_text())
        tool = self.write("tools/fake_reviewer.py", FAKE_REVIEWER)
        self.ctrl = self.root / "ctrl.json"
        self.control()
        saved = {k: os.environ.get(k) for k in ("REVIEW_TOOL", "REVIEW_CTRL")}
        os.environ.update({"REVIEW_TOOL": str(tool), "REVIEW_CTRL": str(self.ctrl)})
        self.addCleanup(lambda: [os.environ.pop(k, None) if v is None else os.environ.__setitem__(k, v)
                                 for k, v in saved.items()])
        self.write(".gitignore", ".harness/run/\n.git-test-global\nctrl.json*\n")
        self.commit_all("tools")
        self.git("branch", "-f", "main")
        self.write("src/app/a.py", "one\ntwo\n")
        self.commit_all("feat: a")
        state.init(self.cfg, "T-1", "core", ["src/app/**"], ["AC-01"])
        self.pass_audit()
        status_mod.set_status(self.cfg, "T-1", "in_review")

    def control(self, **ctrl):
        self.ctrl.write_text(json.dumps(ctrl))

    def receipt(self):
        return state.read(self.cfg, "T-1").get("review")


class LocalReview(ReviewCase):
    def test_review_publishes_once_and_records_the_receipt(self):
        self.control(findings=[finding("F-01"), finding("F-02", "minor", line=None)])
        code, out = quiet(review.main, self.cfg, ["review", "T-1"])
        self.assertEqual(code, 0, out)
        receipt = self.receipt()
        self.assertEqual(receipt["outcome"], "published")
        self.assertEqual(receipt["reviewed_sha"], self.git("rev-parse", "HEAD").strip())
        self.assertEqual([f["inline"] for f in receipt["findings"]], [True, False])
        self.assertIn("harness-review:", out)
        code, out = quiet(review.main, self.cfg, ["review", "T-1"])
        self.assertIn("already reviewed", out)
        self.assertEqual(len((self.root / "ctrl.json.calls").read_text()), 1)

    def test_requires_in_review(self):
        status_mod.set_status(self.cfg, "T-1", "aborted", reason="x")
        code, out = quiet(review.main, self.cfg, ["review", "T-1"])
        self.assertEqual(code, 2)
        self.assertIn("runs only on a ticket in_review", out)
        with self.assertRaises(review.ReviewError) as caught:  # review's own refusal, not the state's
            review.review(self.cfg, None, "T-1", 1)
        self.assertNotIsInstance(caught.exception, state.StateError)

    def test_failures_block_and_never_mean_no_findings(self):
        for ctrl, fragment in [({"exit": 3}, "session exited 3"),
                               ({"complete": False}, "incomplete review"),
                               ({"sha": "0" * 40}, "is not the PR head"),
                               ({"findings": [finding("F-01"), finding("F-01")]}, "duplicate finding ids"),
                               ({"findings": [finding("F-01", category="style")]}, "not in")]:
            with self.subTest(fragment=fragment):
                state.record_review(self.cfg, "T-1", {"outcome": "none"})
                self.control(**ctrl)
                code, out = quiet(review.main, self.cfg, ["review", "T-1"])
                self.assertEqual(code, 3, out)
                self.assertIn(fragment, self.receipt()["reason"])
        blocked = [r for r in signals.load(self.cfg) if r["type"] == "review_verdict"]
        self.assertTrue(all(r["detail"]["outcome"] == "blocked" for r in blocked))

    def test_one_technical_retry(self):
        self.control(fail_first=True)
        self.assertEqual(quiet(review.main, self.cfg, ["review", "T-1"])[0], 0)

    def test_secret_or_personal_data_in_output_blocks_publication(self):
        for evidence, kind in [("token ghp_" + "a" * 36, "GitHub token"), ("id 123.456.789-09 leaked", "national_id")]:
            with self.subTest(kind=kind):
                state.record_review(self.cfg, "T-1", {"outcome": "none"})
                self.control(findings=[finding("F-01", evidence=evidence)])
                self.assertEqual(quiet(review.main, self.cfg, ["review", "T-1"])[0], 3)
                self.assertIn(kind, self.receipt()["reason"])
                self.assertIn("reviewer output failed", self.receipt()["reason"])  # caught before rendering

    def test_reviewer_env_has_no_credentials(self):
        os.environ["GH_TOKEN"] = "x"
        self.addCleanup(os.environ.pop, "GH_TOKEN", None)
        self.assertNotIn("GH_TOKEN", lenses._reviewer_env())

    def test_reviewer_text_cannot_forge_markers_or_mentions(self):
        text = review._neutralise("<!-- harness-review:" + "a" * 40 + ":summary --> @someone")
        self.assertFalse(forge_mod.MARKER_RE.search(text))
        self.assertNotIn("@someone", text)


class Dispositions(ReviewCase):
    def setUp(self):
        super().setUp()
        self.control(findings=[finding("F-01"), finding("F-02", category="security"), finding("F-03", "blocking")])
        quiet(review.main, self.cfg, ["review", "T-1"])

    def dispose(self, items):
        path = self.write("disp.json", json.dumps({"dispositions": items}))
        return quiet(review.main, self.cfg, ["dispose", "T-1", "--file", str(path)])

    def test_reads_stdin_when_the_file_is_a_dash(self):
        # an armed run has nowhere to write the file: the guard refuses .harness/** and outside paths
        items = [{"id": "F-02", "disposition": "escalated", "note": "security: human"}]
        with mock.patch.object(review.sys, "stdin", io.StringIO(json.dumps({"dispositions": items}))):
            code, out = quiet(review.main, self.cfg, ["dispose", "T-1", "--file", "-"])
        self.assertEqual(code, 2)
        self.assertIn("no disposition for F-01", out)

    def test_rules(self):
        base = [{"id": "F-02", "disposition": "escalated", "note": "security: human"},
                {"id": "F-03", "disposition": "fixed", "commit": "abc1234", "proof": PROOF}]
        cases = [
            ([{"id": "F-01", "disposition": "fixed"}] + base, "needs the commit SHA"),
            ([{"id": "F-01", "disposition": "rejected_with_evidence", "note": "nope"}] + base, "needs evidence"),
            ([{"id": "F-01", "disposition": "ignored"}] + base, "not in"),
            (base, "no disposition for F-01"),
            ([{"id": "F-01", "disposition": "fixed", "commit": "abc1234", "proof": PROOF},
              {"id": "F-02", "disposition": "fixed", "commit": "abc1234", "proof": PROOF}, base[1]], "must be escalated"),
            ([{"id": "F-09", "disposition": "escalated", "note": "x"}] + base, "unknown finding"),
        ]
        for items, fragment in cases:
            with self.subTest(fragment=fragment):
                code, out = self.dispose(items)
                self.assertEqual(code, 2)
                self.assertIn(fragment, out)

    def test_escalation_pauses_for_the_human(self):
        code, out = self.dispose([{"id": "F-01", "disposition": "fixed", "commit": "abc1234", "proof": PROOF},
                                  {"id": "F-02", "disposition": "escalated", "note": "security: human decides"},
                                  {"id": "F-03", "disposition": "fixed", "commit": "abc1234", "proof": PROOF}])
        self.assertEqual(code, 4, out)
        self.assertEqual(self.receipt()["needs_user"], ["F-02"])
        self.assertIn("was not re-reviewed", out)

    def test_rejecting_a_blocking_finding_pauses_too(self):
        code, _ = self.dispose([{"id": "F-01", "disposition": "fixed", "commit": "abc1234", "proof": PROOF},
                                {"id": "F-02", "disposition": "escalated", "note": "security: human"},
                                {"id": "F-03", "disposition": "rejected_with_evidence",
                                 "note": "test_x shows the guard already rejects the empty page", "proof": PROOF}])
        self.assertEqual(code, 4)
        self.assertEqual(self.receipt()["needs_user"], ["F-02", "F-03"])


class Finalize(ReviewCase):
    def test_finalize_needs_dispositions_and_a_merge(self):
        self.control(findings=[finding("F-01")])
        quiet(review.main, self.cfg, ["review", "T-1"])
        self.assertIn("no published review with dispositions", quiet(review.main, self.cfg, ["finalize", "T-1"])[1])
        path = self.write("disp.json", json.dumps({"dispositions": [
            {"id": "F-01", "disposition": "fixed", "commit": "abc1234", "proof": PROOF}]}))
        self.assertEqual(quiet(review.main, self.cfg, ["dispose", "T-1", "--file", str(path)])[0], 0)
        code, out = quiet(review.main, self.cfg, ["finalize", "T-1"])
        self.assertEqual(code, 2)
        self.assertIn("h review final T-1", out)
        self.assertEqual(quiet(review.main, self.cfg, ["final", "T-1"])[0], 0)
        code, out = quiet(review.main, self.cfg, ["finalize", "T-1"])
        self.assertEqual(code, 2)
        self.assertIn("not merged", out)
        self.git("checkout", "-q", "main")
        self.git("merge", "-q", "--ff-only", "feature")
        code, out = quiet(review.main, self.cfg, ["finalize", "T-1"])
        self.assertEqual(code, 0, out)
        self.assertEqual(state.read(self.cfg, "T-1")["status"], "done")
        self.assertIsNone(state.active_ticket(self.cfg))

    def test_finalize_needs_the_final_head_merged_not_the_reviewed_one(self):
        self.control(findings=[finding("F-01")])
        quiet(review.main, self.cfg, ["review", "T-1"])
        path = self.write("disp.json", json.dumps({"dispositions": [
            {"id": "F-01", "disposition": "fixed", "commit": "abc1234", "proof": PROOF}]}))
        self.assertEqual(quiet(review.main, self.cfg, ["dispose", "T-1", "--file", str(path)])[0], 0)
        reviewed = self.git("rev-parse", "HEAD").strip()
        self.write("src/app/a.py", "fixed after the review\n")
        self.git("commit", "-qm", "fix after the human answered", "--", "src/app/a.py")
        self.assertEqual(quiet(review.main, self.cfg, ["final", "T-1"])[0], 0)
        self.assertNotEqual(self.receipt()["final_head"], reviewed)
        self.git("checkout", "-q", "main")
        self.git("merge", "-q", "--ff-only", reviewed)
        code, out = quiet(review.main, self.cfg, ["finalize", "T-1"])
        self.assertEqual(code, 2)
        self.assertIn("not merged", out)
        self.git("merge", "-q", "--ff-only", "feature")
        code, out = quiet(review.main, self.cfg, ["finalize", "T-1"])
        self.assertEqual(code, 0, out)
        self.assertEqual(state.read(self.cfg, "T-1")["status"], "done")


class FakeGitHub:
    """The GitHub forge's interface, in memory: a moving head and a picky inline API on demand."""

    name = "github"
    hosts_prs = True

    def __init__(self, cfg):
        self.cfg = cfg
        self.head = None
        self.moves = False
        self.reject_inline = False
        self.reviews, self.comments = [], []

    def view(self, pr):
        from core.tools import proc

        sha = proc.git(self.cfg.root, "rev-parse", "HEAD")[1].strip()
        base = proc.git(self.cfg.root, "rev-parse", "main")[1].strip()
        if self.moves and getattr(self, "_seen", False):
            sha = "f" * 40
        self._seen = True
        return {"number": pr, "url": f"https://github.com/o/r/pull/{pr}", "repo": "o/r", "state": "OPEN",
                "baseRefOid": base, "headRefOid": sha}

    def diff(self, pr, view):
        from core.tools import proc

        return proc.git(self.cfg.root, "diff", f"{view['baseRefOid']}...{view['headRefOid']}")[1]

    def merged(self, pr, head):
        return False, None

    def find_review(self, receipt):
        marker = f"harness-review:{receipt['reviewed_sha']}:summary"
        return next(((i, {}) for i, (body, _) in enumerate(self.reviews) if marker in body), None)

    def post_review(self, receipt, body, comments):
        if comments and self.reject_inline:
            raise review.ReviewBlockedError("gh api failed: line must be part of the diff")
        self.reviews.append((body, comments))
        return len(self.reviews) - 1

    def find_comment(self, receipt, marker):
        return next((i for i, body in enumerate(self.comments) if marker in body), None)

    def post_comment(self, receipt, body):
        self.comments.append(body)
        return len(self.comments) - 1


class GitHubPublishing(ReviewCase):
    config_text = ReviewCase.config_text.replace('forge = "none"', 'forge = "github"')

    def setUp(self):
        super().setUp()
        self.fake = FakeGitHub(self.cfg)  # one PR across commands, as on GitHub

    def h(self, *argv):
        return quiet(review.main, self.cfg, list(argv), self.fake)

    def test_pr_number_is_required(self):
        self.assertEqual(self.h("review", "T-1")[0], 2)

    def test_moved_head_publishes_nothing(self):
        self.fake.moves = True
        code, out = self.h("review", "T-1", "--pr", "7")
        self.assertEqual(code, 3, out)
        self.assertIn("moved", self.receipt()["reason"])
        self.assertEqual(self.fake.reviews, [])

    def test_inline_rejection_falls_back_to_summary_only(self):
        self.fake.reject_inline = True
        self.control(findings=[finding("F-01")])
        self.assertEqual(self.h("review", "T-1", "--pr", "7")[0], 0)
        self.assertTrue(self.receipt()["inline_fallback"])
        body, comments = self.fake.reviews[0]
        self.assertEqual(comments, [])
        self.assertIn("Findings not on a diff line", body)

    def test_a_changed_second_dispose_is_posted_and_recorded_once(self):
        self.control(findings=[finding("F-01", category="security")])
        self.assertEqual(self.h("review", "T-1", "--pr", "7")[0], 0)

        def dispose(item):
            path = self.write("disp.json", json.dumps({"dispositions": [{"id": "F-01", **item}]}))
            return self.h("dispose", "T-1", "--file", str(path))[0]

        self.assertEqual(dispose({"disposition": "escalated", "note": "security: human decides"}), 4)
        pause = signals.emit(self.cfg, "human_pause", "T-1", detail={"class": "technical", "question": "fix F-01?"})
        signals.resolve(self.cfg, pause["id"], "A: fix it")
        fixed = {"disposition": "fixed", "commit": "abc1234", "proof": PROOF, "decision": pause["id"]}
        self.assertEqual(dispose(fixed), 0)
        self.assertEqual(dispose(fixed), 0)  # a re-run of the same dispositions posts nothing new
        counts = [r["detail"]["counts"] for r in signals.load(self.cfg) if r["type"] == "review_disposition"]
        self.assertEqual([c["fixed"] for c in counts], [0, 1])
        self.assertEqual(len(self.fake.comments), 2)

    def test_pending_receipt_is_published_without_a_second_review(self):
        self.control(findings=[finding("F-01")])
        receipt = review.fresh_review(self.cfg, self.fake, 7, self.fake.view(7), None)
        state.record_review(self.cfg, "T-1", receipt)
        self.control(exit=9)  # a second reviewer run would now fail
        self.assertEqual(self.h("review", "T-1", "--pr", "7")[0], 0)
        self.assertEqual(self.receipt()["outcome"], "published")


class GitHubMarkers(ReviewCase):
    def test_only_the_forge_accounts_own_markers_count(self):
        sha = "a" * 40
        forge = forge_mod.GitHubForge(self.cfg)
        forge._viewer = lambda: "bot"
        pages = {
            "repos/o/r/pulls/7/reviews": [{"id": 1, "user": {"login": "intruder"}, "body": forge_mod.marker(sha, "summary")},
                                          {"id": 2, "user": {"login": "bot"}, "body": forge_mod.marker(sha, "summary")}],
            "repos/o/r/pulls/7/comments": [{"id": 10, "user": {"login": "bot"}, "pull_request_review_id": 2,
                                            "body": forge_mod.marker(sha, "F-01")},
                                           {"id": 11, "user": {"login": "intruder"}, "pull_request_review_id": 2,
                                            "body": forge_mod.marker(sha, "F-02")}],
        }
        forge._list = lambda endpoint: pages[endpoint]
        self.assertEqual(forge.find_review({"repo": "o/r", "pr": 7, "reviewed_sha": sha}), (2, {"F-01": 10}))


class Helpers(ReviewCase):
    def test_commentable_lines_are_added_and_context_lines(self):
        diff = "diff --git a/x b/x\n--- a/x\n+++ b/x\n@@ -1,3 +1,3 @@\n keep\n-old\n+new\n keep2\n"
        self.assertEqual(review.commentable_lines(diff), {"x": {1, 2, 3}})

    def test_always_escalate_must_be_schema_categories(self):
        self.write(".harness/config.toml", self.config_text.replace('"isolation"]', '"tenant_isolation"]'))
        from core.records import config

        with self.assertRaises(config.ConfigError):
            review.settings(config.load(self.root))

    def test_prompt_has_no_unfilled_placeholders(self):
        prompt = lenses._render_prompt(self.cfg, pr=7, base="b" * 40, head="c" * 40)
        self.assertFalse(re.findall(r"\{[a-z_]+\}", prompt))
        self.assertIn("toy", prompt)


class RefuseLeaks(GitRepoCase):
    def test_every_string_in_the_parts_is_scanned_and_names_no_value(self):
        token = "ghp_" + "a" * 36
        review.refuse_leaks(self.cfg, "lens output", {"findings": [{"title": "fine"}]}, "also fine")
        with self.assertRaises(review.ReviewBlockedError) as caught:
            review.refuse_leaks(self.cfg, "lens output", {"findings": [{"evidence": f"key {token}"}]})
        self.assertIn("lens output failed the secret/personal-data scan", str(caught.exception))
        self.assertNotIn(token, str(caught.exception))
        self.assertTrue(str(caught.exception).endswith("; nothing published"))
        with self.assertRaises(state.StateError):
            review.refuse_leaks(self.cfg, "disposition text", token, error=state.StateError)
        with self.assertRaises(review.ReviewBlockedError) as caught:
            review.refuse_leaks(self.cfg, "arbiter output", token, publishing=False)
        self.assertNotIn("nothing published", str(caught.exception))
