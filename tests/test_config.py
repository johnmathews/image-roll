from __future__ import annotations

from pathlib import Path

import pytest

from image_roll.config import (
    ENV_CATALOGUE_DB,
    ENV_IMMICH_API_KEY,
    ENV_PHOTOS_ROOT,
    Settings,
)
from image_roll.errors import ConfigError


def test_from_env_reads_the_photos_root(tmp_path: Path) -> None:
    settings = Settings.from_env({ENV_PHOTOS_ROOT: str(tmp_path)})
    assert settings.photos_root == tmp_path
    assert settings.exiftool == "exiftool"
    assert settings.immich_go == "immich-go"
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
