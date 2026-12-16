"""scripts/check_docs.py: links, anchors and status stamps in the Markdown docs."""

from __future__ import annotations

import subprocess
import sys
import textwrap
from pathlib import Path

import pytest

from scripts import check_docs as cd

REPO = Path(__file__).resolve().parents[2]
SCRIPT = REPO / "scripts" / "check_docs.py"

STAMP = (
    "**Status:** active. **Last updated:** 2026-12-01. **Last verified:** 2026-12-01 "
    "([tests](../tests/)). **Supersedes:** none."
)


def write(root: Path, name: str, text: str) -> Path:
    path = root / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(textwrap.dedent(text), encoding="utf-8")
    return path


def living_doc(root: Path, name: str, body: str = "", stamp: str = STAMP) -> Path:
    return write(root, f"docs/{name}", f"# A doc\n\n{stamp}\n\n{textwrap.dedent(body)}")


def make_repo(root: Path) -> Path:
    """A small repository that passes: every kind of link the gate reads, all resolving."""
    (root / "tests").mkdir(parents=True)
    write(root, "src/tool.py", "print('hello')\n")
    write(
        root,
        "README.md",
        """\
        # Project

        See [the guide](docs/guide.md), [its setup](docs/guide.md#2-set-it-up) and
        [the source](src/tool.py#L1). Jump to [goals](#goals). Mail [us](mailto:a@b.c) or
        read <https://example.com> and [the site](https://example.com/x#y).

        ## Goals
        """,
    )
    write(root, "CLAUDE.md", "# Agents\n\nRead [the guide](docs/guide.md).\n")
    living_doc(
        root,
        "guide.md",
        """\
        ## 1. What it does

        It does `things` and [one more](#3-the-faq-part-two).

        ## 2. Set it up

        ## 3. The `FAQ` (part two)!

        ## Notes

        ## Notes

        See [the second notes](#notes-1) and [the decision](adr/0001-a-decision.md).
        """,
    )
    write(
        root,
        "docs/adr/0001-a-decision.md",
        "# ADR-0001\n\n**Status:** accepted (2026-12-01). See [the guide](../guide.md#notes).\n",
    )
    write(
        root,
        "journal/261201-start.md",
        "# Start\n\nRead [the guide](../docs/guide.md#1-what-it-does).\n",
    )
    return root


def codes(root: Path) -> set[str]:
    return {failure.split()[0] for failure in cd.check(root)}


def run_gate(root: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(SCRIPT), str(root)], capture_output=True, text=True, check=False
    )


# --- the repository and the command ------------------------------------------------- #


def test_the_repository_passes_its_docs_gate() -> None:
    result = run_gate(REPO)
    assert result.returncode == 0, result.stdout + result.stderr


def test_a_clean_repository_passes(tmp_path: Path) -> None:
    root = make_repo(tmp_path)
    assert cd.check(root) == []
    result = run_gate(root)
    assert result.returncode == 0, result.stdout
    assert result.stdout.startswith("OK")


def test_a_failing_repository_exits_1_and_names_each_failure(tmp_path: Path) -> None:
    root = make_repo(tmp_path)
    write(root, "CLAUDE.md", "# Agents\n\nRead [the guide](docs/gone.md).\n")
    result = run_gate(root)
    assert result.returncode == 1
    assert "L1 CLAUDE.md:3" in result.stdout
    assert "docs/gone.md" in result.stdout


@pytest.mark.parametrize("args", [["a", "b"], ["--nope"]])
def test_bad_usage_exits_2(args: list[str]) -> None:
    result = subprocess.run(
        [sys.executable, str(SCRIPT), *args], capture_output=True, text=True, check=False
    )
    assert result.returncode == 2


def test_a_root_that_is_not_a_directory_exits_2(tmp_path: Path) -> None:
    assert run_gate(tmp_path / "missing").returncode == 2


# --- links ---------------------------------------------------------------------------- #


def test_a_link_to_a_missing_file_fails(tmp_path: Path) -> None:
    root = make_repo(tmp_path)
    living_doc(root, "other.md", "See [the old guide](old-guide.md).\n")
    failures = cd.check(root)
    assert [f.split()[0] for f in failures] == ["L1"]
    assert "docs/other.md:5" in failures[0]


def test_a_link_from_the_journal_is_checked(tmp_path: Path) -> None:
    root = make_repo(tmp_path)
    write(root, "journal/261202-next.md", "# Next\n\n[x](../docs/missing.md)\n")
    assert codes(root) == {"L1"}


def test_a_link_to_a_missing_directory_fails_and_an_existing_one_passes(tmp_path: Path) -> None:
    root = make_repo(tmp_path)
    living_doc(root, "other.md", "[tests](../tests/) and [gone](../gone/)\n")
    failures = cd.check(root)
    assert len(failures) == 1
    assert "../gone/" in failures[0]


def test_a_reference_definition_is_checked(tmp_path: Path) -> None:
    root = make_repo(tmp_path)
    living_doc(root, "other.md", "See [the guide][g].\n\n[g]: missing.md\n")
    assert codes(root) == {"L1"}


def test_a_percent_encoded_path_resolves(tmp_path: Path) -> None:
    root = make_repo(tmp_path)
    living_doc(root, "a file.md")
    living_doc(root, "other.md", "[spaced](a%20file.md#a-doc) and [angled](<a file.md>)\n")
    assert cd.check(root) == []


def test_links_inside_code_are_not_links(tmp_path: Path) -> None:
    root = make_repo(tmp_path)
    living_doc(
        root,
        "other.md",
        """\
        Inline: `[x](missing.md)` and ``[y](gone.md#z)``.

        ```markdown
        [x](missing.md)
        ## A heading in a fence
        ```

        ~~~
        [y](missing.md)
        ~~~
        """,
    )
    assert cd.check(root) == []


def test_a_heading_inside_a_fence_is_not_an_anchor(tmp_path: Path) -> None:
    root = make_repo(tmp_path)
    living_doc(
        root,
        "other.md",
        """\
        [x](#a-heading-in-a-fence)

        ```
        ## A heading in a fence
        ```
        """,
    )
    assert codes(root) == {"L2"}


def test_an_external_link_is_not_fetched(tmp_path: Path) -> None:
    root = make_repo(tmp_path)
    living_doc(
        root,
        "other.md",
        "[a](https://no.such.host.invalid/x.md#y) [b](http://x.invalid) [c](mailto:x@y.z)\n",
    )
    assert cd.check(root) == []


def test_a_link_outside_the_repository_only_needs_to_exist(tmp_path: Path) -> None:
    root = make_repo(tmp_path / "repo")
    write(tmp_path, "outside.md", "# Outside\n")
    living_doc(root, "other.md", "[ok](../../outside.md#no-such-heading) [bad](../../nope.md)\n")
    failures = cd.check(root)
    assert len(failures) == 1
    assert "nope.md" in failures[0]


def test_a_fragment_on_a_file_that_is_not_markdown_is_not_checked(tmp_path: Path) -> None:
    root = make_repo(tmp_path)
    living_doc(root, "other.md", "[line](../src/tool.py#L99)\n")
    assert cd.check(root) == []


# --- anchors --------------------------------------------------------------------------- #


def test_a_missing_anchor_in_the_same_file_fails(tmp_path: Path) -> None:
    root = make_repo(tmp_path)
    living_doc(root, "other.md", "## 1. Real\n\n[x](#1-not-real)\n")
    failures = cd.check(root)
    assert [f.split()[0] for f in failures] == ["L2"]
    assert "#1-not-real" in failures[0]


def test_a_missing_anchor_in_another_file_fails(tmp_path: Path) -> None:
    root = make_repo(tmp_path)
    living_doc(root, "other.md", "[x](guide.md#4-no-such-section)\n")
    assert codes(root) == {"L2"}


def test_an_anchor_is_case_sensitive_like_github(tmp_path: Path) -> None:
    root = make_repo(tmp_path)
    living_doc(root, "other.md", "[x](guide.md#2-Set-it-up)\n")
    assert codes(root) == {"L2"}


def test_a_third_duplicate_heading_needs_its_own_suffix(tmp_path: Path) -> None:
    root = make_repo(tmp_path)
    living_doc(root, "other.md", "## Notes\n\n## Notes\n\n[ok](#notes-1) [bad](#notes-2)\n")
    failures = cd.check(root)
    assert len(failures) == 1
    assert "#notes-2" in failures[0]


@pytest.mark.parametrize(
    ("heading", "slug"),
    [
        ("Goals", "goals"),
        ("3. Where the facts live", "3-where-the-facts-live"),
        ("3. The `FAQ` (part two)!", "3-the-faq-part-two"),
        ("Lightroom presets → LUTs", "lightroom-presets--luts"),
        ("Folder layout (one dataset)", "folder-layout-one-dataset"),
        ("snake_case and kebab-case", "snake_case-and-kebab-case"),
        ("**Bold** and [a link](x.md)", "bold-and-a-link"),
        ("§15 Ça marche", "15-ça-marche"),
    ],
)
def test_slug_follows_github(heading: str, slug: str) -> None:
    assert cd.slug(heading) == slug


def test_a_closing_hash_sequence_is_not_part_of_the_heading() -> None:
    assert cd.anchors("## Trailing hashes ##\n## C# notes\n") == {"trailing-hashes", "c-notes"}


def test_anchors_count_duplicates_in_order(tmp_path: Path) -> None:
    text = "# T\n\n## A\n\n### A\n\n## B\n\n## A\n"
    assert cd.anchors(text) == {"t", "a", "a-1", "b", "a-2"}


# --- stamps ---------------------------------------------------------------------------- #


def test_a_living_doc_without_a_stamp_fails(tmp_path: Path) -> None:
    root = make_repo(tmp_path)
    write(root, "docs/other.md", "# Other\n\nNo stamp here.\n")
    failures = cd.check(root)
    assert [f.split()[0] for f in failures] == ["S1"]
    assert "docs/other.md" in failures[0]


def test_adr_journal_and_archive_need_no_stamp(tmp_path: Path) -> None:
    root = make_repo(tmp_path)
    write(root, "docs/archive/old.md", "# Old\n")
    write(root, "docs/adr/0002-another.md", "# ADR-0002\n")
    write(root, "journal/261203-day.md", "# Day\n")
    assert cd.check(root) == []


@pytest.mark.parametrize(
    "stamp",
    [
        STAMP.replace("**Last updated:** 2026-12-01", "**Last updated:** banana"),
        STAMP.replace("**Last updated:** 2026-12-01", "**Last updated:** 2026-13-40"),
        STAMP.replace("**Last updated:** 2026-12-01", "**Last updated:** 1 December 2026"),
        STAMP.replace("**Last updated:** 2026-12-01. ", ""),
        STAMP.replace("**Last verified:** 2026-12-01", "**Last verified:** banana"),
        STAMP.replace("**Last verified:** 2026-12-01", "**Last verified:** not yet"),
        STAMP.replace("**Last verified:** 2026-12-01 ", ""),
    ],
    ids=[
        "updated-word",
        "updated-no-such-day",
        "updated-wrong-format",
        "updated-missing",
        "verified-word",
        "verified-not-yet",
        "verified-missing",
    ],
)
def test_a_date_that_does_not_parse_fails(tmp_path: Path, stamp: str) -> None:
    root = make_repo(tmp_path)
    living_doc(root, "other.md", stamp=stamp)
    assert codes(root) == {"S2"}


@pytest.mark.parametrize("field", ["Last updated", "Last verified"])
def test_a_date_in_the_future_fails(tmp_path: Path, field: str) -> None:
    root = make_repo(tmp_path)
    living_doc(
        root,
        "other.md",
        stamp=STAMP.replace(f"**{field}:** 2026-12-01", f"**{field}:** 2999-01-01"),
    )
    failures = cd.check(root)
    assert [f.split()[0] for f in failures] == ["S3"]
    assert field in failures[0]


def test_today_is_not_in_the_future(tmp_path: Path) -> None:
    root = make_repo(tmp_path)
    today = cd.latest_today().isoformat()
    living_doc(root, "other.md", stamp=STAMP.replace("2026-12-01", today))
    assert cd.check(root) == []


def test_a_stamp_over_the_budget_fails(tmp_path: Path) -> None:
    root = make_repo(tmp_path)
    stamp = STAMP.replace("**Supersedes:**", "x" * cd.STAMP_BUDGET + " **Supersedes:**")
    living_doc(root, "other.md", stamp=stamp)
    failures = cd.check(root)
    assert [f.split()[0] for f in failures] == ["S4"]
    assert str(cd.STAMP_BUDGET) in failures[0]


def test_a_stamp_at_the_budget_passes(tmp_path: Path) -> None:
    root = make_repo(tmp_path)
    padding = "x" * (cd.STAMP_BUDGET - len(STAMP) - 1)
    stamp = STAMP + " " + padding
    assert len(stamp) == cd.STAMP_BUDGET
    living_doc(root, "other.md", stamp=stamp)
    assert cd.check(root) == []


def test_soft_wrapping_does_not_dodge_the_budget(tmp_path: Path) -> None:
    root = make_repo(tmp_path)
    half = "y" * (cd.STAMP_BUDGET // 2)
    living_doc(root, "other.md", stamp=f"{STAMP}\n{half}\n{half}")
    assert codes(root) == {"S4"}


def test_a_blank_line_ends_the_stamp(tmp_path: Path) -> None:
    root = make_repo(tmp_path)
    living_doc(root, "other.md", body="z" * (2 * cd.STAMP_BUDGET) + "\n")
    assert cd.check(root) == []


def test_the_budget_is_not_raised_past_the_largest_stamp_when_it_landed() -> None:
    # Set on 2026-12-16 at the largest stamp then in docs/ (697 characters), rounded up to the
    # next 100. Ratchet it down, never up: an oversize stamp moves its prose elsewhere.
    assert cd.STAMP_BUDGET <= 700
