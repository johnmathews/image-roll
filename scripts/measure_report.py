"""The HTML report of a measurement run, for John to mark by eye.

A tool for Phase 1's (#76) and Phase 2's (#81) measurements, not product UI. ``write_report``
reads a scratch folder that ``scripts/measure_models.py`` filled (``manifest.jsonl``,
``results/``) and writes one HTML file, with the mask outlines it draws in a folder beside it.
Pictures are relative links, nothing is fetched from anywhere else, and the page holds John's
photos: it stays a local file and is never published.

Phase 1's sections show, per candidate:

1. faces: every frame with a face whose blink score is 0.5 or more, worst first, with the boxes;
2. saliency: a sample of frames with the mask laid over them, and every group of two or more
   whose pick would change if it went by sharpness inside the mask;
3. embeddings: the groups of today that would merge at three similarity thresholds.

Phase 2's sections each ask for at most :data:`MARKS` marks, stated at the top of the page
(John's call D23 on #81), one per frame or pair:

4. placement: frames sampled across the placement verdicts, with U²-Net's mask outlined, the
   thirds drawn and the centroid marked; John marks the verdict right or wrong;
5. supporting subjects: frames with every detector's boxes coloured by their role, those where
   the detectors' verdicts differ first; John ticks each detector that is right;
6. depth bands: frames with each depth model's three bands tinted, those where the models
   differ on the subject's or the sharpest band first; John ticks each model that is right;
7. aesthetic order: pairs of frames from one group, those the models order differently first;
   John picks the better frame, and each model's agreement with him is counted as he goes.

Marks are kept in the browser's localStorage and leave it as JSON through "Download marks",
with what each mark was about (``items``), so they can be scored offline. ``--section`` limits
the page to some sections.
"""

from __future__ import annotations

import html
import json
import math
import os
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image
from scripts.measure_models import SECTIONS

#: Shown where a value is missing.
DASH = "\N{EN DASH}"
#: A face whose worse eye scores at least this is flagged.
BLINK_FLAG = 0.5
#: How many frames each saliency model's sample grid shows.
SAMPLE = 60
#: A mask smaller than this share of the frame is no subject: it plays no part in a pick.
MIN_SUBJECT_AREA = 0.01
#: The share of frames that would have a look-alike in another group, at each threshold.
THRESHOLD_SHARES = (0.05, 0.15, 0.30)
#: The most merges shown per threshold. The count of all of them is always shown.
MAX_MERGES = 80
#: The most thumbnails shown for one of today's groups inside a merge.
MAX_THUMBS = 8
#: The most marks each of Phase 2's sections asks for (John's call D23 on #81: about 20).
MARKS = 20
#: The placement verdicts, in the order the sample takes them.
PLACEMENTS = ("cut off", "on a third", "centred", "elsewhere", "no subject")
#: The saliency run whose masks the placement section shows, when there is one.
PLACEMENT_RUN = "u2net"


@dataclass(frozen=True, slots=True)
class Run:
    """One candidate's summary and its rows by shot id."""

    summary: dict[str, Any]
    rows: dict[int, dict[str, Any]]

    @property
    def model(self) -> str:
        return str(self.summary["model"])

    @property
    def name(self) -> str:
        """The run's name: the model's, unless the run was given its own."""
        return str(self.summary.get("run") or self.summary["model"])

    def readings(self) -> dict[int, dict[str, Any]]:
        return {i: row["reading"] for i, row in self.rows.items() if row.get("reading")}


def _lines(path: Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in path.read_text().splitlines() if line.strip()]


def load_runs(scratch: Path) -> list[Run]:
    runs: list[Run] = []
    for path in sorted((scratch / "results").glob("*.summary.json")):
        summary = json.loads(path.read_text())
        rows_path = path.with_name(f"{summary.get('run') or summary['model']}.jsonl")
        rows = {row["shot_id"]: row for row in _lines(rows_path)} if rows_path.is_file() else {}
        runs.append(Run(summary, rows))
    return runs


class Page:
    """Builds the HTML. ``link`` turns a path relative to the scratch folder into one from
    the report's folder."""

    def __init__(self, scratch: Path, out: Path, shots: dict[int, dict[str, Any]]) -> None:
        self.scratch = scratch
        self.out = out
        self.shots = shots
        #: What each mark is about, by its key: it goes out with the marks.
        self.items: dict[str, dict[str, Any]] = {}
        #: Where the pictures the report draws itself go.
        self.files = out.parent / f"{out.stem}-files"

    def link(self, relative: str) -> str:
        return Path(os.path.relpath(self.scratch / relative, self.out.parent)).as_posix()

    def own(self, path: Path) -> str:
        """A link to a file the report wrote, from the report's folder."""
        return Path(os.path.relpath(path, self.out.parent)).as_posix()

    def outline(self, mask: str, name: str) -> str:
        """Draw a saved mask's outline once, and link to it."""
        path = self.files / "outlines" / f"{name}.png"
        if not path.is_file():
            outline_image(self.scratch / mask, path)
        return self.own(path)

    def thumb(
        self,
        shot_id: int,
        *,
        mask: str | None = None,
        boxes: Iterable[tuple[tuple[float, float, float, float], str, bool | str]] = (),
        layers: Iterable[tuple[str, str]] = (),
        extra: str = "",
        caption: str = "",
    ) -> str:
        """A thumbnail with what lies over it: a mask darkening the background (relative to
        the scratch folder), boxes as fractions with a label and a flag or class, pictures
        ``(link, class)`` relative to the report, and any other markup."""
        shot = self.shots.get(shot_id, {})
        thumb = shot.get("thumb")
        picture = (
            f'<img src="{_e(self.link(thumb))}" alt="{_e(shot.get("key", ""))}" loading="lazy">'
            if thumb
            else '<div class="none">no preview</div>'
        )
        if mask is not None:
            picture += f'<img class="mask" src="{_e(self.link(mask))}" alt="" loading="lazy">'
        for link, kind in layers:
            picture += f'<img class="layer {_e(kind)}" src="{_e(link)}" alt="" loading="lazy">'
        for (left, top, width, height), label, flag in boxes:
            kind = "flagged" if flag is True else "" if flag is False else flag
            picture += (
                f'<div class="box{" " + _e(kind) if kind else ""}" style="left:{left:.2%};'
                f'top:{top:.2%};width:{width:.2%};height:{height:.2%}">'
                f"<span>{_e(label)}</span></div>"
            )
        picture += extra
        title = f"{shot.get('key', shot_id)} · {shot.get('source') or ''}"
        return (
            f'<figure><div class="frame">{picture}</div>'
            f"<figcaption><b>{_e(title)}</b>{caption}</figcaption></figure>"
        )


def _e(text: object) -> str:
    return html.escape(str(text), quote=True)


def choices(key: str, options: Sequence[tuple[str, str]], *, multi: bool = False) -> str:
    """Buttons for one mark: ``(value, label)`` each. With ``multi`` any number can be on at
    once, except "none", which stands alone."""
    buttons = "".join(
        f'<button type="button" value="{_e(value)}">{_e(label)}</button>'
        for value, label in options
    )
    return f'<div class="marks{" multi" if multi else ""}" data-key="{_e(key)}">{buttons}</div>'


def marks(key: str, right: str = "Right", wrong: str = "Wrong") -> str:
    return choices(key, (("right", right), ("wrong", wrong)))


def _number(value: float | None, digits: int = 1) -> str:
    return DASH if value is None else f"{value:,.{digits}f}"


def _mib(value: int | None) -> str:
    return DASH if value is None else f"{value / 2**20:,.0f}"


# --- overview --------------------------------------------------------------------------------


def overview(scratch: Path, runs: Sequence[Run]) -> str:
    proxies_path = scratch / "proxies.json"
    proxies = json.loads(proxies_path.read_text()) if proxies_path.is_file() else {}
    rows = []
    for run in runs:
        s = run.summary
        per = s["seconds_per_shot"]
        network = s.get("network_check")
        net = "not checked"
        if network is not None:
            outside = len(network["python_connects"]) + len(network["native_sockets"])
            net = f"{outside} outside connection(s) seen in {network['samples']} samples"
        rows.append(
            "<tr>"
            + "".join(
                f"<td>{_e(cell)}</td>"
                for cell in (
                    s["model"] if run.name == run.model else f"{run.model} ({run.name})",
                    s["kind"],
                    s["shots"],
                    _errors(s),
                    s["threads"],
                    _number(per["inference"]["median"], 3),
                    _number(per["total"]["median"], 3),
                    _number(per["total"]["p90"], 3),
                    _number(s["seconds_load_model"], 2),
                    _mib(s["peak_rss_bytes"]["start"]),
                    _mib(s["peak_rss_bytes"]["end"]),
                    f"{s['platform']['system']} {s['platform']['machine']}",
                    net,
                    "; ".join(sorted({file["licence"] for file in s["files"]})) or DASH,
                )
            )
            + "</tr>"
        )
    heads = (
        "Model",
        "Kind",
        "Shots",
        "Errors",
        "Threads",
        "Inference s (median)",
        "With image load s (median)",
        "With image load s (p90)",
        "Model load s",
        "Peak RSS before load MiB",
        "Peak RSS MiB",
        "Machine",
        "Network",
        "Licence",
    )
    roll = (
        f"<p>Roll <b>{_e(proxies.get('roll', '?'))}</b>: {_e(proxies.get('photo_shots', '?'))} "
        f"photo shots, {_e(proxies.get('no_preview', '?'))} with no preview, "
        f"{_e(proxies.get('videos_skipped', '?'))} videos left out.</p>"
        if proxies
        else ""
    )
    return (
        '<section id="overview"><h2>1. Runs</h2>'
        + roll
        + "<table><thead><tr>"
        + "".join(f"<th>{_e(head)}</th>" for head in heads)
        + "</tr></thead><tbody>"
        + "".join(rows)
        + "</tbody></table>"
        "<p>Seconds are wall time per shot: inference alone, then with the preview's decode. "
        "Peak RSS is the process's own, from <code>getrusage</code>.</p></section>"
    )


def _errors(summary: dict[str, Any]) -> str:
    if summary.get("load_error"):
        return f"could not load: {summary['load_error']}"
    if summary.get("stopped"):
        return f"{summary['errors']} ({summary['stopped']})"
    return str(summary["errors"])


# --- faces -----------------------------------------------------------------------------------


def faces(page: Page, runs: Sequence[Run]) -> str:
    parts = ['<section id="faces"><h2>2. Closed eyes</h2>']
    for run in runs:
        readings = {i: row["reading"] for i, row in run.rows.items() if row.get("reading")}
        with_faces = sum(1 for reading in readings.values() if reading["faces"])
        flagged = sorted(
            (
                (reading["max_blink"], shot_id)
                for shot_id, reading in readings.items()
                if reading["max_blink"] is not None and reading["max_blink"] >= BLINK_FLAG
            ),
            reverse=True,
        )
        parts.append(
            f"<h3>{_e(run.model)}</h3><p>{len(readings)} frames read, {with_faces} with a face, "
            f"<b>{len(flagged)}</b> with a blink score of {BLINK_FLAG} or more. Mark Right when "
            'an eye really is shut.</p><div class="grid">'
        )
        for score, shot_id in flagged:
            reading = readings[shot_id]
            boxes = [
                (
                    _box(face["box"]),
                    _face_label(face),
                    bool(face["blink"] >= BLINK_FLAG),
                )
                for face in reading["faces"]
            ]
            parts.append(
                '<div class="item">'
                + page.thumb(
                    shot_id,
                    boxes=boxes,
                    caption=f" · worst eye {score:.2f} · {len(reading['faces'])} face(s)",
                )
                + marks(f"faces:{run.model}:{shot_id}", "Eye shut", "Eyes open")
                + "</div>"
            )
        parts.append("</div>")
    parts.append("</section>")
    return "".join(parts)


def _face_label(face: dict[str, Any]) -> str:
    """The blink scores, then how far the eyes look down and the head tips, where known."""
    label = f"L {face['blink_left']:.2f} R {face['blink_right']:.2f}"
    gaze = face.get("gaze") or {}
    if "eyeLookDownLeft" in gaze and "eyeLookDownRight" in gaze:
        label += f" · down {(gaze['eyeLookDownLeft'] + gaze['eyeLookDownRight']) / 2:.2f}"
    if face.get("head"):
        label += f" · pitch {face['head']['pitch']:.0f}°"
    return label


def _box(values: Sequence[float]) -> tuple[float, float, float, float]:
    left, top, width, height = (float(value) for value in values)
    return left, top, width, height


# --- saliency --------------------------------------------------------------------------------


def _groups(shots: dict[int, dict[str, Any]]) -> dict[str, list[int]]:
    """Today's groups: shot ids by group, in capture order. A shot with no group is alone."""
    groups: dict[str, list[int]] = {}
    for shot_id, shot in shots.items():
        group = shot.get("group")
        key = str(group["id"]) if group else f"shot-{shot_id}"
        groups.setdefault(key, []).append(shot_id)
    for members in groups.values():
        members.sort(key=lambda i: (shots[i].get("position") or 0, i))
    return groups


def _todays_pick(members: Sequence[int], shots: dict[int, dict[str, Any]]) -> int | None:
    picks = [i for i in members if shots[i].get("suggestion") == "pick"]
    if picks:
        return picks[0]
    ranked = [i for i in members if shots[i].get("rank") == 1]
    return ranked[0] if ranked else None


def _sample(ids: Sequence[int], count: int) -> list[int]:
    if len(ids) <= count:
        return list(ids)
    if count <= 0:
        return []
    if count == 1:
        return [ids[len(ids) // 2]]
    return [ids[round(i * (len(ids) - 1) / (count - 1))] for i in range(count)]


def saliency(page: Page, runs: Sequence[Run]) -> str:
    parts = ['<section id="saliency"><h2>3. Subject sharpness</h2>']
    groups = _groups(page.shots)
    for run in runs:
        readings = {i: row["reading"] for i, row in run.rows.items() if row.get("reading")}
        ids = [i for i in page.shots if i in readings]
        parts.append(
            f"<h3>{_e(run.model)}</h3><h4>A sample of {min(SAMPLE, len(ids))} masks</h4>"
            "<p>The darkened part is what the model calls background. Marking these is "
            'optional: Right when the mask holds the subject.</p><div class="grid">'
        )
        for shot_id in _sample(ids, SAMPLE):
            reading = readings[shot_id]
            parts.append(
                '<div class="item">'
                + page.thumb(shot_id, mask=reading["mask"], caption=_sharpness(reading))
                + marks(f"saliency-mask:{run.model}:{shot_id}", "Mask right", "Mask wrong")
                + "</div>"
            )
        parts.append("</div>")
        changed, compared = [], 0
        for group, members in groups.items():
            if len(members) < 2:
                continue
            today = _todays_pick(members, page.shots)
            scored = {
                i: readings[i]["inside"]
                for i in members
                if i in readings
                and readings[i]["inside"] is not None
                and readings[i]["area"] >= MIN_SUBJECT_AREA
            }
            if today is None or not scored:
                continue
            compared += 1
            subject = max(scored, key=lambda i: (scored[i], -members.index(i)))
            if subject != today:
                changed.append((group, today, subject))
        parts.append(
            f"<h4>Picks that change: {len(changed)} of {compared} groups of two or more</h4>"
            "<p>Left, today's pick. Right, the frame with the sharpest subject, among frames "
            f"whose mask covers at least {MIN_SUBJECT_AREA:.0%} of it. Mark Right when the frame "
            "on the right is the better pick.</p>"
        )
        for group, today, subject in changed:
            parts.append(
                '<div class="pair">'
                + "".join(
                    page.thumb(
                        shot_id,
                        mask=readings[shot_id]["mask"] if shot_id in readings else None,
                        caption=f" · {label}"
                        + (_sharpness(readings[shot_id]) if shot_id in readings else ""),
                    )
                    for shot_id, label in ((today, "today's pick"), (subject, "sharpest subject"))
                )
                + marks(f"saliency-pick:{run.model}:{group}")
                + f'<p class="note">Group {_e(group)}, {len(groups[group])} frames.</p></div>'
            )
    parts.append("</section>")
    return "".join(parts)


def _sharpness(reading: dict[str, Any]) -> str:
    return (
        f" · subject {_number(reading['inside'])} · background {_number(reading['outside'])}"
        f" · whole {_number(reading['whole'])} · mask {reading['area']:.0%}"
        + (
            f" · peak {reading['extra']['raw_max']:.2f}"
            if "raw_max" in reading.get("extra", {})
            else ""
        )
    )


# --- embeddings ------------------------------------------------------------------------------


class _Union:
    def __init__(self) -> None:
        self.parent: dict[str, str] = {}

    def find(self, item: str) -> str:
        self.parent.setdefault(item, item)
        while self.parent[item] != item:
            self.parent[item] = self.parent[self.parent[item]]
            item = self.parent[item]
        return item

    def join(self, first: str, second: str) -> None:
        self.parent[self.find(first)] = self.find(second)


def thresholds(nearest: Sequence[float]) -> list[float]:
    """At each share of :data:`THRESHOLD_SHARES`, the similarity that share of frames reaches
    with a frame of another group, rounded down to three places."""
    values = np.asarray(nearest, dtype=np.float64)
    return [
        math.floor(float(np.quantile(values, 1.0 - share)) * 1000) / 1000
        for share in THRESHOLD_SHARES
    ]


def embeddings(page: Page, runs: Sequence[Run]) -> str:
    parts = ['<section id="embeddings"><h2>4. Look-alike groups</h2>']
    groups = _groups(page.shots)
    group_of = {shot_id: group for group, members in groups.items() for shot_id in members}
    for run in runs:
        ids = [i for i in page.shots if run.rows.get(i, {}).get("reading")]
        if len(ids) < 2:
            continue
        vectors = np.stack(
            [np.load(page.scratch / run.rows[i]["reading"]["vector"]) for i in ids]
        ).astype(np.float64)
        similarity = vectors @ vectors.T
        labels = np.asarray([group_of[i] for i in ids])
        apart = labels[:, None] != labels[None, :]
        if not apart.any():
            continue
        nearest = np.where(apart, similarity, -np.inf).max(axis=1)
        reached = nearest[np.isfinite(nearest)]
        chosen = thresholds(reached.tolist())
        parts.append(
            f"<h3>{_e(run.model)}</h3><p>Each frame's most similar frame in another of today's "
            f"groups has a cosine similarity from {reached.min():.3f} to {reached.max():.3f} "
            f"(median {float(np.median(reached)):.3f}). The thresholds are where "
            + ", ".join(f"{share:.0%}" for share in THRESHOLD_SHARES)
            + " of frames would find a look-alike in another group: "
            + ", ".join(f"<b>{value:.3f}</b>" for value in chosen)
            + ". Mark Right when the groups shown belong together.</p>"
        )
        for threshold in chosen:
            merges = _merges(similarity, apart, labels, threshold)
            today = len({group_of[i] for i in ids})
            after = today - sum(len(members) - 1 for members, _ in merges)
            parts.append(
                f"<h4>At {threshold:.3f}: {len(merges)} merges, {today} groups become {after}"
                f"</h4>"
                + (
                    f"<p>The {MAX_MERGES} strongest are shown.</p>"
                    if len(merges) > MAX_MERGES
                    else ""
                )
            )
            for members, strength in merges[:MAX_MERGES]:
                rows = "".join(
                    '<div class="row">'
                    + "".join(page.thumb(i) for i in groups[group][:MAX_THUMBS])
                    + (
                        f'<p class="note">+{len(groups[group]) - MAX_THUMBS} more</p>'
                        if len(groups[group]) > MAX_THUMBS
                        else ""
                    )
                    + "</div>"
                    for group in members
                )
                key = f"embedding:{run.model}:{threshold:.3f}:{'+'.join(members)}"
                parts.append(
                    f'<div class="merge"><p class="note">{len(members)} groups, strongest link '
                    f"{strength:.3f}</p>{rows}{marks(key)}</div>"
                )
    parts.append("</section>")
    return "".join(parts)


def _merges(
    similarity: np.ndarray[Any, Any],
    apart: np.ndarray[Any, Any],
    labels: np.ndarray[Any, Any],
    threshold: float,
) -> list[tuple[list[str], float]]:
    """Today's groups joined by any pair at or above ``threshold``, strongest first."""
    union = _Union()
    strongest: dict[tuple[str, str], float] = {}
    for a, b in np.argwhere(np.triu((similarity >= threshold) & apart, 1)):
        first, second = str(labels[a]), str(labels[b])
        union.join(first, second)
        pair = (min(first, second), max(first, second))
        strongest[pair] = max(strongest.get(pair, -1.0), float(similarity[a, b]))
    components: dict[str, set[str]] = {}
    for first, second in strongest:
        root = union.find(first)
        components.setdefault(root, set()).update((first, second))
    order = {str(label): index for index, label in enumerate(dict.fromkeys(labels.tolist()))}
    merges = [
        (
            sorted(members, key=order.__getitem__),
            max(value for pair, value in strongest.items() if pair[0] in members),
        )
        for members in components.values()
    ]
    return sorted(merges, key=lambda merge: -merge[1])


# --- Phase 2: shared helpers -----------------------------------------------------------------


def _allocate(sizes: dict[str, int], budget: int) -> dict[str, int]:
    """Share ``budget`` among the kinds one at a time, as evenly as their sizes allow."""
    taken = dict.fromkeys(sizes, 0)
    left = budget
    while left > 0:
        moved = False
        for kind, size in sizes.items():
            if left > 0 and taken[kind] < size:
                taken[kind] += 1
                left -= 1
                moved = True
        if not moved:
            break
    return taken


def _spread(tiers: Sequence[Sequence[int]], budget: int) -> list[int]:
    """Up to ``budget`` ids, tier by tier, each tier sampled evenly through the roll."""
    chosen: list[int] = []
    for tier in tiers:
        room = budget - len(chosen)
        if room <= 0:
            break
        chosen.extend(_sample(list(tier), room))
    return chosen


def _share(value: float | None) -> str:
    return DASH if value is None else f"{value:.0%}"


def outline_image(mask: Path, out: Path) -> None:
    """A saved mask's outline, two pixels wide and yellow, on a clear picture of its size."""
    with Image.open(mask) as saved:
        subject = np.asarray(saved.convert("L"), dtype=np.float32) / 255.0 > 0.5
    padded = np.pad(subject, 1)
    inner = padded[:-2, 1:-1] & padded[2:, 1:-1] & padded[1:-1, :-2] & padded[1:-1, 2:]
    border = np.pad(subject & ~inner, 1)
    thick = (
        border[1:-1, 1:-1] | border[:-2, 1:-1] | border[2:, 1:-1] | border[1:-1, :-2]
    ) | border[1:-1, 2:]
    rgba = np.zeros((*subject.shape, 4), dtype=np.uint8)
    rgba[thick] = (255, 214, 0, 255)
    out.parent.mkdir(parents=True, exist_ok=True)
    Image.fromarray(rgba, mode="RGBA").save(out)


def _thirds(centroid: Sequence[float] | None) -> str:
    lines = "".join(
        f'<i style="left:{x:.4%};top:0;bottom:0;width:1px"></i>' for x in (1 / 3, 2 / 3)
    ) + "".join(f'<i style="top:{y:.4%};left:0;right:0;height:1px"></i>' for y in (1 / 3, 2 / 3))
    dot = (
        f'<b class="dot" style="left:{centroid[0]:.2%};top:{centroid[1]:.2%}"></b>'
        if centroid
        else ""
    )
    return f'<div class="thirds">{lines}{dot}</div>'


def _tally(section: str) -> str:
    return f'<p class="tally" data-section="{_e(section)}">No marks yet.</p>'


# --- Phase 2: placement ----------------------------------------------------------------------


def placement(page: Page, runs: Sequence[Run]) -> str:
    parts = ['<section id="placement"><h2>5. Placement</h2>']
    run = next((r for r in runs if r.name == PLACEMENT_RUN), runs[0] if runs else None)
    readings = (
        {}
        if run is None
        else {i: r for i, r in run.readings().items() if "geometry" in r and "placement" in r}
    )
    if run is None or not readings:
        parts.append("<p>No saliency run with the mask's geometry.</p></section>")
        return "".join(parts)
    by_verdict: dict[str, list[int]] = {}
    for shot_id in page.shots:
        if shot_id in readings:
            by_verdict.setdefault(readings[shot_id]["placement"], []).append(shot_id)
    order = {v: by_verdict[v] for v in PLACEMENTS if v in by_verdict} | {
        v: ids for v, ids in by_verdict.items() if v not in PLACEMENTS
    }
    counts = _allocate({v: len(ids) for v, ids in order.items()}, MARKS)
    chosen = [(v, i) for v, ids in order.items() for i in _sample(ids, counts[v])]
    spread = ", ".join(f"{len(ids)} {_e(v)}" for v, ids in order.items())
    parts.append(
        f"<p>{_e(run.name)}'s masks on {len(readings)} frames: {spread}. <b>{len(chosen)} frames "
        "below, one mark each.</b> The yellow line is the mask's outline, the white lines the "
        "thirds, the dot the mask's centroid. Mark <i>Verdict right</i> when the word in bold "
        "says where the subject sits: on a third, centred, cut off by an edge, elsewhere, or no "
        "subject.</p>" + _tally("placement") + '<div class="grid">'
    )
    for verdict, shot_id in chosen:
        reading = readings[shot_id]
        geometry = reading["geometry"]
        key = f"placement:{run.name}:{shot_id}"
        page.items[key] = {
            "section": "placement",
            "run": run.name,
            "shot_id": shot_id,
            "verdict": verdict,
            "geometry": geometry,
        }
        caption = (
            f" · <b>{_e(verdict)}</b> · subject {_share(geometry['area'])}"
            f" · thirds {_number(geometry['thirds_distance'], 2)}"
            f" · centre {_number(geometry['centre_distance'], 2)}"
            f" · border on the edge {_share(geometry['cut_off'])}"
            f" · parts {geometry['components']}"
        )
        parts.append(
            '<div class="item">'
            + page.thumb(
                shot_id,
                layers=[(page.outline(reading["mask"], f"{run.name}-{shot_id}"), "outline")],
                extra=_thirds(geometry["centroid"]),
                caption=caption,
            )
            + marks(key, "Verdict right", "Verdict wrong")
            + "</div>"
        )
    parts.append("</div></section>")
    return "".join(parts)


# --- Phase 2: supporting subjects ------------------------------------------------------------


def _detector_boxes(
    reading: dict[str, Any],
) -> list[tuple[tuple[float, float, float, float], str, bool | str]]:
    """The boxes at the threshold as fractions of the frame, labelled and classed by role."""
    width, height = reading["size"]
    counted = [box for box in reading["boxes"] if box["score"] >= reading["threshold"]]
    drawn: list[tuple[tuple[float, float, float, float], str, bool | str]] = []
    for box, relation in zip(counted, reading["relations"], strict=True):
        left, top, right, bottom = box["box"]
        role = relation["role"] or ""
        drawn.append(
            (
                (left / width, top / height, (right - left) / width, (bottom - top) / height),
                f"{box['name']} {box['score']:.2f} {role}".strip(),
                role,
            )
        )
    return drawn


def supporting(page: Page, runs: Sequence[Run]) -> str:
    parts = ['<section id="supporting"><h2>6. Supporting subjects</h2>']
    readings = {run.name: run.readings() for run in runs}
    ids = [i for i in page.shots if any(i in r for r in readings.values())]
    if not ids:
        parts.append("<p>No detection run.</p></section>")
        return "".join(parts)

    def verdicts(shot_id: int) -> set[str]:
        return {r[shot_id]["verdict"] for r in readings.values() if shot_id in r}

    split = [i for i in ids if len(verdicts(i) - {"no subject"}) > 1]
    busy = [i for i in ids if i not in split and verdicts(i) - {"lone subject", "no subject"}]
    rest = [i for i in ids if i not in split and i not in busy]
    chosen = _spread([split, busy, rest], MARKS)
    names = list(readings)
    parts.append(
        f"<p>{len(names)} detector(s) on {len(ids)} frames; their verdicts differ on "
        f"{len(split)}. <b>{len(chosen)} frames below, one mark each</b>, those where the "
        "detectors differ first. Each detector's boxes are drawn on its own copy: white is the "
        "subject's own box, blue a box beside the subject (supporting), red a large box away "
        "from it (competing), dashed grey a small one away from it. Tick every detector whose "
        "boxes and roles are right, or <i>None right</i>.</p>" + _tally("supporting")
    )
    for shot_id in chosen:
        panels = []
        for name, by_shot in readings.items():
            reading = by_shot.get(shot_id)
            if reading is None:
                continue
            caption = (
                f" · <b>{_e(name)}</b>: {_e(reading['verdict'])} · {reading['supporting']} "
                f"supporting, {reading['competing']} competing"
            )
            panels.append(page.thumb(shot_id, boxes=_detector_boxes(reading), caption=caption))
        key = f"supporting:{shot_id}"
        page.items[key] = {
            "section": "supporting",
            "shot_id": shot_id,
            "candidates": {
                name: {
                    k: by_shot[shot_id][k]
                    for k in ("verdict", "subject", "supporting", "competing", "minor")
                }
                for name, by_shot in readings.items()
                if shot_id in by_shot
            },
        }
        options = [(name, name) for name in names if shot_id in readings[name]]
        parts.append(
            '<div class="pair">'
            + "".join(panels)
            + choices(key, [*options, ("none", "None right")], multi=True)
            + "</div>"
        )
    parts.append("</section>")
    return "".join(parts)


# --- Phase 2: depth bands --------------------------------------------------------------------


def depth(page: Page, runs: Sequence[Run]) -> str:
    parts = ['<section id="depth"><h2>7. Depth bands</h2>']
    readings = {run.name: run.readings() for run in runs}
    ids = [i for i in page.shots if any(i in r for r in readings.values())]
    if not ids:
        parts.append("<p>No depth run.</p></section>")
        return "".join(parts)

    def answers(shot_id: int) -> set[tuple[str | None, str | None]]:
        return {
            (r[shot_id]["subject_band"], r[shot_id]["sharpest_band"])
            for r in readings.values()
            if shot_id in r
        }

    split = [i for i in ids if len(answers(i)) > 1]
    rest = [i for i in ids if i not in split]
    chosen = _spread([split, rest], MARKS)
    names = list(readings)
    parts.append(
        f"<p>{len(names)} depth model(s) on {len(ids)} frames; they differ on the subject's band "
        f"or the sharpest band on {len(split)}. <b>{len(chosen)} frames below, one mark "
        "each</b>, those where they differ first. Amber is the foreground, green the middle, "
        "blue the background. Tick every model whose three bands follow the scene's near, "
        "middle and far, or <i>None right</i>.</p>" + _tally("depth")
    )
    for shot_id in chosen:
        panels = []
        for name, by_shot in readings.items():
            reading = by_shot.get(shot_id)
            if reading is None:
                continue
            shares = " / ".join(_share(band["share"]) for band in reading["bands"])
            caption = (
                f" · <b>{_e(name)}</b> · near / middle / far {shares}"
                f" · separation {_number(reading['separation'], 2)}"
                f" · sharpest {_e(reading['sharpest_band'] or DASH)}"
                f" · subject in {_e(reading['subject_band'] or DASH)}"
            )
            panels.append(
                page.thumb(
                    shot_id, layers=[(page.link(reading["overlay"]), "tint")], caption=caption
                )
            )
        key = f"depth:{shot_id}"
        page.items[key] = {
            "section": "depth",
            "shot_id": shot_id,
            "candidates": {
                name: {
                    "shares": [band["share"] for band in by_shot[shot_id]["bands"]],
                    "sharpest_band": by_shot[shot_id]["sharpest_band"],
                    "subject_band": by_shot[shot_id]["subject_band"],
                }
                for name, by_shot in readings.items()
                if shot_id in by_shot
            },
        }
        options = [(name, name) for name in names if shot_id in readings[name]]
        parts.append(
            '<div class="pair">'
            + "".join(panels)
            + choices(key, [*options, ("none", "None right")], multi=True)
            + "</div>"
        )
    parts.append("</section>")
    return "".join(parts)


# --- Phase 2: aesthetic order ----------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Pair:
    """Two frames of one group, in the group's order, and which each model scores higher."""

    group: str
    left: int
    right: int
    #: ``"left"`` or ``"right"`` by model; a model that ties them or lacks one is left out.
    prefer: dict[str, str] = field(default_factory=dict)


def aesthetic_pairs(
    groups: dict[str, list[int]], scores: dict[str, dict[int, float]], budget: int
) -> list[Pair]:
    """Up to ``budget`` pairs for John to order, the ones the models order differently first.

    Every pair of frames within a group that at least one model orders is a candidate. Pairs
    the models split come first, the most evenly split first within a group; then the pairs
    they agree on. Each comes a group at a time in rounds: every group's first pair, then every
    group's second, and a round larger than the room left is sampled evenly through the roll.
    """
    split: dict[str, list[tuple[int, Pair]]] = {}
    agreed: dict[str, list[tuple[int, Pair]]] = {}
    for group, members in groups.items():
        for index, left in enumerate(members):
            for right in members[index + 1 :]:
                prefer = {
                    name: "left" if values[left] > values[right] else "right"
                    for name, values in scores.items()
                    if left in values and right in values and values[left] != values[right]
                }
                if not prefer:
                    continue
                votes = list(prefer.values())
                balance = min(votes.count("left"), votes.count("right"))
                (split if balance else agreed).setdefault(group, []).append(
                    (balance, Pair(group, left, right, prefer))
                )
    chosen: list[Pair] = []
    for kind in (split, agreed):
        ordered = {
            g: [p for _, p in sorted(items, key=lambda i: -i[0])] for g, items in kind.items()
        }
        depth = 0
        while len(chosen) < budget:
            round_ = [pairs[depth] for pairs in ordered.values() if depth < len(pairs)]
            if not round_:
                break
            room = budget - len(chosen)
            if len(round_) > room:
                positions = _sample(list(range(len(round_))), room)
                round_ = [round_[i] for i in positions]
            chosen.extend(round_)
            depth += 1
    return chosen


def aesthetic(page: Page, runs: Sequence[Run]) -> str:
    parts = ['<section id="aesthetic"><h2>8. Aesthetic order</h2>']
    scores = {
        run.name: {i: float(r["score"]) for i, r in run.readings().items() if "score" in r}
        for run in runs
    }
    groups = {g: members for g, members in _groups(page.shots).items() if len(members) >= 2}
    pairs = aesthetic_pairs(groups, scores, MARKS)
    if not pairs:
        parts.append("<p>No aesthetic run, or no group of two frames it scored.</p></section>")
        return "".join(parts)
    split = sum(1 for p in pairs if len(set(p.prefer.values())) > 1)
    parts.append(
        f"<p>{len(scores)} aesthetic model(s). <b>{len(pairs)} pairs of frames below, one mark "
        f"each</b>, each pair from one group; the models order the first {split} differently. "
        "Pick the better frame of each pair, or <i>No better</i>. Each model's agreement with "
        "your picks is counted as you go.</p>" + _tally("aesthetic")
    )
    for pair in pairs:
        key = f"aesthetic:{pair.group}:{pair.left}:{pair.right}"
        page.items[key] = {
            "section": "aesthetic",
            "group": pair.group,
            "left": pair.left,
            "right": pair.right,
            "prefer": pair.prefer,
        }

        def caption(shot_id: int, side: str) -> str:
            named = ", ".join(
                f"{_e(name)} {values[shot_id]:.2f}"
                for name, values in scores.items()
                if shot_id in values
            )
            # Hidden until the pair is marked, so the scores do not steer the pick.
            return f' · {side}<span class="scores"> · {named}</span>'

        parts.append(
            '<div class="pair">'
            + page.thumb(pair.left, caption=caption(pair.left, "left"))
            + page.thumb(pair.right, caption=caption(pair.right, "right"))
            + choices(
                key, (("left", "Left better"), ("right", "Right better"), ("same", "No better"))
            )
            + f'<p class="note">Group {_e(pair.group)}, {len(groups[pair.group])} frames.</p></div>'
        )
    parts.append("</section>")
    return "".join(parts)


#: Phase 2's sections, with the words the page uses to ask for their marks.
ASKED = {
    "placement": ("Placement", "the placement verdict right or wrong, one mark a frame"),
    "supporting": ("Supporting subjects", "tick each detector that is right, one mark a frame"),
    "depth": ("Depth bands", "tick each depth model that is right, one mark a frame"),
    "aesthetic": ("Aesthetic order", "pick the better frame, one mark a pair"),
}


def asked(body: dict[str, str]) -> str:
    """The marks each of Phase 2's sections asks for, before the first section."""
    rows = [
        f"<li><b>{_e(title)}</b>: {body[name].count(f'data-key="{name}:')} marks; {_e(how)}.</li>"
        for name, (title, how) in ASKED.items()
        if name in body
    ]
    if not rows:
        return ""
    return (
        '<div id="asked"><h2>Marks asked for</h2>'
        f"<p>At most {MARKS} a section (D23). Sections 2 to 4 are Phase 1's; their marks are "
        "optional.</p><ul>" + "".join(rows) + "</ul></div>"
    )


# --- the page --------------------------------------------------------------------------------

_STYLE = """
body{font:14px/1.4 system-ui,sans-serif;margin:1.5rem;color:#222;background:#fafafa}
h2{margin-top:2.5rem;border-bottom:1px solid #ccc}table{border-collapse:collapse}
td,th{border:1px solid #ddd;padding:.25rem .5rem;text-align:left;vertical-align:top}
.grid{display:flex;flex-wrap:wrap;gap:.75rem}.item,.pair,.merge{background:#fff;
border:1px solid #ddd;padding:.5rem}.pair{display:flex;gap:.75rem;align-items:flex-start;
margin:.5rem 0;flex-wrap:wrap}.merge{margin:.75rem 0}.row{display:flex;gap:.5rem;
flex-wrap:wrap;margin:.25rem 0}figure{margin:0;width:240px}
figcaption{font-size:12px;overflow-wrap:anywhere}
.frame{position:relative}.frame img{width:100%;display:block}
.frame img.mask{position:absolute;inset:0;height:100%;mix-blend-mode:multiply;opacity:.75}
.box{position:absolute;border:2px solid #2a2;box-sizing:border-box}
.box.flagged{border-color:#d22}.box span{position:absolute;top:-1.2em;left:0;
font-size:10px;background:#fff;white-space:nowrap}.none{height:120px;background:#eee}
.marks button{margin:.25rem .25rem 0 0;padding:.2rem .7rem;border:1px solid #888;
background:#fff;cursor:pointer}.marks button.chosen[value=right]{background:#2a2;color:#fff}
.marks button.chosen[value=wrong]{background:#d22;color:#fff}.note{color:#666;margin:.25rem 0}
#bar{position:sticky;top:0;background:#fafafa;padding:.5rem 0;border-bottom:1px solid #ccc}
.frame img.layer{position:absolute;inset:0;height:100%}.frame img.tint{opacity:.9}
.thirds{position:absolute;inset:0;pointer-events:none}.thirds i{position:absolute;
background:rgba(255,255,255,.85);box-shadow:0 0 1px #000}.dot{position:absolute;width:8px;
height:8px;margin:-4px 0 0 -4px;border-radius:50%;background:#e0e;border:1px solid #fff}
.box.subject{border-color:#fff}.box.supporting{border-color:#29f}
.box.competing{border-color:#e22}.box.minor{border-color:#aaa;border-style:dashed}
.marks button.chosen[value]{background:#2a2;color:#fff}
.pair .scores{display:none}.pair.marked .scores{display:inline}
.marks button.chosen[value=wrong],.marks button.chosen[value=none]{background:#d22;color:#fff}
.marks button.chosen[value=same]{background:#888;color:#fff}
#asked{background:#fff;border:1px solid #ccc;padding:.25rem 1rem;margin:1rem 0}
#asked h2{margin-top:.5rem}.tally{font-weight:600}
"""

_SCRIPT = """
const store = "image-roll-measure-marks:" + document.body.dataset.report;
const items = JSON.parse(document.getElementById("items").textContent);
let chosen = JSON.parse(localStorage.getItem(store) || "{}");
function has(key, value) {
  const mark = chosen[key];
  return Array.isArray(mark) ? mark.includes(value) : mark === value;
}
function tally() {
  for (const line of document.querySelectorAll(".tally")) {
    const right = {}, seen = {};
    let marked = 0;
    for (const [key, item] of Object.entries(items)) {
      if (item.section !== line.dataset.section || !(key in chosen)) continue;
      const mark = chosen[key];
      if (item.prefer) {
        if (mark !== "left" && mark !== "right") continue;
        for (const [name, side] of Object.entries(item.prefer)) {
          seen[name] = (seen[name] || 0) + 1;
          right[name] = (right[name] || 0) + (side === mark ? 1 : 0);
        }
      } else if (item.candidates) {
        for (const name of Object.keys(item.candidates)) {
          seen[name] = (seen[name] || 0) + 1;
          right[name] = (right[name] || 0) + (Array.isArray(mark) && mark.includes(name) ? 1 : 0);
        }
      } else {
        seen[item.run] = (seen[item.run] || 0) + 1;
        right[item.run] = (right[item.run] || 0) + (mark === "right" ? 1 : 0);
      }
      marked++;
    }
    const names = Object.keys(seen).sort((a, b) => right[b] / seen[b] - right[a] / seen[a]);
    line.textContent = marked === 0 ? "No marks yet." : marked + " marked. Right or agreeing: "
      + names.map((name) => name + " " + right[name] + " of " + seen[name]).join(" · ");
  }
}
function paint() {
  for (const block of document.querySelectorAll(".marks")) {
    for (const button of block.querySelectorAll("button")) {
      button.classList.toggle("chosen", has(block.dataset.key, button.value));
    }
    block.closest(".pair")?.classList.toggle("marked", block.dataset.key in chosen);
  }
  document.getElementById("count").textContent = Object.keys(chosen).length;
  tally();
}
document.addEventListener("click", (event) => {
  const button = event.target.closest(".marks button");
  if (!button) return;
  const block = button.closest(".marks");
  const key = block.dataset.key, value = button.value;
  if (block.classList.contains("multi")) {
    let mark = Array.isArray(chosen[key]) ? chosen[key] : [];
    if (value === "none") mark = mark.includes("none") ? [] : ["none"];
    else {
      mark = mark.filter((v) => v !== "none");
      mark = mark.includes(value) ? mark.filter((v) => v !== value) : [...mark, value];
    }
    if (mark.length) chosen[key] = mark; else delete chosen[key];
  } else if (chosen[key] === value) delete chosen[key]; else chosen[key] = value;
  localStorage.setItem(store, JSON.stringify(chosen));
  paint();
});
document.getElementById("download").addEventListener("click", () => {
  const body = {report: document.body.dataset.report, exported: new Date().toISOString(),
                marks: chosen, items: items};
  const blob = new Blob([JSON.stringify(body, null, 2)], {type: "application/json"});
  const anchor = document.createElement("a");
  anchor.download = "marks-" + document.body.dataset.report + ".json";
  anchor.href = URL.createObjectURL(blob);
  anchor.click();
});
paint();
"""


def write_report(
    scratch: Path, out: Path | None = None, sections: Sequence[str] | None = None
) -> Path:
    """Write the report and return its path (``<scratch>/report.html`` by default).

    ``sections`` names the sections to show, of :data:`~scripts.measure_models.SECTIONS`; all
    of them when it is ``None``. The overview of the runs is always there.
    """
    scratch = scratch.resolve()
    out = (out or scratch / "report.html").resolve()
    shots = {row["shot_id"]: row for row in _lines(scratch / "manifest.jsonl")}
    runs = load_runs(scratch)
    by_kind = {
        kind: [run for run in runs if run.summary["kind"] == kind]
        for kind in ("faces", "saliency", "embedding", "detection", "depth", "aesthetic")
    }
    page = Page(scratch, out, shots)
    builders = {
        "faces": lambda: faces(page, by_kind["faces"]),
        "saliency": lambda: saliency(page, by_kind["saliency"]),
        "embeddings": lambda: embeddings(page, by_kind["embedding"]),
        "placement": lambda: placement(page, by_kind["saliency"]),
        "supporting": lambda: supporting(page, by_kind["detection"]),
        "depth": lambda: depth(page, by_kind["depth"]),
        "aesthetic": lambda: aesthetic(page, by_kind["aesthetic"]),
    }
    wanted = set(sections or SECTIONS)
    body = {name: builders[name]() for name in SECTIONS if name in wanted}
    items = json.dumps(page.items).replace("</", "<\\/")
    proxies = scratch / "proxies.json"
    name = json.loads(proxies.read_text())["roll"] if proxies.is_file() else scratch.name
    document = (
        '<!DOCTYPE html><html lang="en"><head><meta charset="utf-8">'
        f"<title>Model measurements: {_e(name)}</title><style>{_STYLE}</style></head>"
        f'<body data-report="{_e(name)}"><h1>Model measurements: {_e(name)}</h1>'
        '<div id="bar"><b id="count">0</b> marks kept in this browser. '
        '<button type="button" id="download">Download marks</button> '
        "This page shows private photos: keep it on this machine.</div>"
        + asked(body)
        + overview(scratch, runs)
        + "".join(body.values())
        + f'<script type="application/json" id="items">{items}</script>'
        + f"<script>{_SCRIPT}</script></body></html>\n"
    )
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(document)
    return out
