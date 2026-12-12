"""The stored form of the login's password: an scrypt hash with its salt and its cost.

    scrypt:<n>:<r>:<p>:<salt in hex>:<key in hex>

The string holds no ``$``, space or quote, so a shell and an env file leave it
as it is. ``image-roll hash-password`` writes it and the login reads it. The
password itself is stored nowhere.
"""

from __future__ import annotations

import hashlib
import hmac
import secrets
from dataclasses import dataclass, field

NAME = "scrypt"
#: The cost a new hash gets: about 32 MiB and a few tens of milliseconds per check.
DEFAULT_N = 2**15
DEFAULT_R = 8
DEFAULT_P = 1
SALT_BYTES = 16
KEY_BYTES = 32

#: The largest cost a stored hash may ask for, so that a mistyped setting cannot make
#: every login take minutes or more memory than the machine has.
MAX_N = 2**20
MAX_R = 32
MAX_P = 16
MAX_MEMORY_BYTES = 256 * 2**20
_MIN_SALT_BYTES = 8
_MIN_KEY_BYTES = 16


@dataclass(frozen=True, slots=True)
class PasswordHash:
    """One password as scrypt left it: the cost, the salt and the derived key."""

    n: int
    r: int
    p: int
    salt: bytes = field(repr=False)
    key: bytes = field(repr=False)

    @classmethod
    def parse(cls, text: str) -> PasswordHash:
        """Read the string form. A ``ValueError`` says why not, and never repeats the value."""
        parts = text.strip().split(":")
        if len(parts) != 6:
            raise ValueError(
                f"it has {len(parts)} parts between colons, and a hash has 6 parts: "
                "scrypt:<n>:<r>:<p>:<salt>:<key>"
            )
        name, n_text, r_text, p_text, salt_text, key_text = parts
        if name != NAME:
            raise ValueError(f"it does not start with {NAME}:, the one kind of hash that is read")
        try:
            n, r, p = int(n_text), int(r_text), int(p_text)
        except ValueError:
            raise ValueError("its cost values n, r and p are not all whole numbers") from None
        if n < 2 or n & (n - 1):
            raise ValueError("its n is not a power of two of 2 or more")
        if n > MAX_N:
            raise ValueError(f"its n is larger than {MAX_N}")
        if not 1 <= r <= MAX_R:
            raise ValueError(f"its r is not between 1 and {MAX_R}")
        if not 1 <= p <= MAX_P:
            raise ValueError(f"its p is not between 1 and {MAX_P}")
        if 128 * n * r > MAX_MEMORY_BYTES:
            raise ValueError(
                f"its n and r together need more than {MAX_MEMORY_BYTES // 2**20} MiB for "
                "every login"
            )
        try:
            salt, key = bytes.fromhex(salt_text), bytes.fromhex(key_text)
        except ValueError:
            raise ValueError("its salt and key are not both written in hexadecimal") from None
        if len(salt) < _MIN_SALT_BYTES:
            raise ValueError(f"its salt is shorter than {_MIN_SALT_BYTES} bytes")
        if len(key) < _MIN_KEY_BYTES:
            raise ValueError(f"its key is shorter than {_MIN_KEY_BYTES} bytes")
        return cls(n=n, r=r, p=p, salt=salt, key=key)

    def encode(self) -> str:
        """The string form that goes in the settings file."""
        return f"{NAME}:{self.n}:{self.r}:{self.p}:{self.salt.hex()}:{self.key.hex()}"

    def matches(self, password: str) -> bool:
        """Whether ``password`` gives this key. Always one scrypt run and one comparison."""
        derived = _derive(password, self.salt, self.n, self.r, self.p, len(self.key))
        return hmac.compare_digest(derived, self.key)


def hash_password(
    password: str,
    *,
    n: int = DEFAULT_N,
    r: int = DEFAULT_R,
    p: int = DEFAULT_P,
    salt: bytes | None = None,
) -> PasswordHash:
    """Hash a password with a salt of its own."""
    salt = secrets.token_bytes(SALT_BYTES) if salt is None else salt
    return PasswordHash(n=n, r=r, p=p, salt=salt, key=_derive(password, salt, n, r, p, KEY_BYTES))


def _derive(password: str, salt: bytes, n: int, r: int, p: int, length: int) -> bytes:
    # scrypt needs about 128 * r * (n + p + 2) bytes. The library's own limit is 32 MiB,
    # which the default cost passes, so the limit is set to what this cost needs.
    # "surrogatepass": JSON can carry half of a surrogate pair, which plain UTF-8 refuses.
    # Such a password is hashed like any other and matches nothing a person typed.
    return hashlib.scrypt(
        password.encode("utf-8", "surrogatepass"),
        salt=salt,
        n=n,
        r=r,
        p=p,
        dklen=length,
        maxmem=128 * r * (n + p + 2) + 2**20,
    )
