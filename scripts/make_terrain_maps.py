"""발표용 지형 3D 지도(전국 → 대구 → 숨길 예보 지역)를 PNG 로 만든다. 이름과 수치는 넣지 않는다.

땅 높이를 비스듬히 내려다본 덩어리(옆면이 보이는 판)로 그리고, 다음 장에서 들어갈 땅의 경계를 굵은 선으로 긋는다.
- 대구·숨길 예보 지역: Copernicus DEM GLO-30(data/raw/dem/copernicus, 30m)
- 전국: --korea-dem 으로 준 높이 격자(.npz: h, lat0, lat1, lon0, lon1). 없으면 전국 지도는 건너뛴다.
- 경계: admdongkor ver20261001(통계청 SGIS 행정동 경계 가공, CC BY 4.0). 약 35MB 라 저장소에 넣지 않는다(--admdong).
높이는 보기 좋게 과장했다(지도마다 배율이 다르다, 그림 효과).

실행(저장소 맨 위에서):
  .venv/bin/python -X utf8 scripts/make_terrain_maps.py --admdong <admdong.geojson> [--korea-dem <korea.npz>] --out research/1215
"""
import argparse
import collections
import json
import math
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import rasterio
from matplotlib.collections import PolyCollection
from matplotlib.colors import LightSource, LinearSegmentedColormap
from rasterio.enums import Resampling
from rasterio.features import rasterize
from rasterio.merge import merge
from rasterio.transform import from_bounds
from shapely.geometry import shape
from shapely.ops import unary_union

ROOT = Path(__file__).resolve().parents[1]
DEMS = [ROOT / "data/raw/dem/copernicus" / f"Copernicus_DSM_COG_10_N{la}_00_E128_00_DEM.tif" for la in (35, 36)]
DATA_JS = ROOT / "prototype/data/data.js"
INK = "#1f2328"
# 낮은 땅 → 높은 산: 옅은 풀색 → 짙은 숲색 → 바위색
LAND = LinearSegmentedColormap.from_list("land", ["#e3ecd3", "#c4d8a6", "#9fbd82", "#7f9c69", "#9b8f78", "#d8d0c2"])
WALL = np.array([0.55, 0.52, 0.47])


def load_dongs(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))["features"]


def service_area(dongs):
    s = DATA_JS.read_text(encoding="utf-8")
    ids = {z["id"] for z in json.loads(s[s.index("{"):s.rindex("}") + 1])["zones"]}
    g = {}
    for f in dongs:
        k = f["properties"]["adm_cd2"][:8]
        if k in ids:
            g.setdefault(k, []).append(shape(f["geometry"]).buffer(0))
    if len(g) != len(ids):
        raise SystemExit(f"경계를 못 찾은 동: {sorted(ids - set(g))}")
    return {k: unary_union(v) for k, v in g.items()}


def dem_grid(bounds, rows):
    """bounds(경도·위도)를 rows 줄 격자로 읽는다. 위쪽(북)이 0번 줄."""
    lon0, lat0, lon1, lat1 = bounds
    k = math.cos(math.radians((lat0 + lat1) / 2))
    cols = int(rows * (lon1 - lon0) * k / (lat1 - lat0))
    srcs = [rasterio.open(p) for p in DEMS]
    arr, _ = merge(srcs, bounds=bounds, res=((lon1 - lon0) / cols, (lat1 - lat0) / rows), resampling=Resampling.bilinear)
    for s in srcs:
        s.close()
    return arr[0].astype(float), (lon0, lat0, lon1, lat1)


def pad(b, f):
    dx, dy = (b[2] - b[0]) * f, (b[3] - b[1]) * f
    return (b[0] - dx, b[1] - dy, b[2] + dx, b[3] + dy)


def smooth(h, n):  # 3×3 평균을 n 번(DSM 의 건물 높이 잡음을 누그러뜨린다)
    for _ in range(n):
        p = np.pad(h, 1, mode="edge")
        h = sum(p[1 + dr:p.shape[0] - 1 + dr, 1 + dc:p.shape[1] - 1 + dc] for dr in (-1, 0, 1) for dc in (-1, 0, 1)) / 9
    return h


def render(h, bounds, region, lines, focus, out, exag, elev=48, sea=False):
    """h: 높이 격자(북쪽이 0번 줄), region: 덩어리로 잘라 낼 땅, lines: [(선, 색, 굵기)], focus: 굵게 강조할 경계."""
    ny, nx = h.shape
    lon0, lat0, lon1, lat1 = bounds
    tr = from_bounds(lon0, lat0, lon1, lat1, nx, ny)
    mask = rasterize([(region, 1)], out_shape=(ny, nx), transform=tr, fill=0, all_touched=False).astype(bool)
    h = np.where(np.isfinite(h), h, 0.0)
    if sea:
        h = np.maximum(h, 0)
    k = math.cos(math.radians((lat0 + lat1) / 2))
    W = (lon1 - lon0) * k  # 화면 가로(도 단위)
    cell = W / nx
    s, c = math.sin(math.radians(elev)), math.cos(math.radians(elev))
    zs = exag / 111_000  # 높이 1m 당 화면 높이(화면 단위는 위도 1도), exag 배 과장
    base = h[mask].min() if mask.any() else 0.0
    T = (lat1 - lat0) * 0.035  # 덩어리 바닥 두께(화면)

    ls = LightSource(azdeg=315, altdeg=40)
    lo, hi = np.percentile(h[mask], [1, 99.5]) if mask.any() else (0, 1)
    norm = np.clip((h - lo) / max(hi - lo, 1), 0, 1)
    rgb = ls.shade_rgb(LAND(norm)[..., :3], h, vert_exag=exag * 0.4, dx=1, dy=1, blend_mode="soft", fraction=1.2)

    def P(col, row, z):  # 칸 → 화면
        x = lon0 * k + (col + 0.5) * cell
        y = lat1 - (row + 0.5) * (lat1 - lat0) / ny
        return x, y * s + (z - base) * zs

    quads, cols = [], []
    for r in range(ny - 1):  # 북쪽(먼 곳)부터
        for q in range(nx - 1):
            if not (mask[r, q] and mask[r, q + 1] and mask[r + 1, q] and mask[r + 1, q + 1]):
                continue
            quads.append([P(q, r, h[r, q]), P(q + 1, r, h[r, q + 1]), P(q + 1, r + 1, h[r + 1, q + 1]), P(q, r + 1, h[r + 1, q])])
            cols.append(rgb[r, q])
        # 이 줄의 남쪽이 땅 밖이면 옆면(앞으로 보이는 벽)
        for q in range(nx - 1):
            if mask[r, q] and mask[r, q + 1] and not (mask[r + 1, q] and mask[r + 1, q + 1]):
                a, b = P(q, r, h[r, q]), P(q + 1, r, h[r, q + 1])
                quads.append([a, b, (b[0], P(q + 1, r, base)[1] - T), (a[0], P(q, r, base)[1] - T)])
                cols.append(WALL * (0.85 + 0.15 * norm[r, q]))
    fig, ax = plt.subplots(figsize=(9, 8), dpi=220)
    fig.patch.set_alpha(0)
    ax.set_axis_off()
    ax.set_aspect(1)
    pc = PolyCollection(quads, facecolors=cols, edgecolors=cols, linewidths=0.25, antialiased=True, zorder=2)
    ax.add_collection(pc)

    def draw_line(geom, color, lw, z):
        for poly in getattr(geom, "geoms", [geom]):
            for ring in [poly.exterior, *poly.interiors]:
                xs, ys = [], []
                for lon, lat in ring.coords:
                    col = (lon - lon0) / (lon1 - lon0) * nx - 0.5
                    row = (lat1 - lat) / (lat1 - lat0) * ny - 0.5
                    rr, cc = min(ny - 1, max(0, int(round(row)))), min(nx - 1, max(0, int(round(col))))
                    x, y = P(col, row, h[rr, cc])
                    xs.append(x); ys.append(y)
                ax.plot(xs, ys, color=color, lw=lw, solid_joinstyle="round", solid_capstyle="round", zorder=z)

    for geom, color, lw in lines:
        draw_line(geom, color, lw, 3)
    if focus is not None:
        draw_line(focus, "#ffffff", 4.2, 4)
        draw_line(focus, INK, 2.2, 5)
    xs = [p[0] for qd in quads for p in qd]
    ys = [p[1] for qd in quads for p in qd]
    mx, my = (max(xs) - min(xs)) * 0.03, (max(ys) - min(ys)) * 0.03
    ax.set_xlim(min(xs) - mx, max(xs) + mx)
    ax.set_ylim(min(ys) - my, max(ys) + my)
    fig.subplots_adjust(0, 0, 1, 1)
    fig.savefig(out, transparent=True, bbox_inches="tight", pad_inches=0.05)
    plt.close(fig)
    print("저장:", out, f"({len(quads):,}칸)")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--admdong", required=True)
    ap.add_argument("--korea-dem")
    ap.add_argument("--out", default="research/1215")
    a = ap.parse_args()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    dongs = load_dongs(a.admdong)

    area = service_area(dongs)
    zone = unary_union(list(area.values())).buffer(0.00015).buffer(-0.00015)
    dg = [f for f in dongs if f["properties"]["sidonm"] == "대구광역시"]
    gus = collections.defaultdict(list)
    for f in dg:
        gus[f["properties"]["sggnm"]].append(shape(f["geometry"]).buffer(0))
    gus = {k: unary_union(v) for k, v in gus.items()}
    daegu = unary_union(list(gus.values())).buffer(0.0003).buffer(-0.0003)

    if a.korea_dem:
        z = np.load(a.korea_dem)
        sido = collections.defaultdict(list)
        for f in dongs:
            sido[f["properties"]["sidonm"]].append(shape(f["geometry"]).buffer(0))
        sido = {k: unary_union(v).simplify(0.002) for k, v in sido.items()}
        land = unary_union(list(sido.values()))
        b = (float(z["lon0"]), float(z["lat0"]), float(z["lon1"]), float(z["lat1"]))
        region = land if "peninsula" not in z.files else shape(json.loads(str(z["peninsula"])))
        render(z["h"], b, region, [(g, "#ffffff", 0.6) for g in sido.values()], daegu.simplify(0.002),
               out / "1215_terrain_map_korea.png", exag=float(z["exag"]) if "exag" in z.files else 6, sea=True)

    h, b = dem_grid(pad(daegu.bounds, 0.02), 420)
    render(smooth(h, 1), b, daegu, [(g, "#ffffff", 0.9) for g in gus.values()], zone, out / "1215_terrain_map_daegu.png", exag=3.2)

    h, b = dem_grid(pad(zone.bounds, 0.03), 330)
    render(smooth(h, 3), b, zone, [(g, "#ffffff", 1.0) for g in area.values()], None, out / "1215_terrain_map_area.png", exag=2.2)


if __name__ == "__main__":
    main()
