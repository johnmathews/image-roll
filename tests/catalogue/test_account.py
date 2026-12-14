"""The login's password in the catalogue, once it is changed (ADR-0016).

``Catalogue.stored_password``, ``store_password`` and ``forget_password`` keep at most
one row in ``account`` and log each change in the same transaction
(``docs/catalogue.md`` §13). The store keeps the hash as text and never reads it.
"""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Iterator
from contextlib import closing
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from image_roll.catalogue.models import StoredPassword
from image_roll.catalogue.store import (
    PASSWORD_CHANGED,
    PASSWORD_FORGOTTEN,
    STATE_CHANGE_ACTIONS,
    Catalogue,
)
from image_roll.config import Settings
from image_roll.web.passwords import hash_password

USER = "reviewer"
#: A real hash at the lowest cost, so that the text is the shape the login stores.
HASH = hash_password("a pass phrase of plain words", n=16, r=1, p=1).encode()
OTHER_HASH = hash_password("another pass phrase entirely", n=16, r=1, p=1).encode()


@pytest.fixture
def db_path(settings: Settings) -> Path:
    return settings.catalogue_db


@pytest.fixture
def catalogue(db_path: Path) -> Iterator[Catalogue]:
    with Catalogue.open(db_path) as opened:
        yield opened


def account_rows(db_path: Path) -> list[tuple[object, ...]]:
    with closing(sqlite3.connect(db_path, autocommit=True)) as connection:
        return connection.execute("SELECT * FROM account ORDER BY id").fetchall()


def everything_in(db_path: Path) -> str:
    """Every value of every table but ``account``, as text: where a hash must never be."""
    with closing(sqlite3.connect(db_path, autocommit=True)) as connection:
        names = [
            row[0]
            for row in connection.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table' AND name <> 'account'"
            )
        ]
        return json.dumps(
            {name: connection.execute(f"SELECT * FROM {name}").fetchall() for name in names},
            default=str,
        )


# --- reading and storing ----------------------------------------------------------------------


def test_a_new_catalogue_holds_no_password(catalogue: Catalogue, db_path: Path) -> None:
    assert catalogue.stored_password() is None
    assert account_rows(db_path) == []


def test_storing_a_password_writes_one_row_and_one_event(
    catalogue: Catalogue, db_path: Path
) -> None:
    before = datetime.now(UTC)

    stored = catalogue.store_password(USER, HASH, actor="web")

    after = datetime.now(UTC)
    assert isinstance(stored, StoredPassword)
    assert (stored.user, stored.password_hash, stored.changed_by) == (USER, HASH, "web")
    assert stored.changed_at.tzinfo is not None
    assert before <= stored.changed_at <= after
    assert catalogue.stored_password() == stored
    (row,) = account_rows(db_path)
    assert row[:3] == (1, USER, HASH)
    (event,) = catalogue.events()
    assert (event.action, event.actor) == (PASSWORD_CHANGED, "web")
    assert (event.roll_id, event.shot_id, event.file_id) == (None, None, None)
    assert event.at == stored.changed_at
    assert dict(event.detail) == {"user": USER}


def test_storing_again_replaces_the_row_and_logs_again(catalogue: Catalogue, db_path: Path) -> None:
    first = catalogue.store_password(USER, HASH, actor="web")

    second = catalogue.store_password(USER, OTHER_HASH, actor="reset-password")

    assert len(account_rows(db_path)) == 1
    assert catalogue.stored_password() == second
    assert second.password_hash == OTHER_HASH
    assert second.changed_by == "reset-password"
    assert second.changed_at >= first.changed_at
    assert [event.action for event in catalogue.events()] == [PASSWORD_CHANGED] * 2


def test_a_password_stored_for_another_user_replaces_the_first(catalogue: Catalogue) -> None:
    """The app has one user: the row says whose password it is, and there is one row."""
    catalogue.store_password(USER, HASH, actor="web")

    catalogue.store_password("someone-else", OTHER_HASH, actor="reset-password")

    stored = catalogue.stored_password()
    assert stored is not None
    assert stored.user == "someone-else"


def test_the_stored_password_is_read_back_by_a_second_connection(
    catalogue: Catalogue, db_path: Path
) -> None:
    stored = catalogue.store_password(USER, HASH, actor="web")

    with Catalogue.open(db_path) as other:
        assert other.stored_password() == stored


def test_no_event_and_no_other_table_holds_the_hash(catalogue: Catalogue, db_path: Path) -> None:
    catalogue.store_password(USER, HASH, actor="web")
    catalogue.store_password(USER, OTHER_HASH, actor="web")
    catalogue.forget_password(actor="reset-password")

    seen = everything_in(db_path)
    for text in (HASH, OTHER_HASH, HASH.split(":")[-1], OTHER_HASH.split(":")[-2]):
        assert text not in seen


def test_a_stored_password_shows_no_hash_in_its_repr(catalogue: Catalogue) -> None:
    stored = catalogue.store_password(USER, HASH, actor="web")

    assert HASH not in repr(stored)
    assert HASH.split(":")[-1] not in repr(stored)
    assert USER in repr(stored)


@pytest.mark.parametrize(
    ("user", "password_hash", "actor"),
    [
        ("", HASH, "web"),
        ("   ", HASH, "web"),
        (USER, "", "web"),
        (USER, "argon2:not-a-hash-this-login-reads", "web"),
        (USER, "plain text password", "web"),
        (USER, HASH, ""),
        (USER, HASH, "  "),
    ],
)
def test_a_store_the_login_could_not_use_is_a_fault_and_writes_nothing(
    catalogue: Catalogue, db_path: Path, user: str, password_hash: str, actor: str
) -> None:
    with pytest.raises(ValueError):
        catalogue.store_password(user, password_hash, actor=actor)

    assert account_rows(db_path) == []
    assert catalogue.events() == []


# --- forgetting -------------------------------------------------------------------------------


def test_forgetting_removes_the_row_and_logs_it(catalogue: Catalogue, db_path: Path) -> None:
    stored = catalogue.store_password(USER, HASH, actor="web")

    removed = catalogue.forget_password(actor="reset-password")

    assert removed == stored
    assert catalogue.stored_password() is None
    assert account_rows(db_path) == []
    forgotten = catalogue.events()[-1]
    assert (forgotten.action, forgotten.actor) == (PASSWORD_FORGOTTEN, "reset-password")
    assert dict(forgotten.detail) == {"user": USER}


def test_forgetting_with_nothing_stored_writes_nothing(catalogue: Catalogue) -> None:
    assert catalogue.forget_password(actor="reset-password") is None
    assert catalogue.events() == []


def test_forgetting_needs_an_actor(catalogue: Catalogue) -> None:
    catalogue.store_password(USER, HASH, actor="web")

    with pytest.raises(ValueError):
        catalogue.forget_password(actor=" ")

    assert catalogue.stored_password() is not None


# --- the event names --------------------------------------------------------------------------


@pytest.mark.parametrize("action", [PASSWORD_CHANGED, PASSWORD_FORGOTTEN])
def test_only_the_store_writes_the_password_events(catalogue: Catalogue, action: str) -> None:
    """An event with one of these names always stands for a change that happened."""
    assert action in STATE_CHANGE_ACTIONS

    with pytest.raises(ValueError, match="reserved"):
        catalogue.record_event(action, actor="someone")


def test_a_password_change_moves_the_logs_newest_time_on(catalogue: Catalogue) -> None:
    """The sweep's clock check reads the newest event. A change is one, at the time it happened."""
    assert catalogue.newest_recorded_time() is None

    stored = catalogue.store_password(USER, HASH, actor="web")

    newest = catalogue.newest_recorded_time()
    assert newest == stored.changed_at
    assert newest is not None
    assert datetime.now(UTC) - newest < timedelta(minutes=1)


# --- what the schema refuses (pins) -----------------------------------------------------------


def raw(db_path: Path) -> closing[sqlite3.Connection]:
    return closing(sqlite3.connect(db_path, autocommit=True))


def test_pin_the_schema_holds_one_row_at_most(catalogue: Catalogue, db_path: Path) -> None:
    catalogue.store_password(USER, HASH, actor="web")

    with raw(db_path) as connection, pytest.raises(sqlite3.IntegrityError):
        connection.execute(
            "INSERT INTO account (id, username, password_hash, changed_at, changed_by) "
            "VALUES (2, 'b', ?, '2026-12-14T00:00:00.000000+00:00', 'web')",
            (HASH,),
        )


@pytest.mark.parametrize(
    ("username", "password_hash", "changed_by"),
    [("", HASH, "web"), ("  ", HASH, "web"), (USER, "secret", "web"), (USER, HASH, " ")],
)
def test_pin_the_schema_refuses_a_row_the_login_could_not_use(
    catalogue: Catalogue, db_path: Path, username: str, password_hash: str, changed_by: str
) -> None:
    with raw(db_path) as connection, pytest.raises(sqlite3.IntegrityError):
        connection.execute(
            "INSERT INTO account (id, username, password_hash, changed_at, changed_by) "
            "VALUES (1, ?, ?, '2026-12-14T00:00:00.000000+00:00', ?)",
            (username, password_hash, changed_by),
        )
