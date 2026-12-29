"""A part of the tests for each of CI's runners: ``pytest --shard 1/3``."""

from __future__ import annotations

import argparse
import re
from collections.abc import Sequence
from dataclasses import dataclass


@dataclass(frozen=True)
class Shard:
    """Part ``number`` of ``total``, counted from 1."""

    number: int
    total: int

    def split[Test](self, tests: Sequence[Test]) -> tuple[list[Test], list[Test]]:
        """The tests of this shard, and those of the others.

        Every ``total``-th test: a slow file is so spread over all shards, and a new test needs
        no list of durations. pytest collects in the same order everywhere, so each test is in
        exactly one shard.
        """
        own = self.number - 1
        mine = [test for at, test in enumerate(tests) if at % self.total == own]
        return mine, [test for at, test in enumerate(tests) if at % self.total != own]


def shard(text: str) -> Shard:
    """Reads ``1/3``."""
    found = re.fullmatch(r"([1-9][0-9]*)/([1-9][0-9]*)", text)
    if found is None or int(found[1]) > int(found[2]):
        raise argparse.ArgumentTypeError(
            f"{text!r} is no shard: give its number and how many there are, as in 1/3"
        )
    return Shard(int(found[1]), int(found[2]))
