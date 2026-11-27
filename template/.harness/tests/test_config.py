import textwrap

from support import CONFIG, RepoCase

import config
import guard


class ConfigLoad(RepoCase):
    def test_loads_the_fixture(self):
        self.assertEqual(self.cfg.name, "toy")
        self.assertIn("scripts/check.sh", self.cfg.harness)
        self.assertIn(".harness/**", self.cfg.harness)
        self.assertEqual(self.cfg.caps["amendments"], 3)

    def test_ticket_ids_follow_the_pattern(self):
        self.assertTrue(self.cfg.is_ticket("T-12"))
        self.assertFalse(self.cfg.is_ticket("X-12"))
        self.assertFalse(self.cfg.is_ticket("T-12x"))
        self.assertEqual(self.cfg.find_ticket("active: T-7\n"), "T-7")
        self.assertIsNone(self.cfg.find_ticket("nothing here"))

    def test_find_root_walks_up(self):
        nested = self.root / "src" / "deep"
        nested.mkdir(parents=True)
        self.assertEqual(config.find_root(nested), self.root)

    def test_runtime_present_gives_no_g1_warning(self):
        self.assertFalse([w for w in config.check(self.cfg) if "[runtime]" in w])

    def test_every_denied_glob_has_a_sample_it_matches(self):
        for pattern in self.cfg.deny_all:
            samples = guard.samples_for(pattern)
            self.assertTrue(samples, pattern)
            for sample in samples:
                self.assertTrue(guard.glob_to_re(pattern).match(sample), (pattern, sample))


class ConfigRejects(RepoCase):
    def reload(self, text):
        self.write(".harness/config.toml", text)
        return config.load(self.root)

    def assertRejected(self, text, fragment):
        with self.assertRaises(config.ConfigError) as ctx:
            self.reload(text)
        self.assertIn(fragment, str(ctx.exception))

    def test_missing_project(self):
        self.assertRejected("[paths]\nfoundation = []\n", "[project]")

    def test_bad_ticket_regex(self):
        self.assertRejected('[project]\nname="x"\nticket_pattern="T-(\\\\d+"\n', "valid regex")

    def test_ticket_pattern_matching_empty(self):
        self.assertRejected('[project]\nname="x"\nticket_pattern=".*"\n', "empty id")

    def test_invalid_toml(self):
        self.assertRejected("[project\n", "config.toml")

    def test_unknown_cap(self):
        self.assertRejected(CONFIG + "\n[caps]\nretries = 2\n", "unknown cap")

    def test_non_positive_cap(self):
        self.assertRejected(CONFIG + "\n[caps]\namendments = 0\n", "positive integer")

    def test_bad_loop(self):
        self.assertRejected(CONFIG.replace('loop  = "tdd"', 'loop  = "bdd"'), "loop must be")

    def test_verify_only_needs_verify(self):
        self.assertRejected(CONFIG.replace('verify = ["echo ok"]', ""), "needs a 'verify'")

    def test_always_allow_cannot_overlap_the_denylist(self):
        self.assertRejected(
            CONFIG.replace('always_allow        = ["work/handoffs/**", "work/retros/**"]',
                           'always_allow        = ["docs/adr/notes.md"]'),
            "overlaps the denylist",
        )

    def test_review_lens_rules_are_checked_at_load(self):
        self.assertRejected(CONFIG + '\n[review.lenses.lenses.security]\npaths = { p = "^src/" }\n',
                            "unknown lens ['lenses']")
        self.assertRejected(CONFIG + '\n[review.lenses.security]\npaths = { p = "(" }\n', "invalid regex")
        self.reload(CONFIG + '\n[review.lenses.security]\npaths = { p = "^src/" }\n')

    def test_signal_store_must_be_tier_b(self):
        self.assertRejected(CONFIG + '\n[signals]\nstore = "logs/signals.jsonl"\n', "Tier B")


class ConfigWarnings(RepoCase):
    config_text = textwrap.dedent(
        """
        [project]
        name = "bare"
        ticket_pattern = 'B-\\d+'
        [paths]
        foundation = []
        [unknwon]
        x = 1
        """
    )

    def test_warns_on_missing_runtime_unknown_section_and_empty_foundation(self):
        warnings = "\n".join(config.check(self.cfg))
        self.assertIn("[runtime] is not configured", warnings)
        self.assertIn("[unknwon]", warnings)
        self.assertIn("Tier A protects nothing", warnings)


class G0bSelectsNothing(RepoCase):
    """A tdd area with an area gate but no test_dirs makes G0b pass having run nothing."""

    base = textwrap.dedent(
        """
        [project]
        name = "g0b"
        ticket_pattern = 'G-\\d+'
        [areas.core]
        paths = ["src/**"]
        loop = "tdd"
        {core}
        [areas.ops]
        paths = ["ops/**"]
        loop = "verify-only"
        verify = ["echo ok"]
        [gates]
        {gates}
        """
    )

    def warnings(self, core="", gates='area = "pytest {dirs}"'):
        self.write(".harness/config.toml", self.base.format(core=core, gates=gates))
        return [w for w in config.check(config.load(self.root)) if "G0b will select" in w]

    def test_warns_for_a_tdd_area_without_test_dirs(self):
        found = self.warnings()
        self.assertEqual(len(found), 1, found)
        self.assertIn("area core", found[0])

    def test_quiet_when_test_dirs_or_area_always_is_set(self):
        self.assertEqual(self.warnings(core='test_dirs = ["tests"]'), [])
        self.assertEqual(self.warnings(gates='area = "pytest {dirs}"\narea_always = ["tests"]'), [])

    def test_quiet_without_an_area_gate(self):
        self.assertEqual(self.warnings(gates=""), [])
