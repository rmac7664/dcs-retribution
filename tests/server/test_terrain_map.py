import sqlite3
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from game.server import GameContext
from game.server.terrainmap import routes


def _client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> TestClient:
    monkeypatch.setattr(routes.persistency, "base_path", lambda: tmp_path)
    game = SimpleNamespace(
        theater=SimpleNamespace(terrain=SimpleNamespace(name="GermanyCW"))
    )
    app = FastAPI()
    app.include_router(routes.router)
    app.dependency_overrides[GameContext.require] = lambda: game
    return TestClient(app)


def _write_tiles(tmp_path: Path) -> None:
    folder = tmp_path / "Retribution" / "TerrainMap"
    folder.mkdir(parents=True)
    db = sqlite3.connect(folder / "GermanyCW.mbtiles")
    db.execute("CREATE TABLE metadata (name TEXT, value TEXT)")
    db.execute(
        "CREATE TABLE tiles (zoom_level INTEGER, tile_column INTEGER, tile_row INTEGER, tile_data BLOB)"
    )
    db.executemany(
        "INSERT INTO metadata VALUES (?, ?)",
        [("minzoom", "7"), ("maxzoom", "13"), ("bounds", "8.5,49.8,10.9,51.3")],
    )
    # MBTiles rows count from the south: XYZ y=5 at zoom 3 is row 2.
    db.execute("INSERT INTO tiles VALUES (3, 4, 2, ?)", (b"tile-bytes",))
    db.commit()
    db.close()


def test_no_tiles_means_unavailable(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    client = _client(tmp_path, monkeypatch)
    assert client.get("/terrain-map/info").json()["available"] is False
    assert client.get("/terrain-map/tiles/3/4/5").status_code == 404


def test_serves_tiles_for_the_campaign_theatre(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _write_tiles(tmp_path)
    client = _client(tmp_path, monkeypatch)
    info = client.get("/terrain-map/info").json()
    assert info == {
        "available": True,
        "min_zoom": 7,
        "max_zoom": 13,
        "bounds": [8.5, 49.8, 10.9, 51.3],
    }
    hit = client.get("/terrain-map/tiles/3/4/5")
    assert hit.status_code == 200
    assert hit.headers["content-type"] == "image/webp"
    assert hit.content == b"tile-bytes"
    # Outside the exported area: empty, so the map shows nothing there.
    assert client.get("/terrain-map/tiles/3/4/4").status_code == 204
