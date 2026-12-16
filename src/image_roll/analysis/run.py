"""Analysing a roll, and re-ranking one that has been analysed.

``analyse_roll`` looks at every photo shot through its proxy, groups those shots,
ranks each group and stores the results. A video gets a poster and nothing more:
it is never measured, grouped with photos, scored or ranked (ADR-0021).
``rerank_roll`` redoes only the ranking, from the stored readings, and opens no
image. Both run in the calling process, one image at a time: there are no worker
processes. ``docs/analysis.md`` §1 and §7.

Neither sets a decision. What they store is a suggestion for the reviewer.
"""

from __future__ import annotations

import hashlib
import logging
from collections.abc import Sequence
from dataclasses import asdict, dataclass

from image_roll.analysis.errors import (
    RollFolderMissingError,
    RollNotAnalysableError,
    RollNotAnalysedError,
)
from image_roll.analysis.grouping import Member, difference_hash, group_shots, hash_to_hex
from image_roll.analysis.preview import (
    Proxies,
    RawDecoder,
    RawpyDecoder,
    ensure_proxies,
)
from image_roll.analysis.scoring import (
    Candidate,
    Tuning,
    load_tuning,
    rank_group,
    sharpness_scale,
)
from image_roll.analysis.signals import DEFAULT_SIGNALS, Signal, load_frame
from image_roll.catalogue.analysis_models import (
    AnalysisGroup,
    AnalysisGroupDraft,
    GroupKind,
    ShotAnalysisDraft,
    ShotRanking,
    Suggestion,
)
from image_roll.catalogue.models import (
    REJECT_RETENTION,
    REVIEWABLE_ROLL_STATES,
    FileRecord,
    Roll,
    RollState,
    Shot,
    ShotShape,
)
from image_roll.catalogue.store import Catalogue
from image_roll.config import Settings
from image_roll.progress.record import Phase
from image_roll.progress.writer import Progress

#: The actor on every event analysis logs.
ACTOR = "analysis"
ROLL_ANALYSED = "roll_analysed"
ROLL_RERANKED = "roll_reranked"

logger = logging.getLogger("image_roll.analysis")


@dataclass(frozen=True, slots=True)
class RollSummary:
    """What one run did to one roll."""

    roll: str
    #: Photo shots with an analysis result. Videos are counted apart.
    shots: int = 0
    #: Groups of photos. Each video's group of its own is not counted.
    groups: int = 0
    #: Photo shots that gave no image. They have a result with no score.
    no_preview: int = 0
    #: Video shots. Each has a result with a poster or the reason it has none.
    videos: int = 0
    #: Video shots that gave no poster.
    videos_no_poster: int = 0
    #: Proxies made or reused, posters included.
    previews_made: int = 0
    previews_reused: int = 0
    picks: int = 0
    suggested_rejects: int = 0

    def counts(self) -> dict[str, int]:
        """The numbers, for the event log."""
        return {name: value for name, value in asdict(self).items() if name != "roll"}


#: The states of a roll whose review is over and whose files leave the inbox.
_FINISHED_STATES: frozenset[RollState] = frozenset(
    {RollState.UPLOADED, RollState.NOTHING_KEPT, RollState.CLOSED}
)


def pending_rolls(catalogue: Catalogue) -> list[Roll]:
    """The rolls still waiting for their first analysis, oldest first."""
    return [roll for roll in reversed(catalogue.list_rolls()) if roll.state is RollState.INGESTED]


def analyse_roll(
    settings: Settings,
    catalogue: Catalogue,
    roll_name: str,
    *,
    signals: Sequence[Signal] = DEFAULT_SIGNALS,
    raw_decoder: RawDecoder | None = None,
    progress: Progress | None = None,
) -> RollSummary:
    """Analyse a roll and store the results, replacing any it had.

    A first analysis moves the roll from ``ingested`` to ``analysed``. A video
    gets a poster in a group of its own, and is never scored. A shot that gives
    no image is stored with the reason and no score. Raises an
    :class:`~image_roll.analysis.errors.AnalysisError` for a roll that is past
    review (approved, uploaded, closed), a missing roll folder, an unusable
    tuning file or a preview cache that cannot be written.

    ``progress`` is told each shot looked at and how the run ended
    (``docs/ingest.md`` §9). Left out, nothing is reported.
    """
    report = Progress() if progress is None else progress
    report.start(Phase.ANALYSING)
    try:
        summary = _analyse(settings, catalogue, roll_name, signals, raw_decoder, report)
    except BaseException as error:
        report.fail(error)
        raise
    report.finish(files=summary.shots + summary.videos)
    return summary


def _analyse(
    settings: Settings,
    catalogue: Catalogue,
    roll_name: str,
    signals: Sequence[Signal],
    raw_decoder: RawDecoder | None,
    report: Progress,
) -> RollSummary:
    roll = _reviewable(catalogue, roll_name, "analyse")
    folder = settings.inbox / roll.name
    if not folder.is_dir():
        raise RollFolderMissingError(
            f"Couldn't analyse roll {roll.name!r}: its folder {folder} is missing, so there "
            "are no files to look at.",
            hint="Check that the photos dataset is mounted and that the roll's folder is "
            "still in 00_inbox. A roll under review keeps its folder there until it is closed.",
        )
    tuning = load_tuning(settings.weights_file, signals)
    decoder = raw_decoder if raw_decoder is not None else RawpyDecoder()

    files: dict[int, list[FileRecord]] = {}
    for record in catalogue.list_files(roll_id=roll.id):
        files.setdefault(record.shot_id, []).append(record)
    shots = catalogue.list_shots(roll.id)
    stills = [shot for shot in shots if shot.shape is not ShotShape.VIDEO]
    videos = [shot for shot in shots if shot.shape is ShotShape.VIDEO]
    report.phase(Phase.ANALYSING, files_total=len(shots))
    seen: list[tuple[ShotAnalysisDraft, Proxies | None]] = []
    for shot in stills:
        seen.append(_look_at(settings, roll, shot, files[shot.id], signals, decoder))
        report.advance(files=1)
    posters: list[tuple[ShotAnalysisDraft, Proxies | None]] = []
    for shot in videos:
        posters.append(_poster(settings, roll, shot, files[shot.id], decoder))
        report.advance(files=1)

    by_shot = {draft.shot_id: draft for draft, _ in seen}
    hashes = {shot_id: draft.dhash for shot_id, draft in by_shot.items()}
    grouped = group_shots(
        [
            Member(
                shot_id=shot.id,
                capture_time=shot.capture_time,
                dhash=None if hashes[shot.id] is None else int(str(hashes[shot.id]), 16),
            )
            for shot in stills
        ],
        gap_seconds=tuning.burst_gap_seconds,
        max_distance=tuning.similar_distance,
    )
    # Sharpness ranks on the scale of the whole roll, not of one group (ADR-0025).
    scale = sharpness_scale(_candidate(draft) for draft in by_shot.values())
    groups: list[AnalysisGroupDraft] = []
    for group in grouped:
        members = [by_shot[shot_id] for shot_id in group.shot_ids]
        rankings = rank_group([_candidate(member) for member in members], tuning, scale)
        groups.append(
            AnalysisGroupDraft(
                kind=group.kind,
                shots=tuple(
                    _ranked(member, ranking)
                    for member, ranking in zip(members, rankings, strict=True)
                ),
            )
        )

    photo_groups = len(groups)
    # A video sits alone in a group after the photos' groups: the table gives every row a
    # group, and no ranking ever reads it (docs/analysis.md §2.5).
    groups += [AnalysisGroupDraft(kind=GroupKind.SINGLE, shots=(draft,)) for draft, _ in posters]
    catalogue.replace_roll_analysis(roll.id, groups)
    catalogue.set_roll_state(roll.id, RollState.ANALYSED, actor=ACTOR)
    made = sum(1 for _, proxies in (*seen, *posters) if proxies is not None and not proxies.reused)
    reused = sum(1 for _, proxies in (*seen, *posters) if proxies is not None and proxies.reused)
    summary = _summary(
        roll,
        shots,
        [ranking for group in groups[:photo_groups] for ranking in group.shots],
        groups=photo_groups,
        videos_no_poster=sum(1 for draft, _ in posters if draft.source_file_id is None),
        previews_made=made,
        previews_reused=reused,
    )
    catalogue.record_event(ROLL_ANALYSED, actor=ACTOR, roll_id=roll.id, detail=summary.counts())
    return summary


def rerank_roll(
    settings: Settings,
    catalogue: Catalogue,
    roll_name: str,
    *,
    signals: Sequence[Signal] = DEFAULT_SIGNALS,
) -> RollSummary:
    """Rank an analysed roll again from its stored readings and the tuning file.

    The roll's sharpness scale is rebuilt from the stored raw values (ADR-0025).
    Opens no image and leaves groups, positions, readings and decisions alone. A video's
    group is left out: a video is never ranked. Raises
    :class:`~image_roll.analysis.errors.RollNotAnalysedError` for a roll that
    has not been analysed yet.
    """
    roll = _reviewable(catalogue, roll_name, "re-rank")
    if roll.state is not RollState.ANALYSED:
        raise RollNotAnalysedError(
            f"Couldn't re-rank roll {roll.name!r}: it has not been analysed yet, so there are "
            "no stored readings to rank.",
            hint=f"Analyse it first: image-roll analyse {roll.name}",
        )
    tuning: Tuning = load_tuning(settings.weights_file, signals)
    shots = catalogue.list_shots(roll.id)
    video_ids = {shot.id for shot in shots if shot.shape is ShotShape.VIDEO}
    groups: list[AnalysisGroup] = []
    posters: list[AnalysisGroup] = []
    for group in catalogue.list_analysis_groups(roll.id):
        is_video = any(result.shot_id in video_ids for result in group.shots)
        (posters if is_video else groups).append(group)
    candidates = [
        [Candidate(shot.shot_id, shot.signals, shot.proxy_digest) for shot in group.shots]
        for group in groups
    ]
    # The roll's scale is rebuilt from the stored raw values, so no image is opened.
    scale = sharpness_scale(candidate for members in candidates for candidate in members)
    rankings: list[ShotRanking] = []
    for members in candidates:
        rankings += rank_group(members, tuning, scale)
    catalogue.update_rankings(roll.id, rankings)
    no_preview = sum(1 for group in groups for shot in group.shots if not shot.has_preview)
    videos_no_poster = sum(1 for group in posters for shot in group.shots if not shot.has_preview)
    summary = _summary(
        roll,
        shots,
        rankings,
        groups=len(groups),
        no_preview=no_preview,
        videos_no_poster=videos_no_poster,
    )
    catalogue.record_event(
        ROLL_RERANKED,
        actor=ACTOR,
        roll_id=roll.id,
        detail={
            "shots": summary.shots,
            "groups": summary.groups,
            "picks": summary.picks,
            "suggested_rejects": summary.suggested_rejects,
        },
    )
    return summary


def _reviewable(catalogue: Catalogue, roll_name: str, doing: str) -> Roll:
    """The roll, when its analysis results may still change."""
    roll = catalogue.get_roll(roll_name)
    if roll.state not in REVIEWABLE_ROLL_STATES:
        hint = (
            "Analysis only feeds the review. This roll has been reviewed, and its stored "
            "results can still be read."
        )
        if roll.state in _FINISHED_STATES:
            # Its files have left the inbox, or are about to: nobody should look for them there.
            hint += (
                " Its kept files are under library/. The files of its shots that were not "
                "kept are in "
                f"_rejected/{roll.name} for {REJECT_RETENTION.days} days from the close, "
                "and are then deleted."
            )
        raise RollNotAnalysableError(
            f"Couldn't {doing} roll {roll.name!r}: it is '{roll.state}', and a roll's analysis "
            "is fixed once the roll is approved. Nothing was changed.",
            hint=hint,
        )
    return roll


def _look_at(
    settings: Settings,
    roll: Roll,
    shot: Shot,
    files: Sequence[FileRecord],
    signals: Sequence[Signal],
    decoder: RawDecoder,
) -> tuple[ShotAnalysisDraft, Proxies | None]:
    """Make or reuse one shot's proxies and measure the preview. Never fails the roll."""
    outcome = ensure_proxies(settings, roll, files, raw_decoder=decoder)
    if isinstance(outcome, Proxies) and outcome.reused:
        try:
            return _measure(shot, outcome, signals), outcome
        except Exception:
            # A cache entry that no longer decodes: make it again from the original, once.
            outcome = ensure_proxies(settings, roll, files, raw_decoder=decoder, rebuild=True)
    if isinstance(outcome, Proxies):
        return _measure(shot, outcome, signals), outcome
    return ShotAnalysisDraft(shot_id=shot.id, no_preview_reason=outcome.reason), None


def _poster(
    settings: Settings,
    roll: Roll,
    shot: Shot,
    files: Sequence[FileRecord],
    decoder: RawDecoder,
) -> tuple[ShotAnalysisDraft, Proxies | None]:
    """Make or reuse a video's poster. Nothing is measured. Never fails the roll.

    A video with no poster is logged with its reason, which is also stored.
    """
    outcome = ensure_proxies(settings, roll, files, raw_decoder=decoder)
    if isinstance(outcome, Proxies):
        return ShotAnalysisDraft(shot_id=shot.id, source_file_id=outcome.source.id), outcome
    logger.warning("Roll %s: video %s has no poster. %s", roll.name, shot.key, outcome.reason)
    return ShotAnalysisDraft(shot_id=shot.id, no_preview_reason=outcome.reason), None


def _measure(shot: Shot, proxies: Proxies, signals: Sequence[Signal]) -> ShotAnalysisDraft:
    """Open the cached preview once and take every reading from it."""
    frame = load_frame(proxies.preview)
    return ShotAnalysisDraft(
        shot_id=shot.id,
        source_file_id=proxies.source.id,
        dhash=hash_to_hex(difference_hash(frame.image)),
        proxy_digest=hashlib.sha256(proxies.preview.read_bytes()).hexdigest(),
        signals=tuple(signal.measure(frame).named(signal.name) for signal in signals),
    )


def _candidate(draft: ShotAnalysisDraft) -> Candidate:
    return Candidate(draft.shot_id, draft.signals, draft.proxy_digest)


def _ranked(draft: ShotAnalysisDraft, ranking: ShotRanking) -> ShotAnalysisDraft:
    return ShotAnalysisDraft(
        shot_id=draft.shot_id,
        source_file_id=draft.source_file_id,
        no_preview_reason=draft.no_preview_reason,
        dhash=draft.dhash,
        proxy_digest=draft.proxy_digest,
        signals=draft.signals,
        rank=ranking.rank,
        score=ranking.score,
        suggestion=ranking.suggestion,
        suggestion_reason=ranking.suggestion_reason,
    )


def _summary(
    roll: Roll,
    shots: Sequence[Shot],
    rankings: Sequence[ShotAnalysisDraft | ShotRanking],
    *,
    groups: int,
    no_preview: int | None = None,
    videos_no_poster: int = 0,
    previews_made: int = 0,
    previews_reused: int = 0,
) -> RollSummary:
    if no_preview is None:
        no_preview = sum(
            1
            for ranking in rankings
            if isinstance(ranking, ShotAnalysisDraft) and ranking.source_file_id is None
        )
    return RollSummary(
        roll=roll.name,
        shots=len(rankings),
        groups=groups,
        no_preview=no_preview,
        videos=sum(1 for shot in shots if shot.shape is ShotShape.VIDEO),
        videos_no_poster=videos_no_poster,
        previews_made=previews_made,
        previews_reused=previews_reused,
        picks=sum(1 for ranking in rankings if ranking.suggestion is Suggestion.PICK),
        suggested_rejects=sum(1 for ranking in rankings if ranking.suggestion is Suggestion.REJECT),
    )
