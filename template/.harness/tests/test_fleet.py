"""The fleet. Real git and git worktrees; fake ``tmux``, ``treehouse`` and ``gh`` on PATH.

A worker is simulated by writing its state and signals into its slot, the way ``/ticket-run``
would; the fake tmux records every window, keystroke and command line.
"""

import datetime
import io
import json
import os
import shlex
import shutil
import subprocess
import sys
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

from support import GitRepoCase

from core.tools import clock
from core.records import config
from commands.many import fleet
from commands.gates import gate
from commands.gates import quiet as quiet_cmd
from core.ports import sessions
from commands.run import signalcmd
from core.records import signals
from core.records import state
from commands.review import status as status_mod

FAKE_TMUX = r'''#!/usr/bin/env python3
import json, os, sys
path = os.environ["FAKE_TMUX_STATE"]
st = json.load(open(path)) if os.path.exists(path) else {"session": False, "windows": {}, "n": 0, "log": []}
args = sys.argv[1:]
st["log"].append(args)
def save():
    json.dump(st, open(path, "w"))
def target():
    return args[args.index("-t") + 1]
cmd = args[0]
code = 0
if cmd == "has-session":
    code = 0 if st["session"] else 1
elif cmd in ("new-session", "new-window"):
    st["session"] = True
    st["n"] += 1
    wid = "@%d" % st["n"]
    st["windows"][wid] = {"command": args[-1], "cwd": args[args.index("-c") + 1], "name": args[args.index("-n") + 1]}
    print(wid)
elif cmd == "list-windows":
    print("\n".join(st["windows"]))
elif cmd == "send-keys":
    if target() not in st["windows"] or st.get("send_fail"):
        code = 1
elif cmd == "kill-window":
    st["windows"].pop(target(), None)
elif cmd == "capture-pane":
    print(st.get("pane", "$ idle prompt"))
save()
sys.exit(code)
'''

FAKE_GH = r'''#!/usr/bin/env python3
import json, os, sys
ctrl = json.load(open(os.environ["FAKE_GH"]))
open(os.environ["FAKE_GH"] + ".calls", "a").write(" ".join(sys.argv[1:]) + "\n")
ref = sys.argv[3]
if ref not in ctrl:
    sys.exit(1)
print(json.dumps(ctrl[ref]))
'''

FAKE_TREEHOUSE = r'''#!/usr/bin/env python3
import json, os, subprocess, sys
args = sys.argv[1:]
base = os.environ["FAKE_TREEHOUSE_DIR"]
if args[0] == "get":
    holder = args[args.index("--lease-holder") + 1]
    path = os.path.join(base, holder)
    subprocess.run(["git", "worktree", "add", "--detach", path, "main"], check=True, capture_output=True)
    print(json.dumps({"path": path, "lease_id": "lease-" + holder}))
elif args[0] == "return":
    lease, path = args[args.index("--if-lease-id") + 1], args[-1]
    open(os.path.join(base, "returned.log"), "a").write(lease + " " + path + "\n")
    subprocess.run(["git", "worktree", "remove", path], check=True, capture_output=True)
'''


def quiet(fn, *args):
    out = io.StringIO()
    with redirect_stdout(out):
        code = fn(*args)
    text = out.getvalue()
    try:
        return code, json.loads(text)
    except json.JSONDecodeError:
        return code, text


class FleetCase(GitRepoCase):
    config_text = GitRepoCase.config_text + '\n[worktree]\ninclude = [".env.test"]\n'

    def setUp(self):
        super().setUp()
        self.bin = Path(self.root.parent / f"{self.root.name}-bin")
        self.bin.mkdir()
        self.addCleanup(shutil.rmtree, self.bin, ignore_errors=True)
        for name, text in (("tmux", FAKE_TMUX), ("gh", FAKE_GH), ("treehouse", FAKE_TREEHOUSE)):
            (self.bin / name).write_text(text)
            (self.bin / name).chmod(0o755)
        env = {"PATH": f"{self.bin}{os.pathsep}{os.environ['PATH']}",
               "FAKE_TMUX_STATE": str(self.bin / "tmux.json"), "FAKE_GH": str(self.bin / "gh.json"),
               "FAKE_TREEHOUSE_DIR": str(self.bin), "CLAUDE_CONFIG_DIR": str(self.bin)}
        saved = {k: os.environ.get(k) for k in env}
        os.environ.update(env)
        self.addCleanup(lambda: [os.environ.pop(k, None) if v is None else os.environ.__setitem__(k, v)
                                 for k, v in saved.items()])
        (self.bin / "gh.json").write_text("{}")
        # Claude Code's trust record: this checkout is trusted, as it is for a lead running in it.
        self.claude_config = self.bin / ".claude.json"
        self.trust(self.root)
        patches = [mock.patch.object(sessions, "PROJECTS_DIR", self.bin / "projects"),
                   mock.patch.object(fleet, "_sleep", lambda s: None),
                   mock.patch.object(sessions, "_sleep", lambda s: None)]
        for patcher in patches:
            patcher.start()
            self.addCleanup(patcher.stop)
        self.write(".env.test", "DB=test\n")  # untracked: the include copies it
        self.write(".gitignore", ".harness/run/\n.git-test-global\n.env.test\nwork/drafts/\n")
        self.commit_all("ignore")
        self.git("branch", "-f", "main")

    def trust(self, *folders):
        projects = {str(Path(f).resolve()): {"hasTrustDialogAccepted": True} for f in folders}
        self.claude_config.write_text(json.dumps({"projects": projects}))

    def tmux(self):
        return json.loads((self.bin / "tmux.json").read_text())

    def keys(self, window):
        return [a for a in self.tmux()["log"] if a[0] == "send-keys" and a[2] == window]

    def spawn(self, ticket="T-1", *extra):
        code, out = quiet(fleet.main, self.cfg, ["spawn", ticket, *extra])
        self.assertEqual(code, 0, out)
        slot = Path(out["slot"])
        self.addCleanup(self._remove, slot)
        return out, slot

    def _remove(self, slot):
        subprocess.run(["git", "worktree", "remove", "--force", str(slot)], cwd=self.root, capture_output=True)
        shutil.rmtree(slot, ignore_errors=True)
        subprocess.run(["git", "worktree", "prune"], cwd=self.root, capture_output=True)

    def worker(self, slot, ticket="T-1", allowed=("src/app/**",)):
        """Arm the ticket in its slot, the way /ticket-normalize would."""
        cfg = config.load(slot)
        state.init(cfg, ticket, "core", list(allowed), ["AC-01"])
        return cfg

    def commit_slot(self, slot, message="chore: signals"):
        subprocess.run(["git", "add", "-A"], cwd=slot, check=True, capture_output=True)
        subprocess.run(["git", "commit", "-qm", message], cwd=slot, check=True, capture_output=True)

    def emit(self, scfg, kind, ticket="T-1", **detail):
        return signals.emit(scfg, kind, ticket, detail=detail)

    def event(self):
        return quiet(fleet.main, self.cfg, ["watch", "--once"])[1]

    def registry(self):
        return fleet.load(self.cfg)


class Spawn(FleetCase):
    def test_a_worker_gets_a_furnished_slot_and_a_window(self):
        self.write(".harness/config.toml", self.config_text.replace(
            'include = [".env.test"]', 'include = [".env.test"]\nisolate = "touch isolated"\nprepare = ["exit 3"]'))
        self.cfg = config.load(self.root)
        out, slot = self.spawn()
        self.assertEqual(slot, self.root / ".harness/run/fleet/slots/T-1")  # inside: trusted with the checkout
        self.assertTrue((slot / ".git").is_file())
        self.assertEqual((slot / ".env.test").read_text(), "DB=test\n")
        self.assertTrue((slot / "isolated").is_file())
        self.assertEqual(len(out["warnings"]), 1)  # no trust warning: the checkout is trusted
        self.assertIn("prepare `exit 3` failed", out["warnings"][0])
        window = self.tmux()["windows"][out["window"]]
        self.assertEqual(Path(window["cwd"]), slot)
        command = window["command"]
        self.assertIn("--permission-mode auto", command)
        self.assertIn("--model claude-opus-5-5 --effort medium", command)  # the fleet's default
        settings = json.loads(shlex.split(command)[shlex.split(command).index("--settings") + 1])
        root = self.root.resolve()
        self.assertEqual(settings, {"promptSuggestionEnabled": False, "claudeMdExcludes": [
            str(root / "CLAUDE.md"), str(root / "CLAUDE.local.md"), str(root / ".claude/CLAUDE.md")]})
        opened = next(a for a in self.tmux()["log"] if a[0] in ("new-session", "new-window"))
        self.assertIn("CLAUDE_CODE_ENABLE_PROMPT_SUGGESTION=false", opened)
        self.assertIn("/ticket-run T-1", command)
        self.assertIn("h review arbitrate T-1", command)
        self.assertIn("do not call AskUserQuestion", command)
        self.assertEqual(out["attach"], "tmux attach -t toy-fleet")

    def test_refusals(self):
        self.assertEqual(quiet(fleet.main, self.cfg, ["spawn", "nope"])[0], 2)
        self.spawn()
        code, out = quiet(fleet.main, self.cfg, ["spawn", "T-1"])
        self.assertEqual(code, 2)
        self.assertIn("relaunched, never spawned again", out["error"])
        state.init(self.cfg, "T-9", "core", ["src/app/**"], ["AC-01"])
        code, out = quiet(fleet.main, self.cfg, ["spawn", "T-2"])
        self.assertIn("armed in this checkout", out["error"])
        state.release(self.cfg, "T-9")
        self.write(".harness/config.toml", self.config_text + "\n[fleet]\nmax_workers = 1\n")
        code, out = quiet(fleet.main, config.load(self.root), ["spawn", "T-2"])
        self.assertIn("max_workers = 1", out["error"])

    def test_a_failed_isolate_refuses_and_returns_the_slot(self):
        self.write(".harness/config.toml", self.config_text.replace('include = [".env.test"]', 'isolate = "exit 4"'))
        code, out = quiet(fleet.main, config.load(self.root), ["spawn", "T-1"])
        self.assertEqual(code, 2)
        self.assertIn("isolate failed", out["error"])
        self.assertFalse((self.root / ".harness/run/fleet/slots/T-1").exists())
        self.assertEqual(self.registry()["workers"], {})

    def test_a_configured_command_keeps_its_own_arguments(self):
        self.write(".harness/config.toml", self.config_text + '\n[fleet]\nclaude = "python3 /opt/fake worker.py"\n'
                   'model = "some-model"\neffort = "medium"\n')
        self.cfg = config.load(self.root)
        out, _ = self.spawn()
        command = self.tmux()["windows"][out["window"]]["command"]
        self.assertTrue(command.startswith("python3 /opt/fake worker.py --model some-model --effort medium "), command)

    def test_not_from_a_worktree(self):
        _, slot = self.spawn()
        code, out = quiet(fleet.main, config.load(slot), ["spawn", "T-2"])
        self.assertEqual(code, 2)
        self.assertIn("main checkout", out["error"])

    def test_treehouse_leases_and_returns(self):
        self.write(".harness/config.toml", self.config_text.replace('[worktree]', '[worktree]\ntool = "treehouse"'))
        self.cfg = config.load(self.root)
        out, slot = self.spawn()
        self.assertEqual(out["lease_id"], "lease-fleet-T-1")
        scfg = self.worker(slot)
        status_mod.set_status(scfg, "T-1", "aborted", reason="x")
        self.commit_slot(slot)
        self.assertEqual(quiet(fleet.main, self.cfg, ["retire", "T-1"])[0], 0)
        self.assertIn("lease-fleet-T-1", (self.bin / "returned.log").read_text())

    def test_settings(self):
        for text in ("permission_mode = 'bypassPermissions'", "drafts = '../x'"):
            self.write(".harness/config.toml", self.config_text + f"\n[fleet]\n{text}\n")
            with self.assertRaises(config.ConfigError):
                config.load(self.root)
        self.write(".harness/config.toml", self.config_text + "\n[fleet]\ndrafts = 'elsewhere/'\n")
        self.assertTrue(any("fleet.drafts" in w for w in config.check(config.load(self.root))))
        self.write(".harness/config.toml", self.config_text + "\n[fleet]\nsilent_minutes = 0\n")
        with self.assertRaises(fleet.FleetError):
            fleet.settings(config.load(self.root))


class Events(FleetCase):
    def setUp(self):
        super().setUp()
        self.out, self.slot = self.spawn()
        self.scfg = self.worker(self.slot)

    def test_events_in_order_each_once(self):
        pause = self.emit(self.scfg, "human_pause", **{"class": "technical", "question": "A or B?",
                                                       "arbiter": {"decision": "decide", "confidence": 80,
                                                                   "option": "A", "recommendation": "take A"}})
        event = self.event()
        self.assertEqual((event["event"], event["ref"]), ("question", pause["id"]))
        self.assertEqual(event["arbiter"]["option"], "A")
        self.assertIsNone(self.event()["event"])
        signals.resolve(self.scfg, pause["id"], "A")
        state.set_phase(self.scfg, "T-1", "red")
        self.assertEqual(self.event()["event"], "normalized")
        self.emit(self.scfg, "checkpoint", name="C1")
        self.assertEqual(self.event()["event"], "checkpoint")
        self.emit(self.scfg, "review_final", pr=7)
        self.assertEqual(self.event()["event"], "review_done")
        self.assertEqual(self.registry()["workers"]["T-1"]["pr"], 7)
        self.emit(self.scfg, "abort", reason="cap")
        self.assertEqual(self.event()["event"], "aborted")

    def test_seen_by_id_survives_a_rewritten_store(self):
        self.emit(self.scfg, "checkpoint", name="C1")
        self.assertEqual(self.event()["event"], "checkpoint")
        store = self.scfg.signals_store
        lines = store.read_text().splitlines()
        store.write_text("\n".join(reversed(lines)) + "\n")  # a branch switch rewrites the tracked store
        self.assertIsNone(self.event()["event"])

    def test_an_inbox_answer_closes_the_question(self):
        pause = self.emit(self.scfg, "human_pause", **{"class": "technical", "question": "A or B?"})
        code, out = quiet(fleet.main, self.cfg, ["answer", "T-1", "--ref", pause["id"], "--text", "A: keep it"])
        self.assertEqual(code, 0, out)
        self.assertIsNone(self.event()["event"])
        self.assertNotIn("open_question", fleet.status(self.cfg)["workers"][0])

    def test_a_blank_answer_leaves_the_question_open(self):
        pause = self.emit(self.scfg, "human_pause", **{"class": "technical", "question": "A or B?"})
        signals.emit(self.scfg, "resolution", "-", detail={"ref": pause["id"], "resolution": ""})
        self.assertEqual(self.event()["event"], "question")
        self.assertEqual(fleet.status(self.cfg)["workers"][0]["open_question"]["ref"], pause["id"])

    def test_done_then_chore_pr_from_git(self):
        remote = self.root.parent / f"{self.root.name}-remote.git"
        self.addCleanup(shutil.rmtree, remote, ignore_errors=True)
        subprocess.run(["git", "init", "-q", "--bare", str(remote)], check=True)
        self.git("remote", "add", "origin", str(remote))
        self.pass_audit(cfg=self.scfg)
        status_mod.set_status(self.scfg, "T-1", "in_review")
        status_mod.set_status(self.scfg, "T-1", "done", human_override="merged by the human")
        self.assertEqual(self.event()["event"], "done")
        run = lambda *a: subprocess.run(["git", *a], cwd=self.slot, check=True, capture_output=True)  # noqa: E731
        run("checkout", "-qb", "chore/T-1-signals")
        self.assertIsNone(self.event()["event"])  # not pushed yet (and the store is uncommitted)
        (self.slot / "work/drafts").mkdir(parents=True)
        (self.slot / "work/drafts/AGENTS.md").write_text("# a draft for the human\n")
        run("add", "-A")
        run("commit", "-qm", "chore(T-1): harness signals")
        run("push", "-q", "-u", "origin", "chore/T-1-signals")
        event = self.event()
        self.assertEqual((event["event"], event["detail"]["scan"]), ("chore_pr", "ok"))
        self.assertEqual(event["detail"]["drafts"], ["work/drafts/AGENTS.md"])
        self.assertEqual(self.registry()["workers"]["T-1"]["chore_branch"], "chore/T-1-signals")
        code, out = quiet(fleet.main, self.cfg, ["retire", "T-1"])
        self.assertEqual(code, 0, out)
        self.assertEqual(out["drafts_saved"], ["work/drafts/AGENTS.md"])
        self.assertEqual((self.root / "work/drafts/AGENTS.md").read_text(), "# a draft for the human\n")
        self.assertFalse(self.slot.exists())
        self.assertEqual(self.registry()["workers"]["T-1"]["state"], "retired")
        self.assertEqual(self.event()["event"], "idle")

    def test_dead_and_silent(self):
        old = (clock.now() - datetime.timedelta(minutes=45)).isoformat(timespec="seconds")
        registry = self.registry()
        registry["workers"]["T-1"]["spawned_at"] = old
        fleet._save(self.cfg, registry)
        stamp = (clock.now() - datetime.timedelta(minutes=45)).timestamp()
        os.utime(self.scfg.signals_store, (stamp, stamp))
        event = self.event()
        self.assertEqual((event["event"], event["detail"]["repeat"]), ("silent", 1))
        self.assertIsNone(self.event()["event"])  # repeats only after another silent_minutes
        self.emit(self.scfg, "human_pause", **{"class": "technical", "question": "A or B?"})
        self.assertEqual(self.event()["event"], "question")
        tmux = self.tmux()
        tmux["windows"].clear()
        (self.bin / "tmux.json").write_text(json.dumps(tmux))
        self.assertEqual(self.event()["event"], "dead")

    def test_one_watcher_and_a_visible_heartbeat(self):
        self.assertIn("NO WATCHER is running", quiet(fleet.main, self.cfg, ["status"])[1])
        fleet.fleet_dir(self.cfg).joinpath("watch.json").write_text(
            json.dumps({"pid": os.getppid(), "at": clock.now().isoformat(), "stopped_on": None}))
        code, out = quiet(fleet.main, self.cfg, ["watch", "--once"])
        self.assertEqual(code, 2)
        self.assertIn("already running", out["error"])
        self.assertIn("watcher: running", quiet(fleet.main, self.cfg, ["status"])[1])


class Relay(FleetCase):
    def setUp(self):
        super().setUp()
        self.out, self.slot = self.spawn()
        self.scfg = self.worker(self.slot)
        self.window = self.out["window"]

    def test_answer_is_recorded_before_it_is_typed(self):
        pause = self.emit(self.scfg, "human_pause", **{"class": "technical", "question": "A or B?"})
        code, out = quiet(fleet.main, self.cfg, ["answer", "T-1", "--ref", "nope", "--text", "A"])
        self.assertIn("not T-1's open question", out["error"])
        tmux = self.tmux()
        tmux["send_fail"] = True
        (self.bin / "tmux.json").write_text(json.dumps(tmux))
        code, out = quiet(fleet.main, self.cfg, ["answer", "T-1", "--ref", pause["id"], "--text", "A: go\nnow"])
        self.assertEqual(code, 1)
        self.assertFalse(out["delivered"])
        inbox = out["inbox"]
        self.assertIn("A: go\nnow", Path(inbox).read_text())
        self.assertIn("--resend", out["next"])
        code, out = quiet(fleet.main, self.cfg, ["answer", "T-1", "--ref", pause["id"], "--text", "B"])
        self.assertIn("use --resend", out["error"])
        tmux = self.tmux()
        tmux["send_fail"] = False
        (self.bin / "tmux.json").write_text(json.dumps(tmux))
        self.assertEqual(quiet(fleet.main, self.cfg, ["answer", "T-1", "--ref", pause["id"], "--resend"])[0], 0)
        typed, enter = self.keys(self.window)[-2:]
        self.assertEqual(typed[3:5], ["-l", f"FLEET ANSWER {pause['id']}: A: go now (full text: {inbox})"])
        self.assertEqual(enter[3:], ["Enter"])
        self.assertEqual(quiet(fleet.main, self.cfg, ["tell", "T-1", "--text", "update the branch"])[0], 0)
        self.assertEqual(self.keys(self.window)[-2][-1], "FLEET update the branch")

    def test_compact_only_at_a_checkpoint(self):
        code, out = quiet(fleet.main, self.cfg, ["compact", "T-1"])
        self.assertIn("not waiting at a checkpoint", out["error"])
        self.emit(self.scfg, "checkpoint", name="C3")
        scfg = self.scfg

        def resume(_):
            signals.emit(scfg, "compaction_resumed", "T-1", detail={"phase": "g2"})

        with mock.patch.object(fleet, "_sleep", resume):
            code, out = quiet(fleet.main, self.cfg, ["compact", "T-1"])
        self.assertEqual(code, 0, out)
        self.assertEqual((out["checkpoint"], out["compacted"], out["continued"]), ("C3", True, True))
        texts = [k[-1] for k in self.keys(self.window) if k[3] == "-l"]
        self.assertEqual(texts[-2:], ["/compact", fleet.CONTINUE])
        self.assertIn("not waiting", quiet(fleet.main, self.cfg, ["compact", "T-1"])[1]["error"])
        self.emit(self.scfg, "checkpoint", name="C1")
        code, out = quiet(fleet.main, self.cfg, ["compact", "T-1", "--timeout", "10"])
        self.assertEqual((code, out["compacted"]), (1, False))
        self.assertIn("--continue-only", out["next"])

    def test_inspect_interrupt_relaunch(self):
        (self.slot / "src/app/new.py").write_text("x\n")
        report = quiet(fleet.main, self.cfg, ["inspect", "T-1"])[1]
        self.assertEqual((report["window_alive"], report["git"]["uncommitted"], report["status"]),
                         (True, 2, "in_progress"))  # the new file and the uncommitted store
        self.assertEqual(report["pane"], "$ idle prompt")
        self.assertEqual(quiet(fleet.main, self.cfg, ["interrupt", "T-1"])[0], 0)
        self.assertEqual(self.keys(self.window)[-1][-1], "Escape")
        code, out = quiet(fleet.main, self.cfg, ["relaunch", "T-1"])
        self.assertIn("window is alive", out["error"])
        for _ in range(2):
            tmux = self.tmux()
            tmux["windows"].clear()
            (self.bin / "tmux.json").write_text(json.dumps(tmux))
            if self.registry()["workers"]["T-1"].get("relaunches"):
                break
            code, out = quiet(fleet.main, self.cfg, ["relaunch", "T-1"])
            self.assertEqual(code, 0, out)
            command = self.tmux()["windows"][out["window"]]["command"]
            self.assertIn("--continue", command)
            self.assertIn("FLEET RELAUNCH", command)
            self.assertIn("--permission-mode auto", command)
        code, out = quiet(fleet.main, self.cfg, ["relaunch", "T-1"])
        self.assertIn("--force", out["error"])
        self.assertEqual(quiet(fleet.main, self.cfg, ["relaunch", "T-1", "--fresh", "--force"])[0], 0)
        status_mod.set_status(self.scfg, "T-1", "aborted", reason="x")
        tmux = self.tmux()
        tmux["windows"].clear()
        (self.bin / "tmux.json").write_text(json.dumps(tmux))
        self.assertIn("nothing to resume", quiet(fleet.main, self.cfg, ["relaunch", "T-1", "--force"])[1]["error"])

    def test_retire_refusals(self):
        code, out = quiet(fleet.main, self.cfg, ["retire", "T-1"])
        self.assertIn("retire only a done or aborted", out["error"])
        status_mod.set_status(self.scfg, "T-1", "aborted", reason="x")
        (self.slot / "src/app/new.py").write_text("x\n")
        code, out = quiet(fleet.main, self.cfg, ["retire", "T-1"])
        self.assertEqual(code, 1)
        self.assertIn("dirty", out["error"])
        (self.slot / "src/app/new.py").unlink()
        self.commit_slot(self.slot)
        (self.slot / "work/drafts").mkdir(parents=True)
        (self.slot / "work/drafts/x.md").write_text("theirs\n")
        self.write("work/drafts/x.md", "ours\n")
        code, out = quiet(fleet.main, self.cfg, ["retire", "T-1"])
        self.assertEqual(code, 1)
        self.assertIn("exists with other content", out["error"])
        self.assertTrue(self.slot.exists())


class Overlap(FleetCase):
    def test_the_later_ticket_holds(self):
        _, one = self.spawn("T-1")
        _, two = self.spawn("T-2")
        self.worker(one, "T-1", ("src/app/**",))
        self.worker(two, "T-2", ("src/app/billing.py", "docs/x.md"))
        code, out = quiet(fleet.main, self.cfg, ["overlap"])
        why = {"out": out, "registry": self.registry()}  # unreproduced flake (seen only in G2's nested selftest)
        self.assertEqual(code, 1, why)
        self.assertEqual(out["collisions"], [{"hold": "T-2", "with": "T-1", "paths": [["src/app/billing.py", "src/app/**"]]}], why)

    def test_spawn_order_decides_within_one_second(self):
        # Same second: the order the lead spawned them in decides, not the ids as text ("T-10" < "T-9").
        moment = clock.now()
        with mock.patch.object(clock, "now", lambda: moment):
            _, nine = self.spawn("T-9")
            _, ten = self.spawn("T-10")
        self.worker(nine, "T-9", ("src/app/**",))
        self.worker(ten, "T-10", ("src/app/billing.py",))
        out = quiet(fleet.main, self.cfg, ["overlap"])[1]
        self.assertEqual([(c["hold"], c["with"]) for c in out["collisions"]], [("T-10", "T-9")], out)


class Prs(FleetCase):
    def test_rows_attention_and_closed_cache(self):
        out, _ = self.spawn("T-1")
        registry = self.registry()
        registry["workers"]["T-1"].update(pr=7, chore_branch="chore/T-1-signals")
        fleet._save(self.cfg, registry)
        (self.bin / "gh.json").write_text(json.dumps({
            "7": {"number": 7, "state": "OPEN", "mergeStateStatus": "BEHIND", "url": "u7",
                  "statusCheckRollup": [{"name": "ci", "conclusion": "FAILURE"}, {"name": "lint", "conclusion": "SUCCESS"}]},
            "chore/T-1-signals": {"number": 8, "state": "MERGED", "mergeStateStatus": "UNKNOWN", "url": "u8",
                                  "statusCheckRollup": []}}))
        code, out = quiet(fleet.main, self.cfg, ["prs"])
        self.assertEqual(code, 1)
        (feature,) = out["attention"]
        self.assertIn("behind the default branch", feature["next"])
        self.assertIn("red: ci: classify first", feature["next"])
        quiet(fleet.main, self.cfg, ["prs"])
        calls = (self.bin / "gh.json.calls").read_text().splitlines()
        self.assertEqual(sum("chore/T-1-signals" in c for c in calls), 1)  # a merged PR is not read again

    def test_another_forge_is_refused(self):
        self.write(".harness/config.toml", self.config_text + '\n[review]\nforge = "gitlab"\n')
        code, out = quiet(fleet.main, config.load(self.root), ["prs"])
        self.assertEqual(code, 2)



class FleetRunFixes(FleetCase):
    """What the first real fleet run found: trust, guessed answers, ticket ids, no forge."""

    def origin(self):
        remote = self.root.parent / f"{self.root.name}-remote.git"
        self.addCleanup(shutil.rmtree, remote, ignore_errors=True)
        subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(remote)], check=True)
        self.git("remote", "add", "origin", str(remote))
        self.git("push", "-q", "origin", "main")

    def branch(self, name, rel, text, base="main"):
        """A commit on ``name`` from ``base``, pushed to origin; this checkout stays on main."""
        self.git("switch", "-q", "-c", name, base)
        self.write(rel, text)
        self.commit_all(f"on {name}")
        self.git("push", "-q", "origin", name)
        self.git("switch", "-q", "main")

    def pane(self, text):
        st = self.tmux()
        st["pane"] = text
        (self.bin / "tmux.json").write_text(json.dumps(st))

    def test_an_untrusted_slot_warns_and_the_dialog_is_one_event(self):
        outside = self.root.parent / f"{self.root.name}-slots"
        self.addCleanup(shutil.rmtree, outside, ignore_errors=True)
        self.write(".harness/config.toml", self.config_text + f'\n[fleet]\nslot_dir = "{outside}"\n')
        self.cfg = config.load(self.root)
        out, slot = self.spawn()
        self.assertEqual(slot, outside / "T-1")
        self.assertTrue(any("not under a folder Claude Code trusts" in w for w in out["warnings"]))
        self.assertNotIn("claudeMdExcludes", self.tmux()["windows"][out["window"]]["command"])  # not nested
        self.pane(" Quick safety check: Is this a project you created or one you trust?\n ❯ No, exit\n"
                  "   Yes, I trust this folder")
        event = self.event()
        self.assertEqual((event["event"], event["detail"]["window"]), ("trust", out["window"]))
        self.assertIsNone(self.event()["event"])  # once

    def test_the_dialog_is_not_looked_for_after_the_first_signal(self):
        out, slot = self.spawn()
        scfg = self.worker(slot)
        self.emit(scfg, "phase", to="plan")
        self.pane("Yes, I trust this folder")
        self.assertIsNone(self.event()["event"])

    def test_a_slot_outside_the_checkout_loads_its_own_claude_md_only_when_nested(self):
        settings = sessions.agent().worker_settings(self.cfg.root, self.root.parent / "elsewhere")
        self.assertEqual(settings, {"promptSuggestionEnabled": False})

    def test_worker_rules_guard_answers_and_ticket_ids(self):
        out, _ = self.spawn()
        command = self.tmux()["windows"][out["window"]]["command"]
        self.assertIn("not a recorded answer", command)
        self.assertIn("-<ref>.md", command)
        self.assertIn('"new ticket, id from the lead"', command)

    def test_reserve_id_sees_every_checkout_branch_and_reservation(self):
        self.origin()
        self.write("work/tickets/T-1.md", "x")
        self.write("work/tickets/T-2.md", "x")
        self.commit_all("tickets")
        self.git("push", "-q", "origin", "main")
        self.branch("chore/T-9-signals", "work/tickets/T-6.md", "a follow-up filed on a chore branch")
        out, slot = self.spawn()
        (slot / "work/tickets").mkdir(parents=True, exist_ok=True)
        (slot / "work/tickets/T-4.md").write_text("a follow-up still in a slot")
        code, out = quiet(fleet.main, self.cfg, ["reserve-id", "T-1"])
        self.assertEqual((code, out["reserved"]), (0, "T-7"), out)
        self.assertEqual(quiet(fleet.main, self.cfg, ["reserve-id", "T-1"])[1]["reserved"], "T-8")
        self.assertEqual(self.registry()["reserved"]["T-7"]["for"], "T-1")
        self.assertEqual(quiet(fleet.main, self.cfg, ["reserve-id", "T-3"])[0], 2)  # not in the fleet

    def test_prs_without_a_forge_reads_the_branches(self):
        self.origin()
        self.write(".harness/config.toml", self.config_text + '\n[review]\nforge = "none"\n')
        self.commit_all("forge none")
        self.git("push", "-q", "origin", "main")
        self.cfg = config.load(self.root)
        out, slot = self.spawn()
        scfg = self.worker(slot)
        subprocess.run(["git", "switch", "-q", "-c", "T-1-feature"], cwd=slot, check=True)
        self.emit(scfg, "review_final", pr=0)
        self.assertEqual(self.event()["event"], "review_done")
        self.assertEqual(self.registry()["workers"]["T-1"]["branch"], "T-1-feature")

        code, out = quiet(fleet.main, self.cfg, ["prs"])
        self.assertEqual((code, out["branches"][0]["state"]), (1, "not pushed"))
        (slot / "src/app").mkdir(parents=True, exist_ok=True)
        (slot / "src/app/one.py").write_text("one\n")
        for args in (("add", "src/app/one.py"), ("commit", "-qm", "feat"), ("push", "-q", "origin", "T-1-feature")):
            subprocess.run(["git", *args], cwd=slot, check=True, capture_output=True)
        self.branch("chore/T-1-signals", "work/signals/signals.jsonl", '{"type": "x", "id": "a"}\n')
        self.branch("clash", "src/app/one.py", "other\n")
        registry = self.registry()
        registry["workers"]["T-1"]["chore_branch"] = "chore/T-1-signals"
        fleet._save(self.cfg, registry)
        rows = {r["kind"]: r for r in quiet(fleet.main, self.cfg, ["prs"])[1]["branches"]}
        self.assertEqual(rows["feature"]["state"], "fast-forward")
        self.assertIn("git push origin origin/T-1-feature:main", rows["feature"]["next"])

        self.git("push", "-q", "origin", "origin/T-1-feature:main")  # the human merged it
        code, out = quiet(fleet.main, self.cfg, ["prs"])
        rows = {r["kind"]: r for r in out["branches"]}
        self.assertEqual((rows["feature"]["state"], rows["signals"]["state"]), ("merged", "behind"))
        self.assertIn("local merge", rows["signals"]["next"])
        self.assertEqual([r["kind"] for r in out["attention"]], ["signals"])

        registry = self.registry()
        registry["workers"]["T-1"]["chore_branch"] = "clash"
        fleet._save(self.cfg, registry)
        rows = {r["kind"]: r for r in quiet(fleet.main, self.cfg, ["prs"])[1]["branches"]}
        self.assertEqual(rows["signals"]["state"], "conflict")


class FourthRunFixes(FleetCase):
    """Fixes carried over from the reference workflow's fourth fleet run."""

    def origin(self):
        remote = self.root.parent / f"{self.root.name}-remote.git"
        self.addCleanup(shutil.rmtree, remote, ignore_errors=True)
        subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(remote)], check=True)
        self.git("remote", "add", "origin", str(remote))
        self.git("push", "-q", "origin", "main")

    def test_a_chore_branch_tracking_main_is_not_pushed(self):
        self.origin()
        out, slot = self.spawn()
        scfg = self.worker(slot)
        self.pass_audit(cfg=scfg)
        status_mod.set_status(scfg, "T-1", "in_review")
        status_mod.set_status(scfg, "T-1", "done", human_override="merged by the human")
        self.assertEqual(self.event()["event"], "done")
        run = lambda *a: subprocess.run(["git", *a], cwd=slot, check=True, capture_output=True)  # noqa: E731
        run("fetch", "-q", "origin")
        run("switch", "-q", "-c", "chore/T-1-signals", "origin/main")  # tracks origin/main
        run("add", "-A")
        run("commit", "-qm", "chore(T-1): harness signals")
        run("push", "-q", "origin", "HEAD:main")  # the upstream is even level with it
        self.assertIsNone(self.event()["event"])
        code, out = quiet(fleet.main, self.cfg, ["retire", "T-1"])
        self.assertEqual(code, 1)
        self.assertIn("git push -u origin chore/T-1-signals", out["error"])
        run("push", "-q", "-u", "origin", "chore/T-1-signals")
        self.assertEqual(self.event()["event"], "chore_pr")
        self.assertEqual(quiet(fleet.main, self.cfg, ["retire", "T-1"])[0], 0)

    def test_branch_line(self):
        for line, expected in [("## chore/x...origin/chore/x", ("chore/x", True)),
                               ("## chore/x...origin/chore/x [ahead 1]", ("chore/x", False)),
                               ("## chore/x...origin/chore/x [gone]", ("chore/x", False)),
                               ("## chore/x...origin/main", ("chore/x", False)),
                               ("## chore/x", ("chore/x", False))]:
            self.assertEqual(fleet._branch_line(line), expected, line)

    def marker(self, slot, minutes_ago, pid=None, name="full:full"):
        folder = slot / ".harness/run/running"
        folder.mkdir(parents=True, exist_ok=True)
        started = clock.now() - datetime.timedelta(minutes=minutes_ago)
        (folder / f"{pid or os.getpid()}-1.json").write_text(json.dumps(
            {"name": name, "pid": pid or os.getpid(), "started": started.isoformat(timespec="seconds")}))

    def quiet_for(self, minutes):
        registry = self.registry()
        registry["workers"]["T-1"]["spawned_at"] = (clock.now() - datetime.timedelta(minutes=minutes)).isoformat()
        fleet._save(self.cfg, registry)

    def test_a_running_gate_is_not_silence_until_the_ceiling(self):
        out, slot = self.spawn()
        self.quiet_for(35)
        self.marker(slot, 20)
        self.assertIsNone(self.event()["event"])  # in a gate for 20 of the 40 minutes
        self.assertEqual(fleet.inspect(self.cfg, "T-1", 5)["running_gate"]["name"], "full:full")
        self.marker(slot, 45)
        event = self.event()
        self.assertEqual((event["event"], event["detail"]["gate"]["minutes"]), ("silent", 45))

    def test_a_dead_runs_marker_does_not_hide_silence(self):
        out, slot = self.spawn()
        self.quiet_for(35)
        self.marker(slot, 5, pid=2 ** 22 + 12345)  # no such process
        self.assertEqual(self.event()["event"], "silent")

    def test_alive_reads_back_the_marker_a_running_command_writes(self):
        with fleet.runs.running(self.cfg, "full:full"):
            (run,) = fleet.runs.alive(self.cfg)
            self.assertEqual(run["name"], "full:full")
            self.assertEqual(fleet.runs.alive(self.cfg, root=self.root), [run])
        self.assertEqual(fleet.runs.alive(self.cfg), [])

    def test_a_run_hands_back_its_minutes_and_records_nothing(self):
        state.init(self.cfg, "T-9", "core", ["src/app/**"], ["AC-01"])
        with fleet.runs.running(self.cfg, "full:full") as run:
            self.assertEqual(len(list(fleet.runs._dir(self.cfg).glob("*.json"))), 1)
            run.rc = 0
        self.assertEqual(list(fleet.runs._dir(self.cfg).glob("*.json")), [])
        self.assertEqual(run.minutes, 0)
        self.assertEqual([r for r in signals.load(self.cfg) if r["type"] == "gate_run"], [])

    def test_a_long_quiet_run_leaves_a_gate_run(self):
        state.init(self.cfg, "T-9", "core", ["src/app/**"], ["AC-01"])
        with mock.patch.object(gate, "GATE_RUN_MINUTES", 0):
            code = quiet(quiet_cmd.run, self.cfg, "tests", [sys.executable, "-c", "pass"])[0]
        self.assertEqual(code, 0)
        (record,) = [r for r in signals.load(self.cfg) if r["type"] == "gate_run"]
        self.assertEqual((record["ticket"], record["detail"]["name"], record["detail"]["rc"],
                          record["detail"]["minutes"]), ("T-9", "tests", 0, 0))
        err = io.StringIO()
        with redirect_stderr(err):  # owned: the CLI refuses a hand emit
            code = quiet(signalcmd.main, self.cfg, ["emit", "--type", "gate_run", "--ticket", "T-9"])[0]
        self.assertEqual(code, 2)

    def test_a_long_gate_check_leaves_a_gate_run(self):
        state.init(self.cfg, "T-9", "core", ["src/app/**"], ["AC-01"])
        checks = [("x", f"{shlex.quote(sys.executable)} -c 'raise SystemExit(3)'", "")]
        with mock.patch.object(gate, "GATE_RUN_MINUTES", 0):
            red = quiet(lambda: gate.run_checks(self.cfg, "T-9", None, checks, marker="commit",
                                                source="h commit"))[0]
        self.assertEqual(red, ["x"])
        (record,) = [r for r in signals.load(self.cfg) if r["type"] == "gate_run"]
        self.assertEqual({k: record["detail"][k] for k in ("name", "rc", "minutes")},
                         {"name": "commit:x", "rc": 3, "minutes": 0})
        self.assertIn("started", record["detail"])

    def test_the_scorecard_counts_late_answers_and_gate_runs(self):
        start = datetime.datetime(2026, 11, 25, 9, 0, tzinfo=datetime.UTC)
        at = lambda minutes: (start + datetime.timedelta(minutes=minutes)).isoformat()  # noqa: E731
        signals.emit(self.cfg, "phase", "T-1", detail={"to": "g2"}, at=at(0))
        signals.emit(self.cfg, "gate_run", "T-1", detail={"name": "full:full", "rc": 0, "minutes": 50,
                                                          "started": at(5)}, at=at(55))
        merge = signals.emit(self.cfg, "human_pause", "T-1", detail={"class": "merge", "question": "merge?"}, at=at(60))
        signals.emit(self.cfg, "resolution", "-", detail={"ref": merge["id"], "resolution": "merged"}, at=at(500))
        out = quiet(fleet.main, self.cfg, ["scorecard", "T-1"])[1]
        self.assertEqual((out["total_minutes"], out["human_wait_minutes"]), (500, 440))
        self.assertEqual(out["unattributed_gaps"], [])  # the 55 minutes were a gate

    def test_a_quarantined_treehouse_slot_is_explained(self):
        self.write(".harness/config.toml", self.config_text.replace('include = [".env.test"]',
                                                                    'tool = "treehouse"\ninclude = [".env.test"]'))
        cfg = config.load(self.root)
        real = fleet.proc.run
        seed_failed = fleet.proc.Run(1, "error: failed to seed worktree 1")
        fake = lambda argv, **kw: seed_failed if argv[:2] == ["treehouse", "get"] else real(argv, **kw)  # noqa: E731
        with mock.patch.object(fleet.proc, "run", fake):
            code, out = quiet(fleet.main, cfg, ["spawn", "T-1"])
        self.assertEqual(code, 2)
        self.assertIn("quarantined", out["error"])

class ScorecardAndScan(FleetCase):
    def records(self):
        start = datetime.datetime(2026, 11, 25, 9, 0, tzinfo=datetime.UTC)
        at = lambda minutes: (start + datetime.timedelta(minutes=minutes)).isoformat()  # noqa: E731
        signals.emit(self.cfg, "phase", "T-1", detail={"to": "plan"}, at=at(0))
        pause = signals.emit(self.cfg, "human_pause", "T-1", detail={"class": "ac_approval", "question": "ok?"}, at=at(5))
        signals.emit(self.cfg, "resolution", "-", detail={"ref": pause["id"], "resolution": "A"}, at=at(65))
        signals.emit(self.cfg, "ac_iteration", "T-1", detail={"ac": "AC-01"}, at=at(70))
        signals.emit(self.cfg, "phase", "T-1", detail={"to": "g2"}, at=at(120))
        signals.emit(self.cfg, "phase", "T-2", detail={"to": "plan"}, at=at(121))

    def test_scorecard_lists_silences_no_pause_explains(self):
        self.records()
        code, out = quiet(fleet.main, self.cfg, ["scorecard", "T-1"])
        self.assertEqual(code, 0, out)
        self.assertEqual((out["total_minutes"], out["human_wait_minutes"], out["pauses"], out["open_pauses"],
                          out["failed_attempts"]), (120, 60, 1, 0, 1))
        self.assertEqual([g["minutes"] for g in out["unattributed_gaps"]], [50])

    def test_scan_names_places_never_values(self):
        self.write(".harness/config.toml", self.config_text +
                   "\n[review]\nscan_patterns = { national_id = '\\b\\d{3}\\.\\d{3}\\.\\d{3}-\\d{2}\\b' }\n")
        cfg = config.load(self.root)
        signals.emit(cfg, "human_pause", "T-1", detail={"class": "technical", "question": "is 123.456.789-09 ok?"})
        signals.emit(cfg, "human_pause", "T-2", detail={"class": "technical", "question": "AKIA" + "Q" * 16})
        handoff = self.write("work/handoffs/core/T-1-x.md", "line\nkey ghp_" + "a" * 36 + "\n")
        code, out = quiet(fleet.main, cfg, ["scan", "T-1", "--handoff", str(handoff)])
        self.assertEqual(code, 1)
        self.assertEqual(out["findings"], ["signals.jsonl:1: personal data (national_id)", "T-1-x.md:2: GitHub token"])
        self.assertNotIn("123.456", json.dumps(out))
        self.assertEqual(quiet(fleet.main, cfg, ["scan", "T-3"])[1]["scan"], "ok")

    def test_checkpoint_names_are_checked(self):
        with self.assertRaises(signals.SignalError):
            signals.emit(self.cfg, "checkpoint", "T-1", detail={"name": "C2"})
        signals.emit(self.cfg, "checkpoint", "T-1", detail={"name": "C1"})


class Silence(__import__("unittest").TestCase):
    """The silence rule alone: no slot, no tmux, no file times."""

    T0 = datetime.datetime(2026, 11, 25, 9, 0, tzinfo=datetime.UTC)

    def at(self, minutes):
        return self.T0 + datetime.timedelta(minutes=minutes)

    def ask(self, worker, now_minutes, waiting=False, gate=None, activity_minutes=0):
        return fleet.silence(worker, self.at(activity_minutes), self.at(now_minutes), silent_minutes=30,
                             waiting=waiting, gate=gate, ceiling_minutes=40)

    def test_reported_every_interval_while_nothing_moves_and_reset_by_activity(self):
        worker = {}
        rows = [(29, None), (30, 1), (45, None), (60, 2), (89, None), (90, 3)]
        for now, repeat in rows:
            with self.subTest(now=now):
                detail = self.ask(worker, now)
                self.assertEqual(detail and detail["repeat"], repeat)
        self.assertIsNone(self.ask(worker, 100, activity_minutes=95))  # it moved: counting starts again
        self.assertEqual(self.ask(worker, 125, activity_minutes=95)["repeat"], 1)

    def test_a_question_or_a_gate_under_the_ceiling_is_not_silence(self):
        self.assertIsNone(self.ask({}, 60, waiting=True))
        self.assertIsNone(self.ask({}, 60, gate={"name": "full:full[0]", "minutes": 39}))
        past = self.ask({}, 60, gate={"name": "full:full[0]", "minutes": 40})
        self.assertEqual(past["gate"]["name"], "full:full[0]")
