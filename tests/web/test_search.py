"""Search: ``/api/search/shots``, ``/docs`` and ``/ask`` (``docs/api.md`` §4.12 to §4.14)."""

from __future__ import annotations

import asyncio
import json
import logging
import time
from collections.abc import Callable, Iterator
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlsplit

import pytest
from fastapi.testclient import TestClient
from starlette.types import Message

from image_roll.catalogue.analysis_models import (
    AnalysisGroupDraft,
    GroupKind,
    ShotAnalysisDraft,
    SignalValue,
    Suggestion,
)
from image_roll.catalogue.models import ShotShape
from image_roll.catalogue.store import Catalogue
from image_roll.config import Settings
from image_roll.errors import ConfigError
from image_roll.search import shots as shot_search
from image_roll.web import edits
from image_roll.web.app import create_app
from tests.demo import support as demo_support
from tests.ingest.support import closed_port_url, finish_roll
from tests.lut.colours import lut_of
from tests.presets.luts import leave_lut
from tests.search.fake_docs import LINK_BASE, TOKEN, FakeDocs, event, fake_docs_server, row
from tests.web.support import (
    BASE_URL,
    Json,
    add_plain_roll,
    all_shots,
    error_of,
    keep_shots,
    logged_in,
    roll_of,
    shots_of,
)
from tests.web.test_edited import pictures_in, raw_ready, until
from tests.web.test_edits import NOTHING, SHAPE, saved, shot_with

#: What joins the headings of a section path.
ARROW = " \N{SINGLE RIGHT-POINTING ANGLE QUOTATION MARK} "
BLURRY = ["DEMO0005", "DEMO0014", "DEMO0013", "DEMO0023", "DEMO0024", "DEMO0033", "DEMO0040"]
SOFT = ["DEMO0006", "DEMO0020", "DEMO0028", "DEMO0031", "DEMO0039"]
#: DEMO0029 is the near-identical twin of DEMO0001, with a little more fine detail. On the
#: roll's sharpness scale (ADR-0025) that small difference outranks capture order. A shot alone
#: in its group is no result: the sheet has no tag on it.
PICKS = [
    "DEMO0029",
    "DEMO0003",
    "DEMO0007",
    "DEMO0010",
    "DEMO0015",
    "DEMO0021",
    "DEMO0026",
    "DEMO0032",
    "DEMO0038",
]


def found(client: TestClient, q: str, roll: str | None = None) -> Json:
    params = {"q": q} if roll is None else {"q": q, "roll": roll}
    response = client.get("/api/search/shots", params=params)
    assert response.status_code == 200, response.text
    body: Json = response.json()
    return body


def names(body: Json) -> list[str]:
    return [shot["name"] for shot in body["shots"]]


def with_docs(settings: Settings, fake: FakeDocs) -> Settings:
    return replace(settings, docs_server=fake.url, docs_token=TOKEN, docs_link_base=LINK_BASE)


# --- shots ------------------------------------------------------------------------------


def test_a_file_name_finds_its_shot(reader: TestClient, shared: Settings) -> None:
    roll = roll_of(shared).name

    assert names(found(reader, "DEMO0005", roll)) == ["DEMO0005"]
    assert names(found(reader, "img_0001.mov", roll)) == ["IMG_0001"]
    assert names(found(reader, "index.bin", roll)) == ["INDEX"]


def test_a_shot_row_says_where_it_is_and_what_it_shows(
    reader: TestClient, shared: Settings
) -> None:
    roll = roll_of(shared).name
    (shot,) = [each for each in shots_of(shared) if each.key.endswith("DEMO0005")]
    sheet = reader.get(f"/api/rolls/{roll}").json()
    (group,) = [g for g in sheet["groups"] if any(s["id"] == shot.id for s in g["shots"])]

    body = found(reader, "demo0005", roll)

    assert body == {
        "query": "demo0005",
        "matched": None,
        "roll": roll,
        "count": 1,
        "other_rolls": 0,
        "shots": [
            {
                "id": shot.id,
                "roll": roll,
                "key": "DCIM/100DEMO/DEMO0005",
                "name": "DEMO0005",
                "frame": 5,
                "shape": "raw+rendered",
                "capture_time": "2026-12-11T13:35:01.800000",
                "make": shot.make,
                "model": shot.model,
                "group": {
                    "id": group["id"],
                    "position": group["position"],
                    "size": len(group["shots"]),
                },
                "reasons": ["Blurry"],
                "suggestion": "skip",
                "decision": "undecided",
                "viewed": False,
                "outcome": None,
                "state": "not_viewed",
                "thumb_url": f"/api/shots/{shot.id}/preview?size=thumb",
                "edited_pictures": None,
            }
        ],
    }


def test_suggested_finds_the_tip_of_each_group_with_a_choice_to_make(
    reader: TestClient, shared: Settings
) -> None:
    roll = roll_of(shared).name
    groups = reader.get(f"/api/rolls/{roll}").json()["groups"]
    alone = {g["pick_shot_id"] for g in groups if g["pick_shot_id"] and len(g["shots"]) == 1}
    tips = {g["pick_shot_id"] for g in groups if g["pick_shot_id"] and len(g["shots"]) > 1}
    assert alone and tips

    for typed in ("suggested", "pick"):
        body = found(reader, typed, roll)

        assert body["matched"] == "Suggested"
        assert {shot["id"] for shot in body["shots"]} == tips
        assert all(shot["group"]["size"] > 1 for shot in body["shots"])


def test_a_capture_date_finds_the_shots_taken_that_day(
    reader: TestClient, shared: Settings
) -> None:
    roll = roll_of(shared).name

    on_the_day = found(reader, "2026-12-11", roll)
    in_the_minute = found(reader, "2026-12-11 14:05", roll)

    assert on_the_day["count"] == len(shots_of(shared)) - 1  # INDEX.BIN has no capture time
    assert "INDEX" not in names(on_the_day)
    assert names(in_the_minute) == ["DEMO0026", "DEMO0027", "DEMO0028"]


def test_a_time_of_day_finds_the_shots_taken_then(reader: TestClient, shared: Settings) -> None:
    roll = roll_of(shared).name

    assert sorted(names(found(reader, "13:45", roll))) == [f"DEMO00{n}" for n in range(10, 15)]
    assert found(reader, "9:05", roll)["count"] == 0


def test_a_camera_finds_its_shots_with_or_without_the_spaces(
    reader: TestClient, shared: Settings
) -> None:
    roll = roll_of(shared).name
    phone = sorted(s.key.rsplit("/", 1)[-1] for s in shots_of(shared) if s.model == "Demo Phone")

    assert phone
    assert sorted(names(found(reader, "Demo Phone", roll))) == phone
    assert sorted(names(found(reader, "demophone", roll))) == phone


def test_a_reason_finds_the_shots_whose_tile_shows_it(reader: TestClient, shared: Settings) -> None:
    roll = roll_of(shared).name

    blurry = found(reader, "Blurry", roll)
    soft = found(reader, "soft", roll)

    assert (blurry["matched"], names(blurry)) == ("Blurry", BLURRY)
    # A blurry shot's signals say Soft as well, and its tile leaves Soft out (analysis.md §5.1).
    assert (soft["matched"], names(soft)) == ("Soft", SOFT)
    assert names(found(reader, "highlights", roll)) == ["DEMO0016"]
    assert names(found(reader, "duplicate", roll)) == ["DEMO0025"]
    assert found(reader, "shadows crushed", roll) | {"shots": []} == {
        "query": "shadows crushed",
        "matched": "Shadows crushed",
        "roll": roll,
        "count": 0,
        "other_rolls": 0,
        "shots": [],
    }


def test_eyes_closed_finds_the_shots_whose_tile_says_so_with_or_without_a_count(
    client: TestClient, dataset: Settings
) -> None:
    plain = add_plain_roll(dataset, shots=3)
    with Catalogue.open(dataset.catalogue_db) as catalogue:
        files = {record.shot_id: record.id for record in catalogue.list_files(roll_id=plain.id)}
        one, several, none = sorted(files)

        def seen(shot_id: int, rank: int, *reasons: str) -> ShotAnalysisDraft:
            eyes = SignalValue("closed_eyes", value=0.8, score=0.2, reasons=reasons)
            return ShotAnalysisDraft(
                shot_id=shot_id,
                source_file_id=files[shot_id],
                dhash=f"{shot_id:016x}",
                proxy_digest=f"digest-{shot_id}",
                signals=(eyes,),
                rank=rank,
                score=50.0 - rank,
                suggestion=Suggestion.REJECT if reasons else Suggestion.PICK,
                suggestion_reason=reasons[0] if reasons else None,
            )

        catalogue.replace_roll_analysis(
            plain.id,
            [
                AnalysisGroupDraft(
                    GroupKind.BURST,
                    (
                        seen(none, 1),
                        seen(one, 2, "Eyes closed"),
                        seen(several, 3, "Eyes closed (2 of 5 faces)"),
                    ),
                )
            ],
        )

    for typed in ("Eyes closed", "closed eyes", "eyes"):
        body = found(client, typed, plain.name)
        assert (body["matched"], names(body)) == ("Eyes closed", ["PLAIN0001", "PLAIN0002"])
    assert [shot["reasons"] for shot in found(client, "eyes closed", plain.name)["shots"]] == [
        ["Eyes closed"],
        ["Eyes closed (2 of 5 faces)"],
    ]


def test_pick_and_video_find_the_suggested_picks_and_the_videos(
    reader: TestClient, shared: Settings
) -> None:
    roll = roll_of(shared).name

    assert names(found(reader, "pick", roll)) == PICKS
    assert sorted(names(found(reader, "videos", roll))) == ["DEMO0018", "DEMO0036"]
    videos = found(reader, "video", roll)["shots"]
    for shot in videos:
        assert (shot["shape"], shot["group"], shot["suggestion"]) == ("video", None, None)
    # The first video has a poster, the stand-in none.
    assert [shot["thumb_url"] is not None for shot in videos] == [True, False]


def test_a_state_finds_the_shots_in_it_while_the_roll_is_under_review(
    client: TestClient, dataset: Settings
) -> None:
    roll = roll_of(dataset).name
    every = len(shots_of(dataset))
    kept = [shot.id for shot in shots_of(dataset)[:3]]
    keep_shots(client, dataset, kept)

    assert sorted(shot["id"] for shot in found(client, "kept", roll)["shots"]) == sorted(kept)
    passed = [shot.id for shot in shots_of(dataset) if shot.viewed and shot.id not in kept]
    rejected = found(client, "Rejected", roll)
    assert (rejected["matched"], rejected["count"]) == ("Rejected", len(passed))
    assert sorted(shot["id"] for shot in rejected["shots"]) == sorted(passed)
    # The decision stays what it is.
    assert {(shot["state"], shot["decision"]) for shot in rejected["shots"]} == {
        ("rejected", "undecided")
    }
    unseen = found(client, "not  Viewed", roll)
    assert (unseen["matched"], unseen["count"]) == ("Not viewed", every - 3 - len(passed))
    assert {(shot["state"], shot["viewed"]) for shot in unseen["shots"]} == {("not_viewed", False)}
    # Both kinds that are not kept.
    both = found(client, "undecided", roll)
    assert (both["matched"], both["count"]) == ("Undecided", every - 3)
    assert {shot["state"] for shot in both["shots"]} == {"rejected", "not_viewed"}


@pytest.mark.parametrize("typed", ["viewed", "not", "not view", "not viewed yet", "not_viewed"])
def test_part_of_not_viewed_or_more_is_text_like_any_other(
    reader: TestClient, shared: Settings, typed: str
) -> None:
    body = found(reader, typed, roll_of(shared).name)
    assert (body["matched"], body["count"]) == (None, 0)


def test_rejected_finds_the_shots_an_approval_did_not_keep(
    client: TestClient, dataset: Settings
) -> None:
    roll = roll_of(dataset).name
    left = [shot.id for shot in shots_of(dataset)[:2]]
    assert not any(shot.viewed for shot in shots_of(dataset)[:2])
    keep_shots(client, dataset, [shot.id for shot in shots_of(dataset) if shot.id not in left])
    assert client.post(f"/api/rolls/{roll}/approve", json={}).status_code == 200

    rejected = found(client, "rejected", roll)

    assert sorted(shot["id"] for shot in rejected["shots"]) == sorted(left)
    assert {shot["outcome"] for shot in rejected["shots"]} == {"not_kept"}
    assert {shot["state"] for shot in rejected["shots"]} == {"rejected"}
    assert found(client, "not viewed", roll)["count"] == 0
    assert found(client, "undecided", roll)["count"] == 0
    assert found(client, "kept", roll)["count"] == len(shots_of(dataset)) - 2


def test_a_shot_set_aside_by_the_close_is_rejected_and_has_no_thumbnail(
    dataset: Settings,
) -> None:
    roll = roll_of(dataset).name
    finish_roll(dataset, roll, not_kept=["DCIM/100DEMO/DEMO0005"])

    with logged_in(create_app(dataset, static_dir=None)) as client:
        (shot,) = found(client, "rejected", roll)["shots"]

    assert (shot["name"], shot["outcome"], shot["state"]) == ("DEMO0005", "set_aside", "rejected")
    assert shot["thumb_url"] is None
    assert shot["edited_pictures"] is None


def test_a_shot_with_an_edit_has_the_pictures_it_has_on_the_sheet(
    client: TestClient, dataset: Settings
) -> None:
    """The same addresses, so a picture that the sheet has shown is there at once."""
    other = add_plain_roll(dataset)
    sheet = client.get(f"/api/rolls/{roll_of(dataset).name}").json()
    ready, waits = [shot["id"] for shot in all_shots(sheet) if shot["shape"] == "raw+rendered"][:2]
    saved(client, ready, SHAPE)
    saved(client, waits, {**NOTHING, "exposure": 10})  # reads a RAW that nobody prepared
    on_the_sheet = {
        shot["id"]: shot["edited_pictures"]
        for shot in all_shots(client.get(f"/api/rolls/{roll_of(dataset).name}").json())
    }
    assert on_the_sheet[ready]["problem"] is None
    assert on_the_sheet[waits]["quick"] is True

    rows = {shot["id"]: shot for shot in found(client, "undecided")["shots"]}

    assert {shot["roll"] for shot in rows.values()} == {other.name, roll_of(dataset).name}
    assert {id: row["edited_pictures"] for id, row in rows.items() if row["edited_pictures"]} == {
        ready: on_the_sheet[ready],
        waits: on_the_sheet[waits],
    }
    # The photo without its edit stays where it was.
    assert rows[ready]["thumb_url"] == f"/api/shots/{ready}/preview?size=thumb"


def test_a_shot_set_aside_or_without_a_picture_has_no_edited_one(
    client: TestClient, dataset: Settings
) -> None:
    raw_alone = shot_with(dataset, ShotShape.RAW, "dng")
    (dropped,) = [each.id for each in shots_of(dataset) if each.key.endswith("DEMO0005")]
    for shot in (raw_alone, dropped):
        saved(client, shot, SHAPE)
    finish_roll(dataset, roll_of(dataset).name, not_kept=["DCIM/100DEMO/DEMO0005"])

    rows = {shot["id"]: shot for shot in found(client, roll_of(dataset).name[:10])["shots"]}

    for shot in (raw_alone, dropped):
        assert (rows[shot]["thumb_url"], rows[shot]["edited_pictures"]) == (None, None)


def test_a_search_reads_the_edits_of_its_rows_alone_and_the_looks_and_luts_once(
    client: TestClient, dataset: Settings, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A search runs while the reader types, and the LUTs are on the dataset's disks."""
    leave_lut(dataset, "Warm", lut_of(3))
    roll = roll_of(dataset).name
    listed = [shot for shot in found(client, "demo00", roll)["shots"] if shot["thumb_url"]]
    with_raw = [shot["id"] for shot in listed if shot["shape"] == "raw+rendered"][:3]
    for shot in with_raw:
        raw_ready(dataset, shot, tmp_path)
        saved(client, shot, {**NOTHING, "preset": "Warm"})
    until("the pictures", lambda: len(pictures_in(dataset)) == 6)
    time.sleep(0.2)  # whoever made the last one looks once more
    asked = list[str]()

    def counted(owner: Any, name: str) -> None:
        real = getattr(owner, name)

        def count(*args: Any, **named: Any) -> Any:
            asked.append(name)
            return real(*args, **named)

        monkeypatch.setattr(owner, name, count)

    counted(edits, "look_up")
    counted(Catalogue, "preset_looks")
    counted(Catalogue, "list_files")
    rows = {shot["id"]: shot for shot in found(client, "demo00", roll)["shots"]}
    assert [rows[shot]["edited_pictures"]["problem"] for shot in with_raw] == [None] * 3
    assert sorted(asked) == ["list_files"] * 3 + ["look_up", "preset_looks"]

    asked.clear()
    monkeypatch.setattr(shot_search, "SHOWN", 0)
    assert found(client, "demo00", roll)["count"] == 40
    assert asked == []


def test_the_rows_come_in_the_contact_sheets_order(reader: TestClient, shared: Settings) -> None:
    roll = roll_of(shared).name
    sheet = [shot["name"] for shot in all_shots(reader.get(f"/api/rolls/{roll}").json())]

    listed = names(found(reader, "demo00", roll))

    assert listed == [name for name in sheet if name.startswith("DEMO00")]


def test_a_roll_scope_counts_the_matches_in_the_other_rolls(
    client: TestClient, dataset: Settings
) -> None:
    demo = roll_of(dataset).name
    plain = add_plain_roll(dataset).name

    in_demo = found(client, "plain", demo)
    everywhere = found(client, "plain")
    undecided = found(client, "undecided", demo)

    assert (in_demo["count"], in_demo["shots"], in_demo["other_rolls"]) == (0, [], 3)
    assert (everywhere["roll"], everywhere["count"], everywhere["other_rolls"]) == (None, 3, None)
    assert {shot["roll"] for shot in everywhere["shots"]} == {plain}
    assert undecided["count"] == len(shots_of(dataset))
    assert undecided["other_rolls"] == 3


def test_all_rolls_lists_the_newest_roll_first(client: TestClient, dataset: Settings) -> None:
    demo = roll_of(dataset).name
    plain = add_plain_roll(dataset).name

    rolls = [shot["roll"] for shot in found(client, "undecided")["shots"]]

    assert rolls == [plain] * 3 + [demo] * (len(rolls) - 3)


def test_only_the_first_200_rows_are_listed_and_the_count_counts_them_all(
    reader: TestClient, shared: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(shot_search, "SHOWN", 5)

    body = found(reader, "demo00", roll_of(shared).name)

    assert (body["count"], len(body["shots"])) == (40, 5)


def test_a_query_under_two_characters_finds_nothing(reader: TestClient, shared: Settings) -> None:
    body = found(reader, " d ", roll_of(shared).name)

    assert (body["count"], body["shots"], body["matched"]) == (0, [], None)


def test_an_unknown_roll_is_404_and_an_overlong_query_422(reader: TestClient) -> None:
    error_of(
        reader.get("/api/search/shots", params={"q": "demo", "roll": "nope"}), 404, "unknown_roll"
    )
    error_of(reader.get("/api/search/shots", params={"q": "x" * 201}), 422, "invalid_request")
    error_of(reader.get("/api/search/shots"), 422, "invalid_request")


# --- the documentation server is not set -------------------------------------------------


def test_without_a_documentation_server_docs_are_not_set_and_shots_still_found(
    reader: TestClient, shared: Settings
) -> None:
    docs = reader.get("/api/search/docs", params={"q": "blurry"})
    asked = reader.post("/api/search/ask", json={"question": "how is a shot scored"})

    assert docs.status_code == 200
    assert docs.json() == {"state": "not_set", "passages": []}
    error = error_of(asked, 409, "docs_server_not_set")
    assert "IMAGE_ROLL_DOCS_SERVER" in error["hint"]
    assert found(reader, "blurry", roll_of(shared).name)["count"] == len(BLURRY)


@pytest.mark.parametrize("missing", ["docs_server", "docs_token", "docs_link_base"])
def test_a_half_set_trio_refuses_to_start(shared: Settings, missing: str) -> None:
    values: dict[str, Any] = {
        "docs_server": "http://docs.invalid:8080",
        "docs_token": TOKEN,
        "docs_link_base": LINK_BASE,
    }
    values[missing] = None
    settings = replace(shared, **values)

    with pytest.raises(ConfigError) as raised:
        create_app(settings, static_dir=None)

    assert f"IMAGE_ROLL_{missing.upper()}" in str(raised.value)
    assert raised.value.hint


# --- against a fake documentation server ------------------------------------------------


@pytest.fixture
def docs_client(shared: Settings) -> Iterator[tuple[TestClient, FakeDocs]]:
    with (
        fake_docs_server() as fake,
        logged_in(create_app(with_docs(shared, fake), static_dir=None)) as client,
    ):
        yield client, fake


def assert_no_secret(fake: FakeDocs, *texts: str) -> None:
    """Neither the token nor the address is in a response or in the log."""
    for text in texts:
        assert TOKEN not in text
        assert fake.url.split("//", 1)[1] not in text


def test_docs_search_lists_the_passages_over_the_floor(
    docs_client: tuple[TestClient, FakeDocs], caplog: pytest.LogCaptureFixture
) -> None:
    client, fake = docs_client
    caplog.set_level(logging.DEBUG)
    fake.search_rows = [
        row("docs/analysis.md", 4.6, "[Analysis > 5. Scoring > 5.1 Blurry and Soft]\n\nBlurry."),
        row("docs/shots.md", -6.7, "[Shots > 2. Files]\n\nDSCF.", title="Shots"),
    ]

    response = client.get("/api/search/docs", params={"q": "blurry"})

    assert response.status_code == 200
    assert response.json() == {
        "state": "ok",
        "passages": [
            {
                "title": "Analysis",
                "section": f"5. Scoring{ARROW}5.1 Blurry and Soft",
                "path": "docs/analysis.md",
                "snippet": "Blurry.",
                "link": f"{LINK_BASE}/doc/image-roll%3Adocs%2Fanalysis.md#51-blurry-and-soft",
            }
        ],
    }
    assert_no_secret(fake, response.text, caplog.text)


@pytest.mark.parametrize("status", [302, 429])
def test_docs_search_that_is_refused_is_no_answer_with_no_secret(
    docs_client: tuple[TestClient, FakeDocs], caplog: pytest.LogCaptureFixture, status: int
) -> None:
    client, fake = docs_client
    fake.search_status = status
    caplog.set_level(logging.DEBUG)

    response = client.get("/api/search/docs", params={"q": "blurry"})

    assert response.json() == {"state": "no_answer", "passages": []}
    assert_no_secret(fake, response.text, caplog.text)


def test_docs_search_with_a_reply_nested_too_deeply_is_no_answer_not_an_error(
    docs_client: tuple[TestClient, FakeDocs],
) -> None:
    client, fake = docs_client
    fake.search_body = b"[" * 100_000 + b"]" * 100_000

    response = client.get("/api/search/docs", params={"q": "blurry"})

    assert response.status_code == 200
    assert response.json() == {"state": "no_answer", "passages": []}


def wait_until(done: Callable[[], bool]) -> None:
    deadline = time.monotonic() + 5
    while not done():
        assert time.monotonic() < deadline, "timed out"
        time.sleep(0.01)


def docs_search(client: TestClient, q: str, tab: str | None) -> Json:
    headers = {} if tab is None else {"X-Search-Tab": tab}
    response = client.get("/api/search/docs", params={"q": q}, headers=headers)
    assert response.status_code == 200, response.text
    body: Json = response.json()
    return body


def test_docs_searches_from_two_tabs_both_get_their_answers(
    docs_client: tuple[TestClient, FakeDocs],
) -> None:
    """Review M1: another tab's newer search never supersedes this tab's, which would leave
    its Docs empty for good. Searches of different tabs wait in turn, one at a time."""
    client, fake = docs_client
    fake.search_delay = 0.4
    fake.search_rows = [row("docs/analysis.md", 1.0, "[Analysis]\n\nSharpness.")]

    with ThreadPoolExecutor(max_workers=3) as pool:
        first = pool.submit(docs_search, client, "shar", "tab-1")
        wait_until(lambda: len(fake.requests("/api/search")) == 1)
        mine = pool.submit(docs_search, client, "sharpness", "tab-1")
        time.sleep(0.15)
        other = pool.submit(docs_search, client, "blurry", "f3a9-other-tab")
        results = [each.result(timeout=5)["state"] for each in (first, mine, other)]

    assert results == ["ok", "ok", "ok"]
    sent = [parse_qs(urlsplit(seen.path).query)["q"] for seen in fake.requests("/api/search")]
    assert sent == [["shar"], ["sharpness"], ["blurry"]]
    assert fake.search_most == 1


def test_docs_searches_without_a_usable_tab_id_share_one(
    docs_client: tuple[TestClient, FakeDocs],
) -> None:
    client, fake = docs_client
    fake.search_delay = 0.4

    with ThreadPoolExecutor(max_workers=3) as pool:
        first = pool.submit(docs_search, client, "shar", None)
        wait_until(lambda: len(fake.requests("/api/search")) == 1)
        older = pool.submit(docs_search, client, "sharp", "not a tab id")
        time.sleep(0.15)
        newer = pool.submit(docs_search, client, "sharpness", None)
        assert older.result(timeout=5)["state"] == "superseded"
        assert [first.result(timeout=5)["state"], newer.result(timeout=5)["state"]] == [
            "ok",
            "ok",
        ]


def test_docs_search_sends_one_at_a_time_and_a_superseded_one_answers_superseded(
    docs_client: tuple[TestClient, FakeDocs],
) -> None:
    """Typing sends a search per pause: one goes to the documentation server, the newest
    waits, and one still waiting when a newer comes is never sent (docs/api.md §4.15 item 7)."""
    client, fake = docs_client
    fake.search_delay = 0.6
    fake.search_rows = [row("docs/analysis.md", 1.0, "[Analysis]\n\nSharpness.")]

    def search(q: str) -> Json:
        return docs_search(client, q, "tab-1")

    with ThreadPoolExecutor(max_workers=3) as pool:
        first = pool.submit(search, "shar")
        wait_until(lambda: len(fake.requests("/api/search")) == 1)
        second = pool.submit(search, "sharpn")
        time.sleep(0.15)
        third = pool.submit(search, "sharpness")
        assert second.result(timeout=5) == {"state": "superseded", "passages": []}
        assert not first.done()
        assert first.result(timeout=5)["state"] == "ok"
        assert third.result(timeout=5)["state"] == "ok"

    sent = [parse_qs(urlsplit(seen.path).query)["q"] for seen in fake.requests("/api/search")]
    assert sent == [["shar"], ["sharpness"]]
    assert fake.search_most == 1


def test_a_docs_search_whose_browser_has_gone_by_its_turn_is_never_sent(
    demo: Settings, tmp_path: Any
) -> None:
    """Driven through ASGI by hand, so the second browser can leave while it waits."""
    settings = demo_support.copy_of(demo, tmp_path / "photos")
    with fake_docs_server() as fake:
        fake.search_delay = 0.4
        app = create_app(with_docs(settings, fake), static_dir=None)
        answers: dict[str, list[Message]] = {"first": [], "second": []}

        def scope_of(q: str) -> dict[str, Any]:
            return {
                "type": "http",
                "asgi": {"version": "3.0", "spec_version": "2.4"},
                "http_version": "1.1",
                "method": "GET",
                "scheme": "http",
                "path": "/api/search/docs",
                "raw_path": b"/api/search/docs",
                "query_string": f"q={q}".encode(),
                "root_path": "",
                "headers": [(b"host", BASE_URL.split("//", 1)[1].encode())],
                "client": ("127.0.0.1", 50000),
                "server": ("127.0.0.1", 8420),
            }

        def browser(name: str, *, leaves: bool) -> tuple[Any, Any]:
            asked = False

            async def receive() -> Message:
                nonlocal asked
                if not asked:
                    asked = True
                    return {"type": "http.request", "body": b"", "more_body": False}
                if leaves:
                    return {"type": "http.disconnect"}
                await asyncio.Event().wait()  # stays until the answer is sent
                return {"type": "http.disconnect"}

            async def send(message: Message) -> None:
                answers[name].append(message)

            return receive, send

        async def scenario() -> None:
            first = asyncio.create_task(app(scope_of("shar"), *browser("first", leaves=False)))
            while not fake.requests("/api/search"):
                await asyncio.sleep(0.01)
            second = app(scope_of("sharpness"), *browser("second", leaves=True))
            await asyncio.wait_for(second, timeout=5)
            await asyncio.wait_for(first, timeout=5)

        asyncio.run(scenario())

    def body(name: str) -> Json:
        data = b"".join(
            m.get("body", b"") for m in answers[name] if m["type"] == "http.response.body"
        )
        parsed: Json = json.loads(data)
        return parsed

    assert body("first")["state"] == "ok"
    assert body("second") == {"state": "superseded", "passages": []}
    (seen,) = fake.requests("/api/search")
    assert parse_qs(urlsplit(seen.path).query)["q"] == ["shar"]


def test_ask_streams_progress_then_the_answer(
    docs_client: tuple[TestClient, FakeDocs], caplog: pytest.LogCaptureFixture
) -> None:
    client, fake = docs_client
    caplog.set_level(logging.DEBUG)
    fake.chat_events = [
        event("status", {"status": "thinking"}),
        event(
            "tool_call",
            {
                "index": 0,
                "tool": "get_document",
                "input": {"doc_id": "image-roll:docs/analysis.md"},
            },
        ),
        event("reply", {"reply": "From the preview.", "conversation_id": "c-1"}),
    ]

    response = client.post("/api/search/ask", json={"question": "how is sharpness computed"})

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/event-stream")
    assert response.headers["cache-control"] == "no-store"
    assert response.text == (
        'event: status\ndata: {"step":"thinking"}\n\n'
        'event: status\ndata: {"step":"reading","source":"image-roll",'
        '"path":"docs/analysis.md"}\n\n'
        'event: answer\ndata: {"answer":"From the preview.","sources":[{"source":"image-roll",'
        f'"path":"docs/analysis.md","link":"{LINK_BASE}/doc/image-roll%3Adocs%2Fanalysis.md"}}]}}\n\n'
    )
    (seen,) = fake.requests("/api/chat/stream")
    assert (seen.scope, "authorization" in seen.headers) == ("public", False)
    assert_no_secret(fake, response.text, caplog.text)


def test_ask_with_a_lone_surrogate_in_the_words_and_the_reply_still_streams_the_answer(
    docs_client: tuple[TestClient, FakeDocs],
) -> None:
    """Review L5: a lone surrogate made the event unencodable outside the relay's error
    handling, so the connection dropped with no event at all."""
    client, fake = docs_client
    fake.chat_events = [
        event("tool_call", {"index": 0, "tool": "search_docs", "input": {"query": "x \ud800"}}),
        event("reply", {"reply": "Caf\u00e9 \ud800.", "conversation_id": None}),
    ]

    response = client.post("/api/search/ask", json={"question": "how is sharpness computed"})

    assert response.status_code == 200
    assert response.text == (
        'event: status\ndata: {"step":"searching","words":"x \\ud800"}\n\n'
        'event: answer\ndata: {"answer":"Caf\\u00e9 \\ud800.","sources":[]}\n\n'
    )


def test_ask_that_is_refused_streams_no_answer_with_no_secret(
    docs_client: tuple[TestClient, FakeDocs],
) -> None:
    client, fake = docs_client
    fake.chat_status = 302

    response = client.post("/api/search/ask", json={"question": "how is sharpness computed"})

    assert response.status_code == 200
    assert response.text == 'event: error\ndata: {"state":"no_answer"}\n\n'
    assert_no_secret(fake, response.text)


def test_ask_whose_stream_cannot_be_read_ends_with_the_error_event(
    docs_client: tuple[TestClient, FakeDocs],
) -> None:
    client, fake = docs_client
    fake.chat_events = [
        event("status", {"status": "thinking"}),
        b"event: reply\r\ndata: " + b"[" * 100_000 + b"]" * 100_000 + b"\r\n\r\n",
    ]

    response = client.post("/api/search/ask", json={"question": "how is sharpness computed"})

    assert response.text == (
        'event: status\ndata: {"step":"thinking"}\n\nevent: error\ndata: {"state":"no_answer"}\n\n'
    )


@pytest.mark.parametrize(
    "body",
    [
        {"question": ""},
        {"question": "   "},
        {"question": "x" * 1001},
        {"question": 7},
        {},
        {"question": "a", "more": 1},
    ],
)
def test_ask_takes_one_question_of_up_to_1000_characters(
    docs_client: tuple[TestClient, FakeDocs], body: dict[str, Any]
) -> None:
    client, fake = docs_client

    error_of(client.post("/api/search/ask", json=body), 422, "invalid_request")
    assert fake.requests("/api/chat/stream") == []


# --- the check at startup ---------------------------------------------------------------


def wait_for_warning(caplog: pytest.LogCaptureFixture, fake: FakeDocs) -> list[str]:
    """The search module's warnings, once the check at startup has asked both questions."""
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:
        done = fake.requests("/api/session") and fake.requests("/health")
        found = [
            r.getMessage()
            for r in caplog.records
            if r.name == "image_roll.search" and r.levelno >= logging.WARNING
        ]
        if done and found:
            return found
        time.sleep(0.02)
    return []


def test_the_app_checks_the_documentation_server_at_startup(
    shared: Settings, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    with fake_docs_server() as fake:
        fake.public_sources = set()
        settings = replace(with_docs(shared, fake), docs_token="a-token-it-does-not-know")
        with logged_in(create_app(settings, static_dir=None)):
            found = wait_for_warning(caplog, fake)

    assert any("IMAGE_ROLL_DOCS_TOKEN" in line for line in found), found
    assert any("public: true" in line for line in found), found
    assert_no_secret(fake, caplog.text)
    assert "a-token-it-does-not-know" not in caplog.text


def test_a_documentation_server_out_of_reach_at_startup_does_not_stop_the_app(
    shared: Settings,
) -> None:
    settings = replace(
        shared,
        docs_server=closed_port_url().rsplit("/", 1)[0],
        docs_token=TOKEN,
        docs_link_base=LINK_BASE,
    )

    with logged_in(create_app(settings, static_dir=None)) as client:
        assert client.get("/api/health").status_code == 200


def test_when_the_browser_goes_the_answer_stops_reading_the_documentation_server(
    demo: Settings, tmp_path: Any
) -> None:
    """Driven through ASGI by hand: the test client reads a stream to its end."""
    settings = demo_support.copy_of(demo, tmp_path / "photos")
    with fake_docs_server() as fake:
        fake.chat_events = [event("status", {"status": "thinking"})]
        fake.chat_hold = True  # pings, and no answer, until the caller goes
        app = create_app(with_docs(settings, fake), static_dir=None)
        sent: list[Message] = []

        async def scenario() -> None:
            body = json.dumps({"question": "how is sharpness computed"}).encode()
            delivered = False
            gone = asyncio.Event()

            async def receive() -> Message:
                nonlocal delivered
                if not delivered:
                    delivered = True
                    return {"type": "http.request", "body": body, "more_body": False}
                await gone.wait()
                return {"type": "http.disconnect"}

            async def send(message: Message) -> None:
                sent.append(message)
                if b"thinking" in message.get("body", b""):
                    gone.set()  # the browser closes the panel once the first progress shows

            scope = {
                "type": "http",
                "asgi": {"version": "3.0", "spec_version": "2.4"},
                "http_version": "1.1",
                "method": "POST",
                "scheme": "http",
                "path": "/api/search/ask",
                "raw_path": b"/api/search/ask",
                "query_string": b"",
                "root_path": "",
                "headers": [
                    (b"host", BASE_URL.split("//", 1)[1].encode()),
                    (b"content-type", b"application/json"),
                    (b"content-length", str(len(body)).encode()),
                ],
                "client": ("127.0.0.1", 50000),
                "server": ("127.0.0.1", 8420),
            }
            await asyncio.wait_for(app(scope, receive, send), timeout=5)

        asyncio.run(scenario())

        assert fake.chat_closed.wait(timeout=5), "the upstream stream was left open"
    assert sent[0]["status"] == 200
    assert not any(b"answer" in message.get("body", b"") for message in sent)
