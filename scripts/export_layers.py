"""도로·녹지 원자료 → 3D 지도 바닥에 깔 화면용 자료(prototype/data/layers.js).

실행: .venv/bin/python scripts/export_layers.py        (원자료는 scripts/fetch_layers.py·fetch_map_tile.py 로 칸마다 먼저 받는다)
결과: prototype/data/layers.js   window.SUMGIL_LAYERS = { meta, roads, bridges, roadNames, parks, green }

확산 계산(odor_model_v1.py, 약 2분)과 따로 둔 까닭: 바닥 그림만 바꿀 때 확산을 다시 계산하지 않으려는 것이다.
좌표는 모델과 같은 지도 좌표(geo_local.py, m, x = 동, y = 북)이고 1m 로 반올림한다.
원자료는 칸(geo_local.RAW_PARTS)마다 따로 받아 두었다. 칸마다 자기 칸 안으로 잘라 만든 뒤 이어 붙인다(build_all).
그래서 칸 경계를 지나는 길·공원은 경계에서 두 토막으로 나뉜다.

roads  [[폭, 차로, x0, y0, x1, y1, ...], ...]   폭(m)과 차로 수는 도로중심선 자료에 적힌 값이다(road_shape). 일방통행이면 차로 수가 음수다.
                                             골목길까지 다 들어 있다. 멀리서 어느 폭까지 그릴지는 화면(index.html)이 정한다.
                                             아래 bridges 에 든 구간은 여기서 뺀다(같은 길을 바닥과 다리에 두 번 그리지 않게).
bridges  [[폭, 덧너비, x0, y0, ...], ...]    강·하천을 건너는 다리. 화면이 바닥에서 띄워 3D로 세운다. 고르는 기준은 split_bridges 참고.
                                             폭(m)은 자료의 도로 폭, 덧너비(m)는 상행·하행 두 선을 한 다리로 합쳤을 때 두 선 사이 거리다(한 선이면 0). 화면은 둘을 더한다.
roadNames  [[이름, 등급, x0, y0, x1, y1, ...], ...]   가까이 볼 때 길 위에 쓸 도로 이름(표준노드링크). 등급은 ROAD_CLASS 의 번호이고 이름표 크기를 고를 때만 쓴다.
                                             이름 없는 길과 NAME_MIN_M 보다 짧은 토막은 뺀다.
parks  [[[x0, y0, ...], [구멍...]], ...]     도시계획 공원·녹지 가운데 다 만들었거나 일부 만든 곳(exc_nam 이 PARK_DONE 에 든 것).
                                             계획만 있는 곳('미집행')은 뺀다. 일부 만든 곳은 계획 구역 전체가 칠해진다.
green  [[[x0, y0, ...], [구멍...]], ...]     숲·덤불·풀밭(ESA WorldCover 2021 10m 토지피복, scripts/land_cover.py).
                                              전에는 녹지지역(용도지역)이었으나 매립장·둔치·논밭까지 덮어 바꿨다.

데이터 라벨: 공개 데이터(브이월드). 도로 선·폭·차로 수는 국토지리정보원 연속수치지형도 도로중심선(1:5,000)이다.
그 자료 설명서(전국 연속수치지형도 데이터베이스설계서 5.1.1, 수치지형도 지형·지물 속성목록)에 따르면 도로 폭은 '도로경계석의 외측 끝,
경계석이 없을 경우는 노견의 끝'까지이고 차로 수는 '양방향 차선수의 합'이다. 소로(오솔길)는 폭을 재지 않고 1.5m 로 통일해 적은 값이다.
다리는 표준노드링크의 '교량' 표시와 하천 면을 겹쳐 고른 것(계산)이고 폭은 도로중심선 값이다. 다리 이름·높이 자료는 없다.
화면에 세우는 다리 높이와 모양은 index.html 이 정한 가정값이다.
"""
import json
import math
import sys
import time
from collections import defaultdict
from pathlib import Path

import shapely
from shapely.geometry import box, shape
from shapely.ops import linemerge, unary_union

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data" / "raw" / "layers"
RIVERS = ROOT / "data" / "raw" / "boundary" / "rivers_bbox.json"  # 하천 면(브이월드 LT_C_WKMSTRM, 낙동강은 river_water.py 가 OpenStreetMap 물 면으로 바꾼다). 확산 모델이 물을 그릴 때 쓰는 것과 같은 면
OUT = ROOT / "prototype" / "data" / "layers.js"
sys.path.insert(0, str(ROOT / "scripts"))
import geo_local as G  # noqa: E402
import land_cover  # noqa: E402
import river_water  # noqa: E402

DOMAIN = box(*G.box())

# 도로 이름표의 등급(이름표 크기를 고르는 기준). 표준노드링크의 도로 종류와 제한속도로 나눈다. 도로 굵기에는 쓰지 않는다(굵기는 road_shape 의 폭).
ROAD_CLASS = ["고속도로·도시고속도로", "국도·큰길(제한속도 시속 60km 이상)", "시내 길(시속 50km)", "동네 길(시속 40km 이하)"]
PARK_DONE = ("집행완료", "부분집행")
GREEN_KINDS = ("공원", "녹지")  # green_facility 의 lcl_nam. 광장·공공공지는 풀밭이 아니라서 뺀다.

ONE_WAY = "ITH001"  # 도로중심선의 일방통행 코드(onsd). ITH002 는 양방통행

# 다리 고르기. 다리 표시('교량', rd_type_h)는 표준노드링크에만 있어 다리는 그 자료와 하천 면으로 고르고(split_bridges),
# 폭은 그 다리를 따라가는 도로중심선의 값으로 바꾼다(fit_bridges). 다리 이름·높이 자료는 없다.
BRIDGE_TYPE = "교량"
BRIDGE_WET_MIN_M = 1.0   # '교량' 표시가 있는 링크라도 물에 이만큼은 닿아야 강 다리로 본다(땅 위 고가는 바닥 도로로 둔다)
CROSS_MIN_M = 15.0       # 표시가 없는 길은 물 위를 이만큼 넘게 지나고,
CROSS_DEPTH_M = 4.0      #   물가에서 이만큼 넘게 들어가며,
CROSS_RATIO = 5.0        #   물 위 길이가 '물가에서 들어간 깊이'의 이 배수 이하일 때만 건너는 길로 본다(물길을 따라가는 길은 뺀다)
BRIDGE_PAD_M = 15.0      # 건너는 토막은 물가 밖으로 이만큼 더 이어 다리 끝이 둑 위에 놓이게 한다
BRIDGE_MIN_M = 30.0      # 이보다 짧은 선은 다리로 세우지 않고 바닥 도로로 둔다
BRIDGE_PAIR_M = 25.0     # 상행·하행처럼 이 거리 안에서 나란히 가는 두 선은 가운데 선 하나로 합친다(한 다리를 두 번 세우지 않게)
BRIDGE_PAIR_SHARE = 0.85  # 두 선이 서로 이 비율 이상 겹쳐 갈 때만 나란한 선으로 본다
BRIDGE_MATCH_M = 6.0     # 다리 선에서 (덧너비 절반 + 이 거리) 안을 같이 가는 도로중심선을 그 다리의 찻길로 본다(두 자료의 선이 몇 m 어긋나 있다).
                         # 더 넓히면 다리 옆 둔치 길까지 섞여 폭이 작아진다
BRIDGE_ALONG = 0.7       # 도로중심선 토막의 양 끝이 다리 선을 따라 토막 길이의 이 비율 이상 나아가면 '같이 가는' 토막이다(가로지르는 길은 아니다)
BRIDGE_TWO_M = 6.0       # 같이 가는 도로중심선들이 다리 선 좌우로 이만큼 넘게 벌어져 있으면 상행·하행 두 선으로 보고 그 벌어진 거리를 덧너비로 쓴다
BRIDGE_FOLD_DEG = 60.0   # 이어 붙인 선이 한 점에서 이보다 크게 꺾이면 거기서 끊는다(갈라지는 램프가 본선과 한 선으로 접혀 붙는 것을 막는다)


def road_class(p: dict) -> int:
    """도로 링크 속성 → 등급 번호(0 = 가장 큰 길)."""
    rank, spd = p.get("rd_rank_h") or "", int(p.get("max_spd") or 0)
    if "고속" in rank:
        return 0
    if rank == "일반국도" or spd >= 60:
        return 1
    return 2 if spd >= 50 else 3


def road_shape(p: dict) -> tuple[int, int] | None:
    """도로중심선 속성 → (도로 폭 m, 차로 수). 자료에 적힌 값을 1m 로 반올림만 한다. 일방통행이면 차로 수를 음수로 돌려준다.

    폭이 적혀 있지 않은 구간은 None 이다(지어내지 않고 뺀다).
    """
    try:
        w, n = float(p.get("rvwd") or 0), int(float(p.get("rdln") or 0))
    except ValueError:
        return None
    if w <= 0:
        return None
    return max(1, int(w + 0.5)), -n if p.get("onsd") == ONE_WAY else n


def flat(coords) -> list[int]:
    """좌표열 → [x0, y0, x1, y1, ...] (1m 반올림, 바로 이어지는 같은 점은 한 번만)."""
    out: list[int] = []
    for x, y in coords:
        q = (round(x), round(y))
        if len(out) < 2 or (out[-2], out[-1]) != q:
            out += q
    return out


def load(name: str, raw: Path = RAW) -> list[dict]:
    path = raw / name
    if not path.exists():
        raise SystemExit(f"{path.relative_to(ROOT)} 가 없습니다. 먼저 scripts/fetch_layers.py 를 실행하세요.")
    return json.loads(path.read_text())["features"]


def local(feature: dict, domain=DOMAIN):
    """원자료 도형(위경도) → 지도 좌표 도형. 범위(domain, 기본은 계산 범위) 밖은 잘라 낸다."""
    return G.geom_to_local(shape(feature["geometry"])).intersection(domain)


def lines_of(g) -> list:
    """도형에서 선(LineString)만 꺼낸다. 점이나 빈 도형은 버린다."""
    if g is None or g.is_empty:
        return []
    if g.geom_type == "LineString":
        return [g]
    return [ln for part in getattr(g, "geoms", []) for ln in lines_of(part)]


def merge_lines(geoms: list, tol: float) -> list:
    """선 여러 개를 이어 붙이고 tol(m) 안쪽 굴곡을 편다."""
    u = unary_union(geoms)
    merged = linemerge(u) if u.geom_type == "MultiLineString" else u  # 한 토막뿐이면 이을 것이 없다
    return lines_of(merged.simplify(tol))


def load_water(rivers: Path = RIVERS, domain=DOMAIN):
    """하천 면(지도 좌표, 범위 안). 파일이 없으면 None 이고, 그러면 다리를 고르지 않는다."""
    if not rivers.exists():
        return None
    ws = [G.geom_to_local(shape(f["geometry"])).buffer(0).intersection(domain) for f in river_water.features(rivers)]
    ws = [w for w in ws if not w.is_empty]
    return unary_union(ws) if ws else None


def crossing_parts(g, water, wet) -> list:
    """'교량' 표시가 없는 길 g 에서 물을 가로지르는 토막들. wet 은 물가 밖 BRIDGE_PAD_M 까지 넓힌 물 면이다.

    물길을 따라 물 면 가장자리를 길게 스치는 길(강변 도로, 복개 하천 위 도로)은 물 위 길이에 견줘 물가에서 얕게만 들어가므로 뺀다.
    """
    out = []
    for piece in lines_of(g.intersection(wet)):
        over = lines_of(piece.intersection(water))
        wet_len = sum(ln.length for ln in over)
        if wet_len < CROSS_MIN_M:
            continue
        pts = [ln.interpolate(i / 8, normalized=True) for ln in over for i in range(9)]
        depth = float(shapely.distance(water.boundary, pts).max())
        if depth >= CROSS_DEPTH_M and wet_len <= CROSS_RATIO * depth:
            out.append(piece)
    return out


def split_at_folds(line, max_turn_deg: float = BRIDGE_FOLD_DEG) -> list:
    """선이 한 점에서 max_turn_deg 넘게 꺾이면 그 점에서 끊어 여러 선으로 돌려준다."""
    cs, out, start, limit = list(line.coords), [], 0, math.cos(math.radians(max_turn_deg))
    for i in range(1, len(cs) - 1):
        ax, ay = cs[i][0] - cs[i - 1][0], cs[i][1] - cs[i - 1][1]
        bx, by = cs[i + 1][0] - cs[i][0], cs[i + 1][1] - cs[i][1]
        na, nb = math.hypot(ax, ay), math.hypot(bx, by)
        if na and nb and (ax * bx + ay * by) / (na * nb) < limit:
            out.append(shapely.LineString(cs[start:i + 1]))
            start = i
    out.append(shapely.LineString(cs[start:]))
    return out


def pair_up(lines: list[tuple[int, object]]) -> list[tuple[int, object, float]]:
    """나란히 가는 두 선(상행·하행)을 가운데 선 하나로 합친다. [(등급, 선)] → [(등급, 선, 덧너비 m)].

    덧너비는 두 선 사이 평균 거리다. 등급은 둘 가운데 큰 길 것을 쓴다.
    긴 다리 곁을 처음부터 끝까지 따라가는 짧은 선(본선에서 갈라지는 램프, 한 쌍에 겹치는 셋째 선)은 그 다리에 든 것으로 보고 버린다.
    """
    def share(a, b) -> float:  # a 가운데 b 와 BRIDGE_PAIR_M 안에서 같이 가는 비율
        return a.intersection(b.buffer(BRIDGE_PAIR_M)).length / a.length

    left = sorted(lines, key=lambda t: (-t[1].length, t[0], t[1].coords[0]))  # 긴 것부터
    out = []
    while left:
        k, a = left.pop(0)
        j = next((i for i, (_, b) in enumerate(left)
                  if share(a, b) >= BRIDGE_PAIR_SHARE and share(b, a) >= BRIDGE_PAIR_SHARE), None)
        if j is None:
            left = [(kc, c) for kc, c in left if share(c, a) < BRIDGE_PAIR_SHARE]
            out.append((k, a, 0.0))
            continue
        kb, b = left.pop(j)
        n = max(2, int(a.length // 10) + 1)
        mids, gaps = [], []
        for i in range(n):
            pa = a.interpolate(i / (n - 1), normalized=True)
            pb = b.interpolate(b.project(pa))
            mids.append(((pa.x + pb.x) / 2, (pa.y + pb.y) / 2))
            gaps.append(pa.distance(pb))
        mid = shapely.LineString(mids).simplify(1.0)
        left = [(kc, c) for kc, c in left if share(c, mid) < BRIDGE_PAIR_SHARE]
        out.append((min(k, kb), mid, sum(gaps) / len(gaps)))
    return sorted(out, key=lambda t: (t[0], t[1].coords[0]))


def split_bridges(items: list[tuple[dict, object]], water) -> tuple[list[tuple[int, object, float]], list[tuple[int, object]]]:
    """도로 링크를 (다리, 바닥 도로)로 나눈다. items 는 [(링크 속성, 지도 좌표 도형), ...].

    다리로 보는 것
    1. '교량' 표시가 있고 물 위를 BRIDGE_WET_MIN_M 넘게 지나는 링크는 링크 전체.
    2. 표시가 없어도 물을 가로지르는 토막(crossing_parts). 다리 링크가 물 한가운데서 끝나 옆 링크가 나머지를 건너는 곳을 메운다.
    돌려주는 값은 ([(등급, 선, 덧너비 m)], [(등급, 도형)]). 다리 선은 등급별로 이어 붙인 뒤 나란한 두 선을 하나로 합친 것이다(pair_up).
    덧너비는 1m 로 반올림한다.
    """
    flat_roads, cand = [], defaultdict(list)
    wet = water.buffer(BRIDGE_PAD_M) if water is not None else None
    for p, g in items:
        if g.is_empty:
            continue
        k = road_class(p)
        if water is None:
            flat_roads.append((k, g))
        elif p.get("rd_type_h") == BRIDGE_TYPE:
            if g.intersection(water).length >= BRIDGE_WET_MIN_M:
                cand[k].append(g)
            else:
                flat_roads.append((k, g))
        else:
            parts = crossing_parts(g, water, wet)
            cand[k] += parts
            rest = g.difference(unary_union(parts).buffer(0.5)) if parts else g
            if not rest.is_empty:
                flat_roads.append((k, rest))
    lines = []
    for k in sorted(cand):
        for ln in (part for merged in merge_lines(cand[k], 2.0) for part in split_at_folds(merged)):
            (lines if ln.length >= BRIDGE_MIN_M else flat_roads).append((k, ln))
    # 램프를 버리고 나면 한 점에서 두 선만 만나는 곳이 생긴다. 그런 곳은 한 다리로 다시 잇는다(등급과 덧너비가 같은 것끼리).
    groups = defaultdict(list)
    for k, ln, extra in pair_up(lines):
        groups[(k, round(extra))].append(ln)
    bridges = []
    for (k, extra), lns in groups.items():
        joined = lines_of(linemerge(shapely.MultiLineString(lns))) if len(lns) > 1 else lns  # 끝점이 같은 선만 잇는다(엇갈리는 선은 자르지 않는다)
        bridges += [(k, part, float(extra)) for ln in joined for part in split_at_folds(ln)]
    return sorted(bridges, key=lambda t: (t[0], t[1].coords[0])), flat_roads


def fit_bridges(bridges: list[tuple[int, object, float]], center: list[tuple[tuple[int, int], object]]):
    """표준노드링크로 고른 다리에 도로중심선의 폭을 입히고, 도로중심선에서 다리 구간을 뺀다.

    bridges [(등급, 선, 덧너비)], center [((폭, 차로 수), 지도 좌표 도형)]
    → ([((폭, 차로 수), 선, 덧너비)], 바닥 도로 [((폭, 차로 수), 도형)], 폭을 찾지 못해 뺀 다리 수)
    폭은 그 다리를 따라가는 도로중심선 토막들의 폭을 길이로 가중 평균한 값이다. 덧너비는 그 토막들이 좌우로 벌어진 거리(한 선이면 0)다.
    따라가는 도로중심선이 없는 다리는 폭을 알 수 없어 뺀다(지어내지 않는다).
    """
    geoms = [g for _, g in center]
    tree = shapely.STRtree(geoms)
    cuts, out, lost = defaultdict(list), [], 0
    for _, line, extra in bridges:
        zone = line.buffer(extra / 2 + BRIDGE_MATCH_M, cap_style="flat")  # 다리 양 끝 밖으로는 넓히지 않는다(이어지는 길까지 재지 않게)
        found = []  # (폭, 차로 수, 길이, 다리 선 왼쪽 +, 오른쪽 - 거리)
        for i in tree.query(zone):
            for piece in lines_of(geoms[i].intersection(zone)):
                a, b = line.project(shapely.Point(piece.coords[0])), line.project(shapely.Point(piece.coords[-1]))
                if piece.length < 1.0 or abs(b - a) < BRIDGE_ALONG * piece.length:
                    continue
                mid = piece.interpolate(0.5, normalized=True)
                at = line.project(mid)
                p0, p1 = line.interpolate(max(0.0, at - 1)), line.interpolate(min(line.length, at + 1))
                side = (p1.x - p0.x) * (mid.y - p0.y) - (p1.y - p0.y) * (mid.x - p0.x)
                found.append((*center[i][0], piece.length, math.copysign(mid.distance(line), side)))
                cuts[i].append(piece)
        total = sum(f[2] for f in found)
        if not total:
            lost += 1
            continue
        width = int(sum(f[0] * f[2] for f in found) / total + 0.5)
        long_ones = [f for f in found if f[2] >= BRIDGE_MIN_M] or found
        spread = max(f[3] for f in long_ones) - min(f[3] for f in long_ones)
        lanes = max(abs(f[1]) for f in found) if spread < BRIDGE_TWO_M else max((abs(f[1]) for f in found if f[3] >= 0), default=0) + max((abs(f[1]) for f in found if f[3] < 0), default=0)
        out.append(((width, lanes), line, spread if spread >= BRIDGE_TWO_M else 0.0))
    flat_roads = []
    for i, (k, g) in enumerate(center):
        rest = g.difference(unary_union(cuts[i]).buffer(0.5)) if i in cuts else g
        if not rest.is_empty:
            flat_roads.append((k, rest))
    return sorted(out, key=lambda t: (t[0], t[1].coords[0])), flat_roads, lost


def roads_out(items: list[tuple[int, object]]) -> list[list[int]]:
    """[(등급, 지도 좌표 도형), ...] → [[등급, x0, y0, ...], ...]. 등급이 (폭, 차로 수)면 [[폭, 차로, x0, y0, ...], ...]."""
    by_class = defaultdict(list)
    for k, g in items:
        if not g.is_empty:
            by_class[k].append(g)
    out = []
    for k in sorted(by_class):
        # 같은 등급끼리 이어 붙여 선 개수를 줄이고, 2m 안쪽 굴곡은 편다(화면 한 점이 약 2~4m).
        for line in merge_lines(by_class[k], 2.0):
            pts = flat(line.coords)
            if len(pts) >= 4:
                out.append([*k, *pts] if isinstance(k, tuple) else [k, *pts])
    return out


def bridges_out(bridges: list[tuple[int, object, float]]) -> list[list[int]]:
    """[(등급, 선, 덧너비), ...] → [[등급, 덧너비, x0, y0, ...], ...]. 등급이 (폭, 차로 수)면 폭을 쓴다."""
    return [[k[0] if isinstance(k, tuple) else k, round(extra), *pts] for k, ln, extra in bridges if len(pts := flat(ln.coords)) >= 4]


NAME_MIN_M = 60.0  # 이보다 짧은 토막에는 이름을 쓸 자리가 없다


def road_names_out(feats: list[dict], domain=DOMAIN) -> list[list]:
    """이름이 같은 도로 링크를 이어 붙여 [이름, 등급, x0, y0, ...] 로. 등급은 그 이름의 링크 가운데 가장 큰 길."""
    by_name = defaultdict(list)
    cls = {}
    for f in feats:
        name = (f["properties"].get("road_name") or "").strip()
        g = local(f, domain)
        if not name or name == "-" or g.is_empty:
            continue
        by_name[name].append(g)
        cls[name] = min(cls.get(name, 9), road_class(f["properties"]))
    out = []
    for name in sorted(by_name):
        u = unary_union(by_name[name])
        merged = (linemerge(u) if u.geom_type == "MultiLineString" else u).simplify(4.0)  # 한 토막뿐이면 이을 것이 없다
        for line in getattr(merged, "geoms", [merged]):
            pts = flat(line.coords)
            if len(pts) >= 4 and line.length >= NAME_MIN_M:
                out.append([name, cls[name], *pts])
    return out


def polys_out(geoms: list, tol: float, min_area: float) -> list[list[list[int]]]:
    """면 여러 개 → 겹친 곳을 합친 [[바깥 고리, 구멍, ...], ...]."""
    u = unary_union([shapely.make_valid(g).buffer(0) for g in geoms if not g.is_empty]).simplify(tol)
    out = []
    for p in getattr(u, "geoms", [u]):
        if p.geom_type != "Polygon" or p.area < min_area:
            continue
        rings = [flat(p.exterior.coords)] + [flat(h.coords) for h in p.interiors if shapely.Polygon(h).area >= min_area]
        out.append(rings)
    return out


def build(raw: Path = RAW, domain=DOMAIN, rivers: Path = RIVERS) -> dict:
    """raw 폴더의 원자료를 domain(지도 좌표 상자)으로 잘라 화면용 자료로. 칸 하나 몫이다(build_all 이 칸마다 부른다)."""
    road_feats, fac = load("roads_moctlink.json", raw), load("green_facility.json", raw)
    center = load("roads_centerline.json", raw)
    shaped = [(k, g) for k, g in ((road_shape(f["properties"]), local(f, domain)) for f in center) if k is not None and not g.is_empty]
    no_width = sum(1 for f in center if road_shape(f["properties"]) is None)
    picked, _ = split_bridges([(f["properties"], local(f, domain)) for f in road_feats], load_water(rivers, domain))
    bridges, flat_roads, lost = fit_bridges(picked, shaped)
    roads = roads_out(flat_roads)
    done = [f for f in fac if f["properties"].get("exc_nam") in PARK_DONE and f["properties"].get("lcl_nam") in GREEN_KINDS]
    parks = polys_out([local(f, domain) for f in done], tol=1.5, min_area=100.0)
    green = polys_out(land_cover.green_polys(domain), tol=6.0, min_area=600.0)  # 10m 점 6개(600㎡)보다 작은 조각은 뺀다(파일 크기)
    return {
        "meta": {
            "label": "도로 선·폭·차로 수: 공개 데이터(브이월드, 국토지리정보원 연속수치지형도 도로중심선 1:5,000) · "
                     "도로 이름: 공개 데이터(브이월드 국가교통정보 표준노드링크) · "
                     "다리: 표준노드링크의 교량 표시와 하천 면(브이월드, 낙동강은 OpenStreetMap)을 겹쳐 고름, 폭은 도로중심선 값, 높이·모양은 가정 · "
                     "공원: 공개 데이터(브이월드 도시계획 공간시설, 다 만들었거나 일부 만든 곳) · "
                     + land_cover.LABEL,
            "roadClass": ROAD_CLASS, "roadCols": ["폭(m)", "차로 수(일방통행이면 음수)"], "roadsNoWidth": no_width, "bridgesNoWidth": lost,
            "parksUsed": len(done), "parksRaw": len(fac), "bridges": len(bridges),
            "generated": time.strftime("%Y-%m-%d %H:%M"),
        },
        "roads": roads, "bridges": bridges_out(bridges), "roadNames": road_names_out(road_feats, domain), "parks": parks, "green": green,
    }


def part_raw(name: str) -> Path:
    """원자료 칸의 도로·녹지 원자료 폴더. 처음 범위(main)는 data/raw/layers, 나머지는 data/raw/map_tiles/<칸>."""
    return RAW if name == "main" else G.part_dir(name)


def build_all(parts: list[str] | None = None) -> dict:
    """칸마다 build() 한 결과를 이어 붙인다. 칸은 서로 겹치지 않아 같은 길이 두 번 들어가지 않는다."""
    out = None
    for name in parts or list(G.RAW_PARTS):
        d = build(part_raw(name), box(*G.part_box(name)))
        if out is None:
            out = d
            continue
        for k in ("roads", "bridges", "roadNames", "parks", "green"):
            out[k] += d[k]
        for k in ("roadsNoWidth", "bridgesNoWidth", "parksUsed", "parksRaw", "bridges"):
            out["meta"][k] += d["meta"][k]
    return out


def main() -> None:
    data = build_all()
    OUT.write_text("window.SUMGIL_LAYERS = " + json.dumps(data, ensure_ascii=False, separators=(",", ":")) + ";\n")
    km = defaultdict(float)
    for w, _, *pts in data["roads"]:
        km[min(w // 10, 4)] += sum(((pts[i] - pts[i - 2]) ** 2 + (pts[i + 1] - pts[i - 1]) ** 2) ** 0.5 for i in range(2, len(pts), 2)) / 1000
    for b, name in enumerate(["폭 10m 미만", "10m대", "20m대", "30m대", "40m 이상"]):
        print(f"  도로 {name}: {km[b]:.0f}km")
    print(f"  도로 선 {len(data['roads']):,}개 · 폭이 적혀 있지 않아 뺀 구간 {data['meta']['roadsNoWidth']}개")
    br_km = sum(((b[i] - b[i - 2]) ** 2 + (b[i + 1] - b[i - 1]) ** 2) ** 0.5 for b in data["bridges"] for i in range(4, len(b), 2)) / 1000
    print(f"  다리(강·하천을 건너는 길): {len(data['bridges'])}개 · {br_km:.1f}km · 폭을 찾지 못해 뺀 다리 {data['meta']['bridgesNoWidth']}개")
    print(f"  도로 이름: {len({r[0] for r in data['roadNames']}):,}개 · 토막 {len(data['roadNames']):,}개")
    print(f"  공원·녹지(다 만들었거나 일부 만든 곳): 원자료 {data['meta']['parksRaw']}곳 중 {data['meta']['parksUsed']}곳 → 면 {len(data['parks'])}개")
    print(f"  녹지(숲·덤불·풀밭, ESA WorldCover): 면 {len(data['green'])}개")
    print(f"→ {OUT.relative_to(ROOT)} ({OUT.stat().st_size / 1e3:.0f}KB)")


if __name__ == "__main__":
    main()
