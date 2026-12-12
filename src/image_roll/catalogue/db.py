"""Opening the catalogue database and bringing its schema up to date.

The catalogue is one SQLite file (ADR-0002). This module owns two things:

* **The connection.** Rollback journal (``journal_mode=DELETE``), foreign keys
  on, never WAL: WAL does not work on a network filesystem, and the dataset may
  be one. Transactions are explicit (``autocommit=True`` means the ``sqlite3``
  module never opens one behind the caller's back).
* **The schema.** Numbered ``.sql`` files in ``migrations/``, found by listing
  the folder, each applied in its own transaction together with its
  ``PRAGMA user_version`` bump. Foreign keys are off while a migration runs and
  every reference is checked before its commit, so a migration can make a table
  again. A database newer than the newest file refuses to open, so an old build
  cannot damage a newer schema.

Queries on the tables belong to :class:`image_roll.catalogue.store.Catalogue`,
which is the only caller of this module.
"""

from __future__ import annotations

import re
import sqlite3
from collections.abc import Sequence
from contextlib import suppress
from dataclasses import dataclass
from importlib import resources
from importlib.resources.abc import Traversable
from pathlib import Path

from image_roll.config import ENV_CATALOGUE_DB
from image_roll.errors import ImageRollError

#: Seconds a connection waits for another process's lock before giving up.
DEFAULT_TIMEOUT = 5.0

_MIGRATION_FILE = re.compile(r"(\d{4})_[a-z0-9_]+\.sql")


class CatalogueError(ImageRollError):
    """Something the catalogue refused or could not do."""


class CatalogueOpenError(CatalogueError):
    """The database file cannot be opened or is not a usable catalogue."""


class CatalogueTooNewError(CatalogueError):
    """The database was written by a newer image-roll than this one."""


class CatalogueBusyError(CatalogueError):
    """Another process held the database lock for longer than the timeout."""


class CatalogueFullError(CatalogueError):
    """The disk that holds the database has no room for the write."""


class CatalogueReadOnlyError(CatalogueError):
    """The database file, its folder or its filesystem refuses writes."""


class MigrationError(CatalogueError):
    """A migration failed, or the migration files are not a clean numbered series."""


@dataclass(frozen=True, slots=True)
class Migration:
    """One numbered schema change."""

    version: int
    #: The file name without ``.sql``, for example ``0001_initial``.
    name: str
    sql: str


def discover_migrations(folder: Traversable | None = None) -> tuple[Migration, ...]:
    """Read every ``NNNN_name.sql`` file in ``folder``, in order.

    The default folder is the package's own ``migrations/``. A later unit adds a
    migration by adding a file: nothing here names one.
    """
    root = (
        resources.files("image_roll.catalogue").joinpath("migrations") if folder is None else folder
    )
    found: list[Migration] = []
    misnamed: list[str] = []
    for entry in root.iterdir():
        if not entry.name.endswith(".sql"):
            continue
        match = _MIGRATION_FILE.fullmatch(entry.name)
        if match is None:
            misnamed.append(entry.name)
            continue
        name = entry.name.removesuffix(".sql")
        found.append(Migration(int(match[1]), name, entry.read_text(encoding="utf-8")))
    if misnamed:
        raise MigrationError(
            f"The catalogue migrations in {root} include files that are not named "
            f"NNNN_short_name.sql: {', '.join(sorted(misnamed))}.",
            hint="Rename each one to four digits, an underscore and a lower-case name, "
            "for example 0002_analysis.sql.",
        )
    found.sort(key=lambda migration: (migration.version, migration.name))
    numbers = [migration.version for migration in found]
    if not found or numbers != list(range(1, len(found) + 1)):
        listed = ", ".join(f"{number:04d}" for number in numbers) or "none"
        raise MigrationError(
            f"The catalogue migrations in {root} must be numbered 0001, 0002, 0003 and so on "
            f"with no gap and no repeat. Found: {listed}.",
            hint="Give a new migration the next free number. Never renumber one that has "
            "already been applied to a catalogue.",
        )
    return tuple(found)


def is_busy(error: sqlite3.Error) -> bool:
    """True when SQLite gave up waiting for a lock another connection holds."""
    code = getattr(error, "sqlite_errorcode", None)
    return code is not None and code & 0xFF in (sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED)


def storage_error(path: Path, error: sqlite3.Error) -> CatalogueError | None:
    """The error a person can act on when SQLite had no room or no permission to write.

    ``None`` for every other failure. The caller raises the result ``from`` the
    SQLite error, which keeps the original as ``__cause__``.
    """
    code = getattr(error, "sqlite_errorcode", None)
    if code is None:
        return None
    if code & 0xFF == sqlite3.SQLITE_FULL:
        return CatalogueFullError(
            f"Couldn't write to the catalogue at {path}: the disk that holds it is full "
            f"({error}). The change was rolled back and the catalogue is as it was.",
            hint=f"Free space on the disk that holds {path.parent}, then run this again. "
            f"{ENV_CATALOGUE_DB} sets the catalogue's path.",
        )
    if code & 0xFF == sqlite3.SQLITE_READONLY:
        return CatalogueReadOnlyError(
            f"Couldn't write to the catalogue at {path}: the database is read-only for this "
            f"user ({error}). Nothing was changed.",
            hint=f"Check that this user may write to the file and to its folder {path.parent} "
            "(SQLite keeps a journal file beside the database), and that the filesystem is "
            "not mounted read-only. Then run this again.",
        )
    return None


def busy_error(path: Path) -> CatalogueBusyError:
    return CatalogueBusyError(
        f"Couldn't use the catalogue at {path}: another process kept it locked for longer "
        "than image-roll waits.",
        hint="Wait for the other image-roll command (an ingest, promote or upload) to finish, "
        f"then run this again. If the catalogue is on a network share, set {ENV_CATALOGUE_DB} "
        "to a path on local disk.",
    )


def connect(path: Path, *, timeout: float = DEFAULT_TIMEOUT) -> sqlite3.Connection:
    """Open ``path`` with the catalogue's connection settings, creating it if needed.

    The connection belongs to the calling thread (``sqlite3`` enforces it).
    """
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        connection = sqlite3.connect(path, timeout=timeout, autocommit=True)
    except (OSError, sqlite3.Error) as error:
        raise _open_error(path, error) from error
    try:
        # The switch fails with "database is locked" when another connection holds the
        # database in WAL mode. The read-back below is what decides, so that case is
        # reported as what it is.
        with suppress(sqlite3.OperationalError):
            connection.execute("PRAGMA journal_mode=DELETE")
        mode = str(connection.execute("PRAGMA journal_mode").fetchone()[0]).lower()
        connection.execute("PRAGMA foreign_keys=ON")
        schema_version(connection)  # the first real read: fails here if this is no database
    except sqlite3.Error as error:
        connection.close()
        raise (busy_error(path) if is_busy(error) else _open_error(path, error)) from error
    if mode != "delete":
        connection.close()
        raise CatalogueOpenError(
            f"Couldn't open the catalogue at {path}: it is in SQLite's {mode.upper()} journal "
            "mode and another process has it open, so it could not be switched to the "
            "rollback journal image-roll uses.",
            hint="Close the other program that has the file open (a database browser, for "
            "example), then run this again.",
        )
    return connection


def _open_error(path: Path, error: Exception) -> CatalogueOpenError:
    return CatalogueOpenError(
        f"Couldn't open the catalogue at {path}: {error}.",
        hint="Check that the path is a catalogue database in a folder this user can write to. "
        f"{ENV_CATALOGUE_DB} sets the path. An empty or missing file is created on first use.",
    )


def schema_version(connection: sqlite3.Connection) -> int:
    """The number of the last migration applied to this database."""
    return int(connection.execute("PRAGMA user_version").fetchone()[0])


def apply_migration(connection: sqlite3.Connection, migration: Migration, path: Path) -> bool:
    """Apply one migration and its version bump in a single transaction.

    Returns ``False``, changing nothing, when the database is already at or past
    this migration: another process may have applied it while this one waited
    for the lock.

    Foreign keys are off while the migration runs. SQLite drops a constraint only
    by making the table again, and it refuses to drop a table that other rows
    point at. Before the commit, ``PRAGMA foreign_key_check`` must find every
    reference intact, or the migration is rolled back.
    """
    # The pragma does nothing inside a transaction, so it brackets this one.
    connection.execute("PRAGMA foreign_keys=OFF")
    try:
        return _apply(connection, migration, path)
    finally:
        connection.execute("PRAGMA foreign_keys=ON")


def _apply(connection: sqlite3.Connection, migration: Migration, path: Path) -> bool:
    try:
        connection.execute("BEGIN IMMEDIATE")
        if schema_version(connection) >= migration.version:
            connection.execute("ROLLBACK")
            return False
        connection.executescript(migration.sql)
        if not connection.in_transaction:
            raise MigrationError(
                f"Catalogue migration {migration.name} ended its own transaction (it holds a "
                f"COMMIT or ROLLBACK), so the catalogue at {path} may be half migrated.",
                hint="Remove the transaction statements from the migration file. Restore the "
                "catalogue from a backup before opening it again.",
            )
        broken = connection.execute("PRAGMA foreign_key_check").fetchall()
        if broken:
            connection.execute("ROLLBACK")
            table, row, parent = broken[0][:3]
            raise MigrationError(
                f"Catalogue migration {migration.name} failed on {path} and was rolled back: "
                f"it left {len(broken)} row(s) that point at a row that is gone (the first is "
                f"row {row} of {table}, which points into {parent}). The catalogue is still "
                f"at schema version {schema_version(connection)}.",
                hint="This is a fault in the migration file. The catalogue is unchanged and "
                "the previous image-roll version still opens it.",
            )
        connection.execute(f"PRAGMA user_version = {migration.version:d}")
        connection.execute("COMMIT")
    except sqlite3.Error as error:
        if connection.in_transaction:
            connection.execute("ROLLBACK")
        if is_busy(error):
            raise busy_error(path) from error
        refused = storage_error(path, error)
        if refused is not None:
            raise refused from error
        raise MigrationError(
            f"Catalogue migration {migration.name} failed on {path} and was rolled back: "
            f"{error}. The catalogue is still at schema version {schema_version(connection)}.",
            hint="This is a fault in the migration file. The catalogue is unchanged and "
            "the previous image-roll version still opens it.",
        ) from error
    return True


def migrate(
    connection: sqlite3.Connection, path: Path, migrations: Sequence[Migration] | None = None
) -> tuple[int, ...]:
    """Apply every migration the database has not had. Returns the versions applied."""
    known = discover_migrations() if migrations is None else migrations
    newest = known[-1].version
    current = schema_version(connection)
    if current > newest:
        raise CatalogueTooNewError(
            f"Couldn't open the catalogue at {path}: it is at schema version {current}, and "
            f"this image-roll only knows up to version {newest}, so it could misread or "
            "damage it.",
            hint="Upgrade image-roll to the release that last wrote this catalogue, or set "
            f"{ENV_CATALOGUE_DB} to a different file.",
        )
    return tuple(
        migration.version
        for migration in known
        if migration.version > current and apply_migration(connection, migration, path)
    )


def open_database(
    path: Path,
    *,
    timeout: float = DEFAULT_TIMEOUT,
    migrations: Sequence[Migration] | None = None,
) -> tuple[sqlite3.Connection, tuple[int, ...]]:
    """Connect to ``path`` and migrate it. Returns the connection and the versions applied."""
    connection = connect(path, timeout=timeout)
    try:
        applied = migrate(connection, path, migrations)
    except BaseException:
        connection.close()
        raise
    return connection, applied
