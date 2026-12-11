"""Errors that reach a person.

Every expected failure raises an :class:`ImageRollError`. It carries what failed
and why (``message``) and what to do next (``hint``). The CLI prints both and
exits non-zero, so nobody has to read a traceback to learn that a card was
missing or a tool was not installed.
"""

from __future__ import annotations


class ImageRollError(Exception):
    """An expected failure, written for the person who has to act on it."""

    def __init__(self, message: str, *, hint: str | None = None) -> None:
        super().__init__(message)
        self.message = message
        self.hint = hint

    def __str__(self) -> str:
        if self.hint:
            return f"{self.message}\n  {self.hint}"
        return self.message


class ConfigError(ImageRollError):
    """A setting is missing or unusable."""
