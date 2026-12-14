"""A row of the documentation server's search becomes a passage (``docs/api.md`` §4.13)."""

from __future__ import annotations

import pytest

from image_roll.search.docs import NoAnswer, Passage, anchor_of, doc_link, flatten, passages_from
from tests.search.fake_docs import LINK_BASE, row

#: What joins the headings of a section path.
ARROW = " \N{SINGLE RIGHT-POINTING ANGLE QUOTATION MARK} "

#: The overlap the documentation server's chunker puts before a chunk: ``[...]`` and the
#: last 100 characters of the chunk before it.
TAIL = "x" * 91 + " the tail"
OVERLAP = "[...]" + TAIL + "\n\n"


def test_the_heading_path_becomes_the_section_without_the_title() -> None:
    (passage,) = passages_from(
        [
            row(
                "docs/analysis.md",
                1.2,
                "[Analysis > 5. Scoring and the tuning file > 5.1 Blurry and Soft]\n\n"
                "One sharpness score gives one word.",
            )
        ],
        LINK_BASE,
    )

    assert passage == Passage(
        title="Analysis",
        section=f"5. Scoring and the tuning file{ARROW}5.1 Blurry and Soft",
        path="docs/analysis.md",
        snippet="One sharpness score gives one word.",
        link=f"{LINK_BASE}/doc/image-roll%3Adocs%2Fanalysis.md#51-blurry-and-soft",
    )
    assert passage.as_json() == {
        "title": "Analysis",
        "section": f"5. Scoring and the tuning file{ARROW}5.1 Blurry and Soft",
        "path": "docs/analysis.md",
        "snippet": "One sharpness score gives one word.",
        "link": passage.link,
    }


def test_a_table_row_is_flattened_with_middle_dots_and_its_rule_is_dropped() -> None:
    (passage,) = passages_from(
        [
            row(
                "docs/analysis.md",
                0.4,
                "[Analysis > 4. Signals]\n\n| Signal | What it measures |\n| --- | :---: |\n"
                "| `sharpness` | the **variance** of the Laplacian |",
            )
        ],
        LINK_BASE,
    )

    assert passage.snippet == (
        "Signal · What it measures sharpness · the variance of the Laplacian"
    )


def test_the_overlap_from_the_chunk_before_is_left_out() -> None:
    assert len(TAIL) == 100
    (passage,) = passages_from(
        [
            row(
                "docs/shots.md",
                2.0,
                "[Shots > 3. Grouping]\n\n" + OVERLAP + "A shot is one moment.",
            )
        ],
        LINK_BASE,
    )

    assert passage.snippet == "A shot is one moment."


def test_a_snippet_cut_inside_the_overlap_shows_the_overlap_text() -> None:
    raw = "[Shots > 3. Grouping]\n\n[...]" + "word " * 60
    (passage,) = passages_from([row("docs/shots.md", 2.0, raw)], LINK_BASE)

    assert passage.snippet.startswith("word word")
    assert "[...]" not in passage.snippet


def test_a_snippet_the_server_cut_ends_on_a_whole_word_and_an_ellipsis() -> None:
    raw = "[Runbook > 4. Configure]\n\n" + "Set the three settings in the file. " * 10
    (passage,) = passages_from([row("docs/runbook.md", 3.0, raw, title="Runbook")], LINK_BASE)

    assert len(raw[:200]) == 200
    assert passage.snippet.endswith("…")
    assert passage.snippet[:-1] == passage.snippet[:-1].rstrip()
    assert passage.snippet[:-1].split()[-1] in {"Set", "the", "three", "settings", "in", "file."}


def test_a_doc_without_headings_has_no_section_and_no_anchor() -> None:
    (passage,) = passages_from(
        [row("docs/notes.md", 1.0, "The first day.", title="notes")], LINK_BASE
    )

    assert passage.section == ""
    assert passage.link == f"{LINK_BASE}/doc/image-roll%3Adocs%2Fnotes.md"


def test_passages_below_the_score_floor_are_left_out_and_the_order_is_kept() -> None:
    rows = [
        row("docs/a.md", 4.6, "[A > One]\n\nkept"),
        row("docs/b.md", -5.0, "[B > Two]\n\nkept at the floor"),
        row("docs/c.md", -5.01, "[C > Three]\n\nleft out"),
        row("docs/d.md", -10.6, "[D > Four]\n\nleft out"),
    ]

    assert [passage.path for passage in passages_from(rows, LINK_BASE)] == [
        "docs/a.md",
        "docs/b.md",
    ]


@pytest.mark.parametrize(
    "reply",
    [
        {"detail": "not a list"},
        ["not a row"],
        [{"doc_id": "image-roll:docs/a.md", "title": "A", "snippet": "x"}],
        [{**row("docs/a.md", 1.0, "x"), "score": "high"}],
        [{**row("docs/a.md", 1.0, "x"), "score": True}],
        [{**row("docs/a.md", 1.0, "x"), "doc_id": None}],
    ],
)
def test_a_reply_that_is_not_a_list_of_passages_is_no_answer(reply: object) -> None:
    with pytest.raises(NoAnswer):
        passages_from(reply, LINK_BASE)


@pytest.mark.parametrize(
    ("heading", "anchor"),
    [
        ("5.1 Blurry and Soft", "51-blurry-and-soft"),
        ("`image_roll.search` and *the* **server**", "image-rollsearch-and-the-server"),
        ("[Links](https://example.com/x) in a heading", "links-in-a-heading"),
        ("  Café — résumé  ", "caf-rsum"),
        ("snake_case words", "snake-case-words"),
        ("???", "section"),
    ],
)
def test_an_anchor_is_made_as_the_documentation_web_app_makes_it(heading: str, anchor: str) -> None:
    assert anchor_of(heading) == anchor


def test_a_doc_link_is_url_encoded_as_encode_uri_component_does() -> None:
    assert doc_link(LINK_BASE, "image-roll:docs/adr/0017 (draft)!.md", None) == (
        f"{LINK_BASE}/doc/image-roll%3Adocs%2Fadr%2F0017%20(draft)!.md"
    )
    assert doc_link(LINK_BASE, "image-roll:docs/api.md", "1-how") == (
        f"{LINK_BASE}/doc/image-roll%3Adocs%2Fapi.md#1-how"
    )


def test_the_anchor_is_that_of_the_third_heading_at_most() -> None:
    (passage,) = passages_from(
        [
            row(
                "docs/api.md",
                1.0,
                "[Review API > 4. Endpoints > 4.12 Search > Scope]\n\nWith a roll.",
                title="Review API",
            )
        ],
        LINK_BASE,
    )

    assert passage.link.endswith("#412-search")
    assert passage.section == f"4. Endpoints{ARROW}4.12 Search{ARROW}Scope"


def test_flatten_drops_markdown_marks_and_keeps_the_words() -> None:
    text = (
        "## A heading\n\n- **Bold** and _italic_ and `code`\n1. a [link](https://x.y/z)\n"
        "> quoted <kbd>/</kbd>\n```bash\nuv run pytest\n```\n"
    )

    assert flatten(text) == ("A heading Bold and italic and code 1. a link quoted / uv run pytest")


def test_a_row_without_a_file_path_takes_the_path_from_the_doc_id() -> None:
    bare = {
        key: value for key, value in row("docs/api.md", 1.0, "Text.").items() if key != "file_path"
    }

    (passage,) = passages_from([bare], LINK_BASE)

    assert passage.path == "docs/api.md"
