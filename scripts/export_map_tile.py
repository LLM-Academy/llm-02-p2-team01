"""지도만 넓힌 칸(geo_local.MAP_TILES, 예: 다사읍) → 3D 지도에 이어 붙일 화면용 자료.

실행: .venv/bin/python scripts/export_map_tile.py dasa      (원자료는 scripts/fetch_map_tile.py 로 먼저 받는다)
결과: prototype/data/tile_<칸>.js    window.SUMGIL_TILES.<칸> = { meta, terrain, water, areas, buildings, roads, bridges, roadNames, parks, green }
      prototype/data/tile_<칸>.bin   건물 바닥 모양. 형식은 scripts/export_buildings.py 의 buildings.bin 과 같고(꼬리표 없음),
                                     좌표만 칸 가운데(meta.dx, meta.dy)를 뺀 값이다. 건물 순서·개수는 buildings 와 같다.

이 칸은 지도만 보여 준다. 확산 계산(odor_model_v1.py)과 학습 모델은 이 칸을 계산하지 않는다(냄새 단계 없음).
격자는 계산 범위와 똑같이(한 변 L, 화면 격자 OUT_RES) 잡아 화면이 계산 범위 옆에 그대로 이어 붙인다.

- terrain  [NG×NG] 높이(m). 계산 범위 지형(data.js 의 terrain)과 같은 기준이다: 같은 Copernicus 지형을 같은 방법(75m 열기 → 흐리기)으로
           다듬고, 계산 범위에서 가장 낮은 곳을 0으로 둔 높이다. 행 0 = 남쪽, 열 0 = 서쪽.
- water    하천 면 [{name, poly, labelAt, area}]   (odor_model_v1 의 water 와 같은 모양)
- areas    법정리 경계 [{id, name, gu, poly, holes, labelAt, area}]   (data.js 의 zones 와 같은 모양).
           지금은 이름표에만 쓰고 예보는 하지 않는다. 나중에 예보 구역으로 쓸 수 있게 같은 모양으로 둔다(2026-12-12 결정).
- buildings [[x, y, 폭, 깊이, 높이, 종류, 방향], ...]   odor_model_v1.real_buildings 와 같은 규칙(높이 = 층수 × 층고 추정, 가정).
- roads·bridges·roadNames·parks·green   scripts/export_layers.py 와 같은 모양.

데이터 라벨: 공개 데이터(브이월드 GIS건물통합정보·도로·하천·용도지역·도시계획시설·산업단지·법정리 경계, Copernicus DEM GLO-30).
건물 이름은 싣지 않는다(사업장 이름은 주민 화면에 보내지 않는다).
"""
import json
import math
import sys
import time
from pathlib import Path

import numpy as np
import shapely
import shapely.geometry as sg
from shapely.ops import unary_union

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import export_buildings as EB  # noqa: E402
import export_layers as EL  # noqa: E402
import geo_local as G  # noqa: E402
from bldg_filter import is_underground  # noqa: E402

RAW = ROOT / "data" / "raw" / "map_tiles"
DEM_DIR = ROOT / "data" / "raw" / "dem"
MAIN_DEM = ROOT / "data" / "processed" / "dem_grid.npz"
OUT_DIR = ROOT / "prototype" / "data"
L, RES, OUT_RES = G.L, G.RES, G.OUT_RES
N, NG = int(L / RES), int(L / OUT_RES)
PAD = 10  # 지형을 다듬을 때 둘레에 더 읽는 칸 수(20m 칸). 칸 가장자리도 안쪽과 같은 방법으로 다듬어지게 한다

# odor_model_v1.real_buildings 와 같은 가정값
FLOOR_M, FACTORY_FLOOR_M, NO_FLOOR = 3.3, 5.0, 2
APARTMENT_MIN_FLOOR = 5


def smooth(z: np.ndarray) -> np.ndarray:
    """지표면 높이(DSM)에서 건물·나무 돌기를 깎는다. odor_model_v1.terrain 과 같은 방법(75m 창 최솟값 열기 → 흐리기)."""
    from scipy.ndimage import gaussian_filter, grey_opening
    return gaussian_filter(grey_opening(z, size=5), 1.5)


def main_floor() -> float:
    """계산 범위 지형의 가장 낮은 곳(해발 m). data.js 의 terrain 은 이 높이를 0으로 둔다."""
    g = np.load(MAIN_DEM)
    return float(smooth(g["z"].astype(float)).min())


def tile_terrain(name: str) -> tuple[np.ndarray, str]:
    """칸의 20m 격자 지형(해발 m, 다듬은 값)과 출처. 행 0 = 남쪽."""
    from dem_to_grid import from_rasters
    from scipy.ndimage import distance_transform_edt
    dx, dy = G.MAP_TILES[name]
    k = np.arange(-PAD, N + PAD)
    xs, ys = dx - L / 2 + (k + 0.5) * RES, dy - L / 2 + (k + 0.5) * RES
    X, Y = np.meshgrid(xs, ys)
    lon, lat = G.to_lonlat(X, Y)
    rast = [f for f in DEM_DIR.rglob("*") if f.suffix.lower() in (".tif", ".tiff", ".img", ".asc")]
    z, used = from_rasters(rast, lon, lat, G.center())
    if np.isnan(z).mean() > 0.3:
        raise SystemExit("칸의 30% 이상에 지형 자료가 없습니다. 옆 도엽도 받아 주세요.")
    if np.isnan(z).any():  # 빈 칸은 가까운 값으로(dem_to_grid 와 같다)
        idx = distance_transform_edt(np.isnan(z), return_distances=False, return_indices=True)
        z = z[tuple(idx)]
    src = "Copernicus GLO-30 DSM 30m, 유럽우주국" if any("Copernicus" in u for u in used) else "국토지리정보원 수치표고모델"
    return smooth(z)[PAD:-PAD, PAD:-PAD], src


def down(z: np.ndarray) -> np.ndarray:
    """20m 격자 → 화면 격자(OUT_RES). odor_model_v1 의 zdown 과 같은 평균."""
    f = int(OUT_RES / RES)
    return z.reshape(NG, f, NG, f).mean(axis=(1, 3))


def load(name: str, fname: str) -> list[dict]:
    path = RAW / name / fname
    if not path.exists():
        raise SystemExit(f"{path.relative_to(ROOT)} 가 없습니다. 먼저 scripts/fetch_map_tile.py {name} 를 실행하세요.")
    return json.loads(path.read_text())["features"]


def rings_out(g, name: str) -> list[dict]:
    """면 → [{name, poly, labelAt, area}] (odor_model_v1 의 rings 와 같다: 2,000㎡ 넘는 조각, 8m 단위로 줄임)."""
    out = []
    for poly in getattr(g, "geoms", [g]):
        if poly.geom_type == "Polygon" and poly.area > 2000:
            lp = poly.representative_point()
            out.append({"name": name, "poly": [[round(x), round(y)] for x, y in poly.simplify(8).exterior.coords],
                        "labelAt": [round(lp.x), round(lp.y)], "area": round(poly.area)})
    return out


def water(name: str, dom) -> list[dict]:
    out = []
    for ft in load(name, "rivers.json"):
        g = G.geom_to_local(sg.shape(ft["geometry"])).buffer(0).intersection(dom)
        if not g.is_empty:
            out += rings_out(g, ft["properties"].get("riv_nm") or "하천")
    return out


def areas(name: str) -> list[dict]:
    """법정리 경계 → data.js 의 zones 와 같은 모양(가장 큰 조각, 4m 단위로 줄임, 2,000㎡ 넘는 구멍)."""
    path = RAW / name / "ri.json"
    if not path.exists():
        return []
    out = []
    for ft in json.loads(path.read_text())["features"]:
        p = ft["properties"]
        g = G.geom_to_local(sg.shape(ft["geometry"])).buffer(0)
        part = max(getattr(g, "geoms", [g]), key=lambda q: q.area)
        z = part.simplify(4)
        lp = part.representative_point()
        out.append({"id": p["li_cd"], "name": p["li_kor_nm"], "gu": " ".join(p["full_nm"].split()[1:3]),
                    "poly": [[round(x), round(y)] for x, y in z.exterior.coords],
                    "holes": [[[round(x), round(y)] for x, y in h.coords] for h in z.interiors if sg.Polygon(h).area > 2000],
                    "labelAt": [round(lp.x), round(lp.y)], "area": round(part.area / 1e6, 2)})
    return sorted(out, key=lambda a: a["name"])


def buildings(name: str, dom) -> tuple[list[list], list]:
    """건물 → (화면용 회전 상자 목록, 바닥 모양 목록). odor_model_v1.real_buildings 와 같은 조건·높이 규칙."""
    parks = [G.geom_to_local(sg.shape(f["geometry"])).buffer(0) for f in load(name, "damdan.json")]
    park = unary_union(parks).intersection(dom) if parks else None
    boxes, geoms = [], []
    for ft in load(name, "bldginfo.geojson"):
        g = G.geom_to_local(sg.shape(ft["geometry"]))
        if not g.is_valid:
            g = g.buffer(0)
        if g.is_empty or not g.intersects(dom) or g.area < EB.MIN_AREA:
            continue
        c0 = g.centroid
        if is_underground(ft["properties"], g.area, c0.x, c0.y):  # 지하철역·지하상가 같은 지하 구조물은 세우지 않는다
            continue
        g = g.intersection(dom)
        r = g.minimum_rotated_rectangle
        if r.geom_type != "Polygon":
            continue
        fl = int(float(ft["properties"].get("grnd_flr") or 0))
        c = g.centroid
        in_park = park is not None and park.contains(c)
        h = max(fl, 1) * FACTORY_FLOOR_M if in_park else (fl if fl > 0 else NO_FLOOR) * FLOOR_M
        kind = "factory" if in_park else ("apartment" if fl >= APARTMENT_MIN_FLOOR else "house")
        xy = np.array(r.exterior.coords)[:4]
        e1, e2 = xy[1] - xy[0], xy[2] - xy[1]
        boxes.append([round(c.x, 1), round(c.y, 1), round(float(np.hypot(*e1)), 1), round(float(np.hypot(*e2)), 1),
                      round(h, 1), kind, round(math.atan2(e1[1], e1[0]), 3)])
        geoms.append(g)
    return boxes, geoms


def build(name: str) -> tuple[dict, bytes]:
    dx, dy = G.MAP_TILES[name]
    dom = sg.box(*G.tile_box(name))
    z20, dem_src = tile_terrain(name)
    terr = down(z20 - main_floor())
    boxes, geoms = buildings(name, dom)
    rings = [EB.ring(shapely.affinity.translate(g, -dx, -dy)) for g in geoms]  # 칸 가운데 기준이라 int16(±8,192m)에 든다
    lay = EL.build(RAW / name, dom, RAW / name / "rivers.json")
    data = {
        "meta": {
            "name": name, "dx": dx, "dy": dy, "L": L, "n": NG, "res": OUT_RES,
            "label": "지도만 보여 주는 칸(냄새 예측 계산 안 함) · "
                     f"지형: 공개 데이터({dem_src}) · 건물·도로·하천·녹지·법정리 경계: 공개 데이터(브이월드) · "
                     "건물 높이는 층수×층고 추정(가정)",
            "layers": lay["meta"]["label"],
            "generated": time.strftime("%Y-%m-%d %H:%M"),
        },
        "terrain": [round(float(v), 1) for v in terr.ravel()],
        "water": water(name, dom),
        "areas": areas(name),
        "buildings": boxes,
        **{k: lay[k] for k in ("roads", "bridges", "roadNames", "parks", "green")},
    }
    return data, EB.pack(rings)


def main() -> None:
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    if len(args) != 1 or args[0] not in G.MAP_TILES:
        raise SystemExit(f"칸 이름을 하나 주세요: {', '.join(G.MAP_TILES)}")
    name = args[0]
    data, binary = build(name)
    js, bn = OUT_DIR / f"tile_{name}.js", OUT_DIR / f"tile_{name}.bin"
    js.write_text("window.SUMGIL_TILES = window.SUMGIL_TILES || {};\n"
                  f"window.SUMGIL_TILES.{name} = " + json.dumps(data, ensure_ascii=False, separators=(",", ":")) + ";\n")
    bn.write_bytes(binary)
    t = np.array(data["terrain"])
    print(f"  지형 {NG}×{NG}칸, 높이 {t.min():.1f}~{t.max():.1f}m (계산 범위 가장 낮은 곳 = 0)")
    print(f"  건물 {len(data['buildings']):,}동 · 하천 면 {len(data['water'])}개 {sorted({w['name'] for w in data['water']})}")
    print(f"  리 {len(data['areas'])}곳: {', '.join(a['name'] for a in data['areas'])}")
    print(f"  도로 {len(data['roads']):,}줄 · 다리 {len(data['bridges'])}개 · 도로 이름 {len(data['roadNames']):,}토막 · 공원 {len(data['parks'])} · 녹지 {len(data['green'])}")
    print(f"→ {js.relative_to(ROOT)} ({js.stat().st_size / 1e3:.0f}KB), {bn.relative_to(ROOT)} ({bn.stat().st_size / 1e3:.0f}KB)")


if __name__ == "__main__":
    main()
