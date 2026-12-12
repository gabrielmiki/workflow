"""WF-126 AC-02: usage is read from the transcripts, each message once, priced per model.

Expected costs are computed here by hand from the pricing page
(``work/handoffs/harness/evidence/WF-126/pricing.txt``, USD per million tokens), never from
``bench.usage.PRICES``: a wrong table entry fails.
"""

import json
import unittest

from bench_real_support import assistant, record, text, usage_mod

M = 1_000_000
# input, 5m cache write, 1h cache write, cache read, output (pricing.txt)
SONNET = (2.00, 2.50, 4.00, 0.10, 10.00)
HAIKU = (0.10, 0.125, 0.20, 0.01, 0.50)
HAIKU_LONG = (0.50, 0.625, 1.00, 0.05, 2.50)
PAGE = {"claude-fable-5-2": (8.00, 10.00, 16.00, 0.20, 40.00), "claude-opus-5-5": (4.00, 5.00, 8.00, 0.20, 20.00),
        "claude-sonnet-5-5": SONNET, "claude-haiku-5-5": HAIKU}


def cost(rates, input=0, w5=0, w1=0, read=0, output=0):
    return (input * rates[0] + w5 * rates[1] + w1 * rates[2] + read * rates[3] + output * rates[4]) / M


class Summarize(unittest.TestCase):
    def summarize(self, *texts):
        return usage_mod(self).summarize(list(texts))

    def model(self, result, name):
        self.assertIn(name, result["models"], result)
        return result["models"][name]

    def test_a_message_written_on_three_lines_counts_once(self):
        """@ac(WF-126:AC-02)"""
        line = assistant("m1", input=10, cache_write=1000, split=(0, 1000), cache_read=5000, output=200)
        r = self.summarize(text(line, line, line))
        s = self.model(r, "claude-sonnet-5-5")
        self.assertEqual((s["input"], s["cache_write_5m"], s["cache_write_1h"], s["cache_read"], s["output"]),
                         (10, 0, 1000, 5000, 200))
        self.assertEqual(s["messages"], 1)
        self.assertAlmostEqual(r["cost_usd"], cost(SONNET, input=10, w1=1000, read=5000, output=200), places=9)

    def test_a_message_id_in_two_files_counts_once(self):
        """@ac(WF-126:AC-02)"""
        line = assistant("m1", input=7, output=3)
        r = self.summarize(text(line), text(line))
        self.assertEqual(r["n_input_tokens"], 7)
        self.assertEqual(r["models"]["claude-sonnet-5-5"]["messages"], 1)
        self.assertEqual(r["n_output_tokens"], 3)

    def test_differing_copies_take_each_fields_largest_value(self):
        """@ac(WF-126:AC-02)"""
        a = assistant("m1", input=5, cache_read=900, output=100)
        b = assistant("m1", input=4, cache_read=1000, output=250)
        s = self.model(self.summarize(text(a, b)), "claude-sonnet-5-5")
        self.assertEqual((s["input"], s["cache_read"], s["output"]), (5, 1000, 250))

    def test_two_models_are_both_priced_and_summed(self):
        """@ac(WF-126:AC-02)"""
        main = text(assistant("m1", input=100, cache_write=2000, split=(2000, 0), cache_read=30000, output=500))
        sub = text(assistant("h1", "claude-haiku-5-5", input=50, cache_write=400, split=(0, 400),
                             cache_read=1000, output=80))
        r = self.summarize(main, sub)
        self.model(r, "claude-sonnet-5-5")
        h = self.model(r, "claude-haiku-5-5")
        self.assertEqual((h["input"], h["cache_write_5m"], h["cache_write_1h"], h["cache_read"], h["output"]),
                         (50, 0, 400, 1000, 80))
        want = cost(SONNET, input=100, w5=2000, read=30000, output=500) + cost(HAIKU, input=50, w1=400,
                                                                                  read=1000, output=80)
        self.assertAlmostEqual(r["cost_usd"], want, places=9)
        self.assertIsNone(r["cost_missing"])

    def test_a_haiku_prompt_over_100000_tokens_pays_the_long_rates(self):
        """@ac(WF-126:AC-02)"""
        over = assistant("h1", "claude-haiku-5-5", input=1, cache_write=0, cache_read=100_000, output=10)
        at = assistant("h2", "claude-haiku-5-5", input=0, cache_read=100_000, output=10)
        r_over = self.summarize(text(over))
        r_at = self.summarize(text(at))
        self.assertAlmostEqual(r_over["cost_usd"], cost(HAIKU_LONG, input=1, read=100_000, output=10), places=9)
        self.assertAlmostEqual(r_at["cost_usd"], cost(HAIKU, read=100_000, output=10), places=9)

    def test_every_price_entry_matches_the_pricing_page(self):
        """@ac(WF-126:AC-02)"""
        self.assertEqual(set(usage_mod(self).PRICES), set(PAGE))
        kinds = {"input": {"input": 1000}, "w5": {"cache_write": 1000, "split": (1000, 0)},
                 "w1": {"cache_write": 1000, "split": (0, 1000)}, "read": {"cache_read": 1000}, "output": {"output": 1000}}
        for model, rates in PAGE.items():
            for kind, fields in kinds.items():
                with self.subTest(model=model, kind=kind):
                    r = self.summarize(text(assistant("m1", model, **fields)))
                    self.assertAlmostEqual(r["cost_usd"], cost(rates, **{kind: 1000}), places=9)

    def test_cache_writes_count_toward_the_long_prompt_threshold(self):
        """@ac(WF-126:AC-02)"""
        r = self.summarize(text(assistant("h1", "claude-haiku-5-5", cache_write=110_000, split=(60_000, 50_000))))
        self.assertAlmostEqual(r["cost_usd"], cost(HAIKU_LONG, w5=60_000, w1=50_000), places=9)

    def test_a_split_over_the_total_is_taken_as_it_is(self):
        """@ac(WF-126:AC-02)"""
        s = self.model(self.summarize(text(assistant("m1", cache_write=100, split=(80, 70)))), "claude-sonnet-5-5")
        self.assertEqual((s["cache_write_5m"], s["cache_write_1h"]), (80, 70))

    def test_a_synthetic_record_with_usage_is_not_counted(self):
        """@ac(WF-126:AC-02)"""
        r = self.summarize(text(assistant("m1", output=5), assistant("syn1", "<synthetic>", input=9, output=9)))
        self.assertEqual(set(r["models"]), {"claude-sonnet-5-5"})
        self.assertEqual((r["n_input_tokens"], r["n_output_tokens"], r["skipped"]), (0, 5, 0))

    def test_a_boolean_or_an_impossible_count_makes_the_line_unreadable(self):
        """@ac(WF-126:AC-02)"""
        boolean = assistant("b1", input=1).replace('"input_tokens": 1', '"input_tokens": true')
        self.assertIn("true", boolean)
        r = self.summarize(text(boolean, assistant("b2", output=10**12 + 1), assistant("m1", output=10**12)))
        self.assertEqual((r["skipped"], r["n_output_tokens"]), (2, 10**12))

    def test_a_line_separator_inside_a_message_does_not_split_it(self):
        """@ac(WF-126:AC-02)"""
        line = assistant("m1", output=5, text="SEP").replace("SEP", "a\u2028b")
        self.assertIn("\u2028", line)
        r = self.summarize(text(line))
        self.assertEqual((r["skipped"], r["n_output_tokens"]), (0, 5))

    def test_cache_writes_without_a_split_are_priced_as_1h(self):
        """@ac(WF-126:AC-02)"""
        r = self.summarize(text(assistant("m1", cache_write=1000)))
        s = self.model(r, "claude-sonnet-5-5")
        self.assertEqual((s["cache_write_5m"], s["cache_write_1h"]), (0, 1000))
        self.assertAlmostEqual(r["cost_usd"], cost(SONNET, w1=1000), places=9)

    def test_a_short_split_prices_the_remainder_as_1h(self):
        """@ac(WF-126:AC-02)"""
        r = self.summarize(text(assistant("m1", cache_write=1000, split=(300, 200))))
        s = self.model(r, "claude-sonnet-5-5")
        self.assertEqual((s["cache_write_5m"], s["cache_write_1h"]), (300, 700))
        self.assertAlmostEqual(r["cost_usd"], cost(SONNET, w5=300, w1=700), places=9)

    def test_an_unpriced_model_counts_tokens_and_marks_the_cost_missing(self):
        """@ac(WF-126:AC-02)"""
        r = self.summarize(text(assistant("m1", input=10, output=5),
                                assistant("x1", "claude-unknown-9", input=20, output=7)))
        self.assertEqual(self.model(r, "claude-unknown-9")["input"], 20)
        self.assertEqual(r["n_input_tokens"], 30)
        self.assertIsNone(r["cost_usd"])
        self.assertIn("claude-unknown-9", r["cost_missing"])

    def test_a_model_name_outside_the_pattern_counts_as_other_with_cost_missing(self):
        """@ac(WF-126:AC-02)"""
        long_name = "claude-" + "a" * 65
        r = self.summarize(text(assistant("m1", input=10, output=5),
                                assistant("x1", "Evil Name $(id)", input=3, output=1),
                                assistant("x2", long_name, input=2, output=1)))
        self.assertEqual(set(r["models"]), {"claude-sonnet-5-5", "other"})
        self.assertEqual(r["models"]["other"]["input"], 5)
        self.assertEqual(r["models"]["other"]["messages"], 2)
        self.assertIsNone(r["cost_usd"])
        self.assertIn("other", r["cost_missing"])
        self.assertNotIn("Evil", json.dumps(r))
        self.assertNotIn(long_name, json.dumps(r))

    def test_synthetic_and_zero_usage_records_are_not_counted(self):
        """@ac(WF-126:AC-02)"""
        r = self.summarize(text(assistant("m1", input=10, output=5),
                                assistant("syn1", "<synthetic>"),
                                assistant("z1", "claude-unknown-9")))
        self.assertEqual(set(r["models"]), {"claude-sonnet-5-5"})
        self.assertIsNone(r["cost_missing"])
        self.assertAlmostEqual(r["cost_usd"], cost(SONNET, input=10, output=5), places=9)

    def test_unreadable_lines_are_skipped_and_counted(self):
        """@ac(WF-126:AC-02)"""
        no_id = assistant("m9", input=1).replace('"id": "m9", ', "")
        bad_values = [assistant("b1", input=-5), assistant("b2", input=1).replace('"input_tokens": 1', '"input_tokens": "abc"'),
                      assistant("b3", input=1).replace('"input_tokens": 1', '"input_tokens": 1.5')]
        r = self.summarize(text("not json", "[1, 2]", no_id, *bad_values, assistant("m1", input=10, output=5)))
        self.assertEqual(r["skipped"], 6)
        self.assertEqual(r["n_input_tokens"], 10)

    def test_user_system_and_summary_records_are_not_counted(self):
        """@ac(WF-126:AC-02)"""
        r = self.summarize(text(record("user"), record("system"), record("summary"),
                                assistant("m1", input=3, output=2)))
        self.assertEqual((r["n_input_tokens"], r["n_output_tokens"]), (3, 2))
        self.assertEqual(r["skipped"], 0)

    def test_a_last_line_without_a_newline_is_counted(self):
        """@ac(WF-126:AC-02)"""
        r = self.summarize(text(assistant("m1", output=2), assistant("m2", output=3), final_newline=False))
        self.assertEqual(r["n_output_tokens"], 5)

    def test_no_usage_is_missing_never_zero(self):
        """@ac(WF-126:AC-02)"""
        for texts in ([], [text(record("user"))], [""]):
            r = self.summarize(*texts)
            for k in ("n_input_tokens", "n_cache_tokens", "n_output_tokens", "cost_usd"):
                self.assertIsNone(r[k], (texts, k))

    def test_totals_add_input_cache_writes_and_reads(self):
        """@ac(WF-126:AC-02)"""
        r = self.summarize(text(assistant("m1", input=10, cache_write=100, split=(40, 60), cache_read=1000, output=7),
                                assistant("h1", "claude-haiku-5-5", input=1, cache_read=50, output=2)))
        self.assertEqual(r["n_input_tokens"], 10 + 100 + 1000 + 1 + 50)
        self.assertEqual(r["n_cache_tokens"], 1050)
        self.assertEqual(r["n_output_tokens"], 9)


if __name__ == "__main__":
    unittest.main()
