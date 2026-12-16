"""지도 둘레(계산 범위 밖) 화면 자료 — 둘레 건물과 둘레 땅 높이(산).

실행: .venv/bin/python -I scripts/export_outer.py     (원자료는 scripts/fetch_outer_buildings.py 로 먼저 받는다)
결과: prototype/data/outer.bin, prototype/data/outer_parks.json

둘레는 보여 주기만 한다. 냄새 계산(확산 모델)·예보 동·건물 색(냄새 단계)에는 쓰지 않는다.
- 건물: 계산 범위 밖, 28km 네모(둘레 바닥 그림과 같은 넓이) 안 전부.
  (처음에는 이름표가 보이는 동 66곳만 넣었다. 그 밖의 동에서 건물이 뚝 끊겨 보여 네모 전체로 넓혔다.)
  계산 범위 네모에 걸친 건물은 네모 밖 부분만 넣는다. 안쪽 건물 자료(buildings.bin)는 네모 안 부분만 갖고 있어(export_buildings.footprints 가 네모로 자른다),
  둘을 합치면 빈틈도 겹침도 없다. (전에는 무게중심이 네모에서 EDGE_PAD_M 안이면 통째로 뺐다. 그러면 네모 밖에만 있는 건물까지 빠져
  범위 끝을 따라 건물이 없는 100m 띠가 생겼다.)
  지하 구조물은 bldg_filter.is_underground 로 뺀다(역 위치 조건은 둘레에 역 자료가 없어 쓰지 않는다).
  높이: 원자료 높이 칸(2~300m)이 있으면 그 값, 없으면 지상 층수 × 3.3m, 층수도 없으면 2층(가정, odor_model_v1 과 같다).
- 땅 높이: Copernicus DEM GLO-30(N35·N36 두 장)에서 두 가지 격자를 뽑는다.
  near: 28km 네모, NEAR_STEP 간격 — 둘레 지형. 둘레 건물이 이 땅 위에 서고, 둘레 바닥 그림(context.webp)을 이 모양대로 입힌다.
  far:  FAR_L 네모, FAR_STEP 간격 — 그 바깥 산(팔공산·비슬산 쪽)을 지평선까지 세운다.
  높이는 계산 범위 안 지형(data.js 의 terrain, odor_model_v1.terrain)과 같은 기준·같은 손질로 맞춘다. 그래야 안팎 땅이 한 겹으로 이어진다.
    · 기준: 안쪽 지형은 '손질한 높이의 가장 낮은 곳 = 0'인 상대 높이다. 둘레도 같은 값(DATUM)을 뺀다. 해발 높이를 그대로 쓰면 둘레 땅이 안쪽보다 그만큼 높이 뜬다.
    · 손질: 지표면 높이(DSM)라 건물·나무 돌기가 섞여 있다. near 는 안쪽과 같이 FINE_STEP 격자에서 열기(OPEN_CELLS 칸) → 부드럽게(SMOOTH_CELLS 칸) 한 뒤 뽑는다.
      건물은 따로 얹으므로 돌기를 그대로 두면 건물 높이가 두 번 들어간다. far 는 멀리서 산 모양만 보여 주므로 기준만 맞춘다.

파일 형식(리틀 엔디언)
  b"OUTR", uint32 판 번호(VERSION)
  격자 두 개(near, far) 차례로: uint16 한 변 점 수 n, float32 간격(m), float32 반 너비(m), int16 × n·n 높이(0.1m, 안쪽 지형과 같은 상대 높이, 북쪽 줄부터, 줄 안에서는 서쪽부터)
  uint32 건물 수, 건물마다 uint16 높이(0.1m), uint16 꼭짓점 수 k, int16 × 2k (x, y) 지도 좌표 × UNIT (x = 동, y = 북, 가운데 = geo_local.CENTER)

outer_parks.json  [[이름, x, y], ...] 계산 범위 밖 산업단지(브이월드 LT_C_DAMDAN, fetch_outer_buildings.py 가 함께 받는다)의 기호 자리.
  배출원이든 아니든, 서비스 지역 밖이어도 지도에 산단 기호를 놓는다. 계산 범위 안 산단은 data.js 의 parks 가 맡는다.
  자리는 단지마다 가장 큰 조각 안의 한 점이다.

데이터 라벨: 산단 경계는 공개 데이터(브이월드 산업단지 경계), 건물 모양은 공개 데이터(국토교통부 GIS건물통합정보, 브이월드), 땅 높이는 Copernicus DEM GLO-30(© DLR e.V. 2010-2014 and © Airbus Defence and Space GmbH 2014-2018 provided under COPERNICUS by the European Union and ESA).
"""
import hashlib
import json
import struct
import sys
from pathlib import Path

import numpy as np
import shapely.geometry as sg
from shapely.geometry.polygon import orient
from shapely.ops import unary_union
from shapely.prepared import prep

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import geo_local as G  # noqa: E402
import river_water  # noqa: E402
from bldg_filter import is_underground  # noqa: E402
from fetch_outer_buildings import HALF, OUT as CELLS  # noqa: E402

OUT = ROOT / "prototype" / "data" / "outer.bin"
PARKS_OUT = ROOT / "prototype" / "data" / "outer_parks.json"
DAMDAN = G.PART_RAW / "outer" / "damdan.json"
# 산단 이름(odor_model_v1 의 이름과 같게). 없는 것은 앞의 '대구'를 떼고 '산단'을 붙인다(농공단지·첨단산업단지 이름은 그대로)
PARK_NAME = {"대구염색": "염색산단", "서대구": "서대구산단", "대구3": "제3산단", "대구출판": "출판산단"}
DEMS = [ROOT / "data" / "raw" / "dem" / "copernicus" / f"Copernicus_DSM_COG_10_N{lat}_00_E128_00_DEM.tif" for lat in (35, 36)]
UNIT = 2          # 1m 를 2칸으로(0.5m). 가운데에서 ±16,383m 까지 int16 에 들어간다(28km 네모는 ±14,000m)
SIMPLIFY = 1.0    # m. 둘레는 멀리서 보므로 안쪽(0.6m)보다 조금 더 편다
MIN_AREA = 8.0    # m², 안쪽 건물과 같은 값
RIVERS = ROOT / "data" / "raw" / "boundary" / "rivers_bbox.json"  # 하천 면(브이월드 LT_C_WKMSTRM, 낙동강은 OpenStreetMap 물 면). 지도에 그리는 강과 같은 자료
WATER_IN_M = 20.0  # 강 면 안쪽으로 이만큼 넘게 들어간 건물은 뺀다. 물가는 강 면이 거칠어 실제 땅 위 건물이 걸리므로 남긴다
FLOOR_M = 3.3     # 한 층 높이(가정)
NO_FLOOR = 2      # 층수가 없을 때 층수(가정)
NEAR_STEP = 100.0
VERSION = 3       # 3: 산단 안 건물 표시(꼭짓점 수의 맨 윗자리). 2: 높이를 0.1m 단위·안쪽 지형과 같은 상대 높이로(1 은 해발 m)
PARK_BIT = 0x8000  # 건물의 꼭짓점 수(uint16)에 더하는 표시: 산업단지 공식 경계(damdan.json) 안 건물. 지도가 안쪽 산단 건물과 같은 색으로 칠한다
H_UNIT = 10       # 높이 1m 를 10칸으로(0.1m)
DEM_GRID = ROOT / "data" / "processed" / "dem_grid.npz"  # 안쪽 지형의 원자료 격자(dem_to_grid.py). 기준 높이(DATUM)와 격자 간격을 여기서 읽는다
OPEN_CELLS, SMOOTH_CELLS = 5, 1.5  # odor_model_v1.terrain 의 돌기 깎기와 같은 값(열기 창 칸 수, 부드럽게 하는 폭 칸 수)
FAR_L, FAR_STEP = 80000.0, 400.0  # 바깥 산 격자 한 변(m)과 간격. DEM 두 장(위도 35~37°, 경도 128~129°)이 덮는 넓이 안이다


def height_of(p: dict) -> float:
    try:
        h = float(p.get("height") or 0)
    except ValueError:
        h = 0.0
    if 2.0 <= h <= 300.0:
        return h
    try:
        fl = int(float(p.get("grnd_flr") or 0))
    except ValueError:
        fl = 0
    return (fl if fl > 0 else NO_FLOOR) * FLOOR_M


def deep_water(rivers: Path = RIVERS, inset: float = WATER_IN_M):
    """강 한가운데(물가에서 inset m 넘게 안쪽) 면. 자료가 없으면 None(아무것도 빼지 않는다).

    건물 자료에는 강 한가운데에 놓인 작은 건물이 있다(받칠 다리·보가 지도에 없어 물 위에 뜬 상자로 보인다).
    """
    if not rivers.exists():
        return None
    ws = [G.geom_to_local(sg.shape(f["geometry"])).buffer(0) for f in river_water.features(rivers)]
    return prep(unary_union(ws).buffer(-inset))


def park_areas():
    """산업단지 공식 경계(브이월드 LT_C_DAMDAN, damdan.json) 면 목록. 자료가 없으면 빈 목록."""
    if not DAMDAN.exists():
        return []
    gs = [G.geom_to_local(sg.shape(f["geometry"])).buffer(0) for f in json.loads(DAMDAN.read_text(encoding="utf-8"))["features"]]
    return [(g.bounds, prep(g)) for g in gs if not g.is_empty]


def outside_part(g, dom):
    """건물 바닥 g 의 계산 범위 네모(dom) 밖 부분(가장 큰 조각). 네모 안에 다 들면 None."""
    if not g.intersects(dom):
        return g
    rest = g.difference(dom)
    if rest.is_empty:
        return None
    if rest.geom_type == "MultiPolygon":
        rest = max(rest.geoms, key=lambda q: q.area)
    return rest if rest.geom_type == "Polygon" else None


def buildings() -> list[tuple[float, list[tuple[float, float]], bool]]:
    """둘레 건물의 (높이 m, 바닥 꼭짓점, 산단 안인지)."""
    dom = sg.box(*G.box())
    wet = deep_water()
    parks = park_areas()
    seen, out = set(), []
    for path in sorted(CELLS.glob("*.json")):
        for ft in json.loads(path.read_text(encoding="utf-8"))["features"]:
            key = hashlib.md5(json.dumps(ft["geometry"]["coordinates"]).encode()).hexdigest()
            if key in seen:
                continue
            seen.add(key)
            g = G.geom_to_local(sg.shape(ft["geometry"]))
            if g.geom_type == "MultiPolygon":
                g = max(g.geoms, key=lambda q: q.area)
            if g.geom_type != "Polygon":
                continue
            g = sg.Polygon(g.exterior).simplify(SIMPLIFY)
            if not g.is_valid:
                continue
            g = outside_part(g, dom)  # 네모 안 부분은 안쪽 건물 자료가 맡는다
            if g is None or g.area < MIN_AREA:
                continue
            c = g.representative_point()
            if abs(c.x) >= HALF or abs(c.y) >= HALF:
                continue
            if is_underground(ft["properties"], g.area, c.x, c.y, stations=()):
                continue
            if wet is not None and wet.contains(c):
                continue  # 강 한가운데
            ring = list(orient(g).exterior.coords)[:-1]
            in_park = any(b[0] <= c.x <= b[2] and b[1] <= c.y <= b[3] and p.contains(c) for b, p in parks)
            out.append((height_of(ft["properties"]), ring, in_park))
    return out


def park_name(dan: str, cat: str) -> str:
    if dan in PARK_NAME:
        return PARK_NAME[dan]
    if dan.startswith("성서") and dan[2:].isdigit():
        return f"성서{dan[2:]}차산단"
    base = dan[2:] if dan.startswith("대구") and len(dan) > 2 else dan
    if cat == "농공단지":
        return f"{base}농공단지"
    return base if base.endswith(("파크", "폴리스")) else f"{base}산단"


def outer_parks() -> list[list]:
    """계산 범위 밖 산단의 [이름, x, y]. 단지(이름)마다 가장 큰 조각 안의 한 점."""
    if not DAMDAN.exists():
        return []
    X0, Y0, X1, Y1 = G.box()
    best = {}
    for ft in json.loads(DAMDAN.read_text(encoding="utf-8"))["features"]:
        g = G.geom_to_local(sg.shape(ft["geometry"]))
        for part in getattr(g, "geoms", [g]):
            name = park_name(ft["properties"].get("dan_name") or "", ft["properties"].get("cat_nam") or "")
            if name and (name not in best or part.area > best[name].area):
                best[name] = part
    out = []
    for name, part in sorted(best.items(), key=lambda kv: -kv[1].area):
        c = part.representative_point()
        if X0 <= c.x <= X1 and Y0 <= c.y <= Y1:
            continue  # 계산 범위 안 산단은 data.js 가 맡는다
        if abs(c.x) < HALF and abs(c.y) < HALF:
            out.append([name, round(c.x), round(c.y)])
    return out


def dem_grid(half: float, step: float) -> np.ndarray:
    """가운데에서 ±half 네모를 step 간격으로 잰 땅 높이(m), [북쪽 줄부터, 서쪽부터]. 바다·빈칸은 0."""
    import rasterio
    n = int(round(2 * half / step)) + 1
    xs = -half + np.arange(n) * step
    X, Y = np.meshgrid(xs, xs[::-1])
    lon, lat = G.to_lonlat(X.ravel(), Y.ravel())
    lon, lat = np.asarray(lon), np.asarray(lat)
    h = np.zeros(lon.size, dtype=np.float32)
    for path in DEMS:
        with rasterio.open(path) as ds:
            band = ds.read(1)
            r, c = rasterio.transform.rowcol(ds.transform, lon, lat)
            r, c = np.asarray(r), np.asarray(c)
            ok = (r >= 0) & (r < ds.height) & (c >= 0) & (c < ds.width)
            h[ok] = band[r[ok], c[ok]]
    return np.clip(np.nan_to_num(h, nan=0.0), -100, 2000).reshape(n, n)


def debump(z: np.ndarray) -> np.ndarray:
    """지표면 높이에서 건물·나무 돌기를 깎는다(odor_model_v1.terrain 과 같은 손질). 넓은 언덕·골짜기는 남는다."""
    from scipy.ndimage import gaussian_filter, grey_opening
    return gaussian_filter(grey_opening(z, size=OPEN_CELLS), SMOOTH_CELLS)


def inner_datum() -> tuple[float, float]:
    """안쪽 지형의 (기준 높이 m, 격자 간격 m). 안쪽은 손질한 높이에서 가장 낮은 곳을 0으로 둔다(odor_model_v1.terrain)."""
    g = np.load(DEM_GRID)
    return float(debump(g["z"].astype(float)).min()), float(g["res"])


def near_grid(datum: float, fine: float) -> np.ndarray:
    """둘레 지형 격자(상대 높이 m). 안쪽과 같은 간격(fine)에서 돌기를 깎은 뒤 NEAR_STEP 점만 뽑는다."""
    k = NEAR_STEP / fine
    if abs(k - round(k)) > 1e-9:
        raise SystemExit(f"NEAR_STEP({NEAR_STEP})이 안쪽 격자 간격({fine})의 배수가 아니에요")
    return debump(dem_grid(HALF, fine).astype(float))[::round(k), ::round(k)] - datum


def main() -> None:
    for p in DEMS:
        if not p.exists():
            raise SystemExit(f"땅 높이 파일이 없어요: {p.relative_to(ROOT)}")
    blds = buildings()
    datum, fine = inner_datum()
    near, far = near_grid(datum, fine), dem_grid(FAR_L / 2, FAR_STEP) - datum
    buf = bytearray(b"OUTR") + struct.pack("<I", VERSION)
    for grid, step, half in ((near, NEAR_STEP, HALF), (far, FAR_STEP, FAR_L / 2)):
        buf += struct.pack("<Hff", grid.shape[0], step, half) + np.round(grid * H_UNIT).astype("<i2").tobytes()
    buf += struct.pack("<I", len(blds))
    for h, ring, in_park in blds:
        assert len(ring) < PARK_BIT
        buf += struct.pack("<HH", min(65535, round(h * 10)), len(ring) | (PARK_BIT if in_park else 0))
        buf += np.round(np.array(ring) * UNIT).astype("<i2").tobytes()
    OUT.write_bytes(bytes(buf))
    print(f"저장: {OUT.relative_to(ROOT)} (건물 {len(blds):,}동 중 산단 안 {sum(b[2] for b in blds):,}동, 땅 높이 {near.shape[0]}² + {far.shape[0]}², {OUT.stat().st_size / 1e6:.1f}MB)")
    parks = outer_parks()
    PARKS_OUT.write_text(json.dumps(parks, ensure_ascii=False))
    print(f"저장: {PARKS_OUT.relative_to(ROOT)} (산단 {len(parks)}곳: {', '.join(p[0] for p in parks)})")
    print(f"  기준 높이 {datum:.1f}m 를 뺀 상대 높이: 둘레 {near.min():.0f}~{near.max():.0f}m, 바깥 산 가장 높은 곳 {far.max():.0f}m")


if __name__ == "__main__":
    main()
