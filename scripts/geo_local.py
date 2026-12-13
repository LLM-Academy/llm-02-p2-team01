"""모델 로컬 좌표(m) ↔ 위경도 변환과 계산 범위 — 모든 스크립트가 같은 값을 쓰도록 한 곳에 둔다.

계산 범위: 서구 전체(동서 5.9km, 남북 4.6km)와 서쪽 달성군 다사읍, 북쪽 북구 관문동까지 덮는 16km × 9.6km 직사각형.
로컬 좌표: 처음 범위의 가운데 CENTER 를 원점(0, 0)으로, x = 동쪽, y = 북쪽(진북), 단위 m.
투영: 원점에 맞춘 횡메르카토르(GRS80 타원체, 축척 1) — pyproj 로 정식 계산한다.

범위를 넓힌 기록
- 처음(2026-12-08): 원점을 가운데로 한 한 변 8km 정사각형(x, y 모두 -4,000 ~ 4,000).
- 2026-12-13: 원점은 그대로 두고 서쪽 끝을 -12,000(다사읍 99%가 든다), 북쪽 끝을 5,600(관문동 99.9%가 든다)으로 넓혔다.
  48개 기본 조건에서 2단계 이상이 가장 멀리 간 곳이 서쪽 -5,860, 북쪽 4,740 이었다(16km 정사각형으로 재 봄).
  동쪽·남쪽은 넓혀도 2단계 이상이 닿지 않아 그대로 둔다.
  원점을 옮기지 않은 까닭: 센서·동·장소 좌표가 모두 이 원점 기준이라, 옮기면 서버가 읽는 센서 기준값(backend/sensor_ref.json)과 어긋난다.

왜 EPSG:5186(한국 중부원점 TM)을 그대로 쓰지 않나
- 5186 은 경도 127°를 기준으로 하므로 대구(128.55°E)에서는 격자 북쪽이 진북보다 약 0.9° 돌아가 있다.
- 바람 방향은 진북 기준이라, 원점을 현장에 둔 투영을 쓰면 회전 없이 바로 맞는다.
- 16km 범위에서 거리 오차는 mm 수준이다.
"""
from functools import lru_cache
from pathlib import Path

import numpy as np
from pyproj import Transformer

ROOT = Path(__file__).resolve().parents[1]

# 서구 경계(브이월드 LT_C_ADSIGG_INFO) 128.5163~128.5819°E, 35.8545~35.8957°N 와
# 방천리 환경자원사업소(128.511°E)를 함께 덮도록 정한 처음 범위의 가운데. 좌표의 원점이라 바꾸지 않는다.
CENTER = (35.8751, 128.5460)
X0, Y0, X1, Y1 = -12000.0, -4000.0, 4000.0, 5600.0  # 계산 범위의 서·남·동·북 끝(로컬 m)
RES = 20.0       # 계산 격자(m)
OUT_RES = 40.0   # 화면용 격자(m)
ZONE_MIN_COVER = 0.5  # 가정값: 동 넓이의 절반 이상이 계산 범위에 들어야 예보 동으로 둔다(확산 모델과 이웃 동 이름표가 같이 쓴다)

# 원자료를 나눠 받은 칸(로컬 m, 서·남·동·북). 세 칸을 합치면 계산 범위와 꼭 같고 서로 겹치지 않는다.
# 건물·도로·녹지·장소·지번처럼 큰 원자료는 칸마다 따로 받아 두고, 화면 자료를 만들 때 합친다(이미 받은 곳을 다시 받지 않으려는 것).
# 경계 자료(법정동·하천·산업단지·행정동)는 작아서 계산 범위 전체를 한 번에 받는다(fetch_boundaries.py, fetch_admdong.py).
# - main: 처음 범위. 원자료는 data/raw/buildings, data/raw/layers, data/raw/osm, data/raw/public_places, data/raw/parcels/cbnd.geojson
# - dasa: 서쪽 다사읍(2026-12-12 받음), north: 북쪽 띠(2026-12-13 받음). 원자료는 data/raw/map_tiles/<칸>/ (지번만 data/raw/parcels/cbnd_<칸>.geojson)
RAW_PARTS = {
    "main": (-4000.0, -4000.0, 4000.0, 4000.0),
    "dasa": (-12000.0, -4000.0, -4000.0, 4000.0),
    "north": (-12000.0, 4000.0, 4000.0, 5600.0),
}
PART_NAMES = {"main": "서구 쪽", "dasa": "다사읍 쪽", "north": "북쪽"}  # 화면 글(받은 날 등)에 쓰는 칸 이름
PART_RAW = ROOT / "data" / "raw" / "map_tiles"  # main 이 아닌 칸의 원자료 폴더(칸 이름별 하위 폴더)


def center() -> tuple[float, float]:
    return CENTER


def box(pad: float = 0.0) -> tuple[float, float, float, float]:
    """계산 범위(+사방 pad m)의 로컬 상자 (서, 남, 동, 북) m."""
    return X0 - pad, Y0 - pad, X1 + pad, Y1 + pad


def size(res: float) -> tuple[int, int]:
    """격자 크기 res(m)일 때 (열 수 nx, 행 수 ny). 열 = 서→동, 행 = 남→북."""
    return int(round((X1 - X0) / res)), int(round((Y1 - Y0) / res))


def grid(res: float) -> tuple[np.ndarray, np.ndarray]:
    """격자 칸 가운데 좌표 (xs, ys). meshgrid(xs, ys) 를 평평하게 펴면 칸 번호는 행 * nx + 열이다."""
    nx, ny = size(res)
    return X0 + (np.arange(nx) + 0.5) * res, Y0 + (np.arange(ny) + 0.5) * res


def inside(x, y, b: tuple[float, float, float, float] | None = None, pad: float = 0.0):
    """점이 상자 b(기본은 계산 범위) +pad 안에 드는지. 넘파이 배열도 받는다."""
    x0, y0, x1, y1 = b or box()
    return (x > x0 - pad) & (x < x1 + pad) & (y > y0 - pad) & (y < y1 + pad)


@lru_cache(maxsize=4)
def _tr(inverse: bool):
    lat0, lon0 = center()
    local = f"+proj=tmerc +lat_0={lat0} +lon_0={lon0} +k=1 +x_0=0 +y_0=0 +ellps=GRS80 +units=m +no_defs"
    return Transformer.from_crs(local, "EPSG:4326", always_xy=True) if inverse else \
        Transformer.from_crs("EPSG:4326", local, always_xy=True)


def to_local(lon, lat):
    """위경도 → 로컬 (x, y) m."""
    return _tr(False).transform(np.asarray(lon, float), np.asarray(lat, float))


def to_lonlat(x, y):
    """로컬 (x, y) m → 위경도."""
    return _tr(True).transform(np.asarray(x, float), np.asarray(y, float))


def geom_to_local(g):
    """shapely 도형(위경도) → 로컬 좌표 도형."""
    import shapely
    return shapely.transform(g, lambda c: np.c_[to_local(c[:, 0], c[:, 1])])


def box_lonlat(b: tuple[float, float, float, float], pad: float = 0.0) -> tuple[float, float, float, float]:
    """로컬 상자 b(+여유 pad m)를 덮는 위경도 상자 (서, 남, 동, 북)."""
    x0, y0, x1, y1 = b[0] - pad, b[1] - pad, b[2] + pad, b[3] + pad
    lon, lat = to_lonlat(np.array([x0, x1, x1, x0]), np.array([y0, y0, y1, y1]))
    return float(lon.min()), float(lat.min()), float(lon.max()), float(lat.max())


def bbox_lonlat(pad: float = 200.0) -> tuple[float, float, float, float]:
    """계산 범위(+여유 pad m)의 위경도 상자 (서, 남, 동, 북)."""
    return box_lonlat(box(), pad)


def part_box(name: str, pad: float = 0.0) -> tuple[float, float, float, float]:
    """원자료 칸(RAW_PARTS)의 로컬 상자 (서, 남, 동, 북) m. pad 만큼 사방으로 넓힌다."""
    x0, y0, x1, y1 = RAW_PARTS[name]
    return x0 - pad, y0 - pad, x1 + pad, y1 + pad


def part_bbox_lonlat(name: str, pad: float = 200.0) -> tuple[float, float, float, float]:
    """원자료 칸(+여유 pad m)의 위경도 상자 (서, 남, 동, 북)."""
    return box_lonlat(RAW_PARTS[name], pad)


def part_dir(name: str) -> Path:
    """main 이 아닌 원자료 칸의 폴더(data/raw/map_tiles/<칸>)."""
    if name == "main" or name not in RAW_PARTS:
        raise ValueError(f"main 이 아닌 칸 이름을 주세요: {', '.join(n for n in RAW_PARTS if n != 'main')}")
    return PART_RAW / name


def affine_for_browser() -> dict:
    """브라우저에서 위경도 → 로컬 좌표를 바꿀 1차식 계수.

    x = ax·dlon + bx·dlat, y = ay·dlon + by·dlat (dlon, dlat = 원점과의 차, 도).
    범위 안 격자점에 최소제곱으로 맞추고, 정식 투영과의 최대 차이(m)도 함께 돌려준다.
    """
    lat0, lon0 = center()
    X, Y = np.meshgrid(np.linspace(X0, X1, 81), np.linspace(Y0, Y1, 49))
    lon, lat = to_lonlat(X, Y)
    A = np.c_[lon.ravel() - lon0, lat.ravel() - lat0]
    cx, *_ = np.linalg.lstsq(A, X.ravel(), rcond=None)
    cy, *_ = np.linalg.lstsq(A, Y.ravel(), rcond=None)
    err = np.hypot(A @ cx - X.ravel(), A @ cy - Y.ravel()).max()
    return {"lat0": lat0, "lon0": lon0, "ax": float(cx[0]), "bx": float(cx[1]),
            "ay": float(cy[0]), "by": float(cy[1]), "maxErr": round(float(err), 2)}
