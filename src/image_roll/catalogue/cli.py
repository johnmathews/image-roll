"""``image-roll init``: create the dataset folders and the catalogue database."""

from __future__ import annotations

import argparse
from typing import TYPE_CHECKING

from image_roll.catalogue.store import Catalogue
from image_roll.config import ENV_PHOTOS_ROOT, Settings
from image_roll.errors import ConfigError

if TYPE_CHECKING:
    from image_roll.cli import Subparsers


def register(subparsers: Subparsers) -> None:
    parser = subparsers.add_parser(
        "init",
        help="Create the dataset folders and the catalogue database. Safe to run again.",
    )
    parser.set_defaults(handler=run_init)


def run_init(args: argparse.Namespace, settings: Settings) -> int:
    """Create whatever is missing and say what was created and what was already there."""
    missing = {folder for folder in settings.layout() if not folder.is_dir()}
    try:
        settings.ensure_layout()
    except OSError as error:
        raise ConfigError(
            f"Couldn't create the dataset folders under {settings.photos_root}: {error}.",
            hint=f"Check that {ENV_PHOTOS_ROOT} names a folder this user can write to and "
            "that no file sits where a pipeline folder belongs.",
        ) from error
    for folder in settings.layout():
        print(f"{'created' if folder in missing else 'exists':9}{folder}")

    path = settings.catalogue_db
    existed = path.exists()
    with Catalogue.open(path) as catalogue:
        version = catalogue.schema_version
        applied = catalogue.migrations_applied
    if not existed:
        print(f"{'created':9}{path} (catalogue, schema version {version})")
    elif applied:
        print(f"{'upgraded':9}{path} (catalogue, schema version {applied[0] - 1} to {version})")
    else:
        print(f"{'exists':9}{path} (catalogue, schema version {version})")
    return 0
