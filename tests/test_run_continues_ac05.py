"""WF-132 AC-05: started by hand, each command still stops where it does today."""

import unittest

from run_continues_support import SECTIONS, STOPS, exception_paragraph, flat, read, section


class ByHand(unittest.TestCase):
    def test_each_closing_stop_stays_and_the_exception_is_conditional(self):
        """@ac(WF-132:AC-05)"""
        for name, (stop, target) in STOPS.items():
            with self.subTest(command=name):
                body = flat(read(name))
                self.assertEqual(body.count(stop), 1, f"{name}: the closing stop must stay, once")
                para = exception_paragraph(section(name, SECTIONS[name]))
                self.assertLess(body.index(stop), body.index(para))
                self.assertIn(target, para)
                # the continue wording appears only inside the paragraph
                self.assertEqual(body.count(target), para.count(target), f"{name}: {target} outside the exception")


if __name__ == "__main__":
    unittest.main()
