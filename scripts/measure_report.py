"""The HTML report of a measurement run, for John to mark by eye.

A tool for Phase 1's measurements (#76), not product UI. ``write_report`` reads a scratch
folder that ``scripts/measure_models.py`` filled (``manifest.jsonl``, ``results/``) and writes
one HTML file. Pictures are relative links into the scratch folder, nothing is fetched from
anywhere else, and the page holds John's photos: it stays a local file and is never published.

It shows, per candidate:

1. faces: every frame with a face whose blink score is 0.5 or more, worst first, with the boxes;
2. saliency: a sample of frames with the mask laid over them, and every group of two or more
   whose pick would change if it went by sharpness inside the mask;
3. embeddings: the groups of today that would merge at three similarity thresholds.

Each flagged item has Right and Wrong buttons. The choices are kept in the browser's
localStorage and leave it as JSON through "Download marks".
"""

from __future__ import annotations

import html
import json
import math
import os
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np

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


@dataclass(frozen=True, slots=True)
class Run:
    """One candidate's summary and its rows by shot id."""

    summary: dict[str, Any]
    rows: dict[int, dict[str, Any]]

    @property
    def model(self) -> str:
        return str(self.summary["model"])


def _lines(path: Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in path.read_text().splitlines() if line.strip()]


def load_runs(scratch: Path) -> list[Run]:
    runs: list[Run] = []
    for path in sorted((scratch / "results").glob("*.summary.json")):
        summary = json.loads(path.read_text())
        rows_path = path.with_name(f"{summary['model']}.jsonl")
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

    def link(self, relative: str) -> str:
        return Path(os.path.relpath(self.scratch / relative, self.out.parent)).as_posix()

    def thumb(
        self,
        shot_id: int,
        *,
        mask: str | None = None,
        boxes: Iterable[tuple[tuple[float, float, float, float], str, bool]] = (),
        caption: str = "",
    ) -> str:
        shot = self.shots.get(shot_id, {})
        thumb = shot.get("thumb")
        picture = (
            f'<img src="{_e(self.link(thumb))}" alt="{_e(shot.get("key", ""))}" loading="lazy">'
            if thumb
            else '<div class="none">no preview</div>'
        )
        if mask is not None:
            picture += f'<img class="mask" src="{_e(self.link(mask))}" alt="" loading="lazy">'
        for (left, top, width, height), label, flagged in boxes:
            picture += (
                f'<div class="box{" flagged" if flagged else ""}" style="left:{left:.2%};'
                f'top:{top:.2%};width:{width:.2%};height:{height:.2%}">'
                f"<span>{_e(label)}</span></div>"
            )
        title = f"{shot.get('key', shot_id)} · {shot.get('source') or ''}"
        return (
            f'<figure><div class="frame">{picture}</div>'
            f"<figcaption><b>{_e(title)}</b>{caption}</figcaption></figure>"
        )


def _e(text: object) -> str:
    return html.escape(str(text), quote=True)


def marks(key: str, right: str = "Right", wrong: str = "Wrong") -> str:
    return (
        f'<div class="marks" data-key="{_e(key)}"><button type="button" value="right">'
        f'{_e(right)}</button><button type="button" value="wrong">{_e(wrong)}</button></div>'
    )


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
                    s["model"],
                    s["kind"],
                    s["shots"],
                    s["errors"] if not s.get("stopped") else f"{s['errors']} ({s['stopped']})",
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


# --- the page --------------------------------------------------------------------------------

_STYLE = """
body{font:14px/1.4 system-ui,sans-serif;margin:1.5rem;color:#222;background:#fafafa}
h2{margin-top:2.5rem;border-bottom:1px solid #ccc}table{border-collapse:collapse}
td,th{border:1px solid #ddd;padding:.25rem .5rem;text-align:left;vertical-align:top}
.grid{display:flex;flex-wrap:wrap;gap:.75rem}.item,.pair,.merge{background:#fff;
border:1px solid #ddd;padding:.5rem}.pair{display:flex;gap:.75rem;align-items:flex-start;
margin:.5rem 0;flex-wrap:wrap}.merge{margin:.75rem 0}.row{display:flex;gap:.5rem;
flex-wrap:wrap;margin:.25rem 0}figure{margin:0;width:240px}figcaption{font-size:12px}
.frame{position:relative}.frame img{width:100%;display:block}
.frame img.mask{position:absolute;inset:0;height:100%;mix-blend-mode:multiply;opacity:.75}
.box{position:absolute;border:2px solid #2a2;box-sizing:border-box}
.box.flagged{border-color:#d22}.box span{position:absolute;top:-1.2em;left:0;
font-size:10px;background:#fff;white-space:nowrap}.none{height:120px;background:#eee}
.marks button{margin:.25rem .25rem 0 0;padding:.2rem .7rem;border:1px solid #888;
background:#fff;cursor:pointer}.marks button.chosen[value=right]{background:#2a2;color:#fff}
.marks button.chosen[value=wrong]{background:#d22;color:#fff}.note{color:#666;margin:.25rem 0}
#bar{position:sticky;top:0;background:#fafafa;padding:.5rem 0;border-bottom:1px solid #ccc}
"""

_SCRIPT = """
const store = "image-roll-measure-marks:" + document.body.dataset.report;
let chosen = JSON.parse(localStorage.getItem(store) || "{}");
function paint() {
  for (const block of document.querySelectorAll(".marks")) {
    for (const button of block.querySelectorAll("button")) {
      button.classList.toggle("chosen", chosen[block.dataset.key] === button.value);
    }
  }
  document.getElementById("count").textContent = Object.keys(chosen).length;
}
document.addEventListener("click", (event) => {
  const button = event.target.closest(".marks button");
  if (!button) return;
  const key = button.closest(".marks").dataset.key;
  if (chosen[key] === button.value) delete chosen[key]; else chosen[key] = button.value;
  localStorage.setItem(store, JSON.stringify(chosen));
  paint();
});
document.getElementById("download").addEventListener("click", () => {
  const body = {report: document.body.dataset.report, exported: new Date().toISOString(),
                marks: chosen};
  const blob = new Blob([JSON.stringify(body, null, 2)], {type: "application/json"});
  const anchor = document.createElement("a");
  anchor.download = "marks-" + document.body.dataset.report + ".json";
  anchor.href = URL.createObjectURL(blob);
  anchor.click();
});
paint();
"""


def write_report(scratch: Path, out: Path | None = None) -> Path:
    """Write the report and return its path (``<scratch>/report.html`` by default)."""
    scratch = scratch.resolve()
    out = (out or scratch / "report.html").resolve()
    shots = {row["shot_id"]: row for row in _lines(scratch / "manifest.jsonl")}
    runs = load_runs(scratch)
    by_kind = {
        kind: [run for run in runs if run.summary["kind"] == kind]
        for kind in ("faces", "saliency", "embedding")
    }
    page = Page(scratch, out, shots)
    proxies = scratch / "proxies.json"
    name = json.loads(proxies.read_text())["roll"] if proxies.is_file() else scratch.name
    document = (
        '<!DOCTYPE html><html lang="en"><head><meta charset="utf-8">'
        f"<title>Model measurements: {_e(name)}</title><style>{_STYLE}</style></head>"
        f'<body data-report="{_e(name)}"><h1>Model measurements: {_e(name)}</h1>'
        '<div id="bar"><b id="count">0</b> marks kept in this browser. '
        '<button type="button" id="download">Download marks</button> '
        "This page shows private photos: keep it on this machine.</div>"
        + overview(scratch, runs)
        + faces(page, by_kind["faces"])
        + saliency(page, by_kind["saliency"])
        + embeddings(page, by_kind["embedding"])
        + f"<script>{_SCRIPT}</script></body></html>\n"
    )
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(document)
    return out
