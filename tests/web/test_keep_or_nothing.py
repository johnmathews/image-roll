"""Keep or nothing (ADR-0013) as the review API says it: counts, outcomes and the wire words.

The decisions themselves are in ``test_decisions.py`` and the approve in ``test_approve.py``.
Here is what a roll and its shots say before and after it, on the roll with one shot of
every shape and on the demo roll, and what a catalogue from an earlier release reads as.
"""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass
from typing import Any

import pytest
from fastapi.testclient import TestClient

from image_roll.catalogue.analysis_models import Suggestion
from image_roll.catalogue.models import Decision, RollState
from image_roll.catalogue.store import Catalogue
from image_roll.config import Settings
from image_roll.promote.promote import ACTOR, APPROVING, promote_roll
from image_roll.web.app import create_app
from tests.ingest.support import delete_set_aside, finish_roll
from tests.promote.rolls import (
    LIVE_PHOTO,
    OTHER,
    RAW_ONLY,
    RAW_RENDERED,
    RENDERED_ONLY,
    VIDEO,
    BuiltRoll,
    build_roll,
    tree,
)
from tests.support.decisions import store_old_reject, stored_decisions
from tests.web.support import (
    Json,
    all_shots,
    error_of,
    keep_shots,
    logged_in,
    roll_of,
    shots_of,
    with_login,
)

KEPT_THREE = (RAW_RENDERED, RENDERED_ONLY, LIVE_PHOTO)
LEFT_THREE = (RAW_ONLY, VIDEO, OTHER)


@dataclass(frozen=True, slots=True)
class Six:
    """The roll with one shot of every shape, served with the test login."""

    settings: Settings
    built: BuiltRoll
    client: TestClient

    @property
    def name(self) -> str:
        return self.built.roll.name

    def ids(self, *keys: str) -> list[int]:
        return [self.built.shots[key].id for key in keys]

    def keep(self, *keys: str) -> None:
        response = self.client.put(
            f"/api/rolls/{self.name}/decisions",
            json={"decision": "keep", "shot_ids": self.ids(*keys)},
        )
        assert response.status_code == 200, response.text

    def roll(self) -> Json:
        """The roll as the list gives it, after checking that its own page says the same."""
        (listed,) = self.client.get("/api/rolls").json()["rolls"]
        page: Json = self.client.get(f"/api/rolls/{self.name}").json()["roll"]
        assert page["counts"] == listed["counts"]
        assert page["state"] == listed["state"]
        return page

    def shots(self) -> dict[str, Json]:
        """Each shot by key, as the roll's page lists it. The shot's own page says the same."""
        listed = all_shots(self.client.get(f"/api/rolls/{self.name}").json())
        for shot in listed:
            page = self.client.get(f"/api/shots/{shot['id']}").json()["shot"]
            assert (page["decision"], page["outcome"]) == (shot["decision"], shot["outcome"])
        return {shot["key"]: shot for shot in listed}

    def outbox(self) -> set[str]:
        return set(tree(self.settings.outbox / self.name)) - {"READY"}

    def files(self, *keys: str) -> dict[str, bytes]:
        """The bytes of these shots' files as the card held them, by path in the roll."""
        with Catalogue.open(self.settings.catalogue_db) as catalogue:
            paths = [
                str(record.rel_path)
                for shot_id in self.ids(*keys)
                for record in catalogue.list_files(shot_id=shot_id)
            ]
        return {path: self.built.contents[path] for path in paths}


@pytest.fixture
def six(settings: Settings) -> Iterator[Six]:
    served = with_login(settings)
    with Catalogue.open(served.catalogue_db) as catalogue:
        built = build_roll(served, catalogue)
    with logged_in(create_app(served, static_dir=None)) as client:
        yield Six(served, built, client)


# --- under review ---------------------------------------------------------------------------


def test_three_keeps_of_six_count_as_three_kept_and_three_not_kept(six: Six) -> None:
    """Under review the counts say what an approval now would do."""
    six.keep(*KEPT_THREE)

    counts = six.roll()["counts"]

    assert counts == {
        "shots": 6,
        "kept": 3,
        "not_kept": 3,
        "not_viewed": 3,
        "deleted": 0,
        "videos": 1,
    }
    shots = six.shots()
    assert {key: shot["decision"] for key, shot in shots.items()} == {
        **dict.fromkeys(KEPT_THREE, "keep"),
        **dict.fromkeys(LEFT_THREE, "undecided"),
    }
    assert {shot["outcome"] for shot in shots.values()} == {None}


def test_a_reject_stored_by_an_earlier_release_reads_as_undecided_and_is_not_rewritten(
    six: Six,
) -> None:
    six.keep(*KEPT_THREE)
    store_old_reject(six.settings, *six.ids(VIDEO))
    before = events_of(six)

    counts = six.roll()["counts"]
    shots = six.shots()

    assert shots[VIDEO]["decision"] == "undecided"
    assert (counts["kept"], counts["not_kept"]) == (3, 3)
    # Reading changes nothing: the row still holds the old word and nothing was logged.
    assert stored_decisions(six.settings, six.built.roll.id)[VIDEO] == "reject"
    with Catalogue.open(six.settings.catalogue_db) as catalogue:
        assert catalogue.get_shot(six.built.shots[VIDEO].id).decision is Decision.REJECT
    assert events_of(six) == before


def events_of(six: Six) -> list[Any]:
    with Catalogue.open(six.settings.catalogue_db) as catalogue:
        return list(catalogue.events(roll_id=six.built.roll.id))


# --- approve --------------------------------------------------------------------------------


def test_approve_with_three_keeps_promotes_those_three_and_says_what_became_of_each(
    six: Six,
) -> None:
    """Acceptance criterion 1: only the shots marked keep go on."""
    six.keep(*KEPT_THREE)

    response = six.client.post(f"/api/rolls/{six.name}/approve", json={})

    assert response.status_code == 200
    body = response.json()
    expected = six.files(*KEPT_THREE)
    assert body["counts"] == {
        "shots_promoted": 3,
        "shots_not_kept": 3,
        "files_promoted": len(expected),
    }
    counts = six.roll()["counts"]
    assert (counts["kept"], counts["not_kept"], counts["deleted"]) == (3, 3, 0)
    assert body["roll"]["counts"] == counts
    assert {key: shot["outcome"] for key, shot in six.shots().items()} == {
        **dict.fromkeys(KEPT_THREE, "kept"),
        **dict.fromkeys(LEFT_THREE, "not_kept"),
    }
    # Exactly the three shots' files, byte for byte, and READY.
    in_outbox = tree(six.settings.outbox / six.name)
    assert in_outbox.pop("READY") is not None
    assert in_outbox == expected


def test_an_untouched_roll_is_approved_only_with_keep_nothing(six: Six) -> None:
    """Acceptance criterion 2."""
    before = events_of(six)

    error = error_of(
        six.client.post(f"/api/rolls/{six.name}/approve", json={}), 409, "no_shot_kept"
    )

    assert "no shot of its 6 shots is marked keep" in error["message"]
    assert "keep_nothing" in error["hint"]
    roll = six.roll()
    assert (roll["state"], roll["reviewable"]) == ("ingested", True)
    assert events_of(six) == before
    assert six.outbox() == set()
    assert set(stored_decisions(six.settings, six.built.roll.id).values()) == {"undecided"}

    confirmed = six.client.post(f"/api/rolls/{six.name}/approve", json={"keep_nothing": True})

    assert confirmed.status_code == 200
    assert confirmed.json()["status"] == "nothing_to_upload"
    roll = six.roll()
    assert roll["state"] == "nothing_kept"
    assert (roll["counts"]["kept"], roll["counts"]["not_kept"]) == (0, 6)
    assert {shot["outcome"] for shot in six.shots().values()} == {"not_kept"}


def test_keep_nothing_on_a_roll_with_a_keep_is_refused(six: Six) -> None:
    six.keep(RAW_RENDERED)

    error = error_of(
        six.client.post(f"/api/rolls/{six.name}/approve", json={"keep_nothing": True}),
        409,
        "shots_kept",
    )

    assert "1 of its 6 shots is marked keep" in error["message"]
    assert six.roll()["reviewable"] is True
    assert six.shots()[RAW_RENDERED]["decision"] == "keep"
    assert six.outbox() == set()


# --- after the close ------------------------------------------------------------------------


def outcomes_of(client: TestClient, name: str) -> dict[int, str | None]:
    return {
        shot["id"]: shot["outcome"] for shot in all_shots(client.get(f"/api/rolls/{name}").json())
    }


def test_a_closed_roll_says_kept_or_set_aside_and_then_deleted(
    client: TestClient, dataset: Settings
) -> None:
    name = roll_of(dataset).name
    shots = shots_of(dataset)
    left = {shot.id: shot.key for shot in shots[:3]}
    finish_roll(dataset, name, not_kept=list(left.values()))

    roll = client.get(f"/api/rolls/{name}").json()["roll"]
    became = outcomes_of(client, name)

    assert {became[shot.id] for shot in shots if shot.id in left} == {"set_aside"}
    assert {became[shot.id] for shot in shots if shot.id not in left} == {"kept"}
    assert roll["counts"]["kept"] == len(shots) - 3
    assert (roll["counts"]["not_kept"], roll["counts"]["deleted"]) == (3, 0)
    assert roll["set_aside"]["shots"] == 3

    assert delete_set_aside(dataset, name) > 0

    roll = client.get(f"/api/rolls/{name}").json()["roll"]
    became = outcomes_of(client, name)
    assert {became[shot.id] for shot in shots if shot.id in left} == {"deleted"}
    assert {became[shot.id] for shot in shots if shot.id not in left} == {"kept"}
    assert (roll["counts"]["not_kept"], roll["counts"]["deleted"]) == (3, 3)
    assert roll["counts"]["kept"] == len(shots) - 3
    assert roll["set_aside"] is None


def test_a_roll_closed_with_keep_all_is_told_apart_from_one_whose_files_were_deleted(
    client: TestClient, dataset: Settings
) -> None:
    """Both say ``set_aside: null``. Only the counts and the outcomes say which it is."""
    name = roll_of(dataset).name
    shots = shots_of(dataset)
    finish_roll(dataset, name, not_kept=[shot.key for shot in shots[:3]], keep_all=True)

    roll = client.get(f"/api/rolls/{name}").json()["roll"]

    assert roll["set_aside"] is None
    assert (roll["counts"]["not_kept"], roll["counts"]["deleted"]) == (0, 0)
    assert roll["counts"]["kept"] == len(shots)
    assert set(outcomes_of(client, name).values()) == {"kept"}


# --- a catalogue from an earlier release ----------------------------------------------------


def test_a_roll_approved_under_the_earlier_rule_counts_its_undecided_shots_as_kept(
    six: Six,
) -> None:
    """Acceptance criterion 4: the earlier release kept every shot that was not rejected.
    Its approving event names no rule for undecided shots, and carries the old key."""
    six.keep(RAW_RENDERED)
    store_old_reject(six.settings, *six.ids(VIDEO, OTHER))
    with Catalogue.open(six.settings.catalogue_db) as catalogue:
        catalogue.record_event(
            APPROVING,
            actor=ACTOR,
            roll_id=six.built.roll.id,
            detail={"keep_all": False, "reject_all": False},
        )
        catalogue.set_roll_state(six.built.roll.id, RollState.APPROVED, actor=ACTOR)
    kept = (RAW_RENDERED, RAW_ONLY, RENDERED_ONLY, LIVE_PHOTO)
    expected = {**dict.fromkeys(kept, "kept"), **dict.fromkeys((VIDEO, OTHER), "not_kept")}

    def check() -> None:
        counts = six.roll()["counts"]
        assert (counts["kept"], counts["not_kept"], counts["deleted"]) == (4, 2, 0)
        shots = six.shots()
        assert {key: shot["outcome"] for key, shot in shots.items()} == expected
        assert shots[RAW_RENDERED]["decision"] == "keep"
        for key in (RAW_ONLY, RENDERED_ONLY, LIVE_PHOTO, VIDEO, OTHER):
            assert shots[key]["decision"] == "undecided"

    check()  # approved, and the promote that died has copied nothing yet

    with Catalogue.open(six.settings.catalogue_db) as catalogue:
        promote_roll(catalogue, six.settings, six.name)

    check()  # promoted: the same answer, now read from the files' stages
    in_outbox = tree(six.settings.outbox / six.name)
    in_outbox.pop("READY")
    assert in_outbox == six.files(*kept)


# --- the wire words -------------------------------------------------------------------------


def reject_words(value: Any, path: str = "$") -> list[str]:
    """Every place in a JSON value where a key or a string says "reject".

    The one exception is a path into the folder ``_rejected/``, whose name stays (ADR-0013).
    """
    found: list[str] = []
    if isinstance(value, dict):
        for key, inner in value.items():
            if "reject" in key.lower():
                found.append(f"{path}.{key} (key)")
            found += reject_words(inner, f"{path}.{key}")
    elif isinstance(value, list):
        for index, inner in enumerate(value):
            found += reject_words(inner, f"{path}[{index}]")
    elif (
        isinstance(value, str) and "reject" in value.lower() and not value.startswith("_rejected/")
    ):
        found.append(f"{path} = {value!r}")
    return found


def payloads_of(client: TestClient, settings: Settings) -> dict[str, Any]:
    """Every read of the roll the app makes: the list, the roll and each of its shots."""
    name = roll_of(settings).name
    paths = ["/api/rolls", f"/api/rolls/{name}"]
    paths += [f"/api/shots/{shot.id}" for shot in shots_of(settings)]
    found = {}
    for path in paths:
        response = client.get(path)
        assert response.status_code == 200, response.text
        found[path] = response.json()
    return found


def words_in(client: TestClient, settings: Settings) -> list[str]:
    return [
        f"{path}: {word}"
        for path, body in payloads_of(client, settings).items()
        for word in reject_words(body, "$")
    ]


def test_the_walk_finds_the_word_in_keys_and_values_and_passes_the_folder() -> None:
    """The helper the next tests lean on does find what it is for."""
    assert reject_words({"a": [{"Rejected": 1}], "b": "Suggested REJECT", "c": "_rejected/x"}) == [
        "$.a[0].Rejected (key)",
        "$.b = 'Suggested REJECT'",
    ]


def test_a_stored_suggested_reject_reads_as_skip(client: TestClient, dataset: Settings) -> None:
    roll = roll_of(dataset)
    with Catalogue.open(dataset.catalogue_db) as catalogue:
        stored = {
            result.shot_id: result.suggestion
            for group in catalogue.list_analysis_groups(roll.id)
            for result in group.shots
        }
    suggested = {
        shot_id for shot_id, suggestion in stored.items() if suggestion is Suggestion.REJECT
    }
    assert suggested

    listed = {shot["id"]: shot for shot in all_shots(client.get(f"/api/rolls/{roll.name}").json())}

    skips = {
        shot_id
        for shot_id, shot in listed.items()
        if shot["analysis"] is not None and shot["analysis"]["suggestion"] == "skip"
    }
    assert skips == suggested
    for shot_id in suggested:
        page = client.get(f"/api/shots/{shot_id}").json()["shot"]
        assert page["analysis"]["suggestion"] == "skip"


def test_no_payload_of_a_roll_under_review_says_reject(
    client: TestClient, dataset: Settings
) -> None:
    """With analysis, a keep, and a reject an earlier release stored."""
    first, second = (shot.id for shot in shots_of(dataset)[:2])
    keep_shots(client, dataset, [first])
    store_old_reject(dataset, second)

    assert words_in(client, dataset) == []


def test_no_payload_of_a_closed_roll_says_reject(client: TestClient, dataset: Settings) -> None:
    """Set aside, then deleted. The folder ``_rejected/`` is the one place the word stays."""
    name = roll_of(dataset).name
    finish_roll(dataset, name, not_kept=[shot.key for shot in shots_of(dataset)[:3]])

    roll = client.get(f"/api/rolls/{name}").json()["roll"]
    assert roll["set_aside"]["path"] == f"_rejected/{name}"
    assert words_in(client, dataset) == []

    assert delete_set_aside(dataset, name) > 0
    assert words_in(client, dataset) == []


@pytest.mark.parametrize("keep_nothing", [False, True])
def test_no_payload_of_an_approved_roll_says_reject(
    client: TestClient, dataset: Settings, keep_nothing: bool
) -> None:
    name = roll_of(dataset).name
    if not keep_nothing:
        keep_shots(client, dataset, [shot.id for shot in shots_of(dataset)[3:]])
    body = {"keep_nothing": keep_nothing}
    assert client.post(f"/api/rolls/{name}/approve", json=body).status_code == 200

    assert words_in(client, dataset) == []
