import contextlib
import io
import json
import re
import subprocess
import sys
import unittest
from pathlib import Path

from support import BIN, RepoCase

from commands.run import render
from commands.run import retro
from commands.run import signalcmd
from core.records import signals


class Signals(RepoCase):
    def cli(self, *argv):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = signalcmd.main(self.cfg, list(argv))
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

    def test_a_blank_answer_settles_no_question(self):
        pause = signals.emit(self.cfg, "human_pause", "T-1", detail={"class": "technical", "question": "q?"})
        with self.assertRaises(signals.SignalError):
            signals.resolve(self.cfg, pause["id"], "  ")
        # one already in a store (written before resolve refused it) still leaves the question open
        signals.emit(self.cfg, "resolution", "-", detail={"ref": pause["id"], "resolution": ""})
        self.assertEqual(retro.summarize(signals.load(self.cfg))["human_pauses"]["technical"]["open"],
                         [pause["id"]])

    def test_corrupt_lines_are_skipped_and_missing_store_is_empty(self):
        self.assertEqual(signals.load(self.cfg), [])
        signals.emit(self.cfg, "abort", "T-1")
        with self.cfg.signals_store.open("a") as fh:
            fh.write('{"half": \n')
        self.assertEqual(len(signals.load(self.cfg)), 1)

    def test_read_keeps_resolutions_and_survives_a_half_written_store(self):
        """The one parser of a store: what fleet reads from a slot another checkout is writing."""
        rec = signals.emit(self.cfg, "human_pause", "T-1", detail={"class": "technical", "question": "q?"})
        signals.resolve(self.cfg, rec["id"], "first")
        latest = signals.resolve(self.cfg, rec["id"], "second")
        with self.cfg.signals_store.open("ab") as fh:
            fh.write(b'{"id": "x", "type": "abort", "note": "\xff\xfe cut')  # torn mid-write
        records = signals.read(self.cfg.signals_store)
        self.assertEqual([r["type"] for r in records], ["human_pause", "resolution", "resolution"])
        self.assertEqual(signals.resolutions(records)[rec["id"]]["id"], latest["id"])  # a later one wins
        self.assertEqual(signals.load(self.cfg)[0]["resolved"], "second")
        self.assertEqual(signals.read(self.root / "missing.jsonl"), [])

    def test_emit_or_warn_never_raises(self):
        self.assertEqual(signals.emit_or_warn(self.cfg, "h x", "abort", "T-1")["type"], "abort")
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            self.assertIsNone(signals.emit_or_warn(self.cfg, "h x", "no_such_type", "T-1"))
        self.assertIn("h x: signal not recorded", err.getvalue())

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


class Summary(RepoCase):
    def seed(self):
        """Three tickets: an amended block and a drifted one, a repeated gate failure, review rows."""
        ids = {}
        ids["b1"] = signals.emit(self.cfg, "scope_block", "T-1", detail={"path": "db/migrations/1.sql"})["id"]
        signals.resolve(self.cfg, ids["b1"], "amended")
        ids["b2"] = signals.emit(self.cfg, "scope_block", "T-1", detail={"path": "README.md"})["id"]
        signals.emit(self.cfg, "scope_amendment", "T-1", detail={"glob": "db/migrations/*"})
        for ticket in ("T-1", "T-2", "T-3"):
            signals.emit(self.cfg, "gate_failure", ticket, detail={"check": "full:full[0]"})
        for attempt in (1, 2, 3):
            signals.emit(self.cfg, "ac_iteration", "T-2", detail={"ac": "AC-02", "attempt": str(attempt)})
        signals.emit(self.cfg, "hook_noop", "-", detail={"reason": "no verdict"})
        signals.emit(self.cfg, "test_escape", "T-3", detail={"ac": "AC-01", "finding": "header missing"})
        signals.emit(self.cfg, "review_disposition", "T-3", detail={"findings": [
            {"id": "F-01", "disposition": "fixed", "source": "lens:security", "proof": "run"},
            {"id": "F-02", "disposition": "escalated", "source": "lens:performance", "proof": "none"}]})
        return ids

    def test_counts_pairings_and_ids(self):
        ids = self.seed()
        out = retro.summarize(signals.load(self.cfg))
        self.assertEqual(out["window"]["tickets"], ["T-1", "T-2", "T-3"])
        self.assertEqual(out["window"]["records"], 12)  # resolutions are folded, not counted
        self.assertTrue(out["window"]["thin"])
        self.assertEqual(out["scope_blocks"]["amended"]["db/migrations/1.sql"]["ids"], [ids["b1"]])
        self.assertEqual(out["scope_blocks"]["unresolved"]["README.md"]["ids"], [ids["b2"]])
        self.assertEqual(out["gate_failures"]["full:full[0]"]["tickets"], ["T-1", "T-2", "T-3"])
        self.assertEqual(out["ac_iterations"]["T-2 AC-02"]["count"], 3)
        self.assertEqual(out["hook_noops"]["no verdict"]["count"], 1)
        self.assertEqual(out["test_escapes"][0]["finding"], "header missing")
        self.assertEqual(out["reviews"]["dispositions"],
                         {"lens:security": {"fixed": 1}, "lens:performance": {"escalated": 1}})
        self.assertEqual(out["reviews"]["proof"], {"run": 1, "none": 1})

    def test_window_selectors(self):
        self.seed()
        records = signals.load(self.cfg)
        self.assertEqual(retro.summarize(records, last=2)["window"]["tickets"], ["T-2", "T-3"])
        self.assertEqual(retro.summarize(records, tickets=["T-1"])["by_type"],
                         {"gate_failure": 1, "scope_amendment": 1, "scope_block": 2})
        self.assertEqual(retro.summarize(records, since="2999-01-01")["window"]["records"], 0)

    def test_cli_reads_several_stores_and_dedupes(self):
        self.seed()
        other = self.root / "elsewhere.jsonl"
        lines = self.cfg.signals_store.read_text().splitlines()
        other.write_text("\n".join(lines[:3]) + "\n" + json.dumps({"id": "x1", "at": "9999", "type": "abort",
                                                                     "ticket": "T-9", "detail": {}}) + "\n")
        code, out, err = self.summary_cli("--store", str(self.cfg.signals_store), "--store", str(other))
        self.assertEqual(code, 0, err)
        data = json.loads(out)
        self.assertEqual(data["window"]["tickets"], ["T-1", "T-2", "T-3", "T-9"])
        self.assertEqual(data["by_type"]["abort"], 1)
        self.assertEqual(data["by_type"]["scope_block"], 2)
        self.assertEqual(self.summary_cli("--store", "nope.jsonl")[0], 2)
        self.assertEqual(self.summary_cli("--last", "2", "--tickets", "T-1")[0], 2)

    def summary_cli(self, *argv):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = retro.main(self.cfg, list(argv))
        return code, out.getvalue(), err.getvalue()

    def test_h_signal_summary_gives_the_same_json_for_a_fixed_store(self):
        # The JSON `h signal summary` printed for this store before the retro command took it.
        fixtures = Path(__file__).resolve().parent / "fixtures"
        res = subprocess.run([sys.executable, str(BIN / "h"), "signal", "summary",
                              "--store", str(fixtures / "retro-store.jsonl")],
                             cwd=self.root, capture_output=True, text=True, timeout=60)
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertEqual(res.stdout, (fixtures / "retro-summary.json").read_text(encoding="utf-8"))

    def test_a_missing_store_is_retros_own_refusal(self):
        missing = self.root / "no-such-store.jsonl"
        code, out, err = self.summary_cli("--store", str(missing))
        self.assertEqual((code, out), (2, ""))
        self.assertEqual(err, f"h signal: --store {missing}: no such file\n")

    def test_h_signal_still_stores_and_reads(self):
        res = subprocess.run([sys.executable, str(BIN / "h"), "signal", "tail"],
                             cwd=self.root, capture_output=True, text=True, timeout=60)
        self.assertEqual((res.returncode, res.stdout), (0, ""), res.stderr)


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
        res = self.h("state", "init", "T-3", "--area", "core", "--allowed-path", "src/**", "--ac", "AC-01=probe")
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertEqual(self.h("state", "active").stdout.strip(), "T-3")

    def test_h_config_exits_2_on_a_bad_section(self):
        self.write(".harness/config.toml", self.config_text + "\n[review]\nforge = 'gitlab'\n")
        res = self.h("config")
        self.assertEqual(res.returncode, 2)
        self.assertIn("review.forge must be one of", res.stderr)

    def test_hook_shim_blocks_out_of_scope_write(self):
        self.h("state", "init", "T-3", "--area", "core", "--allowed-path", "src/**", "--ac", "AC-01=probe")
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


class CommandArguments(unittest.TestCase):
    """Positional `$1`/`$2` are counted differently across Claude Code versions (2.1.330 counts
    from 0), so a command reads `$ARGUMENTS` and names its parts instead."""

    COMMANDS = Path(__file__).resolve().parents[2] / ".claude" / "commands"

    def test_no_command_uses_positional_arguments(self):
        files = sorted(self.COMMANDS.glob("*.md"))
        self.assertTrue(files)
        for path in files:
            text = path.read_text(encoding="utf-8")
            with self.subTest(command=path.name):
                self.assertIsNone(re.search(r"\$\{?\d", text))
                if "<ID>" in text:
                    self.assertIn("$ARGUMENTS", text)

