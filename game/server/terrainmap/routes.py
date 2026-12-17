"""Serves the "DCS Terrain" base map from a local MBTiles file.

The tiles are made from DCS's own terrain by tools/terrainmap and live in
Saved Games/DCS/Retribution/TerrainMap/<theatre>.mbtiles, one file per theatre.
"""

from __future__ import annotations

import sqlite3
from pathlib import Path

from fastapi import APIRouter, Depends, Response
from pydantic import BaseModel

from game import Game, persistency
from game.server import GameContext

router: APIRouter = APIRouter(prefix="/terrain-map")


class TerrainMapInfoJs(BaseModel):
    available: bool
    min_zoom: int = 0
    max_zoom: int = 0
    # west, south, east, north in degrees
    bounds: list[float] = []


def tiles_path(game: Game) -> Path:
    name = game.theater.terrain.name
    return persistency.base_path() / "Retribution" / "TerrainMap" / f"{name}.mbtiles"


def _connect(path: Path) -> sqlite3.Connection:
    return sqlite3.connect(f"file:{path.as_posix()}?mode=ro", uri=True)


@router.get(
    "/info", operation_id="get_terrain_map_info", response_model=TerrainMapInfoJs
)
def info(game: Game = Depends(GameContext.require)) -> TerrainMapInfoJs:
    path = tiles_path(game)
    if not path.exists():
        return TerrainMapInfoJs(available=False)
    with _connect(path) as db:
        meta = dict(db.execute("SELECT name, value FROM metadata").fetchall())
    return TerrainMapInfoJs(
        available=True,
        min_zoom=int(meta.get("minzoom", 0)),
        max_zoom=int(meta.get("maxzoom", 0)),
        bounds=[float(v) for v in meta.get("bounds", "").split(",") if v],
    )


@router.get("/tiles/{z}/{x}/{y}", operation_id="get_terrain_map_tile")
def tile(z: int, x: int, y: int, game: Game = Depends(GameContext.require)) -> Response:
    path = tiles_path(game)
    if not path.exists():
        return Response(status_code=404)
    with _connect(path) as db:
        row = db.execute(
            "SELECT tile_data FROM tiles WHERE zoom_level=? AND tile_column=? AND tile_row=?",
            (z, x, (1 << z) - 1 - y),
        ).fetchone()
    if row is None:
        return Response(status_code=204)
    return Response(
        content=row[0],
        media_type="image/webp",
        headers={"Cache-Control": "max-age=3600"},
    )
