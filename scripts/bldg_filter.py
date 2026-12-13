"""건물 원자료(GIS건물통합정보)에서 땅 위에 세우면 안 되는 지하 구조물을 가려낸다.

원자료에는 지하철역·지하상가·지하 주차장 같은 지하 구조물이 바닥 모양으로 함께 들어 있다.
이것을 건물로 세우면 큰길 한가운데에 건물이 선 것처럼 보이고, 확산 계산에서도 없는 건물이 바람을 막는다.
확산 계산(odor_model_v1.real_buildings)과 화면용 건물 모양(export_buildings.footprints)이 같은 건물을 같은 순서로
골라야 하므로 두 곳이 이 함수를 함께 쓴다.

지하 구조물로 보는 조건(지상 층수가 0일 때만):
  1. 이름에 '지하'가 들어 있다                      예: '대구지하철2호선 두류역', '대신지하상가'
  2. 지하 층수가 1 이상이다                         예: 지하 주차장, 지하 역
  3. 이름이 없고 바닥이 STATION_MIN_AREA(㎡) 이상이며 지하로 다니는 노선(1·2호선)의 역에서 STATION_NEAR_M(m) 안이다
     예: 이름·층수가 모두 비어 있는 내당역, 청라언덕역 자리
지상 층수가 1 이상이면 건물로 둔다(땅 위 역 건물 등). 지상 층수가 0인 건물은 대부분 층수를 모를 뿐인 보통 건물이라
위 조건에 맞는 것만 뺀다.

역 위치는 prototype/data/places.json(OpenStreetMap, scripts/export_places.py)에서 읽는다. 파일이 없으면 3번 조건은 건너뛴다.
STATION_MIN_AREA·STATION_NEAR_M 은 자료를 보고 정한 가정값이다(2026-12-11, 3번 조건에 걸리는 것은 2곳).

건물 원자료는 원자료 칸(geo_local.RAW_PARTS)마다 따로 받아 둔다. 두 곳도 같은 목록을 쓰도록 load_buildings() 로 합친다.
"""
import json
import sys
from functools import lru_cache
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PLACES = ROOT / "prototype" / "data" / "places.json"
MAIN_BUILDINGS = ROOT / "data" / "raw" / "buildings" / "bldginfo.geojson"
EDGE_PAD_M = 100.0  # 계산 범위 바깥 끝에 걸친 건물도 남기려고 칸의 바깥쪽 끝만 이만큼 넓혀 본다(fetch_buildings.PAD_M 과 같다)
sys.path.insert(0, str(ROOT / "scripts"))
import geo_local as G  # noqa: E402


def building_paths() -> list[tuple[str, Path]]:
    """(칸 이름, 건물 원자료 경로). 칸 순서(main 먼저)이고 받아 둔 것만."""
    out = []
    for name in G.RAW_PARTS:
        path = MAIN_BUILDINGS if name == "main" else G.part_dir(name) / "bldginfo.geojson"
        if path.exists():
            out.append((name, path))
    return out


def owner_box(name: str) -> tuple[float, float, float, float]:
    """칸이 맡는 건물의 무게중심 상자. 칸끼리 맞닿은 쪽은 칸 경계 그대로, 계산 범위 바깥 끝인 쪽만 EDGE_PAD_M 넓힌다."""
    x0, y0, x1, y1 = G.RAW_PARTS[name]
    bx0, by0, bx1, by1 = G.box()
    return (x0 - EDGE_PAD_M if x0 <= bx0 else x0, y0 - EDGE_PAD_M if y0 <= by0 else y0,
            x1 + EDGE_PAD_M if x1 >= bx1 else x1, y1 + EDGE_PAD_M if y1 >= by1 else y1)


def load_buildings(paths: list[tuple[str, Path]] | None = None) -> list[dict]:
    """칸마다 받은 건물 원자료를 한 목록으로(칸 순서, 칸 안에서는 받은 순서).

    칸은 둘레 100m 를 더 받아서 맞닿은 곳의 건물이 두 칸에 함께 들어 있다. 무게중심이 든 칸의 것만 남겨 한 번만 세운다.
    """
    import numpy as np
    import shapely
    import shapely.geometry as sg
    out = []
    for name, path in paths if paths is not None else building_paths():
        feats = json.loads(path.read_text())["features"]
        if not feats:
            continue
        c = shapely.centroid([sg.shape(f["geometry"]) for f in feats])
        x, y = G.to_local(shapely.get_x(c), shapely.get_y(c))
        x0, y0, x1, y1 = owner_box(name)
        keep = (x >= x0) & (x < x1) & (y >= y0) & (y < y1)
        out += [f for f, k in zip(feats, np.asarray(keep)) if k]
    return out


UNDERGROUND_LINES = {1, 2}   # 지하로 다니는 노선. 3호선(모노레일)과 일반 철도는 땅 위다
STATION_MIN_AREA = 1000.0    # ㎡
STATION_NEAR_M = 120.0       # m


@lru_cache(maxsize=1)
def underground_stations() -> tuple[tuple[float, float], ...]:
    """지하 노선 역의 지도 좌표 (x, y). 자료가 없으면 빈 목록."""
    if not PLACES.exists():
        return ()
    stations = json.loads(PLACES.read_text(encoding="utf-8")).get("stations", [])
    return tuple((float(x), float(y)) for _, lines, x, y in stations if UNDERGROUND_LINES & set(lines))


def _num(v) -> int:
    try:
        return int(float(v or 0))
    except (TypeError, ValueError):
        return 0


def is_underground(props: dict, area: float = 0.0, cx: float = 0.0, cy: float = 0.0,
                   stations: tuple[tuple[float, float], ...] | None = None) -> bool:
    """props: 원자료 속성(grnd_flr, ugrnd_flr, bld_nm). area·cx·cy: 지도 좌표 바닥 넓이(㎡)와 가운데 점(m)."""
    if _num(props.get("grnd_flr")) > 0:
        return False
    name = (props.get("bld_nm") or "").strip()
    if "지하" in name or _num(props.get("ugrnd_flr")) > 0:
        return True
    if name or area < STATION_MIN_AREA:
        return False
    pts = underground_stations() if stations is None else stations
    return any((cx - x) ** 2 + (cy - y) ** 2 <= STATION_NEAR_M ** 2 for x, y in pts)
