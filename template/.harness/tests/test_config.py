import textwrap

from support import CONFIG, RepoCase

from core.records import config
from commands.many import configcmd
from core.tools import globs
from core.rules import scope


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
            samples = scope.samples_for(pattern)
            self.assertTrue(samples, pattern)
            for sample in samples:
                self.assertTrue(globs.glob_to_re(pattern).match(sample), (pattern, sample))

    def test_the_drafts_folder_ends_in_one_slash(self):
        self.assertTrue(config.drafts_folder(self.cfg).endswith("/"))
        for given in ("notes", "notes/"):
            with self.subTest(given):
                self.cfg.raw["fleet"] = {"drafts": given}
                self.assertEqual(config.drafts_folder(self.cfg), "notes/")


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

    def test_review_lens_rules_are_checked_by_h_config_not_at_load(self):
        """The guard loads the config on every write: a bad lens table fails `h config`, not writes."""
        for extra, why in [('\n[review.lenses.lenses.security]\npaths = { p = "^src/" }\n', "unknown lens ['lenses']"),
                           ('\n[review.lenses.security]\npaths = { p = "(" }\n', "invalid regex")]:
            with self.subTest(why):
                errors = configcmd.section_errors(self.reload(CONFIG + extra))
                self.assertTrue(any(why in e for e in errors), errors)
        self.assertEqual(configcmd.section_errors(self.reload(CONFIG + '\n[review.lenses.security]\npaths = { p = "^src/" }\n')), [])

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


class SectionErrors(RepoCase):
    """`h config` runs each section's own parser: a bad value fails there, not at the step that reads it."""

    def errors(self, extra=""):
        self.write(".harness/config.toml", self.config_text + extra)
        return configcmd.section_errors(config.load(self.root))

    def test_the_template_and_the_test_config_are_clean(self):
        self.assertEqual(self.errors(), [])

    def test_each_section_is_checked(self):
        cases = {
            "review.forge": "\n[review]\nforge = 'gitlab'\n",
            "review.min_confidence": "\n[review]\nmin_confidence = 101\n",
            "review.arbiter.enabled": "\n[review.arbiter]\nenabled = 'yes'\n",
            "fleet.effort": "\n[fleet]\neffort = 'maximal'\n",
            "review.scan_patterns.id": "\n[review]\nscan_patterns = { id = '(' }\n",
            "ac.tag": "\n[ac]\ntag = '@ac(AC-\\d+)'\n",
            "ac.run": "\n[ac]\nrun = 'pytest'\n",
            "ac.no_tests_exit_codes": "\n[ac]\nno_tests_exit_codes = ['5']\n",
            "ac.no_tests_patterns": "\n[ac]\nno_tests_patterns = ['(']\n",
            "mutant.run": "\n[mutant]\nrun = 'pytest'\n",
            "mutant.fail_exit_codes": "\n[mutant]\nfail_exit_codes = [true]\n",
            "mutant.timeout": "\n[mutant]\ntimeout = 0\n",
            "tracker.kind": "\n[tracker]\nkind = 'gitlab'\n",
            "tracker.dir": "\n[tracker]\ndir = 3\n",
        }
        for where, extra in cases.items():
            with self.subTest(where):
                found = self.errors(extra)
                self.assertEqual(len(found), 1, found)
                self.assertIn(where, found[0])

    def test_a_bad_runner_or_tracker_does_not_stop_the_load(self):
        # The guard loads the config on every write: these sections fail at h config, not there.
        extra = "\n[mutant]\ntimeout = 0\n\n[tracker]\nkind = 'gitlab'\n"
        found = self.errors(extra)  # errors() loads the config first: load accepts them
        self.assertEqual(len(found), 2, found)

    def test_a_good_runner_is_clean(self):
        extra = ("\n[mutant]\nrun = 'pytest {test}'\nfail_exit_codes = [1, 2]\ntimeout = 60\n"
                 "\n[tracker]\nkind = 'none'\ndir = 'tickets'\n")
        self.assertEqual(self.errors(extra), [])

    def test_a_missing_review_schema_is_an_error(self):
        (self.root / ".harness/review/lens-schema.json").unlink()
        self.assertTrue(any("cannot read" in e for e in self.errors()))

    def test_default_branch(self):
        self.assertEqual(self.cfg.default_branch, "main")
        self.write(".harness/config.toml", self.config_text.replace("[project]", "[project]\ndefault_branch = \"trunk\"", 1))
        self.assertEqual(config.load(self.root).default_branch, "trunk")
