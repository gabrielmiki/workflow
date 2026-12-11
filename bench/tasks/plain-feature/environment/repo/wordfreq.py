"""Count the words of a text file."""

import argparse
import re
import sys
from collections import Counter


def count(text):
    """The words of ``text`` (lower-cased, letters and apostrophes) with their counts."""
    return Counter(re.findall(r"[a-z']+", text.lower()))


def ranked(counts):
    """(word, count) pairs, most frequent first, ties in alphabetical order."""
    return sorted(counts.items(), key=lambda wc: (-wc[1], wc[0]))


def main(argv=None):
    parser = argparse.ArgumentParser(prog="wordfreq", description=__doc__)
    parser.add_argument("file", help="the text file to count")
    args = parser.parse_args(argv)
    with open(args.file, encoding="utf-8") as f:
        counts = count(f.read())
    for word, n in ranked(counts):
        print(f"{word} {n}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
