"""3D 지도 둘레에 깔 대구 평면 지도 그림 — 3D 계산 범위(8km 네모) 밖이 비어 보이지 않게 한다.

실행: .venv/bin/python scripts/export_context.py
결과: prototype/data/context.webp  한 변 CONTEXT_L(28km) 정사각형, 위가 북쪽, 가운데가 3D 범위 중심(geo_local.CENTER)
      data/raw/context/*.json  브이월드 원자료(처음 한 번 받고 다시 쓴다, 저장소에 올리지 않는다)
필요: .env 의 VWORLD_KEY, data/raw/dem/copernicus 의 지형(산 음영과 산 색)

그리는 것과 색은 3D 화면 바닥(prototype/index.html 의 BASE_COL, ROAD_COL)과 같게 맞춘다.
- 땅, 녹지(녹지지역·공원·해발 HILL_M 이상), 물(하천), 큰길(고속·국도·시속 50km 이상 길), 산 음영(지형)
- 동 경계, 이름, 건물은 넣지 않는다(3D 범위 밖은 배경일 뿐이다). 가장자리 FADE_M 은 점점 투명하게 해 하늘에 녹아들게 한다.

데이터 라벨: 공개 데이터(브이월드 표준노드링크·하천·용도지역·도시계획시설, Copernicus DEM GLO-30), 낙동강 물 면은 OpenStreetMap(© OpenStreetMap contributors, ODbL).
낙동강은 river_water.py 가 브이월드 하천 면 대신 OpenStreetMap 물 면으로 바꾼다(3D 범위 안 물 면과 같은 자료).
키 값은 출력하지 않는다.
"""
import json
import os
import sys
from pathlib import Path

import numpy as np
import shapely.geometry as sg
from dotenv import load_dotenv
from PIL import Image, ImageDraw, ImageFilter

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import geo_local as G  # noqa: E402
import river_water  # noqa: E402
from export_layers import GREEN_KINDS, PARK_DONE, road_class  # noqa: E402
from fetch_layers import fetch  # noqa: E402

RAW = ROOT / "data" / "raw" / "context"
DEM = ROOT / "data" / "raw" / "dem" / "copernicus" / "Copernicus_DSM_COG_10_N35_00_E128_00_DEM.tif"
OUT = ROOT / "prototype" / "data" / "context.webp"

CONTEXT_L = 28000.0  # 그림 한 변(m). 3D 범위(8km)의 3.5배
PX = 4096            # 그림 한 변(점)
SS = 2               # 매끄럽게 그리려고 SS배 크게 그린 뒤 줄인다
FADE_M = 3000.0      # 가장자리에서 이만큼(m) 안쪽까지 점점 투명하게
HILL_M = 75.0        # 해발 이 높이(m) 이상은 산으로 보고 녹지 색(index.html 의 HILL_M 과 같은 값)

# index.html 과 같은 색. 땅은 3D 범위의 '예보하는 곳 밖'(옅은 막을 덮은 땅)과 같게 맞춘다.
LAND, GREEN, WATER, ROAD = (248, 247, 244), (183, 220, 162), (166, 211, 239), (153, 160, 170)
ROAD_W = [26, 18, 8]  # 도로 등급별 굵기(m). index.html 의 ROAD_STYLE 과 같다. 동네 길(등급 3)은 넣지 않는다

LAYERS = {  # 파일: (브이월드 레이어, 남길 조건)
    "roads.json": ("LT_L_MOCTLINK", lambda p: road_class(p) <= 2),
    "rivers.json": ("LT_C_WKMSTRM", None),
    "green_zone.json": ("LT_C_UQ111", lambda p: "녹지" in (p.get("uname") or "")),
    "parks.json": ("LT_C_UPISUQ153", lambda p: p.get("exc_nam") in PARK_DONE and p.get("lcl_nam") in GREEN_KINDS),
}


def bbox_lonlat() -> str:
    h = CONTEXT_L / 2 + 300
    lon, lat = G.to_lonlat(np.array([-h, h, h, -h]), np.array([-h, -h, h, h]))
    return f"BOX({lon.min()},{lat.min()},{lon.max()},{lat.max()})"


def load(fname: str) -> list[dict]:
    """원자료를 읽는다. 없으면 브이월드에서 받아 저장한다."""
    path = RAW / fname
    if not path.exists():
        load_dotenv(ROOT / ".env")
        key = os.getenv("VWORLD_KEY")
        if not key:
            raise SystemExit(".env 에 VWORLD_KEY 가 없습니다.")
        layer, keep = LAYERS[fname]
        feats = [f for f in fetch(layer, key, bbox_lonlat()) if not keep or keep(f["properties"])]
        RAW.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"type": "FeatureCollection", "features": feats}, ensure_ascii=False))
        print(f"  {layer}: {len(feats):,}개 받음 → {path.relative_to(ROOT)}")
    return json.loads(path.read_text())["features"]


def to_px(x, y, n: int):
    """로컬 좌표(m) → 그림 좌표(점, 위가 북쪽). n: 그림 한 변(점)."""
    k = n / CONTEXT_L
    return (np.asarray(x) + CONTEXT_L / 2) * k, (CONTEXT_L / 2 - np.asarray(y)) * k


def fade(n: int) -> np.ndarray:
    """가장자리 투명도(0~1): 가장자리 0, FADE_M 안쪽부터 1. 부드럽게 바뀌게 smoothstep."""
    i = np.arange(n)
    d = np.minimum(i + 0.5, n - i - 0.5) * CONTEXT_L / n  # 가장자리까지 거리(m)
    t = np.clip(d / FADE_M, 0, 1)
    t = t * t * (3 - 2 * t)
    return np.minimum.outer(t, t)


def heights(n: int) -> np.ndarray:
    """n×n 격자(그림과 같은 자리, 위가 북쪽)의 해발 높이(m). 타일 밖은 가장 가까운 값을 쓴다."""
    import rasterio
    c = (np.arange(n) + 0.5) / n * CONTEXT_L - CONTEXT_L / 2
    X, Y = np.meshgrid(c, -c)
    lon, lat = G.to_lonlat(X, Y)
    with rasterio.open(DEM) as src:
        z = src.read(1).astype(float)
        inv = ~src.transform  # 위경도 → (열, 행)
    col, r = inv * (lon.ravel(), lat.ravel())
    r = np.clip(np.floor(r).astype(int), 0, z.shape[0] - 1)
    col = np.clip(np.floor(col).astype(int), 0, z.shape[1] - 1)
    return z[r, col].reshape(n, n)


def hillshade(z: np.ndarray, cell: float) -> np.ndarray:
    """산 음영(평지 0, 빛을 받는 비탈 +, 반대쪽 비탈 -). 북서쪽 위에서 비추는 빛. z 는 위가 북쪽인 격자."""
    dz_drow, dz_dcol = np.gradient(z, cell)
    nx, ny, nz = -dz_dcol, dz_drow, np.ones_like(z)  # 동쪽 기울기, 북쪽 기울기(행은 남쪽으로 늘어 부호를 바꾼다)
    light = np.array([-0.5, 0.5, 0.707]); light /= np.linalg.norm(light)
    lit = (nx * light[0] + ny * light[1] + nz * light[2]) / np.sqrt(nx * nx + ny * ny + nz * nz)
    return lit - light[2]


def polys(feats: list[dict]):
    for ft in feats:
        g = G.geom_to_local(sg.shape(ft["geometry"])).buffer(0)
        yield from (getattr(g, "geoms", None) or [g])


def draw_poly(dr: ImageDraw.ImageDraw, g, n: int, fill, hole) -> None:
    if g.is_empty or g.geom_type != "Polygon":
        return
    dr.polygon([tuple(p) for p in np.c_[to_px(*np.asarray(g.exterior.coords).T[:2], n)]], fill=fill)
    for h in g.interiors:
        dr.polygon([tuple(p) for p in np.c_[to_px(*np.asarray(h.coords).T[:2], n)]], fill=hole)


def render() -> Image.Image:
    n = PX * SS
    img = Image.new("RGB", (n, n), LAND)
    dr = ImageDraw.Draw(img)
    zc = heights(1024)
    # 산(해발 HILL_M 이상)은 녹지 색. 3D 범위 안과 같은 기준이다.
    hill = Image.fromarray(((zc >= HILL_M) * 255).astype(np.uint8)).resize((n, n), Image.BILINEAR).point(lambda v: 255 if v >= 128 else 0)
    img.paste(GREEN, (0, 0, n, n), hill)
    for fname in ("green_zone.json", "parks.json"):
        for g in polys(load(fname)):
            draw_poly(dr, g, n, GREEN, GREEN)  # 녹지 안 구멍은 그대로 녹지로 둔다(산 색과 겹쳐 얼룩지지 않게)
    load("rivers.json")  # 없으면 받는다
    for g in polys(river_water.features(RAW / "rivers.json")):
        draw_poly(dr, g, n, WATER, LAND)
    roads = load("roads.json")
    k = n / CONTEXT_L
    for cls in (2, 1, 0):  # 작은 길부터 그려 큰길이 위에 오게
        w = max(1, round(ROAD_W[cls] * k))
        for ft in roads:
            if road_class(ft["properties"]) != cls:
                continue
            geom = sg.shape(ft["geometry"])
            for line in (getattr(geom, "geoms", None) or [geom]):
                lon, lat = np.asarray(line.coords).T[:2]
                px = np.c_[to_px(*G.to_local(lon, lat), n)]
                dr.line([tuple(p) for p in px], fill=ROAD, width=w, joint="curve")
    img = img.resize((PX, PX), Image.LANCZOS)
    hs = hillshade(zc, CONTEXT_L / 1024)
    hs_img = Image.fromarray(((hs + 1) * 127.5).clip(0, 255).astype(np.uint8)).resize((PX, PX), Image.BILINEAR)
    hs = np.asarray(hs_img.filter(ImageFilter.GaussianBlur(1)), float) / 127.5 - 1
    rgb = np.asarray(img, float) * (1 + 0.22 * hs)[..., None]  # 산 음영을 색에 곱한다(평지는 그대로)
    alpha = fade(PX) * 255
    return Image.fromarray(np.dstack([rgb.clip(0, 255), alpha]).astype(np.uint8), "RGBA")


def main() -> None:
    img = render()
    img.save(OUT, "WEBP", quality=82, method=6)
    print(f"→ {OUT.relative_to(ROOT)} ({OUT.stat().st_size / 1e6:.1f}MB, {PX}×{PX}점, 한 변 {CONTEXT_L / 1000:.0f}km)")


if __name__ == "__main__":
    main()
