import contextlib
import io
import json
import subprocess
import sys

from support import BIN, RepoCase

import render
import signals


class Signals(RepoCase):
    def cli(self, *argv):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = signals.main(self.cfg, list(argv))
        return code, out.getvalue(), err.getvalue()

    def test_emit_appends_one_line_and_creates_the_store(self):
        signals.emit(self.cfg, "gate_failure", "T-1", phase="g2", detail={"check": "lint"})
        lines = self.cfg.signals_store.read_text().splitlines()
        self.assertEqual(len(lines), 1)
        self.assertEqual(json.loads(lines[0])["type"], "gate_failure")

    def test_rejects_unknown_type_bad_ticket_and_bad_detail(self):
        for args in [("nope", "T-1"), ("abort", "X-1"), ("abort", "T-1x")]:
            with self.subTest(args=args), self.assertRaises(signals.SignalError):
                signals.emit(self.cfg, *args)
        with self.assertRaises(signals.SignalError):
            signals.emit(self.cfg, "abort", "T-1", detail=["x"])
        with self.assertRaises(signals.SignalError):
            signals.emit(self.cfg, "abort", "T-1", detail={"x": object()})

    def test_dash_ticket_is_harness_level(self):
        self.assertEqual(signals.emit(self.cfg, "hook_noop", "-")["ticket"], "-")

    def test_newlines_in_detail_stay_on_one_line(self):
        signals.emit(self.cfg, "abort", "T-1", detail={"reason": "a\nb\nc"})
        self.assertEqual(len(self.cfg.signals_store.read_text().splitlines()), 1)

    def test_resolve_appends_and_load_folds(self):
        rec = signals.emit(self.cfg, "gate_failure", "T-1")
        other = signals.emit(self.cfg, "gate_failure", "T-1")
        signals.resolve(self.cfg, rec["id"], "fixed")
        self.assertEqual(len(self.cfg.signals_store.read_text().splitlines()), 3)
        by_id = {r["id"]: r for r in signals.load(self.cfg)}
        self.assertEqual(by_id[rec["id"]]["resolved"], "fixed")
        self.assertIsNone(by_id[other["id"]]["resolved"])
        with self.assertRaises(signals.SignalError):
            signals.resolve(self.cfg, "nope", "x")

    def test_corrupt_lines_are_skipped_and_missing_store_is_empty(self):
        self.assertEqual(signals.load(self.cfg), [])
        signals.emit(self.cfg, "abort", "T-1")
        with self.cfg.signals_store.open("a") as fh:
            fh.write('{"half": \n')
        self.assertEqual(len(signals.load(self.cfg)), 1)

    def test_cli_emit_round_trip_and_owned_types(self):
        code, out, _ = self.cli("emit", "--type", "test_escape", "--ticket", "T-1", "--kv", "ac=AC-01",
                                "--detail-json", '{"n": 2}')
        self.assertEqual(code, 0)
        rec = signals.load(self.cfg)[-1]
        self.assertEqual(rec["id"], out.strip())
        self.assertEqual(rec["detail"], {"ac": "AC-01", "n": 2})
        for owned in signals.OWNED_TYPES:
            with self.subTest(owned=owned):
                code, _, err = self.cli("emit", "--type", owned, "--ticket", "T-1")
                self.assertEqual(code, 2)
                self.assertIn("emitted only by", err)

    def test_cli_never_raises(self):
        self.assertEqual(self.cli("emit", "--type", "bogus", "--ticket", "T-1")[0], 2)
        self.assertEqual(self.cli("emit", "--type", "abort", "--ticket", "T-1", "--detail-json", "[1]")[0], 2)
        self.assertEqual(self.cli("frobnicate")[0], 2)


class Render(RepoCase):
    def test_settings_route_writes_and_bash_through_the_guard(self):
        settings = render.build(self.cfg)
        hook = settings["hooks"]["PreToolUse"][0]
        for tool in ("Write", "Edit", "MultiEdit", "NotebookEdit", "Bash"):
            self.assertIn(tool, hook["matcher"].split("|"))
        self.assertIn("pretooluse.py", hook["hooks"][0]["command"])

    def test_permissions_come_from_config(self):
        perms = render.build(self.cfg)["permissions"]
        self.assertEqual(perms["allow"][0], render.ENTRY_ALLOW)
        self.assertIn("Bash(make:*)", perms["allow"])
        self.assertEqual(perms["deny"], ["Bash(git push --force:*)", "Bash(gh pr merge:*)"])

    def test_check_detects_drift(self):
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(render.main(self.cfg, ["--check"]), 1)
            self.assertEqual(render.main(self.cfg, []), 0)
            self.assertEqual(render.main(self.cfg, ["--check"]), 0)
            self.write(".claude/settings.json", "{}")
            self.assertEqual(render.main(self.cfg, ["--check"]), 1)


class EntryPoint(RepoCase):
    """End to end through ``h`` and the hook shim, as Claude Code would call them."""

    def h(self, *argv, stdin=""):
        return subprocess.run([sys.executable, str(BIN / "h"), *argv], cwd=self.root, input=stdin,
                              capture_output=True, text=True, timeout=30)

    def test_config_check_and_state_via_h(self):
        self.assertEqual(self.h("config", "check").returncode, 0)
        res = self.h("state", "init", "T-3", "--area", "core", "--allowed-path", "src/**", "--ac", "AC-01")
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertEqual(self.h("state", "active").stdout.strip(), "T-3")

    def test_hook_shim_blocks_out_of_scope_write(self):
        self.h("state", "init", "T-3", "--area", "core", "--allowed-path", "src/**", "--ac", "AC-01")
        shim = BIN.parent.parent / ".claude" / "hooks" / "pretooluse.py"
        if not shim.is_file():
            self.skipTest("hook shim not installed next to this .harness/")
        payload = json.dumps({"tool_name": "Write", "tool_input": {"file_path": "lib/x.py"}, "cwd": str(self.root)})
        res = subprocess.run([sys.executable, str(shim)], input=payload, capture_output=True, text=True, timeout=30)
        self.assertEqual(res.returncode, 2)
        self.assertIn("outside T-3 allowed_paths", res.stderr)

    def test_invalid_config_makes_h_exit_2(self):
        self.write(".harness/config.toml", "[project\n")
        res = self.h("state", "active")
        self.assertEqual(res.returncode, 2)
        self.assertIn("invalid config", res.stderr)
