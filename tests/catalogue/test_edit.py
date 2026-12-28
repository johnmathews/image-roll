"""The edit of a photo: its document, what it reads, and how the catalogue keeps it
(ADR-0043, ADR-0046, ``docs/catalogue.md`` §16)."""

from __future__ import annotations

import hashlib
import json
import sqlite3
from collections.abc import Iterator
from contextlib import closing
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from image_roll.catalogue.edit import (
    NO_EDIT,
    Crop,
    Edit,
    InvalidEditError,
    UnreadableEditError,
    as_json,
    checked,
    originals,
    version_of,
)
from image_roll.catalogue.edit import stored as read_back
from image_roll.catalogue.models import Decision, FileKind, RollState, Shot, ShotDraft, ShotShape
from image_roll.catalogue.store import (
    EDIT_CHANGED,
    STATE_CHANGE_ACTIONS,
    Catalogue,
    EditConflictError,
    NoEditPossibleError,
    RollNotReviewableError,
    UnknownShotError,
)
from image_roll.config import Settings
from tests.catalogue.test_retention import START, archive, close, sweep, upload
from tests.catalogue.test_store import draft, execute, raw_plus_jpeg, scanned

NOTHING: dict[str, Any] = {
    "preset": None,
    "exposure": 0,
    "contrast": 0,
    "shadows": 0,
    "highlights": 0,
    "darkest": None,
    "lightest": None,
    "points": [],
    "black_point": None,
    "white_point": None,
    "turn": 0,
    "straighten": 0,
    "vertical": 0,
    "horizontal": 0,
    "crop": None,
    "ratio": "original",
    "ratio_turned": False,
    "beyond_camera": False,
}
CROP: dict[str, Any] = {"left": 0.1, "top": 0.05, "width": 0.8, "height": 0.912345}
FULL: dict[str, Any] = {
    "preset": "Warm evening",
    "exposure": -3,
    "contrast": 10,
    "shadows": 20,
    "highlights": -25,
    "darkest": 10,
    "lightest": 240,
    "points": [[72, 74], [180, 190]],
    "black_point": 45,
    "white_point": 0,
    "turn": 3,
    "straighten": -12,
    "vertical": 5,
    "horizontal": -6,
    "crop": CROP,
    "ratio": "3:2",
    "ratio_turned": True,
    "beyond_camera": True,
}
ACTION = "edit_action"


# --- the document -----------------------------------------------------------------------------


def test_a_document_is_an_edit_and_an_edit_a_document() -> None:
    assert checked(NOTHING) == NO_EDIT == Edit()
    edit = checked(FULL)
    assert edit.points == ((72, 74), (180, 190))
    assert edit.crop == Crop(0.1, 0.05, 0.8, 0.912345)
    assert as_json(edit) == FULL
    assert list(as_json(NO_EDIT)) == list(NOTHING)
    assert as_json(NO_EDIT) == NOTHING


#: The least and the most each number takes.
BOUNDS = {
    "exposure": (-50, 50),
    "contrast": (-100, 100),
    "shadows": (-100, 100),
    "highlights": (-100, 100),
    "darkest": (0, 255),
    "lightest": (0, 255),
    "black_point": (0, 100),
    "white_point": (0, 100),
    "turn": (0, 3),
    "straighten": (-150, 150),
    "vertical": (-100, 100),
    "horizontal": (-100, 100),
}
OR_NULL = {"darkest", "lightest", "black_point", "white_point"}


@pytest.mark.parametrize("name", BOUNDS)
def test_a_number_goes_to_its_bounds_and_no_further(name: str) -> None:
    least, most = BOUNDS[name]
    for value in (least, most):
        assert getattr(checked({**NOTHING, name: value}), name) == value
    wrong: list[object] = [least - 1, most + 1, 2.5, 2.0, "2", True, [2], float("nan")]
    if name not in OR_NULL:
        wrong.append(None)
    for each in wrong:
        with pytest.raises(InvalidEditError) as refused:
            checked({**NOTHING, name: each})
        message = refused.value.message
        assert f"{name} was given {each!r}, and takes a whole number from {least} to {most}" in (
            message
        )
        assert ("or null" in message) is (name in OR_NULL)
        assert message.endswith("Nothing was changed.")


@pytest.mark.parametrize("ratio", ["free", "original", "3:2", "4:3", "1:1", "16:9"])
def test_each_ratio_is_taken_as_it_is_and_turned(ratio: str) -> None:
    for turned in (False, True):
        edit = checked({**NOTHING, "ratio": ratio, "ratio_turned": turned})
        assert (edit.ratio, edit.ratio_turned) == (ratio, turned)


@pytest.mark.parametrize(
    "crop",
    [
        {"left": 0, "top": 0, "width": 0.000001, "height": 1},
        {"left": 0.999999, "top": 0.5, "width": 0.000001, "height": 0.5},
        {"left": 0.7, "top": 0.1, "width": 0.3, "height": 0.9},
        {"left": 0.123457, "top": 0.1, "width": 0.876543, "height": 0.2},
    ],
)
def test_a_crop_goes_to_the_edge_of_the_frame(crop: dict[str, Any]) -> None:
    assert as_json(checked({**NOTHING, "crop": crop}))["crop"] == crop


def test_every_crop_to_the_edge_is_taken() -> None:
    """No pair of shares that ends at the edge adds up to more than 1 in floating point."""
    whole = 1_000_000
    assert all(left / whole + (whole - left) / whole <= 1 for left in range(1, whole))


def test_a_crop_of_the_whole_frame_stays_what_it_is() -> None:
    """No crop is the camera's edge, which can lie inside the frame (ADR-0045)."""
    whole = {"left": 0, "top": 0.0, "width": 1, "height": 1.0}
    edit = checked({**NOTHING, "crop": whole})
    assert edit == Edit(crop=Crop(0.0, 0.0, 1.0, 1.0))
    assert edit != NO_EDIT
    assert as_json(edit)["crop"] == whole


@pytest.mark.parametrize(
    ("change", "words"),
    [
        ({"preset": ""}, "preset was given ''"),
        ({"preset": "  "}, "preset was given '  '"),
        ({"preset": 3}, "preset was given 3"),
        ({"points": None}, "points was given None"),
        ({"points": [[72]]}, "point 1 is [72]"),
        ({"points": [[1, 5]]}, "point 1 has 1 in"),
        ({"points": [[254, 5]]}, "point 1 has 254 in"),
        ({"points": [[5, 256]]}, "point 1 is [5, 256]"),
        ({"points": [[50, 50], [50, 60]]}, "higher tone in"),
        ({"points": [[50, 50], [60, 40]]}, "never falls"),
        ({"points": [[n * 10, n * 10] for n in range(1, 7)]}, "there are 6 points"),
        ({"darkest": 80, "points": [[72, 74]]}, "darkest is 80"),
        ({"lightest": 70, "points": [[72, 74]]}, "lightest is 70"),
        ({"darkest": 100, "lightest": 99}, "over lightest"),
        ({"ratio": "2:3"}, "ratio was given '2:3'"),
        ({"ratio": None}, "ratio was given None"),
        ({"ratio": ["3:2"]}, "ratio was given ['3:2']"),
        ({"ratio_turned": 1}, "ratio_turned was given 1"),
        ({"ratio_turned": None}, "ratio_turned was given None"),
        ({"beyond_camera": 1, "crop": CROP}, "beyond_camera was given 1"),
        ({"beyond_camera": None}, "beyond_camera was given None"),
        ({"beyond_camera": True}, "beyond_camera is true, and there is no crop"),
        ({"crop": [0, 0, 1, 1]}, "crop was given [0, 0, 1, 1]"),
        ({"crop": {"left": 0, "top": 0, "width": 1}}, "crop was given"),
        ({"crop": {**CROP, "right": 1}}, "crop was given"),
        ({"crop": {**CROP, "left": -0.000001}}, "the crop's left is -1e-06"),
        ({"crop": {**CROP, "top": 1.000001}}, "the crop's top is 1.000001"),
        ({"crop": {**CROP, "left": 0.1234567}}, "the crop's left is 0.1234567"),
        ({"crop": {**CROP, "left": "0.1"}}, "the crop's left is '0.1'"),
        ({"crop": {**CROP, "left": True}}, "the crop's left is True"),
        ({"crop": {**CROP, "left": None}}, "the crop's left is None"),
        ({"crop": {**CROP, "left": float("nan")}}, "the crop's left is nan"),
        ({"crop": {**CROP, "left": float("inf")}}, "the crop's left is inf"),
        ({"crop": {**CROP, "left": 10**400}}, "the crop's left is 1000"),
        ({"crop": {**CROP, "width": 0}}, "the crop's width is 0"),
        ({"crop": {**CROP, "height": 0.0}}, "the crop's height is 0"),
        ({"crop": {**CROP, "left": 0.200001}}, "past the right edge"),
        ({"crop": {**CROP, "top": 0.087656}}, "past the bottom edge"),
        ({"blur": 3}, "'blur' is no field"),
        ({"x" * 500: 3}, "…"),
        ({"preset": 5 * ["x" * 500]}, "…"),
    ],
)
def test_anything_else_says_which_field_and_why(change: dict[str, Any], words: str) -> None:
    with pytest.raises(InvalidEditError) as refused:
        checked({**NOTHING, **change})
    assert words in refused.value.message
    assert len(refused.value.message) < 400
    assert refused.value.hint is not None


@pytest.mark.parametrize("name", NOTHING)
def test_every_field_has_to_be_there(name: str) -> None:
    with pytest.raises(InvalidEditError, match=f"{name} is missing"):
        checked({key: value for key, value in NOTHING.items() if key != name})


def test_a_version_stands_for_a_document() -> None:
    assert version_of(None) is None
    edit = checked(FULL)
    version = version_of(edit)
    assert version is not None
    assert len(version) == 16
    assert version == version_of(checked(json.loads(json.dumps(FULL))))
    # JSON writes a zero as 0 or as 0.0, and JavaScript also as -0.
    zero = [{**NOTHING, "crop": {**CROP, "left": left}} for left in (0, 0.0, -0.0)]
    assert len({version_of(checked(each)) for each in zero}) == 1
    others = [{**FULL, name: value} for name, value in NOTHING.items() if name != "crop"]
    others.append({**FULL, "crop": None, "beyond_camera": False})
    assert len({version, *(version_of(checked(each)) for each in others)}) == 1 + len(FULL)


def test_the_version_of_an_edit_from_before_the_turn_is_the_one_it_had() -> None:
    """Such an edit can be open in a tab while the server is upgraded. Its save names this one."""
    before = {name: value for name, value in {**FULL, "turn": 0}.items() if name != "turn"}
    as_it_was = hashlib.sha256(json.dumps(before).encode()).hexdigest()[:16]
    assert version_of(read_back(before)) == as_it_was
    assert version_of(checked({**before, "turn": 1})) != as_it_was


# --- which file it reads ----------------------------------------------------------------------

SHAPE = (
    *("turn", "straighten", "vertical", "horizontal", "crop", "ratio", "ratio_turned"),
    "beyond_camera",
)


def heic(key: str) -> ShotDraft:
    return draft(key, scanned(f"{key}.HEIC", format="heic"))


def live_photo(key: str) -> ShotDraft:
    return draft(
        key,
        scanned(f"{key}.HEIC", format="heic"),
        scanned(f"{key}.MOV", kind=FileKind.VIDEO, format="mov"),
        shape=ShotShape.LIVE_PHOTO,
    )


def raw_alone(key: str) -> ShotDraft:
    file = scanned(f"{key}.RAF", kind=FileKind.RAW, format="raf")
    return draft(key, file, shape=ShotShape.RAW)


def video(key: str) -> ShotDraft:
    # A camera can leave a picture beside a clip. The shot is a video all the same.
    return draft(
        key,
        scanned(f"{key}.MOV", kind=FileKind.VIDEO, format="mov"),
        scanned(f"{key}.THM.JPG"),
        shape=ShotShape.VIDEO,
    )


def unknown(key: str) -> ShotDraft:
    file = scanned(f"{key}.bin", kind=FileKind.OTHER, format="bin")
    return draft(key, file, shape=ShotShape.OTHER)


DRAFTS = [
    raw_plus_jpeg("both"),
    raw_alone("raw"),
    heic("heic"),
    live_photo("live"),
    video("clip"),
    unknown("odd"),
]


@pytest.fixture
def db_path(settings: Settings) -> Path:
    return settings.catalogue_db


@pytest.fixture
def catalogue(db_path: Path) -> Iterator[Catalogue]:
    with Catalogue.open(db_path) as opened:
        yield opened


@pytest.fixture
def shots(catalogue: Catalogue) -> dict[str, Shot]:
    roll = catalogue.create_roll("2026-12-01_test_01", "test", DRAFTS, actor="ingest")
    return {shot.key: shot for shot in catalogue.list_shots(roll.id)}


def read_by(catalogue: Catalogue, shot: Shot, edit: Edit) -> str | None:
    found = originals(shot.shape, catalogue.list_files(shot_id=shot.id))
    return None if found is None else found.read_by(edit).rel_path.name


@pytest.mark.parametrize("name", NOTHING)
def test_each_field_alone_picks_the_file(
    catalogue: Catalogue, shots: dict[str, Shot], name: str
) -> None:
    """ADR-0043 §2, with a RAW and a JPG: the shape reads the JPG, all else the RAW."""
    crop = {"crop": CROP} if name == "beyond_camera" else {}  # It takes one with it.
    changed = checked({**NOTHING, **crop, name: {**FULL, "ratio": "free"}[name]})
    if name == "white_point":
        # 0 is a change too: it switches the preset's own point off.
        assert changed.white_point == 0
    assert changed != NO_EDIT

    expected = "both.JPG" if name in SHAPE else "both.RAF"
    assert read_by(catalogue, shots["both"], changed) == expected


def test_a_shot_with_one_file_uses_what_it_has(
    catalogue: Catalogue, shots: dict[str, Shot]
) -> None:
    shape, tones = Edit(straighten=5), Edit(exposure=5)
    for edit in (NO_EDIT, shape, tones):
        assert read_by(catalogue, shots["raw"], edit) == "raw.RAF"
        assert read_by(catalogue, shots["heic"], edit) == "heic.HEIC"
        assert read_by(catalogue, shots["live"], edit) == "live.HEIC"
        assert read_by(catalogue, shots["clip"], edit) is None
        assert read_by(catalogue, shots["odd"], edit) is None
    assert read_by(catalogue, shots["both"], NO_EDIT) == "both.JPG"


# --- how it is kept ---------------------------------------------------------------------------


def save(
    catalogue: Catalogue,
    shot: Shot,
    edit: Edit | None,
    *,
    made_on: str | None = None,
    always_record: bool = False,
) -> bool:
    return catalogue.set_edit(
        shot.id,
        edit,
        made_on=made_on,
        actor="web",
        action=ACTION,
        detail={"id": "one"},
        always_record=always_record,
    )


def stored(db_path: Path) -> list[tuple[str, dict[str, Any], str]]:
    with closing(sqlite3.connect(db_path, autocommit=True)) as connection:
        found = connection.execute("SELECT sha256, document, changed_by FROM edits").fetchall()
    return [(sha256, json.loads(document), by) for sha256, document, by in found]


def checksum(catalogue: Catalogue, shot: Shot, name: str) -> str:
    (found,) = [f.sha256 for f in catalogue.list_files(shot_id=shot.id) if f.rel_path.name == name]
    return found


@pytest.mark.parametrize(
    ("key", "owner"),
    [("both", "both.RAF"), ("raw", "raw.RAF"), ("heic", "heic.HEIC"), ("live", "live.HEIC")],
)
def test_an_edit_is_kept_by_the_checksum_it_belongs_to(
    catalogue: Catalogue, shots: dict[str, Shot], db_path: Path, key: str, owner: str
) -> None:
    shot = shots[key]
    # One that reads the JPG belongs to the RAW all the same.
    edit = Edit(straighten=-12, crop=Crop(0.1, 0.05, 0.8, 0.9))
    assert catalogue.edit_of(shot.id) is None

    assert save(catalogue, shot, edit) is True

    assert catalogue.edit_of(shot.id) == edit
    sha256 = checksum(catalogue, shot, owner)
    assert stored(db_path) == [(sha256, as_json(edit), "web")]
    assert catalogue.edits_of_roll(shot.roll_id) == {sha256: edit}
    assert catalogue.edits_of_shots(each.id for each in shots.values()) == {shot.id: {sha256: edit}}
    others = [each.id for each in shots.values() if each.id != shot.id]
    assert catalogue.edits_of_shots(others) == catalogue.edits_of_shots([]) == {}
    assert catalogue.get_shot(shot.id) == shot
    assert shot.decision is Decision.UNDECIDED


def test_a_change_and_its_events_are_one(catalogue: Catalogue, shots: dict[str, Shot]) -> None:
    shot = shots["both"]
    first, second = checked(FULL), Edit(exposure=5)
    save(catalogue, shot, first)
    save(catalogue, shot, second, made_on=version_of(first))
    save(catalogue, shot, None, made_on=version_of(second))

    assert catalogue.edit_of(shot.id) is None
    assert catalogue.edits_of_roll(shot.roll_id) == {}
    events = catalogue.events(shot_id=shot.id)
    steps = [(None, first), (first, second), (second, None)]
    (raw,) = [f for f in catalogue.list_files(shot_id=shot.id) if f.kind is FileKind.RAW]
    assert [
        (e.action, e.actor, e.roll_id, e.file_id, _edit(e.old), _edit(e.new)) for e in events
    ] == [(EDIT_CHANGED, "web", shot.roll_id, raw.id, old, new) for old, new in steps]
    actions = [e for e in catalogue.events(roll_id=shot.roll_id) if e.action == ACTION]
    assert [dict(e.detail) for e in actions] == [
        {
            "id": "one",
            "shot_id": shot.id,
            "old": None if old is None else as_json(old),
            "new": None if new is None else as_json(new),
        }
        for old, new in steps
    ]


def _edit(text: str | None) -> Edit | None:
    return None if text is None else checked(json.loads(text))


@pytest.mark.parametrize("action", [EDIT_CHANGED, ACTION])
def test_a_save_whose_event_fails_saves_nothing(
    catalogue: Catalogue, shots: dict[str, Shot], db_path: Path, action: str
) -> None:
    before = catalogue.events()
    execute(
        db_path,
        f"CREATE TRIGGER forced BEFORE INSERT ON events WHEN NEW.action = '{action}' "
        "BEGIN SELECT RAISE(ABORT, 'forced failure'); END",
    )
    with pytest.raises(sqlite3.IntegrityError, match="forced failure"):
        save(catalogue, shots["both"], Edit(exposure=5))
    assert stored(db_path) == []
    assert catalogue.events() == before


@pytest.mark.parametrize("nothing", [None, NO_EDIT])
def test_an_edit_that_changes_nothing_has_no_row(
    catalogue: Catalogue, shots: dict[str, Shot], db_path: Path, nothing: Edit | None
) -> None:
    shot = shots["both"]
    before = catalogue.events()
    assert save(catalogue, shot, nothing) is False
    assert (stored(db_path), catalogue.events()) == ([], before)

    save(catalogue, shot, Edit(exposure=5))
    assert save(catalogue, shot, nothing, made_on=version_of(Edit(exposure=5))) is True
    assert stored(db_path) == []
    assert catalogue.edit_of(shot.id) is None


def test_a_save_made_on_another_version_is_refused(
    catalogue: Catalogue, shots: dict[str, Shot]
) -> None:
    shot = shots["both"]
    first, second, third = (Edit(exposure=stop) for stop in (1, 2, 3))
    save(catalogue, shot, first)
    save(catalogue, shot, second, made_on=version_of(first))
    before = catalogue.events()

    for made_on in (None, version_of(first), "no such version"):
        for edit in (third, None):
            with pytest.raises(EditConflictError) as refused:
                save(catalogue, shot, edit, made_on=made_on)
            assert "both" in refused.value.message
            assert refused.value.hint is not None
    # The same request sent twice, because the first answer was lost.
    assert save(catalogue, shot, second, made_on=version_of(first)) is False

    assert catalogue.edit_of(shot.id) == second
    assert catalogue.events() == before


def test_an_edit_removed_and_made_anew_is_not_the_old_one(
    catalogue: Catalogue, shots: dict[str, Shot]
) -> None:
    shot = shots["both"]
    old, new = Edit(exposure=1), Edit(exposure=2)
    save(catalogue, shot, old)
    save(catalogue, shot, None, made_on=version_of(old))
    save(catalogue, shot, new)
    with pytest.raises(EditConflictError):
        save(catalogue, shot, Edit(exposure=3), made_on=version_of(old))


def test_an_action_without_a_change_is_recorded_on_request(
    catalogue: Catalogue, shots: dict[str, Shot]
) -> None:
    assert save(catalogue, shots["both"], None, always_record=True) is False
    (event,) = [e for e in catalogue.events() if e.action != "roll_created"]
    assert event.action == ACTION
    assert (event.detail["old"], event.detail["new"]) == (None, None)


@pytest.mark.parametrize("key", ["clip", "odd"])
def test_a_shot_without_a_photo_takes_no_edit(
    catalogue: Catalogue, shots: dict[str, Shot], key: str
) -> None:
    for edit in (Edit(straighten=5), None):
        with pytest.raises(NoEditPossibleError, match=key):
            save(catalogue, shots[key], edit)
    assert catalogue.edit_of(shots[key].id) is None


def test_a_preset_needs_a_raw(catalogue: Catalogue, shots: dict[str, Shot]) -> None:
    edit = Edit(preset="Warm")
    for key in ("heic", "live"):
        with pytest.raises(InvalidEditError, match=f"{key}.*no RAW"):
            save(catalogue, shots[key], edit)
        assert save(catalogue, shots[key], Edit(exposure=5)) is True
    for key in ("both", "raw"):
        assert save(catalogue, shots[key], edit) is True


def test_faults_in_the_caller_change_nothing(
    catalogue: Catalogue, shots: dict[str, Shot], db_path: Path
) -> None:
    shot = shots["both"]
    for actor, action in ((" ", ACTION), ("web", EDIT_CHANGED), ("web", "")):
        with pytest.raises(ValueError, match=r"every catalogue change records|cannot be recorded"):
            catalogue.set_edit(shot.id, Edit(exposure=5), made_on=None, actor=actor, action=action)
    # An edit that no request could hold, made in code.
    with pytest.raises(InvalidEditError, match="exposure was given 51"):
        save(catalogue, shot, Edit(exposure=51))
    with pytest.raises(UnknownShotError):
        save(catalogue, replace(shot, id=999), Edit(exposure=5))
    assert stored(db_path) == []
    assert EDIT_CHANGED in STATE_CHANGE_ACTIONS


@pytest.mark.parametrize("wrong", ['{"blur": 5}', json.dumps({**NOTHING, "exposure": 51})])
def test_a_document_that_cannot_be_read_is_said_and_never_replaced(
    catalogue: Catalogue, shots: dict[str, Shot], db_path: Path, wrong: str
) -> None:
    shot = shots["both"]
    save(catalogue, shot, Edit(exposure=5))
    execute(db_path, f"UPDATE edits SET document = '{wrong}'")

    with pytest.raises(UnreadableEditError, match="both"):
        catalogue.edit_of(shot.id)
    for edit in (Edit(exposure=6), None):
        with pytest.raises(UnreadableEditError):
            save(catalogue, shot, edit, made_on=version_of(Edit(exposure=5)))
    assert [document for _, document, _ in stored(db_path)] == [json.loads(wrong)]
    unread = {checksum(catalogue, shot, "both.RAF"): None}
    assert catalogue.edits_of_roll(shot.roll_id) == unread
    assert catalogue.edits_of_shots([shot.id]) == {shot.id: unread}


def test_a_document_from_before_a_field_was_added_changes_nothing_in_it(
    catalogue: Catalogue, shots: dict[str, Shot], db_path: Path
) -> None:
    save(catalogue, shots["both"], Edit(exposure=5))
    execute(db_path, """UPDATE edits SET document = '{"exposure": 7}'""")
    assert catalogue.edit_of(shots["both"].id) == Edit(exposure=7)


# --- the roll goes, the edit stays --------------------------------------------------------------


@pytest.mark.parametrize("state", [s for s in RollState if s not in ("ingested", "analysed")])
def test_past_review_an_edit_is_read_and_never_changed(
    catalogue: Catalogue, shots: dict[str, Shot], db_path: Path, state: RollState
) -> None:
    shot, edit = shots["both"], Edit(exposure=5)
    save(catalogue, shot, edit)
    execute(db_path, f"UPDATE rolls SET state = '{state}'")

    for other in (Edit(exposure=6), edit, None):
        with pytest.raises(RollNotReviewableError, match=f"is {state}"):
            save(catalogue, shot, other, made_on=version_of(edit))
    assert catalogue.edit_of(shot.id) == edit


def test_an_analysed_roll_is_under_review(catalogue: Catalogue, shots: dict[str, Shot]) -> None:
    catalogue.set_roll_state(shots["both"].roll_id, RollState.ANALYSED, actor="analyse")
    assert save(catalogue, shots["both"], Edit(exposure=5)) is True


def test_a_removed_roll_leaves_its_edits_to_the_same_photos(
    catalogue: Catalogue, shots: dict[str, Shot], db_path: Path
) -> None:
    shot, edit = shots["both"], checked(FULL)
    save(catalogue, shot, edit)
    before = stored(db_path)
    catalogue.remove_roll(shot.roll_id, actor="remove-roll")
    assert stored(db_path) == before

    again = catalogue.create_roll("2026-12-01_test_02", "test", DRAFTS, actor="ingest")

    found = {each.key: each for each in catalogue.list_shots(again.id)}
    assert catalogue.edit_of(found["both"].id) == edit
    assert catalogue.edit_of(found["raw"].id) is None
    assert save(catalogue, found["both"], None, made_on=version_of(edit)) is True


def test_a_finished_roll_leaves_the_edit_of_a_photo_that_was_deleted(
    catalogue: Catalogue, db_path: Path
) -> None:
    """ADR-0046 §2 item 2: neither the deletion of the original nor the retirement takes it."""
    roll = catalogue.create_roll(
        "2026-12-01_test_01", "test", [raw_plus_jpeg("keep"), heic("drop")], actor="ingest"
    )
    kept, dropped = catalogue.list_shots(roll.id)[::-1]
    assert (kept.key, dropped.key) == ("keep", "drop")
    save(catalogue, kept, Edit(exposure=5))
    save(catalogue, dropped, Edit(straighten=5))
    before = stored(db_path)
    assert len(before) == 2

    upload(catalogue, roll, not_kept=("drop",))
    archive(catalogue, roll)
    catalogue.close_roll(roll.id, actor="close")
    execute(
        db_path,
        f"UPDATE files SET set_aside_at = '{START.isoformat(timespec='microseconds')}'"
        " WHERE stage = 'set_aside'",
    )
    newest = catalogue.newest_recorded_time()
    assert newest is not None
    assert len(sweep(catalogue, newest)) == 1
    assert stored(db_path) == before
    catalogue.retire_roll(roll.id, actor="sweep")

    assert stored(db_path) == before
    assert catalogue.list_rolls() == []


def test_a_jpg_edit_is_not_the_edit_of_its_raw(catalogue: Catalogue, db_path: Path) -> None:
    """ADR-0046 §4 item 3. The row of the JPG stays all the same."""
    jpg = scanned("both.JPG")
    roll = catalogue.create_roll("2026-12-01_a", "test", [draft("both", jpg)], actor="ingest")
    (alone,) = catalogue.list_shots(roll.id)
    save(catalogue, alone, Edit(straighten=5))
    catalogue.remove_roll(roll.id, actor="remove-roll")

    roll = catalogue.create_roll("2026-12-01_b", "test", [raw_plus_jpeg("both")], actor="ingest")

    (both,) = catalogue.list_shots(roll.id)
    assert catalogue.edit_of(both.id) is None
    assert len(stored(db_path)) == 1


def test_closing_a_roll_leaves_its_edits(catalogue: Catalogue, db_path: Path) -> None:
    roll = catalogue.create_roll("2026-12-01_c", "test", [raw_plus_jpeg("keep")], actor="ingest")
    (shot,) = catalogue.list_shots(roll.id)
    save(catalogue, shot, Edit(exposure=5))
    close(catalogue, roll, not_kept=("none",))
    assert catalogue.edit_of(shot.id) == Edit(exposure=5)
