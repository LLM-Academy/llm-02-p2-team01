"""도로·녹지 원자료 → 3D 지도 바닥에 깔 화면용 자료(prototype/data/layers.js).

실행: .venv/bin/python scripts/export_layers.py        (원자료는 scripts/fetch_layers.py 로 먼저 받는다)
결과: prototype/data/layers.js   window.SUMGIL_LAYERS = { meta, roads, roadNames, parks, green }

확산 계산(odor_model_v1.py, 약 2분)과 따로 둔 까닭: 바닥 그림만 바꿀 때 확산을 다시 계산하지 않으려는 것이다.
좌표는 모델과 같은 지도 좌표(geo_local.py, m, x = 동, y = 북)이고 1m 로 반올림한다.

roads  [[등급, x0, y0, x1, y1, ...], ...]   등급은 ROAD_CLASS 의 번호. 어느 등급까지 그릴지는 화면(index.html)이 정한다.
roadNames  [[이름, 등급, x0, y0, x1, y1, ...], ...]   가까이 볼 때 길 위에 쓸 도로 이름. 이름 없는 길과 NAME_MIN_M 보다 짧은 토막은 뺀다.
parks  [[[x0, y0, ...], [구멍...]], ...]     도시계획 공원·녹지 가운데 다 만들었거나 일부 만든 곳(exc_nam 이 PARK_DONE 에 든 것).
                                             계획만 있는 곳('미집행')은 뺀다. 일부 만든 곳은 계획 구역 전체가 칠해진다.
green  [[[x0, y0, ...], [구멍...]], ...]     녹지지역(용도지역). 산·강변을 넓게 덮는 '구역'이라 실제 숲·풀밭과는 다를 수 있다.

데이터 라벨: 공개 데이터(브이월드). 계산값이나 가정값은 없다.
"""
import json
import sys
import time
from collections import defaultdict
from pathlib import Path

import shapely
from shapely.geometry import box, shape
from shapely.ops import linemerge, unary_union

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data" / "raw" / "layers"
OUT = ROOT / "prototype" / "data" / "layers.js"
sys.path.insert(0, str(ROOT / "scripts"))
import geo_local as G  # noqa: E402

DOMAIN = box(-G.L / 2, -G.L / 2, G.L / 2, G.L / 2)

# 도로 등급(화면에서 굵기·색을 나누는 기준). 표준노드링크에는 도로 너비가 없어 도로 종류와 제한속도로 나눈다.
ROAD_CLASS = ["고속도로·도시고속도로", "국도·큰길(제한속도 시속 60km 이상)", "시내 길(시속 50km)", "동네 길(시속 40km 이하)"]
PARK_DONE = ("집행완료", "부분집행")
GREEN_KINDS = ("공원", "녹지")  # green_facility 의 lcl_nam. 광장·공공공지는 풀밭이 아니라서 뺀다.


def road_class(p: dict) -> int:
    """도로 링크 속성 → 등급 번호(0 = 가장 큰 길)."""
    rank, spd = p.get("rd_rank_h") or "", int(p.get("max_spd") or 0)
    if "고속" in rank:
        return 0
    if rank == "일반국도" or spd >= 60:
        return 1
    return 2 if spd >= 50 else 3


def flat(coords) -> list[int]:
    """좌표열 → [x0, y0, x1, y1, ...] (1m 반올림, 바로 이어지는 같은 점은 한 번만)."""
    out: list[int] = []
    for x, y in coords:
        q = (round(x), round(y))
        if len(out) < 2 or (out[-2], out[-1]) != q:
            out += q
    return out


def load(name: str) -> list[dict]:
    path = RAW / name
    if not path.exists():
        raise SystemExit(f"{path.relative_to(ROOT)} 가 없습니다. 먼저 scripts/fetch_layers.py 를 실행하세요.")
    return json.loads(path.read_text())["features"]


def local(feature: dict):
    """원자료 도형(위경도) → 지도 좌표 도형. 계산 범위 밖은 잘라 낸다."""
    return G.geom_to_local(shape(feature["geometry"])).intersection(DOMAIN)


def roads_out(feats: list[dict]) -> list[list[int]]:
    by_class = defaultdict(list)
    for f in feats:
        g = local(f)
        if not g.is_empty:
            by_class[road_class(f["properties"])].append(g)
    out = []
    for k in sorted(by_class):
        # 같은 등급끼리 이어 붙여 선 개수를 줄이고, 2m 안쪽 굴곡은 편다(화면 한 점이 약 2~4m).
        merged = linemerge(unary_union(by_class[k])).simplify(2.0)
        for line in getattr(merged, "geoms", [merged]):
            pts = flat(line.coords)
            if len(pts) >= 4:
                out.append([k, *pts])
    return out


NAME_MIN_M = 60.0  # 이보다 짧은 토막에는 이름을 쓸 자리가 없다


def road_names_out(feats: list[dict]) -> list[list]:
    """이름이 같은 도로 링크를 이어 붙여 [이름, 등급, x0, y0, ...] 로. 등급은 그 이름의 링크 가운데 가장 큰 길."""
    by_name = defaultdict(list)
    cls = {}
    for f in feats:
        name = (f["properties"].get("road_name") or "").strip()
        g = local(f)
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


def build() -> dict:
    road_feats, fac, zone = load("roads_moctlink.json"), load("green_facility.json"), load("green_zone.json")
    roads = roads_out(road_feats)
    done = [f for f in fac if f["properties"].get("exc_nam") in PARK_DONE and f["properties"].get("lcl_nam") in GREEN_KINDS]
    parks = polys_out([local(f) for f in done], tol=1.5, min_area=100.0)
    green = polys_out([local(f) for f in zone], tol=4.0, min_area=400.0)
    return {
        "meta": {
            "label": "도로: 공개 데이터(브이월드 국가교통정보 표준노드링크) · "
                     "공원·녹지: 공개 데이터(브이월드 도시계획 공간시설, 다 만들었거나 일부 만든 곳) · "
                     "녹지지역: 공개 데이터(브이월드 용도지역)",
            "roadClass": ROAD_CLASS,
            "parksUsed": len(done), "parksRaw": len(fac),
            "generated": time.strftime("%Y-%m-%d %H:%M"),
        },
        "roads": roads, "roadNames": road_names_out(road_feats), "parks": parks, "green": green,
    }


def main() -> None:
    data = build()
    OUT.write_text("window.SUMGIL_LAYERS = " + json.dumps(data, ensure_ascii=False, separators=(",", ":")) + ";\n")
    km = defaultdict(float)
    for k, *pts in data["roads"]:
        km[k] += sum(((pts[i] - pts[i - 2]) ** 2 + (pts[i + 1] - pts[i - 1]) ** 2) ** 0.5 for i in range(2, len(pts), 2)) / 1000
    for k, name in enumerate(ROAD_CLASS):
        print(f"  도로 {k} {name}: {km[k]:.0f}km")
    print(f"  도로 이름: {len({r[0] for r in data['roadNames']}):,}개 · 토막 {len(data['roadNames']):,}개")
    print(f"  공원·녹지(다 만들었거나 일부 만든 곳): 원자료 {data['meta']['parksRaw']}곳 중 {data['meta']['parksUsed']}곳 → 면 {len(data['parks'])}개")
    print(f"  녹지지역: 면 {len(data['green'])}개")
    print(f"→ {OUT.relative_to(ROOT)} ({OUT.stat().st_size / 1e3:.0f}KB)")


if __name__ == "__main__":
    main()
