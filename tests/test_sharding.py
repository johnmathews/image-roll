"""The split of the tests over CI's runners."""

from __future__ import annotations

import argparse

import pytest

from tests.sharding import Shard, shard


@pytest.mark.parametrize("total", [1, 2, 3, 4])
@pytest.mark.parametrize("count", [0, 1, 2, 3, 100])
def test_each_test_is_in_exactly_one_shard(total: int, count: int) -> None:
    tests = list(range(count))
    parts = [Shard(number, total).split(tests) for number in range(1, total + 1)]

    assert sorted(test for mine, _ in parts for test in mine) == tests
    assert all(sorted(mine + others) == tests for mine, others in parts)
    sizes = [len(mine) for mine, _ in parts]
    assert max(sizes) - min(sizes) <= 1


def test_a_shard_is_its_number_and_how_many_there_are() -> None:
    assert shard("2/3") == Shard(2, 3)


@pytest.mark.parametrize("text", ["", "3", "0/3", "4/3", "1/0", "1/3/", "-1/3", "a/b", "1 / 3"])
def test_what_is_no_shard_is_refused(text: str) -> None:
    with pytest.raises(argparse.ArgumentTypeError, match="is no shard"):
        shard(text)
