"""``progress/stop.py``: a run that SIGTERM stops says so, and still dies of the signal (#41).

systemd stops the card's unit, and the analysis's, with SIGTERM. The commands run here in a
process of their own, held at a known point, so the signal is a real one.
"""

from __future__ import annotations

import os
import signal
import subprocess
import sys
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import pytest

from image_roll.catalogue.models import RollState
from image_roll.catalogue.store import Catalogue
from image_roll.config import ENV_CATALOGUE_DB, ENV_NTFY_URL, ENV_PHOTOS_ROOT, Settings
from image_roll.progress.record import Phase, RunKind
from image_roll.progress.stop import STOPPED_HINT, STOPPED_MESSAGE, recorded_stop
from image_roll.progress.writer import Progress, ProgressWriter
from tests.progress.support import only_record
from tests.promote.rolls import ROLL, build_roll, snapshot

#: Runs one ``image-roll`` command and holds it where ``HOLD`` says, after printing "held".
#: With ``SECOND_SIGTERM`` set, another SIGTERM arrives while the stop is being written.
CHILD = """
import os, signal, sys, time
import image_roll.analysis.run as analysis, image_roll.ingest.run as ingest
import image_roll.progress.writer as writer

def hold(*args, **kwargs):
    print("held", flush=True)
    time.sleep(60)

ingest._default_reader = hold
analysis.files_not_ready = hold
if "SECOND_SIGTERM" in os.environ:
    save = writer.save_record

    def save_with_a_second_signal(folder, record):
        if record.ended:
            signal.raise_signal(signal.SIGTERM)
        return save(folder, record)

    writer.save_record = save_with_a_second_signal

from image_roll.cli import main
sys.exit(main(sys.argv[1:]))
"""


@contextmanager
def held(argv: list[str], settings: Settings, **extra_env: str) -> Iterator[subprocess.Popen[str]]:
    """The command, running and held, in its own process. Killed at the end whatever happens."""
    env = {
        key: value
        for key, value in os.environ.items()
        if key not in (ENV_CATALOGUE_DB, ENV_NTFY_URL)
    }
    env |= {ENV_PHOTOS_ROOT: str(settings.photos_root), **extra_env}
    child = subprocess.Popen(
        [sys.executable, "-c", CHILD, *argv], env=env, stdout=subprocess.PIPE, text=True
    )
    try:
        assert child.stdout is not None
        assert child.stdout.readline() == "held\n"
        yield child
    finally:
        child.kill()
        child.wait()
        if child.stdout is not None:
            child.stdout.close()


def stop(child: subprocess.Popen[str], sent: signal.Signals = signal.SIGTERM) -> int:
    child.send_signal(sent)
    return child.wait(timeout=30)


def assert_stopped(data: dict[str, Any], phase: str) -> None:
    assert data["phase"] == "failed"
    assert data["ended_at"] is not None
    assert data["error"] == {"message": STOPPED_MESSAGE, "hint": STOPPED_HINT, "phase": phase}


def test_an_ingest_stopped_by_sigterm_records_that_it_stopped(
    settings: Settings, tmp_path: Path
) -> None:
    with Catalogue.open(settings.catalogue_db):
        pass
    source = tmp_path / "card"
    (source / "DCIM").mkdir(parents=True)
    (source / "DCIM" / "IMG_0001.JPG").write_bytes(b"a photo")
    before = snapshot(source)

    with held(["ingest", str(source)], settings) as child:
        assert only_record(settings.progress_dir)["phase"] == "scanning"
        status = stop(child)

    # It dies of the signal, as it did before anything recorded the stop.
    assert status == -signal.SIGTERM
    assert_stopped(only_record(settings.progress_dir), "scanning")
    assert snapshot(source) == before


def test_an_analysis_stopped_by_sigterm_records_that_it_stopped(settings: Settings) -> None:
    with Catalogue.open(settings.catalogue_db) as catalogue:
        build_roll(settings, catalogue)
    inbox = snapshot(settings.inbox)

    with held(["analyse", "--pending"], settings) as child:
        status = stop(child)

    assert status == -signal.SIGTERM
    data = only_record(settings.progress_dir)
    assert (data["kind"], data["roll"]) == ("analysis", ROLL)
    assert_stopped(data, "analysing")
    assert snapshot(settings.inbox) == inbox
    with Catalogue.open(settings.catalogue_db) as catalogue:
        assert catalogue.get_roll(ROLL).state is RollState.INGESTED


def test_an_analysis_whose_terminal_goes_away_records_that_it_stopped(settings: Settings) -> None:
    with Catalogue.open(settings.catalogue_db) as catalogue:
        build_roll(settings, catalogue)

    with held(["analyse", ROLL], settings) as child:
        status = stop(child, signal.SIGHUP)

    assert status == -signal.SIGHUP
    assert_stopped(only_record(settings.progress_dir), "analysing")


def test_a_second_sigterm_during_the_write_does_not_lose_the_record(settings: Settings) -> None:
    # systemd signals every process of the unit, and ``runuser`` then signals its child again.
    with Catalogue.open(settings.catalogue_db) as catalogue:
        build_roll(settings, catalogue)

    with held(["analyse", ROLL], settings, SECOND_SIGTERM="1") as child:
        status = stop(child)

    assert status == -signal.SIGTERM
    assert_stopped(only_record(settings.progress_dir), "analysing")


# --- the handler itself --------------------------------------------------------------------


def test_the_handler_is_there_only_while_the_run_is(settings: Settings) -> None:
    before = signal.getsignal(signal.SIGTERM)

    with recorded_stop(Progress()):
        assert signal.getsignal(signal.SIGTERM) is not before
    assert signal.getsignal(signal.SIGTERM) is before

    with pytest.raises(RuntimeError), recorded_stop(Progress()):
        raise RuntimeError
    assert signal.getsignal(signal.SIGTERM) is before


def test_a_handler_that_was_there_before_still_gets_the_signal(settings: Settings) -> None:
    seen: list[int] = []
    writer = ProgressWriter(settings.progress_dir, RunKind.INGEST)
    first = signal.signal(signal.SIGTERM, lambda number, frame: seen.append(number))
    try:
        with recorded_stop(writer):
            writer.start(Phase.COPYING)
            signal.raise_signal(signal.SIGTERM)
    finally:
        signal.signal(signal.SIGTERM, first)

    assert seen == [signal.SIGTERM]
    assert_stopped(only_record(settings.progress_dir), "copying")


def test_a_process_told_to_ignore_the_signal_goes_on_ignoring_it() -> None:
    first = signal.signal(signal.SIGTERM, signal.SIG_IGN)
    try:
        with recorded_stop(Progress()):
            assert signal.getsignal(signal.SIGTERM) is signal.SIG_IGN
    finally:
        signal.signal(signal.SIGTERM, first)


def test_away_from_the_main_thread_the_run_goes_on_with_no_handler() -> None:
    # Python lets only the main thread set a handler.
    ran: list[bool] = []

    def work() -> None:
        with recorded_stop(Progress()):
            ran.append(True)

    thread = threading.Thread(target=work)
    thread.start()
    thread.join()

    assert ran == [True]
