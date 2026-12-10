"""지하철역·지상철 노선·공원·호수·유원지 — 3D 지도에 그리고 장소 찾기에 넣을 공개 자료.

실행: .venv/bin/python scripts/export_places.py            (받아 둔 원자료가 있으면 그것을 쓴다)
      .venv/bin/python scripts/export_places.py --refresh  (OpenStreetMap 에서 다시 받는다)
결과: data/raw/osm/places.json   원자료(Overpass API 응답 그대로, 받은 날짜 포함)
      prototype/data/places.json      화면(index.html)이 읽는 지도 좌표 자료

- 자료: OpenStreetMap(© OpenStreetMap contributors, ODbL). 키가 필요 없는 공개 API(Overpass)를 한 번 부르고 결과를 저장해 둔다.
- 역: 대구 도시철도 1·2·3호선과 기차역. 같은 이름의 역 점이 여럿이면(노선별·방향별) 하나로 합친다.
- 노선: 땅 위로 다니는 것만 그린다. 3호선(모노레일)은 고가, 경부선 같은 일반 철도는 땅 위.
  1·2호선은 지하라 노선을 그리지 않고 역만 넣는다.
- 장소: 이름이 '공원'·'숲'으로 끝나는 공원, '못'·'지'·'호'로 끝나는 호수, 유원지.
  가게·공장·교회 같은 사업장·단체 이름은 넣지 않는다(주민 화면 규칙). 유원지는 학교·병원처럼 누구나 아는 장소 이름으로 본다.
- 호수는 모양(바깥 테두리)도 함께 넣어 지도 바닥에 물로 칠한다. 화면에만 쓰고 확산 계산에는 넣지 않는다.
- 3D 범위(scripts/geo_local.py 의 L) 안쪽 것만 남긴다. 범위 밖은 예측이 없다.
"""
import argparse
import datetime as dt
import json
import sys
from pathlib import Path

import requests
import shapely.geometry as sg

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import geo_local as G  # noqa: E402

RAW = ROOT / "data" / "raw" / "osm" / "places.json"
OUT = ROOT / "prototype" / "data" / "places.json"
OVERPASS = "https://overpass-api.de/api/interpreter"
HALF = G.L / 2
MERGE_M = 350       # 같은 이름의 역 점이 이 안에 있으면 한 역으로 합친다
SIMPLIFY_M = 2.0    # 노선 선을 줄일 때 허용하는 어긋남(m)
PARK_END = ("공원", "숲")        # 공원 이름으로 볼 끝말('○○ 앞', '테니스장' 같은 것은 뺀다)
WATER_END = ("못", "지", "호")   # 호수 이름으로 볼 끝말

# 노선 이름 → 호선 번호(색). 역에 노선 정보가 없으면 가장 가까운 노선을 쓴다.
LINE_OF = {"대구 도시철도 1호선": 1, "대구 도시철도 2호선": 2, "대구 도시철도 3호선": 3}


def query(bbox: tuple[float, float, float, float]) -> str:
    w, s, e, n = bbox
    bb = f"{s},{w},{n},{e}"
    return f"""[out:json][timeout:90];
(
  way["railway"~"^(subway|monorail|rail|light_rail)$"]({bb});
  node["railway"="station"]({bb});
  nwr["natural"="water"]["name"]({bb});
  nwr["leisure"="park"]["name"]({bb});
  nwr["tourism"="theme_park"]["name"]({bb});
);
out geom;"""


def station_line(tags: dict) -> int:
    """역이 어느 노선인지: 1·2·3(도시철도), 0(기차역 또는 모름)."""
    if tags.get("station") == "monorail" or "3호선" in tags.get("line", ""):
        return 3
    for k, v in LINE_OF.items():
        if k in tags.get("line", "") or k in tags.get("network", ""):
            return v
    if tags.get("train") == "yes" or tags.get("station") == "train":
        return 0
    return -1  # 도시철도인데 호선 정보가 없다 → 가까운 노선으로 정한다


def merge_stations(pts: list[tuple[str, int, float, float]]) -> list[list]:
    """[(이름, 호선, x, y)] 에서 같은 이름이 MERGE_M 안에 있으면 하나로(위치는 평균, 호선은 아는 것 우선)."""
    groups: list[dict] = []
    for name, line, x, y in pts:
        for gp in groups:
            if gp["name"] == name and abs(gp["x"] - x) < MERGE_M and abs(gp["y"] - y) < MERGE_M:
                gp["xs"].append(x); gp["ys"].append(y); gp["lines"].add(line)
                gp["x"], gp["y"] = sum(gp["xs"]) / len(gp["xs"]), sum(gp["ys"]) / len(gp["ys"])
                break
        else:
            groups.append({"name": name, "x": x, "y": y, "xs": [x], "ys": [y], "lines": {line}})
    out = []
    for gp in groups:
        lines = sorted(v for v in gp["lines"] if v >= 0)
        out.append([gp["name"], lines, round(gp["x"]), round(gp["y"])])
    return out


def station_name(name: str) -> str:
    """'반고개' → '반고개역'. 이미 '역'으로 끝나면 그대로."""
    name = name.strip()
    return name if name.endswith("역") else name + "역"


def place_of(tags: dict) -> tuple[str, str] | None:
    """(이름, 종류) 또는 None. 종류: theme 유원지, water 호수, park 공원."""
    name = (tags.get("name:ko") or tags.get("name") or "").strip()
    if not name or "예정" in name:
        return None
    if tags.get("tourism") == "theme_park":
        return name, "theme"
    if tags.get("natural") == "water":  # 강·하천은 이미 지도에 이름이 있다
        ok = tags.get("water") not in ("river", "canal", "stream") and name.endswith(WATER_END)
        return (name, "water") if ok else None
    if tags.get("leisure") == "park":
        return (name, "park") if name.endswith(PARK_END) else None
    return None


def outer_rings(el: dict) -> list[list[tuple[float, float]]]:
    """면의 바깥 테두리(위경도 점 목록). 길 하나짜리 면과, 바깥 조각이 닫힌 길인 묶음(relation)만 다룬다."""
    parts = [el["geometry"]] if el["type"] == "way" and el.get("geometry") else [
        m["geometry"] for m in el.get("members", []) if m.get("role") in ("outer", "") and m.get("geometry")]
    rings = []
    for g in parts:
        if len(g) >= 4 and g[0] == g[-1]:
            rings.append([(q["lon"], q["lat"]) for q in g])
    return rings


def inside(x: float, y: float, pad: float = 0) -> bool:
    return abs(x) < HALF + pad and abs(y) < HALF + pad


def center_of(el: dict) -> tuple[float, float] | None:
    if el["type"] == "node":
        return el["lon"], el["lat"]
    b = el.get("bounds")
    if b:
        return (b["minlon"] + b["maxlon"]) / 2, (b["minlat"] + b["maxlat"]) / 2
    return None


def build(raw: dict) -> dict:
    els = raw["elements"]
    rails, line_geoms, st_raw, places, lakes, seen = [], {}, [], [], [], set()
    for el in els:
        t = el.get("tags", {})
        if el["type"] == "way" and t.get("railway") in ("subway", "monorail", "rail", "light_rail") and el.get("geometry"):
            xs, ys = G.to_local([p["lon"] for p in el["geometry"]], [p["lat"] for p in el["geometry"]])
            ln = sg.LineString(list(zip(xs, ys)))
            line_no = LINE_OF.get(t.get("name", ""), 3 if t["railway"] == "monorail" else 0)
            line_geoms.setdefault(line_no, []).append(ln)
            under = t.get("tunnel") in ("yes", "building_passage") or t.get("layer", "0").lstrip("-").isdigit() and int(t.get("layer", "0")) < 0
            if t["railway"] == "subway" or under or t.get("service") in ("yard", "siding", "spur"):
                continue  # 지하로 다니는 노선과 차량기지 안 선로는 그리지 않는다
            clip = ln.intersection(sg.box(-HALF - 300, -HALF - 300, HALF + 300, HALF + 300)).simplify(SIMPLIFY_M)
            for part in getattr(clip, "geoms", [clip]):
                if part.is_empty or part.geom_type != "LineString" or part.length < 30:
                    continue
                elevated = t["railway"] == "monorail" or t.get("bridge") in ("yes", "viaduct")
                rails.append({"line": line_no, "up": int(elevated), "p": [round(v) for xy in part.coords for v in xy]})
        elif t.get("railway") == "station" and el["type"] == "node" and t.get("name"):
            x, y = G.to_local(el["lon"], el["lat"])
            st_raw.append((station_name(t["name"]), station_line(t), float(x), float(y)))
        else:
            hit, c = place_of(t), center_of(el)
            if not hit or not c:
                continue
            name, k = hit
            x, y = G.to_local(*c)
            if not inside(x, y) or (name, k) in seen:
                continue
            seen.add((name, k)); places.append([name, k, round(float(x)), round(float(y))])
            if k == "water":
                for ring in outer_rings(el):
                    xs, ys = G.to_local([q[0] for q in ring], [q[1] for q in ring])
                    poly = sg.Polygon(list(zip(xs, ys))).simplify(SIMPLIFY_M)
                    if poly.is_valid and not poly.is_empty and poly.geom_type == "Polygon" and poly.area > 200:
                        lakes.append([round(v) for xy in poly.exterior.coords for v in xy])
    # 호선 정보가 없는 역은 가장 가까운 도시철도 노선으로
    pts = []
    for name, line, x, y in st_raw:
        if line < 0:
            p = sg.Point(x, y)
            best = min(((min(g.distance(p) for g in gs), no) for no, gs in line_geoms.items() if no in (1, 2, 3)), default=(0, -1))
            line = best[1]
        pts.append((name, line, x, y))
    stations = [s for s in merge_stations(pts) if inside(s[2], s[3])]
    return {
        "label": "공개 데이터(OpenStreetMap, © OpenStreetMap contributors, ODbL)",
        "fetched": raw.get("fetched", ""),
        "rails": rails,
        "stations": sorted(stations, key=lambda s: s[0]),
        "places": sorted(places, key=lambda s: (s[1], s[0])),
        "lakes": lakes,
    }


def fetch() -> dict:
    r = requests.post(OVERPASS, data={"data": query(G.bbox_lonlat(400))}, timeout=120,
                      headers={"User-Agent": "sumgil-prototype/0.1 (student project)"})
    r.raise_for_status()
    raw = r.json()
    raw["fetched"] = dt.datetime.now(dt.timezone(dt.timedelta(hours=9))).strftime("%Y-%m-%d")
    return raw


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--refresh", action="store_true", help="OpenStreetMap 에서 다시 받는다")
    args = ap.parse_args()
    if args.refresh or not RAW.exists():
        RAW.parent.mkdir(parents=True, exist_ok=True)
        RAW.write_text(json.dumps(fetch(), ensure_ascii=False), encoding="utf-8")
    out = build(json.loads(RAW.read_text(encoding="utf-8")))
    OUT.write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"역 {len(out['stations'])}곳, 땅 위 노선 {len(out['rails'])}조각, 장소 {len(out['places'])}곳, 호수 모양 {len(out['lakes'])}개 → {OUT.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
