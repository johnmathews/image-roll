#!/usr/bin/env python3
"""Gate: the docs' links, anchors and status stamps hold.

A moved file, a renamed heading or a stale stamp fails nothing on its own, and a reader who
follows a dead link or trusts a wrong date is misled. This gate reads the Markdown in
README.md, CLAUDE.md, docs/**/*.md and journal/*.md and fails on:

  L1  a relative link whose file or directory does not exist
  L2  a #anchor that matches no heading in the Markdown file it points into (GitHub's slugs)
  S1  a living doc in docs/*.md with no **Status:** paragraph
  S2  a stamp whose **Last updated:** or **Last verified:** date is missing or is not YYYY-MM-DD
  S3  a stamp date in the future
  S4  a stamp paragraph longer than STAMP_BUDGET characters

What it reads:

- Inline links and images, `[text](target)`, and reference definitions, `[ref]: target`.
  Links inside fenced code blocks and inline code are not links. A target with a scheme
  (https:, mailto:) is never fetched. A target outside the repository, or one that is not a
  Markdown file, only has to exist: its anchor is not checked.
- Living docs are the files directly in docs/. docs/adr/ (point in time, with its own gate),
  docs/archive/ and journal/ carry no stamp. The stamp paragraph is the contiguous non-blank
  lines from the **Status:** line, so soft-wrapping cannot dodge the budget.
- A date is in the future when it is later than today anywhere on earth (UTC+14), so a stamp
  written just after midnight in Europe passes in a CI runner on UTC.

The budget ratchets: it was set at the largest stamp when the gate landed, rounded up to the
next 100, and is lowered, never raised. A stamp over it moves its prose to the doc that owns it.

Usage:
    python3 scripts/check_docs.py [repo-root]

Exit status: 0 when every link, anchor and stamp holds, 1 when one does not, 2 on bad usage.
Standard library only.
"""

from __future__ import annotations

import re
import sys
import unicodedata
from collections.abc import Iterator
from datetime import UTC, date, datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import unquote

# The largest stamp on 2026-12-16 was 697 characters (docs/promote-upload.md).
STAMP_BUDGET = 700

_FENCE = re.compile(r"^\s*(`{3,}|~{3,})")
_CODE_SPAN = re.compile(r"(`+)(.+?)(?<!`)\1(?!`)")
_INLINE_TARGET = re.compile(r"\]\(\s*(<[^>\n]*>|[^\s)]+)")
_REFERENCE = re.compile(r"^ {0,3}\[[^\]]+\]:\s*(<[^>\n]*>|\S+)")
_HEADING = re.compile(r"^ {0,3}#{1,6}(?:[ \t]+(.*?))?[ \t]*$")
_CLOSING_HASHES = re.compile(r"(?:^|[ \t]+)#+$")
_LINK_TEXT = re.compile(r"!?\[([^\]]*)\]\([^)]*\)")
_TAG = re.compile(r"<[^>]+>")
_SCHEME = re.compile(r"^[A-Za-z][A-Za-z0-9+.-]*:|^//")
_ISO_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_DATE_FIELDS = ("Last updated", "Last verified")


def latest_today() -> date:
    """Today's date in the earliest time zone, so no stamp written today is in the future."""
    return datetime.now(UTC).astimezone(timezone(timedelta(hours=14))).date()


def slug(heading: str) -> str:
    """GitHub's anchor for a heading's text: links and markup reduced to their text,
    lowercased, every character but letters, digits, marks, hyphens, underscores and spaces
    dropped, and each space turned into a hyphen."""
    text = _TAG.sub("", _LINK_TEXT.sub(r"\1", heading)).lower()
    kept = (c for c in text if c in "-_ " or unicodedata.category(c)[0] in "LNM")
    return "".join(kept).replace(" ", "-")


def _lines_outside_fences(text: str) -> Iterator[tuple[int, str]]:
    """Each line that is not inside a fenced code block, with its 1-based number."""
    fence = ""
    for number, line in enumerate(text.splitlines(), start=1):
        if fence:
            stripped = line.strip()
            if stripped.startswith(fence) and set(stripped) == {fence[0]}:
                fence = ""
            continue
        if m := _FENCE.match(line):
            fence = m.group(1)
            continue
        yield number, line


def anchors(text: str) -> set[str]:
    """The anchors GitHub gives a document's headings; a repeated slug gets -1, -2..."""
    seen: dict[str, int] = {}
    found: set[str] = set()
    for _, line in _lines_outside_fences(text):
        m = _HEADING.match(line)
        if not m:
            continue
        base = slug(_CLOSING_HASHES.sub("", (m.group(1) or "").strip()))
        candidate = base
        while candidate in found:
            seen[base] = seen.get(base, 0) + 1
            candidate = f"{base}-{seen[base]}"
        found.add(candidate)
    return found


def _targets(text: str) -> Iterator[tuple[int, str]]:
    for number, line in _lines_outside_fences(text):
        prose = _CODE_SPAN.sub(" ", line)
        for inline in _INLINE_TARGET.finditer(prose):
            yield number, inline.group(1)
        if reference := _REFERENCE.match(prose):
            yield number, reference.group(1)


def _markdown_files(root: Path) -> list[Path]:
    files = [root / name for name in ("README.md", "CLAUDE.md") if (root / name).is_file()]
    files += sorted((root / "docs").rglob("*.md"))
    files += sorted((root / "journal").glob("*.md"))
    return files


def _is_within(path: Path, root: Path) -> bool:
    return path == root or root in path.parents


def check_links(root: Path) -> list[str]:
    """L1 and L2 for every link in the Markdown files the gate reads."""
    root = root.resolve()
    cache: dict[Path, set[str]] = {}

    def anchors_of(path: Path) -> set[str]:
        if path not in cache:
            cache[path] = anchors(path.read_text(encoding="utf-8"))
        return cache[path]

    failures: list[str] = []
    for source in _markdown_files(root):
        source = source.resolve()
        rel = source.relative_to(root).as_posix()
        for number, raw in _targets(source.read_text(encoding="utf-8")):
            target = raw[1:-1] if raw.startswith("<") else raw
            if _SCHEME.match(target):
                continue
            path_part, _, fragment = target.partition("#")
            path_part = unquote(path_part.partition("?")[0])
            if not path_part:
                destination = source
            elif path_part.startswith("/"):
                destination = root / path_part.lstrip("/")
            else:
                destination = source.parent / path_part
            destination = Path(
                *(destination.parts if destination.is_absolute() else (root, destination))
            )
            if not destination.exists():
                failures.append(
                    f"L1 {rel}:{number} links to {target}, which does not exist; "
                    "point it at the file's current path or drop the link"
                )
                continue
            fragment = unquote(fragment)
            destination = destination.resolve()
            if (
                fragment
                and destination.is_file()
                and destination.suffix.lower() == ".md"
                and _is_within(destination, root)
                and fragment not in anchors_of(destination)
            ):
                where = destination.relative_to(root).as_posix()
                failures.append(
                    f"L2 {rel}:{number} links to #{fragment}, which is no heading in {where}; "
                    "use the heading's slug (lowercase, punctuation dropped, spaces to hyphens)"
                )
    return failures


def _stamp(text: str) -> str | None:
    """The stamp paragraph: the contiguous non-blank lines from the **Status:** line."""
    lines = text.splitlines()
    for number, line in _lines_outside_fences(text):
        if line.startswith("**Status:**"):
            paragraph: list[str] = []
            for following in lines[number - 1 :]:
                if not following.strip():
                    break
                paragraph.append(following)
            return "\n".join(paragraph)
    return None


def _stamp_date(stamp: str, field: str) -> date | str:
    """The field's date, or why there is none."""
    m = re.search(rf"\*\*{field}:\*\*\s*(\S*)", stamp)
    if not m:
        return f"has no **{field}:** date"
    token = m.group(1).rstrip(".,;:)")
    if _ISO_DATE.match(token):
        try:
            return date.fromisoformat(token)
        except ValueError:
            pass
    return f"**{field}:** {token or '(empty)'} is not a date in the form YYYY-MM-DD"


def check_stamps(root: Path, today: date | None = None) -> list[str]:
    """S1 to S4 for every living doc directly in docs/."""
    today = today or latest_today()
    failures: list[str] = []
    for doc in sorted((root / "docs").glob("*.md")):
        rel = doc.relative_to(root).as_posix()
        stamp = _stamp(doc.read_text(encoding="utf-8"))
        if stamp is None:
            failures.append(
                f"S1 {rel} has no **Status:** paragraph; add the stamp under its title "
                "(docs/development.md says what it holds)"
            )
            continue
        for field in _DATE_FIELDS:
            value = _stamp_date(stamp, field)
            if isinstance(value, str):
                failures.append(f"S2 {rel}: the stamp {value}")
            elif value > today:
                failures.append(
                    f"S3 {rel}: **{field}:** {value.isoformat()} is in the future; "
                    "date the stamp when the change was made"
                )
        if len(stamp) > STAMP_BUDGET:
            failures.append(
                f"S4 {rel}: the stamp is {len(stamp)} characters, over the budget of "
                f"{STAMP_BUDGET}; move the narrative to the doc's body or the journal and "
                "link it, never raise the budget"
            )
    return failures


def check(root: Path) -> list[str]:
    """Every failure, one line each, prefixed with its code."""
    return check_links(root) + check_stamps(root)


def main(argv: list[str]) -> int:
    args = argv[1:]
    if len(args) > 1 or (args and args[0].startswith("-")):
        print("usage: check_docs.py [repo-root]", file=sys.stderr)
        return 2
    root = Path(args[0] if args else ".")
    if not root.is_dir():
        print(f"check_docs.py: {root} is not a directory", file=sys.stderr)
        return 2
    failures = check(root)
    for failure in failures:
        print(failure)
    if failures:
        print(f"\nFAIL: {len(failures)} link, anchor or stamp problem(s) in the docs")
        return 1
    print("OK: every link, anchor and stamp in the docs holds")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
