from support import RepoCase

from commands.review import ask
from core.ports import forge
from core.rules import pause
from core.records import signals
from core.records import state

ANSWER = {"schema_version": 1, "decision": "recommend", "confidence": 80, "option": "A",
          "recommendation": "keep it"}


class Ask(RepoCase):
    def setUp(self):
        super().setUp()
        state.init(self.cfg, "T-1", "core", ["src/app/**"], ["AC-01"])

    def test_the_arbiter_answer_is_recorded_as_advice(self):
        seen = []
        record, answer = ask.ask(self.cfg, "T-1", "technical", " A or B? ",
                                   consult=lambda st, q: seen.append((st["ticket"], q)) or ANSWER)
        self.assertEqual(seen, [("T-1", "A or B?")])
        self.assertEqual(answer, ANSWER)
        self.assertEqual(record["detail"]["arbiter"]["option"], "A")
        self.assertNotIn("schema_version", record["detail"]["arbiter"])
        self.assertEqual(pause.arbiter_view(record["detail"])["status"], "answered")

    def test_no_answer_is_recorded_with_its_reason_and_never_blocks(self):
        def blocked(st, q):
            raise forge.BlockedError("timed out")

        cases = {"human_only": ("merge", blocked), "off": ("technical", None), "unavailable": ("technical", blocked)}
        for status, (pause_class, consult) in cases.items():
            with self.subTest(status):
                record, answer = ask.ask(self.cfg, "T-1", pause_class, "q?", consult)
                self.assertIsNone(answer)
                self.assertEqual(pause.arbiter_view(record["detail"])["status"], status)
        self.assertEqual(pause.arbiter_view(record["detail"])["reason"], "timed out")
        self.assertEqual(pause.arbiter_view({})["status"], "not_recorded")

    def test_bad_questions_record_nothing(self):
        for pause_class, question in (("whim", "q?"), ("technical", "  "), ("technical", "AKIA" + "B" * 16)):
            with self.subTest(question), self.assertRaises(ask.PauseError):
                ask.ask(self.cfg, "T-1", pause_class, question)
        self.assertEqual(pause.of(signals.load(self.cfg), "T-1"), [])


class Answers(RepoCase):
    def ask(self, ticket="T-1"):
        return signals.emit(self.cfg, pause.TYPE, ticket, detail={"class": "technical", "question": "q?"})["id"]

    def test_answered_reads_the_store_either_way_and_a_later_answer_wins(self):
        first, second = self.ask(), self.ask()
        signals.resolve(self.cfg, first, "A")
        signals.resolve(self.cfg, first, "B")
        signals.emit(self.cfg, "resolution", "-", detail={"ref": second, "resolution": " "})  # a blank: still open
        for records in (signals.read(self.cfg.signals_store), signals.load(self.cfg)):
            with self.subTest(len(records)):
                found = pause.answers(records)
                self.assertEqual(list(found), [first])
                self.assertEqual(found[first]["text"], "B")
                self.assertIsNotNone(found[first]["at"])
        # The answer names the resolution that gave it; folded records keep only the answer.
        latest = [r for r in signals.read(self.cfg.signals_store) if r["type"] == "resolution"][-2]
        self.assertEqual(pause.answers(signals.read(self.cfg.signals_store))[first]["id"], latest["id"])
        self.assertIsNone(pause.answers(signals.load(self.cfg))[first]["id"])

    def test_spans_run_from_each_question_to_its_answer_or_stay_open(self):
        answered, still_open, _ = self.ask(), self.ask(), self.ask("T-2")
        signals.resolve(self.cfg, answered, "go on")
        for records in (signals.read(self.cfg.signals_store), signals.load(self.cfg)):
            with self.subTest(len(records)):
                at = {r["id"]: r["at"] for r in records if r["type"] == pause.TYPE}
                found = pause.spans(records, "T-1")
                self.assertEqual([asked for asked, _ in found], [at[answered], at[still_open]])
                self.assertIsNotNone(found[0][1])
                self.assertIsNone(found[1][1])

    def test_the_wait_runs_from_the_question_to_the_answer_that_settled_it(self):
        answered, still_open = self.ask(), self.ask()
        signals.resolve(self.cfg, answered, "go on")
        for records in (signals.read(self.cfg.signals_store), signals.load(self.cfg)):
            with self.subTest(len(records)):
                waited = pause.waits(records)
                self.assertEqual(list(waited), [answered])
                self.assertGreaterEqual(waited[answered], 0)
        records = signals.read(self.cfg.signals_store)
        records[0]["at"] = None  # a question with no time has no wait
        self.assertEqual(pause.waits(records), {})

    def test_the_open_pause_is_the_newest_neither_answered_nor_relayed(self):
        older, newer, other = self.ask(), self.ask(), self.ask("T-2")
        records = signals.read(self.cfg.signals_store)
        self.assertEqual(pause.open_pause(records, "T-1")["id"], newer)
        self.assertEqual(pause.open_pause(records, "T-1", relayed={newer})["id"], older)
        signals.resolve(self.cfg, older, "go on")
        self.assertIsNone(pause.open_pause(signals.read(self.cfg.signals_store), "T-1", relayed={newer}))
        self.assertEqual(pause.open_pause(records, "T-2")["id"], other)
