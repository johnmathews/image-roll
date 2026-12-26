"""Analysing a roll, and re-ranking one that has been analysed.

``analyse_roll`` looks at every photo shot through its proxy, groups those shots,
ranks each group and stores the results. A video gets a poster and nothing more:
it is never measured, grouped with photos, scored or ranked (ADR-0021). The cheap
signals are measured in one pass over the roll; each model pass then takes a
pass of its own, one model at a time (``model_passes``), and may hand small
per-shot results to the passes after it, in memory; so does the look-alike pass,
whose embeddings grouping reads. ``rerank_roll`` redoes only
the ranking, from the stored readings, and opens no image and no model, so it
does not regroup. Both run in the calling process, one image at a time: there
are no worker processes. ``docs/analysis.md`` §1, §3, §4.1 and §7.

Neither sets a decision. What they store is a suggestion for the reviewer.
"""

from __future__ import annotations

import hashlib
import logging
from collections.abc import Callable, Mapping, Sequence
from dataclasses import asdict, dataclass, field, replace
from functools import partial
from time import perf_counter
from typing import Any

from numpy.typing import NDArray

from image_roll.analysis.errors import (
    ModelFileError,
    RollFolderMissingError,
    RollNotAnalysableError,
    RollNotAnalysedError,
)
from image_roll.analysis.grouping import (
    Embedding,
    Member,
    difference_hash,
    group_shots,
    hash_to_hex,
)
from image_roll.analysis.model_passes import (
    DEFAULT_LOOK_ALIKES,
    DEFAULT_MODEL_SIGNALS,
    ModelPass,
    ModelSignal,
    SessionOpener,
    SignalPass,
    files_not_ready,
    readings_of,
    run_model_pass,
    run_signal_pass,
    signal_pass,
)
from image_roll.analysis.models import FETCH_COMMAND, ModelCheck, ModelState, open_session
from image_roll.analysis.preview import (
    Proxies,
    RawDecoder,
    RawpyDecoder,
    ensure_proxies,
    write_overlay,
)
from image_roll.analysis.scoring import (
    TUNED_SIGNALS,
    Candidate,
    Tuning,
    load_tuning,
    rank_group,
    roll_scales,
)
from image_roll.analysis.signals import DEFAULT_SIGNALS, Signal, Weighted, load_frame
from image_roll.analysis.subject import soft_on_subject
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
from image_roll.heavy_work import analysis_turn
from image_roll.progress.record import Phase
from image_roll.progress.writer import Progress

#: The actor on every event analysis logs.
ACTOR = "analysis"
ROLL_ANALYSED = "roll_analysed"
ROLL_RERANKED = "roll_reranked"
#: The keys of ``RollSummary.seconds`` that are not a model pass's name.
CHEAP_PASS = "cheap_pass"
TOTAL = "total"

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
    #: How long an analysis took, in seconds: ``cheap_pass`` (every shot's proxies and cheap
    #: signals, and every video's poster), each model pass under its name, the look-alike pass
    #: under its name (``look_alikes``), then ``total``. Empty for a re-rank.
    #: No two runs take the same time, so it is not compared.
    seconds: Mapping[str, float] = field(default_factory=dict, compare=False)

    def counts(self) -> dict[str, int]:
        """The numbers."""
        return {
            name: value for name, value in asdict(self).items() if name not in ("roll", "seconds")
        }

    def detail(self) -> dict[str, Any]:
        """What the event log keeps of an analysis: the numbers, then the seconds."""
        return {**self.counts(), "seconds": dict(self.seconds)}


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
    model_signals: Sequence[ModelSignal | SignalPass] = DEFAULT_MODEL_SIGNALS,
    look_alikes: ModelPass[Embedding] | None = DEFAULT_LOOK_ALIKES,
    open_model: SessionOpener = open_session,
    raw_decoder: RawDecoder | None = None,
    progress: Progress | None = None,
) -> RollSummary:
    """Analyse a roll and store the results, replacing any it had.

    A first analysis moves the roll from ``ingested`` to ``analysed``. A video
    gets a poster in a group of its own, and is never scored. A shot that gives
    no image is stored with the reason and no score. Raises an
    :class:`~image_roll.analysis.errors.AnalysisError` for a roll that is past
    review (approved, uploaded, closed), a missing roll folder, a model file that
    a model pass needs and is missing or the wrong size, an unusable tuning file
    or a preview cache that cannot be written. All but the last are raised before
    any image is opened. So is the ``ValueError`` for passes whose names clash, or
    a pass that reads a shared result no pass before it gives. The server has the memory for
    an analysis or a render. While the app's queue renders a photo, this waits for that photo
    before anything is read. While a render that a person started runs, or when that photo
    takes too long, a :class:`~image_roll.heavy_work.BusyError` is raised.

    The cheap ``signals`` are measured in one pass over the roll. Each of
    ``model_signals``, model signals and signal passes, then takes a pass of its
    own, in that order, and ``look_alikes`` last: ``open_model`` opens each
    pass's models with ``settings.analysis_threads`` threads, and they are let go
    before the next one's open. A signal pass may give several readings, and hand
    small per-shot results to the passes after it, which the run keeps in memory
    until it ends (``docs/analysis.md`` §4.1). Those the shot view's overlay draws are
    written beside each photo's previews first (``docs/analysis.md`` §2.6). The look-alike
    pass's embeddings merge groups whose frames look alike (``docs/analysis.md``
    §3). ``None`` merges none, as before look-alikes were built. ``progress``
    is told each shot looked at, in each pass, and how the run ended
    (``docs/ingest.md`` §9). Left out, nothing is reported.
    """
    report = Progress() if progress is None else progress
    report.start(Phase.ANALYSING)
    try:
        with analysis_turn(settings, alive=report.tick):
            summary = _analyse(
                settings,
                catalogue,
                roll_name,
                signals,
                model_signals,
                look_alikes,
                open_model,
                raw_decoder,
                report,
            )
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
    model_signals: Sequence[ModelSignal | SignalPass],
    look_alikes: ModelPass[Embedding] | None,
    open_model: SessionOpener,
    raw_decoder: RawDecoder | None,
    report: Progress,
) -> RollSummary:
    began = perf_counter()
    passes = [signal_pass(model) for model in model_signals]
    _check_names(signals, passes, look_alikes)
    _check_order(passes)
    roll = _reviewable(catalogue, roll_name, "analyse")
    folder = settings.inbox / roll.name
    if not folder.is_dir():
        raise RollFolderMissingError(
            f"Couldn't analyse roll {roll.name!r}: its folder {folder} is missing, so there "
            "are no files to look at.",
            hint="Check that the photos dataset is mounted and that the roll's folder is "
            "still in 00_inbox. A roll under review keeps its folder there until it is closed.",
        )
    shots = catalogue.list_shots(roll.id)
    stills = [shot for shot in shots if shot.shape is not ShotShape.VIDEO]
    videos = [shot for shot in shots if shot.shape is ShotShape.VIDEO]
    # Every model file is checked before any image is opened or tuning file written. A roll
    # with no photo shot gives no pass a preview, so no model would open: nothing is checked.
    if stills:
        _check_model_files(
            settings, roll, [*passes, *([] if look_alikes is None else [look_alikes])]
        )
    tuning = load_tuning(settings.weights_file, _tuned(signals, readings_of(passes)))
    decoder = raw_decoder if raw_decoder is not None else RawpyDecoder()

    files: dict[int, list[FileRecord]] = {}
    for record in catalogue.list_files(roll_id=roll.id):
        files.setdefault(record.shot_id, []).append(record)
    report.phase(Phase.ANALYSING, files_total=len(shots))
    cheap = perf_counter()
    seen: list[tuple[ShotAnalysisDraft, Proxies | None]] = []
    for shot in stills:
        seen.append(_look_at(settings, roll, shot, files[shot.id], signals, decoder))
        report.advance(files=1)
    posters: list[tuple[ShotAnalysisDraft, Proxies | None]] = []
    for shot in videos:
        posters.append(_poster(settings, roll, shot, files[shot.id], decoder))
        report.advance(files=1)
    seconds = {CHEAP_PASS: perf_counter() - cheap}

    by_shot = {draft.shot_id: draft for draft, _ in seen}
    # The model passes run once every preview exists and before grouping, so a pass whose
    # result feeds grouping rather than the score belongs here too (docs/analysis.md §4.1).
    previews = [(draft.shot_id, proxies.preview) for draft, proxies in seen if proxies is not None]

    def advance() -> None:
        report.advance(files=1)

    def timed[T](name: str, run: Callable[[], dict[int, T]]) -> dict[int, T]:
        started = perf_counter()
        if previews:
            report.phase(Phase.ANALYSING, files_total=len(previews))
        results = run()
        seconds[name] = perf_counter() - started
        return results

    # Each shot's shared results, handed from pass to pass in memory for this run alone.
    shared: dict[int, dict[str, NDArray[Any]]] = {}
    for model in passes:
        readings = timed(
            model.name,
            partial(
                run_signal_pass,
                model,
                previews,
                shared,
                directory=settings.models_dir,
                threads=settings.analysis_threads,
                opener=open_model,
                measured=advance,
            ),
        )
        for shot_id, values in readings.items():
            if values:
                draft = by_shot[shot_id]
                by_shot[shot_id] = replace(draft, signals=(*draft.signals, *values))
    # What the shot view's overlay draws outlives the run, in the preview cache beside each
    # photo's previews, before the shared results go (docs/analysis.md §2.6, #81 D24). A shot
    # the passes gave no part has any older overlay removed, so the cache holds this run's.
    for draft, proxies in seen:
        if proxies is not None:
            write_overlay(settings, roll.name, proxies.source.sha256, shared.get(draft.shot_id, {}))
    # The look-alike pass's embeddings feed grouping alone: nothing of them is stored.
    embeddings: dict[int, Embedding] = {}
    if look_alikes is not None:
        embeddings = timed(
            look_alikes.name,
            partial(
                run_model_pass,
                look_alikes,
                previews,
                directory=settings.models_dir,
                threads=settings.analysis_threads,
                opener=open_model,
                measured=advance,
            ),
        )
    # "Soft" reads the subject when one was found, and the whole frame only when none was.
    by_shot = {
        shot_id: replace(draft, signals=soft_on_subject(draft.signals))
        for shot_id, draft in by_shot.items()
    }

    hashes = {shot_id: draft.dhash for shot_id, draft in by_shot.items()}
    grouped = group_shots(
        [
            Member(
                shot_id=shot.id,
                capture_time=shot.capture_time,
                dhash=None if hashes[shot.id] is None else int(str(hashes[shot.id]), 16),
                embedding=embeddings.get(shot.id),
            )
            for shot in stills
        ],
        gap_seconds=tuning.burst_gap_seconds,
        max_distance=tuning.similar_distance,
        min_similarity=tuning.look_alike_similarity,
    )
    drafts = [[by_shot[shot_id] for shot_id in group.shot_ids] for group in grouped]
    ranked = rank_roll([[_candidate(draft) for draft in members] for members in drafts], tuning)
    groups = [
        AnalysisGroupDraft(
            kind=group.kind,
            shots=tuple(
                _ranked(draft, ranking) for draft, ranking in zip(members, rankings, strict=True)
            ),
        )
        for group, members, rankings in zip(grouped, drafts, ranked, strict=True)
    ]

    photo_groups = len(groups)
    # A video sits alone in a group after the photos' groups: the table gives every row a
    # group, and no ranking ever reads it (docs/analysis.md §2.5).
    groups += [AnalysisGroupDraft(kind=GroupKind.SINGLE, shots=(draft,)) for draft, _ in posters]
    catalogue.replace_roll_analysis(roll.id, groups)
    catalogue.set_roll_state(roll.id, RollState.ANALYSED, actor=ACTOR)
    made = sum(1 for _, proxies in (*seen, *posters) if proxies is not None and not proxies.reused)
    reused = sum(1 for _, proxies in (*seen, *posters) if proxies is not None and proxies.reused)
    seconds[TOTAL] = perf_counter() - began
    summary = replace(
        _summary(
            roll,
            shots,
            [ranking for group in groups[:photo_groups] for ranking in group.shots],
            groups=photo_groups,
            videos_no_poster=sum(1 for draft, _ in posters if draft.source_file_id is None),
            previews_made=made,
            previews_reused=reused,
        ),
        seconds={name: round(value, 3) for name, value in seconds.items()},
    )
    catalogue.record_event(ROLL_ANALYSED, actor=ACTOR, roll_id=roll.id, detail=summary.detail())
    return summary


def rank_roll(groups: Sequence[Sequence[Candidate]], tuning: Tuning) -> list[list[ShotRanking]]:
    """Rank every group of a roll's photos, in the order given. The one place a roll is ranked.

    ``groups`` is the whole roll, never a part: sharpness ranks on the scale of the
    roll, not of one group (ADR-0025), and the subject's on a scale of the roll's
    subjects.
    """
    scales = roll_scales(candidate for members in groups for candidate in members)
    return [rank_group(members, tuning, scales) for members in groups]


@dataclass(frozen=True, slots=True)
class StoredRanking:
    """An analysed roll ranked from its stored readings. Nothing of it is stored yet."""

    #: The groups of photos, and each video's group of its own, which is never ranked.
    groups: tuple[AnalysisGroup, ...]
    videos: tuple[AnalysisGroup, ...]
    #: One per photo shot, group by group.
    rankings: tuple[ShotRanking, ...]


def rank_stored_roll(catalogue: Catalogue, roll: Roll, tuning: Tuning) -> StoredRanking:
    """Rank an analysed roll with ``tuning`` from its stored readings, and store nothing.

    The re-rank stores these rankings and the tuning preview shows them, so a slider's
    preview is what saving it gives.
    """
    video_ids = {shot.id for shot in catalogue.list_shots(roll.id) if shot.shape is ShotShape.VIDEO}
    groups: list[AnalysisGroup] = []
    videos: list[AnalysisGroup] = []
    for group in catalogue.list_analysis_groups(roll.id):
        is_video = any(result.shot_id in video_ids for result in group.shots)
        (videos if is_video else groups).append(group)
    # The roll's scales are rebuilt from the stored raw values, so no image is opened.
    ranked = rank_roll(
        [
            [Candidate(shot.shot_id, shot.signals, shot.proxy_digest) for shot in group.shots]
            for group in groups
        ],
        tuning,
    )
    return StoredRanking(
        groups=tuple(groups),
        videos=tuple(videos),
        rankings=tuple(ranking for rankings in ranked for ranking in rankings),
    )


def rerank_roll(
    settings: Settings,
    catalogue: Catalogue,
    roll_name: str,
    *,
    signals: Sequence[Weighted] = TUNED_SIGNALS,
) -> RollSummary:
    """Rank an analysed roll again from its stored readings and the tuning file.

    The roll's sharpness scales are rebuilt from the stored raw values (ADR-0025).
    ``signals`` are the signals the tuning file may weigh, cheap and model, beside the
    product's own (``TUNED_SIGNALS``).
    Opens no image and no model, and leaves groups, positions, readings and
    decisions alone. A video's group is left out: a video is never ranked. Raises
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
    tuning: Tuning = load_tuning(settings.weights_file, _tuned(signals))
    ranked = rank_stored_roll(catalogue, roll, tuning)
    catalogue.update_rankings(roll.id, ranked.rankings)
    no_preview, videos_no_poster = (
        sum(1 for group in groups for shot in group.shots if not shot.has_preview)
        for groups in (ranked.groups, ranked.videos)
    )
    summary = _summary(
        roll,
        catalogue.list_shots(roll.id),
        ranked.rankings,
        groups=len(ranked.groups),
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


def _check_names(
    signals: Sequence[Weighted],
    passes: Sequence[SignalPass],
    look_alikes: ModelPass[Embedding] | None,
) -> None:
    """Each reading and model pass has a name of its own, and no pass takes one its seconds use.

    A pass may share its name with a reading of its own, as a model signal does.
    """
    names = [signal.name for signal in signals]
    for model in passes:
        own = [reading.name for reading in model.readings]
        names += own if model.name in own else [*own, model.name]
    named: list[SignalPass | ModelPass[Embedding]] = [*passes]
    if look_alikes is not None:
        names.append(look_alikes.name)
        named.append(look_alikes)
    for name in names:
        if names.count(name) > 1:
            raise ValueError(
                f"two signals or passes are named {name!r}: each needs a name of its own"
            )
    for each in named:
        if each.name in (CHEAP_PASS, TOTAL):
            raise ValueError(
                f"a model pass may not be named {each.name!r}: the run's seconds use it"
            )


def _check_order(passes: Sequence[SignalPass]) -> None:
    """Each shared result is given by one pass, and a pass that reads it runs after that one."""
    givers: dict[str, str] = {}
    for model in passes:
        for name in model.gives:
            if name in givers:
                raise ValueError(
                    f"the model passes {givers[name]!r} and {model.name!r} both hand on the "
                    f"shared result {name!r}: one pass gives each"
                )
            givers[name] = model.name
    given: set[str] = set()
    for model in passes:
        for name in model.reads:
            if name not in given:
                late = f" ({givers[name]!r} gives it, not before it)" if name in givers else ""
                raise ValueError(
                    f"the model pass {model.name!r} reads the shared result {name!r}, which no "
                    f"pass before it gives{late}: run the pass that gives it first"
                )
        given.update(model.gives)


def _tuned(*signals: Sequence[Weighted]) -> list[Weighted]:
    """Every signal the tuning file may weigh: the product's, then any other the run names.

    A run that measures fewer signals than the product, as the demo roll's does (no model
    signal), still reads a tuning file that weighs them all, and writes a new one with them all.
    """
    tuned: dict[str, Weighted] = {signal.name: signal for signal in TUNED_SIGNALS}
    for signal in (signal for group in signals for signal in group):
        tuned.setdefault(signal.name, signal)
    return list(tuned.values())


def _check_model_files(
    settings: Settings, roll: Roll, passes: Sequence[ModelPass[object] | SignalPass]
) -> None:
    """Refuse the roll when a file a model pass needs is missing or the wrong size."""
    directory = settings.models_dir
    problems = files_not_ready(passes, directory)
    if problems:
        raise ModelFileError(
            f"Couldn't analyse roll {roll.name!r}: its model passes need files that are "
            f"missing or wrong in {directory}. {'; '.join(map(_problem, problems))}. "
            "Nothing was read or changed.",
            hint=f"Fetch the model files, then analyse again: {FETCH_COMMAND}",
        )


def _problem(check: ModelCheck) -> str:
    if check.state is ModelState.MISSING:
        return f"{check.file.name} is missing"
    return f"{check.file.name} is wrong: {check.detail}"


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
