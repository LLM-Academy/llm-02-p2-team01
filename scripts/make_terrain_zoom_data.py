"""발표용 '전국(남한) → 대구 → 숨길 예보 지역' 지형 확대 자료를 만든다(research/1215/terrain_zoom/data).

세 단계마다 땅 높이 격자(.bin, Int16 m, 땅 밖은 -32768)와 경계선(JSON)을 같은 좌표(EPSG:5179, km, 대구 가운데가 0)로 만든다.
그림은 research/1215/terrain_zoom/index.html 이 Three.js 로 그린다.

받은 자료(저장소에 넣지 않는다, 인자로 준다)
- --tiles: AWS Terrain Tiles(terrarium PNG, 확대 8단계) 폴더. 남한 높이.
- --admdong: admdongkor ver20261001 행정동 경계(통계청 SGIS 가공, CC BY 4.0). 시·도, 구·군, 동 선.
저장소 자료
- data/raw/dem/copernicus: Copernicus DEM GLO-30. 대구와 숨길 예보 지역 높이.

실행(저장소 맨 위에서, 받은 자료는 신뢰하지 않으므로 -I):
  .venv/bin/python -I -X utf8 scripts/make_terrain_zoom_data.py --tiles <폴더> --admdong <geojson>
"""
import argparse
import collections
import json
import math
from pathlib import Path

import numpy as np
import rasterio
from PIL import Image
from pyproj import Transformer
from rasterio.features import rasterize
from rasterio.merge import merge
from rasterio.transform import from_origin
from shapely.geometry import Polygon, shape
from shapely import transform as shp_transform
from shapely.ops import linemerge, unary_union

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "research/1215/terrain_zoom/data"
DEMS = [ROOT / "data/raw/dem/copernicus" / f"Copernicus_DSM_COG_10_N{la}_00_E128_00_DEM.tif" for la in (35, 36)]
DATA_JS = ROOT / "prototype/data/data.js"
FWD = Transformer.from_crs("EPSG:4326", "EPSG:5179", always_xy=True)
INV = Transformer.from_crs("EPSG:5179", "EPSG:4326", always_xy=True)
NODATA = -32768


def proj(g):
    return shp_transform(g, lambda xy: np.column_stack(FWD.transform(xy[:, 0], xy[:, 1])))


# ---------- 높이 읽기 ----------
def terrarium(folder, z=8):
    """타일 폴더를 이어 붙여 (높이 배열, 타일 x0, y0) 로 돌려준다."""
    tiles = {}
    for f in Path(folder).glob(f"{z}_*_*.png"):
        _, x, y = f.stem.split("_")
        tiles[(int(x), int(y))] = f
    xs = sorted({k[0] for k in tiles}); ys = sorted({k[1] for k in tiles})
    H = np.zeros((len(ys) * 256, len(xs) * 256), dtype=np.float32)
    for (x, y), f in tiles.items():
        a = np.asarray(Image.open(f).convert("RGB"), dtype=np.float32)
        H[(y - ys[0]) * 256:(y - ys[0] + 1) * 256, (x - xs[0]) * 256:(x - xs[0] + 1) * 256] = a[..., 0] * 256 + a[..., 1] + a[..., 2] / 256 - 32768
    n = 2 ** z

    def sample(lon, lat):
        px = (lon + 180) / 360 * n * 256 - xs[0] * 256 - 0.5
        r = np.radians(lat)
        py = (1 - np.log(np.tan(r) + 1 / np.cos(r)) / math.pi) / 2 * n * 256 - ys[0] * 256 - 0.5
        return bilinear(H, py, px)
    return sample


def copernicus(bounds):
    srcs = [rasterio.open(p) for p in DEMS]
    arr, tr = merge(srcs, bounds=bounds)
    for s in srcs:
        s.close()
    A = arr[0].astype(np.float32)

    def sample(lon, lat):
        return bilinear(A, (lat - tr.f) / tr.e - 0.5, (lon - tr.c) / tr.a - 0.5)
    return sample


def bilinear(A, r, c):
    r = np.clip(r, 0, A.shape[0] - 1.001); c = np.clip(c, 0, A.shape[1] - 1.001)
    r0 = np.floor(r).astype(int); c0 = np.floor(c).astype(int); fr = r - r0; fc = c - c0
    return (A[r0, c0] * (1 - fr) * (1 - fc) + A[r0, c0 + 1] * (1 - fr) * fc
            + A[r0 + 1, c0] * fr * (1 - fc) + A[r0 + 1, c0 + 1] * fr * fc)


def smooth(h, n):
    for _ in range(n):
        p = np.pad(h, 1, mode="edge")
        h = sum(p[1 + dr:p.shape[0] - 1 + dr, 1 + dc:p.shape[1] - 1 + dc] for dr in (-1, 0, 1) for dc in (-1, 0, 1)) / 9
    return h


# ---------- 한 단계 만들기 ----------
def level(name, region_ll, sampler, cell_m, origin, lines, smooth_n=0, pad=0.04):
    region = proj(region_ll)
    x0, y0, x1, y1 = region.bounds
    dx, dy = (x1 - x0) * pad, (y1 - y0) * pad
    x0, y0, x1, y1 = x0 - dx, y0 - dy, x1 + dx, y1 + dy
    nx, ny = int((x1 - x0) / cell_m) + 1, int((y1 - y0) / cell_m) + 1
    gx = x0 + np.arange(nx) * cell_m
    gy = y1 - np.arange(ny) * cell_m  # 0번 줄이 북쪽
    X, Y = np.meshgrid(gx, gy)
    lon, lat = INV.transform(X, Y)
    h = sampler(lon, lat)
    if smooth_n:
        h = smooth(h, smooth_n)
    tr = from_origin(x0 - cell_m / 2, y1 + cell_m / 2, cell_m, cell_m)
    mask = rasterize([(region, 1)], out_shape=(ny, nx), transform=tr, fill=0).astype(bool)
    h = np.where(mask, np.clip(np.round(h), -500, 9000), NODATA).astype("<i2")
    (OUT / f"{name}.bin").write_bytes(h.tobytes())

    def km(g, tol):
        g = proj(g)
        if g.geom_type in ("MultiLineString", "GeometryCollection"):
            g = linemerge([p for p in getattr(g, "geoms", [g]) if p.geom_type in ("LineString", "MultiLineString")])
        g = g.simplify(tol)
        out = []
        for part in getattr(g, "geoms", [g]):
            if part.is_empty:
                continue
            rings = [part.exterior, *part.interiors] if part.geom_type == "Polygon" else [part]
            for ring in rings:
                cs = np.asarray(ring.coords)[:, :2]
                if len(cs) > 1:
                    out.append(np.round((cs - origin) / 1000, 3).tolist())
        return out
    meta = {
        "nx": nx, "ny": ny, "cell": cell_m / 1000,
        "x0": round((gx[0] - origin[0]) / 1000, 4), "y0": round((gy[0] - origin[1]) / 1000, 4),
        "file": f"{name}.bin", "hmax": int(h[mask].max()), "hmin": int(h[mask].min()),
        "lines": {k: km(g, cell_m * 0.5) for k, g in {**lines, "outline": region_ll}.items()},
    }
    print(f"{name}: {nx}x{ny}, {cell_m}m 칸, 땅 {mask.sum():,}칸, 높이 {meta['hmin']}~{meta['hmax']}m")
    return meta


def inner(polys, eps):
    """서로 맞닿은 경계선을 한 줄씩만(앞 구역의 둘레 중 뒤 구역에 닿은 부분). 바깥 둘레는 따로 긋는다."""
    out = []
    for i, a in enumerate(polys):
        for b in polys[i + 1:]:
            bb = b.buffer(eps)
            if a.intersects(bb):
                g = a.boundary.intersection(bb)
                out += [p for p in getattr(g, "geoms", [g]) if p.geom_type == "LineString"]
                out += [q for p in getattr(g, "geoms", [g]) if p.geom_type == "MultiLineString" for q in p.geoms]
    return linemerge(out)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--tiles", required=True)
    ap.add_argument("--admdong", required=True)
    a = ap.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)

    feats = json.loads(Path(a.admdong).read_text(encoding="utf-8"))["features"]
    sido, gu = collections.defaultdict(list), collections.defaultdict(list)
    for f in feats:
        p = f["properties"]; g = shape(f["geometry"]).buffer(0)
        sido[p["sidonm"]].append(g)
        if p["sidonm"] == "대구광역시":
            gu[p["sggnm"]].append(g)
    sido = {k: unary_union(v).buffer(0.0005).buffer(-0.0005) for k, v in sido.items()}
    gu = {k: unary_union(v).buffer(0.0003).buffer(-0.0003) for k, v in gu.items()}
    daegu = unary_union(list(gu.values())).buffer(0.0003).buffer(-0.0003)

    s = DATA_JS.read_text(encoding="utf-8")
    ids = {z["id"] for z in json.loads(s[s.index("{"):s.rindex("}") + 1])["zones"]}
    dong = collections.defaultdict(list)
    for f in feats:
        k = f["properties"]["adm_cd2"][:8]
        if k in ids:
            dong[k].append(shape(f["geometry"]).buffer(0))
    if len(dong) != len(ids):
        raise SystemExit(f"경계를 못 찾은 동: {sorted(ids - set(dong))}")
    dong = [unary_union(v) for v in dong.values()]
    zone = unary_union(dong).buffer(0.00015).buffer(-0.00015)

    # 남한만(북한은 넣지 않는다). 1.5km 칸에 한두 칸뿐인 작은 섬(20km² 미만)은 가시처럼 보여 뺀다
    south = unary_union(list(sido.values())).simplify(0.002)
    south = unary_union([Polygon(g.exterior, [r for r in g.interiors if proj(Polygon(r)).area >= 20e6])
                         for g in getattr(south, "geoms", [south]) if proj(g).area >= 20e6])

    c = proj(daegu.centroid)
    origin = np.array([round(c.x, -2), round(c.y, -2)])
    meta = {"crs": "EPSG:5179", "origin_m": origin.tolist(), "levels": {}}
    meta["levels"]["korea"] = level("korea", south, terrarium(a.tiles), 1500, origin, {
        "thin": inner(list(sido.values()), 0.002),
        "focus": daegu.simplify(0.002),
    })
    meta["levels"]["daegu"] = level("daegu", daegu, copernicus((127.9999, 35.0001, 128.9999, 36.9999)), 90, origin, {
        "thin": inner(list(gu.values()), 0.0005), "focus": zone,
    }, smooth_n=1)
    meta["levels"]["area"] = level("area", zone, copernicus((127.9999, 35.0001, 128.9999, 36.9999)), 30, origin, {
        "thin": inner(dong, 0.0002),
    }, smooth_n=2)
    meta["source"] = {
        "korea_height": "AWS Terrain Tiles(terrarium, 확대 8단계)",
        "height": "Copernicus DEM GLO-30",
        "boundary": "admdongkor ver20261001(통계청 SGIS 행정동 경계 가공, CC BY 4.0)",
    }
    (OUT / "meta.json").write_text(json.dumps(meta, ensure_ascii=False), encoding="utf-8")
    print("저장:", OUT)


if __name__ == "__main__":
    main()
