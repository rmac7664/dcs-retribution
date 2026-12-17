"""Turn a DCS terrain export into map tiles for the planner's "DCS Terrain" map.

Usage:
    python tools/terrainmap/make_tiles.py EXPORT_DIR TOWNS_LUA OUT.mbtiles [--max-zoom 13]

EXPORT_DIR is Saved Games/DCS/Retribution/TerrainExport/<theatre> as written by
terrain_export.lua. TOWNS_LUA is the theatre's DCS Mods/terrains/<theatre>/map/towns.lua.
The output is one MBTiles file (WebP tiles); the planner reads it from
Saved Games/DCS/Retribution/TerrainMap/<theatre>.mbtiles.

Needs numpy, pillow, pyproj (from requirements.txt) and cairocffi.
"""

from __future__ import annotations

import argparse
import io
import math
import re
import sqlite3
from dataclasses import dataclass
from pathlib import Path

import cairocffi as cairo
import dcs
import numpy as np
from PIL import Image

TILE = 256

# Elevation (m) -> chart colour, in the style of a TPC.
HYPSO = [
    (-50, (196, 214, 170)),
    (0, (186, 208, 158)),
    (150, (206, 216, 162)),
    (300, (226, 220, 170)),
    (500, (230, 208, 160)),
    (750, (216, 186, 142)),
    (1000, (198, 164, 124)),
    (1500, (176, 146, 116)),
    (2500, (236, 234, 230)),
]
WATER = np.array([150, 190, 222], dtype=np.float32)
SHALLOW = np.array([176, 208, 230], dtype=np.float32)
RUNWAY = np.array([96, 96, 96], dtype=np.float32)


@dataclass
class Export:
    theatre: str
    x0: float
    z0: float
    size: float
    height_step: float
    surface_step: float
    heights: np.ndarray
    surface: np.ndarray
    roads: list[np.ndarray]
    rails: list[np.ndarray]


def read_meta(path: Path) -> dict[str, str]:
    text = path.read_text(encoding="utf-8")
    return dict(re.findall(r"(\w+)\s*=\s*\"?([^,\"}]+)\"?", text))


def read_lines(path: Path) -> list[np.ndarray]:
    lines = []
    if path.exists():
        for raw in path.read_text(encoding="utf-8").splitlines():
            pts = [p.split(",") for p in raw.strip().split(";") if p]
            if len(pts) >= 2:
                lines.append(np.array(pts, dtype=np.float64))
    return lines


def read_export(folder: Path) -> Export:
    meta = read_meta(folder / "meta.lua")
    if meta.get("state") != "complete":
        raise SystemExit(
            f"Export in {folder} is not complete (state={meta.get('state')})"
        )
    heights = np.loadtxt(folder / "heights.txt", dtype=np.float32, ndmin=2)
    surface = np.loadtxt(folder / "surface.txt", dtype=np.uint8, ndmin=2)
    return Export(
        theatre=meta["theatre"],
        x0=float(meta["x0"]),
        z0=float(meta["z0"]),
        size=float(meta["size"]),
        height_step=float(meta["heightStep"]),
        surface_step=float(meta["surfaceStep"]),
        heights=heights,
        surface=surface,
        roads=read_lines(folder / "roads.txt"),
        rails=read_lines(folder / "rails.txt"),
    )


def read_towns(path: Path) -> list[tuple[str, float, float]]:
    text = path.read_text(encoding="utf-8", errors="replace")
    pattern = r'\["([^"]+)"\]\s*=\s*\{\s*latitude\s*=\s*([-\d.]+),\s*longitude\s*=\s*([-\d.]+)'
    return [(n, float(a), float(b)) for n, a, b in re.findall(pattern, text)]


def terrain_for(theatre: str) -> dcs.terrain.Terrain:
    for cls in dcs.terrain.Terrain.__subclasses__():
        terrain = cls()
        if theatre.lower() in (cls.__name__.lower(), terrain.name.lower()):
            return terrain
    raise SystemExit(f"Unknown theatre {theatre}")


# Web Mercator helpers; "world" pixels are at zoom 0 (0..256).
def lonlat_to_world(lon: np.ndarray, lat: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    wx = (lon + 180.0) / 360.0 * TILE
    s = np.sin(np.radians(lat))
    wy = (0.5 - np.log((1 + s) / (1 - s)) / (4 * math.pi)) * TILE
    return wx, wy


def world_to_lonlat(wx: np.ndarray, wy: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    lon = wx / TILE * 360.0 - 180.0
    lat = np.degrees(np.arctan(np.sinh(math.pi * (1 - 2 * wy / TILE))))
    return lon, lat


def hypso_colour(elev: np.ndarray) -> np.ndarray:
    stops = np.array([h for h, _ in HYPSO], dtype=np.float32)
    cols = np.array([c for _, c in HYPSO], dtype=np.float32)
    out = np.empty(elev.shape + (3,), dtype=np.float32)
    for ch in range(3):
        out[..., ch] = np.interp(elev, stops, cols[:, ch])
    return out


def bilinear(grid: np.ndarray, fr: np.ndarray, fc: np.ndarray) -> np.ndarray:
    r0 = np.clip(np.floor(fr).astype(np.int64), 0, grid.shape[0] - 2)
    c0 = np.clip(np.floor(fc).astype(np.int64), 0, grid.shape[1] - 2)
    tr = np.clip(fr - r0, 0, 1)
    tc = np.clip(fc - c0, 0, 1)
    a = grid[r0, c0] * (1 - tc) + grid[r0, c0 + 1] * tc
    b = grid[r0 + 1, c0] * (1 - tc) + grid[r0 + 1, c0 + 1] * tc
    return a * (1 - tr) + b * tr


class Renderer:
    def __init__(self, export: Export, towns: list[tuple[str, float, float]]) -> None:
        self.e = export
        self.terrain = terrain_for(export.theatre)
        self.to_dcs = self.terrain._ll_to_point_transformer
        self.to_ll = self.terrain._point_to_ll_transformer
        # Features in world pixels, prepared once.
        self.roads = [self._dcs_line_to_world(l) for l in export.roads]
        self.rails = [self._dcs_line_to_world(l) for l in export.rails]
        self.road_boxes = self._boxes(self.roads)
        self.rail_boxes = self._boxes(self.rails)
        self.labels: list[tuple[str, float, float, str]] = []
        for name, lat, lon in towns:
            wx, wy = lonlat_to_world(np.array([lon]), np.array([lat]))
            self.labels.append((name, float(wx[0]), float(wy[0]), "town"))
        for airport in self.terrain.airports.values():
            ll = airport.position.latlng()
            wx, wy = lonlat_to_world(np.array([ll.lng]), np.array([ll.lat]))
            self.labels.append((airport.name, float(wx[0]), float(wy[0]), "airfield"))

    def _dcs_line_to_world(self, line: np.ndarray) -> np.ndarray:
        lat, lon = self.to_ll.transform(line[:, 0], line[:, 1])
        wx, wy = lonlat_to_world(np.asarray(lon), np.asarray(lat))
        return np.stack([wx, wy], axis=1)

    @staticmethod
    def _boxes(lines: list[np.ndarray]) -> np.ndarray:
        if not lines:
            return np.zeros((0, 4))
        return np.array(
            [
                [l[:, 0].min(), l[:, 1].min(), l[:, 0].max(), l[:, 1].max()]
                for l in lines
            ]
        )

    def world_bounds(self) -> tuple[float, float, float, float]:
        e = self.e
        xs = np.array([e.x0, e.x0, e.x0 + e.size, e.x0 + e.size])
        zs = np.array([e.z0, e.z0 + e.size, e.z0, e.z0 + e.size])
        lat, lon = self.to_ll.transform(xs, zs)
        wx, wy = lonlat_to_world(np.asarray(lon), np.asarray(lat))
        return float(wx.min()), float(wy.min()), float(wx.max()), float(wy.max())

    def render(self, z: int, tx: int, ty: int) -> bytes | None:
        e = self.e
        scale = 2**z
        # Sample a 258 px block (1 px border for the slope calculation).
        ii, jj = np.meshgrid(
            np.arange(-1, TILE + 1) + 0.5, np.arange(-1, TILE + 1) + 0.5
        )
        wx = (tx * TILE + ii) / scale
        wy = (ty * TILE + jj) / scale
        lon, lat = world_to_lonlat(wx, wy)
        X, Z = self.to_dcs.transform(lat, lon)
        X, Z = np.asarray(X), np.asarray(Z)
        inside = (X >= e.x0) & (X <= e.x0 + e.size) & (Z >= e.z0) & (Z <= e.z0 + e.size)
        if not inside[1:-1, 1:-1].any():
            return None

        elev = bilinear(
            e.heights, (X - e.x0) / e.height_step, (Z - e.z0) / e.height_step
        )
        metres_per_px = 156543.034 * np.cos(np.radians(lat[1:-1, 1:-1])) / scale
        dzdx = (elev[1:-1, 2:] - elev[1:-1, :-2]) / (2 * metres_per_px)
        dzdy = (elev[2:, 1:-1] - elev[:-2, 1:-1]) / (2 * metres_per_px)
        # Light from the north-west, 45 degrees up; y grows southwards in the tile.
        exaggeration = 2.0
        nx, ny = -dzdx * exaggeration, dzdy * exaggeration
        light = np.array([-1.0, 1.0, 1.4])
        light /= np.linalg.norm(light)
        shade = (nx * light[0] + ny * light[1] + light[2]) / np.sqrt(
            nx * nx + ny * ny + 1
        )
        shade = np.clip(shade, 0, 1)

        core = elev[1:-1, 1:-1]
        # Flat ground (shade = light[2]) keeps its chart colour; slopes go lighter or darker.
        rgb = (
            hypso_colour(core)
            * np.clip(1.0 + 0.9 * (shade - light[2]), 0.45, 1.25)[..., None]
        )

        # Contours.
        interval = 200 if z <= 9 else 100 if z <= 11 else 50
        band = np.floor(core / interval)
        edge = np.zeros_like(band, dtype=bool)
        edge[:, :-1] |= band[:, :-1] != band[:, 1:]
        edge[:-1, :] |= band[:-1, :] != band[1:, :]
        rgb[edge] = rgb[edge] * 0.72 + np.array([150, 110, 70]) * 0.28

        # Water and runways from the surface grid (nearest sample).
        sr = np.clip(
            np.rint((X[1:-1, 1:-1] - e.x0) / e.surface_step).astype(np.int64),
            0,
            e.surface.shape[0] - 1,
        )
        sc = np.clip(
            np.rint((Z[1:-1, 1:-1] - e.z0) / e.surface_step).astype(np.int64),
            0,
            e.surface.shape[1] - 1,
        )
        surf = e.surface[sr, sc]
        rgb[surf == 3] = WATER
        rgb[surf == 2] = SHALLOW
        if z >= 11:
            rgb[surf == 5] = RUNWAY

        alpha = np.where(inside[1:-1, 1:-1], 255, 0).astype(np.uint8)
        img = np.dstack([np.clip(rgb, 0, 255).astype(np.uint8), alpha])
        base = Image.fromarray(img, "RGBA")

        surface = cairo.ImageSurface(cairo.FORMAT_ARGB32, TILE, TILE)
        ctx = cairo.Context(surface)
        ctx.translate(-tx * TILE, -ty * TILE)
        ctx.scale(scale, scale)
        self._draw_lines(ctx, z, tx, ty)
        self._draw_labels(ctx, z, tx, ty)
        overlay = Image.frombuffer(
            "RGBA", (TILE, TILE), bytes(surface.get_data()), "raw", "BGRA", 0, 1
        )
        base.alpha_composite(overlay)
        buf = io.BytesIO()
        base.save(buf, "WEBP", quality=82, method=4)
        return buf.getvalue()

    def _tile_world_box(
        self, z: int, tx: int, ty: int, margin_px: float
    ) -> tuple[float, float, float, float]:
        s = 2**z
        m = margin_px / s
        return (
            tx * TILE / s - m,
            ty * TILE / s - m,
            (tx + 1) * TILE / s + m,
            (ty + 1) * TILE / s + m,
        )

    def _stroke(
        self,
        ctx: cairo.Context,
        lines: list[np.ndarray],
        boxes: np.ndarray,
        box,
        width_px: float,
        rgba,
        dash=None,
    ) -> None:
        if not len(boxes):
            return
        hit = (
            (boxes[:, 2] >= box[0])
            & (boxes[:, 0] <= box[2])
            & (boxes[:, 3] >= box[1])
            & (boxes[:, 1] <= box[3])
        )
        scale = ctx.get_matrix()[0]
        ctx.set_line_width(width_px / scale)
        ctx.set_line_cap(cairo.LINE_CAP_ROUND)
        ctx.set_line_join(cairo.LINE_JOIN_ROUND)
        ctx.set_source_rgba(*rgba)
        ctx.set_dash([d / scale for d in dash] if dash else [])
        for idx in np.nonzero(hit)[0]:
            pts = lines[idx]
            ctx.move_to(pts[0, 0], pts[0, 1])
            for x, y in pts[1:]:
                ctx.line_to(x, y)
        ctx.stroke()

    def _draw_lines(self, ctx: cairo.Context, z: int, tx: int, ty: int) -> None:
        if z < 9:
            return
        box = self._tile_world_box(z, tx, ty, 4)
        width = {9: 0.8, 10: 1.1, 11: 1.6, 12: 2.2}.get(z, 3.0)
        if z >= 11:
            self._stroke(
                ctx,
                self.roads,
                self.road_boxes,
                box,
                width + 1.4,
                (0.35, 0.22, 0.15, 0.7),
            )
        self._stroke(
            ctx, self.roads, self.road_boxes, box, width, (0.93, 0.58, 0.30, 0.95)
        )
        self._stroke(
            ctx,
            self.rails,
            self.rail_boxes,
            box,
            max(1.0, width * 0.7),
            (0.15, 0.15, 0.15, 0.9),
            dash=[6, 3] if z >= 11 else None,
        )

    def _draw_labels(self, ctx: cairo.Context, z: int, tx: int, ty: int) -> None:
        if z < 8:
            return
        box = self._tile_world_box(z, tx, ty, 160)
        scale = ctx.get_matrix()[0]
        ctx.select_font_face(
            "DejaVu Sans", cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_BOLD
        )
        for name, wx, wy, kind in self.labels:
            if not (box[0] <= wx <= box[2] and box[1] <= wy <= box[3]):
                continue
            if kind == "airfield":
                size = 11 if z >= 10 else 10
                ctx.set_source_rgba(0.1, 0.2, 0.55, 1)
                ctx.arc(wx, wy, 4.5 / scale, 0, 2 * math.pi)
                ctx.set_line_width(1.6 / scale)
                ctx.stroke()
                colour = (0.1, 0.2, 0.55, 1)
                dx, dy = 7, 4
            else:
                if z < 9 and not self._big_town(name):
                    continue
                size = 12 if z >= 11 else 11
                ctx.set_source_rgba(0.15, 0.15, 0.15, 1)
                ctx.arc(wx, wy, 2.5 / scale, 0, 2 * math.pi)
                ctx.fill()
                colour = (0.12, 0.12, 0.12, 1)
                dx, dy = 5, -4
            ctx.set_font_size(size / scale)
            ctx.move_to(wx + dx / scale, wy + dy / scale)
            ctx.text_path(name)
            ctx.set_source_rgba(1, 1, 1, 0.85)
            ctx.set_line_width(3 / scale)
            ctx.stroke_preserve()
            ctx.set_source_rgba(*colour)
            ctx.fill()

    @staticmethod
    def _big_town(name: str) -> bool:
        # towns.lua lists the larger towns first; without a size field, keep all at z>=9.
        return True


def write_mbtiles(path: Path, renderer: Renderer, min_zoom: int, max_zoom: int) -> int:
    if path.exists():
        path.unlink()
    db = sqlite3.connect(path)
    db.execute("CREATE TABLE metadata (name TEXT, value TEXT)")
    db.execute(
        "CREATE TABLE tiles (zoom_level INTEGER, tile_column INTEGER, tile_row INTEGER, tile_data BLOB)"
    )
    db.execute(
        "CREATE UNIQUE INDEX tile_index ON tiles (zoom_level, tile_column, tile_row)"
    )
    wx0, wy0, wx1, wy1 = renderer.world_bounds()
    lon0, lat1 = world_to_lonlat(np.array(wx0), np.array(wy0))
    lon1, lat0 = world_to_lonlat(np.array(wx1), np.array(wy1))
    meta = {
        "name": f"DCS Terrain {renderer.e.theatre}",
        "format": "webp",
        "minzoom": str(min_zoom),
        "maxzoom": str(max_zoom),
        "bounds": f"{float(lon0):.5f},{float(lat0):.5f},{float(lon1):.5f},{float(lat1):.5f}",
        "attribution": "Terrain from DCS World",
    }
    db.executemany("INSERT INTO metadata VALUES (?, ?)", meta.items())
    count = 0
    for z in range(min_zoom, max_zoom + 1):
        s = 2**z
        for tx in range(int(wx0 * s / TILE), int(wx1 * s / TILE) + 1):
            for ty in range(int(wy0 * s / TILE), int(wy1 * s / TILE) + 1):
                data = renderer.render(z, tx, ty)
                if data is None:
                    continue
                db.execute(
                    "INSERT INTO tiles VALUES (?, ?, ?, ?)", (z, tx, s - 1 - ty, data)
                )
                count += 1
        db.commit()
        print(f"zoom {z}: {count} tiles so far", flush=True)
    db.close()
    return count


def main() -> None:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("export_dir", type=Path)
    parser.add_argument("towns_lua", type=Path)
    parser.add_argument("out", type=Path)
    parser.add_argument("--min-zoom", type=int, default=7)
    parser.add_argument("--max-zoom", type=int, default=13)
    args = parser.parse_args()
    export = read_export(args.export_dir)
    renderer = Renderer(export, read_towns(args.towns_lua))
    n = write_mbtiles(args.out, renderer, args.min_zoom, args.max_zoom)
    print(f"Wrote {n} tiles to {args.out}")


if __name__ == "__main__":
    main()
