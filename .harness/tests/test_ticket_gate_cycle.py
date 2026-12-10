import contextlib
import io
import json
import os
import stat

from support import GitRepoCase, RepoCase

from core.records import config
from commands.many import configcmd
from commands.many import cycle
from commands.gates import gate
from commands.run import preflight
from core.records import signals
from core.records import state
from commands.review import status as status_mod
from commands.run import ticket

GOOD = """+++
id           = "T-1"
title        = "Create a check-in and read it back"
type         = "story"
area         = "core"
traces_to    = ["FR-12", "NFR-04"]
complexity   = "medium"
dependencies = []
assumptions  = ["ASSUMPTION: the note is optional"]
+++

## Description
Why: FR-12.

## Scope
In: check-ins. Out: export.

## Acceptance criteria
### AC-01: create
Given a signed-in user
And a valid body
When they submit a check-in
Then it is stored and returned with status 201

### AC-02: reject
Given an anonymous caller
When they submit a check-in
Then the answer is 401 and nothing is stored
"""


def run_quiet(fn, *args):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = fn(*args)
    return code, out.getvalue(), err.getvalue()


def run_preflight(cfg):
    """Preflight with the section errors its callers collect (``configcmd.section_errors``)."""
    return preflight.run(cfg, configcmd.section_errors(cfg))


class Validate(RepoCase):
    def errors(self, text, name="T-1", known=("T-1",)):
        return ticket.validate_text(self.cfg, text, name, set(known))

    def test_good_ticket_is_valid(self):
        self.assertEqual(self.errors(GOOD), [])

    def test_front_matter_rules(self):
        cases = [
            (GOOD.replace('type         = "story"', 'type = "epic"'), "type must be one of"),
            (GOOD.replace('traces_to    = ["FR-12", "NFR-04"]', "traces_to = []"), "at least one"),
            (GOOD.replace('"FR-12"', '"REQ-12"'), "not an FR-/NFR-/UC- id"),
            (GOOD.replace('area         = "core"', 'area = "nowhere"'), "is not an [areas.*]"),
            (GOOD.replace('complexity   = "medium"\n', ""), "'complexity' is required"),
            (GOOD.replace("dependencies = []", 'dependencies = ["T-9"]'), "has no ticket file"),
            (GOOD.replace('"ASSUMPTION: the note', '"the note'), "must start with 'ASSUMPTION:'"),
            (GOOD.replace("+++\n\n", 'owner = "x"\n+++\n\n', 1), "unknown key 'owner'"),
            (GOOD.replace('id           = "T-1"', 'id = "X1"'), "does not match project.ticket_pattern"),
        ]
        for text, fragment in cases:
            with self.subTest(fragment=fragment):
                self.assertTrue(any(fragment in e for e in self.errors(text)), self.errors(text))

    def test_ac_rules(self):
        cases = [
            (GOOD.replace("### AC-02", "### AC-03"), "expected AC-02"),
            (GOOD.replace("Then the answer is 401", "Then the answer is 401\nThen nothing is logged"), "more than one 'Then'"),
            (GOOD.replace("and nothing is stored\n", "\nAnd nothing is stored\n"), "a step after 'Then'"),
            (GOOD.replace("When they submit a check-in\nThen it", "Then it"), "missing a 'When'"),
            (GOOD.replace("## Acceptance criteria", "## Criteria"), "missing section '## Acceptance criteria'"),
        ]
        for text, fragment in cases:
            with self.subTest(fragment=fragment):
                self.assertTrue(any(fragment in e for e in self.errors(text)), self.errors(text))

    def test_missing_front_matter_and_file_name_mismatch(self):
        self.assertIn("front-matter", self.errors("# no front matter")[0])
        self.assertTrue(any("differs from the file name" in e for e in self.errors(GOOD, name="T-2")))

    def test_cli_validates_the_tracker_dir_and_resolves_dependencies_in_the_batch(self):
        self.write("work/tickets/T-1.md", GOOD)
        self.write("work/tickets/T-2.md", GOOD.replace('"T-1"', '"T-2"').replace("dependencies = []", 'dependencies = ["T-1"]'))
        self.write("work/tickets/README.md", "not a ticket")
        code, out, _ = run_quiet(ticket.main, self.cfg, ["validate"])
        self.assertEqual(code, 0, out)
        self.assertIn("2/2 valid", out)
        self.write("work/tickets/T-3.md", GOOD.replace('"T-1"', '"T-3"').replace("### AC-02", "### AC-05"))
        self.assertEqual(run_quiet(ticket.main, self.cfg, ["validate"])[0], 1)
        self.assertEqual(run_quiet(ticket.main, self.cfg, ["validate", "T-1"])[0], 0)  # an id, not only a path
        self.assertEqual(run_quiet(ticket.main, self.cfg, ["validate", "T-3"])[0], 1)


class ShowAndSync(RepoCase):
    def test_show_local(self):
        self.write("work/tickets/T-1.md", GOOD)
        code, out, _ = run_quiet(ticket.main, self.cfg, ["show", "T-1"])
        self.assertEqual((code, out), (0, GOOD))
        self.assertEqual(run_quiet(ticket.main, self.cfg, ["show", "T-2"])[0], 2)

    def test_sync_requires_allowed_paths_then_is_a_noop_for_local(self):
        self.write("work/tickets/T-1.md", GOOD)
        code, _, err = run_quiet(ticket.main, self.cfg, ["sync", "T-1"])
        self.assertEqual(code, 1)
        self.assertIn("allowed_paths is missing", err)
        self.write("work/tickets/T-1.md", GOOD.replace("dependencies = []", 'dependencies = []\nallowed_paths = ["src/app/**"]'))
        code, out, _ = run_quiet(ticket.main, self.cfg, ["sync", "T-1"])
        self.assertEqual(code, 0)
        self.assertIn("nothing to mirror", out)


class NoTracker(RepoCase):
    config_text = RepoCase.config_text + '\n[tracker]\nkind = "none"\n'

    def test_the_working_copy_is_the_record_for_show_as_for_sync(self):
        code, _, err = run_quiet(ticket.main, self.cfg, ["show", "T-1"])
        self.assertEqual(code, 2)
        self.assertIn("no ticket file", err)


class GithubTracker(RepoCase):
    config_text = RepoCase.config_text + '\n[tracker]\nkind = "github"\n'

    def setUp(self):
        super().setUp()
        fake = self.write("fakebin/gh", "#!/bin/sh\necho \"gh $*\"\ncat > \"$(dirname \"$0\")/stdin.txt\"\n")
        fake.chmod(fake.stat().st_mode | stat.S_IEXEC)
        saved = os.environ["PATH"]
        os.environ["PATH"] = f"{fake.parent}{os.pathsep}{saved}"
        self.addCleanup(os.environ.__setitem__, "PATH", saved)

    def test_show_maps_the_id_to_an_issue_number(self):
        code, out, _ = run_quiet(ticket.main, self.cfg, ["show", "T-12"])
        self.assertEqual(code, 0)
        self.assertIn("gh issue view 12", out)

    def test_sync_posts_one_comment_with_acs_and_paths(self):
        self.write("work/tickets/T-1.md", GOOD.replace("dependencies = []", 'dependencies = []\nallowed_paths = ["src/app/**"]'))
        code, out, _ = run_quiet(ticket.main, self.cfg, ["sync", "T-1"])
        self.assertEqual(code, 0, out)
        self.assertIn("gh issue comment 1 --body-file -", out)
        body = (self.root / "fakebin/stdin.txt").read_text()
        self.assertIn("### AC-02: reject", body)
        self.assertIn("`src/app/**`", body)


class LinearTracker(RepoCase):
    config_text = RepoCase.config_text + '\n[tracker]\nkind = "linear-mcp"\n'

    def test_show_without_a_working_copy_points_to_the_mcp(self):
        code, _, err = run_quiet(ticket.main, self.cfg, ["show", "T-1"])
        self.assertEqual(code, 2)
        self.assertIn("read T-1 through its MCP", err)
        self.assertIn("work/tickets/T-1.md", err)

    def test_sync_prints_the_block_for_the_mcp(self):
        self.write("work/tickets/T-1.md", GOOD.replace("dependencies = []", 'dependencies = []\nallowed_paths = ["src/app/**"]'))
        code, out, _ = run_quiet(ticket.main, self.cfg, ["sync", "T-1"])
        self.assertEqual(code, 0, out)
        self.assertIn("Post this through its MCP", out)
        self.assertIn("### AC-02: reject", out)
        self.assertIn("`src/app/**`", out)


G0B_CONFIG = (GitRepoCase.config_text
              .replace('loop  = "tdd"', 'loop  = "tdd"\ntest_dirs = ["src/*/tests"]', 1)
              .replace("[gates]\n", '[gates]\narea = "python3 tools/area.py {area_dirs}"\n'
                       'area_always = ["src/shared/tests"]\nfull = ["true", { run = "python3 tools/full.py", cause = "build" }]\n'
                       'security = ["echo scanner-finding; exit 1"]\n', 1))
AREA = """import sys, pathlib
log = pathlib.Path(".harness/run/area.log")
log.parent.mkdir(parents=True, exist_ok=True)
log.write_text(chr(10).join(sys.argv[1:]))
sys.exit(1 if any(pathlib.Path(a).parent.name == "redarea" for a in sys.argv[1:]) else 0)
"""


class Gates(GitRepoCase):
    config_text = G0B_CONFIG

    def setUp(self):
        super().setUp()
        self.write("tools/area.py", AREA)
        self.write("tools/full.py", "import os, sys\nsys.exit(1 if os.path.exists('FULL_RED') else 0)\n")
        for d in ("src/app/tests", "src/billing/tests", "src/shared/tests"):
            self.write(f"{d}/__init__.py", "")
        self.commit_all("tools")
        self.git("branch", "-f", "main")
        state.init(self.cfg, "T-1", "core", ["src/app/**"], ["AC-01"])

    def green_base(self):
        """G0, G0-scope and G0b green: what G2 runs on."""
        for name in ("G0", "G0-scope", "G0b"):
            state.record_gate(self.cfg, "T-1", name, {"ok": True})

    def test_g2_refuses_a_red_missing_or_stale_base(self):
        code, _, err = run_quiet(gate.main, self.cfg, ["full", "T-1"])
        self.assertEqual(code, 2)
        self.assertIn("no G0 record", err)
        self.assertIn("Run h trace T-1 first", err)
        self.green_base()
        state.record_gate(self.cfg, "T-1", "G0b", {"ok": False})
        self.assertIn("the last G0b run was red", run_quiet(gate.main, self.cfg, ["full", "T-1"])[2])
        state.record_gate(self.cfg, "T-1", "G0b", {"ok": True})
        path = state.state_path(self.cfg, "T-1")
        st = json.loads(path.read_text())
        for rec in st["gates"].values():
            rec["at"] = "2020-01-01T00:00:00+00:00"  # the gates ran before the commit below
        path.write_text(json.dumps(st))
        self.write("src/app/late.py", "x = 1\n")  # production code after the gates ran
        self.commit_all("late")
        code, _, err = run_quiet(gate.main, self.cfg, ["full", "T-1", "--base", "main"])
        self.assertEqual(code, 2)
        self.assertIn("older than the last production commit", err)
        self.assertNotIn("G2", state.read(self.cfg, "T-1")["gates"])

    def test_g0b_selects_touched_area_dirs_plus_area_always_as_absolute_paths(self):
        self.write("src/app/x.py", "x")
        self.commit_all()
        code, out, _ = run_quiet(gate.main, self.cfg, ["g0b", "T-1", "--base", "main"])
        self.assertEqual(code, 0, out)
        ran = (self.root / ".harness/run/area.log").read_text().split("\n")
        self.assertEqual(ran, [str(self.root / "src/app/tests"), str(self.root / "src/shared/tests")])
        self.assertTrue(state.read(self.cfg, "T-1")["gates"]["G0b"]["ok"])

    def test_g0b_skips_verify_only_areas_and_keeps_area_always(self):
        cfg = config.load(self.root)
        dirs, notes = gate.area_dirs(cfg, ["ops/x.yaml"])
        self.assertEqual(dirs, ["src/shared/tests"])
        self.assertIn("area ops: verify-only, no G0b", gate.area_dirs(cfg, ["ops/x.yaml", "ops/y"])[1][0])

    def test_full_runs_every_command_and_signals_each_red_one(self):
        self.green_base()
        self.write("FULL_RED", "")
        code, out, _ = run_quiet(gate.main, self.cfg, ["full", "T-1"])
        self.assertEqual(code, 1)
        self.assertIn("full[0]: rc=0", out)
        self.assertIn("full[1]: rc=1", out)
        failures = [r for r in signals.load(self.cfg) if r["type"] == "gate_failure"]
        self.assertEqual(failures[-1]["detail"]["check"], "full:full[1]")
        self.assertEqual(failures[-1]["detail"]["cause"], "build")  # the entry's own cause
        self.assertFalse(state.read(self.cfg, "T-1")["gates"]["G2"]["ok"])

    def test_run_checks_runs_every_check_and_records_each_red_one(self):
        checks = [("x", "exit 3", "lint"), ("y", "true", "test")]
        with contextlib.redirect_stdout(io.StringIO()):
            red = gate.run_checks(self.cfg, "T-1", "build", checks, marker="m", source="h gate",
                                  check_prefix="full:", extra={"ac": "AC-01"})
        self.assertEqual(red, ["x"])
        failures = [r for r in signals.load(self.cfg) if r["type"] == "gate_failure"]
        self.assertEqual(len(failures), 1)
        detail = failures[0]["detail"]
        self.assertEqual(set(detail), {"check", "rc", "cause", "detail", "ac"})
        self.assertEqual((detail["check"], detail["rc"], detail["cause"], detail["ac"]), ("full:x", 3, "lint", "AC-01"))
        self.assertEqual(failures[0]["phase"], "build")

    def test_a_check_that_names_no_cause_is_filed_under_its_gates_default(self):
        cfg = config.load(self.root)
        full = {name: cause for name, _, cause in gate.commands(cfg, "full", "T-1", None)[0]}
        self.assertEqual(full["full[0]"], "test")   # a plain string entry
        self.assertEqual(full["full[1]"], "build")  # the entry's own cause wins
        cfg.raw["runtime"] = {"up": "true", "prepare": ["true", {"run": "true", "cause": "seed"}]}
        prepare = {name: cause for name, _, cause in gate.commands(cfg, "prepare", "T-1", None)[0]}
        self.assertEqual(prepare, {"up[0]": "runtime", "prepare[0]": "runtime", "prepare[1]": "seed"})

    def test_full_runs_the_harness_selftest_first(self):
        from unittest import mock

        self.green_base()
        cases = {"green": ("true", 0), "red": ("false", 1)}
        for name, (command, expected) in cases.items():
            with self.subTest(name), mock.patch.dict(os.environ), \
                    mock.patch.object(gate, "selftest_command", return_value=command):
                os.environ.pop(gate.SELFTEST_ENV, None)
                code, out, _ = run_quiet(gate.main, self.cfg, ["full", "T-1"])
                self.assertEqual(code, expected, out)
                self.assertLess(out.index("selftest: rc="), out.index("full[0]: rc="))
        failures = [r for r in signals.load(self.cfg) if r["type"] == "gate_failure"]
        self.assertEqual(failures[-1]["detail"]["check"], "full:selftest")
        self.assertEqual(failures[-1]["detail"]["cause"], "test")

    def test_selftest_step_is_skipped_inside_selftest_and_when_switched_off(self):
        from unittest import mock

        with mock.patch.dict(os.environ, {gate.SELFTEST_ENV: "1"}):
            self.assertNotIn("selftest", [n for n, *_ in gate.commands(self.cfg, "full", "T-1", None)[0]])
        with mock.patch.dict(os.environ):
            os.environ.pop(gate.SELFTEST_ENV, None)
            self.assertEqual(gate.commands(self.cfg, "full", "T-1", None)[0][0][0], "selftest")
            for value, expected in (("false", None), ('"yes"', ValueError)):
                self.write(".harness/config.toml", self.config_text.replace("[gates]", f"[gates]\nselftest = {value}"))
                cfg = config.load(self.root)
                if expected is ValueError:
                    with self.assertRaises(ValueError):
                        gate.commands(cfg, "full", "T-1", None)
                else:
                    self.assertNotIn("selftest", [n for n, *_ in gate.commands(cfg, "full", "T-1", None)[0]])

    def test_security_prints_scanner_output_without_a_signal(self):
        code, out, _ = run_quiet(gate.main, self.cfg, ["security", "T-1"])
        self.assertEqual(code, 1)
        self.assertIn("scanner-finding", out)
        self.assertFalse([r for r in signals.load(self.cfg) if r["type"] == "gate_failure"])

    def test_gate_needs_an_armed_ticket(self):
        self.assertEqual(run_quiet(gate.main, self.cfg, ["full", "T-9"])[0], 2)


class SecurityNotConfigured(GitRepoCase):
    def test_says_no_scanner_configured_and_passes(self):
        state.init(self.cfg, "T-1", "core", ["src/app/**"], ["AC-01"])
        code, out, _ = run_quiet(gate.main, self.cfg, ["security", "T-1"])
        self.assertEqual(code, 0)
        self.assertIn("no scanner configured", out)
        for name in ("G0", "G0-scope", "G0b"):
            state.record_gate(self.cfg, "T-1", name, {"ok": True})
        code, _, err = run_quiet(gate.main, self.cfg, ["full", "T-1"])
        self.assertEqual(code, 2)  # full is required
        self.assertIn("[gates] full is required", err)


class PreflightWorktree(GitRepoCase):
    def test_dirty_worktree_fails_but_evidence_and_signals_are_exempt(self):
        self.write("work/handoffs/core/T-1-x.md", "x")
        signals.emit(self.cfg, "abort", "T-1", detail={"reason": "x"})
        self.assertTrue(run_preflight(self.cfg)[0])
        self.write("src/app/stray.py", "x")
        ok, lines = run_preflight(self.cfg)
        self.assertFalse(ok)
        self.assertTrue(any("worktree is dirty" in line and "src/app/stray.py" in line for line in lines))

    def test_active_ticket_must_resolve(self):
        state.init(self.cfg, "T-1", "core", ["src/app/**"], ["AC-01"], handoff="work/handoffs/core/T-1-x.md")
        ok, lines = run_preflight(self.cfg)
        self.assertFalse(ok)
        self.assertTrue(any("does not exist" in line for line in lines))
        self.write("work/handoffs/core/T-1-x.md", "x")
        self.assertTrue(run_preflight(self.cfg)[0])

    def test_tracked_files_that_gitignore_covers_are_a_warning_not_a_failure(self):
        ok, lines = run_preflight(self.cfg)
        self.assertFalse([line for line in lines if "ignored by .gitignore" in line])
        self.write("src/app/__pycache__/m.cpython-312.pyc", "x")
        self.commit_all("tracked bytecode")
        self.write(".gitignore", "__pycache__/\n")
        self.commit_all("ignore bytecode")
        ok, lines = run_preflight(self.cfg)
        self.assertTrue(ok, lines)
        warned = [line for line in lines if "ignored by .gitignore" in line]
        self.assertEqual(len(warned), 1, lines)
        self.assertIn("warn", warned[0])
        self.assertIn("src/app/__pycache__/m.cpython-312.pyc", warned[0])


class Cycle(GitRepoCase):
    def fake_agent(self, script):
        fake = self.write("fakebin/claude", "#!/bin/sh\n" + script)
        fake.chmod(fake.stat().st_mode | stat.S_IEXEC)
        self.git("add", "-A")
        self.git("commit", "-qm", "fake agent")
        saved = os.environ["PATH"]
        os.environ["PATH"] = f"{fake.parent}{os.pathsep}{saved}"
        self.addCleanup(os.environ.__setitem__, "PATH", saved)

    def test_refuses_bypass_mode_and_bad_ticket(self):
        self.assertEqual(run_quiet(cycle.main, self.cfg, ["T-1", "--permission-mode", "bypassPermissions"])[0], 2)
        self.assertEqual(run_quiet(cycle.main, self.cfg, ["nope"])[0], 2)

    def test_dry_run_prints_the_capped_invocation(self):
        code, out, _ = run_quiet(cycle.main, self.cfg, ["T-1", "--dry-run", "--max-turns", "9"])
        self.assertEqual(code, 0, out)
        self.assertIn("claude -p '/ticket-run T-1' --permission-mode acceptEdits --max-turns 9", out)

    def test_passes_the_project_settings_explicitly(self):
        # an untrusted workspace drops .claude/settings.json allow rules in `claude -p`
        _, out, _ = run_quiet(cycle.main, self.cfg, ["T-1", "--dry-run"])
        self.assertIn(f"--settings {self.root / '.claude' / 'settings.json'}", out)

    def test_exit_0_without_in_review_is_failure(self):
        self.fake_agent("exit 0\n")
        state.init(self.cfg, "T-1", "core", ["src/app/**"], ["AC-01"])
        self.assertEqual(run_quiet(cycle.main, self.cfg, ["T-1"])[0], 3)

    def test_in_review_is_success(self):
        self.fake_agent("exit 0\n")
        state.init(self.cfg, "T-1", "core", ["src/app/**"], ["AC-01"])
        self.pass_audit()
        status_mod.set_status(self.cfg, "T-1", "in_review")
        self.assertEqual(run_quiet(cycle.main, self.cfg, ["T-1"])[0], 0)

    def test_agent_exit_code_is_passed_through(self):
        self.fake_agent("exit 7\n")
        self.assertEqual(run_quiet(cycle.main, self.cfg, ["T-1"])[0], 7)

    def test_timeout_aborts_the_ticket(self):
        self.fake_agent("sleep 5\n")
        state.init(self.cfg, "T-1", "core", ["src/app/**"], ["AC-01"])
        self.assertEqual(run_quiet(cycle.main, self.cfg, ["T-1", "--timeout", "1"])[0], 124)
        self.assertEqual(state.read(self.cfg, "T-1")["status"], "aborted")

    def test_failed_preflight_starts_nothing(self):
        self.write("src/app/stray.py", "x")
        code, _, err = run_quiet(cycle.main, self.cfg, ["T-1", "--dry-run"])
        self.assertEqual(code, 1)
        self.assertIn("nothing was started", err)


class ConfigKeys(RepoCase):
    def test_red_mode_and_test_dirs_are_validated(self):
        self.write(".harness/config.toml", self.config_text + '\n[ac]\nred = "sometimes"\n')
        with self.assertRaises(config.ConfigError):
            config.load(self.root)
        self.write(".harness/config.toml", self.config_text + '\n[ac]\nred = "per-ac"\n')
        config.load(self.root)
        self.write(".harness/config.toml", self.config_text.replace('loop  = "tdd"', 'loop  = "tdd"\ntest_dirs = "src/*/tests"', 1))
        with self.assertRaises(config.ConfigError):
            config.load(self.root)
