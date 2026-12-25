"""Judge every preset on the photos exported with it, and write what the app's page shows.

One run does all the work: it renders the RAW copies, fits the LUTs of every folder of exports,
judges each photo by a LUT that has not seen it, and writes the pictures. The heavy parts are
the render stage's and the LUT tools' own.

The exports and the RAW copies are the person's own data. They are only read, and a run stops
before it starts when a folder it writes to lies in one of theirs, or one of theirs in its own.

A photo that cannot be judged keeps its reason and never counts as a pass. A run that was
stopped goes on where it was: renders, LUTs and results are found by what they were made from
(:mod:`image_roll.presets.files`). ``docs/presets.md`` §7.
"""

from __future__ import annotations

import json
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from pathlib import Path

from image_roll.config import Settings
from image_roll.errors import ImageRollError
from image_roll.heavy_work import render_turn
from image_roll.lut.charts import ChartChange, Charts, PresetChart
from image_roll.lut.errors import LutError, Refusal
from image_roll.lut.exports import (
    EVERY_STEP,
    Exports,
    MissingChart,
    MissingExport,
    read_all_exports,
)
from image_roll.lut.fit import NODES
from image_roll.lut.folder import FolderFit
from image_roll.lut.groups import Group, groups_of
from image_roll.lut.matching import (
    CHART_NAME,
    FittedLut,
    Photo,
    find_photos,
    find_strays,
    one_kind,
    other_charts,
    read_fitted,
    untouched_folder,
    write_fitted,
)
from image_roll.lut.pairs import Pairs
from image_roll.lut.validate import limits
from image_roll.presets.errors import PresetCheckError
from image_roll.presets.files import (
    drop_unused,
    key_of,
    lut_path,
    reduced_folder,
    store_result,
    stored_result,
)
from image_roll.presets.folders import check_apart, check_there, mark, raw_copies
from image_roll.presets.record import (
    Alive,
    Check,
    PhotoCheck,
    PresetCheck,
    Result,
    State,
    Step,
    Stopped,
    read_check,
    shown,
    write_check,
)
from image_roll.progress.stop import recorded_stop
from image_roll.progress.writer import Progress
from image_roll.render.recipe import RECIPE
from image_roll.render.run import (
    FileResult,
    NotRendered,
    RenderSummary,
    render_folder,
)

#: Goes up when the fit or the comparison comes to other figures for the same files, so that
#: no older result is taken for one of now. 1 was one LUT for the camera, 2 rounded a score twice,
#: 3 had no change of a photo before the LUT, and 4 looked for no contrast over 1.37.
_JUDGED_BY = 5


_EACH_HAS_ITS_REASON = Refusal("None of its photos could be judged. Each has its reason.")


@dataclass(frozen=True, slots=True)
class Done:
    """What a run left: the results, and what became of the photos on the way."""

    check: Check
    notes: tuple[str, ...]


type Render = Callable[[Settings, Path, int, Callable[[FileResult], None]], RenderSummary]


def _with_darktable(
    settings: Settings, folder: Path, turn: int, on_file: Callable[[FileResult], None]
) -> RenderSummary:
    return render_folder(settings, folder, on_file=on_file, turn=turn)


def check_presets(
    settings: Settings,
    *,
    chart_change: ChartChange | None = None,
    say: Callable[[str], None] = lambda text: None,
    render: Render = _with_darktable,
    nodes: int = NODES,
) -> Done:
    """Run the check. ``render`` makes the renders of a folder: the demo draws its own.

    ``nodes`` is the size of the fitted tables. The demo's are small, which is quicker.
    """
    check_apart(settings)
    with render_turn(settings) as turn:
        check_there(settings)
        run = _Run(settings, chart_change, say, render, turn, nodes)
        # A signal ends the process where it is, so the reason is written first.
        with run.alive.running(), recorded_stop(run.stop):
            try:
                run.all()
            except BaseException as error:
                run.stop.fail(error)
                raise
        return Done(run.check, tuple(run.notes))


# --- the run ----------------------------------------------------------------------------------


class _Stop(Progress):
    """Writes why a run stopped. :func:`recorded_stop` calls it when a signal ends the run."""

    def __init__(self, run: _Run) -> None:
        self._run = run

    def fail(self, error: BaseException) -> None:
        run = self._run
        try:
            if run.check.finished is None and run.check.stopped is None:
                self._record(error)
        finally:
            # Last, so that a page never reads that nothing runs before it can read why.
            run.alive.end()

    def _record(self, error: BaseException) -> None:
        run = self._run
        if isinstance(error, ImageRollError):
            stopped = Stopped(error.message, error.hint)
        elif isinstance(error, KeyboardInterrupt):
            stopped = Stopped("The preset check was stopped before it was done.", "Run it again.")
        else:
            stopped = Stopped(
                f"An unexpected error stopped the preset check ({type(error).__name__}).",
                "The command's output has the details.",
            )
        run.check = replace(run.check, stopped=stopped)
        run.save()


@dataclass(slots=True)
class _Entry:
    """One folder of exports as the page shows it, by photo."""

    exports: Exports
    photos: dict[str, PhotoCheck]
    remarks: tuple[str, ...] = ()
    #: Why none of its photos can be judged.
    fault: Refusal | None = None


class _Run:
    """One run, and the results as they stand."""

    def __init__(
        self,
        settings: Settings,
        chart_change: ChartChange | None,
        say: Callable[[str], None],
        render: Render,
        turn: int,
        nodes: int,
    ) -> None:
        self.settings = settings
        self.notes: list[str] = []
        self.alive = Alive(settings)
        self.stop = _Stop(self)
        self._chart_change = chart_change
        self._say_plain = say
        self._render = render
        self._turn = turn
        self._nodes = nodes
        self._raws = raw_copies(settings.preset_raws)
        exports = settings.preset_exports
        self._folders = read_all_exports(exports, list(self._raws))
        self.notes += [
            f"{shown(path.name)} is in no preset's folder, so it is not judged."
            for path in find_strays(exports, ())
        ]
        self._inputs = {each.id: self._inputs_of(each) for each in self._folders}
        self._pairs = Pairs(reduced_folder(settings))
        self._charts = Charts(self._folders[0].folder, chart_change)
        self._luts: set[str] = set()
        self._before = self._last_check()
        self._entries = {each.id: self._first_entry(each) for each in self._folders}
        self.check = Check(datetime.now(UTC))

    def _say(self, text: str) -> None:
        """A name in it that is no text would stop the run when it is printed."""
        self._say_plain(shown(text))

    def save(self) -> None:
        write_check(self.settings, self.check)

    def _last_check(self) -> Check:
        try:
            last = read_check(self.settings)
        except PresetCheckError as error:
            self.notes.append(f"{error.message} Every photo is judged again.")
            last = None
        return last or Check(datetime.now(UTC))

    def all(self) -> None:
        self._put()
        # Said now, and not after the minutes a render takes.
        untouched_folder(self.settings.preset_exports)
        if not any(each.exports for each in self._folders):
            raise PresetCheckError(
                f"Couldn't check the presets: {self.settings.preset_exports} holds no export of "
                "the RAW copies.",
                hint=f"Export the photos with no preset and with each preset. {EVERY_STEP}",
            )
        self.alive.step(Step.RENDERING)
        photos = self._rendered()
        one_kind(photos)
        groups = groups_of(photos)
        for folder in self._folders:
            self._judge(self._entries[folder.id], photos, groups)
            # The next folder has exports of its own, and the disk is not for all of them at once.
            self._pairs.forget()
        self.check = replace(self.check, finished=datetime.now(UTC))
        self.save()
        self._pairs.forget(renders=True)
        # A page may still show the results of the check before this one.
        drop_unused(self.settings, self.check.keys | self._before.keys, self._luts)

    # --- before the photos are opened ---

    def _inputs_of(self, exports: Exports) -> str:
        """Stands for every file that the verdicts on a folder hang on, and for the rules.

        A photo is judged by a LUT that was fitted to the others, so each verdict hangs on all
        exports of the folder. All of this is known before the first render.
        """
        charts = [] if exports.name is None else [exports.folder, self._folders[0].folder]
        return key_of(
            [
                _JUDGED_BY,
                json.dumps(limits()),
                RECIPE.identity,
                self._nodes,
                *_marks(self._raws),
                "exports",
                *_marks(exports.exports),
                "charts",
                *(
                    mark(chart)
                    for folder in charts
                    for chart in (folder / CHART_NAME, *other_charts(folder))
                ),
                (self._chart_change or "undecided") if charts else "",
            ]
        )

    def _first_entry(self, exports: Exports) -> _Entry:
        """What was judged from the same files keeps its result, and the rest waits."""
        last = next((each for each in self._before.presets if each.id == exports.id), None)
        known = {photo.name: photo for photo in last.photos} if last else {}
        entry = _Entry(exports, {}, fault=exports.against_all)
        for name in self._raws:
            photo = _not_to_judge(exports, name)
            before = known.get(shown(name))
            if photo is None and before and self._still_holds(before, exports):
                photo = before
                entry.remarks = last.remarks if last else ()
            entry.photos[name] = photo or PhotoCheck(shown(name), State.WAITING)
        return entry

    def _still_holds(self, before: PhotoCheck, exports: Exports) -> bool:
        return (
            before.result is not None
            and before.inputs == self._inputs[exports.id]
            and stored_result(self.settings, before.result.key) is not None
        )

    def _put(self) -> None:
        """Write how things stand, for the page."""
        self.check = replace(
            self.check, presets=tuple(_shown_entry(each) for each in self._entries.values())
        )
        self.save()

    # --- the renders ---

    def _rendered(self) -> list[Photo]:
        """The photos with a render. The others get their reason with every preset."""
        left_out = []

        def on_file(result: FileResult) -> None:
            if isinstance(result, NotRendered):
                self._say(f"{shown(result.name)}: not rendered: {result.reason}.")
                left_out.append(result)
            elif result.seconds is not None:
                self._say(f"{shown(result.name)}: rendered in {result.seconds:.0f} s.")

        summary = self._render(self.settings, self.settings.preset_raws, self._turn, on_file)
        if left_out and len(left_out) == len(summary.files):
            raise PresetCheckError(
                "Couldn't check the presets: none of the RAW copies could be rendered. "
                f"{shown(left_out[0].name)}: {_not_rendered(left_out[0]).message}",
                hint="Check that the files are RAW files and that they are whole.",
            )
        for result in left_out:
            name = Path(result.name).stem
            for entry in self._entries.values():
                if _not_to_judge(entry.exports, name) is None:
                    entry.photos[name] = _unjudged(name, _not_rendered(result))
        self._put()
        return find_photos(
            self.settings.preset_raws,
            summary.folder,
            RECIPE.identity,
            leave_out=[result.name for result in left_out],
        )

    # --- one folder ---

    def _judge(self, entry: _Entry, photos: Sequence[Photo], groups: Sequence[Group]) -> None:
        """Judge the photos of one folder, and keep its LUT. Every fault becomes a reason."""
        exports = entry.exports
        to_judge = [photo for photo in photos if _not_to_judge(exports, photo.name) is None]
        if not to_judge:
            return
        # Two presets may hold files of one name, size and time.
        fit = key_of(
            [exports.id, self._inputs[exports.id], *(photo.render.sha256 for photo in photos)]
        )
        self._luts.add(fit)
        self._say(f"{shown(exports.label)}: {len(to_judge)} photos.")
        entry.remarks = ()
        try:
            chart = None if exports.name is None else self._charts.of(exports.folder)
            entry.remarks = () if chart is None else chart.remarks
            self._fit_and_judge(entry, to_judge, groups, chart, fit)
        except LutError as error:
            # Results of an earlier run, or from before the work broke off, would be a verdict on
            # a preset that this run refuses. A photo with a reason of its own keeps that.
            entry.fault = Refusal.of(error)
            for photo in to_judge:
                if entry.photos[photo.name].state is not State.NOT_JUDGED:
                    entry.photos[photo.name] = _unjudged(photo.name, entry.fault)
            self._say(f"  not judged: {error.message}")
        self._put()

    def _fit_and_judge(
        self,
        entry: _Entry,
        to_judge: Sequence[Photo],
        groups: Sequence[Group],
        chart: PresetChart | None,
        fit: str,
    ) -> None:
        kept = self._kept(fit, to_judge)
        if kept is not None and self._all_there(entry, to_judge, fit, kept):
            self._say("  judged by an earlier check.")
            return
        self.alive.step(Step.FITTING)
        folder = FolderFit(entry.exports, groups, chart, self._pairs, nodes=self._nodes)
        try:
            folder.read(lambda text: self._say(f"  {text}"))
        finally:
            for name, why in folder.refused.items():
                entry.photos[name] = _unjudged(name, why)
                self._say(f"  {shown(name)}: not judged: {why.message}")
        self._put()

        done = []
        for photo in to_judge:
            if photo.name in folder.refused:
                continue
            result = stored_result(self.settings, _result_key(fit, folder.refused, photo))
            entry.photos[photo.name] = self._outcome(entry, photo, result)
            if result is not None:
                done.append(photo.name)
        self._put()
        for photo, compared in folder.judge(
            done=done, on_fit=lambda: self.alive.step(Step.FITTING)
        ):
            self.alive.step(Step.JUDGING)
            key = _result_key(fit, folder.refused, photo)
            result = store_result(self.settings, key, compared)
            entry.photos[photo.name] = self._outcome(entry, photo, result)
            self._put()
            does = "fails badly" if result.badly else result.state.value
            self._say(
                f"  {shown(photo.name)}: {does}, {result.typical:.1f} and {result.worst:.1f}."
            )
        if kept is None or set(kept.left_out) != folder.refused.keys():
            self.alive.step(Step.FITTING)
            path = lut_path(self.settings, fit)
            path.parent.mkdir(exist_ok=True)
            write_fitted(path, folder.kept())

    def _kept(self, fit: str, photos: Sequence[Photo]) -> FittedLut | None:
        """The LUT an earlier run fitted to the same files, when it is whole."""
        try:
            kept = read_fitted(lut_path(self.settings, fit))
            for photo in photos:
                kept.check(photo.render)
        except LutError:
            return None
        return kept

    def _all_there(
        self, entry: _Entry, to_judge: Sequence[Photo], fit: str, kept: FittedLut
    ) -> bool:
        """Take every result from an earlier run. ``False`` when there is anything left to do."""
        results = {}
        for photo in to_judge:
            if photo.name in kept.left_out:
                # It may have been the disk, and not the photo.
                try:
                    self._pairs.evidence(photo, entry.exports.exports[photo.name])
                except LutError as error:
                    entry.photos[photo.name] = _unjudged(photo.name, Refusal.of(error))
                    continue
                return False
            result = stored_result(self.settings, _result_key(fit, kept.left_out, photo))
            if result is None:
                return False
            results[photo] = result
        for photo, result in results.items():
            entry.photos[photo.name] = self._outcome(entry, photo, result)
        return True

    def _outcome(self, entry: _Entry, photo: Photo, result: Result | None) -> PhotoCheck:
        if result is None:
            return PhotoCheck(shown(photo.name), State.WAITING)
        inputs = self._inputs[entry.exports.id]
        return PhotoCheck(shown(photo.name), result.state, inputs=inputs, result=result)


# --- small things -----------------------------------------------------------------------------


def _marks(files: dict[str, Path]) -> list[str]:
    return [part for name in sorted(files) for part in (name, mark(files[name]))]


def _result_key(fit: str, left_out: Iterable[str], photo: Photo) -> str:
    """A photo that could not be used changes the LUTs that judge the others."""
    return key_of([fit, *sorted(left_out), photo.render.sha256])


def _not_to_judge(exports: Exports, photo: str) -> PhotoCheck | None:
    """What the folder alone says against judging a photo."""
    against = exports.against(photo)
    if isinstance(against, MissingExport):
        return PhotoCheck(shown(photo), State.PHOTO_MISSING)
    if isinstance(against, MissingChart):
        return PhotoCheck(shown(photo), State.CHART_MISSING)
    return None if against is None else _unjudged(photo, against)


def _unjudged(photo: str, why: Refusal) -> PhotoCheck:
    why = _shown_refusal(why)
    return PhotoCheck(shown(photo), State.NOT_JUDGED, reason=why.message, hint=why.hint)


def _shown_refusal(why: Refusal) -> Refusal:
    """A refusal names files and folders, and those names are whatever someone typed."""
    return Refusal(shown(why.message), None if why.hint is None else shown(why.hint))


def _not_rendered(result: NotRendered) -> Refusal:
    return Refusal(
        f"image-roll couldn't render the RAW copy: {result.reason}.",
        hint="docs/render.md §7 lists the messages of a render.",
    )


def _shown_entry(entry: _Entry) -> PresetCheck:
    exports = entry.exports
    strangers = [
        PhotoCheck(
            shown(path.stem),
            State.NOT_JUDGED,
            reason=f"There is no RAW copy named {shown(path.stem)}.",
            hint="Put the RAW file beside the others, or take the export out of the folder.",
        )
        for path in exports.strangers
    ]
    name = None if exports.name is None else shown(exports.name)
    photos = entry.photos.values()
    open_or_compared = any(each.state is State.WAITING or each.result for each in photos)
    fault = entry.fault or (None if open_or_compared else _EACH_HAS_ITS_REASON)
    fault = None if fault is None else _shown_refusal(fault)
    return PresetCheck(
        exports.id,
        name,
        (*photos, *strangers),
        tuple(map(shown, entry.remarks)),
        None if fault is None else fault.message,
        None if fault is None else fault.hint,
    )
