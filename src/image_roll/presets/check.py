"""Judge every preset on the photos exported with it, and write what the app's page shows.

One run does all the work: it renders the RAW copies, fits the matching LUT or takes the one
an earlier run fitted to the same files, turns every preset's chart into a LUT, compares the
photos and writes the pictures. The heavy parts are the render stage's and the LUT tools' own.

The exports and the RAW copies are the person's own data. They are only read, and a run stops
before it starts when a folder it writes to lies in one of theirs, or one of theirs in its own.

A photo that cannot be judged keeps its reason and never counts as a pass. A run that was
stopped goes on where it was: renders, the LUT and results are found by what they were made
from (:mod:`image_roll.presets.files`). ``docs/presets.md`` §7.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable, Iterator, Sequence
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from enum import StrEnum
from pathlib import Path

from image_roll.config import Settings
from image_roll.errors import ImageRollError
from image_roll.heavy_work import render_turn
from image_roll.lut.chart import Undo, change_from_chart, undo_change
from image_roll.lut.convert import convert_chart, read_exported_chart
from image_roll.lut.cube import Lut
from image_roll.lut.errors import LutError
from image_roll.lut.files import write_whole
from image_roll.lut.matching import (
    CHART_NAME,
    MatchingLut,
    Photo,
    find_photos,
    find_strays,
    fit_matching,
    read_matching,
    write_matching,
)
from image_roll.lut.validate import PASS_MARK, Compared, compare_exports
from image_roll.presets.errors import PresetCheckError
from image_roll.presets.files import (
    drop_unused,
    key_of,
    matching_folder,
    store_result,
    stored_result,
)
from image_roll.presets.folders import (
    EVERY_STEP,
    Exports,
    check_apart,
    check_there,
    mark,
    raw_copies,
    read_all_exports,
)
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
#: no older result is taken for one of now.
_JUDGED_BY = 1


class ChartChange(StrEnum):
    """What to do when the editor changed the chart it exported with no preset."""

    CORRECT = "correct"
    AS_IS = "as-is"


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
) -> Done:
    """Run the check. ``render`` makes the renders of a folder: the demo draws its own."""
    check_apart(settings)
    with render_turn(settings) as turn:
        check_there(settings)
        run = _Run(settings, chart_change, say, render, turn)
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


class _Run:
    """One run, and the results as they stand."""

    def __init__(
        self,
        settings: Settings,
        chart_change: ChartChange | None,
        say: Callable[[str], None],
        render: Render,
        turn: int,
    ) -> None:
        self.settings = settings
        self.notes: list[str] = []
        self.alive = Alive(settings)
        self.stop = _Stop(self)
        self._chart_change = chart_change
        self._say = say
        self._render = render
        self._turn = turn
        self._raws = raw_copies(settings.preset_raws)
        exports = settings.preset_exports
        self._untouched, self._presets = read_all_exports(exports, list(self._raws))
        self.notes += [
            f"{shown(path.name)} is in no preset's folder, so it is not judged."
            for path in find_strays(exports, ())
        ]
        #: The photos every preset is to be judged on: each that was exported with one of them.
        self._wanted = sorted(
            {name for each in self._presets for name in (*each.exports, *each.other_kinds)}
        )
        self._shared = self._shared_inputs()
        self._before = self._last_check()
        self.check = Check(datetime.now(UTC))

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
        self._show_what_is_to_do()
        # Said now, and not after the minutes a render takes.
        if self._untouched.folder.is_dir() and self._untouched.fault is not None:
            raise self._untouched.fault
        if not self._untouched.exports:
            raise PresetCheckError(
                f"Couldn't check the presets: {self._untouched.folder} holds no export of the "
                "RAW copies.",
                hint=f"Export the photos with no preset. {EVERY_STEP}",
            )
        self.alive.step(Step.RENDERING)
        photos, faults = self._rendered()
        self.alive.step(Step.FITTING)
        match, cube = self._matched(photos)
        self.alive.step(Step.JUDGING)
        self._judge(photos, faults, match, cube)
        self.check = replace(self.check, finished=datetime.now(UTC))
        self.save()
        # A page may still show the results of the check before this one.
        drop_unused(self.settings, self.check.keys | self._before.keys, {cube.parent.name})

    # --- before the photos are opened ---

    def _shared_inputs(self) -> str:
        """Stands for what every verdict hangs on: the files the matching LUT is fitted to.

        The photos exported with a preset are held out of the fit, so which they are counts too.
        """
        untouched = self._untouched.exports
        return key_of(
            [
                *(part for name, raw in sorted(self._raws.items()) for part in (name, mark(raw))),
                "exported with no preset",
                *(part for name in sorted(untouched) for part in (name, mark(untouched[name]))),
                "exported with a preset",
                *self._wanted,
            ]
        )

    def _inputs(self, preset: Exports, photo: str) -> str:
        """Stands for the files that only this photo with this preset is judged from."""
        charts = [] if preset.name is None else [preset.folder, self._untouched.folder]
        export = preset.exports.get(photo)
        return key_of(
            [
                _JUDGED_BY,
                PASS_MARK,
                RECIPE.identity,
                "none" if export is None else mark(export),
                *(mark(folder / CHART_NAME) for folder in charts),
                (self._chart_change or "undecided") if charts else "",
            ]
        )

    def _show_what_is_to_do(self) -> None:
        """Show every preset at once. What was judged from the same files keeps its result."""
        last = {preset.id: preset for preset in self._before.presets}
        shown_now = []
        for preset in (self._untouched, *self._presets):
            known = {photo.name: photo for photo in _photos_of(last.get(preset.id))}
            if preset.name is None:
                # Which photos it is judged on is only known once it is fitted.
                names = [name for name in self._raws if shown(name) in known]
            else:
                names = self._wanted
            photos = []
            for name in names:
                photo = self._not_to_judge(preset, name)
                before = known.get(shown(name))
                if photo is None and before and self._still_holds(before, preset, name):
                    photo = before
                photos.append(photo or PhotoCheck(shown(name), State.WAITING))
            shown_now.append(self._entry(preset, photos, still_open=preset.name is None))
        self.check = replace(self.check, presets=tuple(shown_now))
        self.save()

    def _all_inputs(self, preset: Exports, photo: str) -> str:
        """Stands for every file a verdict is from. All are known before the first render."""
        return key_of([self._shared, self._inputs(preset, photo)])

    def _still_holds(self, before: PhotoCheck, preset: Exports, name: str) -> bool:
        return (
            before.result is not None
            and before.inputs == self._all_inputs(preset, name)
            and stored_result(self.settings, before.result.key) is not None
        )

    def _not_to_judge(self, preset: Exports, photo: str) -> PhotoCheck | None:
        """What the folders alone say against judging a photo."""
        if preset.fault is not None:
            return _unjudged(photo, preset.fault)
        if (other := preset.other_kinds.get(photo)) is not None:
            return PhotoCheck(
                shown(photo),
                State.NOT_JUDGED,
                reason=f"The export {shown(other.name)} is no TIFF.",
                hint=f"Export the photo as a 16-bit TIFF. {EVERY_STEP}",
            )
        if photo not in preset.exports:
            return PhotoCheck(shown(photo), State.PHOTO_MISSING)
        if preset.name is not None and not preset.has_chart:
            return PhotoCheck(shown(photo), State.CHART_MISSING)
        return None

    def _entry(
        self, preset: Exports, photos: Sequence[PhotoCheck], *, still_open: bool = False
    ) -> PresetCheck:
        extra = [
            PhotoCheck(
                shown(name),
                State.NOT_JUDGED,
                reason=f"There is no RAW copy named {shown(name)}.",
                hint="Put the RAW file beside the others, or take the export out of the folder.",
            )
            for name in preset.strangers
        ]
        name = None if preset.name is None else shown(preset.name)
        found = PresetCheck(preset.id, name, (*photos, *extra), still_open)
        if found.photos or preset.name is None:
            return found
        why = preset.fault or LutError(
            "The preset's folder holds no export of a photo.",
            hint=f"Export 2 of the photos with this preset. {EVERY_STEP}",
        )
        return replace(found, reason=why.message, hint=why.hint)

    # --- the renders and the matching LUT ---

    def _rendered(self) -> tuple[list[Photo], dict[str, LutError]]:
        """The photos with a render, and why the others have none."""
        faults: dict[str, LutError] = {}
        left_out = []

        def on_file(result: FileResult) -> None:
            if isinstance(result, NotRendered):
                self._say(f"{shown(result.name)}: not rendered: {result.reason}.")
                left_out.append(result.name)
                faults[Path(result.name).stem] = LutError(
                    f"image-roll couldn't render the RAW copy: {result.reason}.",
                    hint="docs/render.md §7 lists the messages of a render.",
                )
            elif result.seconds is not None:
                self._say(f"{shown(result.name)}: rendered in {result.seconds:.0f} s.")

        summary = self._render(self.settings, self.settings.preset_raws, self._turn, on_file)
        if left_out and len(left_out) == len(summary.files):
            raise PresetCheckError(
                "Couldn't check the presets: none of the RAW copies could be rendered. "
                f"{shown(left_out[0])}: {next(iter(faults.values())).message}",
                hint="Check that the files are RAW files and that they are whole.",
            )
        photos = find_photos(
            self.settings.preset_raws, summary.folder, RECIPE.identity, leave_out=left_out
        )
        return photos, faults

    def _matched(self, photos: Sequence[Photo]) -> tuple[MatchingLut, Path]:
        """The matching LUT for these photos: an earlier run's, or a new one."""
        used = [photo for photo in photos if photo.name in self._untouched.exports]
        key = key_of(
            [
                _JUDGED_BY,
                RECIPE.identity,
                *(
                    part
                    for photo in used
                    for part in (
                        photo.name,
                        photo.render.sha256,
                        mark(self._untouched.exports[photo.name]),
                        photo.name in self._wanted,
                    )
                ),
            ]
        )
        folder = matching_folder(self.settings) / key
        notes = folder / "notes.json"
        for cube in sorted(folder.glob("*.cube")):
            try:
                match = read_matching(cube)
                self.notes += [str(note) for note in json.loads(notes.read_text(encoding="utf-8"))]
            except (LutError, OSError, ValueError):
                continue
            self._say(f"The matching LUT is the last check's, from {len(match.fitted)} photos.")
            return match, cube
        self._say(f"Fitting the matching LUT to {len(used)} photos. This takes minutes.")
        fitted = fit_matching(
            used, self.settings.preset_exports, with_preset=self._wanted, say=self._say
        )
        said = [
            *(f"Left out of the fit: {error.message}" for error in fitted.refused),
            *fitted.notes,
        ]
        folder.mkdir(exist_ok=True)
        # The notes go first: a LUT that is there has them.
        write_whole(notes, [json.dumps(said)], failure=PresetCheckError)
        cube = write_matching(folder, fitted.match)
        self.notes += said
        return fitted.match, cube

    # --- the photos ---

    def _judge(
        self,
        photos: Sequence[Photo],
        faults: dict[str, LutError],
        match: MatchingLut,
        cube: Path,
    ) -> None:
        by_name = {photo.name: photo for photo in photos}
        held = {each.sha256 for each in match.held_out}
        fit = _sha256(cube)
        tables = _Tables(self._untouched.folder, self._chart_change, self._say)
        #: For each photo: the preset it still has to be judged with, and the result's key.
        to_do: dict[str, list[tuple[Exports, str]]] = {}
        entries: dict[str, dict[str, PhotoCheck]] = {}

        for preset in (self._untouched, *self._presets):
            checks = entries.setdefault(preset.id, {})
            for name in self._raws if preset.name is None else self._wanted:
                photo = by_name.get(name)
                fitted = photo is not None and photo.render.sha256 not in held
                if preset.name is None and fitted and name in preset.exports:
                    continue  # It was in the fit, so it says nothing of the fit.
                checks[name] = self._outcome(preset, name, photo, faults, held)
                if checks[name].state is not State.WAITING or photo is None:
                    continue
                # Two presets may hold files of one name, size and time.
                own = self._inputs(preset, name)
                key = key_of([preset.id, own, photo.render.sha256, fit])
                if (result := stored_result(self.settings, key)) is not None:
                    checks[name] = self._judged(preset, name, result)
                else:
                    to_do.setdefault(name, []).append((preset, key))
        self._put(entries)

        for name, waiting in to_do.items():
            ready = []
            for preset, key in waiting:
                try:
                    ready.append((preset, key, tables.of(preset)))
                except LutError as error:
                    entries[preset.id][name] = _unjudged(name, error)
                    self._say(f"{shown(name)}, {_label(preset)}: not judged: {error.message}")
            exports = [(preset.exports[name], lut) for preset, _, lut in ready]
            compared = _each(compare_exports(by_name[name], exports, match), len(ready))
            for (preset, key, _), found in zip(ready, compared, strict=True):
                if isinstance(found, LutError):
                    entry = _unjudged(name, found)
                    said = f"not judged: {found.message}"
                else:
                    result = store_result(self.settings, key, found)
                    entry = self._judged(preset, name, result)
                    said = f"{entry.state.value}, {result.typical:.1f} and {result.worst:.1f}."
                entries[preset.id][name] = entry
                self._say(f"{shown(name)}, {_label(preset)}: {said}")
                self._put(entries)
            self._put(entries)

    def _outcome(
        self,
        preset: Exports,
        name: str,
        photo: Photo | None,
        faults: dict[str, LutError],
        held: set[str],
    ) -> PhotoCheck:
        """What is known before a photo is compared: ``WAITING`` when nothing is against it."""
        if (against := self._not_to_judge(preset, name)) is not None:
            return against
        if photo is None:
            return _unjudged(name, faults[name])
        if photo.render.sha256 not in held:
            return _unjudged(
                name,
                LutError(
                    f"{shown(name)} has no export with no preset, so what the preset does to it "
                    "cannot be told from what the matching LUT does.",
                    hint=f"Export it with no preset too. {EVERY_STEP}",
                ),
            )
        return PhotoCheck(shown(name), State.WAITING)

    def _judged(self, preset: Exports, name: str, result: Result) -> PhotoCheck:
        return PhotoCheck(
            shown(name), result.state, inputs=self._all_inputs(preset, name), result=result
        )

    def _put(self, entries: dict[str, dict[str, PhotoCheck]]) -> None:
        self.check = replace(
            self.check,
            presets=tuple(
                self._entry(preset, list(entries[preset.id].values()))
                for preset in (self._untouched, *self._presets)
            ),
        )
        self.save()


class _Tables:
    """The presets' LUTs, each read when it is first needed, and kept for the next photo."""

    def __init__(
        self, untouched: Path, chart_change: ChartChange | None, say: Callable[[str], None]
    ) -> None:
        self._folder = untouched
        self._chart_change = chart_change
        self._say = say
        self._untouched: tuple[Lut, Undo | None] | LutError | None = None
        self._luts: dict[str, Lut | LutError] = {}

    def of(self, preset: Exports) -> Lut | None:
        """The preset's LUT, or ``None`` for no preset. Raises why there is none each time."""
        if preset.name is None:
            return None
        if preset.id not in self._luts:
            self._luts[preset.id] = self._converted(preset)
        return _raised(self._luts[preset.id])

    def _converted(self, preset: Exports) -> Lut | LutError:
        try:
            if self._untouched is None:
                self._untouched = self._read_untouched()
            untouched, undo = _raised(self._untouched)
            return convert_chart(preset.folder, untouched, undo).lut
        except LutError as error:
            return error

    def _read_untouched(self) -> tuple[Lut, Undo | None] | LutError:
        try:
            untouched = read_exported_chart(self._folder)
            change = change_from_chart(untouched)
            if not change.visible or self._chart_change is ChartChange.AS_IS:
                return untouched, None
            if self._chart_change is ChartChange.CORRECT:
                return untouched, undo_change(untouched)
            return LutError(
                f"The editor changed the chart exported with no preset, by {change.mean:.2f} on "
                f"average and {change.largest:.2f} at most, so no preset can be read from it.",
                hint="Reset the chart in the editor and export every chart again. Or run the "
                "check with --correct or --as-is (docs/presets.md §4).",
            )
        except LutError as error:
            return error


# --- small things -----------------------------------------------------------------------------


def _raised[T](found: T | LutError) -> T:
    if isinstance(found, LutError):
        raise found
    return found


def _each(compared: Iterator[Compared | LutError], count: int) -> Iterator[Compared | LutError]:
    """All ``count`` of them. When the render itself is no good, that is the reason for each."""
    done = 0
    try:
        for found in compared:
            yield found
            done += 1
    except LutError as error:
        yield from (error for _ in range(count - done))


def _photos_of(preset: PresetCheck | None) -> Iterator[PhotoCheck]:
    yield from () if preset is None else preset.photos


def _unjudged(photo: str, error: LutError) -> PhotoCheck:
    return PhotoCheck(shown(photo), State.NOT_JUDGED, reason=error.message, hint=error.hint)


def _label(preset: Exports) -> str:
    return "no preset" if preset.name is None else shown(preset.name)


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()
