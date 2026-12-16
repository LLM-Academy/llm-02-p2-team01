"""녹지(숲·덤불·풀밭) 면: ESA WorldCover 2021 토지피복 지도(10m)에서 고른다.

출처: ESA WorldCover project 2021 / Contains modified Copernicus Sentinel data (2021)
processed by ESA WorldCover consortium, CC BY 4.0 (https://esa-worldcover.org/)
파일: https://esa-worldcover.s3.eu-central-1.amazonaws.com/v200/2021/map/ESA_WorldCover_10m_2021_v200_<타일>_Map.tif

전에는 도시계획 녹지지역(브이월드 용도지역)을 녹지 색으로 칠했다.
녹지지역은 산·강변을 넓게 덮는 '구역'이라 매립장 맨흙·금호강 둔치·논밭·경기장까지 풀색이 되었다.
위성 사진과 견주면 풀빛이 아닌데 녹지 색인 1ha 넘는 덩어리가 9.8㎢에서 2.4㎢로 준다(research/1216 지도 점검 노트).
논밭(40)은 계절 따라 풀빛이 바뀌어(위성 사진에서 절반만 풀빛) 녹지로 치지 않는다.

    python scripts/land_cover.py --refresh   # 원자료를 다시 받는다(둘레 지도 28km 네모만큼, 약 3MB)
"""
from __future__ import annotations

import sys
from functools import lru_cache
from pathlib import Path

import numpy as np
import shapely.geometry as sg

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import geo_local as G  # noqa: E402

RAW = ROOT / "data" / "raw" / "landcover" / "worldcover_2021_v200.tif"
URL = "https://esa-worldcover.s3.eu-central-1.amazonaws.com/v200/2021/map/ESA_WorldCover_10m_2021_v200_{tile}_Map.tif"
HALF = 14300.0  # 받을 네모 반 변(m). 둘레 지도(28km) 반 변 + 300m
GREEN = (10, 20, 30)  # 나무, 덤불, 풀밭. 논밭(40)·건물(50)·맨땅(60)·눈(70)·물(80)·습지(90·95)·이끼(100)는 뺀다
LABEL = ("녹지: ESA WorldCover 2021(10m) 숲·덤불·풀밭 "
         "(© ESA WorldCover project / Copernicus Sentinel 자료 가공, CC BY 4.0)")


def box_lonlat(half: float = HALF) -> tuple[float, float, float, float]:
    lon, lat = G.to_lonlat(np.array([-half, half, half, -half]), np.array([-half, -half, half, half]))
    return float(lon.min()), float(lat.min()), float(lon.max()), float(lat.max())


def tiles(w: float, s: float, e: float, n: float) -> list[str]:
    """3°×3° 타일 이름(N33E126 처럼, 남서쪽 모서리)."""
    lats = range(int(np.floor(s / 3)) * 3, int(np.floor(n / 3)) * 3 + 1, 3)
    lons = range(int(np.floor(w / 3)) * 3, int(np.floor(e / 3)) * 3 + 1, 3)
    return [f"N{la:02d}E{lo:03d}" for la in lats for lo in lons]


def fetch() -> None:
    """필요한 타일에서 네모만큼만 읽어(클라우드 최적화 GeoTIFF) 한 파일로 저장한다."""
    import rasterio
    from rasterio.merge import merge
    w, s, e, n = box_lonlat()
    srcs = [rasterio.open("/vsicurl/" + URL.format(tile=t)) for t in tiles(w, s, e, n)]
    try:
        arr, tr = merge(srcs, bounds=(w, s, e, n), nodata=0)
        prof = srcs[0].profile
    finally:
        for src in srcs:
            src.close()
    prof.update(height=arr.shape[1], width=arr.shape[2], transform=tr, count=1, compress="deflate", predictor=1,
                tiled=True, blockxsize=512, blockysize=512, nodata=0)
    prof.pop("photometric", None)
    RAW.parent.mkdir(parents=True, exist_ok=True)
    with rasterio.open(RAW, "w", **prof) as dst:
        dst.write(arr)
        dst.update_tags(source="ESA WorldCover 10m 2021 v200, CC BY 4.0, https://esa-worldcover.org/",
                        tiles=",".join(tiles(w, s, e, n)))


@lru_cache(maxsize=1)
def load() -> tuple[np.ndarray, tuple]:
    """(토지피복 갈래 격자, 변환 a·b·c·d·e·f). 원자료가 없으면 받는다."""
    import rasterio
    if not RAW.exists():
        fetch()
    with rasterio.open(RAW) as src:
        return src.read(1), tuple(src.transform)[:6]


@lru_cache(maxsize=1)
def green_mask() -> np.ndarray:
    """녹지 격자(참·거짓). 10m 점 한두 개짜리 얼룩은 둘레 3×3 다수결로 지운다(바뀌는 점 약 1%)."""
    from scipy import ndimage
    A, _ = load()
    return ndimage.median_filter(np.isin(A, GREEN).astype(np.uint8), size=3).astype(bool)


def classes_at(x, y) -> np.ndarray:
    """지도 좌표(m) 점들의 토지피복 갈래(ESA WorldCover 값). 받은 네모 밖은 0."""
    A, (a, _, c, _, e, f) = load()
    lon, lat = G.to_lonlat(np.asarray(x, float), np.asarray(y, float))
    col = np.floor((np.asarray(lon) - c) / a).astype(int)
    row = np.floor((np.asarray(lat) - f) / e).astype(int)
    ok = (row >= 0) & (row < A.shape[0]) & (col >= 0) & (col < A.shape[1])
    return np.where(ok, A[np.clip(row, 0, A.shape[0] - 1), np.clip(col, 0, A.shape[1] - 1)], 0)


def green_at(x, y) -> np.ndarray:
    """지도 좌표(m) 점들이 녹지(green_mask)인지. 받은 네모 밖은 거짓."""
    A, (a, _, c, _, e, f) = load()
    M = green_mask()
    lon, lat = G.to_lonlat(np.asarray(x, float), np.asarray(y, float))
    col = np.floor((np.asarray(lon) - c) / a).astype(int)
    row = np.floor((np.asarray(lat) - f) / e).astype(int)
    ok = (row >= 0) & (row < A.shape[0]) & (col >= 0) & (col < A.shape[1])
    return ok & M[np.clip(row, 0, A.shape[0] - 1), np.clip(col, 0, A.shape[1] - 1)]


def green_polys(domain) -> list:
    """domain(지도 좌표 면이나 상자 x0, y0, x1, y1) 안 녹지 면(지도 좌표 shapely 면 목록, 잘리기 전 10m 점 모양)."""
    import rasterio.features
    from affine import Affine
    A, (a, b, c, d, e, f) = load()
    box = domain if hasattr(domain, "bounds") else sg.box(*domain)
    x0, y0, x1, y1 = box.bounds
    lon, lat = G.to_lonlat(np.array([x0, x1, x1, x0]), np.array([y0, y0, y1, y1]))
    c0 = max(0, int(np.floor((lon.min() - c) / a)) - 2); c1 = min(A.shape[1], int(np.ceil((lon.max() - c) / a)) + 2)
    r0 = max(0, int(np.floor((lat.max() - f) / e)) - 2); r1 = min(A.shape[0], int(np.ceil((lat.min() - f) / e)) + 2)
    m = green_mask()[r0:r1, c0:c1].astype(np.uint8)
    tr = Affine(a, b, c + c0 * a, d, e, f + r0 * e)
    out = []
    for geom, _ in rasterio.features.shapes(m, mask=m.astype(bool), transform=tr):
        g = G.geom_to_local(sg.shape(geom)).buffer(0).intersection(box)
        if not g.is_empty:
            out.extend(getattr(g, "geoms", None) or [g])
    return [g for g in out if g.geom_type == "Polygon"]


if __name__ == "__main__":
    if "--refresh" in sys.argv or not RAW.exists():
        load.cache_clear(); green_mask.cache_clear()
        fetch()
    A, _ = load()
    v, k = np.unique(A, return_counts=True)
    print(f"{RAW.relative_to(ROOT)}: {A.shape[1]}×{A.shape[0]}점, {RAW.stat().st_size / 1e6:.1f}MB, 타일 {','.join(tiles(*box_lonlat()))}")
    print("  갈래 비율:", {int(a): round(float(b / k.sum()), 3) for a, b in zip(v, k)})
