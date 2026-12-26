from __future__ import annotations

from pathlib import Path

import pytest

from image_roll.config import (
    DEFAULT_ALLOWED_HOSTS,
    DEFAULT_ANALYSIS_THREADS,
    ENV_ALLOWED_HOSTS,
    ENV_ANALYSIS_THREADS,
    ENV_CATALOGUE_DB,
    ENV_DARKTABLE_CLI,
    ENV_DEBUG,
    ENV_DOCS_LINK_BASE,
    ENV_DOCS_SERVER,
    ENV_DOCS_TOKEN,
    ENV_IMMICH_API_KEY,
    ENV_LOCAL_PORT_ONLY,
    ENV_LOGIN_PASSWORD_HASH,
    ENV_LOGIN_USER,
    ENV_MODELS_DIR,
    ENV_PHOTOS_ROOT,
    ENV_PREPARE_AHEAD,
    ENV_SESSION_SECRET,
    Settings,
)
from image_roll.errors import ConfigError


def test_from_env_reads_the_photos_root(tmp_path: Path) -> None:
    settings = Settings.from_env({ENV_PHOTOS_ROOT: str(tmp_path)})
    assert settings.photos_root == tmp_path
    assert settings.exiftool == "exiftool"
    assert settings.immich_go == "immich-go"
    assert settings.darktable_cli == "darktable-cli"
    assert settings.immich_server is None
    assert settings.ntfy_url is None


@pytest.mark.parametrize("env", [{}, {ENV_PHOTOS_ROOT: ""}, {ENV_PHOTOS_ROOT: "   "}])
def test_from_env_without_a_root_names_the_variable(env: dict[str, str]) -> None:
    with pytest.raises(ConfigError) as caught:
        Settings.from_env(env)
    assert ENV_PHOTOS_ROOT in caught.value.message
    assert caught.value.hint is not None
    assert "export" in caught.value.hint


def test_every_pipeline_path_hangs_off_the_root(tmp_path: Path) -> None:
    settings = Settings(photos_root=tmp_path)
    assert settings.inbox == tmp_path / "00_inbox"
    assert settings.incoming == tmp_path / "00_inbox" / ".incoming"
    assert settings.cull == tmp_path / "10_cull"
    assert settings.catalogue_db == tmp_path / "10_cull" / "catalogue.db"
    assert settings.previews == tmp_path / "10_cull" / "previews"
    assert settings.weights_file == tmp_path / "10_cull" / "weights.json"
    assert settings.outbox == tmp_path / "20_outbox"
    assert settings.staging == tmp_path / "20_outbox" / ".staging"
    assert settings.done == tmp_path / "30_done"
    assert settings.rejected == tmp_path / "_rejected"
    assert settings.library == tmp_path / "library"
    assert settings.archive_lock == tmp_path / "10_cull" / ".archive.lock"
    assert settings.heavy_work_lock == tmp_path / "10_cull" / ".heavy-work.lock"
    assert settings.render_scratch == tmp_path / "10_cull" / "render-scratch"
    assert settings.presets == tmp_path / "presets"
    assert settings.preset_raws == tmp_path / "presets" / "lightroom"
    assert settings.preset_exports == tmp_path / "presets" / "lightroom-exports"
    assert settings.preset_check == tmp_path / "10_cull" / "preset-check"
    assert not {settings.presets, settings.preset_check} & set(settings.layout())


def test_the_archive_lock_sits_beside_a_catalogue_that_was_moved(tmp_path: Path) -> None:
    settings = Settings(photos_root=tmp_path, catalogue_db_override=tmp_path / "local" / "c.db")
    assert settings.archive_lock == tmp_path / "local" / ".archive.lock"


def test_progress_sits_beside_the_catalogue(tmp_path: Path) -> None:
    assert Settings(photos_root=tmp_path).progress_dir == tmp_path / "10_cull" / "progress"


def test_progress_follows_a_catalogue_moved_to_local_disk(tmp_path: Path) -> None:
    settings = Settings(
        photos_root=tmp_path / "nfs", catalogue_db_override=tmp_path / "local" / "c.db"
    )
    assert settings.progress_dir == tmp_path / "local" / "progress"
    # It is no pipeline folder: the first run that writes progress makes it.
    assert settings.progress_dir not in settings.layout()


def test_the_model_files_sit_beside_the_catalogue(tmp_path: Path) -> None:
    settings = Settings(photos_root=tmp_path)

    assert settings.models_dir == tmp_path / "10_cull" / "models"
    # It is no pipeline folder: image-roll models fetch makes it.
    assert settings.models_dir not in settings.layout()


def test_the_model_files_follow_a_catalogue_moved_to_local_disk(tmp_path: Path) -> None:
    settings = Settings.from_env(
        {ENV_PHOTOS_ROOT: str(tmp_path / "nfs"), ENV_CATALOGUE_DB: str(tmp_path / "local" / "c.db")}
    )

    assert settings.models_dir == tmp_path / "local" / "models"


def test_the_model_files_folder_can_be_set(tmp_path: Path) -> None:
    root = {ENV_PHOTOS_ROOT: str(tmp_path / "photos")}

    assert Settings.from_env({**root, ENV_MODELS_DIR: str(tmp_path / "m")}).models_dir == (
        tmp_path / "m"
    )
    assert Settings.from_env({**root, ENV_MODELS_DIR: "  "}).models_dir == (
        tmp_path / "photos" / "10_cull" / "models"
    )
    assert Settings.from_env({**root, ENV_MODELS_DIR: "~/models"}).models_dir == (
        Path("~/models").expanduser()
    )
    assert ENV_MODELS_DIR == "IMAGE_ROLL_MODELS_DIR"


def test_analysis_runs_its_models_on_two_threads_unless_told_otherwise(tmp_path: Path) -> None:
    root = {ENV_PHOTOS_ROOT: str(tmp_path)}

    assert ENV_ANALYSIS_THREADS == "IMAGE_ROLL_ANALYSIS_THREADS"
    assert DEFAULT_ANALYSIS_THREADS == 2
    assert Settings(photos_root=tmp_path).analysis_threads == 2
    assert Settings.from_env(root).analysis_threads == 2
    assert Settings.from_env({**root, ENV_ANALYSIS_THREADS: "  "}).analysis_threads == 2
    assert Settings.from_env({**root, ENV_ANALYSIS_THREADS: " 4 "}).analysis_threads == 4
    assert Settings.from_env({**root, ENV_ANALYSIS_THREADS: "1"}).analysis_threads == 1


@pytest.mark.parametrize("value", ["0", "-1", "two", "1.5", "2 threads", "٣"])
def test_a_thread_count_that_is_not_a_whole_number_of_one_or_more_is_refused(
    tmp_path: Path, value: str
) -> None:
    with pytest.raises(ConfigError) as caught:
        Settings.from_env({ENV_PHOTOS_ROOT: str(tmp_path), ENV_ANALYSIS_THREADS: value})

    assert ENV_ANALYSIS_THREADS in caught.value.message
    assert repr(value) in caught.value.message
    assert caught.value.hint is not None
    assert f"{ENV_ANALYSIS_THREADS}=2" in caught.value.hint


def test_the_library_is_part_of_the_layout(tmp_path: Path) -> None:
    settings = Settings(photos_root=tmp_path / "photos")
    assert settings.library in settings.layout()


def test_ensure_layout_creates_every_folder_and_is_repeatable(tmp_path: Path) -> None:
    settings = Settings(photos_root=tmp_path / "photos")
    settings.ensure_layout()
    settings.ensure_layout()
    assert all(folder.is_dir() for folder in settings.layout())


def test_the_api_key_never_appears_in_a_repr(tmp_path: Path) -> None:
    settings = Settings.from_env({ENV_PHOTOS_ROOT: str(tmp_path), ENV_IMMICH_API_KEY: "s3cret"})
    assert settings.immich_api_key == "s3cret"
    assert "s3cret" not in repr(settings)


def test_the_catalogue_can_live_outside_the_dataset(tmp_path: Path) -> None:
    local = tmp_path / "local" / "catalogue.db"
    settings = Settings.from_env(
        {ENV_PHOTOS_ROOT: str(tmp_path / "photos"), ENV_CATALOGUE_DB: str(local)}
    )
    assert settings.catalogue_db == local


def test_the_review_app_answers_to_this_machine_only_unless_told_otherwise(tmp_path: Path) -> None:
    root = {ENV_PHOTOS_ROOT: str(tmp_path)}

    assert DEFAULT_ALLOWED_HOSTS == ("localhost", "127.0.0.1", "::1")
    assert Settings(photos_root=tmp_path).allowed_hosts == DEFAULT_ALLOWED_HOSTS
    assert Settings.from_env(root).allowed_hosts == DEFAULT_ALLOWED_HOSTS
    for blank in ("", "  ", " , ,"):
        assert Settings.from_env({**root, ENV_ALLOWED_HOSTS: blank}).allowed_hosts == (
            DEFAULT_ALLOWED_HOSTS
        )


def test_allowed_hosts_is_a_comma_separated_list_of_names(tmp_path: Path) -> None:
    settings = Settings.from_env(
        {
            ENV_PHOTOS_ROOT: str(tmp_path),
            ENV_ALLOWED_HOSTS: " Photos.Example.com, nas.tailnet.ts.net ,,localhost ",
        }
    )

    assert settings.allowed_hosts == ("photos.example.com", "nas.tailnet.ts.net", "localhost")
    assert Settings.from_env(
        {ENV_PHOTOS_ROOT: str(tmp_path), ENV_ALLOWED_HOSTS: "*"}
    ).allowed_hosts == ("*",)


def test_the_promote_lock_sits_beside_the_catalogue(tmp_path: Path) -> None:
    inside = Settings(photos_root=tmp_path / "photos")
    moved = Settings(
        photos_root=tmp_path / "photos", catalogue_db_override=tmp_path / "db" / "c.db"
    )

    assert inside.promote_lock("2026-12-01_x_01") == inside.cull / ".promote-2026-12-01_x_01.lock"
    assert moved.promote_lock("2026-12-01_x_01").parent == tmp_path / "db"


def test_what_the_render_queue_needs_sits_beside_the_catalogue(tmp_path: Path) -> None:
    """On the server's own disk, where a lock holds and no disk of the dataset wakes."""
    inside = Settings(photos_root=tmp_path / "photos")
    moved = Settings(
        photos_root=tmp_path / "photos", catalogue_db_override=tmp_path / "db" / "c.db"
    )

    for name in ("analysis_waiting_lock", "queue_turn_lock", "render_queue"):
        assert getattr(inside, name).parent == inside.cull
        assert getattr(moved, name).parent == tmp_path / "db"
    assert moved.render_queue.name == "render-queue"


def test_the_login_settings_are_read_and_default_to_none(tmp_path: Path) -> None:
    plain = Settings.from_env({ENV_PHOTOS_ROOT: str(tmp_path)})
    settings = Settings.from_env(
        {
            ENV_PHOTOS_ROOT: str(tmp_path),
            ENV_LOGIN_USER: " reviewer ",
            ENV_LOGIN_PASSWORD_HASH: " scrypt:16:1:1:aa:bb\n",
            ENV_SESSION_SECRET: " s3cret-session-key ",
        }
    )

    assert (plain.login_user, plain.login_password_hash, plain.session_secret) == (None,) * 3
    assert plain.debug is False
    assert settings.login_user == "reviewer"
    assert settings.login_password_hash == "scrypt:16:1:1:aa:bb"
    assert settings.session_secret == "s3cret-session-key"


def test_the_password_hash_and_the_session_secret_never_appear_in_a_repr(tmp_path: Path) -> None:
    settings = Settings.from_env(
        {
            ENV_PHOTOS_ROOT: str(tmp_path),
            ENV_LOGIN_USER: "reviewer",
            ENV_LOGIN_PASSWORD_HASH: "scrypt:16:1:1:aa:bb",
            ENV_SESSION_SECRET: "s3cret-session-key",
        }
    )

    assert "scrypt:16" not in repr(settings)
    assert "s3cret-session-key" not in repr(settings)
    assert "reviewer" in repr(settings)


def test_the_documentation_server_settings_are_read_and_default_to_none(tmp_path: Path) -> None:
    plain = Settings.from_env({ENV_PHOTOS_ROOT: str(tmp_path)})
    settings = Settings.from_env(
        {
            ENV_PHOTOS_ROOT: str(tmp_path),
            ENV_DOCS_SERVER: " http://docs.invalid:8080 ",
            ENV_DOCS_TOKEN: " a-made-up-service-token\n",
            ENV_DOCS_LINK_BASE: " https://documentation.itsa-pizza.com ",
        }
    )

    assert (plain.docs_server, plain.docs_token, plain.docs_link_base) == (None,) * 3
    assert settings.docs_server == "http://docs.invalid:8080"
    assert settings.docs_token == "a-made-up-service-token"
    assert settings.docs_link_base == "https://documentation.itsa-pizza.com"


def test_the_documentation_server_token_never_appears_in_a_repr(tmp_path: Path) -> None:
    settings = Settings.from_env(
        {
            ENV_PHOTOS_ROOT: str(tmp_path),
            ENV_DOCS_SERVER: "http://docs.invalid:8080",
            ENV_DOCS_TOKEN: "a-made-up-service-token",
            ENV_DOCS_LINK_BASE: "https://documentation.itsa-pizza.com",
        }
    )

    assert "a-made-up-service-token" not in repr(settings)
    assert "documentation.itsa-pizza.com" in repr(settings)


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("", False),
        ("0", False),
        ("false", False),
        ("No", False),
        ("off", False),
        ("1", True),
        ("true", True),
        (" YES ", True),
        ("on", True),
    ],
)
def test_the_debug_setting_is_a_yes_or_a_no(tmp_path: Path, value: str, expected: bool) -> None:
    settings = Settings.from_env({ENV_PHOTOS_ROOT: str(tmp_path), ENV_DEBUG: value})

    assert settings.debug is expected


def test_a_debug_setting_that_is_neither_is_refused(tmp_path: Path) -> None:
    with pytest.raises(ConfigError) as caught:
        Settings.from_env({ENV_PHOTOS_ROOT: str(tmp_path), ENV_DEBUG: "maybe"})

    assert ENV_DEBUG in caught.value.message
    assert "'maybe'" in caught.value.message
    assert caught.value.hint is not None
    assert f"{ENV_DEBUG}=1" in caught.value.hint


@pytest.mark.parametrize(
    ("value", "expected"), [(None, True), ("", True), ("1", True), ("0", False), ("off", False)]
)
def test_kept_photos_are_prepared_ahead_of_time_unless_it_is_turned_off(
    tmp_path: Path, value: str | None, expected: bool
) -> None:
    given = {} if value is None else {ENV_PREPARE_AHEAD: value}
    settings = Settings.from_env({ENV_PHOTOS_ROOT: str(tmp_path), **given})
    assert settings.prepare_ahead is expected


def test_a_switch_that_is_on_by_itself_says_how_to_turn_it_off(tmp_path: Path) -> None:
    with pytest.raises(ConfigError) as caught:
        Settings.from_env({ENV_PHOTOS_ROOT: str(tmp_path), ENV_PREPARE_AHEAD: "never"})
    assert f"{ENV_PREPARE_AHEAD}=0" in (caught.value.hint or "")


@pytest.mark.parametrize(
    ("value", "expected"), [("", False), ("  ", False), ("1", True), (" 1 ", True)]
)
def test_the_local_port_setting_is_1_or_nothing(tmp_path: Path, value: str, expected: bool) -> None:
    settings = Settings.from_env({ENV_PHOTOS_ROOT: str(tmp_path), ENV_LOCAL_PORT_ONLY: value})

    assert settings.local_port_only is expected
    assert Settings.from_env({ENV_PHOTOS_ROOT: str(tmp_path)}).local_port_only is False


@pytest.mark.parametrize("value", ["yes", "true", "0", "2", "on"])
def test_a_local_port_setting_that_is_not_1_is_refused(tmp_path: Path, value: str) -> None:
    """ADR-0020: one value, so a typo or a "0" meant as off never opens the port."""
    with pytest.raises(ConfigError) as caught:
        Settings.from_env({ENV_PHOTOS_ROOT: str(tmp_path), ENV_LOCAL_PORT_ONLY: value})

    assert ENV_LOCAL_PORT_ONLY in caught.value.message
    assert repr(value) in caught.value.message
    assert caught.value.hint is not None
    assert f"{ENV_LOCAL_PORT_ONLY}=1" in caught.value.hint
    assert "leave it out" in caught.value.hint


def test_the_raw_engine_can_be_named(tmp_path: Path) -> None:
    env = {ENV_PHOTOS_ROOT: str(tmp_path), ENV_DARKTABLE_CLI: " /opt/darktable-cli "}
    assert Settings.from_env(env).darktable_cli == "/opt/darktable-cli"
    assert Settings.from_env({**env, ENV_DARKTABLE_CLI: " "}).darktable_cli == "darktable-cli"
