"""Settings and the pipeline's folder layout.

The photos dataset is a pipeline of folders (README, "Folder layout"). Every
path in it is derived here from one root, so no other module builds one by hand.
"""

from __future__ import annotations

import os
import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path

from image_roll.errors import ConfigError
from image_roll.quiet_hours import DEFAULT_HOURS, DEFAULT_ZONE, NO_HOURS, QuietHours

ENV_PHOTOS_ROOT = "IMAGE_ROLL_PHOTOS_ROOT"
ENV_CATALOGUE_DB = "IMAGE_ROLL_CATALOGUE_DB"
ENV_MODELS_DIR = "IMAGE_ROLL_MODELS_DIR"
ENV_ANALYSIS_THREADS = "IMAGE_ROLL_ANALYSIS_THREADS"
ENV_EXIFTOOL = "IMAGE_ROLL_EXIFTOOL"
ENV_IMMICH_GO = "IMAGE_ROLL_IMMICH_GO"
ENV_DARKTABLE_CLI = "IMAGE_ROLL_DARKTABLE_CLI"
ENV_IMMICH_SERVER = "IMAGE_ROLL_IMMICH_SERVER"
ENV_IMMICH_API_KEY = "IMAGE_ROLL_IMMICH_API_KEY"
ENV_NTFY_URL = "IMAGE_ROLL_NTFY_URL"
ENV_QUIET_HOURS = "IMAGE_ROLL_QUIET_HOURS"
ENV_TIME_ZONE = "IMAGE_ROLL_TIME_ZONE"
ENV_PREPARE_AHEAD = "IMAGE_ROLL_PREPARE_AHEAD"
ENV_ALLOWED_HOSTS = "IMAGE_ROLL_ALLOWED_HOSTS"
ENV_LOGIN_USER = "IMAGE_ROLL_LOGIN_USER"
ENV_LOGIN_PASSWORD_HASH = "IMAGE_ROLL_LOGIN_PASSWORD_HASH"
ENV_SESSION_SECRET = "IMAGE_ROLL_SESSION_SECRET"
ENV_DOCS_SERVER = "IMAGE_ROLL_DOCS_SERVER"
ENV_DOCS_TOKEN = "IMAGE_ROLL_DOCS_TOKEN"
ENV_DOCS_LINK_BASE = "IMAGE_ROLL_DOCS_LINK_BASE"
ENV_DEBUG = "IMAGE_ROLL_DEBUG"
ENV_LOCAL_PORT_ONLY = "IMAGE_ROLL_LOCAL_PORT_ONLY"

#: The threads each model session of an analysis uses when the setting is left out. The guest
#: has 2 vCPUs, and the models were measured on it at 2 (journal 261217-model-measurements).
DEFAULT_ANALYSIS_THREADS = 2

#: The host names the review app answers to when the setting is left out: this machine only.
DEFAULT_ALLOWED_HOSTS: tuple[str, ...] = ("localhost", "127.0.0.1", "::1")

_YES = frozenset({"1", "true", "yes", "on"})
_NO = frozenset({"0", "false", "no", "off"})


def _flag(source: Mapping[str, str], name: str, *, left_out: bool = False) -> bool:
    """A yes-or-no setting. Left out or empty, it is ``left_out``."""
    value = source.get(name, "").strip().lower()
    if not value:
        return left_out
    if value in _YES:
        return True
    if value in _NO:
        return False
    raise ConfigError(
        f"{name} is set to {value!r}, which is neither a yes nor a no.",
        hint=f"Set {name}=0 to turn it off, or leave it out to keep it on."
        if left_out
        else f"Set {name}=1 to turn it on, or leave it out to keep it off.",
    )


def _analysis_threads(source: Mapping[str, str]) -> int:
    """How many threads each model session uses: a whole number of 1 or more, 2 when left out."""
    value = source.get(ENV_ANALYSIS_THREADS, "").strip()
    if not value:
        return DEFAULT_ANALYSIS_THREADS
    if re.fullmatch(r"[0-9]+", value) and int(value) >= 1:
        return int(value)
    raise ConfigError(
        f"{ENV_ANALYSIS_THREADS} is set to {value!r}, which is not a whole number of 1 or more.",
        hint=f"Set it to the number of CPU cores analysis may use, such as "
        f"{ENV_ANALYSIS_THREADS}={DEFAULT_ANALYSIS_THREADS}, or leave it out for "
        f"{DEFAULT_ANALYSIS_THREADS}.",
    )


def _quiet_hours(source: Mapping[str, str]) -> QuietHours:
    """The hours in which nothing starts by itself. Midnight to 09:00 when left out."""
    hours = source.get(ENV_QUIET_HOURS, "").strip() or DEFAULT_HOURS
    zone = source.get(ENV_TIME_ZONE, "").strip() or DEFAULT_ZONE
    try:
        return QuietHours.read(hours, zone)
    except ValueError as error:
        raise ConfigError(
            f"The quiet hours can't be read: {error}.",
            hint=f"Set {ENV_QUIET_HOURS} to a start and an end such as {DEFAULT_HOURS}, or to "
            f"{NO_HOURS}, and {ENV_TIME_ZONE} to a time zone such as {DEFAULT_ZONE}.",
        ) from error


def _local_port_only(source: Mapping[str, str]) -> bool:
    """Whether the server's port is reachable from this machine only. ``1`` or nothing (ADR-0020).

    One value only: a typo, or a ``0`` meant as off, is refused rather than read either way.
    """
    value = source.get(ENV_LOCAL_PORT_ONLY, "").strip()
    if value in ("", "1"):
        return value == "1"
    raise ConfigError(
        f"{ENV_LOCAL_PORT_ONLY} is set to {value!r}, and the only value it takes is 1.",
        hint=f"Set {ENV_LOCAL_PORT_ONLY}=1 only when the server's port is published on this "
        "machine alone (as a container with -p 127.0.0.1:8420:8420), or leave it out.",
    )


@dataclass(frozen=True, slots=True)
class Settings:
    """Where the dataset lives and which external tools and services to use."""

    photos_root: Path
    #: Overrides the catalogue's place in ``10_cull``. Set it to a path on local disk
    #: when the dataset is a network share: SQLite is not safe over NFS or SMB.
    catalogue_db_override: Path | None = None
    #: Overrides where the model files live, beside the catalogue (:attr:`models_dir`).
    models_dir_override: Path | None = None
    #: The intra-op threads of each model session analysis opens. One model runs at a time.
    analysis_threads: int = DEFAULT_ANALYSIS_THREADS
    exiftool: str = "exiftool"
    immich_go: str = "immich-go"
    #: The RAW engine. ``image_roll.render.engine`` takes one version of it only (ADR-0032).
    darktable_cli: str = "darktable-cli"
    immich_server: str | None = None
    # Never shown in a repr, a log line or an error message.
    immich_api_key: str | None = field(default=None, repr=False)
    ntfy_url: str | None = None
    #: When nothing works on the dataset by itself (``image_roll.quiet_hours``).
    quiet_hours: QuietHours = field(default_factory=QuietHours.read)
    #: Whether the RAW files of kept photos are prepared before anyone opens them in Edit
    #: (``image_roll.render.ahead``).
    prepare_ahead: bool = True
    #: The host names the review app answers to, without ports. A request whose ``Host``
    #: header names another host is refused. ``*`` turns the check off.
    allowed_hosts: tuple[str, ...] = DEFAULT_ALLOWED_HOSTS
    #: The review app's one user. With the hash and the secret below it turns the login
    #: on. ``image_roll.web.auth`` checks the three and decides what the app enforces.
    login_user: str | None = None
    #: The password as ``image-roll hash-password`` printed it. Never the password itself.
    login_password_hash: str | None = field(default=None, repr=False)
    #: The key that signs the session cookie.
    session_secret: str | None = field(default=None, repr=False)
    #: The documentation server's API address, its service token and the address of its
    #: web app, which links open. All three or none: ``image_roll.search.docs`` checks them.
    docs_server: str | None = None
    #: Never shown in a repr, a log line, an error message or a response.
    docs_token: str | None = field(default=None, repr=False)
    docs_link_base: str | None = None
    #: Serves the API's own docs page and schema. Off on anything another machine reaches.
    debug: bool = False
    #: Says the server's port is published on this machine only, so a server with no login
    #: may listen on an address that is not loopback (ADR-0020). Nothing here can check it.
    local_port_only: bool = False

    @classmethod
    def from_env(cls, env: Mapping[str, str] | None = None) -> Settings:
        """Build settings from environment variables (``os.environ`` by default)."""
        source = os.environ if env is None else env
        root = source.get(ENV_PHOTOS_ROOT, "").strip()
        if not root:
            raise ConfigError(
                f"{ENV_PHOTOS_ROOT} is not set, so image-roll does not know where the photos "
                "dataset is.",
                hint=f"Set it to the dataset root: export {ENV_PHOTOS_ROOT}=/mnt/photos",
            )
        catalogue_db = source.get(ENV_CATALOGUE_DB, "").strip()
        models_dir = source.get(ENV_MODELS_DIR, "").strip()
        hosts = tuple(
            host.strip().lower()
            for host in source.get(ENV_ALLOWED_HOSTS, "").split(",")
            if host.strip()
        )
        return cls(
            photos_root=Path(root).expanduser(),
            catalogue_db_override=Path(catalogue_db).expanduser() if catalogue_db else None,
            models_dir_override=Path(models_dir).expanduser() if models_dir else None,
            analysis_threads=_analysis_threads(source),
            exiftool=source.get(ENV_EXIFTOOL, "").strip() or "exiftool",
            immich_go=source.get(ENV_IMMICH_GO, "").strip() or "immich-go",
            darktable_cli=source.get(ENV_DARKTABLE_CLI, "").strip() or "darktable-cli",
            immich_server=source.get(ENV_IMMICH_SERVER, "").strip() or None,
            immich_api_key=source.get(ENV_IMMICH_API_KEY, "").strip() or None,
            ntfy_url=source.get(ENV_NTFY_URL, "").strip() or None,
            quiet_hours=_quiet_hours(source),
            prepare_ahead=_flag(source, ENV_PREPARE_AHEAD, left_out=True),
            allowed_hosts=hosts or DEFAULT_ALLOWED_HOSTS,
            login_user=source.get(ENV_LOGIN_USER, "").strip() or None,
            login_password_hash=source.get(ENV_LOGIN_PASSWORD_HASH, "").strip() or None,
            session_secret=source.get(ENV_SESSION_SECRET, "").strip() or None,
            docs_server=source.get(ENV_DOCS_SERVER, "").strip() or None,
            docs_token=source.get(ENV_DOCS_TOKEN, "").strip() or None,
            docs_link_base=source.get(ENV_DOCS_LINK_BASE, "").strip() or None,
            debug=_flag(source, ENV_DEBUG),
            local_port_only=_local_port_only(source),
        )

    @property
    def inbox(self) -> Path:
        """One folder per roll. Never modified once a roll is complete."""
        return self.photos_root / "00_inbox"

    @property
    def incoming(self) -> Path:
        """Rolls still being copied. A roll moves to the inbox only when verified."""
        return self.inbox / ".incoming"

    @property
    def cull(self) -> Path:
        """The culling app's own state: catalogue, previews, weights."""
        return self.photos_root / "10_cull"

    @property
    def catalogue_db(self) -> Path:
        return self.catalogue_db_override or self.cull / "catalogue.db"

    def promote_lock(self, roll_name: str) -> Path:
        """The file a promote of this roll locks while it runs.

        It sits beside the catalogue: SQLite needs working file locks there, so the
        folder is known to have them.
        """
        return self.catalogue_db.parent / f".promote-{roll_name}.lock"

    @property
    def progress_dir(self) -> Path:
        """One JSON file per running ingest, analysis or render (``docs/ingest.md`` §9).

        Beside the catalogue, so on local disk when the catalogue is moved there. It is
        no pipeline folder: the first run that writes progress makes it.
        """
        return self.catalogue_db.parent / "progress"

    @property
    def models_dir(self) -> Path:
        """The model files analysis runs, which ``image-roll models fetch`` downloads.

        Beside the catalogue unless ``IMAGE_ROLL_MODELS_DIR`` moves it, so on local disk when
        the catalogue is moved there, as it is when the dataset is a network share. Analysis
        and the health check read it. It is no pipeline folder: the fetch makes it.
        """
        return self.models_dir_override or self.catalogue_db.parent / "models"

    @property
    def previews(self) -> Path:
        """Every derived image, renders included (``image_roll.preview_cache``)."""
        return self.cull / "previews"

    @property
    def render_scratch(self) -> Path:
        """The RAW engine's work folder: a copy of one RAW file, its settings and its log.

        Beside the catalogue, so on local disk when the catalogue is moved there. It holds
        nothing a render needs again, and every run starts by emptying it.
        """
        return self.catalogue_db.parent / "render-scratch"

    @property
    def heavy_work_lock(self) -> Path:
        """The file that keeps a render and an analysis apart (``image_roll.heavy_work``).

        It sits beside the catalogue for the reason :meth:`promote_lock` gives.
        """
        return self.catalogue_db.parent / ".heavy-work.lock"

    @property
    def analysis_waiting_lock(self) -> Path:
        """The file an analysis locks while it waits for its turn and while it runs."""
        return self.catalogue_db.parent / ".analysis-waiting.lock"

    @property
    def queue_turn_lock(self) -> Path:
        """The file that says that the render under way is the queue's and not a person's."""
        return self.catalogue_db.parent / ".queue-turn.lock"

    @property
    def render_waiting_lock(self) -> Path:
        """The file that a render a person started locks while it waits and while it runs."""
        return self.catalogue_db.parent / ".render-waiting.lock"

    @property
    def ahead_turn_lock(self) -> Path:
        """The file that says that the queue's render is one that nobody waits for."""
        return self.catalogue_db.parent / ".ahead-turn.lock"

    @property
    def render_queue(self) -> Path:
        """The RAW files the app asked for, one small file each (``image_roll.render.queue``).

        Beside the catalogue, so on local disk when the catalogue is moved there: a request
        then wakes no disk of the dataset. The app and the queue's command make it.
        """
        return self.catalogue_db.parent / "render-queue"

    @property
    def finished_send_lock(self) -> Path:
        """The file that the one run that sends finished photos to Immich holds."""
        return self.catalogue_db.parent / ".finished-send.lock"

    @property
    def weights_file(self) -> Path:
        return self.cull / "weights.json"

    @property
    def presets(self) -> Path:
        """What the preset check reads, put there by hand (``docs/presets.md`` §7).

        The person's own data, and read-only for every command. It is no pipeline folder:
        nothing makes it.
        """
        return self.photos_root / "presets"

    @property
    def preset_raws(self) -> Path:
        """Copies of the RAW files that were exported."""
        return self.presets / "lightroom"

    @property
    def preset_exports(self) -> Path:
        """The editor's exports, one folder per preset."""
        return self.presets / "lightroom-exports"

    @property
    def preset_check(self) -> Path:
        """What the preset check found, for the app's Presets page. All of it can be made again."""
        return self.cull / "preset-check"

    @property
    def outbox(self) -> Path:
        """Approved rolls waiting for upload, each with a READY file."""
        return self.photos_root / "20_outbox"

    @property
    def staging(self) -> Path:
        """Where promote writes first, before the rename into the outbox."""
        return self.outbox / ".staging"

    @property
    def done(self) -> Path:
        """Rolls already uploaded to Immich."""
        return self.photos_root / "30_done"

    @property
    def library(self) -> Path:
        """The kept originals, in ``YYYY/MM/DD`` folders by capture date (ADR-0010)."""
        return self.photos_root / "library"

    @property
    def archive_lock(self) -> Path:
        """The file an archive locks while it moves files into the library.

        One lock for every roll, because rolls share the library's day folders. It
        sits beside the catalogue for the reason :meth:`promote_lock` gives.
        """
        return self.catalogue_db.parent / ".archive.lock"

    @property
    def rejected(self) -> Path:
        return self.photos_root / "_rejected"

    def layout(self) -> tuple[Path, ...]:
        """Every folder the pipeline needs, parents first."""
        return (
            self.photos_root,
            self.inbox,
            self.incoming,
            self.cull,
            self.previews,
            self.outbox,
            self.staging,
            self.done,
            self.library,
            self.rejected,
        )

    def ensure_layout(self) -> None:
        """Create any pipeline folder that does not exist yet."""
        for folder in self.layout():
            folder.mkdir(parents=True, exist_ok=True)
