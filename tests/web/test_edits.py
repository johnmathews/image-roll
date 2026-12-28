"""The edit of a photo through the API: ``PUT /api/shots/{id}/edit``, the edit in a shot, the mark
on the sheet and the undo (ADR-0043, ADR-0046, ``docs/api.md`` §4.20)."""

from __future__ import annotations

import hashlib
import json
import shutil
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from typing import Any

import pytest
from fastapi.testclient import TestClient

from image_roll.catalogue.edit import checked
from image_roll.catalogue.models import (
    Decision,
    FileKind,
    RollState,
    ScannedFile,
    ShotDraft,
    ShotShape,
)
from image_roll.catalogue.store import EDIT_CHANGED, Catalogue
from image_roll.config import Settings
from image_roll.lut.matching import record_path
from image_roll.presets.files import lut_path, luts_folder
from image_roll.render.recipe import RECIPE
from image_roll.web import review
from tests.web.support import Json, all_shots, decisions, error_of, events, roll_of, shots_of

NOTHING: Json = {
    **{"preset": None, "exposure": 0, "contrast": 0, "shadows": 0, "highlights": 0},
    **{"darkest": None, "lightest": None, "points": [], "black_point": None, "white_point": None},
    **{"turn": 0, "straighten": 0, "vertical": 0, "horizontal": 0, "crop": None},
    **{"ratio": "original", "ratio_turned": False, "beyond_camera": False},
}
CROP: Json = {"left": 0.1, "top": 0.05, "width": 0.8, "height": 0.9}
SHAPE: Json = {**NOTHING, "straighten": -12, "crop": CROP}
TONES: Json = {**NOTHING, "exposure": 3, "points": [[72, 74], [180, 190]], "crop": CROP}
WARM: Json = {**NOTHING, "preset": "Warm"}
#: A crop of the whole photo, as the app saved it before #115.
WHOLE: Json = {
    **NOTHING,
    "crop": {"left": 0.0, "top": 0.0, "width": 1.0, "height": 1.0},
    "ratio": "free",
}


def shot_with(settings: Settings, shape: ShotShape, *formats: str) -> int:
    """The first shot of this shape, whose files have these formats."""
    with Catalogue.open(settings.catalogue_db) as catalogue:
        return next(
            shot.id
            for shot in catalogue.list_shots(roll_of(settings).id)
            if shot.shape is shape
            and (
                not formats
                or [f.format for f in catalogue.list_files(shot_id=shot.id)] == list(formats)
            )
        )


@pytest.fixture
def both(dataset: Settings) -> int:
    """A shot with a RAW and a JPG."""
    return shot_with(dataset, ShotShape.RAW_RENDERED, "jpeg", "dng")


def fitted(
    settings: Settings, name: str | None, model: str = "Demo Camera", **changes: Any
) -> None:
    """A LUT with its record, as the preset check leaves them. Nothing here reads its table."""
    key = f"{len(list(luts_folder(settings).glob('*'))):064x}"
    record = {
        "format": 3,
        "cube_sha256": hashlib.sha256(b"a LUT").hexdigest(),
        "preset": name,
        "camera": {"make": "Demo", "model": model},
        "recipe": RECIPE.identity,
        "own_change": None,
        **changes,
    }
    cube = lut_path(settings, key)
    cube.parent.mkdir(parents=True)
    cube.write_bytes(b"a LUT")
    record_path(cube).write_text(json.dumps(record), encoding="utf-8")


def shot_json(client: TestClient, shot_id: int) -> Json:
    response = client.get(f"/api/shots/{shot_id}")
    assert response.status_code == 200, response.text
    shot: Json = response.json()["shot"]
    return shot


def edit_in(client: TestClient, shot_id: int) -> Json:
    edit: Json = shot_json(client, shot_id)["edit"]
    return edit


def put(client: TestClient, shot_id: int, version: str | None, document: Json | None) -> Any:
    body = {"version": version, "document": document}
    return client.put(f"/api/shots/{shot_id}/edit", json=body)


def saved(client: TestClient, shot_id: int, document: Json | None) -> Json:
    """Save on top of what is stored. Returns the answer."""
    response = put(client, shot_id, edit_in(client, shot_id)["version"], document)
    assert response.status_code == 200, response.text
    body: Json = response.json()
    return body


def undo(client: TestClient, settings: Settings) -> Any:
    return client.post(f"/api/rolls/{roll_of(settings).name}/undo", json={})


def sheet(client: TestClient, settings: Settings) -> Json:
    body: Json = client.get(f"/api/rolls/{roll_of(settings).name}").json()
    return body


def marked(client: TestClient, settings: Settings) -> set[int]:
    """The shots that the sheet marks as edited."""
    return {shot["id"] for shot in all_shots(sheet(client, settings)) if shot["edited"]}


def file_named(client: TestClient, shot_id: int, reads: int) -> str:
    (kind,) = [f["kind"] for f in shot_json(client, shot_id)["files"] if f["id"] == reads]
    return str(kind)


# --- reading, saving, removing ----------------------------------------------------------------


def test_a_photo_starts_with_an_edit_that_changes_nothing(
    client: TestClient, dataset: Settings, both: int
) -> None:
    edit = edit_in(client, both)
    assert file_named(client, both, edit.pop("reads")) == "rendered"
    assert edit == {
        "version": None,
        "document": NOTHING,
        "frame": None,
        "presets": [],
        "presets_off": "no_preset_fits",
        "preset_missing": False,
    }
    assert shot_json(client, both)["edited"] is False
    assert marked(client, dataset) == set()


def test_a_save_is_there_on_the_next_read_and_marks_the_shot(
    client: TestClient, dataset: Settings, both: int
) -> None:
    before = sheet(client, dataset)["roll"]
    body = saved(client, both, SHAPE)

    assert set(body) == {
        "roll",
        "shot_id",
        "action",
        "edit",
        "edited_pictures",
        "undoable",
        "redoable",
    }
    assert (body["roll"], body["shot_id"]) == (roll_of(dataset).name, both)
    assert body["edit"]["document"] == SHAPE
    assert body["edit"]["version"] is not None
    assert body["edit"] == edit_in(client, both)
    assert body["undoable"] == before["undoable"] + 1
    assert shot_json(client, both)["edited"] is True
    assert marked(client, dataset) == {both}
    # Saving does not keep the shot.
    assert set(decisions(dataset).values()) == {Decision.UNDECIDED}
    assert sheet(client, dataset)["roll"]["counts"] == before["counts"]
    (event,) = events(dataset, EDIT_CHANGED)
    assert (event.actor, event.shot_id, event.old) == ("web", both, None)
    (action,) = events(dataset, review.EDIT_ACTION)
    assert action.detail["id"] == body["action"]


@pytest.mark.parametrize("nothing", [None, NOTHING])
def test_removing_an_edit_leaves_a_photo_without_one(
    client: TestClient, dataset: Settings, both: int, nothing: Json | None
) -> None:
    saved(client, both, TONES)
    body = saved(client, both, nothing)
    assert body["action"] is not None
    assert body["edit"]["version"] is None
    assert body["edit"]["document"] == NOTHING
    assert marked(client, dataset) == set()
    # A second removal has nothing to do, and nothing to undo.
    again = saved(client, both, nothing)
    assert (again["action"], again["undoable"]) == (None, body["undoable"])


@pytest.mark.parametrize(
    "document",
    [
        {**NOTHING, "exposure": 51},
        {**NOTHING, "exposure": 2.5},
        {**NOTHING, "crop": {**CROP, "width": 0.95}},
        {**NOTHING, "points": [[50, 50], [40, 60]]},
        {**NOTHING, "blur": 1},
        {name: value for name, value in NOTHING.items() if name != "ratio"},
        {},
    ],
)
def test_a_document_that_is_no_edit_changes_nothing(
    client: TestClient, dataset: Settings, both: int, document: Json
) -> None:
    kept = saved(client, both, TONES)["edit"]
    before = events(dataset)
    error = error_of(put(client, both, kept["version"], document), 422, "edit_invalid")
    assert "Nothing was changed" in error["message"]
    assert edit_in(client, both) == kept
    assert events(dataset) == before


@pytest.mark.parametrize(
    "body",
    [
        {},
        {"document": NOTHING},
        {"version": None},
        {"version": 1, "document": NOTHING},
        {"version": None, "document": []},
        {"version": None, "document": NOTHING, "force": True},
    ],
)
def test_a_body_of_another_shape_is_refused(client: TestClient, both: int, body: Json) -> None:
    error_of(client.put(f"/api/shots/{both}/edit", json=body), 422, "invalid_request")


def test_an_unknown_shot_has_no_edit(client: TestClient) -> None:
    error_of(put(client, 99999, None, SHAPE), 404, "unknown_shot")


# --- two tabs ---------------------------------------------------------------------------------


def test_a_second_tab_cannot_overwrite_what_it_did_not_see(
    client: TestClient, dataset: Settings, both: int
) -> None:
    opened = edit_in(client, both)["version"]
    first = put(client, both, opened, TONES).json()["edit"]
    before = events(dataset)

    for document in (SHAPE, None):
        error = error_of(put(client, both, opened, document), 409, "edit_conflict")
        assert "another tab" in error["message"]
    # The first tab sends its save again, because the answer was lost.
    again = put(client, both, opened, TONES)

    assert again.status_code == 200
    assert again.json()["action"] is None
    assert edit_in(client, both) == first
    assert events(dataset) == before
    assert put(client, both, first["version"], SHAPE).status_code == 200


# --- a quarter turn ---------------------------------------------------------------------------


def turn(client: TestClient, shot_id: int) -> Any:
    return client.post(f"/api/shots/{shot_id}/edit/turn", json={})


def test_a_turn_is_a_saved_edit_and_four_are_none(
    client: TestClient, dataset: Settings, both: int
) -> None:
    before = sheet(client, dataset)["roll"]["undoable"]
    for quarters in (1, 2, 3):
        body = turn(client, both).json()
        assert set(body) == {
            "roll",
            "shot_id",
            "action",
            "edit",
            "edited_pictures",
            "undoable",
            "redoable",
        }
        assert body["edit"] == edit_in(client, both)
        assert body["edit"]["document"] == {**NOTHING, "turn": quarters}
        # A turn alone needs no RAW, so its picture can be made at once.
        assert file_named(client, both, body["edit"]["reads"]) == "rendered"
        assert body["edited_pictures"]["problem"] is None
        assert body["undoable"] == before + quarters
        assert marked(client, dataset) == {both}
    assert len(events(dataset, review.EDIT_ACTION)) == 3
    # It keeps no shot.
    assert set(decisions(dataset).values()) == {Decision.UNDECIDED}

    last = turn(client, both).json()
    assert last["action"] is not None
    assert (last["edit"]["version"], last["edited_pictures"]) == (None, None)
    assert marked(client, dataset) == set()

    undone = undo(client, dataset).json()
    assert undone["edit"]["edited_pictures"] is not None
    assert edit_in(client, both)["document"] == {**NOTHING, "turn": 3}


def test_a_turn_goes_on_top_of_the_edit_that_is_stored(client: TestClient, both: int) -> None:
    edit = {**TONES, "vertical": 7, "horizontal": -20, "ratio": "3:2", "ratio_turned": True}
    kept = saved(client, both, edit)["edit"]

    body = turn(client, both).json()
    assert body["edit"]["document"] == {
        **edit,
        "turn": 1,
        "vertical": 20,
        "horizontal": 7,
        "crop": {"left": 0.05, "top": 0.1, "width": 0.9, "height": 0.8},
    }
    for _ in range(3):
        body = turn(client, both).json()
    # The same document, and so the same version.
    assert body["edit"] == kept


def test_quick_turns_are_all_made(client: TestClient, dataset: Settings, both: int) -> None:
    with ThreadPoolExecutor(6) as together:
        answers = list(together.map(lambda _: turn(client, both), range(6)))

    assert [answer.status_code for answer in answers] == [200] * 6
    assert edit_in(client, both)["document"]["turn"] == 2
    assert len({answer.json()["action"] for answer in answers}) == 6
    assert len(events(dataset, review.EDIT_ACTION)) == 6


def test_a_turn_leaves_nothing_behind_that_changes_nothing(
    client: TestClient, dataset: Settings
) -> None:
    """Neither "Free" with no crop nor a crop of the whole of the only file is an edit."""
    alone = shot_with(dataset, ShotShape.RENDERED)
    for document in ({**NOTHING, "ratio": "free"}, WHOLE):
        saved(client, alone, {**document, "turn": 3})
        body = turn(client, alone).json()
        assert body["action"] is not None
        assert body["edit"]["version"] is None


def test_a_turn_is_refused_where_a_save_is(client: TestClient, dataset: Settings) -> None:
    both = shot_with(dataset, ShotShape.RAW_RENDERED, "jpeg", "dng")
    video = shot_with(dataset, ShotShape.VIDEO)
    error_of(turn(client, 99999), 404, "unknown_shot")
    error_of(turn(client, video), 422, "no_edit_possible")
    refused = client.post(f"/api/shots/{both}/edit/turn", json={"quarters": 2})
    error_of(refused, 422, "invalid_request")
    approve = {"keep_nothing": True}
    assert client.post(f"/api/rolls/{roll_of(dataset).name}/approve", json=approve).is_success
    error_of(turn(client, both), 409, "roll_not_reviewable")
    assert edit_in(client, both)["version"] is None


# --- undo -------------------------------------------------------------------------------------


def test_undo_puts_back_the_edit_as_it_was(
    client: TestClient, dataset: Settings, both: int
) -> None:
    """After a save, a second save and a removal, Z goes back one step at a time."""
    states = [edit_in(client, both)]
    actions = []
    for document in (TONES, SHAPE, None):
        body = saved(client, both, document)
        states.append(body["edit"])
        actions.append(body["action"])

    for step in (2, 1, 0):
        response = undo(client, dataset)
        assert response.status_code == 200, response.text
        body = response.json()
        assert body["action"] == actions[step]
        assert body["restored"] == []
        assert (body["edit"]["shot_id"], body["edit"]["edited"]) == (both, step > 0)
        assert body["undoable"] == step
        assert edit_in(client, both) == states[step]
        assert marked(client, dataset) == ({both} if step > 0 else set())

    error = error_of(undo(client, dataset), 409, "nothing_to_undo")
    assert "edit" in error["message"]
    assert [event.detail["undoes"] for event in events(dataset, review.EDIT_UNDONE)] == actions[
        ::-1
    ]


def test_decisions_and_edits_are_undone_newest_first(
    client: TestClient, dataset: Settings, both: int
) -> None:
    keep = f"/api/shots/{both}/decision"
    client.put(keep, json={"decision": "keep", "rating": 3})
    saved(client, both, TONES)
    client.put(keep, json={"decision": "undecided"})

    first, second, third = (undo(client, dataset).json() for _ in range(3))

    assert [change["to"] for change in first["restored"]] == ["keep"]
    assert first["edit"] is None
    assert (second["restored"], second["edit"]) == (
        [],
        {"shot_id": both, "edited": False, "edited_pictures": None},
    )
    assert [change["to"] for change in third["restored"]] == ["undecided"]
    assert third["undoable"] == 0


def test_an_undo_with_nothing_left_to_put_back_ends_the_action_all_the_same(
    client: TestClient, dataset: Settings, both: int
) -> None:
    """Otherwise Z would stop at it for good."""
    saved(client, both, TONES)
    with closing(sqlite3.connect(dataset.catalogue_db, autocommit=True)) as plain:
        plain.execute("DELETE FROM edits")

    assert undo(client, dataset).json()["undoable"] == 0
    error_of(undo(client, dataset), 409, "nothing_to_undo")


def test_an_undo_reaches_an_edit_from_before_a_field_was_added(
    client: TestClient, dataset: Settings, both: int
) -> None:
    """The event log is never rewritten, so its documents stay as they were."""
    detail = {"id": "older", "shot_id": both, "old": {"exposure": 7}, "new": None}
    with Catalogue.open(dataset.catalogue_db) as catalogue:
        catalogue.record_event(
            review.EDIT_ACTION, actor="web", roll_id=roll_of(dataset).id, detail=detail
        )
    assert undo(client, dataset).status_code == 200
    assert edit_in(client, both)["document"] == {**NOTHING, "exposure": 7}


def test_undo_says_so_and_passes_over_a_stored_edit_it_cannot_read(
    client: TestClient, dataset: Settings, both: int
) -> None:
    """One damaged edit does not end the undo of the whole roll."""
    client.put(f"/api/shots/{both}/decision", json={"decision": "keep"})
    saved(client, both, TONES)
    with closing(sqlite3.connect(dataset.catalogue_db, autocommit=True)) as plain:
        plain.execute("""UPDATE edits SET document = '{"blur": 1}'""")
        rows = plain.execute("SELECT * FROM edits").fetchall()
        error = error_of(undo(client, dataset), 409, "edit_unreadable")
        assert "left as it is" in error["message"]
        assert plain.execute("SELECT * FROM edits").fetchall() == rows

    last = undo(client, dataset).json()
    assert [change["to"] for change in last["restored"]] == ["undecided"]
    assert last["undoable"] == 0


def test_undo_passes_over_a_logged_edit_it_cannot_read(
    client: TestClient, dataset: Settings, both: int
) -> None:
    saved(client, both, TONES)
    kept = saved(client, both, SHAPE)["edit"]
    detail = {"id": "damaged", "shot_id": both, "old": {"blur": 1}, "new": SHAPE}
    with Catalogue.open(dataset.catalogue_db) as catalogue:
        catalogue.record_event(
            review.EDIT_ACTION, actor="web", roll_id=roll_of(dataset).id, detail=detail
        )

    error_of(undo(client, dataset), 409, "edit_unreadable")
    assert edit_in(client, both) == kept
    assert undo(client, dataset).json()["undoable"] == 1
    assert edit_in(client, both)["document"] == TONES


def test_the_edit_of_a_jpg_does_not_mark_a_shot_that_has_a_raw(
    client: TestClient, dataset: Settings, both: int
) -> None:
    saved(client, both, SHAPE)
    with closing(sqlite3.connect(dataset.catalogue_db, autocommit=True)) as plain:
        plain.execute(
            "UPDATE edits SET sha256 = (SELECT sha256 FROM files WHERE shot_id = ? AND kind = ?)",
            (both, FileKind.RENDERED),
        )
    assert marked(client, dataset) == set()
    assert edit_in(client, both)["version"] is None


@pytest.mark.parametrize(
    ("shape", "format_"), [(ShotShape.RENDERED, "jpeg"), (ShotShape.RAW, "dng")]
)
def test_a_stored_crop_of_the_whole_photo_is_no_edit_of_a_shot_with_one_file(
    client: TestClient, dataset: Settings, shape: ShotShape, format_: str
) -> None:
    """The sheet, the shot, the pictures and the undo say so. The document stays as it is."""
    shot = shot_with(dataset, shape, format_)
    answer = saved(client, shot, WHOLE)
    assert answer["edited_pictures"] is None

    found = shot_json(client, shot)
    assert (found["edited"], found["edited_pictures"]) == (False, None)
    assert marked(client, dataset) == set()
    (tile,) = [each for each in all_shots(sheet(client, dataset)) if each["id"] == shot]
    assert tile["edited_pictures"] is None

    # Edit opens what is stored, and a save on it works.
    assert (found["edit"]["document"], found["edit"]["version"]) == (
        WHOLE,
        answer["edit"]["version"],
    )
    saved(client, shot, SHAPE)
    assert marked(client, dataset) == {shot}
    undone = undo(client, dataset).json()["edit"]
    assert undone == {"shot_id": shot, "edited": False, "edited_pictures": None}
    assert edit_in(client, shot) == found["edit"]


def test_a_crop_of_the_whole_raw_is_an_edit_beside_a_jpg(
    client: TestClient, dataset: Settings, both: int
) -> None:
    """The camera cut its JPG to 16:9, so the whole frame shows more than that (ADR-0045)."""
    with closing(sqlite3.connect(dataset.catalogue_db, autocommit=True)) as plain:
        for kind, height in ((FileKind.RAW, 4000), (FileKind.RENDERED, 3375)):
            plain.execute(
                "UPDATE files SET width = 6000, height = ? WHERE shot_id = ? AND kind = ?",
                (height, both, kind),
            )
    document = {**WHOLE, "beyond_camera": True}
    assert saved(client, both, document)["edited_pictures"] is not None
    found = shot_json(client, both)
    assert found["edited"] is True and found["edited_pictures"] is not None
    assert found["edit"]["frame"] == {"width": 6000, "height": 4000}
    assert marked(client, dataset) == {both}
    saved(client, both, None)
    assert undo(client, dataset).json()["edit"]["edited"] is True


def test_the_mark_on_the_sheet_costs_no_question_for_each_shot(
    client: TestClient, dataset: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The files of the roll are read once, however many of its shots are edited."""
    asked: list[str] = []
    for name in ("list_files", "edit_of", "edits_of_roll"):
        real = getattr(Catalogue, name)

        def counted(*args: Any, _name: str = name, _real: Any = real, **more: Any) -> Any:
            asked.append(_name)
            return _real(*args, **more)

        monkeypatch.setattr(Catalogue, name, counted)

    def questions() -> list[str]:
        asked.clear()
        sheet(client, dataset)
        return sorted(asked)

    before = questions()
    edited = [each.id for each in shots_of(dataset) if each.shape is ShotShape.RENDERED]
    for shot in edited:
        saved(client, shot, WHOLE)
    assert len(edited) > 1
    assert questions() == before


def test_an_undo_whose_record_fails_leaves_the_edit(dataset: Settings, both: int) -> None:
    roll = roll_of(dataset)
    with Catalogue.open(dataset.catalogue_db) as catalogue:
        shot = catalogue.get_shot(both)
        edit = checked(TONES)
        review.set_edit(catalogue, shot, edit, made_on=None)
        with closing(sqlite3.connect(dataset.catalogue_db, autocommit=True)) as plain:
            plain.execute(
                "CREATE TRIGGER forced BEFORE INSERT ON events WHEN NEW.action = 'edit_undone' "
                "BEGIN SELECT RAISE(ABORT, 'forced failure'); END"
            )
        with pytest.raises(sqlite3.IntegrityError, match="forced failure"):
            review.undo(catalogue, roll)
        assert catalogue.edit_of(both) == edit
        assert review.steps(catalogue, roll)["undoable"] == 1


# --- which shots, which file ------------------------------------------------------------------


@pytest.mark.parametrize(
    ("shape", "formats", "shape_reads", "tones_read", "off"),
    [
        (ShotShape.RAW_RENDERED, ("jpeg", "dng"), "rendered", "raw", "no_preset_fits"),
        (ShotShape.RAW, ("dng",), "raw", "raw", "no_preset_fits"),
        (ShotShape.RENDERED, ("heic",), "rendered", "rendered", "no_raw"),
        (ShotShape.LIVE_PHOTO, ("jpeg", "mov"), "rendered", "rendered", "no_raw"),
    ],
)
def test_the_answer_says_which_file_the_edit_reads(
    client: TestClient,
    dataset: Settings,
    shape: ShotShape,
    formats: tuple[str, ...],
    shape_reads: str,
    tones_read: str,
    off: str,
) -> None:
    shot = shot_with(dataset, shape, *formats)
    for document, kind in ((SHAPE, shape_reads), (TONES, tones_read), (None, shape_reads)):
        edit = saved(client, shot, document)["edit"]
        assert file_named(client, shot, edit["reads"]) == kind
        assert edit["presets_off"] == off


@pytest.mark.parametrize("shape", [ShotShape.VIDEO, ShotShape.OTHER])
def test_a_shot_without_a_photo_has_no_edit(
    client: TestClient, dataset: Settings, shape: ShotShape
) -> None:
    shot = shot_with(dataset, shape)
    assert shot_json(client, shot)["edit"] is None
    for document in (SHAPE, WARM, None):
        error_of(put(client, shot, None, document), 422, "no_edit_possible")


@pytest.mark.parametrize("state", [s for s in RollState if s not in ("ingested", "analysed")])
def test_past_review_an_edit_shows_and_does_not_change(
    client: TestClient, dataset: Settings, both: int, state: RollState
) -> None:
    kept = saved(client, both, TONES)["edit"]
    with closing(sqlite3.connect(dataset.catalogue_db, autocommit=True)) as plain:
        plain.execute("UPDATE rolls SET state = ?", (state.value,))

    for document in (SHAPE, None):
        error_of(put(client, both, kept["version"], document), 409, "roll_not_reviewable")
    error_of(undo(client, dataset), 409, "roll_not_reviewable")

    assert edit_in(client, both) == kept
    assert marked(client, dataset) == {both}
    assert sheet(client, dataset)["roll"]["undoable"] == 0


def test_the_same_photo_in_a_new_roll_has_its_edit(
    client: TestClient, dataset: Settings, both: int
) -> None:
    kept = saved(client, both, TONES)["edit"]
    key = next(shot.key for shot in shots_of(dataset) if shot.id == both)

    with Catalogue.open(dataset.catalogue_db) as catalogue:
        old = catalogue.list_files(shot_id=both)
        catalogue.remove_roll(roll_of(dataset).id, actor="test")
        files = tuple(
            ScannedFile(f.rel_path, f.size, f.sha256, f.kind, f.format, f.metadata) for f in old
        )
        draft = ShotDraft(key, ShotShape.RAW_RENDERED, files, make="Demo", model="Demo Camera")
        roll = catalogue.create_roll("2026-12-26_demo_01", "demo", [draft], actor="ingest")
        (again,) = catalogue.list_shots(roll.id)

    found = edit_in(client, again.id)
    assert (found["document"], found["version"]) == (kept["document"], kept["version"])
    (listed,) = all_shots(client.get(f"/api/rolls/{roll.name}").json())
    assert listed["edited"] is True
    # Nothing was done in this roll yet, so there is nothing to undo in it.
    error_of(client.post(f"/api/rolls/{roll.name}/undo", json={}), 409, "nothing_to_undo")


def test_an_edit_that_cannot_be_read_is_said_and_the_sheet_still_opens(
    client: TestClient, dataset: Settings, both: int
) -> None:
    saved(client, both, TONES)
    with closing(sqlite3.connect(dataset.catalogue_db, autocommit=True)) as plain:
        plain.execute("UPDATE edits SET document = '{\"blur\": 1}'")
    error_of(client.get(f"/api/shots/{both}"), 500, "operation_failed")
    error_of(put(client, both, None, SHAPE), 500, "operation_failed")
    assert marked(client, dataset) == {both}


# --- presets ----------------------------------------------------------------------------------


def test_the_presets_of_a_photo_are_those_fitted_to_its_camera(
    client: TestClient, dataset: Settings, both: int
) -> None:
    fitted(dataset, "Warm")
    fitted(dataset, "Cafe\u0301")  # as macOS writes the folder's name
    fitted(dataset, None)
    fitted(dataset, "Other camera", model="Demo Phone")
    fitted(dataset, "Old recipe", recipe="darktable-5.6.0-0000000000000000")
    fitted(dataset, "Damaged", camera=None)
    (luts_folder(dataset) / "half-written").mkdir()

    edit = edit_in(client, both)
    assert (edit["presets"], edit["presets_off"]) == (["Caf\u00e9", "Warm"], None)

    warm = saved(client, both, WARM)["edit"]
    assert warm["document"]["preset"] == "Warm"
    assert warm["preset_missing"] is False
    assert file_named(client, both, warm["reads"]) == "raw"
    before = events(dataset)
    for name in ("Other camera", "Old recipe", "Damaged", "warm", "Nowhere"):
        document = {**NOTHING, "preset": name}
        error = error_of(put(client, both, warm["version"], document), 422, "edit_invalid")
        assert repr(name) in error["message"]
    assert events(dataset) == before


def test_no_preset_is_left_because_the_luts_are_damaged(
    client: TestClient, dataset: Settings, both: int
) -> None:
    """Said with the shot, so that nobody blames the camera while the RAW is not ready."""
    fitted(dataset, "Warm", cube_sha256="0" * 64)
    assert client.get(f"/api/shots/{both}/raw").json()["state"] == "not_asked"
    edit = edit_in(client, both)
    assert (edit["presets"], edit["presets_off"]) == ([], "damaged")
    # One that is whole can be chosen, so nothing is off.
    fitted(dataset, "Mono")
    edit = edit_in(client, both)
    assert (edit["presets"], edit["presets_off"]) == (["Mono"], None)


def test_a_lut_that_nobody_can_name_may_be_a_presets(
    client: TestClient, dataset: Settings, both: int
) -> None:
    fitted(dataset, "Warm", camera=None)
    assert edit_in(client, both)["presets_off"] == "damaged"


@pytest.mark.parametrize(
    ("name", "model"), [(None, "Demo Camera"), ("Warm", "Demo Phone")], ids=["no preset", "camera"]
)
def test_a_damaged_lut_of_no_preset_or_of_another_camera_takes_no_preset_away(
    client: TestClient, dataset: Settings, both: int, name: str | None, model: str
) -> None:
    fitted(dataset, name, model, cube_sha256="0" * 64)
    assert edit_in(client, both)["presets_off"] == "no_preset_fits"


def test_a_disk_that_does_not_give_the_luts_refuses_only_a_preset(
    client: TestClient, dataset: Settings, both: int
) -> None:
    fitted(dataset, "Warm")
    folder = luts_folder(dataset)
    mode = folder.stat().st_mode
    folder.chmod(0)
    try:
        edit = edit_in(client, both)
        # Not "off": the photo may well have presets.
        assert (edit["presets"], edit["presets_off"], edit["preset_missing"]) == ([], None, False)
        error_of(put(client, both, None, WARM), 503, "luts_not_read")
        kept = saved(client, both, TONES)["edit"]
        assert saved(client, both, None)["edit"]["version"] is None
        assert kept["preset_missing"] is False
    finally:
        folder.chmod(mode)
    assert saved(client, both, WARM)["edit"]["presets"] == ["Warm"]


def test_a_photo_without_a_raw_takes_no_preset(client: TestClient, dataset: Settings) -> None:
    fitted(dataset, "Warm", model="Demo Phone")
    shot = shot_with(dataset, ShotShape.RENDERED, "heic")
    edit = edit_in(client, shot)
    assert (edit["presets"], edit["presets_off"]) == ([], "no_raw")
    error = error_of(put(client, shot, None, WARM), 422, "edit_invalid")
    assert "no RAW" in error["message"]


def test_a_preset_that_is_gone_stays_with_its_edit(
    client: TestClient, dataset: Settings, both: int
) -> None:
    fitted(dataset, "Warm")
    fitted(dataset, "Mono")
    kept = saved(client, both, WARM)["edit"]
    shutil.rmtree(lut_path(dataset, f"{0:064x}").parent)
    before = events(dataset)

    edit = edit_in(client, both)
    assert edit["preset_missing"] is True
    assert edit["presets"] == ["Mono"]
    assert (edit["document"], edit["version"]) == (kept["document"], kept["version"])
    assert events(dataset) == before

    # The rest of the edit still changes, with the preset it has.
    crop = saved(client, both, {**WARM, "crop": CROP})["edit"]
    assert (crop["document"]["preset"], crop["preset_missing"]) == ("Warm", True)
    # Once it is given up for another it can't be chosen again. An undo brings it back.
    mono = saved(client, both, {**NOTHING, "preset": "Mono"})["edit"]
    assert mono["preset_missing"] is False
    error_of(put(client, both, mono["version"], WARM), 422, "edit_invalid")
    assert undo(client, dataset).status_code == 200
    assert edit_in(client, both) == crop


@pytest.mark.parametrize("document", [WARM, {**WARM, "preset": "Gone"}])
def test_a_preset_does_not_hide_why_a_save_is_refused(
    client: TestClient, dataset: Settings, both: int, document: Json
) -> None:
    """Whether or not the preset is there, the tab hears that its edit is old, or its roll."""
    fitted(dataset, "Warm")
    stale = edit_in(client, both)["version"]
    kept = saved(client, both, TONES)["edit"]
    error_of(put(client, both, stale, document), 409, "edit_conflict")

    with closing(sqlite3.connect(dataset.catalogue_db, autocommit=True)) as plain:
        plain.execute("UPDATE rolls SET state = 'approved'")
    error_of(put(client, both, kept["version"], document), 409, "roll_not_reviewable")
    assert edit_in(client, both) == kept


def test_the_names_of_a_camera_are_compared_clean(
    client: TestClient, dataset: Settings, both: int
) -> None:
    """The catalogue only strips a name. The one in a render has single spaces and no NUL."""
    fitted(dataset, "Warm", camera={"make": "Demo", "model": "Demo  Camera\0"})
    with closing(sqlite3.connect(dataset.catalogue_db, autocommit=True)) as plain:
        plain.execute(
            "UPDATE files SET make = 'Demo' || char(9), model = 'Demo   Camera' WHERE kind = ?",
            (FileKind.RAW,),
        )
    assert edit_in(client, both)["presets"] == ["Warm"]


def test_the_camera_is_that_of_the_raw(client: TestClient, dataset: Settings, both: int) -> None:
    """A file that names no camera has that of its shot."""
    fitted(dataset, "Warm")
    with closing(sqlite3.connect(dataset.catalogue_db, autocommit=True)) as plain:
        plain.execute("UPDATE files SET make = NULL, model = NULL WHERE kind = ?", (FileKind.RAW,))
        assert edit_in(client, both)["presets"] == ["Warm"]
        plain.execute("UPDATE files SET model = 'Another' WHERE kind = ?", (FileKind.RAW,))
        assert edit_in(client, both)["presets_off"] == "no_preset_fits"


def test_a_page_from_before_the_turn_can_still_save(client: TestClient, both: int) -> None:
    """A photo that was open in Edit while the server was upgraded."""
    before = saved(client, both, SHAPE)["edit"]
    old = {name: value for name, value in {**SHAPE, **TONES}.items() if name != "turn"}
    answer = put(client, both, before["version"], old)
    assert answer.status_code == 200, answer.text
    assert answer.json()["edit"]["document"] == {**old, "turn": 0}
    # A turn that another tab made meanwhile is not lost.
    turn(client, both)
    error_of(put(client, both, answer.json()["edit"]["version"], old), 409, "edit_conflict")
