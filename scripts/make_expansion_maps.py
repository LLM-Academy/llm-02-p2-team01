"""발표용 확장 지도 세 장(전국 → 대구 → 서구)을 비스듬히 내려다본 3D 판 모양 PNG 로 만든다.
앞 지도에서 다음 지도의 땅(대구 → 숨길 예보 지역)을 판 위로 띄워 "들어가는" 흐름을 만든다.

- 전국: 시·도별 등록공장 수
- 대구: 구·군별 등록공장 수
- 서구(숨길 예보 동 22곳): 동별 냄새 예측 단계(배포 서버 /api/forecast 의 한 시각)

자료
- 경계: admdongkor ver20261001 (통계청 SGIS 행정동 경계 가공, CC BY 4.0, https://github.com/vuski/admdongkor).
  약 35MB 라 저장소에 넣지 않는다. 받아서 --admdong 으로 경로를 준다.
- 등록공장: data/raw/factories/한국산업단지공단_전국등록공장현황_등록공장현황자료 (2025-12-31 기준, 공공데이터포털 15105482).
  공장 주소의 첫 낱말(시·도)과 둘째 낱말(구·군)로 센다. 주소가 비었거나 시·도로 시작하지 않는 줄은 세지 않는다.
  2025년 자료의 전라남도·광주광역시는 2026년 경계(전남광주통합특별시)에 맞춰 합친다.
- 예보: --forecast 로 /api/forecast 응답(JSON) 파일을 준다. 각 동의 첫 시각 단계(risk)를 쓴다.

실행(저장소 맨 위에서):
  .venv/bin/python -X utf8 scripts/make_expansion_maps.py --admdong <admdong.geojson> --forecast <forecast.json> --out research/1215
"""
import argparse
import collections
import csv
import json
import math
from datetime import datetime, timedelta, timezone
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import Patch
from matplotlib.collections import PolyCollection
from matplotlib.colors import to_rgb
from shapely.geometry import shape
from shapely.geometry.polygon import orient
from shapely.ops import unary_union

ROOT = Path(__file__).resolve().parents[1]
FACTORY_CSV = ROOT / "data/raw/factories/한국산업단지공단_전국등록공장현황_등록공장현황자료/한국산업단지공단_전국등록공장현황_등록공장현황자료_20251231.csv"
DATA_JS = ROOT / "prototype/data/data.js"
KST = timezone(timedelta(hours=9))

plt.rcParams["font.family"] = "Apple SD Gothic Neo"
INK, MUTED, LINE, BG = "#1f2328", "#5b6570", "#ffffff", "#ffffff"
BLUES = ["#dbe9f6", "#a9cbe8", "#6aa3d4", "#2f73b3", "#14457a"]  # 한 가지 색, 옅게 → 짙게(많을수록 짙다)
LEVEL = {1: "#fce878", 2: "#f1a852", 3: "#e66024", 4: "#b12e30", 5: "#6d1a6a"}  # prototype/levels.css --l1~--l5
LEVEL_NAME = {1: "냄새 거의 없음", 2: "약함", 3: "보통", 4: "짙음", 5: "매우 짙음"}  # prototype/index.html LEVELS
LEVEL_INK = {1: INK, 2: INK, 3: INK, 4: "#ffffff", 5: "#ffffff"}
SIDO_MERGE = {"전라남도": "전남광주통합특별시", "광주광역시": "전남광주통합특별시", "강원도": "강원특별자치도", "전라북도": "전북특별자치도"}
SIDO_SHORT = {"서울특별시": "서울", "부산광역시": "부산", "대구광역시": "대구", "인천광역시": "인천", "대전광역시": "대전", "울산광역시": "울산",
              "세종특별자치시": "세종", "경기도": "경기", "강원특별자치도": "강원", "충청북도": "충북", "충청남도": "충남", "전북특별자치도": "전북",
              "전남광주통합특별시": "전남·광주", "경상북도": "경북", "경상남도": "경남", "제주특별자치도": "제주"}


def count_factories():
    sido, gu, skipped = collections.Counter(), collections.Counter(), 0
    with open(FACTORY_CSV, encoding="cp949", newline="") as f:
        r = csv.reader(f)
        next(r)
        for row in r:
            a = row[4].replace(",", " ").split()
            s = SIDO_MERGE.get(a[0], a[0]) if a else ""
            if s not in SIDO_SHORT:
                skipped += 1
                continue
            sido[s] += 1
            if s == "대구광역시" and len(a) > 1:
                gu[a[1]] += 1
    return sido, gu, skipped


def load_dongs(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))["features"]


def dissolve(features, key):
    groups = collections.defaultdict(list)
    for f in features:
        groups[key(f["properties"])].append(shape(f["geometry"]).buffer(0))
    return {k: unary_union(v) for k, v in groups.items()}


def polys(geom):
    return [orient(g, 1.0) for g in getattr(geom, "geoms", [geom]) if not g.is_empty]  # 바깥 고리 반시계 방향


def shade(color, k):
    r, g, b = to_rgb(color)
    return (r * k, g * k, b * k)


class View:
    """경위도 → 비스듬히 내려다본 화면 좌표. 남쪽에서 elev 각도로 본다. 높이 h 는 지도 세로 길이에 대한 비율이다."""

    def __init__(self, geoms, elev=52, tol=0.0):
        b = unary_union(list(geoms)).bounds
        self.lon0, self.lat0 = (b[0] + b[2]) / 2, (b[1] + b[3]) / 2
        self.k = math.cos(math.radians(self.lat0))
        self.s = math.sin(math.radians(elev))
        self.span = b[3] - b[1]
        self.tol = tol

    def xy(self, lon, lat, h=0.0):
        return (lon - self.lon0) * self.k, (lat - self.lat0) * self.s + h * self.span

    def ring(self, geom, min_area=0.0):
        g = geom.simplify(self.tol, preserve_topology=True) if self.tol else geom
        return [list(p.exterior.coords) for p in polys(g) if p.area >= min_area]


def slab(ax, view, regions, z0, z1, z, edge=LINE, lw=0.9, wall_min=0.0):
    """regions: [(geom, 윗면 색)] 을 z0~z1 두께 판으로 그린다. 남쪽(앞)을 보는 옆면만 먼 것부터 그리고 윗면을 덮는다.
    wall_min(도²)보다 작은 섬은 옆면 없이 윗면만 그린다(작은 섬 옆면이 가시처럼 보이지 않게)."""
    walls, wcol, tops, tcol = [], [], [], []
    for geom, color in regions:
        big = {tuple(r[0]) for r in view.ring(geom, wall_min)}
        for ring in view.ring(geom):
            tops.append([view.xy(x, y, z1) for x, y in ring])
            tcol.append(color)
            if tuple(ring[0]) not in big:
                continue
            for (ax0, ay0), (bx0, by0) in zip(ring, ring[1:]):
                if bx0 <= ax0:  # 반시계 고리에서 동쪽으로 가는 변만 남쪽을 본다
                    continue
                q = [view.xy(ax0, ay0, z0), view.xy(bx0, by0, z0), view.xy(bx0, by0, z1), view.xy(ax0, ay0, z1)]
                walls.append((max(ay0, by0), q))
                lit = 0.62 + 0.18 * (by0 - ay0) / (math.hypot(bx0 - ax0, by0 - ay0) or 1)  # 서쪽 빛: 북동으로 오르는 면이 밝다
                wcol.append(shade(color, lit))
    order = sorted(range(len(walls)), key=lambda i: -walls[i][0])
    ax.add_collection(PolyCollection([walls[i][1] for i in order], facecolors=[wcol[i] for i in order], edgecolors=[wcol[i] for i in order],
                                     linewidths=0.3, zorder=z))
    ax.add_collection(PolyCollection(tops, facecolors=tcol, edgecolors=edge, linewidths=lw, joinstyle="round", zorder=z + 0.5))
    return tops


def shadow(ax, view, geom, z_from, dx, dy, alpha, z):
    pts = [[(x + dx, y - dy) for x, y in (view.xy(px, py, z_from) for px, py in ring)] for ring in view.ring(geom)]
    ax.add_collection(PolyCollection(pts, facecolors=(0.1, 0.12, 0.15, alpha), edgecolors="none", zorder=z))


def setup(figsize, view, geoms, top=0.12):
    fig, ax = plt.subplots(figsize=figsize, dpi=200)
    fig.patch.set_facecolor(BG)
    ax.set_axis_off()
    ax.set_aspect(1)
    xs, ys = [], []
    for g in geoms:
        for ring in view.ring(g):
            for x, y in ring:
                sx, sy = view.xy(x, y)
                xs.append(sx); ys.append(sy)
    dx, dy = (max(xs) - min(xs)) * 0.04, (max(ys) - min(ys)) * 0.06
    ax.set_xlim(min(xs) - dx, max(xs) + dx)
    ax.set_ylim(min(ys) - dy - view.span * 0.06, max(ys) + dy + view.span * top)
    return fig, ax


def label(ax, view, p, h, text, ink, size, off=None, bold=False):
    x0, y0 = view.xy(p.x, p.y, h)
    kw = dict(fontsize=size, linespacing=1.15, fontweight="bold" if bold else "normal")
    if off is None:
        ax.text(x0, y0, text, ha="center", va="center", color=ink, zorder=20, **kw)
        return
    x, y = x0 + off[0] * view.k, y0 + off[1] * view.s
    ax.plot([x0, x], [y0, y], color=INK, lw=0.8, zorder=20)
    ax.plot([x0], [y0], "o", ms=2.6, color=INK, zorder=21)
    ax.text(x, y, text, ha="left" if off[0] > 0 else "right", va="center", color=INK, zorder=21,
            bbox=dict(boxstyle="round,pad=0.3", fc="#ffffff", ec="none", alpha=0.92), **kw)


def bin_of(v, edges):
    return sum(v >= e for e in edges)


def legend_bins(edges, unit):
    labels = [f"{edges[0]:,}{unit} 미만"]
    labels += [f"{a:,}~{b - 1:,}{unit}" for a, b in zip(edges, edges[1:])]
    labels.append(f"{edges[-1]:,}{unit} 이상")
    return [Patch(facecolor=c, edgecolor="none", label=t) for c, t in zip(BLUES, labels)]


def finish(fig, ax, title, sub, handles, legend_title, source, out, legend_at=("lower right", None)):
    fig.text(0.04, 0.965, title, fontsize=17, fontweight="bold", color=INK, va="top")
    fig.text(0.04, 0.925, sub, fontsize=10.5, color=MUTED, va="top")
    ax.legend(handles=handles, title=legend_title, loc=legend_at[0], bbox_to_anchor=legend_at[1], frameon=False, fontsize=9,
              title_fontsize=9.5, handlelength=1.4, handleheight=1.1, alignment="left")
    fig.text(0.04, 0.02, source, fontsize=7.5, color=MUTED, va="bottom")
    fig.subplots_adjust(left=0.02, right=0.8 if legend_at[0] == "center left" else 0.98, top=0.9, bottom=0.07)
    fig.savefig(out, facecolor=BG)
    plt.close(fig)
    print("저장:", out)


T, GAP = 0.026, 0.05     # 판 두께, 다음 지도 땅을 판 위로 띄우는 틈(지도 세로 길이 비율)
LIFT = GAP + T * 1.3     # 띄운 판 윗면 높이(판 윗면 기준)
POP = "#ffffff"           # 띄운 땅 윗면 색
SRC_B = "경계: admdongkor ver20261001(통계청 SGIS 행정동 경계 가공, CC BY 4.0)."
SRC_F = "출처: 한국산업단지공단 전국등록공장현황(2025-12-31 기준, 공공데이터포털)."


def pop(ax, view, geom, z):
    """다음 지도의 땅을 판 위로 띄운다: 판 위 그림자 → 띄운 판(흰 윗면, 짙은 테두리)."""
    shadow(ax, view, geom, T, view.span * 0.006, view.span * 0.004, 0.3, z)
    slab(ax, view, [(geom, POP)], T + GAP, T + LIFT, z + 1, edge=INK, lw=1.8)


def korea_map(dongs, sido_n, skipped, out):
    sidos = dissolve(dongs, lambda p: p["sidonm"])
    edges = [2000, 5000, 10000, 20000]
    view = View(sidos.values(), tol=0.004)
    fig, ax = setup((7, 8.4), view, sidos.values())
    land = unary_union(list(sidos.values()))
    shadow(ax, view, land, 0, view.span * 0.01, view.span * 0.012, 0.12, 1)
    slab(ax, view, [(g, BLUES[bin_of(sido_n.get(n, 0), edges)]) for n, g in sidos.items()], 0, T, 2, wall_min=0.02)
    pop(ax, view, sidos["대구광역시"], 10)
    out_of = {"서울특별시": (-0.9, 0.6), "인천광역시": (-0.8, -0.2), "세종특별자치시": (-0.9, 0.25), "대전광역시": (-0.85, -0.3),
              "울산광역시": (0.75, 0.3), "부산광역시": (0.7, -0.35), "경상북도": (1.25, 0.1)}
    for name, g in sidos.items():
        p = g.representative_point()
        n = sido_n.get(name, 0)
        if name == "대구광역시":
            label(ax, view, p, T + LIFT, f"대구\n{n:,}", INK, 8, (1.15, 0.9), bold=True)
            continue
        ink = "#ffffff" if bin_of(n, edges) >= 3 else INK
        label(ax, view, p, T, f"{SIDO_SHORT[name]}\n{n:,}", ink, 7.5, out_of.get(name))
    finish(fig, ax, "전국 시·도별 등록공장 수", "띄운 땅: 숨길이 예보하는 동이 있는 대구",
           legend_bins(edges, "곳"), "등록공장 수",
           f"{SRC_F} 주소로 셌고 시·도를 알 수 없는 {skipped:,}곳은 뺐어요.\n"
           f"전라남도·광주광역시는 2026년 경계(전남광주통합특별시)로 합쳤어요. {SRC_B}", out)


def service_area(dongs):
    """숨길 예보 동 22곳(서구 17 + 북구 하단 5). prototype/data/data.js 의 zones 와 같은 동이다."""
    s = DATA_JS.read_text(encoding="utf-8")
    zones = json.loads(s[s.index("{"):s.rindex("}") + 1])["zones"]
    names = {z["id"]: z["name"] for z in zones}
    by_code = collections.defaultdict(list)
    for f in dongs:
        by_code[f["properties"]["adm_cd2"][:8]].append(shape(f["geometry"]).buffer(0))
    geoms = {zid: unary_union(by_code[zid]) for zid in names if by_code.get(zid)}
    missing = sorted(set(names) - set(geoms))
    if missing:
        raise SystemExit(f"경계를 못 찾은 동: {missing}")
    return names, geoms


def daegu_map(dongs, gu_n, out):
    dg = [f for f in dongs if f["properties"]["sidonm"] == "대구광역시"]
    gus = dissolve(dg, lambda p: p["sggnm"])
    _, area = service_area(dongs)
    edges = [100, 500, 1500, 2500]
    view = View(gus.values(), tol=0.0008)
    fig, ax = setup((7, 8.4), view, gus.values())
    land = unary_union(list(gus.values()))
    shadow(ax, view, land, 0, view.span * 0.01, view.span * 0.012, 0.12, 1)
    slab(ax, view, [(g, BLUES[bin_of(gu_n.get(n, 0), edges)]) for n, g in gus.items()], 0, T, 2)
    zone = unary_union(list(area.values())).buffer(0.0003).buffer(-0.0003)
    pop(ax, view, zone, 10)
    out_of = {"서구": (-0.22, -0.03), "중구": (0.2, 0.03), "남구": (0.18, -0.07), "북구": (0.16, 0.09)}
    for name, g in gus.items():
        p = g.representative_point()
        n = gu_n.get(name, 0)
        ink = "#ffffff" if bin_of(n, edges) >= 3 else INK
        label(ax, view, p, T, f"{name}\n{n:,}곳", ink, 8.5, out_of.get(name))
    label(ax, view, zone.representative_point(), T + LIFT, "숨길 예보 지역", INK, 8.5, (-0.2, 0.12), bold=True)
    finish(fig, ax, "대구 구·군별 등록공장 수", "띄운 땅: 숨길 예보 지역(서구 17개 동 + 북구 하단 5개 동)",
           legend_bins(edges, "곳"), "등록공장 수",
           f"{SRC_F} 공장 주소의 구·군으로 셌어요.\n{SRC_B}", out)


def seogu_map(dongs, forecast, out):
    names, geoms = service_area(dongs)
    fc = json.loads(Path(forecast).read_text(encoding="utf-8"))
    first = {z["zone_id"]: z["hours"][0] for z in fc["zones"] if z["hours"]}
    at = datetime.fromisoformat(next(iter(first.values()))["target_at"]).astimezone(KST)
    view = View(geoms.values(), elev=50)
    fig, ax = setup((9.4, 7.6), view, geoms.values(), top=0.2)
    land = unary_union(list(geoms.values()))
    shadow(ax, view, land, 0, view.span * 0.012, view.span * 0.014, 0.14, 1)
    STEP = 0.022  # 단계가 하나 오를 때마다 판을 이만큼 더 띄운다
    lv_of = {zid: first.get(zid, {}).get("risk") for zid in geoms}
    col = {z: LEVEL.get(v, "#9aa5ad") for z, v in lv_of.items()}
    slab(ax, view, [(geoms[z], col[z]) for z in geoms], 0, T, 2, lw=1.2)  # 바탕 판(모든 동 같은 두께)
    for lv in sorted({v for v in lv_of.values() if v and v > 1}):  # 2단계부터 바탕 판 위에 한 칸씩 쌓는다(낮은 것부터)
        group = [(geoms[z], col[z]) for z, v in lv_of.items() if v and v >= lv]
        slab(ax, view, group, T + STEP * (lv - 2), T + STEP * (lv - 1), 2 + lv * 2, lw=1.2)
    for zid, g in geoms.items():
        lv = lv_of[zid] or 0
        label(ax, view, g.representative_point(), T + STEP * max(0, lv - 1), names[zid], LEVEL_INK.get(lv, INK), 7.5)
    handles = [Patch(facecolor=LEVEL[k], edgecolor="none", label=f"{k}단계 {LEVEL_NAME[k]}") for k in range(1, 6)]
    finish(fig, ax, "숨길 예보 지역 동별 냄새 예측 단계",
           f"{at:%Y-%m-%d %H}시 예측 · 단계가 높을수록 판이 높아요 · 위쪽 관문·노원·침산1·침산3·고성동은 북구 하단",
           handles, "냄새 단계(예측)",
           "출처: 숨길 예보 서버(/api/forecast). 센서가 있는 동 5곳은 학습 모델, 나머지는 확산 계산 단계예요. "
           f"센서 자료 출처: 대구광역시 서구청 대기정보시스템.\n{SRC_B}",
           out, legend_at=("center left", (1.0, 0.3)))
    return at, collections.Counter(lv_of.values())


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--admdong", required=True)
    ap.add_argument("--forecast", required=True)
    ap.add_argument("--out", default="research/1215")
    a = ap.parse_args()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    dongs = load_dongs(a.admdong)
    sido_n, gu_n, skipped = count_factories()
    print("시·도:", dict(sido_n.most_common()), "뺀 줄:", skipped)
    print("대구 구·군:", dict(gu_n.most_common()))
    korea_map(dongs, sido_n, skipped, out / "1215_expansion_map_korea.png")
    daegu_map(dongs, gu_n, out / "1215_expansion_map_daegu.png")
    at, lv = seogu_map(dongs, a.forecast, out / "1215_expansion_map_seogu.png")
    print("서구 예측 시각:", at, "단계별 동 수:", dict(lv))


if __name__ == "__main__":
    main()
