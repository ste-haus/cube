"""The map's style, sprites and glyphs, relayed from VersaTiles through cube's cache.

The rewrite is the point of it: a panel is never sent to VersaTiles for anything but the vector
tiles, and the relay can never be steered anywhere but VersaTiles' sprites and glyphs.
"""

import errno
import json
import os
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from cube.app import create_app
from cube.basemap import ASSETS_URL, RESOURCES_DIRECTORY, STYLE_FILE, MapAssets, UnknownAssetError, localised
from cube.cache import MAP_KIND, DiskCache
from cube.upstream import Upstream, UpstreamError

LOCAL_SPRITE = "/api/map/sprites/basics/sprites"
LOCAL_GLYPHS = "/api/map/glyphs/{fontstack}/{range}.pbf"
SPRITE_FILES = ["sprites.json", "sprites.png", "sprites@2x.json", "sprites@2x.png"]
FOREIGN_SPRITE = "https://elsewhere.example/sprite"

STYLE_ROUTE = "/api/map/style.json"
GLYPH_ROUTE = "/api/map/glyphs/noto_sans_regular/0-255.pbf"
OWN_STYLE = {"name": "ours", "glyphs": f"{ASSETS_URL}glyphs/{{fontstack}}/{{range}}.pbf"}
OWN_GLYPHS = b"our letters"
GLYPH_FILE = "glyphs/noto_sans_regular/0-255.pbf"
GLYPH_URL = f"{ASSETS_URL}glyphs/noto_sans_regular/0-255.pbf"
STYLE_OUTSIDE_THE_RELAY_ROUTE = "/api/map/styles/eclipse/style.json"

OK = 200
NOT_FOUND = 404
PROTOBUF_CONTENT_TYPE = "application/x-protobuf"


@pytest.fixture
def own_map(tmp_path) -> Path:
    """Where an installation keeps its own map, with nothing in it yet."""

    directory = tmp_path / "resources" / RESOURCES_DIRECTORY
    directory.mkdir(parents=True)

    return directory


@pytest.fixture
def assets(tmp_path, own_map, fake_upstream) -> MapAssets:
    cache = DiskCache(tmp_path)

    return MapAssets(cache, Upstream(cache, fake_upstream.client()), own_map.parent)


def test_the_style_sends_a_panel_to_cube_for_its_sprites_and_glyphs(fake_upstream):
    style = localised(fake_upstream.style)

    assert style["sprite"] == [{"id": "basics", "url": LOCAL_SPRITE}]
    assert style["glyphs"] == LOCAL_GLYPHS
    assert style["sources"] == fake_upstream.style["sources"]


def test_an_address_outside_versatiles_assets_is_left_alone():
    assert localised({"sprite": FOREIGN_SPRITE})["sprite"] == FOREIGN_SPRITE


async def test_a_refresh_keeps_the_sprite_sheets_and_the_style_that_names_them(assets, tmp_path):
    await assets.refresh()

    sheets = tmp_path / MAP_KIND / "sprites" / "basics"
    assert sorted(path.name for path in sheets.iterdir()) == sorted(SPRITE_FILES)
    assert json.loads(assets.style_path.read_text())["glyphs"] == LOCAL_GLYPHS


@pytest.mark.parametrize(
    "relative",
    [
        "glyphs/../../secret.pbf",
        "glyphs/noto_sans_regular/..",
        "styles/eclipse/style.json",
        "sprites/basics/sprites.txt",
        "tiles/osm/1/2/3",
        "glyphs",
    ],
)
async def test_only_sprites_and_glyphs_are_relayed(assets, fake_upstream, relative):
    with pytest.raises(UnknownAssetError):
        await assets.asset(relative)

    assert fake_upstream.requests == []


def test_a_panel_is_handed_the_map_from_the_cache(settings, fake_upstream):
    with TestClient(create_app(settings)) as client:
        style = client.get(STYLE_ROUTE)
        first = client.get(GLYPH_ROUTE)
        second = client.get(GLYPH_ROUTE)

    assert style.status_code == OK
    assert style.json()["glyphs"] == LOCAL_GLYPHS
    assert first.content == second.content == GLYPH_URL.encode()
    assert first.headers["content-type"] == PROTOBUF_CONTENT_TYPE
    assert fake_upstream.requests.count(GLYPH_URL) == 1


async def test_an_installations_own_style_is_drawn_without_asking_versatiles(assets, own_map, fake_upstream):
    (own_map / STYLE_FILE).write_text(json.dumps(OWN_STYLE))

    await assets.refresh()

    assert json.loads(assets.style_path.read_text()) == {"name": "ours", "glyphs": LOCAL_GLYPHS}
    assert fake_upstream.requests == []


@pytest.mark.parametrize("content", ["not json", "[]"])
async def test_an_unreadable_style_of_its_own_leaves_the_last_one_up(assets, own_map, fake_upstream, content):
    (own_map / STYLE_FILE).write_text(json.dumps(OWN_STYLE))
    await assets.refresh()
    (own_map / STYLE_FILE).write_text(content)

    with pytest.raises(UpstreamError):
        await assets.refresh()

    assert json.loads(assets.style_path.read_text())["name"] == "ours"
    assert fake_upstream.requests == []


async def test_an_installations_own_glyphs_come_before_the_caches(assets, own_map, fake_upstream):
    await assets.asset(GLYPH_FILE)
    own = own_map / GLYPH_FILE
    own.parent.mkdir(parents=True)
    own.write_bytes(OWN_GLYPHS)

    assert await assets.asset(GLYPH_FILE) == own
    assert fake_upstream.requests == [GLYPH_URL]


def test_an_installations_own_files_are_served_from_a_read_only_mount(settings, fake_upstream, monkeypatch):
    own = settings.resources_path / RESOURCES_DIRECTORY
    (own / GLYPH_FILE).parent.mkdir(parents=True)
    (own / GLYPH_FILE).write_bytes(OWN_GLYPHS)
    (own / STYLE_FILE).write_text(json.dumps(OWN_STYLE))

    mark = os.utime

    def read_only(path, *args, **kwargs):
        if own in Path(path).parents:
            raise OSError(errno.EROFS, "Read-only file system")
        mark(path, *args, **kwargs)

    monkeypatch.setattr(os, "utime", read_only)

    with TestClient(create_app(settings)) as client:
        style = client.get(STYLE_ROUTE)
        glyphs = client.get(GLYPH_ROUTE)

    assert style.json()["name"] == "ours"
    assert glyphs.content == OWN_GLYPHS
    assert not [url for url in fake_upstream.requests if url.startswith(ASSETS_URL)]


def test_a_panel_cannot_steer_the_relay_elsewhere(settings):
    with TestClient(create_app(settings)) as client:
        response = client.get(STYLE_OUTSIDE_THE_RELAY_ROUTE)

    assert response.status_code == NOT_FOUND
