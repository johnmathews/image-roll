#!/usr/bin/env python3
"""Report which pinned tools are behind their latest stable release.

Dependabot cannot read a few of the pins in this repository: the immich-go version with its
checksums, the exiftool tag with its commit, and the Playwright image tag. This script reads
every pin from where it lives, asks each tool's public source for its latest stable release, and
prints one line per pin. A pre-release (a release candidate, a beta, anything with a suffix or
marked as one by its source) never counts as the latest.

Exit status: 0 when every pin is current, 1 when a pin is behind, 2 when a pin could not be read
or compared (an unparseable pin, a missing pin, a failed fetch). An error is never a pass.

Usage:
    python3 scripts/check_tool_versions.py [repo-root]
    python3 scripts/check_tool_versions.py --selftest

Requests to GitHub use the GITHUB_TOKEN environment variable when it is set. Standard library
only.
"""

from __future__ import annotations

import json
import os
import re
import sys
import tempfile
import urllib.request
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path

Fetch = Callable[[str], str]
Version = tuple[int, int, int]

IMMICH_GO_URL = "https://api.github.com/repos/simulot/immich-go/releases?per_page=100"
UV_URL = "https://api.github.com/repos/astral-sh/uv/releases?per_page=100"
EXIFTOOL_URL = "https://exiftool.org/ver.txt"
NODE_URL = "https://nodejs.org/dist/index.json"

USER_AGENT = "image-roll-version-check"
VERSION_RE = re.compile(r"^v?(\d+)\.(\d+)(?:\.(\d+))?$")


class PinError(Exception):
    """A version string, or a source's answer, that cannot be used."""


@dataclass(frozen=True)
class Pin:
    tool: str
    version: str | None
    source: str  # which public feed gives the latest release
    where: str  # the file the pin was read from
    error: str | None = None


@dataclass(frozen=True)
class Result:
    tool: str
    status: str  # "ok", "behind" or "error"
    pin: str
    latest: str
    detail: str = ""


def parse_version(text: str) -> Version:
    """Parse `1.2.3`, `v1.2.3` or `1.2`. Anything else, a suffix included, is an error."""
    match = VERSION_RE.match(text.strip())
    if match is None:
        raise PinError(f"{text!r} is not a plain release version")
    major, minor, patch = match.groups()
    return (int(major), int(minor), int(patch or 0))


def show(version: Version) -> str:
    return ".".join(str(part) for part in version)


def newest_stable(tags: Sequence[str]) -> Version | None:
    """The highest plain version among `tags`. Tags with a suffix are pre-releases: skipped."""
    found: list[Version] = []
    for tag in tags:
        try:
            found.append(parse_version(tag))
        except PinError:
            continue
    return max(found) if found else None


# --- the latest stable release, per source -------------------------------------------- #


def _github_tags(body: str) -> list[str]:
    """The newest stable release, as GitHub orders them: newest first, no pre-release or draft.

    Not the highest number: a stray old tag with a high number (immich-go has a `1.21.3` from
    2024) would win. A tag with a suffix is a pre-release whatever GitHub's flag says.
    """
    releases = json.loads(body)
    if not isinstance(releases, list):
        raise PinError("GitHub did not answer with a list of releases")
    for release in releases:
        if release.get("prerelease") or release.get("draft"):
            continue
        tag = str(release.get("tag_name", ""))
        try:
            parse_version(tag)
        except PinError:
            continue
        return [tag]
    return []


def _exiftool_tags(body: str) -> list[str]:
    return [body.strip()]


def _node_tags(body: str) -> list[str]:
    """Node's long-term support releases only: the current line's odd releases are skipped."""
    releases = json.loads(body)
    return [str(r["version"]) for r in releases if r.get("lts")]


SOURCES: dict[str, tuple[str, Callable[[str], list[str]]]] = {
    "immich-go": (IMMICH_GO_URL, _github_tags),
    "uv": (UV_URL, _github_tags),
    "exiftool": (EXIFTOOL_URL, _exiftool_tags),
    "node": (NODE_URL, _node_tags),
}


def build_request(url: str) -> urllib.request.Request:
    """A GET with a generic User-Agent. The token goes to api.github.com and nowhere else."""
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    token = os.environ.get("GITHUB_TOKEN")
    if token and url.startswith("https://api.github.com/"):
        request.add_header("Authorization", f"Bearer {token}")
    return request


def http_fetch(url: str) -> str:
    with urllib.request.urlopen(build_request(url), timeout=30) as response:
        return str(response.read().decode("utf-8"))


# --- reading the pins ----------------------------------------------------------------- #


def _grep(root: Path, relative: str, pattern: str) -> tuple[str | None, str | None]:
    """(first group of the first match, error). Exactly one of them is None."""
    try:
        text = (root / relative).read_text()
    except OSError as error:
        return None, f"cannot read {relative}: {error.strerror}"
    match = re.search(pattern, text, re.MULTILINE)
    if match is None:
        return None, f"no pin found in {relative}"
    return match.group(1), None


def _pin(tool: str, source: str, relative: str, pattern: str, root: Path) -> Pin:
    version, error = _grep(root, relative, pattern)
    return Pin(tool, version, source, relative, error)


def _node_version_file(root: Path) -> Pin:
    relative = "frontend/.node-version"
    try:
        text = (root / relative).read_text().strip()
    except OSError as error:
        return Pin(
            "node (.node-version)",
            None,
            "node",
            relative,
            f"cannot read {relative}: {error.strerror}",
        )
    return Pin("node (.node-version)", text, "node", relative)


def read_pins(root: Path) -> list[Pin]:
    ci = ".github/workflows/ci.yml"
    return [
        _pin("immich-go", "immich-go", "Dockerfile", r"^ARG IMMICH_GO_VERSION=(\S*)", root),
        _pin("uv image", "uv", "Dockerfile", r"^ARG UV_IMAGE=\S*?/uv:([^@\s]*)", root),
        _pin("node (Dockerfile)", "node", "Dockerfile", r"^ARG NODE_IMAGE=node:([^-@\s]*)", root),
        _node_version_file(root),
        _pin("exiftool (Dockerfile)", "exiftool", "Dockerfile", r"^ARG EXIFTOOL_TAG=(\S*)", root),
        _pin("exiftool (ci.yml)", "exiftool", ci, r'EXIFTOOL_TAG:\s*"?([^"\s]*)"?', root),
        _pin(
            "playwright image",
            "playwright",
            ci,
            r"image:\s*mcr\.microsoft\.com/playwright:v([^-@\s]*)-",
            root,
        ),
    ]


def _locked_playwright(root: Path) -> str:
    relative = "frontend/package-lock.json"
    try:
        lock = json.loads((root / relative).read_text())
        return str(lock["packages"]["node_modules/@playwright/test"]["version"])
    except (OSError, ValueError, KeyError, TypeError) as error:
        raise PinError(f"cannot read @playwright/test from {relative}: {error!r}") from error


# --- comparing ------------------------------------------------------------------------ #


def judge(tool: str, pin_text: str | None, latest: Version | None, error: str | None) -> Result:
    """Compare one pin with the latest stable release. Anything unclear is an error."""
    shown = pin_text if pin_text else "?"
    if error is not None or pin_text is None:
        return Result(tool, "error", shown, "?", error or "no pin")
    try:
        pin = parse_version(pin_text)
    except PinError as problem:
        return Result(tool, "error", shown, "?", f"unparseable pin: {problem}")
    if latest is None:
        return Result(tool, "error", shown, "?", "no stable release found at the source")
    if pin < latest:
        return Result(tool, "behind", shown, show(latest), "a newer stable release exists")
    if pin > latest:
        return Result(
            tool, "error", shown, show(latest), "the pin is newer than the latest stable release"
        )
    return Result(tool, "ok", shown, show(latest))


def _latest_by_source(fetch: Fetch) -> dict[str, tuple[Version | None, str | None]]:
    answers: dict[str, tuple[Version | None, str | None]] = {}
    for name, (url, extract) in SOURCES.items():
        try:
            answers[name] = (newest_stable(extract(fetch(url))), None)
        except (OSError, ValueError, PinError, KeyError, TypeError) as problem:
            answers[name] = (None, f"cannot fetch the latest {name} release: {problem}")
    return answers


def _check_playwright(pin: Pin, root: Path) -> Result:
    """The image tag has no feed of its own: it must equal the version package-lock.json locks."""
    try:
        locked = parse_version(_locked_playwright(root))
    except PinError as problem:
        return Result(pin.tool, "error", pin.version or "?", "?", str(problem))
    if pin.error is not None or pin.version is None:
        return Result(pin.tool, "error", "?", show(locked), pin.error or "no pin")
    try:
        image = parse_version(pin.version)
    except PinError as problem:
        return Result(pin.tool, "error", pin.version, show(locked), f"unparseable pin: {problem}")
    if image < locked:
        return Result(
            pin.tool,
            "behind",
            pin.version,
            show(locked),
            "package-lock.json locks a newer @playwright/test",
        )
    if image > locked:
        return Result(
            pin.tool, "error", pin.version, show(locked), "the image is ahead of package-lock.json"
        )
    return Result(pin.tool, "ok", pin.version, show(locked), "equals package-lock.json")


def check(root: Path, fetch: Fetch) -> list[Result]:
    latest = _latest_by_source(fetch)
    results: list[Result] = []
    for pin in read_pins(root):
        if pin.source == "playwright":
            results.append(_check_playwright(pin, root))
            continue
        newest, fetch_error = latest[pin.source]
        results.append(judge(pin.tool, pin.version, newest, pin.error or fetch_error))
    return results


def exit_code(results: Sequence[Result]) -> int:
    if any(r.status == "error" for r in results):
        return 2
    if any(r.status == "behind" for r in results):
        return 1
    return 0


def format_line(result: Result) -> str:
    head = f"{result.status.upper():<6} {result.tool:<22}"
    line = f"{head} pinned {result.pin:<9} latest {result.latest:<9}"
    return f"{line} {result.detail}".rstrip()


# --- selftest ------------------------------------------------------------------------- #


def selftest() -> int:
    """Prove the comparison logic offline."""
    failures: list[str] = []

    def expect(label: str, got: object, want: object) -> None:
        if got != want:
            failures.append(f"{label}: got {got!r}, wanted {want!r}")

    stable = newest_stable(["v0.33.0-rc.1", "v0.32.0", "0.31.0", "v0.34.0-beta"])
    expect("pre-releases are skipped", stable, (0, 32, 0))
    expect("nothing stable", newest_stable(["v1.0.0-rc.1"]), None)
    expect("an old pin is behind", judge("t", "0.30.0", (0, 32, 0), None).status, "behind")
    expect("a current pin is ok", judge("t", "v0.32.0", (0, 32, 0), None).status, "ok")
    expect(
        "a pre-release above the pin is ignored", judge("t", "0.32.0", stable, None).status, "ok"
    )
    expect("a pre-release pin is an error", judge("t", "0.32.0-rc.1", stable, None).status, "error")
    expect("an unparseable pin is an error", judge("t", "latest", stable, None).status, "error")
    expect("a missing pin is an error", judge("t", None, stable, "no pin").status, "error")
    expect("an unknown latest is an error", judge("t", "0.32.0", None, None).status, "error")
    expect("a pin above the latest is an error", judge("t", "0.40.0", stable, None).status, "error")
    expect("exit 0 when current", exit_code([judge("t", "1.0", (1, 0, 0), None)]), 0)
    expect("exit 1 when behind", exit_code([judge("t", "0.9", (1, 0, 0), None)]), 1)
    expect("exit 2 on an error", exit_code([judge("t", "x", (1, 0, 0), None)]), 2)
    expect(
        "an error beats behind",
        exit_code([judge("t", "0.9", (1, 0, 0), None), judge("u", "x", (1, 0, 0), None)]),
        2,
    )

    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        (root / ".github" / "workflows").mkdir(parents=True)
        (root / "frontend").mkdir()
        (root / "Dockerfile").write_text(
            "ARG UV_IMAGE=ghcr.io/astral-sh/uv:0.13.0@sha256:x\n"
            "ARG NODE_IMAGE=node:22.22.0-trixie-slim@sha256:x\n"
            "ARG IMMICH_GO_VERSION=v0.32.0\nARG EXIFTOOL_TAG=13.55\n"
        )
        (root / ".github" / "workflows" / "ci.yml").write_text(
            'EXIFTOOL_TAG: "13.55"\nimage: mcr.microsoft.com/playwright:v1.65.1-noble@sha256:x\n'
        )
        (root / "frontend" / ".node-version").write_text("22.22.0\n")
        lock = {"packages": {"node_modules/@playwright/test": {"version": "1.65.1"}}}
        (root / "frontend" / "package-lock.json").write_text(json.dumps(lock))
        bodies = {
            IMMICH_GO_URL: json.dumps(
                [{"tag_name": "v0.33.0-rc.1", "prerelease": True}, {"tag_name": "v0.32.0"}]
            ),
            UV_URL: json.dumps([{"tag_name": "0.13.15"}]),
            EXIFTOOL_URL: "13.68\n",
            NODE_URL: json.dumps([{"version": "v22.24.0", "lts": "Jod"}]),
        }
        results = {r.tool: r.status for r in check(root, bodies.__getitem__)}
    expect("a whole repository: immich-go", results.get("immich-go"), "ok")
    expect("a whole repository: uv", results.get("uv image"), "behind")
    expect("a whole repository: exiftool", results.get("exiftool (ci.yml)"), "behind")
    expect("a whole repository: playwright", results.get("playwright image"), "ok")

    for failure in failures:
        print(f"selftest FAILED: {failure}", file=sys.stderr)
    if failures:
        return 1
    print("selftest passed")
    return 0


def main(argv: Sequence[str], fetch: Fetch = http_fetch) -> int:
    args = list(argv)
    if args == ["--selftest"]:
        return selftest()
    if len(args) > 1 or (args and args[0].startswith("-")):
        print("usage: check_tool_versions.py [repo-root] | --selftest", file=sys.stderr)
        return 2
    root = Path(args[0]) if args else Path(__file__).resolve().parent.parent
    results = check(root, fetch)
    for result in results:
        print(format_line(result))
    return exit_code(results)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
