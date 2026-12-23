#!/usr/bin/env python3
"""List the slowest tests of a unittest suite (WF-169, NFR-EXP-01).

    python3 tools/slow_tests.py [--top 20] [--start-dir tests]

Discovers as ``python3 -m unittest discover -s DIR`` does and runs the suite once, in process. Stdout holds one line
per listed test, ``<seconds>s  <test id>``, slowest first; everything else (the tests' own output, the summary, the
failures) goes to stderr. Stdlib only.
"""

import argparse
import contextlib
import sys
import time
import unittest


class TimingResult(unittest.TestResult):
    """A result that also keeps the wall-clock seconds of each test, from ``startTest`` to ``stopTest``."""

    def __init__(self):
        super().__init__()
        self.times: list[tuple[float, str]] = []
        self._started = 0.0

    def startTest(self, test):
        super().startTest(test)
        self._started = time.perf_counter()

    def stopTest(self, test):
        self.times.append((time.perf_counter() - self._started, test.id()))
        super().stopTest(test)


def positive(text: str) -> int:
    """An integer of at least 1, for ``--top``; argparse turns the refusal into exit 2 before any test runs."""
    try:
        value = int(text)
    except ValueError:
        raise argparse.ArgumentTypeError(f"not an integer: {text!r}") from None
    if value < 1:
        raise argparse.ArgumentTypeError(f"must be at least 1: {value}")
    return value


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="List the slowest tests of a unittest suite.")
    parser.add_argument("--top", type=positive, default=20, help="how many tests to list (default 20)")
    parser.add_argument("--start-dir", default="tests", help="the folder to discover tests in (default tests)")
    args = parser.parse_args(argv)

    result = TimingResult()
    with contextlib.redirect_stdout(sys.stderr):
        suite = unittest.TestLoader().discover(args.start_dir, top_level_dir=args.start_dir)
        suite.run(result)
    for seconds, test_id in sorted(result.times, reverse=True)[:args.top]:
        print(f"{seconds:.2f}s  {test_id}")
    total = sum(seconds for seconds, _ in result.times)
    print(f"ran {result.testsRun} tests in {total:.2f}s; {len(result.failures)} failed, {len(result.errors)} errors",
          file=sys.stderr)
    for label, found in (("FAIL", result.failures), ("ERROR", result.errors)):
        for test, _ in found:
            print(f"{label}: {test.id()}", file=sys.stderr)
    return 0 if result.wasSuccessful() else 1


if __name__ == "__main__":
    sys.exit(main())
