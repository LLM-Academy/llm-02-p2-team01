"""숨길 확산 모델 v1 — 2D 라그랑지안 입자 모델 (풍향 · 풍속 · 대기안정도 · 건물풍 · 지형).

실행: .venv/bin/python scripts/odor_model_v1.py              (최근 30일 중 바람이 가장 약했던 밤의 실측 바람)
      .venv/bin/python scripts/odor_model_v1.py 2026-12-03   (그 날 14시 ~ 다음 날 9시 실측 바람)
      .venv/bin/python scripts/odor_model_v1.py --asos       (AWS 846 대신 ASOS 대구 143 바람)
      .venv/bin/python scripts/odor_model_v1.py --virtual    (예전 가상 예보)
      .venv/bin/python scripts/odor_model_v1.py --quick      (북서풍 약풍 밤 한 가지만 계산해 보는 시험, 저장 안 함)
결과: prototype/data/data.js  (3D 예보 화면 prototype/index.html 이 읽는 데이터)

범위: 서구 전체와 서쪽 다사읍, 북쪽 관문동까지 덮는 16km × 9.6km 직사각형(scripts/geo_local.py, 2026-12-13 넓힘).
  동 구역(예보 대상)은 행정동 22곳(서구 17 + 북구 하단 5, scripts/admdong_zones.py)이다. 넓힌 곳(다사읍 등)은 격자 단계만 계산한다.
배출원 종류: 염색산단 신고 악취배출업소 70곳(서구청 정보공개 회신, 세기는 하루 조업시간에 비례) · 하수·폐수 처리 시설 · 방천리 매립장 · 상리 음식물 처리 시설 · 서대구산단(섬유 염색·가공 사업장 19곳) · 제3산단(면 배출).
  세기 1 = 염색산단 악취배출총량 실측값(대구시 2024 실태조사 25,180 OU·10³·m³/min, DYE_OER)이다.
  처리 시설은 부지경계선 복합악취 측정값 비율로, 다른 산단은 주민 지역 조사 비율로 그 값에 곱한다
  (2026-12-10, research/1210/1210_weight_levels_model_range_note.md). 처리 시설·다른 산단의 배출량 실측은 아직 없다.
  동네마다 냄새가 어느 종류에서 왔는지 비율(zoneSources)을 함께 저장한다.

무엇을 반영하나
- 풍향·풍속: 기본 바람 벡터.
- 바람의 흔들림: 한 시간 안에도 바람이 좌우로 흔들려 냄새가 퍼진다. 크기와 지속 시간은 AWS 846 1분 자료로 쟀다(scripts/measure_wind_meander.py).
- 대기안정도: 밤에는 확산이 약하고(K 작음) 냄새가 위로 빠지지 않음(τ 김), 낮에는 반대.
- 건물(거칠기): 건물이 빽빽한 곳은 풍속이 줄고 난류 확산이 커짐.
- 건물: 높은 건물 무리는 공기가 지날 두께를 줄여 바람이 옆으로 돌아간다(flow_around, 질량 보존 바람장).
- 산: 안정한 밤 공기는 정해진 높이(climb_height)까지만 올라가서, 그보다 높은 산은 넘지 못하고 부딪혀 옆으로 돌아간다.
  (미국 EPA CTDMPLUS 의 '나눔 유선' 생각을 2D 로 줄인 근사. 낮과 밤 5m/s 는 공기가 위아래로 섞여 넘어간다고 본다)
- 지형: 밤에 바람이 약하면 찬 공기가 경사를 따라 낮은 곳으로 흐르는 성분(배수류)을 더함.

한계 (발표 때 그대로 말할 것)
- CFD가 아니다. 결과는 계산한 악취 농도(OU)를 정해진 기준(OU_EDGES)으로 나눈 1~5단계다(그림마다 바뀌는 상대 단계가 아님).
  공기층 높이는 대구시 2024 악취실태조사 실측 복합악취 평균(발생지역 = 염색산단 안 4배)에 맞춘 값이다(mix_height).
- 데이터 라벨: 바람은 공개 데이터(기상청 AWS 846 실측, 없으면 ASOS 대구 143), 나머지는 가상 샘플(자체 생성).
  건물 배치·지형·배출원·동 경계는 시험용 가정값이다.
  실측 바람은 8방위 × 4풍속(0.5·1·2.5·5m/s) 중 가장 가까운 값으로 맞춰 계산한다.
  GIS건물통합정보 · DEM · 사업장 목록 · 기상청 예보를 확보하면 build_city()/terrain()/TIMELINE 을 실제 값으로 바꾼다.
"""
import json
import math
import os
import time
from pathlib import Path

import numpy as np
from scipy.ndimage import binary_closing, gaussian_filter, uniform_filter

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "prototype" / "data" / "data.js"

import sys
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT))
import geo_local as G  # noqa: E402  계산 범위·격자·좌표 변환은 모든 스크립트가 이 파일 하나를 쓴다
import river_water  # noqa: E402  하천 면(낙동강만 OpenStreetMap 물 면으로 바꾼다)

X0, Y0, X1, Y1 = G.box()  # 계산 범위의 서·남·동·북 끝(m). 원점은 처음 범위의 가운데. x=동쪽, y=북쪽
RES = G.RES          # 계산 격자(m)
NX, NY = G.size(RES)  # 800 × 480
OUT_RES = G.OUT_RES  # 화면용 격자(m)
ONX, ONY = G.size(OUT_RES)  # 400 × 240
CENTER_LATLON = G.center()

X, Y = np.meshgrid(*G.grid(RES))  # 행 = y(남→북), 열 = x(서→동)
rng = np.random.default_rng(7)

DIRS = [0, 45, 90, 135, 180, 225, 270, 315]   # 바람이 불어 오는 방향(도)
SPEEDS = [0.5, 1.0, 2.5, 5.0]                  # m/s. 0.5 는 0.75m/s 보다 약한 바람(1년의 19%)이 1m/s 로 올라가 멀리 그려지지 않게 넣었다
PERIODS = ["day", "night"]

PER = 150  # 농도 환산 기준 입자 수(한 단계). 실제 내보내는 수(per_step)와 달라도 된다

# 배출원 종류. 공장이 밤에 덜(더) 내뿜는 가정(EMIT_NIGHT)은 산업단지 종류(night=True)에만 곱한다.
# 세기(weight)는 염색산단 공장 전체를 1로 둘 때의 상대 세기다. 실제 배출량이 아닌 가정값이고, 센서 값이 쌓이면 다시 맞춘다.
# - 처리 시설 다섯 곳(하수·폐수·매립장·음식물): 확산 계산 부지경계선 값이 실측 복합악취와 같아지게 정한다(scripts/calibrate_facilities.py → data/processed/odor_sources_extra.csv).
# - 다른 산단: 가정값 0.08. 주민 지역 조사(이명숙 외 2021, 2012~2018년)에서 염색산단 주변과 비교한 세 비율
#   (냄새 정도 0.133, 감지 비율 0.261, 최근 감지 비율 0.018)의 범위 안에서 고른 값이다. 세 비율의 가운데 값(0.13)이 아니고 기하평균(0.086)에 가깝다.
#   2026-12-15 다시 확인하고, 주민 3D 지도와 에이전트가 쓰는 결과를 바꾸지 않으려고 그대로 두었다(이찬영 확인). 서대구산단은 구청 화면 의심 후보로 본다.
#   계산과 후보 비교: research/1210/1210_weight_levels_model_range_note.md "다른 산단 세기 다시 확인". 제3산단은 측정값이 없어 서대구산단과 같은 값으로 둔다.
GROUPS = [
    {"id": "dye", "label": "염색산단", "night": True},
    {"id": "water", "label": "하수·폐수 처리 시설", "night": False},
    {"id": "landfill", "label": "매립장", "night": False},
    {"id": "food", "label": "음식물 처리 시설", "night": False},
    {"id": "industry", "label": "다른 산업단지", "night": True},
]
GI = {g["id"]: i for i, g in enumerate(GROUPS)}
INDUSTRY_WEIGHT = {"서대구": 0.08, "대구3": 0.08}  # 산단 전체 세기(위 근거). 서대구는 염색 업체 자리에, 제3산단은 산단 안에 고르게 나눈다
# 절대값: 염색산단 악취배출총량(실측). 대구시 2024년 염색산단 악취실태조사, 37개 사업장 25,180 OU·10³·m³/min
# (docs/mentoring/1210_dyeing_complex_odor_survey_2024.pdf). 세기 1 = 이 값이고, 다른 배출원은 위 비율만큼이다.
DYE_OER = 25180e3 / 60  # OU·m³/s
# 절대 단계: 계산한 악취 농도(OU, 희석배수)로 나눈다. 0단계 < 0.3 ≤ 1단계 < 1 ≤ 2단계 < 10 ≤ 3단계 < 15 ≤ 4단계 < 20 ≤ 5단계
# 경계는 모두 정의·법 기준이다(가정값 없음). 센서 동 학습 모델도 같은 경계를 쓴다(backend/odor_units.py).
# 1 OU = 사람이 처음 느끼는 농도(EN 13725 정의), 10·15·20 OU = 악취방지법 복합악취 배출허용기준(부지경계선)의
# 엄격한 기준 하한(기타지역 10배)·기타지역(15배)·공업지역(20배). 0.3 OU 는 지도에 칠하는 가장 옅은 값이다(단계 판정에는 안 쓴다).
OU_FLOOR = 0.3
from backend.odor_units import OU_EDGES  # noqa: E402  [1, 10, 15, 20]
# 냄새가 섞이는 공기층 높이(m)는 실측 복합악취 평균에 맞춰 실행할 때마다 정한다. mix_height() 참고.
# 대구시 2024 염색산단 악취실태조사(한국환경공단, '24.4~12월, docs/mentoring/1210_dyeing_complex_odor_survey_2024.pdf):
# 복합악취 평균 발생지역 4배 · 경계지역 3배 · 영향지역 3배. 높이는 발생지역(염색산단 안) 4배에 맞추고, 나머지 둘은 검산으로 찍는다.
SURVEY_OU = {"inside": 4.0, "edge": 3.0, "affected": 3.0}

# 배출원 (x, y, 상대 강도, 종류 번호). 가정값: 가상 배출원 — 실제 지리를 읽으면 바뀐다.
SOURCES = [(-600, 600, 1.0, 0), (-250, 430, 0.8, 0), (-820, 820, 0.6, 0), (60, 700, 0.7, 0)]
SEOGU = None     # 서구 전체 경계(화면용 다각형)
FACILITIES = []  # 화면에 표시할 점 배출원(산단 밖 시설): {"group", "x", "y"} — 이름은 넣지 않는다

# 가정값: 동 구역(시험용 가상 배치, 실제 행정 경계 아님)
ZONES = [
    {"id": "bisan7", "name": "비산7동", "rect": [-500, -500, 400, 180]},
    {"id": "bisan23", "name": "비산2·3동", "rect": [-1300, -500, -500, 180]},
    {"id": "pyeongri6", "name": "평리6동", "rect": [-1300, -1400, -300, -500]},
    {"id": "pyeongri4", "name": "평리4동", "rect": [-300, -1400, 700, -500]},
    {"id": "station", "name": "서대구역 신축단지", "rect": [420, -100, 1400, 850]},
    {"id": "ihyeon", "name": "이현동", "rect": [-1480, 220, -1020, 1000]},
]

# 가상 예보: 오늘 14시 ~ 내일 9시 (시각, 풍향, 풍속)
TIMELINE = [
    (14, 270, 5.0), (15, 270, 5.0), (16, 315, 2.5), (17, 315, 2.5), (18, 315, 2.5),
    (19, 0, 2.5), (20, 0, 1.0), (21, 0, 1.0), (22, 315, 1.0), (23, 315, 1.0),
    (0, 0, 1.0), (1, 0, 1.0), (2, 45, 1.0), (3, 45, 1.0), (4, 45, 1.0),
    (5, 90, 2.5), (6, 90, 2.5), (7, 90, 2.5), (8, 135, 2.5), (9, 135, 5.0),
]


PARK = None     # 염색산단 구역(로컬 좌표 다각형). 실제 지리를 쓸 때만 채운다.
OTHER_PARKS = None  # 다른 산업단지(서대구·제3) — 배출원은 아니고 주거 구역에서만 뺀다
WATER = None    # 하천 면(금호강·달서천·팔거천)
PARKS_OUT, WATER_OUT = [], []  # 화면용 다각형
PARK_SRC = ""
ZONE_GEOMS = {}  # 동 id → 단순화하지 않은 원본 경계(계산용)
ZONE_GU = ["서구", "북구"]  # 동 구역으로 보여 줄 구(앞에 있는 구가 화면에서 먼저 나온다)
ZONE_MIN_COVER = G.ZONE_MIN_COVER  # 가정값(0.5): 동 넓이의 절반 이상이 계산 범위에 들어야 동 구역으로 둔다(북구 하단만 걸리게)
ZONE_MIN_PART = 0.03e6       # 가정값: 산단·하천에 잘린 동의 덩어리는 이 넓이(㎡) 이상만 구역에 남긴다
DEFAULT_ZONE = None          # 화면이 처음 보여 주는 동(염색산단이 가장 많이 든 동)
RIVER = []      # 금호강 근사선 [[x, y], ...] 목록
GEO_LABEL = "가상"
TERRAIN_LABEL = "가상 샘플(시험용 가정값)"


INDUSTRY_POINTS = ROOT / "data" / "processed" / "industry_point_sources.csv"  # scripts/build_industry_points.py 결과


def industry_points(park):
    """다른 산단 안 섬유 염색·가공 사업장 위치(로컬 x, y). 파일이 없거나 그 산단 업체가 없으면 None(면 배출원으로 둔다).
    논문(이명숙 외, 2021)이 서대구산단 주변 냄새의 원인으로 이 업체들을 들어서, 세기를 이 자리에만 같은 몫으로 나눈다."""
    if not INDUSTRY_POINTS.exists():
        return None
    import pandas as pd
    p = pd.read_csv(INDUSTRY_POINTS)
    p = p[p["park"] == park]
    if p.empty:
        return None
    return np.c_[G.to_local(p["lon"].values, p["lat"].values)]


DYE_LABEL = ""  # 염색산단 배출원 설명(load_real_geo 가 채운다)


def dye_shares(hours, n: int) -> list[float]:
    """염색산단 공장마다의 세기 비율(합계 1). hours: 공장마다 신고 업소의 하루 조업시간(신고하지 않았으면 0), None 이면 모두 같게."""
    if not hours or sum(hours) <= 0:
        return [1.0 / n] * n
    tot = float(sum(hours))
    return [h / tot for h in hours]


def load_real_geo():
    """실제 지리로 바꾼다: 공장 좌표 → 배출원, 법정동 경계 + 행정동 나눔선 → 동 구역(행정동), 서구·북구 경계 → 금호강 근사선.

    입력
    - data/processed/factories_geo.csv       : geocode_factories.py 결과(염색산단 공장 좌표) — 필수
    - data/raw/boundary/emd_bbox.json         : 브이월드 법정동 경계(LT_C_ADEMD_INFO) — 필수
    - data/raw/boundary/admdong_bbox.json     : 행정동 경계(admdongkor, fetch_admdong.py) — 필수. 나뉘는 동의 안쪽 선에만 쓴다
    - data/processed/odor_sources_extra.csv   : 산단 밖 악취원(하수·폐수 처리 시설, 매립장, 음식물 처리 시설) — 있으면 넣는다
    - data/raw/boundary/damdan_bbox.json      : 산업단지 경계 — 서대구·제3산단은 면 배출원으로 넣는다
    로컬 좌표는 geo_local.py 의 범위 중심을 원점으로 한 횡메르카토르 투영(x=동쪽, y=북쪽, m)이다.
    """
    global DYE_LABEL, CENTER_LATLON, SOURCES, ZONES, PARK, RIVER, GEO_LABEL, OTHER_PARKS, WATER, PARKS_OUT, WATER_OUT, PARK_SRC, FACILITIES, SEOGU, DEFAULT_ZONE
    fp, bp = ROOT / "data" / "processed" / "factories_geo.csv", ROOT / "data" / "raw" / "boundary" / "emd_bbox.json"
    if not (fp.exists() and bp.exists()):
        return
    import pandas as pd
    import shapely.geometry as sg
    from shapely.ops import unary_union
    f = pd.read_csv(fp).dropna(subset=["lat", "lon"])
    lat0, lon0 = G.center()
    to_local = G.geom_to_local  # 현장 중심 횡메르카토르(GRS80) 정식 투영
    pts = np.c_[G.to_local(f["lon"], f["lat"])]

    # 배출원: 서구청에 악취배출업소로 신고한 공장만 두고, 세기는 하루 조업시간에 비례한다(합계 1, 2026-12-16).
    # 자리와 조업시간은 scripts/build_dye_weights.py 가 서구청 정보공개 회신(2026-12-01 기준)과 등록 공장을 맞춰 만든다.
    # 그 표가 없으면 예전처럼 등록 공장 모두에 같은 세기를 둔다(가정).
    wp = ROOT / "data" / "processed" / "dye_source_weights.csv"
    hours = {int(r["순번"]): int(r["hours"]) for _, r in pd.read_csv(wp).iterrows()} if wp.exists() else None
    share = dye_shares([hours.get(int(i), 0) for i in f["순번"]] if hours else None, len(pts))
    SOURCES = [(round(float(x), 1), round(float(y), 1), s, GI["dye"]) for (x, y), s in zip(pts, share) if s > 0]
    DYE_LABEL = (f"서구청 신고 악취배출업소 {len(SOURCES)}곳(정보공개 회신 2026-12-01 기준, 등록공장 주소 → 브이월드 좌표, 세기는 하루 조업시간에 비례)"
                 if hours else f"한국산업단지공단 등록공장 {len(SOURCES)}곳 주소 → 브이월드 좌표, 공장마다 같은 세기 가정")

    # 산단 밖 점 배출원(하수·폐수 처리 시설, 매립장, 음식물 처리 시설): 위치는 브이월드 장소·주소 검색,
    # 세기(weight)는 계산한 부지경계선 값이 실측 복합악취(boundary_ou)와 같아지게 맞춘 값이다(scripts/calibrate_facilities.py).
    # 시설 크기를 반영해 spread_m 반경 안에 점 9개로 나눠 둔다.
    FACILITIES = []
    ep = ROOT / "data" / "processed" / "odor_sources_extra.csv"
    if ep.exists():
        ex = pd.read_csv(ep)
        for _, r in ex.iterrows():
            cx, cy = (float(v) for v in G.to_local(r["lon"], r["lat"]))
            if not G.inside(cx, cy, pad=-50):
                continue
            ring = [(0, 0)] + [(math.cos(a) * r["spread_m"] * 0.6, math.sin(a) * r["spread_m"] * 0.6)
                               for a in np.linspace(0, 2 * math.pi, 8, endpoint=False)]
            SOURCES += [(round(cx + dx, 1), round(cy + dy, 1), float(r["weight"]) / len(ring), GI[r["group"]]) for dx, dy in ring]
            FACILITIES.append({"group": r["group"], "x": round(cx), "y": round(cy)})
    PARK = sg.MultiPoint(pts.tolist()).convex_hull.buffer(70)
    PARK_SRC = "공장 좌표 둘레 근사"
    dom = sg.box(*G.box())

    def no_holes(poly):
        """구멍(2,000㎡ 넘는 섬)이 있는 면을, 구멍에서 가장 가까운 물가까지 0.6m 틈을 내어 구멍 없는 한 면으로 만든다.
        지도는 바깥 고리만 칠해서(index.html paintGround), 구멍을 그대로 두면 섬까지 물로 칠해진다.
        면을 둘로 자르지 않는 것은 물결 방향(waterflow.js)이 가장 큰 면을 본류로 보기 때문이다."""
        from shapely.ops import nearest_points
        big = [h for h in poly.interiors if sg.Polygon(h).area > 2000]
        if not big:
            return [poly]
        a, b = nearest_points(sg.LinearRing(big[0]), poly.exterior)
        dx, dy = b.x - a.x, b.y - a.y
        n = max((dx * dx + dy * dy) ** 0.5, 1e-6)
        slit = sg.LineString([(a.x - dx / n, a.y - dy / n), (b.x + dx / n, b.y + dy / n)]).buffer(0.3, cap_style=2)
        out = []
        for part in getattr(poly.difference(slit), "geoms", [poly.difference(slit)]):
            if part.geom_type == "Polygon":
                out += no_holes(part)
        return out

    def rings(g, name, cut_holes=False, **extra):
        out = []
        polys = [p for poly in getattr(g, "geoms", [g]) for p in (no_holes(poly) if cut_holes and poly.geom_type == "Polygon" else [poly])]
        for poly in polys:
            if poly.geom_type == "Polygon" and poly.area > 2000:
                lp = poly.representative_point()
                out.append({"name": name, "poly": [[round(x), round(y)] for x, y in poly.simplify(8).exterior.coords],
                            "labelAt": [round(lp.x), round(lp.y)], "area": round(poly.area), **extra})
        return out

    # 산업단지 공식 경계(브이월드 LT_C_DAMDAN): 염색산단 = 배출원 구역, 나머지 산단 = 주거 구역에서만 뺀다.
    dp = ROOT / "data" / "raw" / "boundary" / "damdan_bbox.json"
    PARKS_OUT = []
    if dp.exists():
        by = {}
        for ft in json.loads(dp.read_text())["features"]:
            by.setdefault(ft["properties"]["dan_name"], []).append(to_local(sg.shape(ft["geometry"])).buffer(0))
        # 지도 이름표. 성서·출판·왜관 산단은 2026-12-13 범위를 넓히며 들어왔고, 배출원 자료가 없어 배출원으로 넣지 않는다(지도와 주거 구역 빼기에만)
        nice = {"대구염색": "염색산단", "서대구": "서대구산단", "대구3": "제3산단", "성서1": "성서1차산단", "성서2": "성서2차산단",
                "성서3": "성서3차산단", "성서5": "성서5차산단", "대구출판": "출판산단", "왜관3": "왜관3산단"}
        for name, gs in by.items():
            g = unary_union(gs).intersection(dom)
            if g.is_empty:
                continue
            if "염색" in name:
                PARK, PARK_SRC = g, "공식 경계(브이월드 산업단지)"
            else:
                OTHER_PARKS = g if OTHER_PARKS is None else OTHER_PARKS.union(g)
            if name in INDUSTRY_WEIGHT:
                ps = industry_points(name)
                if ps is None:  # 면 배출원: 염색 업체 위치가 없으면 산단 안 150m 간격 점에 세기를 고르게 나눈다
                    import shapely
                    bx0, by0, bx1, by1 = g.bounds
                    gx_, gy_ = np.meshgrid(np.arange(bx0 + 75, bx1, 150), np.arange(by0 + 75, by1, 150))
                    inside = shapely.contains_xy(g, gx_, gy_)
                    ps = np.c_[gx_[inside], gy_[inside]]
                SOURCES += [(round(float(x), 1), round(float(y), 1), INDUSTRY_WEIGHT[name] / len(ps), GI["industry"]) for x, y in ps]
            PARKS_OUT += rings(g, nice.get(name, name), dye="염색" in name, src=name in INDUSTRY_WEIGHT)

    # 하천 면(브이월드 LT_C_WKMSTRM): 금호강·달서천·팔거천. 낙동강은 OpenStreetMap 물 면(river_water.py)
    rp = ROOT / "data" / "raw" / "boundary" / "rivers_bbox.json"
    WATER_OUT = []
    if rp.exists():
        ws = []
        for ft in river_water.features(rp):
            g = to_local(sg.shape(ft["geometry"])).buffer(0).intersection(dom)
            if not g.is_empty:
                ws.append(g)
                WATER_OUT += rings(g, ft["properties"]["riv_nm"], cut_holes=True)
        WATER = unary_union(ws) if ws else None
    not_home = unary_union([g for g in (PARK, OTHER_PARKS, WATER) if g is not None])
    seo, buk, zones = [], [], []
    for ft in json.loads(bp.read_text())["features"]:  # 서구·북구 경계선(금호강 근사선)은 법정동 경계에서 구한다
        nm = ft["properties"]["full_nm"]
        g = to_local(sg.shape(ft["geometry"]))
        if " 서구 " in nm:
            seo.append(g)
        elif " 북구 " in nm:
            buk.append(g)

    # 동 구역(예보 대상)은 행정동이다: 서구 전체와 북구 하단. 바깥 경계는 법정동, 나뉘는 동의 안쪽 선만 admdongkor(admdong_zones.py).
    import admdong_zones
    ring = lambda r: [[round(x), round(y)] for x, y in r.coords]
    in_park = {}
    for d in admdong_zones.forecast(to_local, dom, ZONE_MIN_COVER):  # 동의 절반도 계산 범위에 안 들어오면 뺀다(침산2동은 0.5%)
        g, cover = d["geom"], d["cover"]
        z = g.intersection(dom).difference(not_home)
        # 합친 동(관문동 등)은 강과 산단에 잘려 여러 덩어리가 된다. 가장 큰 것만 남기면 노곡동 쪽 2.13㎢가 빠지므로 작은 자투리만 버린다.
        parts = sorted((p for p in getattr(z, "geoms", [z]) if p.geom_type == "Polygon" and p.area >= ZONE_MIN_PART), key=lambda p: -p.area)
        if not parts:
            continue
        ZONE_GEOMS[d["id"]] = unary_union(parts)  # 계산(동 판정)에는 원본 경계
        simple = [p.simplify(4) for p in parts]  # 화면에는 4m 단위로 줄인 경계
        holes = lambda p: [ring(h) for h in p.interiors if sg.Polygon(h).area > 2000]
        lp = parts[0].representative_point()
        in_park[d["id"]] = g.intersection(PARK).area
        zones.append({"id": d["id"], "name": d["name"], "gu": d["gu"], "cover": round(cover * 100),
                      "poly": ring(simple[0].exterior),  # 가장 큰 덩어리의 바깥 선
                      # 구멍(동 안에 들어앉은 산단·하천)도 함께 저장해야 산단 안쪽이 주거 구역으로 잡히지 않는다
                      "holes": holes(simple[0]),
                      # 나머지 덩어리의 바깥 선과 구멍. 화면은 poly·holes·more 를 한꺼번에 짝홀 규칙으로 칠하고 판정한다
                      "more": [r for p in simple[1:] for r in [ring(p.exterior), *holes(p)]],
                      "labelAt": [round(lp.x), round(lp.y)], "area": round(sum(p.area for p in simple) / 1e6, 2),
                      "code": d["code"], "legal": d["legal"]})  # 행정기관코드 10자리, 이 동에 든 법정동 이름
    zones.sort(key=lambda z: (ZONE_GU.index(z["gu"]), z["code"]))  # 서구 먼저, 구 안에서는 행정기관코드 순(내당 → 비산 → 평리 …)
    ZONES = zones
    if zones:  # 처음 보이는 동: 염색산단이 가장 많이 든 동(비산7동)
        DEFAULT_ZONE = max(zones, key=lambda z: (in_park[z["id"]], -zones.index(z)))["id"]
    sp_ = ROOT / "data" / "raw" / "boundary" / "seogu_sigungu.json"  # 브이월드 시군구 경계(LT_C_ADSIGG_INFO)
    if sp_.exists():
        g = to_local(sg.shape(json.loads(sp_.read_text())["geometry"]))
        g = max(getattr(g, "geoms", [g]), key=lambda p: p.area)
        SEOGU = [[round(x), round(y)] for x, y in g.simplify(6).exterior.coords]

    line = unary_union(seo).boundary.intersection(unary_union(buk).boundary).intersection(dom)
    parts = [p for p in getattr(line, "geoms", [line]) if p.geom_type == "LineString" and p.length > 50]
    RIVER = [[[round(x), round(y)] for x, y in p.simplify(10).coords] for p in parts]
    CENTER_LATLON = (round(lat0, 5), round(lon0, 5))
    GEO_LABEL = "실제"


load_real_geo()


def zone_mask(z, gx, gy):
    """동 구역 마스크: 실제 경계(poly) 또는 가상 사각형(rect)."""
    if "poly" in z:
        import shapely
        g = ZONE_GEOMS.get(z["id"])
        if g is None:
            g = shapely.Polygon(z["poly"], z.get("holes") or None)
        return shapely.contains_xy(g, gx, gy)
    x0, y0, x1, y1 = z["rect"]
    return (gx >= x0) & (gx < x1) & (gy >= y0) & (gy < y1)


def river_dist(gx, gy):
    """하천(실제 면이 있으면 그 면, 없으면 금호강 근사선)까지의 거리(m). 실제 지리가 없으면 None."""
    import shapely
    if WATER is not None:
        return shapely.distance(WATER, shapely.points(gx.ravel(), gy.ravel())).reshape(gx.shape)
    if not RIVER:
        return None
    ml = shapely.MultiLineString(RIVER)
    return shapely.distance(ml, shapely.points(gx.ravel(), gy.ravel())).reshape(gx.shape)


# 밤(17~07시) 배출이 낮의 몇 배인지 — 공장 조업 시간을 확인하기 전이라 세 가지를 함께 계산해 비교한다.
# 1.0 = 24시간 같은 양(기본 가정). 에어코리아 SO2 분석(scripts/so2_night_check.py)에서 '밤에 멈춘다'는 신호는 없었다.
EMIT_NIGHT = [0.5, 1.5]

WEEK = "월화수목금토일"


def real_night(night: str | None = None, prefer_asos: bool = False):
    """기상청 관측 시간자료로 '실제 밤' 20시간(D일 14시 ~ D+1일 9시)을 만든다.

    바람 자료는 AWS 846 지점(data/raw/aws_846_*.csv, scripts/fetch_aws.py)을 먼저 쓰고,
    없거나 prefer_asos 이면 ASOS 대구 143 지점(data/raw/asos_*.csv)을 쓴다.
    두 파일은 칸과 풍향 규칙(0 = 정온, 360 = 북풍)이 같다.

    night 를 주지 않으면 최근 30일 중 밤(17~07시)에 바람이 1.5m/s보다 약했던 시간이 가장 많은 밤을 고른다.
    모델은 8방위 × 4풍속으로 미리 계산하므로 실측값을 가장 가까운 칸으로 맞춘다.
    정온(풍속 0.5m/s 미만 또는 풍향 0)은 풍향이 의미 없으므로 직전 풍향을 이어 쓴다.
    풍향 0 은 정온, 360 은 북풍이다.
    관측 파일이 없으면 None 을 돌려주고 가상 예보를 쓴다.
    """
    import pandas as pd
    raw_dir = ROOT / "data" / "raw"
    files = [] if prefer_asos else sorted(raw_dir.glob("aws_846_*.csv"))
    kind = "AWS"
    if not files:
        files, kind = sorted(raw_dir.glob("asos_*.csv")), "ASOS"
    if not files:
        return None
    df = pd.read_csv(files[-1])
    df["tm"] = pd.to_datetime(df["tm"])
    df = df.set_index("tm").sort_index()
    if night:
        d0 = pd.Timestamp(night)
    else:
        h = df.index.hour
        weak = ((h >= 17) | (h <= 7)) & (df["ws"] < 1.5)
        cand = [d for d in pd.date_range(df.index.max().normalize() - pd.Timedelta(days=30),
                                         df.index.max().normalize() - pd.Timedelta(days=1))]
        full = [d for d in cand if len(df.loc[d + pd.Timedelta(hours=14): d + pd.Timedelta(hours=33)]) == 20]
        score = {d: int(weak[(df.index >= d + pd.Timedelta(hours=17)) & (df.index <= d + pd.Timedelta(hours=31))].sum())
                 for d in (full or cand)}
        d0 = max(score, key=score.get)
    rows = df.loc[d0 + pd.Timedelta(hours=14): d0 + pd.Timedelta(hours=33)]
    if len(rows) < 20:
        raise SystemExit(f"{d0:%Y-%m-%d} 밤의 {kind} 자료가 20시간보다 적습니다({len(rows)}시간).")
    tl, raw, prev = [], [], 315
    for tm, r in rows.iterrows():
        ws, wd = float(r["ws"]), float(r["wd"])
        calm = ws < 0.5 or wd == 0  # 정온이면 풍향 0, 북풍은 360
        d = prev if calm else DIRS[int(((wd + 22.5) % 360) // 45)]
        s = min(SPEEDS, key=lambda v: abs(v - ws))
        prev = d
        tl.append((tm.hour, d, s))
        raw.append({"ws": round(ws, 1), "wd": int(wd), "ta": None if pd.isna(r.get("ta")) else float(r["ta"]), "label": f"{tm.month}/{tm.day} {tm.hour}시"})
    d1 = d0 + pd.Timedelta(days=1)
    title = f"{d0.month}/{d0.day}({WEEK[d0.weekday()]}) 14시 ~ {d1.month}/{d1.day}({WEEK[d1.weekday()]}) 9시"
    name = str(r.get("stnNm", "대구"))
    return tl, raw, title, name if name.startswith(kind) else f"{kind} {name}"


def period_of(hour: int) -> str:
    """12월 대구 기준: 8시~16시는 낮, 나머지는 밤(해 진 뒤 안정층)."""
    return "day" if 8 <= hour <= 16 else "night"


# ---------------------------------------------------------------- 도시 만들기
BLDG_LABEL = "가상 샘플(시험용 가정값)"


def build_city_real():
    """GIS건물통합정보(브이월드 LT_C_BLDGINFO) 외곽선 → 계산 격자 높이 H, 화면용 회전 상자 목록.

    높이(m) 칸이 비어 있어 층수 × 층고로 계산한다(가정: 일반 3.3m, 산단 안 공장 5m, 층수 없음 = 2층).
    용도 칸도 비어 있어 산단 안 = 공장, 5층 이상 = 아파트, 나머지 = 주택으로 나눈다.
    배출원 둘레 35m는 건물을 비운다(굴뚝이 지붕 위로 내뿜는다는 단순화).
    """
    global BLDG_LABEL
    from bldg_filter import building_paths, is_underground, load_buildings  # export_buildings.footprints 와 같은 건물을 고르려고 함께 쓴다
    if not building_paths() or PARK is None:
        return None
    import shapely.geometry as sg
    from rasterio import features
    from rasterio.transform import from_origin

    dom = sg.box(*G.box())
    shapes, bldgs, n_floor, n_under = [], [], 0, 0
    for ft in load_buildings():  # 원자료 칸(처음 범위·다사읍·북쪽)을 합친 목록. 칸끼리 겹쳐 받은 건물은 한 번만
        g = G.geom_to_local(sg.shape(ft["geometry"]))
        if not g.is_valid:
            g = g.buffer(0)
        if g.is_empty or not g.intersects(dom) or g.area < 8:
            continue
        c0 = g.centroid
        if is_underground(ft["properties"], g.area, c0.x, c0.y):  # 지하철역·지하상가 같은 지하 구조물은 건물로 세우지 않는다
            n_under += 1
            continue
        g = g.intersection(dom)
        fl = int(float(ft["properties"].get("grnd_flr") or 0))
        n_floor += fl > 0
        c = g.centroid
        in_park = PARK.contains(c) or (OTHER_PARKS is not None and OTHER_PARKS.contains(c))
        h = (max(fl, 1) * 5.0 if in_park else (fl if fl > 0 else 2) * 3.3)
        kind = "factory" if in_park else ("apartment" if fl >= 5 else "house")
        shapes.append((g, h))
        r = g.minimum_rotated_rectangle
        if r.geom_type != "Polygon":
            continue
        xy = np.array(r.exterior.coords)[:4]
        e1, e2 = xy[1] - xy[0], xy[2] - xy[1]
        w, d = np.hypot(*e1), np.hypot(*e2)
        bldgs.append([round(c.x, 1), round(c.y, 1), round(float(w), 1), round(float(d), 1), round(h, 1), kind,
                      round(math.atan2(e1[1], e1[0]), 3)])
    shapes.sort(key=lambda s: s[1])  # 낮은 건물부터 그려 겹치면 높은 값이 남게
    H = features.rasterize(shapes, out_shape=(NY, NX), transform=from_origin(X0, Y1, RES, RES),
                           fill=0, dtype="float32")[::-1].astype(float)  # 행 0 = 남쪽으로 뒤집기
    for sx, sy, _, gi in SOURCES:
        if GROUPS[gi]["id"] != "industry":  # 면 배출원(다른 산단)은 건물 위에서 내뿜는다고 보고 비우지 않는다
            H[(X - sx) ** 2 + (Y - sy) ** 2 < 12 ** 2] = 0  # 배출원 칸만 비운다(공장이 많아 넓게 비우면 산단 건물이 사라짐)
    BLDG_LABEL = (f"공개 데이터(국토교통부 GIS건물통합정보 {len(bldgs):,}동, 브이월드) · "
                  f"높이는 층수×층고 추정(층수 있는 건물 {n_floor / max(len(shapes), 1) * 100:.0f}%) · "
                  f"지하철역·지하상가 같은 지하 구조물 {n_under}곳은 뺌")
    return H, bldgs


def build_city():
    real = build_city_real()
    if real is not None:
        return real
    H = np.zeros((NY, NX))
    bldgs = []

    def add(cx, cy, w, d, h, kind):
        ix0, ix1 = int((cx - w / 2 - X0) / RES), int(math.ceil((cx + w / 2 - X0) / RES))
        iy0, iy1 = int((cy - d / 2 - Y0) / RES), int(math.ceil((cy + d / 2 - Y0) / RES))
        if ix0 < 1 or iy0 < 1 or ix1 >= NX - 1 or iy1 >= NY - 1:
            return
        if (H[iy0 - 1:iy1 + 1, ix0 - 1:ix1 + 1] > 0).any():
            return
        for sx, sy, *_ in SOURCES:  # 배출원 주변 마당은 비워 둔다
            if abs(cx - sx) < w / 2 + 30 and abs(cy - sy) < d / 2 + 30:
                return
        H[iy0:iy1, ix0:ix1] = h
        bldgs.append([round(cx), round(cy), round(w), round(d), round(h, 1), kind])

    j = lambda s: rng.uniform(-s, s)
    if PARK is not None:
        # 실제 지리 모드: 위치(산단·강·동)는 실제, 건물 하나하나는 아직 가상이다(GIS건물통합정보로 바꿀 자리).
        import shapely
        land = shapely.unary_union([ZONE_GEOMS[z["id"]] if z["id"] in ZONE_GEOMS else shapely.Polygon(z["poly"], z.get("holes") or None) for z in ZONES])
        def near_river(x, y, m):
            return RIVER and shapely.distance(shapely.MultiLineString(RIVER), shapely.Point(x, y)) < m
        for cx in np.arange(X0 + 60, X1 - 60, 105):
            for cy in np.arange(Y0 + 60, Y1 - 60, 95):
                if PARK.contains(shapely.Point(cx, cy)) and rng.random() < 0.85 and not near_river(cx, cy, 120):
                    add(cx + j(8), cy + j(8), rng.uniform(60, 85), rng.uniform(50, 70), rng.uniform(8, 15), "factory")
        for cx in np.arange(X0 + 30, X1 - 30, 42):
            for cy in np.arange(Y0 + 30, Y1 - 30, 42):
                p = shapely.Point(cx, cy)
                if PARK.buffer(40).contains(p) or not land.contains(p) or near_river(cx, cy, 160):
                    continue
                r = rng.random()
                if r < 0.06:
                    add(cx + j(3), cy + j(3), 24, rng.uniform(45, 60), rng.uniform(35, 70), "apartment")
                elif r < 0.72:
                    add(cx + j(4), cy + j(4), rng.uniform(22, 30), rng.uniform(22, 30), rng.uniform(6, 14), "house")
        return H, bldgs
    # 염색산단: 큰 공장동
    for cx in np.arange(-1000, 260, 110):
        for cy in np.arange(250, 960, 100):
            if rng.random() < 0.85:
                add(cx + j(8), cy + j(8), rng.uniform(60, 90), rng.uniform(50, 75), rng.uniform(8, 15), "factory")
    # 이현동: 소규모 공장·상가
    for cx in np.arange(-1450, -1040, 70):
        for cy in np.arange(240, 990, 70):
            if rng.random() < 0.75:
                add(cx + j(6), cy + j(6), rng.uniform(35, 50), rng.uniform(30, 45), rng.uniform(7, 12), "factory")
    # 서대구역 신축단지: 고층 판상 아파트
    for cx in np.arange(480, 1360, 115):
        for cy in np.arange(-60, 820, 125):
            if rng.random() < 0.8:
                add(cx + j(5), cy + j(5), 24, rng.uniform(55, 70), rng.uniform(40, 75), "apartment")
    # 비산·평리: 저층 주택가
    for cx in np.arange(-1300, 700, 42):
        for cy in np.arange(-1380, 160, 42):
            if rng.random() < 0.78:
                add(cx + j(4), cy + j(4), rng.uniform(22, 30), rng.uniform(22, 30), rng.uniform(6, 14), "house")
    return H, bldgs


def terrain():
    """가정 지형: 북쪽 금호강(낮음) → 남쪽으로 완만히 높아짐 + 남서쪽 언덕.

    실제 지리 모드에서는 금호강 근사선에서 멀어질수록 완만히 높아지는 골짜기 모양만 쓴다(높이는 가정값, DEM으로 바꿀 자리).
    """
    global TERRAIN_LABEL
    dem = ROOT / "data" / "processed" / "dem_grid.npz"
    if dem.exists() and PARK is not None:
        g = np.load(dem)
        if tuple(np.round(g["center"], 5)) == tuple(np.round(CENTER_LATLON, 5)) and g["z"].shape == (NY, NX) \
                and "box" in g.files and tuple(float(v) for v in g["box"]) == G.box():
            TERRAIN_LABEL = str(g["source"])
            z = g["z"].astype(float)
            if "Copernicus" in TERRAIN_LABEL:
                # 지표면 높이(DSM)에서 건물·나무 돌기를 깎는다: 75m 창 최솟값 열기 → 부드럽게.
                # 넓은 언덕·골짜기는 남고 건물 크기의 돌기만 빠진다(실제 건물은 따로 얹으므로 두 번 들어가지 않게).
                from scipy.ndimage import grey_opening
                z = gaussian_filter(grey_opening(z, size=5), 1.5)
                TERRAIN_LABEL += " · 건물·나무 돌기 제거(75m 열기)"
            return z - z.min()  # 가장 낮은 곳을 0으로 둔 상대 높이(m)
        print("dem_grid.npz 의 중심·격자가 모델과 달라 가정 지형을 씁니다. dem_to_grid.py 를 다시 실행하세요.")
    d = river_dist(X, Y)
    if d is not None:
        return 22 * np.clip(d / 2200, 0, 1)
    river_y = 1150
    z = 22 * np.clip((river_y - Y) / 2600, 0, 1)
    z += 50 * np.exp(-((X + 1700) ** 2 + (Y + 1000) ** 2) / (2 * 650 ** 2))
    return z


# ---------------------------------------------------------------- 입자 모델
def shift(mask, dx, dy):
    out = np.zeros_like(mask)
    ny, nx = mask.shape
    sy0, sy1 = max(0, -dy), ny - max(0, dy)
    sx0, sx1 = max(0, -dx), nx - max(0, dx)
    out[sy0 + dy:sy1 + dy, sx0 + dx:sx1 + dx] = mask[sy0:sy1, sx0:sx1]
    return out


# 한 시간 안에 바람이 좌우로 흔들리는 크기(σv)와 쏠림이 이어지는 시간(tl): AWS 846 1분 자료로 잰 값(scripts/measure_wind_meander.py)
MEANDER = json.loads((ROOT / "data" / "processed" / "wind_meander.json").read_text(encoding="utf-8"))
# 밤 안정층의 온위 기울기(K/m): EPA ISC3 기본값 F 0.035, E 0.020. 안정도는 파스퀼 표(밤 2m/s 미만 F, 2~3m/s E, 5m/s D = 중립이라 산을 넘는다)
THETA_GRAD = {0.5: 0.035, 1.0: 0.035, 2.5: 0.020}
LAYER = 60.0  # 높은 건물이 막는 공기층 두께(m). mix_height() 가 실측 악취에 맞춰 정하는 공기층 높이와 같은 크기로 둔다
LEAK = 0.02  # 공기가 지날 두께 비율이 이보다 작으면 막힌 칸으로 본다
SHUT = 1e-4  # 막힌 칸도 이만큼은 통한다고 둔다(0 이면 식을 풀 수 없다)


def climb_height(speed: float, period: str) -> float | None:
    """안정한 밤 공기가 제 힘으로 올라갈 수 있는 높이(m) = 풍속 ÷ 부력진동수(나눔 유선, Sheppard 식). 이보다 높은 산은 넘지 못하고 돌아간다. 낮과 강풍은 None."""
    if period != "night" or speed not in THETA_GRAD:
        return None
    return speed / math.sqrt(9.81 / 283 * THETA_GRAD[speed])


def floor_height(Z: np.ndarray) -> float:
    """배출원들이 있는 바닥의 땅 높이(m, 가운데 값). climb_height 는 이 높이에서 잰다."""
    s = np.array(SOURCES, float)
    return float(np.median(Z[np.clip(((s[:, 1] - Y0) / RES).astype(int), 0, NY - 1), np.clip(((s[:, 0] - X0) / RES).astype(int), 0, NX - 1)]))


def flow_around(k: np.ndarray, h: np.ndarray, dx: float) -> list:
    """공기가 사라지지 않게(질량 보존) 막힌 곳을 돌아가는 바람. k: 통하기 쉬운 정도, h: 공기가 지날 수 있는 두께 비율.
    div(k·grad φ) = 0 을 풀어 동쪽·북쪽으로 1m/s 부는 두 경우의 (동쪽 성분, 북쪽 성분)을 준다. 다른 풍향·풍속은 둘을 더하면 된다. 범위 가장자리는 고른 바람."""
    from scipy.sparse import coo_matrix
    from scipy.sparse.linalg import splu
    ny, nx = k.shape
    n, cell = ny * nx, np.arange(ny * nx).reshape(ny, nx)
    ke, kn = 2 * k[:, 1:] * k[:, :-1] / (k[:, 1:] + k[:, :-1]), 2 * k[1:] * k[:-1] / (k[1:] + k[:-1])
    r = np.r_[cell[:, :-1].ravel(), cell[:, 1:].ravel(), cell[:-1].ravel(), cell[1:].ravel()]
    c = np.r_[cell[:, 1:].ravel(), cell[:, :-1].ravel(), cell[1:].ravel(), cell[:-1].ravel()]
    v = np.r_[ke.ravel(), ke.ravel(), kn.ravel(), kn.ravel()]
    edge = np.ones((ny, nx), bool)
    edge[1:-1, 1:-1] = False
    diag = np.bincount(r, weights=v, minlength=n)
    diag[edge.ravel()] = 1
    ok = ~edge.ravel()[r]
    lu = splu(coo_matrix((np.r_[-v[ok], diag], (np.r_[r[ok], cell.ravel()], np.r_[c[ok], cell.ravel()])), shape=(n, n)).tocsc())
    gx, gy = np.meshgrid(np.arange(nx) * dx, np.arange(ny) * dx)
    out = []
    for g in (gx, gy):
        phi = lu.solve(np.where(edge, g, 0.0).ravel()).reshape(ny, nx)
        fx, fy = np.pad(ke * np.diff(phi, axis=1) / dx, ((0, 0), (1, 1)), "edge"), np.pad(kn * np.diff(phi, axis=0) / dx, ((1, 1), (0, 0)), "edge")
        out.append(((fx[:, 1:] + fx[:, :-1]) / 2 / h, (fy[1:] + fy[:-1]) / 2 / h))
    return out


_flow: dict = {}


def wind_field(H, Z, wind_from, speed, period, use_b, use_t):
    """산과 건물을 돌아가는 바람(U, V)과 막힌 칸. 40m 칸으로 푼다.
    - 건물: 빽빽할수록 느리고, 높은 건물 무리는 냄새가 섞이는 공기층(LAYER)을 그만큼 막아 옆으로 돌아간다.
    - 산(안정한 밤): climb_height 보다 높은 땅은 막힌다. 낮에는 공기가 위아래로 섞여 산을 넘는다고 본다."""
    up = climb_height(speed, period) if use_t else None
    k = (id(H), id(Z), up, bool(use_b))
    if k not in _flow:
        half = lambda a: a.reshape(NY // 2, 2, NX // 2, 2).mean((1, 3))  # noqa: E731
        slow, h, shut = np.ones((NY // 2, NX // 2)), np.ones((NY // 2, NX // 2)), np.zeros((NY // 2, NX // 2), bool)
        if use_b:
            h4 = half(H)
            slow = 1 - 0.55 * uniform_filter((h4 > 0).astype(float), size=5)
            h = np.clip(1 - gaussian_filter(h4, 1) / LAYER, LEAK, 1)
        if up:
            room = np.clip((floor_height(Z) + up - half(Z)) / up, 0, 1)
            shut = binary_closing(np.pad(room <= LEAK, 2), np.ones((3, 3)))[2:-2, 2:-2]  # 한 칸짜리 산비탈 틈은 메운다(입자가 갇힌다)
            h = np.where(shut, SHUT, h * np.maximum(room, LEAK))
        full = lambda a: np.repeat(np.repeat(a, 2, 0), 2, 1)  # noqa: E731
        _flow[k] = [tuple(full(a) for a in uv) for uv in flow_around(h * slow, h, 2 * RES)], full(shut)
    (east, north), shut = _flow[k]
    to = math.radians(wind_from + 180)
    a, b = speed * math.sin(to), speed * math.cos(to)
    U, V = a * east[0] + b * north[0], a * east[1] + b * north[1]
    cap = np.minimum(1, 2 * speed / np.maximum(np.hypot(U, V), 1e-9))  # 좁은 틈에서 지나치게 빨라지지 않게 2배까지
    return U * cap, V * cap, shut


def simulate(H, Z, wind_from, speed, period, use_b, use_t, dt=10.0):
    """한 조건(풍향·풍속·낮밤·건물·지형)의 한 시간 평균 농도장을 배출원 종류별로 돌려준다: (종류 수, ONY, ONX).
    난수는 조건마다 정해져 있어 어떤 순서로, 몇 개를 동시에 계산해도 같다."""
    rng = np.random.default_rng([int(wind_from), int(speed * 10), period == "night", int(use_b), int(use_t)])
    night = period == "night"
    U, V, shut = wind_field(H, Z, wind_from, speed, period, use_b, use_t)
    # 밤공기가 못 넘는 높이보다 위에 있는 배출원(산 위 매립장)의 냄새는 산에 막히지 않고 바람을 타고 넘어간다(나눔 유선 위쪽 공기).
    # 막힌 칸의 바람을 쓰면 산비탈은 빨리 지나고 산 아래 멈춘 공기에 쌓여, 매립장보다 먼 곳이 더 짙어진다
    Uo, Vo, _ = wind_field(H, Z, wind_from, speed, "day", use_b, use_t)
    if use_t and night and speed <= 2.5:        # 지형: 밤 배수류. 골짜기 크기의 경사만 본다(좁은 홈으로 모이면 실처럼 가는 줄기가 생긴다)
        gy, gx = np.gradient(gaussian_filter(Z, 5), RES)
        g = np.hypot(gx, gy) + 1e-9
        c = 0.35 * (1 - speed / 3.0)
        s = np.clip(g / 0.01, 0, 1)
        U, V = U - c * s * gx / g, V - c * s * gy / g

    dens = uniform_filter((H > 0).astype(float), size=9) if use_b else np.zeros((NY, NX))
    K = (0.6 if night else 4.0) * (1 + 2 * dens)   # 1분보다 짧은 난류의 확산(m²/s). 그보다 긴 흔들림은 아래 sv, tl
    sv, tl = MEANDER["sigma_v"][f"{period}_{speed}"], MEANDER["tl"][f"{period}_{speed}"]
    keep_v = math.exp(-dt / tl)
    tau = 5400.0 if night else 900.0                # 위로 빠져나가는 시간(s)
    decay = math.exp(-dt / tau)

    steps = int(min(450, 5000 / (max(speed, 0.5) * dt) + 60))  # 약풍이면 4,500초(75분)까지 따라간다
    px = np.empty(0); py = np.empty(0); pm = np.empty(0); pg = np.empty(0, int); pt = np.empty(0, int)  # pt: 내보낸 단계
    po = np.empty(0, bool)                          # po: 산 위에서 나와 산을 넘어가는 입자
    vx = np.empty(0); vy = np.empty(0)              # 입자마다 지금 쏠려 있는 흔들림 바람
    NGR = len(GROUPS)
    conc = np.zeros(NGR * NY * NX)
    per_step = 300  # 한 단계에 내보내는 입자 총수(배출원 수와 무관하게 계산량을 일정하게)
    src = np.array(SOURCES, float)
    tot = src[:, 2].sum()
    w = src[:, 2] / tot
    cell = lambda x, y: (np.clip(((y - Y0) / RES).astype(int), 0, NY - 1), np.clip(((x - X0) / RES).astype(int), 0, NX - 1))  # noqa: E731
    for it in range(steps):
        pick = rng.choice(len(src), size=per_step, p=w)  # 배출 세기에 비례해 배출원을 고른다
        px = np.concatenate([px, src[pick, 0] + rng.normal(0, 6, per_step)])
        py = np.concatenate([py, src[pick, 1] + rng.normal(0, 6, per_step)])
        pm = np.concatenate([pm, np.full(per_step, tot * PER / per_step)])  # 입자 하나 = 전체 세기 / 입자 수 → 세기 합에 비례. 농도 환산은 PER 개 기준
        pg = np.concatenate([pg, src[pick, 3].astype(int)])
        pt = np.concatenate([pt, np.full(per_step, it)])
        po = np.concatenate([po, shut[cell(src[pick, 0], src[pick, 1])]])
        vx, vy = np.concatenate([vx, rng.normal(0, sv, per_step)]), np.concatenate([vy, rng.normal(0, sv, per_step)])

        at = cell(px, py)
        sig = np.sqrt(2 * K[at] * dt)
        qx = px + (np.where(po, Uo[at], U[at]) + vx) * dt + rng.normal(0, 1, px.size) * sig
        qy = py + (np.where(po, Vo[at], V[at]) + vy) * dt + rng.normal(0, 1, py.size) * sig
        hit = shut[cell(qx, qy)] & ~shut[at] & ~po  # 막힌 산비탈에 부딪히면 비탈을 따라 미끄러지고 흔들림은 되튄다
        if hit.any():
            along_x, along_y = hit & ~shut[cell(qx, py)], hit & ~shut[cell(px, qy)]
            qx, qy = np.where(hit & ~along_x, px, qx), np.where(hit & (along_x | ~along_y), py, qy)
        vx = np.where(hit, -vx, vx) * keep_v + rng.normal(0, sv * math.sqrt(1 - keep_v ** 2), px.size)
        vy = np.where(hit, -vy, vy) * keep_v + rng.normal(0, sv * math.sqrt(1 - keep_v ** 2), px.size)

        # 건물 하나하나에 부딪힌 입자를 옆으로 돌리지는 않는다: 양옆이 다 막힌 건물 틈에 입자가 갇혀 쌓이면서 줄기가 끊기고 엉뚱한 곳에 점이 생겼다.
        # 높은 건물 무리를 돌아가는 것은 바람(wind_field)에 들어 있다
        keep = (qx > X0) & (qx < X1) & (qy > Y0) & (qy < Y1)  # 범위 밖으로 나간 입자는 버린다
        px, py, pm, pg, pt, po, vx, vy = qx[keep], qy[keep], pm[keep] * decay, pg[keep], pt[keep], po[keep], vx[keep], vy[keep]
        iy, ix = cell(px, py)
        # 계산을 0초부터 평균하면 a 단계 묵은 입자는 (steps - a)번만 쌓여 먼 곳일수록 덜 쌓인다(줄기가 끝에서 뚝 끊김).
        # 꾸준히 내뿜는 상태와 같아지게 steps/(steps - a)를 곱한다. 끝 무렵 몇 번 안 쌓인 입자가 튀지 않게 4배까지만
        age = it - pt
        conc += np.bincount(pg * (NY * NX) + iy * NX + ix, weights=pm * steps / np.maximum(steps - age, steps / 4), minlength=NGR * NY * NX)
    c = conc.reshape(NGR, NY, NX) / steps
    f = int(OUT_RES / RES)
    return c.reshape(NGR, ONY, f, ONX, f).mean(axis=(2, 4)).astype(np.float32)


def _start(H, Z, groups, sources):
    global GROUPS, SOURCES, _job
    GROUPS, SOURCES, _job = groups, sources, (H, Z)


def _one(combo):
    return combo, simulate(*_job, *combo)


def simulate_many(H, Z, combos, note="조건"):
    """여러 조건을 동시에 계산해 (조건, 농도장)을 차례로 준다. GROUPS·SOURCES 를 바꿔 둔 채 불러도 된다(계산하는 쪽에 넘긴다)."""
    from concurrent.futures import ProcessPoolExecutor
    t0 = time.time()
    with ProcessPoolExecutor(max(1, min(8, (os.cpu_count() or 2) - 2)), initializer=_start, initargs=(H, Z, GROUPS, SOURCES)) as ex:
        for i, got in enumerate(ex.map(_one, combos), 1):
            if i % 16 == 0 or i == len(combos):
                print(f"  {i}/{len(combos)} {note} ({time.time() - t0:.0f}초)", flush=True)
            yield got


# ---------------------------------------------------------------- 실행
def key(d, s, p, b, t):
    return f"d{d}_s{s}_{p}_b{b}_t{t}"


def conditions() -> list[tuple]:
    """계산할 조건: 8풍향 × 4풍속 × 낮밤, 모두 건물·지형 효과를 켠 것(화면과 예보가 쓰는 조건)."""
    return [(d, s, p, 1, 1) for d in DIRS for s in SPEEDS for p in PERIODS]


def rle(lv: np.ndarray) -> str:
    """단계 격자(0~5)를 '단계+개수(36진수)' 묶음으로 줄인다. 예: [0,0,0,2] → '03,21'. 화면에서 되돌린다."""
    flat = lv.ravel()
    cut = np.flatnonzero(np.diff(flat)) + 1
    starts = np.r_[0, cut]
    lens = np.diff(np.r_[starts, flat.size])
    return ",".join(f"{flat[s]}{np.base_repr(n, 36).lower()}" for s, n in zip(starts, lens))


def mix_height(raw: dict) -> tuple[float, dict]:
    """냄새가 섞이는 공기층 높이(m)를 대구시 2024 실측 복합악취 평균에 맞춰 정한다.

    염색산단만의 계산값(종류 0)을 실제 바람(AWS 846, 확산 조건으로 맞춘 것)이 나온 횟수로 평균해 '평소 농도'를 만들고,
    염색산단 안 칸들의 평균이 실측 발생지역 평균(SURVEY_OU["inside"], 4배)이 되는 높이를 찾는다. 농도는 높이에 반비례해 한 번에 풀린다.
    돌려주는 둘째 값: 그 높이에서 계산한 발생·경계(산단 밖 0~200m)·영향(산단 밖 200~2,000m) 평균 OU(실측과 견주는 검산용).
    """
    from collections import Counter
    from scipy.ndimage import distance_transform_edt
    import shapely
    from scripts.train_forecast_model import load_wind
    gx, gy = np.meshgrid(*G.grid(OUT_RES))
    inside = shapely.contains_xy(PARK, gx, gy) if PARK is not None else np.zeros((ONY, ONX), bool)
    dist = distance_transform_edt(~inside) * OUT_RES
    freq = Counter(key(w["dir"], w["speed"], w["period"], 1, 1) for w in load_wind())
    have = {k: n for k, n in freq.items() if k in raw}
    tot = sum(have.values())
    mean = sum(raw[k][GI["dye"]] * n for k, n in have.items()) / tot
    per1 = DYE_OER * 10.0 / (PER * RES * RES * 1.0)  # 높이 1m 일 때 1 계산값 = per1 OU
    h = float(mean[inside].mean()) * per1 / SURVEY_OU["inside"]
    ou = mean * per1 / h
    check = {"inside": float(ou[inside].mean()), "edge": float(ou[(dist > 0) & (dist <= 200)].mean()),
             "affected": float(ou[(dist > 200) & (dist <= 2000)].mean()), "hours": tot}
    return h, check


def night_factor(e: float) -> np.ndarray:
    """밤 배출 배율 e 를 종류별로: 산업단지 종류만 e, 처리 시설(하수·폐수·음식물)·매립장은 24시간 같다고 본다(가정)."""
    return np.array([e if g["night"] else 1.0 for g in GROUPS], np.float32)


def main():
    t0 = time.time()
    got = None if "--virtual" in sys.argv else real_night(next((a for a in sys.argv[1:] if a[:2] == "20"), None), "--asos" in sys.argv)
    if got:
        timeline, obs, tl_title, stn = got
        replay = True
        print(f"바람: 실측(기상청 {stn}) {tl_title}")
    else:
        timeline, obs, tl_title, stn, replay = TIMELINE, None, "오늘 14시 ~ 내일 9시", "", False
        print("바람: 가상 예보 (관측 파일 없음 또는 --virtual)")
    H, bldgs = build_city()
    Z = terrain()
    n_by = {g["id"]: sum(1 for s in SOURCES if s[3] == i) for i, g in enumerate(GROUPS)}
    print(f"지리: {GEO_LABEL} (원점 {CENTER_LATLON}, 범위 x {X0:,.0f}~{X1:,.0f} · y {Y0:,.0f}~{Y1:,.0f}m) · 건물 {len(bldgs):,}동 · 배출원 {n_by} · "
          f"동 구역 {len(ZONES)}곳 · 지형 {TERRAIN_LABEL[:20]}")

    raw = {}
    combos = conditions()
    if "--quick" in sys.argv:  # 시험 실행: 북서풍 약풍 밤 한 가지만
        combos = [(315, 1.0, "night", 1, 1)]
    for c, field in simulate_many(H, Z, combos):
        raw[key(*c)] = field

    # 조건(+밤 배출 가정)별 종류 합계 농도. 밤 배출 가정은 산업단지 종류에만 배율을 곱한다(다시 계산하지 않음).
    variants = {}
    for k, cg in raw.items():
        variants[k] = cg
        if "_night_" in k:
            for e in EMIT_NIGHT:
                variants[f"{k}_e{e}"] = cg * night_factor(e)[:, None, None]

    # 절대 단계: 계산값 → 악취 농도(OU) → 정해진 OU 기준으로 1~5단계(조건끼리, 날마다 같은 기준).
    hmix, reach = mix_height(raw)
    ou_per = DYE_OER * 10.0 / (PER * RES * RES * hmix)  # simulate(): 한 단계(10초)에 입자 PER(150)개, 입자 하나 = 세기 합, 20m 칸
    print(f"공기층 높이 {hmix:.1f}m (실측 발생지역 평균 4배에 맞춤, 바람 {reach['hours']}시간) · 1 계산값 = {ou_per:.3g} OU · "
          f"계산 평균: 발생 {reach['inside']:.2f} · 경계 {reach['edge']:.2f}(실측 3) · 영향 {reach['affected']:.2f}(실측 3) OU")

    def levels(c):
        ou = c * ou_per
        lv = np.digitize(ou, OU_EDGES) + 1
        lv[ou < OU_FLOOR] = 0
        return lv.astype(np.uint8)

    ZX, ZY = np.meshgrid(*G.grid(OUT_RES))
    zone_masks = {z["id"]: zone_mask(z, ZX, ZY) for z in ZONES}

    frames, zone_lv, zone_src = {}, {}, {}
    for k, cg in variants.items():
        c = cg.sum(0)
        lv = levels(c)
        frames[k] = rle(lv)
        zone_lv[k] = {zid: int(np.percentile(lv[m], 95)) for zid, m in zone_masks.items()}
        # 동네 냄새가 어느 종류에서 왔는지(%) — 동 안 농도 합 기준. 냄새가 거의 없으면(1단계 이하) 비운다.
        zs = {}
        for zid, m in zone_masks.items():
            if zone_lv[k][zid] < 2:
                continue
            part = cg[:, m].sum(1)
            zs[zid] = [int(round(v)) for v in part / max(part.sum(), 1e-30) * 100]
        zone_src[k] = zs

    f = int(OUT_RES / RES)
    zdown = Z.reshape(ONY, f, ONX, f).mean(axis=(1, 3))
    extra = {fa["group"] for fa in FACILITIES}
    data = {
        "meta": {
            "label": " · ".join(filter(None, [
                f"바람: 공개 데이터(기상청 {stn} 관측소, {tl_title})" if replay else "바람: 가상 예보",
                f"염색산단 배출원: 공개 데이터({DYE_LABEL})" if PARK is not None else "",
                ("산단 밖 배출원: 공개 데이터(브이월드 장소·주소 검색 — " + ", ".join(GROUPS[GI[e]]["label"] for e in sorted(extra)) +
                 ") · 서대구산단은 섬유 염색·가공 사업장 자리(대구시 대기배출시설 자료 2025년 7월), 제3산단은 산단 경계 안에 고르게 · 세기: 염색산단은 실측 악취배출총량(대구시 2024 실태조사 25,180 OU·10³·m³/min), 처리 시설은 부지경계선 복합악취 2015~2019년 측정 비율, "
                 "다른 산단은 주민 지역 조사 2012~2018년 비율로 그 값에 곱함 · 단계: 계산 농도 1·10·15·20 OU 기준(최소감지·악취방지법 배출허용기준)(공기층 높이는 대구시 2024 모델링 10배 영향 범위에 맞춤)") if PARK is not None else "",
                f"산단 구역: {PARK_SRC}" if PARK is not None else "",
                ("동 경계: 공개 데이터(행정동 " +
                 " · ".join(f"{gu} {sum(1 for z in ZONES if z['gu'] == gu)}곳" for gu in ZONE_GU) +
                 f", 동 넓이의 {ZONE_MIN_COVER:.0%} 이상이 계산 범위에 든 동만 · 바깥 경계는 브이월드 법정동 경계, "
                 "동끼리 나누는 선은 통계청 SGIS 행정동 경계를 가공한 admdongkor ver20261001(CC BY 4.0) · "
                 "경계는 근사라 실제 행정동 경계와 일부 구간에서 약 50m 다를 수 있음)") if PARK is not None else "",
                ("하천: 공개 데이터(브이월드 하천 면, 낙동강 물 면·금호강 하중도는 OpenStreetMap © OpenStreetMap contributors)" if WATER is not None else "금호강: 서구·북구 경계로 근사") if PARK is not None else "",
                f"지형: {TERRAIN_LABEL}" if PARK is not None else "", f"건물: {BLDG_LABEL}" if PARK is not None else "건물·지형·배출원·동 경계: 가상 샘플"])),
            "realGeo": PARK is not None,
            "realTerrain": TERRAIN_LABEL.startswith("공개"),
            "emitNight": EMIT_NIGHT,
            # 밤에 공기가 넘지 못하는 땅 높이(m). 화면 줄기(stem.js hillOpen)와 서버 예보(forecast.py carry)가 같은 높이를 쓴다
            "climb": {str(s): round(floor_height(Z) + climb_height(s, "night"), 1) for s in THETA_GRAD},
            "realBuildings": BLDG_LABEL.startswith("공개"),
            "defaultZone": DEFAULT_ZONE or ZONES[0]["id"],
            "replay": replay, "timelineTitle": tl_title,
            "model": "2D 라그랑지안 입자 모델 v1 (풍향·풍속·안정도·건물풍·지형 근사, CFD 아님)",
            # 화면 격자: 서·남 끝(x0, y0, m), 열 수 nx(서→동)·행 수 ny(남→북), 칸 크기 res(m). 칸 번호 = 행 * nx + 열, 행 0 = 남쪽.
            # center 는 로컬 좌표의 원점(위경도)이다. 범위의 가운데가 아니다(2026-12-13 서쪽·북쪽으로 넓힘).
            "x0": X0, "y0": Y0, "nx": ONX, "ny": ONY, "res": OUT_RES, "center": CENTER_LATLON, "rle": True,
            # 브라우저에서 내 위치(위경도) → 지도 좌표. 위치는 브라우저 안에서만 쓰고 어디에도 보내지 않는다.
            "geo": G.affine_for_browser(),
            "groups": [{"id": g["id"], "label": g["label"], "night": g["night"],
                        "weight": round(sum(s[2] for s in SOURCES if s[3] == i), 3)} for i, g in enumerate(GROUPS)],
            "generated": time.strftime("%Y-%m-%d %H:%M"),
        },
        "dirs": DIRS, "speeds": SPEEDS,
        "terrain": [round(float(v), 1) for v in zdown.ravel()],
        "riverY": 1150,
        "river": RIVER,
        "park": ([[round(x), round(y)] for x, y in max(getattr(PARK, "geoms", [PARK]), key=lambda q: q.area).exterior.coords]
                 if PARK is not None else None),
        "parks": PARKS_OUT,
        "water": WATER_OUT,
        "buildings": bldgs,
        "sources": [[x, y] for x, y, _, gi in SOURCES if GROUPS[gi]["id"] == "dye"],
        "facilities": FACILITIES,
        "seogu": SEOGU,
        "zones": ZONES,
        "timeline": [{"hour": h, "dir": d, "speed": s, "period": period_of(h),
                      **({"obs": obs[i]} if obs else {})} for i, (h, d, s) in enumerate(timeline)],
        "frames": frames,
        "zoneLevels": zone_lv,
        "zoneSources": zone_src,
    }
    if "--quick" in sys.argv:
        k = key(315, 1.0, "night", 1, 1)
        print("[시험] 4~5단계 칸:", int((levels(raw[k].sum(0)) >= 4).sum()), "· 종류별 질량 비율:",
              np.round(raw[k].sum((1, 2)) / raw[k].sum() * 100, 1), "· 동네:", {z["name"]: zone_lv[k][z["id"]] for z in ZONES})
        print(f"(시험 실행이라 data.js 는 저장하지 않음) 총 {time.time() - t0:.0f}초")
        return
    OUT.parent.mkdir(exist_ok=True)
    OUT.write_text("window.SUMGIL_DATA = " + json.dumps(data, ensure_ascii=False, separators=(",", ":")) + ";\n")

    # 검산용 요약: 밤 약풍 vs 낮 강풍
    def high(k):
        return int((levels(raw[k].sum(0)) >= 4).sum())
    print(f"\n[검산] 4~5단계 격자 수({OUT_RES:.0f}m 칸)")
    for k in ["d315_s0.5_night_b1_t1", "d315_s1.0_night_b1_t1", "d315_s5.0_day_b1_t1"]:
        print(f"  {k:<26} {high(k)}")
    print(f"\n[{'실측 바람' if replay else '가상 예보'}] {tl_title} 시각별 동네 단계 (건물·지형 반영)")
    for i, (h, d, s) in enumerate(timeline):
        zl = zone_lv[key(d, s, period_of(h), 1, 1)]
        o = f"(실측 {obs[i]['wd']:>3}° {obs[i]['ws']:>3}m/s) " if obs else ""
        print(f"  {h:02d}시 {o}{d:>3}° {s}m/s {period_of(h):<5} " + " ".join(f"{z['name']}:{zl[z['id']]}" for z in ZONES))
    print("\n[배출 가정 비교] 동네별 밤(17~07시) 최고 단계 / 4단계 이상 시간 수")
    nights = [(h, d, sp) for h, d, sp in timeline if period_of(h) == "night"]
    for e in [1.0] + EMIT_NIGHT:
        suf = "" if e == 1.0 else f"_e{e}"
        row = []
        for z in ZONES:
            lv = [zone_lv[key(d, sp, "night", 1, 1) + suf][z["id"]] for h, d, sp in nights]
            row.append(f"{z['name']}:{max(lv)}/{sum(v >= 4 for v in lv)}h")
        print(f"  밤 배출 {e:>3}배  " + " ".join(row))
    print("\n[냄새 원인 종류] 밤 시간 동네별 평균 비율(%) — " + " / ".join(g["label"] for g in GROUPS))
    for z in ZONES:
        sh = [zone_src[key(d, sp, "night", 1, 1)].get(z["id"]) for h, d, sp in nights]
        sh = [s for s in sh if s]
        if sh:
            print(f"  {z['name']:<6} " + " / ".join(f"{v:.0f}" for v in np.mean(sh, 0)))
    print(f"\n저장: {OUT.relative_to(ROOT)} ({OUT.stat().st_size / 1e6:.1f}MB), 총 {time.time() - t0:.0f}초")


if __name__ == "__main__":
    main()
