"""The reviewer's preferences: ``GET`` and ``PUT /api/preferences`` (``docs/api.md`` §4.18).

A choice the reviewer makes in the app's Settings, such as the depth overlay's colours,
belongs to the reviewer's account, so the catalogue holds it and every browser reads the
same value (ADR-0030). The names, the values each takes and the defaults are in
:mod:`image_roll.catalogue.preferences`: this module only carries them.

Both routes sit behind the login like any other under ``/api``, open the app's own
catalogue (which refuses with ``dataset_not_ready`` and never creates one) and answer every
known preference, defaults filled in.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Annotated, Any

from fastapi import Body, Depends, FastAPI

from image_roll.catalogue.preferences import checked
from image_roll.catalogue.store import Catalogue
from image_roll.web.guard import require_json

type Json = dict[str, Any]

PREFERENCES_PATH = "/api/preferences"
#: Who a change made in the app is logged as, in the catalogue.
WEB_ACTOR = "web"


def install_preferences(app: FastAPI, *, open_catalogue: Callable[[], Catalogue]) -> None:
    """Add the two preference routes. ``open_catalogue`` is the app's own."""

    @app.get(PREFERENCES_PATH)
    def get_preferences() -> Json:
        with open_catalogue() as catalogue:
            return catalogue.preferences()

    @app.put(PREFERENCES_PATH, dependencies=[Depends(require_json)])
    def put_preferences(body: Annotated[dict[str, Any], Body()]) -> Json:
        # Checked before the catalogue is opened: a refused change needs no dataset.
        changes = checked(body)
        with open_catalogue() as catalogue:
            return catalogue.set_preferences(changes, actor=WEB_ACTOR)
