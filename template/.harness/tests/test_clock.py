import datetime
import re
import unittest

import support  # noqa: F401  (puts bin/ on the path)

from core.tools import clock


class Clock(unittest.TestCase):
    def test_stamp_is_utc_to_the_second(self):
        self.assertRegex(clock.stamp(), r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\+00:00$")

    def test_parse_reads_every_stamp_back_timezone_aware(self):
        utc = datetime.datetime(2026, 11, 27, 18, 8, 36, tzinfo=datetime.UTC)
        for text in ("2026-11-27T18:08:36+00:00", "2026-11-27T18:08:36Z", "2026-11-27T18:08:36"):
            with self.subTest(text):
                self.assertEqual(clock.parse(text), utc)
        self.assertEqual(clock.parse(clock.stamp()).tzinfo, datetime.UTC)
        with self.assertRaises(ValueError):
            clock.parse("yesterday")


if __name__ == "__main__":
    unittest.main()
