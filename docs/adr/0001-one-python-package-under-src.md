# One Python package under `src/`

**Status:** accepted (2026-12-12).

This is a point-in-time decision record. It is not kept in step with the code.

## 1. Context

The README proposed top-level folders named `ingest/`, `catalogue/`, `analysis/`, `render/` and `web/`. As Python, each would be its own top-level module with a generic name. They could not be installed as one distribution without clashing with other packages, and imports between them would depend on the working directory.

## 2. Decision

The code is one installable package, `image_roll`, in `src/image_roll/`. The README's folder names are its subpackages: `image_roll.catalogue`, `image_roll.ingest`, `image_roll.analysis`, `image_roll.promote`, `image_roll.upload`, `image_roll.web`. Tests live in `tests/` and mirror the package. `deploy/` and `brand/` stay at the top level because they hold no Python.

The `image-roll` command is the package's one entry point. Each subpackage registers its own commands.

## 3. Consequences

1. `uv sync` installs the package in editable mode, so tests and the CLI import it the same way a deployment does.
2. The `src/` layout stops tests from importing the working tree by accident.
3. The README's "Repository layout" section describes this layout.
4. A render package for RAW development and LUTs joins as `image_roll.render` when that phase starts.
