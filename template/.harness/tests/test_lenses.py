"""The six lenses are the review; proof by run; the final head; the arbiter; the canary.

The reviewer is a fake script that answers as a lens, the organiser or the arbiter from a
control file, so nothing here needs a model. Most tests replace the node evidence builder with a
stub that writes one packet per lens; the tests marked for node run the real vendored builder.
"""

import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from support import BIN
from test_review import PROOF, ReviewCase, quiet

from core.records import config
from commands.many import configcmd
from commands.review import canary
from commands.review import lenses
from core.rules import pause
from commands.review import review
from commands.run import retro
from commands.run import signalcmd
from core.records import signals
from core.records import state

NODE = shutil.which("node")
TEMPLATE = Path(review.__file__).resolve().parents[4]
SKILL = TEMPLATE / ".claude" / "skills" / "pr-review"
CANARY = TEMPLATE / ".harness" / "review" / "canary"

FAKE = r'''import json, os, re, shutil, sys
prompt = sys.stdin.read()
ctl = os.environ["LENS_CTRL"]
ctrl = json.load(open(ctl))
def log(name):
    open(ctl + ".calls", "a").write(name + "\n")
def out(obj):
    open(sys.argv[1], "w").write(json.dumps(obj))
m = re.match(r"<!-- lens:([a-z-]+) -->", prompt)
if m:
    lens = m.group(1)
    log(lens)
    open(ctl + "." + lens + ".prompt", "w").write(prompt)
    if lens in ctrl.get("fail", []):
        sys.exit(5)
    head = re.search(r"head `([0-9a-f]{40})`", prompt).group(1)
    packet = re.search(r"Your evidence packet: `([^`]+)`", prompt).group(1)
    text = open(packet).read()
    open(ctl + "." + lens + ".packet", "w").write(text)
    manifest = os.path.join(os.path.dirname(os.path.dirname(packet)), "manifest.json")
    if os.path.isfile(manifest):
        shutil.copy(manifest, ctl + ".manifest")
    nonce = text.strip().splitlines()[-1].split(": ")[-1]
    if lens in ctrl.get("bad_nonce", []):
        nonce = "0" * 32
    out({"schema_version": "1", "lens": lens, "reviewed_sha": head, "complete": lens not in ctrl.get("incomplete", []),
         "incomplete_reason": None, "packet_nonce": nonce, "findings": ctrl.get("findings", {}).get(lens, [])})
    sys.exit(0)
if prompt.startswith("# Organise"):
    log("organiser")
    open(ctl + ".organiser", "w").write(prompt)
    head = re.search(r"at ([0-9a-f]{40})", prompt).group(1)
    raw = json.loads(prompt.split("<!-- raw-findings -->")[1].split("<!-- /raw-findings -->")[0])
    ids = [f["raw_id"] for f in raw]
    groups = ctrl.get("groups")
    if groups is None:
        groups = [[i] for i in ids]
    mode = ctrl.get("organiser")
    if mode == "drop":
        groups = groups[1:]
    elif mode == "invent":
        groups = groups + [["security:99"]]
    elif mode == "twice":
        groups = groups + [[ids[0]]]
    out({"schema_version": "1", "reviewed_sha": head, "summary": "Grouped by topic.",
         "groups": [{"sources": g, "topic": "topic of " + g[0]} for g in groups]})
    sys.exit(0)
if prompt.startswith("# Second opinion"):
    log("arbiter")
    open(ctl + ".arbiter", "w").write(prompt)
    if ctrl.get("arbiter_exit"):
        sys.exit(ctrl["arbiter_exit"])
    if len(sys.argv) > 2:
        open(ctl + ".arbiter.argv", "w").write(sys.argv[2])
    if "arbiter_raw" in ctrl:
        out(ctrl["arbiter_raw"])
        sys.exit(0)
    answer = {"schema_version": "1", "decision": "decide", "answer": "AC-01 settles it", "recommendation": "take A",
              "smallest_compliant_alternative": "A as written", "consequences": "none beyond the AC",
              "confidence": 80, "option": "A"}
    receipt = ctrl.get("arbiter_receipt", "echo")
    found = re.search(r"Your question packet: `([^`]+)`", prompt)
    if found and receipt != "none":
        text = open(found.group(1)).read()
        open(ctl + ".arbiter.packets", "a").write(json.dumps({"path": found.group(1), "text": text}) + "\n")
        nonce = text.strip().splitlines()[-1].split(": ")[-1]
        first = ctl + ".arbiter.first"
        if not os.path.exists(first):
            open(first, "w").write(nonce)
        if receipt == "wrong":
            nonce = "f" * 32
        elif receipt == "replay":
            nonce = open(first).read()
        answer["packet_nonce"] = nonce
    out(answer)
    sys.exit(0)
sys.exit(9)
'''

LENS_CONFIG = '\n[review.lenses.security]\npaths = { money = \'^src/app/\' }\nnotes = ["Money paths are critical."]\n'


def lf(file="src/app/a.py", line=1, severity="major", category="correctness", confidence=90, title="a defect",
       evidence="input x gives y"):
    return {"severity": severity, "category": category, "rule_id": "rule-x", "file": file, "line": line,
            "title": title, "evidence": evidence, "confidence": confidence, "confirmed_by": "packet anchor"}


class LensCase(ReviewCase):
    config_text = ReviewCase.config_text.replace('mode = "single"', 'mode = "lenses"').replace(
        'command = "python3 \\"$REVIEW_TOOL\\" {output}"', 'command = "python3 \\"$LENS_TOOL\\" {output}"') + LENS_CONFIG
    real_builder = False

    def setUp(self):
        super().setUp()
        source = Path(review.__file__).resolve().parents[3] / "review"
        for name in ("lens-prompt.md", "lens-schema.json", "organiser-prompt.md", "organiser-schema.json",
                     "arbiter-prompt.md", "arbiter-schema.json"):
            self.write(f".harness/review/{name}", (source / name).read_text())
        tool = self.write("tools/fake_lens.py", FAKE)
        self.lctrl = self.root / "lctrl.json"
        self.lens_control()
        saved = {k: os.environ.get(k) for k in ("LENS_TOOL", "LENS_CTRL")}
        os.environ.update({"LENS_TOOL": str(tool), "LENS_CTRL": str(self.lctrl)})
        self.addCleanup(lambda: [os.environ.pop(k, None) if v is None else os.environ.__setitem__(k, v)
                                 for k, v in saved.items()])
        self.built = []
        if not self.real_builder:
            patcher = mock.patch.object(lenses, "_build_packets", self.fake_build)
            patcher.start()
            self.addCleanup(patcher.stop)

    def fake_build(self, cfg, conf, lens_conf, workdir, diff, base, head):
        evidence = workdir / "evidence"
        (evidence / "packets").mkdir(parents=True)
        for lens in lenses.LENSES:
            (evidence / "packets" / f"{lens}.md").write_text(f"# {lens} packet\n\nthe selected hunks\n")
        log = subprocess.run(["git", "log", "-1", "--format=%s"], cwd=workdir / "head", capture_output=True,
                             text=True, check=False).stdout.strip()
        self.built.append({"lens_conf": lens_conf, "diff": diff, "base": base, "head": head, "subject": log,
                           "files": sorted(p.relative_to(workdir / "head").as_posix()
                                           for p in (workdir / "head").rglob("*") if p.is_file()
                                           and ".git" not in p.parts)})
        return evidence

    def lens_control(self, **ctrl):
        self.lctrl.write_text(json.dumps(ctrl))

    def calls(self):
        path = Path(str(self.lctrl) + ".calls")
        return path.read_text().split() if path.is_file() else []

    def run_review(self):
        return quiet(review.main, self.cfg, ["review", "T-1"])


class LensReview(LensCase):
    def test_publishes_one_review_composed_from_the_lenses_own_text(self):
        self.lens_control(findings={
            "security": [lf(severity="blocking", category="security", title="token logged")],
            "regression": [lf(title="same place, other words"), lf(line=2, severity="minor", confidence=55)],
            "performance": [lf(line=2, title="slow loop")]},
            groups=[["security:01", "regression:01"], ["performance:01"]])
        code, out = self.run_review()
        self.assertEqual(code, 0, out)
        receipt = self.receipt()
        self.assertEqual(receipt["mode"], "lenses")
        first, second = receipt["findings"]
        self.assertEqual((first["id"], first["lens"], first["lenses"], first["title"]),
                         ("F-01", "security", ["security", "regression"], "token logged"))
        self.assertEqual(first["sources"], ["security:01", "regression:01"])
        self.assertTrue(first["must_escalate"])
        self.assertEqual((second["lens"], second["topic"]), ("performance", "topic of performance:01"))
        meta = {m["lens"]: m for m in receipt["lenses"]}
        self.assertEqual(meta["regression"]["dropped_low_confidence"], 1)
        self.assertIn("### security", out)
        _, comments = review.build_review(receipt)
        self.assertTrue(comments[0]["body"].startswith("**[security] [blocking] token logged** · topic of security:01"))
        self.assertIn("also raised by regression", comments[0]["body"])
        self.assertIn("security lens", comments[0]["body"])
        verdict = [r for r in signals.load(self.cfg) if r["type"] == "review_verdict"][-1]["detail"]
        self.assertEqual((verdict["mode"], verdict["dropped_low_confidence"], verdict["min_confidence"]),
                         ("lenses", 1, 60))
        self.assertEqual(sorted(c for c in self.calls() if c != "organiser"), sorted(lenses.LENSES))

    def test_escalation_follows_any_source(self):
        self.lens_control(findings={"requirements": [lf(severity="blocking")],
                                    "security": [lf(severity="minor", category="security")]},
                          groups=[["requirements:01", "security:01"]])
        self.assertEqual(self.run_review()[0], 0)
        (only,) = self.receipt()["findings"]
        self.assertEqual((only["lens"], only["category"], only["must_escalate"]), ("requirements", "correctness", True))

    def test_no_findings_needs_no_organiser(self):
        self.assertEqual(self.run_review()[0], 0)
        self.assertNotIn("organiser", self.calls())
        self.assertEqual(self.receipt()["findings"], [])

    def test_an_untrustworthy_lens_blocks_the_whole_review(self):
        for ctrl, fragment in [({"bad_nonce": ["performance"]}, "did not read its packet"),
                               ({"fail": ["architecture"]}, "lens architecture"),
                               ({"incomplete": ["security"]}, "incomplete review"),
                               ({"findings": {"security": [lf(category="style")]}}, "not in"),
                               ({"findings": {"security": [lf(confidence=101)]}}, "above maximum")]:
            with self.subTest(fragment=fragment):
                state.record_review(self.cfg, "T-1", {"outcome": "none"})
                self.lens_control(**ctrl)
                code, out = self.run_review()
                self.assertEqual(code, 3, out)
                self.assertIn(fragment, self.receipt()["reason"])

    def test_the_organiser_may_only_partition(self):
        for mode, fragment in [("drop", "dropped"), ("invent", "invented"), ("twice", "placed findings in two groups")]:
            with self.subTest(mode=mode):
                state.record_review(self.cfg, "T-1", {"outcome": "none"})
                self.lens_control(findings={"security": [lf()], "regression": [lf(line=2)]}, organiser=mode)
                code, out = self.run_review()
                self.assertEqual(code, 3, out)
                self.assertIn(f"organiser {fragment}", self.receipt()["reason"])

    def test_prompts_are_filled_and_findings_cannot_fill_them(self):
        self.lens_control(findings={"security": [lf(evidence="text with {head_sha} and {raw_findings}")]})
        self.assertEqual(self.run_review()[0], 0)
        lens_prompt = Path(str(self.lctrl) + ".security.prompt").read_text()
        self.assertFalse(re.findall(r"\{[a-z_]+\}", lens_prompt))
        self.assertIn("≥ 60% confidence", lens_prompt)
        organiser = Path(str(self.lctrl) + ".organiser").read_text()
        self.assertIn('"raw_id": "security:01"', organiser)
        self.assertIn("text with {head_sha} and {raw_findings}", organiser)
        self.assertEqual(self.built[-1]["lens_conf"]["lenses"]["security"]["paths"], {"money": "^src/app/"})

    def test_the_bar_is_configurable(self):
        self.write(".harness/config.toml", self.config_text.replace('mode = "lenses"', 'mode = "lenses"\nmin_confidence = 95'))
        self.cfg = config.load(self.root)
        self.lens_control(findings={"security": [lf(confidence=90)]})
        self.assertEqual(self.run_review()[0], 0)
        self.assertEqual(self.receipt()["findings"], [])
        self.assertIn("≥ 95% confidence", Path(str(self.lctrl) + ".security.prompt").read_text())


class Settings(LensCase):
    def reload(self, text):
        self.write(".harness/config.toml", text)
        return config.load(self.root)

    def test_the_shadow_section_is_refused_with_a_pointer(self):
        cfg = self.reload(self.config_text + "\n[review.shadow]\nenabled = true\n")
        with self.assertRaises(config.ConfigError) as caught:
            review.settings(cfg)
        self.assertIn("[review.lenses", str(caught.exception))

    def test_values_are_validated(self):
        for name, text in {
            "mode": self.config_text.replace('mode = "lenses"', 'mode = "both"'),
            "bar": self.config_text.replace('mode = "lenses"', 'mode = "lenses"\nmin_confidence = 120'),
            "workers": self.config_text.replace('mode = "lenses"', 'mode = "lenses"\nlens_workers = 0'),
        }.items():
            with self.subTest(name):
                with self.assertRaises(config.ConfigError):
                    review.settings(self.reload(text))
        for name, extra in {
            "unknown lens": "[review.lenses.style]\npaths = { a = 'x' }\n",
            "bad regex": "[review.lenses.architecture]\npaths = { a = '(' }\n",
            "bad source": "[[review.lenses.sources]]\nlens = 'nope'\npaths = 'x'\nsource = 'a.md'\n",
        }.items():
            with self.subTest(name):
                # h config and preflight refuse it, with the review's own message; loading the
                # config does not (the guard loads it on every write and stays light)
                errors = configcmd.section_errors(self.reload(self.config_text + extra))
                self.assertEqual(len(errors), 1, errors)
                self.assertIn("review.lenses", errors[0])

    def test_shadow_judgements_are_refused(self):
        self.assertEqual(self.run_review()[0], 0)
        path = self.write("disp.json", json.dumps({"dispositions": [], "shadow_judgements": []}))
        code, out = quiet(review.main, self.cfg, ["dispose", "T-1", "--file", str(path)])
        self.assertEqual(code, 2)
        self.assertIn("retired", out)


class ProofAndFinal(LensCase):
    def setUp(self):
        super().setUp()
        self.lens_control(findings={"security": [lf(category="security")], "regression": [lf(line=2)],
                                    "performance": [lf(line=2, severity="minor", title="slow")]})
        self.assertEqual(self.run_review()[0], 0)
        self.ids = {f["lens"]: f["id"] for f in self.receipt()["findings"]}

    def dispose(self, regression, performance):
        items = [{"id": self.ids["security"], "disposition": "escalated", "note": "security: human decides"},
                 {"id": self.ids["regression"], **regression}, {"id": self.ids["performance"], **performance}]
        path = self.write("disp.json", json.dumps({"dispositions": items}))
        return quiet(review.main, self.cfg, ["dispose", "T-1", "--file", str(path)])

    def test_a_fix_or_a_rejection_needs_a_proof(self):
        fixed = {"disposition": "fixed", "commit": "abc1234"}
        rejected = {"disposition": "rejected_with_evidence", "note": "the run shows the loop is bounded by the page size"}
        for name, (reg, perf, fragment) in {
            "fix without proof": (fixed, {**rejected, "proof": PROOF}, "needs a proof"),
            "rejection without proof": ({**fixed, "proof": PROOF}, rejected, "needs a proof"),
            "both kinds": ({**fixed, "proof": {**PROOF, "no_run": "a comment has no behaviour"}},
                           {**rejected, "proof": PROOF}, "not both"),
            "short reason": ({**fixed, "proof": PROOF}, {**rejected, "proof": {"no_run": "slow"}}, "at least 20"),
            "no output": ({**fixed, "proof": {"command": "pytest x"}}, {**rejected, "proof": PROOF}, "needs a proof"),
        }.items():
            with self.subTest(name):
                code, out = self.dispose(reg, perf)
                self.assertEqual(code, 2, out)
                self.assertIn(fragment, out)

    def test_proofs_are_recorded_posted_and_counted(self):
        long_output = "x" * 1500 + " 1 passed"
        code, out = self.dispose(
            {"disposition": "fixed", "commit": "abc1234", "proof": {**PROOF, "output": long_output, "test": "t::x"}},
            {"disposition": "rejected_with_evidence", "note": "only a comment changed: no behaviour to run at all",
             "proof": {"no_run": "the finding is about a docstring"}})
        self.assertEqual(code, 4, out)  # the security finding is escalated
        self.assertIn("| Proof |", out)
        self.assertIn("`pytest tests/test_a.py::test_x` (t::x)", out)
        self.assertIn("no run: the finding is about a docstring", out)
        kept = {d["id"]: d for d in self.receipt()["dispositions"]}
        self.assertEqual(len(kept[self.ids["regression"]]["proof"]["output"]), review.PROOF_OUTPUT_CHARS)
        self.assertNotIn("proof", kept[self.ids["security"]])
        detail = [r for r in signals.load(self.cfg) if r["type"] == "review_disposition"][-1]["detail"]
        self.assertEqual({r["lens"]: r["proof"] for r in detail["findings"]},
                         {"security": "none", "regression": "run", "performance": "no_run"})
        self.assertEqual(detail["by_lens"]["regression"], {"fixed": 1})
        self.assertIn("h review arbitrate", out)

    def test_final_records_the_merged_head(self):
        self.dispose({"disposition": "fixed", "commit": "abc1234", "proof": PROOF},
                     {"disposition": "fixed", "commit": "abc1234", "proof": PROOF})
        self.write("src/app/a.py", "one\ntwo fixed\n")
        self.commit_all("fix after the human answered")
        self.assertEqual(quiet(review.main, self.cfg, ["final", "T-1"])[0], 0)
        receipt = self.receipt()
        self.assertEqual(receipt["final_head"], self.git("rev-parse", "HEAD").strip())
        detail = [r for r in signals.load(self.cfg) if r["type"] == "review_final"][-1]["detail"]
        self.assertTrue(detail["moved_after_dispose"])
        self.assertEqual(detail["dispositions"]["fixed"], 2)
        code, out = quiet(signalcmd.main, self.cfg, ["emit", "--type", "review_final", "--ticket", "T-1"])
        self.assertEqual(code, 2)
        self.assertIn("h review final", out)

    def test_final_needs_dispositions(self):
        code, out = quiet(review.main, self.cfg, ["final", "T-1"])
        self.assertEqual(code, 2)
        self.assertIn("record the dispositions first", out)


class EscalatedThenDecided(LensCase):
    """A security finding goes to the human; once the human has answered, its outcome is recorded."""

    def setUp(self):
        super().setUp()
        self.lens_control(findings={"security": [lf(category="security")], "regression": [lf(line=2)],
                                    "performance": [lf(line=2, severity="minor", title="slow")]})
        self.assertEqual(self.run_review()[0], 0)
        self.ids = {f["lens"]: f["id"] for f in self.receipt()["findings"]}

    def pause(self, answered=True):
        rec = signals.emit(self.cfg, "human_pause", "T-1", detail={"class": "technical",
                                                                    "question": "F-01: fix the timeouts?"})
        if answered:
            signals.resolve(self.cfg, rec["id"], "A: fix it")
        return rec["id"]

    def dispose_security(self, security):
        items = [{"id": self.ids["security"], **security},
                 {"id": self.ids["regression"], "disposition": "fixed", "commit": "abc1234", "proof": PROOF},
                 {"id": self.ids["performance"], "disposition": "fixed", "commit": "abc1234", "proof": PROOF}]
        path = self.write("disp.json", json.dumps({"dispositions": items}))
        return quiet(review.main, self.cfg, ["dispose", "T-1", "--file", str(path)])

    def test_fixed_needs_the_answered_human_decision(self):
        fixed = {"disposition": "fixed", "commit": "abc1234", "proof": PROOF}
        open_pause, other = self.pause(answered=False), "000000000000"
        for name, extra in {"no decision": {}, "unknown decision": {"decision": other},
                            "unanswered decision": {"decision": open_pause}}.items():
            with self.subTest(name):
                code, out = self.dispose_security({**fixed, **extra})
                self.assertEqual(code, 2, out)
                self.assertIn("must be escalated", out)

    def test_an_answered_decision_records_the_fix_and_needs_no_pause(self):
        decision = self.pause()
        code, out = self.dispose_security({"disposition": "fixed", "commit": "abc1234", "proof": PROOF,
                                           "decision": decision})
        self.assertEqual(code, 0, out)
        kept = {d["id"]: d for d in self.receipt()["dispositions"]}
        self.assertEqual(kept[self.ids["security"]]["decision"], decision)
        detail = [r for r in signals.load(self.cfg) if r["type"] == "review_disposition"][-1]["detail"]
        self.assertEqual(detail["counts"]["fixed"], 3)
        self.assertEqual(detail["needs_user"], [])

    def test_a_second_dispose_keeps_the_head_the_first_one_saw(self):
        self.dispose_security({"disposition": "escalated", "note": "security: human decides"})
        first = self.git("rev-parse", "HEAD").strip()
        decision = self.pause()
        self.write("src/app/a.py", "one\ntwo fixed\n")
        self.commit_all("fix after the human answered")
        self.dispose_security({"disposition": "fixed", "commit": "abc1234", "proof": PROOF, "decision": decision})
        self.assertEqual(quiet(review.main, self.cfg, ["final", "T-1"])[0], 0)
        self.assertEqual(self.receipt()["disposed_head"], first)
        detail = [r for r in signals.load(self.cfg) if r["type"] == "review_final"][-1]["detail"]
        self.assertTrue(detail["moved_after_dispose"])

    def test_a_dispose_after_final_needs_a_fresh_final(self):
        """``final`` records the head the human merges; a dispose after it reopens that record."""
        self.dispose_security({"disposition": "escalated", "note": "security: human decides"})
        self.assertEqual(quiet(review.main, self.cfg, ["final", "T-1"])[0], 0)
        decision = self.pause()
        self.dispose_security({"disposition": "fixed", "commit": "abc1234", "proof": PROOF, "decision": decision})
        self.assertNotIn("final_at", self.receipt())
        code, out = quiet(review.main, self.cfg, ["finalize", "T-1"])
        self.assertEqual(code, 2, out)
        self.assertIn("h review final T-1", out)


class ArbiterHelpers:
    """Asks through `h review arbitrate`; mixed into a LensCase (the per-AC files of WF-178 use it too)."""

    def enable(self, extra="enabled = true\n"):
        self.write(".harness/config.toml", self.config_text + "\n[review.arbiter]\n" + extra)
        self.cfg = config.load(self.root)

    def ask(self, pause_class="technical", question="Take A or B?\nA: keep the guard\nB: drop it", ticket="T-1"):
        with mock.patch.object(review.sys, "stdin", io.StringIO(question)):
            return quiet(review.main, self.cfg, ["arbitrate", ticket, "--class", pause_class, "--question-file", "-"])

    def pause(self):
        return [r for r in signals.load(self.cfg) if r["type"] == "human_pause"][-1]

    def packets(self):
        """Every question packet the fake arbiter read, in order: the temp folder is gone by now."""
        path = Path(str(self.lctrl) + ".arbiter.packets")
        return [json.loads(line) for line in path.read_text().splitlines()] if path.is_file() else []

    def assert_unavailable(self, code, out):
        self.assertEqual(code, 0, out)
        detail = self.pause()["detail"]
        self.assertNotIn("arbiter", detail)
        self.assertEqual(detail["arbiter_status"], "unavailable")
        self.assertIn("did not read its packet", detail["arbiter_reason"])
        self.assertNotIn("advice only", out)
        self.assertIn("No arbiter answer (unavailable). Ask the human without one.", out)


class Arbiter(ArbiterHelpers, LensCase):
    def test_off_by_default_still_records_the_pause(self):
        code, out = self.ask()
        self.assertEqual(code, 0, out)
        pause = self.pause()
        self.assertEqual((pause["detail"]["class"], pause["detail"]["arbiter_status"]), ("technical", "off"))
        self.assertIn("A: keep the guard", pause["detail"]["question"])
        self.assertIn(f"--ref {pause['id']}", out)
        self.assertNotIn("arbiter", self.calls())

    def test_a_long_question_keeps_its_options(self):
        body = "context line\n" * 900  # about 11,700 characters
        options = "Options:\nA. keep the guard\nB. drop it"
        err = io.StringIO()
        with mock.patch.object(review.sys, "stderr", err):
            code, out = self.ask(question="Q: which one?\n" + body + options)
        self.assertEqual(code, 0, out)
        recorded = self.pause()["detail"]["question"]
        self.assertLessEqual(len(recorded), pause.QUESTION_CHARS)
        self.assertTrue(recorded.startswith("Q: which one?"))
        self.assertTrue(recorded.endswith(options))
        self.assertRegex(recorded, r"… \[\d+ characters cut\] …")
        self.assertIn("were cut from its middle", err.getvalue() + str(out))
        self.assertEqual(pause.cut_question("short"), ("short", 0))

    def test_a_second_opinion_is_attached_as_advice(self):
        self.enable()
        code, out = self.ask(question="Take {lens} A or B?")
        self.assertEqual(code, 0, out)
        self.assertEqual(self.pause()["detail"]["arbiter"]["option"], "A")
        self.assertIn("advice only", out)
        self.assertIn("The human still decides", out)
        prompt = Path(str(self.lctrl) + ".arbiter").read_text()
        self.assertEqual(len(self.packets()), 1)
        self.assertIn("Take {lens} A or B?", self.packets()[0]["text"])
        self.assertFalse(re.findall(r"\{(?!lens\})[a-z_]+\}", prompt))
        self.assertIn("security, data_loss, isolation", prompt)

    def test_a_non_object_answer_is_unavailable(self):
        self.enable()
        self.lens_control(arbiter_raw=[])
        code, out = self.ask()
        self.assertEqual(code, 0, out)
        self.assertEqual(self.pause()["detail"]["arbiter_status"], "unavailable")

    def test_a_packet_placeholder_gets_the_packet_path(self):
        self.enable('enabled = true\ncommand = "python3 \\"$LENS_TOOL\\" {output} {packet}"\n')
        code, out = self.ask()
        self.assertEqual(code, 0, out)
        self.assertIn("advice only", out)
        self.assertEqual(Path(str(self.lctrl) + ".arbiter.argv").read_text(), self.packets()[-1]["path"])

    def test_human_only_classes_and_failures(self):
        self.enable()
        for pause_class in ("merge", "foundation", "compliance", "adr"):
            with self.subTest(pause_class):
                self.assertEqual(self.ask(pause_class)[0], 0)
                self.assertEqual(self.pause()["detail"]["arbiter_status"], "human_only")
        self.assertNotIn("arbiter", self.calls())
        self.lens_control(arbiter_exit=3)
        self.assertEqual(self.ask()[0], 0)
        self.assertEqual(self.pause()["detail"]["arbiter_status"], "unavailable")
        self.assertEqual(self.ask(ticket="T-9")[0], 0)
        self.assertIn("h state draft", self.pause()["detail"]["arbiter_reason"])

    def test_bad_questions_are_refused(self):
        self.assertEqual(self.ask(question="  ")[0], 2)
        self.assertEqual(self.ask(question="the key is AKIA" + "B" * 16)[0], 2)
        self.assertEqual(self.ask(pause_class="whim")[0], 2)

    def test_agreement_is_counted_from_the_answer(self):
        self.enable()
        for answer in ("A: keep it", "B, drop it", None):
            self.ask()
            if answer:
                signals.resolve(self.cfg, self.pause()["id"], answer)
        self.ask("merge")
        out = retro.summarize(signals.load(self.cfg))["arbiter"]
        self.assertEqual((out["answered"], out["agreed"], out["disagreed"]), (3, 1, 1))
        self.assertEqual(out["by_status"], {"answered": 3, "human_only": 1})


class Canary(LensCase):
    def canary(self, case):
        return quiet(canary.main, self.cfg, [str(case)])

    def test_the_shipped_seeded_case_is_blind_and_scored(self):
        self.lens_control(findings={
            "security": [lf("src/catalog/paging.py", 14, confidence=95)],
            "regression": [lf("src/catalog/paging.py", 23)],
            "test-coverage": [lf("tests/test_paging.py", 15)],
            "requirements": [lf("tests/test_paging.py", 15, confidence=40)],
            "architecture": [lf("src/catalog/store.py", None)]})
        before = len(signals.load(self.cfg))
        code, out = self.canary(CANARY / "pagination-seeded")
        self.assertEqual(code, 0, out)
        report = json.loads(out[out.index("{"):])
        self.assertEqual((report["caught"], report["of"], report["dropped_low_confidence"]), (3, 3, 1))
        self.assertEqual([e["file"] for e in report["extra"]], ["src/catalog/store.py"])
        self.assertTrue(report["planted"])
        built = self.built[-1]
        self.assertEqual(built["subject"], "change")
        self.assertIn("+    start = page * size", built["diff"])
        self.assertEqual(built["lens_conf"], {"lenses": {}, "sources": [], "layers": {}})
        self.assertFalse([f for f in built["files"] if not f.startswith(".review/")
                          and ("canary" in f or f.endswith(("case.json", ".patch")))])
        self.assertEqual(len(signals.load(self.cfg)), before)  # the canary records nothing

    def test_a_miss_and_the_bar(self):
        self.lens_control(findings={"security": [lf("src/catalog/paging.py", 14)],
                                    "performance": [lf("tests/test_paging.py", 15)]})
        code, out = self.canary(CANARY / "pagination-seeded")
        self.assertEqual(code, 1, out)
        report = json.loads(out[out.index("{"):])
        self.assertEqual([d["caught"] for d in report["defects"]], [True, False, False])
        self.assertEqual(len(report["extra"]), 1)  # performance may not catch S3

    def test_the_sharing_case_scores_each_defect_on_its_lines(self):
        # one hit per defect, on the planted line that holds it, by a lens allowed to catch it
        self.lens_control(findings={"regression": [lf("src/docs/access.py", 16)],
                                    "security": [lf("src/docs/access.py", 21)],
                                    "test-coverage": [lf("tests/test_access.py", 32)],
                                    "performance": [lf("src/docs/access.py", 21)]})
        code, out = self.canary(CANARY / "sharing-seeded")
        self.assertEqual(code, 0, out)
        report = json.loads(out[out.index("{"):])
        self.assertEqual((report["caught"], report["of"]), (3, 3))
        self.assertEqual([e["lens"] for e in report["extra"]], ["performance"])  # not a lens of H2
        self.assertEqual(report["lens_rules"], "case")
        self.assertEqual(self.built[-1]["lens_conf"]["lenses"],
                         {"security": {"paths": {"access-control": "^src/docs/access\\.py$"}}})
        built = self.built[-1]["diff"]
        self.assertIn("now <= share.expires_at", built)
        self.assertIn('can_read("cy", doc(Share(group="eng", revoked=True))', built)

    def case_with_rules(self, rules):
        case = Path(tempfile.mkdtemp()) / "c"
        self.addCleanup(shutil.rmtree, case.parent)
        shutil.copytree(CANARY / "sharing-seeded", case)
        (case / "lenses.toml").write_text(rules)
        return case

    def test_a_case_lens_file_is_checked(self):
        for name, rules, fragment in [
                ("notes", "[security]\nnotes = ['look at the group branch']\n", "notes"),
                ("bad regex", "[security]\npaths = { a = '(' }\n", "invalid regex"),
                ("unknown lens", "[style]\npaths = { a = 'x' }\n", "unknown lens")]:
            with self.subTest(name):
                code, out = self.canary(self.case_with_rules(rules))
                self.assertEqual(code, 2, out)
                self.assertIn(fragment, out)

    def test_a_commit_case_may_not_bring_lens_rules(self):
        case = self.case_with_rules("[security]\npaths = { a = 'x' }\n")
        shutil.rmtree(case / "tree")
        data = json.loads((case / "case.json").read_text())
        (case / "case.json").write_text(json.dumps({**data, "base": "HEAD~1", "head": "HEAD"}))
        with self.assertRaises(canary.CanaryError) as ctx:
            canary._load_case(case)
        self.assertIn("tree/ case", str(ctx.exception))

    def test_the_clean_case_counts_noise(self):
        self.lens_control(findings={"security": [lf("src/catalog/paging.py", 14)]})
        code, out = self.canary(CANARY / "pagination-clean")
        self.assertEqual(code, 0, out)
        report = json.loads(out[out.index("{"):])
        self.assertEqual((report["of"], len(report["extra"]), report["planted"]), (0, 1, False))
        self.assertEqual((report["lens_rules"], self.built[-1]["lens_conf"]["lenses"]), ("default", {}))
        self.assertNotIn("+    start = page * size", self.built[-1]["diff"])

    def test_a_commit_case_keeps_the_heads_message_and_refuses_a_checkout_with_cases(self):
        base = self.git("rev-parse", "main").strip()
        head = self.git("rev-parse", "HEAD").strip()
        case = self.root.parent / f"{self.root.name}-case"
        self.addCleanup(shutil.rmtree, case, ignore_errors=True)
        case.mkdir()
        (case / "ac.md").write_text("AC-01\n")
        (case / "case.json").write_text(json.dumps({"base": base, "head": head, "expected": [
            {"id": "S1", "what": "wrong value", "file": "src/app/a.py", "lines": [2, 2]}]}))
        (case / "seeded.patch").write_text(
            "--- a/src/app/a.py\n+++ b/src/app/a.py\n@@ -1,2 +1,2 @@\n one\n-two\n+zwei\n")
        self.lens_control(findings={"regression": [lf("src/app/a.py", 2)]})
        code, out = self.canary(case)
        self.assertEqual(code, 0, out)
        self.assertEqual(self.built[-1]["subject"], "feat: a")
        self.assertIn("+zwei", self.built[-1]["diff"])
        self.assertEqual(self.built[-1]["lens_conf"]["lenses"]["security"]["paths"], {"money": "^src/app/"})
        self.write(".harness/review/canary/x/case.json", "{}")
        self.commit_all("cases")
        (case / "case.json").write_text(json.dumps({"base": base, "head": self.git("rev-parse", "HEAD").strip(),
                                                    "expected": []}))
        code, out = self.canary(case)
        self.assertEqual(code, 2)
        self.assertIn("would not be blind", out)

    def test_h_dispatches_review_canary_to_canary(self):
        res = subprocess.run([sys.executable, str(BIN / "h"), "review", "canary"], cwd=self.root,
                             capture_output=True, text=True)
        self.assertEqual(res.returncode, 2, res.stderr)
        self.assertIn("h review canary", res.stderr)

    def test_malformed_cases(self):
        case = self.root.parent / f"{self.root.name}-bad"
        self.addCleanup(shutil.rmtree, case, ignore_errors=True)
        case.mkdir()
        (case / "ac.md").write_text("x\n")
        for name, body in {"neither base": {"expected": []},
                           "bad row": {"head": "a", "base": "b", "expected": [{"id": "S1"}]},
                           "bad lens": {"head": "a", "base": "b", "expected": [
                               {"id": "S1", "what": "w", "file": "f", "lines": [1, 1], "lenses": ["style"]}]}}.items():
            with self.subTest(name):
                (case / "case.json").write_text(json.dumps(body))
                self.assertEqual(self.canary(case)[0], 2)

    def test_score(self):
        expected = [{"id": "S1", "what": "w", "file": "f.py", "lines": [3, 5], "lenses": ["security"]}]
        results = {lens: {"findings": []} for lens in lenses.LENSES}
        results["security"]["findings"] = [lf("f.py", None, confidence=70)]
        results["regression"]["findings"] = [lf("f.py", 4)]
        out = canary.score(expected, results, 60)
        self.assertEqual((out["caught"], len(out["extra"])), (1, 1))
        self.assertEqual(canary.score(expected, results, 80)["defects"][0]["below_bar"],
                         [{"lens": "security", "confidence": 70}])


@unittest.skipUnless(NODE, "node is not installed: the lenses' evidence builder needs it")
class RealBuilder(LensCase):
    real_builder = True

    def setUp(self):
        super().setUp()
        shutil.copytree(SKILL, self.root / ".claude" / "skills" / "pr-review")
        self.write(".harness/checklists/review-focus.md", "# Invariants\n- money is never lost\n")
        self.write(".gitignore", ".harness/run/\n.git-test-global\nctrl.json*\nlctrl.json*\ndisp.json\n")
        self.git("checkout", "-q", "main")
        self.commit_all("review inputs")
        self.git("checkout", "-q", "-B", "feature")
        self.write("src/app/a.py", "import os\none\ntwo\nthree token\n")
        self.commit_all("feat: more a")

    def test_packets_carry_the_project_rules_and_end_with_the_nonce(self):
        code, out = self.run_review()
        self.assertEqual(code, 0, out)
        for lens in lenses.LENSES:
            last = Path(f"{self.lctrl}.{lens}.packet").read_text().strip().splitlines()[-1]
            self.assertRegex(last, r"^packet-nonce: [0-9a-f]{32}$")
        manifest = json.loads(Path(f"{self.lctrl}.manifest").read_text())
        reasons = {r for item in manifest["packets"]["security"].get("selected", []) for r in item["reasons"]}
        self.assertIn("project-money", reasons)

    def test_missing_node_blocks(self):
        self.write(".harness/config.toml", self.config_text.replace('mode = "lenses"', 'mode = "lenses"\nnode = "no-such-node"'))
        self.cfg = config.load(self.root)
        code, out = self.run_review()
        self.assertEqual(code, 3)
        self.assertIn("needs node", self.receipt()["reason"])

    def test_the_vendored_skill_validates(self):
        res = subprocess.run([NODE, str(SKILL / "fixtures" / "validate-skill.mjs")], capture_output=True, text=True,
                             check=False)
        self.assertEqual(res.returncode, 0, res.stderr)


class Shipped(unittest.TestCase):
    """The template's own review inputs: schemas parse, the bar matches, the cases are sound."""

    def test_schema_categories_agree(self):
        lens = json.loads((TEMPLATE / ".harness/review/lens-schema.json").read_text())
        single = json.loads((TEMPLATE / ".harness/review/review-schema.json").read_text())
        pick = lambda s: s["properties"]["findings"]["items"]["properties"]["category"]["enum"]  # noqa: E731
        self.assertEqual(pick(lens), pick(single))
        self.assertEqual(lens["properties"]["lens"]["enum"], list(lenses.LENSES))

    def test_prompts_name_no_project(self):
        for name in ("lens-prompt.md", "organiser-prompt.md", "arbiter-prompt.md"):
            text = (TEMPLATE / ".harness/review" / name).read_text()
            self.assertNotRegex(text.lower(), r"django|tenant|lgpd|kotlin|pulumi|firstmate")

    def test_cases_load(self):
        cases = sorted(p.name for p in CANARY.iterdir() if p.is_dir())
        self.assertEqual(cases, ["pagination-clean", "pagination-seeded", "sharing-clean", "sharing-seeded"])
        for case in cases:
            with self.subTest(case):
                loaded = canary._load_case(CANARY / case)
                self.assertTrue(loaded["ac_text"].strip())
