"""모델 로컬 좌표(m) ↔ 위경도 변환 — 모든 스크립트가 같은 변환을 쓰도록 한 곳에 둔다.

로컬 좌표: 염색산단 공장 좌표 평균을 원점(0, 0)으로, x = 동쪽, y = 북쪽(진북), 단위 m.
투영: 원점에 맞춘 횡메르카토르(GRS80 타원체, 축척 1) — pyproj 로 정식 계산한다.

왜 EPSG:5186(한국 중부원점 TM)을 그대로 쓰지 않나
- 5186 은 경도 127°를 기준으로 하므로 대구(128.55°E)에서는 격자 북쪽이 진북보다 약 0.9° 돌아가 있다.
- 바람 방향은 진북 기준이라, 원점을 현장에 둔 투영을 쓰면 회전 없이 바로 맞는다.
- 3km 범위에서 거리 오차는 mm 수준이다.
"""
from functools import lru_cache
from pathlib import Path

import numpy as np
import pandas as pd
from pyproj import Transformer

ROOT = Path(__file__).resolve().parents[1]


@lru_cache(maxsize=1)
def center() -> tuple[float, float]:
    f = pd.read_csv(ROOT / "data" / "processed" / "factories_geo.csv").dropna(subset=["lat", "lon"])
    return round(float(f["lat"].mean()), 5), round(float(f["lon"].mean()), 5)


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
