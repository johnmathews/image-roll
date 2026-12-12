"""The stored form of the password: an scrypt hash that carries its salt and its cost."""

from __future__ import annotations

import hashlib
import hmac
from typing import Any

import pytest

from image_roll.web.passwords import PasswordHash, hash_password


def cheap(password: str) -> PasswordHash:
    """A hash at the lowest cost scrypt takes."""
    return hash_password(password, n=16, r=1, p=1)


def test_a_hash_matches_its_password_and_no_other() -> None:
    stored = cheap("correct horse")

    assert stored.matches("correct horse")
    assert not stored.matches("correct horsf")
    assert not stored.matches("")
    assert not stored.matches("correct horse ")


def test_the_string_carries_the_salt_and_the_cost_and_reads_back() -> None:
    stored = hash_password("pässword ✓", n=32, r=2, p=1)
    text = stored.encode()

    name, n, r, p, salt, key = text.split(":")
    assert (name, n, r, p) == ("scrypt", "32", "2", "1")
    assert bytes.fromhex(salt) == stored.salt
    assert len(stored.salt) == 16
    assert len(bytes.fromhex(key)) == 32
    assert PasswordHash.parse(text) == stored
    assert PasswordHash.parse(f"  {text}\n").matches("pässword ✓")


def test_the_string_survives_a_shell_and_an_env_file() -> None:
    """The runbook reads the settings file with a shell, where $ and quotes change a value."""
    text = cheap("x").encode()

    assert set(text) <= set("scrypt:0123456789abcdef")


def test_two_hashes_of_one_password_differ_by_their_salt() -> None:
    first = cheap("the same")
    second = cheap("the same")

    assert first.salt != second.salt
    assert first.key != second.key
    assert first.matches("the same")
    assert second.matches("the same")


def test_the_default_cost_is_the_one_the_command_writes() -> None:
    stored = hash_password("a real cost")

    assert (stored.n, stored.r, stored.p) == (2**15, 8, 1)
    assert stored.matches("a real cost")
    assert not stored.matches("another")


def test_a_match_is_decided_by_a_constant_time_comparison(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    compared: list[tuple[bytes, bytes]] = []

    def record(a: bytes, b: bytes) -> bool:
        compared.append((a, b))
        return a == b

    monkeypatch.setattr(hmac, "compare_digest", record)
    stored = cheap("secret")

    assert stored.matches("secret")
    assert not stored.matches("wrong")
    assert len(compared) == 2
    assert all(theirs == stored.key or ours == stored.key for theirs, ours in compared)


def test_every_check_runs_scrypt_with_the_stored_salt_and_cost(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[dict[str, Any]] = []
    real = hashlib.scrypt

    def counted(password: bytes, **options: Any) -> bytes:
        calls.append(options)
        return real(password, **options)

    stored = hash_password("secret", n=32, r=2, p=1)
    monkeypatch.setattr(hashlib, "scrypt", counted)

    stored.matches("secret")
    stored.matches("x" * 500)

    assert [(call["salt"], call["n"], call["r"], call["p"]) for call in calls] == [
        (stored.salt, 32, 2, 1)
    ] * 2


@pytest.mark.parametrize(
    ("text", "reason"),
    [
        ("", "6 parts"),
        ("demo-password", "6 parts"),
        ("scrypt:16:1:1:00112233445566778899aabbccddeeff", "6 parts"),
        ("bcrypt:16:1:1:00112233445566778899aabbccddeeff:" + "ab" * 32, "scrypt"),
        ("scrypt:sixteen:1:1:00112233445566778899aabbccddeeff:" + "ab" * 32, "whole numbers"),
        ("scrypt:17:1:1:00112233445566778899aabbccddeeff:" + "ab" * 32, "power of two"),
        ("scrypt:1:1:1:00112233445566778899aabbccddeeff:" + "ab" * 32, "power of two"),
        (f"scrypt:{2**21}:8:1:00112233445566778899aabbccddeeff:" + "ab" * 32, "n is"),
        ("scrypt:16:0:1:00112233445566778899aabbccddeeff:" + "ab" * 32, "r is"),
        ("scrypt:16:64:1:00112233445566778899aabbccddeeff:" + "ab" * 32, "r is"),
        ("scrypt:16:1:0:00112233445566778899aabbccddeeff:" + "ab" * 32, "p is"),
        (f"scrypt:{2**20}:8:1:00112233445566778899aabbccddeeff:" + "ab" * 32, "256 MiB"),
        ("scrypt:16:1:1:not-hex:" + "ab" * 32, "hexadecimal"),
        ("scrypt:16:1:1:0011:" + "ab" * 32, "salt"),
        ("scrypt:16:1:1:00112233445566778899aabbccddeeff:abcd", "key"),
    ],
)
def test_a_string_that_is_no_hash_is_refused_with_the_reason(text: str, reason: str) -> None:
    with pytest.raises(ValueError, match=reason) as refused:
        PasswordHash.parse(text)

    # The reason never repeats the value: a person may have pasted the password itself.
    if text:
        assert text not in str(refused.value)


def test_a_hash_never_shows_its_key_or_salt_in_a_repr() -> None:
    stored = cheap("secret")

    assert stored.key.hex() not in repr(stored)
    assert stored.salt.hex() not in repr(stored)
    assert repr(stored.key) not in repr(stored)
