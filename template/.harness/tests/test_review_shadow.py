"""The six-lens shadow review: ``h review shadow`` and the shadow judgements in ``dispose``.

The evidence builder is the real vendored node script, run against a real git repository; the
coordinator is a fake that checks its inputs and returns controlled JSON. Tests that need node
are skipped without it, and ``h selftest`` says so.
"""

import json
import os
import re
import shutil
import subprocess
import unittest
from pathlib import Path

from test_review import ReviewCase, finding, quiet

import review
import signals
import state

NODE = shutil.which("node")
SKILL = Path(review.__file__).resolve().parents[2] / ".claude" / "skills" / "pr-review"

FAKE_SHADOW = r'''import json, os, re, sys
prompt = sys.stdin.read()
ctrl = json.load(open(os.environ["SHADOW_CTRL"]))
head = re.search(r"head `([0-9a-f]{40})`", prompt).group(1)
evidence = sys.argv[2]
manifest = json.load(open(os.path.join(evidence, "manifest.json")))
seen = {lens: sorted({r for item in manifest["packets"][lens].get("selected", []) for r in item["reasons"]})
        for lens in manifest["packets"]}
sources = {lens: open(os.path.join(evidence, "packets", lens + ".md")).read().count("../contracts/")
           for lens in manifest["packets"]}
open(os.environ["SHADOW_CTRL"] + ".seen", "w").write(json.dumps({"reasons": seen, "sources": sources,
                                                                  "prompt": prompt}))
lenses = ctrl.get("lenses", ["security", "requirements", "architecture", "test-coverage", "regression", "performance"])
out = {"schema_version": "1", "reviewed_sha": head, "review_complete": ctrl.get("complete", True),
       "incomplete_reason": None if ctrl.get("complete", True) else "a lens timed out",
       "summary": "Shadow summary.",
       "lenses": [{"lens": l, "dispatch": "parallel", "effective_model": "m", "finding_count": 0} for l in lenses],
       "findings": ctrl.get("findings", [])}
open(sys.argv[1], "w").write(json.dumps(out))
'''

SHADOW_CONFIG = '''
[review.shadow]
enabled = true
command = "python3 \\"$SHADOW_TOOL\\" {output} {evidence}"
model = "other-family-2"

[review.shadow.lenses.security]
paths = { money = '^src/app/' }
notes = ["Money paths are critical."]

[[review.shadow.sources]]
lens = "architecture"
paths = '^src/app/'
source = "docs/app-rules.md"
'''


def sfinding(sid, lens="security", severity="major", confidence=90, **extra):
    return {"id": sid, "lens": lens, "severity": severity, "rule_id": "rule-x", "file": "src/app/a.py",
            "line": 1, "snippet": "one", "title": f"shadow {sid}", "evidence": "input x gives y",
            "confidence": confidence, "confirmed_by": "packet", **extra}


class ShadowCase(ReviewCase):
    config_text = ReviewCase.config_text + SHADOW_CONFIG

    def setUp(self):
        # Parent setUp commits the base (branch main) after writing these, so they are trusted base files.
        super().setUp()
        source = Path(review.__file__).resolve().parents[1] / "review"
        for name in ("shadow-prompt.md", "shadow-schema.json"):
            self.write(f".harness/review/{name}", (source / name).read_text())
        shutil.copytree(SKILL, self.root / ".claude" / "skills" / "pr-review")
        self.write(".harness/checklists/review-focus.md", "# Invariants\n- money is never lost\n")
        self.write("docs/app-rules.md", "# App rules\n")
        tool = self.write("tools/fake_shadow.py", FAKE_SHADOW)
        self.sctrl = self.root / "sctrl.json"
        self.shadow_control()
        saved = {k: os.environ.get(k) for k in ("SHADOW_TOOL", "SHADOW_CTRL")}
        os.environ.update({"SHADOW_TOOL": str(tool), "SHADOW_CTRL": str(self.sctrl)})
        self.addCleanup(lambda: [os.environ.pop(k, None) if v is None else os.environ.__setitem__(k, v)
                                 for k, v in saved.items()])
        self.write(".gitignore", ".harness/run/\n.git-test-global\nctrl.json*\nsctrl.json*\ndisp.json\n")
        # Rebuild the base so the skill, the invariants and the rules exist in main, then the change.
        self.git("checkout", "-q", "main")
        self.commit_all("shadow inputs")
        self.git("checkout", "-q", "-B", "feature")
        self.write("src/app/a.py", "import os\none\ntwo\nthree token\n")
        self.commit_all("feat: more a")
        self.control(findings=[finding("F-01")])
        self.assertEqual(quiet(review.main, self.cfg, ["review", "T-1"])[0], 0)

    def shadow_control(self, **ctrl):
        self.sctrl.write_text(json.dumps(ctrl))

    def seen(self):
        return json.loads(Path(str(self.sctrl) + ".seen").read_text())

    def shadow(self):
        return quiet(review.main, self.cfg, ["shadow", "T-1"])


@unittest.skipUnless(NODE, "node is not installed: the shadow review's evidence builder needs it")
class Shadow(ShadowCase):
    def test_records_findings_apart_and_publishes_nothing(self):
        self.shadow_control(findings=[sfinding("S-01"), sfinding("S-02", "integration", "minor")])
        code, out = self.shadow()
        self.assertEqual(code, 0, out)
        receipt = self.receipt()
        self.assertEqual([f["id"] for f in receipt["shadow"]["findings"]], ["S-01", "S-02"])
        self.assertEqual([f["id"] for f in receipt["findings"]], ["F-01"])
        self.assertIn("published nowhere", out)
        verdicts = [r["detail"] for r in signals.load(self.cfg) if r["type"] == "review_verdict"]
        self.assertEqual(verdicts[-1]["outcome"], "shadow")
        self.assertEqual(verdicts[-1]["by_lens"]["integration"], 1)
        code, out = self.shadow()
        self.assertIn("already recorded", out)

    def test_project_lens_config_and_invariants_reach_the_packets(self):
        self.assertEqual(self.shadow()[0], 0)
        seen = self.seen()
        self.assertIn("project-money", seen["reasons"]["security"])
        # review-focus.md goes to every lens; the path-triggered source only to architecture.
        self.assertEqual(seen["sources"]["regression"], 1)
        self.assertEqual(seen["sources"]["architecture"], 2)
        self.assertIn("other-family-2", seen["prompt"])
        self.assertFalse(re.findall(r"\{[a-z_]+\}", seen["prompt"]))

    def test_untrustworthy_output_is_blocked_and_never_blocks_the_ticket(self):
        cases = {"incomplete": {"complete": False}, "missing lens": {"lenses": ["security"]},
                 "below the floor": {"findings": [sfinding("S-01", confidence=50)]},
                 "secret": {"findings": [sfinding("S-01", evidence="key AKIA" + "A" * 16)]}}
        for name, ctrl in cases.items():
            with self.subTest(name):
                self.shadow_control(**ctrl)
                code, out = self.shadow()
                self.assertEqual(code, 3, out)
                receipt = self.receipt()
                self.assertNotIn("shadow", receipt)
                self.assertIn("reason", receipt["shadow_blocked"])
        path = self.write("disp.json", json.dumps({"dispositions": [
            {"id": "F-01", "disposition": "fixed", "commit": "abc1234"}]}))
        self.assertEqual(quiet(review.main, self.cfg, ["dispose", "T-1", "--file", str(path)])[0], 0)

    def test_a_moved_head_is_refused(self):
        self.write("src/app/a.py", "fixed\n")
        self.commit_all("fix")
        code, out = self.shadow()
        self.assertEqual(code, 3)
        self.assertIn("before any correction is pushed", out)

    def test_missing_node_blocks(self):
        self.write(".harness/config.toml", self.config_text.replace('model = "other-family-2"',
                                                                    'model = "other-family-2"\nnode = "no-such-node"'))
        import config

        code, out = quiet(review.main, config.load(self.root), ["shadow", "T-1"])
        self.assertEqual(code, 3)
        self.assertIn("needs node", out)

    def test_the_vendored_skill_validates(self):
        res = subprocess.run([NODE, str(SKILL / "fixtures" / "validate-skill.mjs")], capture_output=True, text=True,
                             check=False)
        self.assertEqual(res.returncode, 0, res.stderr)


@unittest.skipUnless(NODE, "node is not installed: the shadow review's evidence builder needs it")
class Judgements(ShadowCase):
    def setUp(self):
        super().setUp()
        self.shadow_control(findings=[sfinding("S-01"), sfinding("S-02", "performance")])
        self.assertEqual(self.shadow()[0], 0)

    def dispose(self, judgements):
        path = self.write("disp.json", json.dumps({
            "dispositions": [{"id": "F-01", "disposition": "fixed", "commit": "abc1234"}],
            "shadow_judgements": judgements}))
        return quiet(review.main, self.cfg, ["dispose", "T-1", "--file", str(path)])

    def test_every_shadow_finding_needs_a_judgement(self):
        good = {"id": "S-01", "judgement": "confirmed_new", "note": "reproduced with a probe"}
        for name, items in {
            "missing": [good],
            "unknown id": [good, {"id": "S-09", "judgement": "not_reproduced", "note": "n"}],
            "bad judgement": [good, {"id": "S-02", "judgement": "duplicate_of_gpt", "note": "n"}],
            "no note": [good, {"id": "S-02", "judgement": "not_reproduced", "note": " "}],
            "twice": [good, good, {"id": "S-02", "judgement": "not_reproduced", "note": "n"}],
        }.items():
            with self.subTest(name):
                code, out = self.dispose(items)
                self.assertEqual(code, 2, out)

    def test_judgements_are_recorded_with_their_source(self):
        code, out = self.dispose([{"id": "S-01", "judgement": "confirmed_new", "note": "reproduced"},
                                  {"id": "S-02", "judgement": "duplicate_of_primary", "note": "same as F-01"}])
        self.assertEqual(code, 0, out)
        self.assertEqual([j["judgement"] for j in self.receipt()["shadow_judgements"]],
                         ["confirmed_new", "duplicate_of_primary"])
        rows = [r for r in signals.load(self.cfg) if r["type"] == "review_disposition"][-1]["detail"]["findings"]
        self.assertEqual([r["source"] for r in rows], ["primary", "shadow:security", "shadow:performance"])


class ShadowSettings(ReviewCase):
    def test_off_by_default(self):
        self.control(findings=[])
        quiet(review.main, self.cfg, ["review", "T-1"])
        code, out = quiet(review.main, self.cfg, ["shadow", "T-1"])
        self.assertEqual(code, 2)
        self.assertIn("off", out)

    def test_needs_a_published_review(self):
        code, out = quiet(review.main, self.cfg, ["shadow", "T-1"])
        self.assertEqual(code, 2)
        self.assertIn("after the primary review is published", out)

    def test_judgements_without_a_shadow_are_refused(self):
        with self.assertRaises(state.StateError):
            review.validate_judgements({"findings": []}, [{"id": "S-01"}])

    def test_config_is_validated(self):
        import config

        for name, extra in {
            "unknown lens": "[review.shadow.lenses.style]\npaths = { a = 'x' }\n",
            "bad regex": "[review.shadow.lenses.security]\npaths = { a = '(' }\n",
            "bad source": "[[review.shadow.sources]]\nlens = 'nope'\npaths = 'x'\nsource = 'a.md'\n",
            "bad runtime": "[review.shadow]\nruntime = 'other'\n",
        }.items():
            with self.subTest(name):
                self.write(".harness/config.toml", self.config_text + extra)
                with self.assertRaises(state.StateError):
                    review.shadow_settings(config.load(self.root))

    def test_lens_config_carries_only_builder_keys(self):
        conf = {"lenses": {"security": {"paths": {"a": "x"}, "junk": 1}}, "sources": [], "layers": {"L": "^a/"}}
        self.assertEqual(review.lens_config(conf),
                         {"lenses": {"security": {"paths": {"a": "x"}}}, "sources": [], "layers": {"L": "^a/"}})
