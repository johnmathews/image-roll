"""The ``image-roll`` command.

Each part of the pipeline registers its own commands from its own ``cli.py``:

    def register(subparsers: Subparsers) -> None:
        parser = subparsers.add_parser("ingest", help="...")
        parser.set_defaults(handler=run_ingest)

    def run_ingest(args: argparse.Namespace, settings: Settings) -> int: ...

A handler returns the process exit code. It raises :class:`ImageRollError` for
any failure a person can act on; ``main`` prints it and exits 1.

A command that needs no dataset, such as ``hash-password``, sets ``plain_handler``
in place of ``handler``. It takes the arguments alone, and no setting is read.
"""

from __future__ import annotations

import argparse
import importlib
import sys
from collections.abc import Callable, Sequence

from image_roll import __version__
from image_roll.config import Settings
from image_roll.errors import ImageRollError

type Subparsers = argparse._SubParsersAction[argparse.ArgumentParser]
type Handler = Callable[[argparse.Namespace, Settings], int]
type PlainHandler = Callable[[argparse.Namespace], int]

#: Modules that expose ``register(subparsers)``. The lead adds one when a unit lands.
COMMAND_MODULES: tuple[str, ...] = (
    "image_roll.catalogue.cli",
    "image_roll.ingest.cli",
    "image_roll.analysis.cli",
    "image_roll.promote.cli",
    "image_roll.upload.cli",
    "image_roll.retention.cli",
    "image_roll.web.cli",
    "image_roll.demo.cli",
    "image_roll.lut.cli",
    "image_roll.render.cli",
    "image_roll.presets.cli",
    "image_roll.finished.cli",
)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="image-roll",
        description="Ingest camera cards into rolls, cull them, and upload to Immich.",
    )
    parser.add_argument("--version", action="version", version=f"image-roll {__version__}")
    subparsers = parser.add_subparsers(dest="command", metavar="<command>")
    _register_paths(subparsers)
    for module_name in COMMAND_MODULES:
        importlib.import_module(module_name).register(subparsers)
    return parser


def _register_paths(subparsers: Subparsers) -> None:
    parser = subparsers.add_parser(
        "paths", help="Show the dataset folders image-roll uses and whether each exists."
    )
    parser.set_defaults(handler=_run_paths)


def _run_paths(args: argparse.Namespace, settings: Settings) -> int:
    for folder in settings.layout():
        state = "ok" if folder.is_dir() else "missing"
        print(f"{state:8}{folder}")
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    handler: Handler | None = getattr(args, "handler", None)
    plain: PlainHandler | None = getattr(args, "plain_handler", None)
    if handler is None and plain is None:
        parser.print_help(sys.stderr)
        return 2
    try:
        if handler is None:
            assert plain is not None
            return plain(args)
        return handler(args, Settings.from_env())
    except ImageRollError as error:
        print(f"error: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
