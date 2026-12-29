"""The JSON the API returns for rolls and shots, built from catalogue rows.

One function builds a shot wherever it appears, so the contact sheet, the shot
page and the tuning responses agree on every field. ``docs/api.md`` §4 shows
each shape.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence, Set
from typing import Any

from image_roll.analysis.preview import ProxySize
from image_roll.analysis.scoring import displayed_reasons
from image_roll.catalogue.analysis_models import (
    AnalysisGroup,
    ShotAnalysis,
    ShotRanking,
    Suggestion,
)
from image_roll.catalogue.edit import originals
from image_roll.catalogue.models import (
    REJECT_RETENTION,
    REVIEWABLE_ROLL_STATES,
    Decision,
    FileKind,
    FileRecord,
    Roll,
    RollState,
    Shot,
    ShotShape,
    Stage,
)
from image_roll.catalogue.store import Catalogue, FoundShot
from image_roll.config import Settings
from image_roll.finished.freeze import changes_the_photo
from image_roll.promote.promote import kept_shots
from image_roll.search import shots as shot_query
from image_roll.upload.immich_go import (
    FAILED_MARKER,
    MARKERS,
    READY_MARKER,
    UPLOADED_MARKER,
    UPLOADING_MARKER,
    OutboxScan,
    scan_outbox,
)
from image_roll.web import edits, review
from image_roll.web.edited import EditedPictures
from image_roll.web.finished import cannot_be_finished, finished_photos

type Json = dict[str, Any]

#: The stages of a file that was not kept and has left its roll: its preview is gone.
_DISCARDED_STAGES = frozenset({Stage.SET_ASIDE, Stage.DELETED})
#: The stages of a file that promote kept.
_KEPT_STAGES = frozenset({Stage.PROMOTED, Stage.UPLOADED, Stage.ARCHIVED})

#: What became of a shot once its roll is past review (``docs/api.md`` §4.3).
KEPT = "kept"
NOT_KEPT = "not_kept"
SET_ASIDE = "set_aside"
DELETED = "deleted"

#: Analysis stores its suggestion of a clear failure as ``reject``. The API says ``skip``:
#: the review app has no reject (ADR-0013), and the hint is not a decision.
_SUGGESTIONS: Mapping[Suggestion, str] = {
    Suggestion.NONE: "none",
    Suggestion.PICK: "pick",
    Suggestion.REJECT: "skip",
}

#: What the badge on a frame says for a rendered format. Any other format is upper-cased.
_SHORT_NAMES: Mapping[str, str] = {"jpeg": "JPG"}
_UPLOAD_STATUS: Mapping[str, str] = {
    READY_MARKER: "ready",
    UPLOADING_MARKER: "uploading",
    FAILED_MARKER: "failed",
    # The upload itself is done. Until the catalogue records it, the roll is not finished.
    UPLOADED_MARKER: "uploading",
}


def outcomes(
    catalogue: Catalogue, roll: Roll, shots: Sequence[Shot], files: Sequence[FileRecord]
) -> dict[int, str | None]:
    """What became of each shot: ``None`` while its roll is under review, then ``kept``,
    ``not_kept``, ``set_aside`` or ``deleted``.

    Past the approval the decisions no longer say it: a roll promoted with "keep
    everything" kept its undecided shots, and so did a roll approved before
    ADR-0013. An approved roll is asked of promote, which knows the rule the roll
    was approved with. Every later state is read from the files' stages.
    """
    stages: dict[int, set[Stage]] = {shot.id: set() for shot in shots}
    for record in files:
        if record.shot_id in stages:
            stages[record.shot_id].add(record.stage)
    return _outcomes(catalogue, roll, shots, stages)


def _outcomes(
    catalogue: Catalogue, roll: Roll, shots: Sequence[Shot], stages: Mapping[int, Set[Stage]]
) -> dict[int, str | None]:
    """:func:`outcomes`, from the stages of each shot's files."""
    if roll.state in REVIEWABLE_ROLL_STATES:
        return {shot.id: None for shot in shots}
    if roll.state is RollState.APPROVED:
        kept = kept_shots(catalogue, roll, list(shots))
        return {shot.id: KEPT if shot.id in kept else NOT_KEPT for shot in shots}
    return {shot.id: _outcome(set(stages.get(shot.id, ()))) for shot in shots}


def _outcome(stages: set[Stage]) -> str:
    if stages & _KEPT_STAGES:
        return KEPT
    if stages and stages <= {Stage.DELETED}:
        return DELETED
    if stages and stages <= _DISCARDED_STAGES:
        return SET_ASIDE
    return NOT_KEPT


def counts(shots: Sequence[Shot], became: Mapping[int, str | None] | None = None) -> Json:
    """The numbers in the contact sheet's header.

    Under review ``kept`` counts the shots marked keep, and ``not_kept`` every
    other shot: what an approval now would keep and would not. ``became`` is
    :func:`outcomes` for a roll past review: the counts then say what the
    approval did. ``deleted`` counts the shots whose files are gone from disk.
    ``not_viewed`` counts the shots under review that are neither kept nor viewed (ADR-0056).
    """
    if became is None or all(outcome is None for outcome in became.values()):
        kept = sum(1 for shot in shots if shot.decision is Decision.KEEP)
        not_viewed = sum(
            1 for shot in shots if shot.decision is not Decision.KEEP and not shot.viewed
        )
        deleted = 0
    else:
        not_viewed = 0
        kept = sum(1 for shot in shots if became.get(shot.id) == KEPT)
        deleted = sum(1 for shot in shots if became.get(shot.id) == DELETED)
    return {
        "shots": len(shots),
        "kept": kept,
        "not_kept": len(shots) - kept,
        "not_viewed": not_viewed,
        "deleted": deleted,
        "videos": sum(1 for shot in shots if shot.shape is ShotShape.VIDEO),
    }


def upload_status(settings: Settings, roll: Roll, scan: OutboxScan) -> Json:
    """Where the roll's upload stands, from the marker file in its outbox folder.

    A roll whose upload finished and was not recorded (``UPLOADED``, in the
    outbox or in ``30_done``) shows as ``uploading`` with the command that
    finishes it, while the catalogue still has it as approved.
    """
    folder = settings.outbox / roll.name
    marker = next((name for name in MARKERS if (folder / name).exists()), None)
    reason = dict(scan.skipped).get(roll.name)
    if roll.name in scan.unrecorded and roll.state is RollState.APPROVED:
        marker = UPLOADED_MARKER
        reason = (
            "its upload finished and the catalogue does not record it yet. Run: "
            f"image-roll upload {roll.name}"
        )
    return {
        "status": _UPLOAD_STATUS.get(marker or "", "none"),
        "reason": None if reason is None else reason[:1].upper() + reason[1:],
    }


def roll_summary(
    settings: Settings,
    catalogue: Catalogue,
    roll: Roll,
    shots: Sequence[Shot],
    scan: OutboxScan | None = None,
    files: Sequence[FileRecord] | None = None,
) -> Json:
    """One roll as the roll list shows it.

    ``files`` are the roll's files, when the caller has read them already. A
    roll past review needs them: its counts, ``set_aside`` and ``not_in_immich``
    are read from them. A roll under review does not, and they are not read for it.
    """
    closed = roll.state is RollState.CLOSED
    if files is None:
        reviewable = roll.state in REVIEWABLE_ROLL_STATES
        files = () if reviewable else catalogue.list_files(roll_id=roll.id)
    return {
        "name": roll.name,
        "source": roll.source,
        "state": roll.state.value,
        "reviewable": roll.state in REVIEWABLE_ROLL_STATES,
        "created_at": roll.created_at.isoformat(),
        "counts": counts(shots, outcomes(catalogue, roll, shots, files)),
        "upload": upload_status(
            settings, roll, scan if scan is not None else scan_outbox(settings)
        ),
        "closed": closed,
        "retention_days": REJECT_RETENTION.days,
        "set_aside": _set_aside(settings, roll, files) if closed else None,
        "not_in_immich": _not_in_immich(settings, files)
        if roll.state in _UPLOAD_RECORDED
        else None,
        "finished_photos": None
        if roll.state in REVIEWABLE_ROLL_STATES
        else finished_photos(settings, catalogue, roll.name),
    }


#: The roll states whose upload the catalogue records, so whose files not in Immich are known.
_UPLOAD_RECORDED = frozenset({RollState.UPLOADED, RollState.CLOSED})


def _not_in_immich(settings: Settings, files: Sequence[FileRecord]) -> Json:
    """The roll's kept files Immich does not hold (ADR-0014), as the catalogue records them.

    Read from each file's row, never from immich-go's log. A copy's place is given
    relative to the photos root, never as a path on the server.
    """
    listed = [
        {
            "path": str(record.rel_path),
            "library_path": None
            if record.library_path is None
            else (settings.library / record.library_path)
            .relative_to(settings.photos_root)
            .as_posix(),
            "reason": record.not_in_immich,
        }
        for record in files
        if record.not_in_immich is not None
    ]
    return {"count": len(listed), "files": listed}


def _set_aside(settings: Settings, roll: Roll, files: Sequence[FileRecord]) -> Json | None:
    """Where a closed roll's set-aside files are and when they go. ``None`` when it has none.

    Each file's stage is read, never a shot's decision: a roll promoted with
    "keep everything" has undecided shots and nothing set aside. The folder is
    given relative to the photos root, never as a path on the server.
    """
    aside = [
        record
        for record in files
        if record.stage is Stage.SET_ASIDE and record.set_aside_at is not None
    ]
    times = [record.set_aside_at for record in aside if record.set_aside_at is not None]
    if not times:
        return None
    when = min(times)  # the close sets every file of a roll aside at one time
    folder = (settings.rejected / roll.name).relative_to(settings.photos_root)
    return {
        "path": folder.as_posix(),
        "files": len(aside),
        "shots": len({record.shot_id for record in aside}),
        "set_aside_at": when.isoformat(),
        "delete_after": (when + REJECT_RETENTION).isoformat(),
    }


def roll_list(settings: Settings, catalogue: Catalogue) -> Json:
    scan = scan_outbox(settings)
    return {
        "rolls": [
            roll_summary(settings, catalogue, roll, catalogue.list_shots(roll.id), scan)
            for roll in catalogue.list_rolls()
        ]
    }


def roll_detail(
    settings: Settings,
    catalogue: Catalogue,
    roll: Roll,
    pictures: EditedPictures,
    rankings: Mapping[int, ShotRanking] | None = None,
) -> Json:
    """A roll arranged for the contact sheet: groups, then the shots analysis did not score.

    A video's result sits alone in a group of its own (``docs/analysis.md`` §2.5).
    That group is left out of ``groups`` and the video is listed in ``not_scored``,
    with its result, as a shot of a roll not analysed yet is listed with none.

    ``rankings`` replaces the stored rank, score and suggestion of the shots it
    names. A ranking preview passes it, and nothing is stored.
    """
    shots = catalogue.list_shots(roll.id)
    by_id = {shot.id: shot for shot in shots}
    frames = {shot.id: number for number, shot in enumerate(shots, start=1)}
    files: dict[int, list[FileRecord]] = {shot.id: [] for shot in shots}
    records = catalogue.list_files(roll_id=roll.id)
    for record in records:
        files[record.shot_id].append(record)
    overrides = rankings or {}
    became = outcomes(catalogue, roll, shots, records)
    edited = catalogue.edits_of_roll(roll.id)
    pictures_of = pictures.of_roll(catalogue, roll, edited)

    def shot_json(shot: Shot, analysis: ShotAnalysis | None) -> Json:
        found = originals(shot.shape, files[shot.id])
        body = shot_summary(
            shot,
            files[shot.id],
            frames[shot.id],
            analysis,
            overrides.get(shot.id),
            outcome=became[shot.id],
            edited=edits.is_edited(found, edited),
        )
        if body["thumb_url"] is not None:
            body["edited_pictures"] = pictures_of(shot, files[shot.id])
        return body

    groups = catalogue.list_analysis_groups(roll.id)
    results: dict[int, ShotAnalysis] = {}
    grouped: set[int] = set()
    group_list: list[Json] = []
    for group in groups:
        results.update((result.shot_id, result) for result in group.shots)
        if any(by_id[result.shot_id].shape is ShotShape.VIDEO for result in group.shots):
            continue
        grouped.update(result.shot_id for result in group.shots)
        listed = [shot_json(by_id[result.shot_id], result) for result in group.shots]
        listed.sort(key=_best_first)
        group_list.append(_group_json(group, listed, by_id))
    summary = roll_summary(settings, catalogue, roll, shots, files=records)
    summary.update(review.steps(catalogue, roll))
    summary["cannot_be_finished"] = (
        cannot_be_finished(settings, roll, shots, files, edited)
        if roll.state in REVIEWABLE_ROLL_STATES
        else None
    )
    return {
        "roll": summary,
        "groups": group_list,
        "not_scored": [
            shot_json(shot, results.get(shot.id)) for shot in shots if shot.id not in grouped
        ],
    }


def _best_first(shot: Json) -> tuple[int, int, int]:
    """Ranked shots by rank, then the shots with no score in capture order."""
    analysis = shot["analysis"]
    if analysis["rank"] is None:
        return (1, 0, analysis["position"])
    return (0, analysis["rank"], analysis["position"])


def _group_json(group: AnalysisGroup, listed: list[Json], by_id: Mapping[int, Shot]) -> Json:
    times = [
        time for result in group.shots if (time := by_id[result.shot_id].capture_time) is not None
    ]
    picks = [
        shot["id"]
        for shot in listed
        if shot["analysis"]["suggestion"] == _SUGGESTIONS[Suggestion.PICK]
    ]
    return {
        "id": group.id,
        "position": group.position,
        "kind": group.kind.value,
        "capture_time": min(times).isoformat() if times else None,
        "pick_shot_id": picks[0] if picks else None,
        "shots": listed,
    }


def shot_summary(
    shot: Shot,
    files: Sequence[FileRecord],
    frame: int,
    analysis: ShotAnalysis | None,
    ranking: ShotRanking | None = None,
    *,
    outcome: str | None = None,
    edited: bool = False,
) -> Json:
    """A shot as the contact sheet draws it.

    ``decision`` is ``keep`` or ``undecided``: a ``reject`` stored by an earlier
    release reads as undecided (ADR-0013). ``outcome`` is the shot's entry in
    :func:`outcomes`.

    A shot whose files are all set aside or deleted has no preview to show: the
    close removed it from the cache. Its URLs are ``null``, and ``has_preview``
    under ``analysis`` still says whether analysis made one.
    """
    discarded = bool(files) and all(record.stage in _DISCARDED_STAGES for record in files)
    has_preview = analysis is not None and analysis.has_preview and not discarded
    return {
        "id": shot.id,
        "key": shot.key,
        "name": shot.key.rsplit("/", 1)[-1],
        "frame": frame,
        "shape": shot.shape.value,
        "decision": shot.decision.shown.value,
        # A kept shot's stars, 1 to 5, or None. Only a kept shot holds any (ADR-0022).
        "rating": shot.rating,
        # Whether the reviewer moved on from it or decided on it (ADR-0056).
        "viewed": shot.viewed,
        # Whether it has a saved edit that changes the photo (ADR-0046).
        "edited": edited,
        "outcome": outcome,
        "capture_time": None if shot.capture_time is None else shot.capture_time.isoformat(),
        "format_label": format_label(files),
        "formats": [{"kind": record.kind.value, "format": record.format} for record in files],
        "duration_seconds": next(
            (
                record.metadata.duration_seconds
                for record in files
                if record.metadata.duration_seconds is not None
            ),
            None,
        ),
        "resolution": video_resolution(files) if shot.shape is ShotShape.VIDEO else None,
        "analysis": None if analysis is None else _analysis_json(analysis, ranking),
        "thumb_url": _preview_url(shot, ProxySize.THUMBNAIL) if has_preview else None,
        "preview_url": _preview_url(shot, ProxySize.PREVIEW) if has_preview else None,
        # The photo with its edit. Who knows the edit puts it in (``image_roll.web.edited``).
        "edited_pictures": None,
    }


#: A ``Rotation`` exiftool reads from a video that turns it a quarter: its width and height swap.
_QUARTER_TURNS = frozenset({90, 270, -90, -270})


def video_resolution(files: Sequence[FileRecord]) -> Json | None:
    """The size of the shot's video as it is shown: ``{"width": 1080, "height": 1920}``.

    It is exiftool's stored width and height from ingest, swapped when the
    file's ``Rotation`` is a quarter turn (a phone's portrait clip). ``None``
    when no video file of the shot has both.
    """
    for record in files:
        metadata = record.metadata
        if record.kind is not FileKind.VIDEO or metadata.width is None or metadata.height is None:
            continue
        width, height = metadata.width, metadata.height
        if metadata.extra.get("Rotation") in _QUARTER_TURNS:
            width, height = height, width
        return {"width": width, "height": height}
    return None


def _preview_url(shot: Shot, size: ProxySize) -> str:
    return f"/api/shots/{shot.id}/preview?size={size.value}"


def _analysis_json(analysis: ShotAnalysis, ranking: ShotRanking | None) -> Json:
    ranked = ranking if ranking is not None else analysis
    return {
        "position": analysis.position,
        "rank": ranked.rank,
        "score": ranked.score,
        "reasons": list(displayed_reasons(analysis.reasons, ranked.suggestion_reason)),
        "suggestion": _SUGGESTIONS[ranked.suggestion],
        "suggestion_reason": ranked.suggestion_reason,
        "has_preview": analysis.has_preview,
        "no_preview_reason": analysis.no_preview_reason,
    }


def format_label(files: Sequence[FileRecord]) -> str:
    """The shot's formats for a badge: ``RAW+JPG``, ``HEIC``, ``JPG+MOV``.

    Every RAW format reads ``RAW``. Sidecars are left out, unless the shot is
    nothing else.
    """
    parts: list[str] = []
    if any(record.kind is FileKind.RAW for record in files):
        parts.append("RAW")
    for kind in (FileKind.RENDERED, FileKind.VIDEO, FileKind.OTHER):
        parts += [_short(record) for record in files if record.kind is kind]
    if not parts:
        parts = [_short(record) for record in files]
    return "+".join(dict.fromkeys(parts))


def _short(record: FileRecord) -> str:
    return _SHORT_NAMES.get(record.format, record.format.upper())


def shot_detail(
    settings: Settings, catalogue: Catalogue, shot: Shot, pictures: EditedPictures
) -> Json:
    """One shot in full: the contact sheet's fields, its files, its edit and every signal."""
    roll = catalogue.get_roll_by_id(shot.roll_id)
    files = catalogue.list_files(shot_id=shot.id)
    frame = 1 + [other.id for other in catalogue.list_shots(roll.id)].index(shot.id)
    analysis = catalogue.get_shot_analysis(shot.id)
    outcome = outcomes(catalogue, roll, [shot], files)[shot.id]
    edit = catalogue.edit_of(shot.id)
    found = originals(shot.shape, files)
    edited = found is not None and edit is not None and changes_the_photo(edit, found)
    body = shot_summary(shot, files, frame, analysis, outcome=outcome, edited=edited)
    body["roll"] = roll.name
    body["make"] = shot.make
    body["model"] = shot.model
    body["files"] = [_file_json(record) for record in files]
    body["edit"] = edits.edit_json(settings, roll.name, shot, files, edit)
    if edited:
        body["edited_pictures"] = pictures.of_shot(catalogue, shot)
    if analysis is not None:
        body["analysis"]["analysed_at"] = analysis.analysed_at.isoformat()
        body["analysis"]["signals"] = [
            {
                "name": signal.name,
                "value": signal.value,
                "score": signal.score,
                "reasons": list(signal.reasons),
            }
            for signal in analysis.signals
        ]
    return {"shot": body}


def _stage_name(stage: Stage) -> str:
    """A file's stage as the API names it.

    The catalogue's stage ``rejected`` (a file promote did not keep, still in the inbox) is
    sent as ``not_kept``: no payload says "rejected" (ADR-0013). Every other stage keeps its
    name.
    """
    return NOT_KEPT if stage is Stage.REJECTED else stage.value


def _file_json(record: FileRecord) -> Json:
    metadata = record.metadata
    return {
        "id": record.id,
        "path": str(record.rel_path),
        "name": record.rel_path.name,
        "kind": record.kind.value,
        "format": record.format,
        "size": record.size,
        "stage": _stage_name(record.stage),
        "sha256": record.sha256,
        "metadata": {
            "capture_time": (
                None if metadata.capture_time is None else metadata.capture_time.isoformat()
            ),
            "utc_offset_minutes": metadata.utc_offset_minutes,
            "make": metadata.make,
            "model": metadata.model,
            "width": metadata.width,
            "height": metadata.height,
            "duration_seconds": metadata.duration_seconds,
            "codec": metadata.codec,
            "content_identifier": metadata.content_identifier,
            "extra": dict(metadata.extra),
        },
    }


def shot_search(
    catalogue: Catalogue, raw: str, roll: Roll | None, pictures: EditedPictures
) -> Json:
    """The shots a search finds, in ``roll`` or in every roll (``docs/api.md`` §4.14)."""
    query = shot_query.read_query(raw)
    found = [] if query is None else _shown_shots(catalogue, query)
    inside = found if roll is None else [each for each in found if each[0].roll.id == roll.id]
    listed = inside[: shot_query.SHOWN]
    edited = pictures.of_found(
        catalogue, [(each.roll, each.shot) for each, *_ in listed if _has_picture(each)]
    )
    return {
        "query": " ".join(raw.split()),
        "matched": None if query is None or query.word is None else query.word.label,
        "roll": None if roll is None else roll.name,
        "count": len(inside),
        "other_rolls": None if roll is None else len(found) - len(inside),
        "shots": [
            {**_found_json(*each), "edited_pictures": edited.get(each[0].shot.id)}
            for each in listed
        ],
    }


type _Shown = tuple[FoundShot, str | None, str, list[str]]


def _shown_shots(catalogue: Catalogue, query: shot_query.Query) -> list[_Shown]:
    """Each shot the catalogue finds that shows what the query names, with its outcome,
    its state and the reasons its tile shows."""
    found = catalogue.search_shots(query.match())
    by_roll: dict[int, list[FoundShot]] = {}
    for each in found:
        by_roll.setdefault(each.roll.id, []).append(each)
    became: dict[int, str | None] = {}
    for listed in by_roll.values():
        stages = {each.shot.id: each.stages for each in listed}
        became.update(_outcomes(catalogue, listed[0].roll, [each.shot for each in listed], stages))
    shown: list[_Shown] = []
    for each in found:
        outcome = became[each.shot.id]
        state = _state(each.shot, outcome)
        reasons = _tile_reasons(each)
        if query.shows(reasons, state, under_review=outcome is None):
            shown.append((each, outcome, state, reasons))
    return shown


def _state(shot: Shot, outcome: str | None) -> str:
    """The contact sheet's word for the shot: kept, rejected or not viewed (ADR-0056).

    Past review nothing is "not viewed": the approval kept the shot or did not.
    """
    if outcome is None:
        if shot.decision is Decision.KEEP:
            return shot_query.KEPT
        return shot_query.REJECTED if shot.viewed else shot_query.NOT_VIEWED
    return shot_query.KEPT if outcome == KEPT else shot_query.REJECTED


def _tile_reasons(found: FoundShot) -> list[str]:
    """What the shot's tile shows: its signals' reasons, then why it is a suggested skip."""
    if found.position is None:
        return []
    reasons = list(displayed_reasons(found.reasons, found.suggestion_reason))
    why = found.suggestion_reason
    if found.suggestion is Suggestion.REJECT and why is not None and why not in reasons:
        reasons.append(why)
    return reasons


def _has_picture(found: FoundShot) -> bool:
    discarded = bool(found.stages) and found.stages <= _DISCARDED_STAGES
    return found.has_preview and not discarded


def _found_json(found: FoundShot, outcome: str | None, state: str, reasons: list[str]) -> Json:
    shot = found.shot
    # A video's result holds its poster only: it is in no group of the sheet and never suggested.
    video = shot.shape is ShotShape.VIDEO
    group = None
    if found.group_id is not None and not video:
        group = {
            "id": found.group_id,
            "position": found.group_position,
            "size": found.group_size,
        }
    return {
        "id": shot.id,
        "roll": found.roll.name,
        "key": shot.key,
        "name": shot.key.rsplit("/", 1)[-1],
        "frame": found.frame,
        "shape": shot.shape.value,
        "capture_time": None if shot.capture_time is None else shot.capture_time.isoformat(),
        "make": shot.make,
        "model": shot.model,
        "group": group,
        "reasons": reasons,
        "suggestion": None if found.suggestion is None or video else _SUGGESTIONS[found.suggestion],
        "decision": shot.decision.shown.value,
        "viewed": shot.viewed,
        "outcome": outcome,
        "state": state,
        "thumb_url": _preview_url(shot, ProxySize.THUMBNAIL) if _has_picture(found) else None,
    }
