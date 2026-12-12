"""The front end's place: built files at ``/`` when they exist, and the API always wins."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

import image_roll.web
from image_roll.config import Settings
from image_roll.web.app import DEFAULT_STATIC_DIR, create_app
from tests.web.support import BASE_URL, error_of

INDEX = "<!doctype html><title>image-roll</title><div id=app></div>"


@pytest.fixture
def built(tmp_path: Path) -> Path:
    """A folder shaped like a Vite build."""
    folder = tmp_path / "dist"
    (folder / "assets").mkdir(parents=True)
    (folder / "index.html").write_text(INDEX)
    (folder / "assets" / "app-4f2a.js").write_text("console.log('image-roll')")
    (folder / "assets" / "app-91bc.css").write_text("body { margin: 0 }")
    (folder / "favicon.svg").write_text("<svg xmlns='http://www.w3.org/2000/svg'/>")
    (tmp_path / "secret.txt").write_text("outside the built files")
    return folder


@pytest.fixture
def site(shared: Settings, built: Path) -> Iterator[TestClient]:
    with TestClient(create_app(shared, static_dir=built), base_url=BASE_URL) as client:
        yield client


def test_without_built_files_the_root_says_so_in_plain_text(
    shared: Settings, tmp_path: Path
) -> None:
    with TestClient(
        create_app(shared, static_dir=tmp_path / "not-built"), base_url=BASE_URL
    ) as client:
        root = client.get("/")
        route = client.get("/rolls/2026-12-11_demo_01")
        health = client.get("/api/health")

    assert root.status_code == 200
    assert root.headers["content-type"].startswith("text/plain")
    assert "/api" in root.text
    assert "front end" in root.text
    error = error_of(route, 404, "not_found")
    assert "/rolls/2026-12-11_demo_01" in error["message"]
    assert health.status_code == 200


def test_the_default_folder_is_static_inside_the_web_package(shared: Settings) -> None:
    assert Path(image_roll.web.__file__).parent / "static" == DEFAULT_STATIC_DIR

    with TestClient(create_app(shared), base_url=BASE_URL) as client:
        root = client.get("/")

    # The folder is a build output: a checkout holds it only once the front end has been built.
    built = (DEFAULT_STATIC_DIR / "index.html").is_file()
    assert root.headers["content-type"].startswith("text/html" if built else "text/plain")


def test_built_files_are_served_at_the_root(site: TestClient) -> None:
    root = site.get("/")
    script = site.get("/assets/app-4f2a.js")
    styles = site.get("/assets/app-91bc.css")
    icon = site.get("/favicon.svg")

    assert root.status_code == 200
    assert root.text == INDEX
    assert root.headers["content-type"].startswith("text/html")
    assert script.text == "console.log('image-roll')"
    assert "javascript" in script.headers["content-type"]
    assert styles.headers["content-type"].startswith("text/css")
    assert icon.headers["content-type"].startswith("image/svg")
    assert site.head("/").status_code == 200


def test_a_client_side_route_gets_the_index_page(site: TestClient) -> None:
    for path in (
        "/rolls",
        "/rolls/2026-12-11_demo_01",
        "/rolls/2026-12-11_demo_01/shots/12",
        "/x/",
    ):
        response = site.get(path)
        assert response.status_code == 200, path
        assert response.text == INDEX
        assert response.headers["cache-control"] == "no-cache"


def test_a_missing_file_with_an_extension_is_a_404(site: TestClient) -> None:
    for path in ("/assets/app-old.js", "/missing.png", "/assets/"):
        if path.endswith("/"):
            continue
        error = error_of(site.get(path), 404, "not_found")
        assert path in error["message"]


def test_the_api_always_wins_over_the_built_files(site: TestClient, built: Path) -> None:
    (built / "api").mkdir()
    (built / "api" / "health").write_text("a file that must never be served")
    (built / "api" / "rolls.html").write_text("nor this one")

    health = site.get("/api/health")
    unknown = site.get("/api/no-such-endpoint")
    shadowed = site.get("/api/rolls.html")
    wrong_method = site.post("/api/rolls")

    assert health.json()["status"] == "ok"
    error_of(unknown, 404, "not_found")
    error_of(shadowed, 404, "not_found")
    error_of(wrong_method, 405, "method_not_allowed")
    for response in (health, unknown, shadowed, wrong_method):
        assert response.headers["content-type"] == "application/json"


@pytest.mark.parametrize(
    "path",
    [
        "/../secret.txt",
        "/..%2Fsecret.txt",
        "/%2e%2e/secret.txt",
        "/assets/../../secret.txt",
        "/assets/..%2F..%2Fsecret.txt",
        "//etc/passwd",
        "/%2Fetc%2Fpasswd",
    ],
)
def test_a_path_that_climbs_out_of_the_built_files_serves_nothing_from_outside(
    site: TestClient, path: str
) -> None:
    response = site.get(path)

    assert "outside the built files" not in response.text
    assert "root:" not in response.text
    # Either the index page (a client-side route as far as the server can tell) or a 404.
    assert response.status_code in (200, 404)
    if response.status_code == 200:
        assert response.text == INDEX


def test_a_link_in_the_built_files_that_points_outside_is_not_followed(
    site: TestClient, built: Path
) -> None:
    (built / "assets" / "leak.txt").symlink_to(built.parent / "secret.txt")

    response = site.get("/assets/leak.txt")

    assert response.status_code == 404
    assert "outside the built files" not in response.text


@pytest.mark.parametrize("path", ["/a%00b", "/assets/app%00.js", "/%00", "/rolls/x%00/shots"])
def test_a_path_with_a_nul_character_is_a_404_and_not_a_server_error(
    site: TestClient, path: str
) -> None:
    """No file has such a name, and asking the file system for one raises."""
    error = error_of(site.get(path), 404, "not_found")

    assert "Nothing is served" in error["message"]


def test_other_methods_on_a_page_path_are_refused(site: TestClient) -> None:
    response = site.post("/rolls")

    assert response.status_code in (404, 405)
    assert set(response.json()) == {"error"}


def test_a_font_is_served_as_a_font_whatever_the_system_knows_about_types(
    site: TestClient, built: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A slim container has no system type table, and a guess there gave octet-stream."""
    (built / "fonts").mkdir()
    (built / "fonts" / "plex.woff2").write_bytes(b"wOF2")
    monkeypatch.setattr("starlette.responses.guess_type", lambda *args, **kwargs: (None, None))

    response = site.get("/fonts/plex.woff2")

    assert response.status_code == 200
    assert response.headers["content-type"] == "font/woff2"
