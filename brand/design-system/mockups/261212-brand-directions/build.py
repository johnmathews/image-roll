#!/usr/bin/env python3
"""Build this mockup into dist/, the folder that is rendered and published.

image-roll has no design system yet, so the design-system skill's `mockup.py build` has no
tokens.json to compile. This script does the same job for this one page: it copies the page,
its stylesheets, its script and its fonts into dist/, and writes dist/preview.html (the same
page, under the name render_mockup.mjs opens). It then checks the result: every file the page
names exists in dist/, and nothing names another host, because a published page loads only its
own files.

Usage: python3 build.py            # build dist/ and check it
       python3 build.py --check    # check an existing dist/ without rebuilding
"""

from __future__ import annotations

import re
import shutil
import sys
from pathlib import Path

HERE: Path = Path(__file__).resolve().parent
DIST: Path = HERE / "dist"
PAGE: str = "index.html"
FILES: tuple[str, ...] = ("directions.css", "sheet.css", "sheet.js")
REFERENCE = re.compile(r"""(?:href|src)="([^"#][^"]*)"|url\("([^")]+)"\)""")
REMOTE = re.compile(r"""(?:href|src)="(?:https?:)?//|url\(["']?(?:https?:)?//|@import""")


def build() -> Path:
    """Copy the page and everything it loads into a fresh dist/."""
    shutil.rmtree(DIST, ignore_errors=True)
    (DIST / "fonts").mkdir(parents=True)
    for name in (PAGE, *FILES):
        shutil.copy2(HERE / name, DIST / name)
    shutil.copy2(HERE / PAGE, DIST / "preview.html")
    for font in sorted((HERE / "fonts").glob("*.woff2")):
        shutil.copy2(font, DIST / "fonts" / font.name)
    return DIST


def problems(dist: Path) -> list[str]:
    """What would break the published page: a missing file, or a file on another host."""
    found: list[str] = []
    for name in (PAGE, "directions.css", "sheet.css"):
        source: Path = dist / name
        if not source.exists():
            found.append(f"{name}: missing from {dist}")
            continue
        text: str = source.read_text(encoding="utf-8")
        if REMOTE.search(text):
            found.append(f"{name}: names a file on another host")
        for match in REFERENCE.finditer(text):
            target: str = match.group(1) or match.group(2)
            if not (dist / target).is_file():
                found.append(f"{name}: {target} is not in {dist}")
    used: set[str] = set(re.findall(r"fonts/([\w.-]+\.woff2)", (dist / "directions.css").read_text(encoding="utf-8"))) \
        if (dist / "directions.css").exists() else set()
    for font in sorted((dist / "fonts").glob("*.woff2")):
        if font.name not in used:
            found.append(f"fonts/{font.name}: shipped but no @font-face uses it")
    if not (dist / PAGE).read_text(encoding="utf-8").lstrip().lower().startswith("<!doctype html>"):
        found.append(f"{PAGE}: must begin with <!DOCTYPE html> to be published")
    return found


def main(argv: list[str]) -> int:
    if argv not in ([], ["--check"]):
        print(__doc__.strip().split("Usage:")[1].rstrip(), file=sys.stderr)
        return 2
    dist: Path = DIST if argv else build()
    found: list[str] = problems(dist)
    for line in found:
        print(f"error: {line}", file=sys.stderr)
    if found:
        return 1
    print(dist)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
