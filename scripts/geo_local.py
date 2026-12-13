"""모델 로컬 좌표(m) ↔ 위경도 변환과 계산 범위 — 모든 스크립트가 같은 값을 쓰도록 한 곳에 둔다.

계산 범위: 서구 전체(동서 5.9km, 남북 4.6km)와 서쪽 방천리 매립장까지 덮는 한 변 8km 정사각형.
로컬 좌표: 범위 중심 CENTER 를 원점(0, 0)으로, x = 동쪽, y = 북쪽(진북), 단위 m.
투영: 원점에 맞춘 횡메르카토르(GRS80 타원체, 축척 1) — pyproj 로 정식 계산한다.

왜 EPSG:5186(한국 중부원점 TM)을 그대로 쓰지 않나
- 5186 은 경도 127°를 기준으로 하므로 대구(128.55°E)에서는 격자 북쪽이 진북보다 약 0.9° 돌아가 있다.
- 바람 방향은 진북 기준이라, 원점을 현장에 둔 투영을 쓰면 회전 없이 바로 맞는다.
- 8km 범위에서 거리 오차는 mm 수준이다.
"""
from functools import lru_cache
from pathlib import Path

import numpy as np
from pyproj import Transformer

ROOT = Path(__file__).resolve().parents[1]

# 서구 경계(브이월드 LT_C_ADSIGG_INFO) 128.5163~128.5819°E, 35.8545~35.8957°N 와
# 방천리 환경자원사업소(128.511°E)를 함께 덮도록 정한 중심.
CENTER = (35.8751, 128.5460)
L = 8000.0       # 계산 범위 한 변(m)
RES = 20.0       # 계산 격자(m)
OUT_RES = 40.0   # 화면용 격자(m)
ZONE_MIN_COVER = 0.5  # 가정값: 동 넓이의 절반 이상이 계산 범위에 들어야 예보 동으로 둔다(확산 모델과 이웃 동 이름표가 같이 쓴다)

# 지도만 넓힌 칸: 확산 계산은 하지 않고 3D 지도(지형·건물·길·녹지·물)만 보여 준다.
# 계산 범위와 같은 크기(한 변 L)의 네모를 (dx, dy) m 만큼 옮긴 자리라, 화면은 계산 범위의 격자를 그대로 이어 붙인다.
# dasa: 바로 서쪽 한 칸(달성군 다사읍 넓이의 87%가 이 칸에, 12%가 계산 범위에 든다. 남쪽 끝 0.17km²는 두 칸 밖). 2026-12-12 추가.
MAP_TILES = {"dasa": (-L, 0.0)}
MAP_TILE_NAMES = {"dasa": "다사읍"}  # 화면 글에 쓰는 칸 이름


def center() -> tuple[float, float]:
    return CENTER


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


def bbox_lonlat(pad: float = 200.0) -> tuple[float, float, float, float]:
    """계산 범위(+여유 pad m)의 위경도 상자 (서, 남, 동, 북)."""
    h = L / 2 + pad
    lon, lat = to_lonlat(np.array([-h, h, h, -h]), np.array([-h, -h, h, h]))
    return float(lon.min()), float(lat.min()), float(lon.max()), float(lat.max())


def tile_box(name: str, pad: float = 0.0) -> tuple[float, float, float, float]:
    """지도만 넓힌 칸(MAP_TILES)의 로컬 상자 (서, 남, 동, 북) m. pad 만큼 사방으로 넓힌다."""
    dx, dy = MAP_TILES[name]
    h = L / 2 + pad
    return dx - h, dy - h, dx + h, dy + h


def tile_bbox_lonlat(name: str, pad: float = 200.0) -> tuple[float, float, float, float]:
    """지도만 넓힌 칸(+여유 pad m)의 위경도 상자 (서, 남, 동, 북)."""
    x0, y0, x1, y1 = tile_box(name, pad)
    lon, lat = to_lonlat(np.array([x0, x1, x1, x0]), np.array([y0, y0, y1, y1]))
    return float(lon.min()), float(lat.min()), float(lon.max()), float(lat.max())


def affine_for_browser() -> dict:
    """브라우저에서 위경도 → 로컬 좌표를 바꿀 1차식 계수.

    x = ax·dlon + bx·dlat, y = ay·dlon + by·dlat (dlon, dlat = 중심과의 차, 도).
    범위 안 격자점에 최소제곱으로 맞추고, 정식 투영과의 최대 차이(m)도 함께 돌려준다.
    """
    lat0, lon0 = center()
    g = np.linspace(-L / 2, L / 2, 41)
    X, Y = np.meshgrid(g, g)
    lon, lat = to_lonlat(X, Y)
    A = np.c_[lon.ravel() - lon0, lat.ravel() - lat0]
    cx, *_ = np.linalg.lstsq(A, X.ravel(), rcond=None)
    cy, *_ = np.linalg.lstsq(A, Y.ravel(), rcond=None)
    err = np.hypot(A @ cx - X.ravel(), A @ cy - Y.ravel()).max()
    return {"lat0": lat0, "lon0": lon0, "ax": float(cx[0]), "bx": float(cx[1]),
            "ay": float(cy[0]), "by": float(cy[1]), "maxErr": round(float(err), 2)}
