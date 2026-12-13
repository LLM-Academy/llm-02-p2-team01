"""건물 바닥 모양 → 3D 지도에서 건물을 실제 모양대로 세울 화면용 자료(prototype/data/buildings.bin).

실행: .venv/bin/python scripts/export_buildings.py     (원자료는 scripts/fetch_buildings.py·fetch_map_tile.py 로 칸마다 먼저 받는다)
결과: prototype/data/buildings.bin, prototype/data/bldnames.json(공동주택 단지 이름)

확산 계산(odor_model_v1.py)과 따로 둔 까닭: 건물 모양만 바꿀 때 확산을 다시 계산하지 않으려는 것이다.
건물 순서와 개수는 prototype/data/data.js 의 buildings(상자) 와 똑같이 맞춘다 — 높이·종류·위험 단계 색은 그쪽 값을 그대로 쓴다.
그래서 고르는 조건은 odor_model_v1.real_buildings 의 것과 같아야 한다(바꾸면 양쪽을 함께 바꾼다).
화면은 개수가 다르면 이 파일을 쓰지 않고 상자로 그린다.

파일 형식(리틀 엔디언)
  uint32            건물 수
  건물마다  uint16  꼭짓점 수 n
            int16 × 2n   x, y ((지도 좌표 m − 범위 가운데 ORIGIN) × UNIT, x = 동, y = 북), 반시계 방향, 닫는 점 없음
                         범위 가운데는 data.js meta 의 x0 + nx·res/2, y0 + ny·res/2 와 같다(화면이 거기서 더해 되돌린다)
  (있을 때만) 꼬리표 b"INFO" 뒤에 건물마다 4바이트
            uint16  높이(0.1m). 0 = 건축물대장에 높이·층수가 없음(화면은 data.js 의 층수 추정값을 쓴다)
            uint8   용도 묶음 USE 의 번호, uint8 지붕 ROOF 의 번호 (0 = 모름)

bldnames.json  { label, complexes: [[이름, x, y, 높이 m, 동 수], ...], places: [[이름, x, y, 높이 m, "school"|"hospital"], ...] }   공동주택(아파트·연립·다세대) 단지 이름.
  이름이 같고 가까이(COMPLEX_M m 안) 모인 동을 한 단지로 묶어, 단지 가운데에 이름 하나만 쓰게 한다. 동 수가 많은 단지부터 적는다.
  주민 화면에는 사업장 이름을 싣지 않으므로 가게·공장·사무실 같은 다른 용도의 이름은 넣지 않는다.
안뜰(구멍)은 메우고, 여러 조각으로 나뉜 건물은 가장 큰 조각만 쓴다. SIMPLIFY m 안쪽 굴곡은 편다.

건축물대장 잇기(꼬리표): 건물 모양에는 지번이 없어서 지번 경계(fetch_parcels.py)로 건물이 놓인 지번을 찾고,
그 지번의 건축물대장 표제부(fetch_bldrgst.py)를 붙인다. 한 지번에 건물·대장이 여러 개면 바닥 넓이가 가장 비슷한 것끼리 잇는다(근사).
대장을 받은 곳은 예보하는 동(서구 + 북구 아래쪽)뿐이라, 그 밖의 건물과 대장이 없는 건물은 0(모름)으로 남는다.
이 높이는 화면의 건물 모양에만 쓴다. 확산 계산(odor_model_v1.py)은 그대로 층수 추정 높이를 쓴다.

데이터 라벨: 모양은 공개 데이터(국토교통부 GIS건물통합정보, 브이월드), 높이·용도·지붕은 공개 데이터(국토교통부 건축물대장 표제부).
대장에 높이가 없고 층수만 있으면 층수 × FLOOR_M 로 추정한다(가정).
"""
import json
import math
import re
import struct
import sys
from collections import defaultdict
from pathlib import Path

import shapely
import shapely.geometry as sg
from shapely.geometry.polygon import orient

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "prototype" / "data" / "buildings.bin"
NAMES = ROOT / "prototype" / "data" / "bldnames.json"
sys.path.insert(0, str(ROOT / "scripts"))
import geo_local as G  # noqa: E402
from bldg_filter import building_paths, is_underground, load_buildings  # noqa: E402
from fetch_parcels import all_paths as parcel_paths  # noqa: E402

UNIT = 4          # 1m 를 4칸으로(0.25m). 범위 가운데에서 ±8,191m 까지 int16 에 들어간다(범위는 가운데에서 동서 ±8,000m)
ORIGIN = ((G.X0 + G.X1) / 2, (G.Y0 + G.Y1) / 2)  # 꼭짓점은 이 점을 뺀 값으로 적는다
SIMPLIFY = 0.6    # m
MIN_AREA = 8.0    # m², odor_model_v1.real_buildings 와 같은 값
FLOOR_M = 3.3     # 층수만 있을 때 한 층 높이(가정), odor_model_v1 의 주택 층고와 같은 값
RGST = ROOT / "data" / "raw" / "bldrgst"

# 용도 묶음: 번호는 화면(index.html 의 USE_WALL)과 맞춘다. 건축물대장 주용도 이름에 든 낱말로 나눈다(위에서부터 먼저 맞는 것).
USE = ["모름", "단독주택", "공동주택", "가게·사무실", "공장·창고", "학교·공공"]
USE_WORDS = [(1, ("단독주택",)), (2, ("공동주택",)),
             (4, ("공장", "창고", "위험물", "자동차", "분뇨", "자원순환", "발전", "동물및식물")),
             (5, ("교육", "노유자", "종교", "문화", "운동", "의료", "공공", "수련", "묘지", "운수")),
             (3, ("근린생활", "판매", "업무", "숙박", "위락", "관광", "방송"))]
ROOF = ["모름", "콘크리트", "기와", "슬레이트"]


def use_code(name: str) -> int:
    return next((k for k, words in USE_WORDS if any(w in (name or "") for w in words)), 0)


def roof_code(name: str) -> int:
    return next((i for i, w in enumerate(ROOF) if i and w in (name or "")), 0)


def num(v) -> float:
    try:
        return float(v or 0)
    except ValueError:
        return 0.0


def info_of(rec: dict) -> tuple[int, int, int]:
    """대장 한 건 → (높이 0.1m, 용도 번호, 지붕 번호). 높이가 없으면 층수 × FLOOR_M, 그것도 없으면 0."""
    h = num(rec.get("heit"))
    if not 2.0 <= h <= 300.0:  # 0 이거나 잘못 적힌 값
        h = num(rec.get("grndFlrCnt")) * FLOOR_M
    return min(65535, round(h * 10)), use_code(rec.get("mainPurpsCdNm")), roof_code(rec.get("roofCdNm"))


# 이름 끝에 붙은 동 표시("101동", " A동", "3동(동관동)", "(본관)")를 떼어 같은 단지·학교·병원이 한 이름이 되게 한다
_DONG = re.compile(r"\s*(제?\s*\d+\s*동|(?<![가-힣])[A-Za-z가나다라마바사]\s*동)?\s*(\([^)]*\))?\s*$")


def base_name(name: str | None) -> str:
    name = (name or "").strip()
    while True:
        cut = _DONG.sub("", name).strip()
        if cut == name or not cut:
            return name if cut == name and re.search(r"[A-Za-z가-힣]{2}", name) else ""  # 숫자·한 글자뿐인 이름은 버린다
        name = cut


def name_of(rec: dict) -> str:
    """공동주택의 단지 이름(아파트·타운·단지·빌라, 동 표시는 뗀다). 공동주택이 아니거나 이름이 없으면 빈 글자(사업장 이름을 싣지 않으려는 것)."""
    return base_name(rec.get("bldNm")) if use_code(rec.get("mainPurpsCdNm")) == 2 else ""


def place_of(rec: dict) -> tuple[str, str]:
    """학교·병원 이름과 종류("school" | "hospital"). 그 밖의 건물(상가·공장 등)은 ("", "") — 이름을 싣지 않는다."""
    use, name = rec.get("mainPurpsCdNm") or "", base_name(rec.get("bldNm"))
    # 이름은 '학교·병원' 낱말까지만 쓴다("○○초등학교 교사동" → "○○초등학교")
    if use == "교육연구시설" and (m := re.match(r".*(학교|유치원|캠퍼스|대학)", name)):
        return m.group(0), "school"
    if use == "의료시설" and (m := re.match(r".*(병원|의료원)", name)):
        return m.group(0), "hospital"
    return "", ""


COMPLEX_M = 250.0  # 이름이 같은 동이 이 거리(m) 안에 있으면 한 단지로 본다
MERGE_M = 450.0    # 그렇게 묶은 뒤에도 같은 이름의 묶음 가운데가 이 거리 안이면 하나로 합친다(길게 늘어선 타운·단지)


def complexes(items: list[tuple[str, float, float, float]]) -> list[list]:
    """[(이름, x, y, 높이 m), ...] 건물 목록 → 단지별 [이름, x, y, 높이, 동 수]. 자리는 동들의 가운데, 높이는 가장 높은 동."""
    groups: list[dict] = []
    by_name = defaultdict(list)
    for name, x, y, h in items:
        for g in by_name[name]:
            if math.hypot(g["x"] / g["n"] - x, g["y"] / g["n"] - y) <= COMPLEX_M:
                g["x"] += x; g["y"] += y; g["n"] += 1; g["h"] = max(g["h"], h)
                break
        else:
            g = {"name": name, "x": x, "y": y, "h": h, "n": 1}
            by_name[name].append(g); groups.append(g)
    for same in by_name.values():  # 같은 이름의 묶음끼리 한 번 더 합친다
        i = 0
        while i < len(same):
            a = same[i]
            for b in same[i + 1:]:
                if math.hypot(a["x"] / a["n"] - b["x"] / b["n"], a["y"] / a["n"] - b["y"] / b["n"]) <= MERGE_M:
                    a["x"] += b["x"]; a["y"] += b["y"]; a["n"] += b["n"]; a["h"] = max(a["h"], b["h"])
                    same.remove(b); groups.remove(b)
                    break
            else:
                i += 1
    groups.sort(key=lambda g: (-g["n"], g["name"], g["x"]))
    return [[g["name"], round(g["x"] / g["n"]), round(g["y"] / g["n"]), round(g["h"]), g["n"]] for g in groups]


def match_records(areas: list[float], records: list[dict]) -> list[dict]:
    """한 지번 위 건물들(바닥 넓이 m²)에 대장을 하나씩 잇는다 — 건축면적이 가장 비슷한 대장.

    건축면적이 적힌 대장이 없으면 연면적이 가장 큰 대장(주건축물로 본다)을 모든 건물에 쓴다.
    """
    with_area = [r for r in records if num(r.get("archArea")) > 0]
    if not with_area:
        main = max(records, key=lambda r: num(r.get("totArea")))
        return [main] * len(areas)
    return [min(with_area, key=lambda r: abs(num(r["archArea"]) - a)) for a in areas]


def pnu_of(emd: str, rec: dict) -> str:
    """대장의 법정동 8자리 + 대지구분·번·지 → 지번 경계의 pnu(19자리). 대지구분: 대장 0 = 일반 → pnu 1, 대장 1 = 산 → pnu 2."""
    return f"{emd}00{'2' if rec.get('platGbCd') == '1' else '1'}{(rec.get('bun') or '').zfill(4)}{(rec.get('ji') or '').zfill(4)}"


def registry_records(fps: list) -> list[dict | None] | None:
    """건물마다 이어진 대장 한 건(없으면 None). 지번 경계나 대장 자료가 없으면 None."""
    files = sorted(RGST.glob("*.json")) if RGST.exists() else []
    if not parcel_paths() or not files:
        return None
    reg = defaultdict(list)
    for fn in files:
        d = json.loads(fn.read_text())
        for rec in d["items"]:
            reg[pnu_of(d["emd"], rec)].append(rec)
    parcels, got = [], set()  # 칸마다 받은 지번 파일을 합친다. 칸끼리 겹친 곳의 같은 지번(pnu)은 하나만
    for path in parcel_paths():
        for f in json.loads(path.read_text())["features"]:
            if f["properties"]["pnu"] not in got:
                got.add(f["properties"]["pnu"])
                parcels.append(f)
    tree = shapely.STRtree([G.geom_to_local(sg.shape(f["geometry"])) for f in parcels])
    qi, ti = tree.query([g.representative_point() for g in fps], predicate="within")
    on = defaultdict(list)  # pnu → 그 지번 위 건물 번호들
    seen = set()
    for q, t in zip(qi.tolist(), ti.tolist()):
        if q not in seen:
            seen.add(q)
            on[parcels[t]["properties"]["pnu"]].append(q)
    out: list[dict | None] = [None] * len(fps)
    for pnu, idxs in on.items():
        if pnu in reg:
            for i, rec in zip(idxs, match_records([fps[i].area for i in idxs], reg[pnu])):
                out[i] = rec
    return out


def footprints(features: list[dict]) -> list:
    """원자료 건물 → 지도 좌표 바닥 모양. odor_model_v1.real_buildings 와 같은 조건·순서로 고른다."""
    dom = sg.box(*G.box())
    out = []
    for ft in features:
        g = G.geom_to_local(sg.shape(ft["geometry"]))
        if not g.is_valid:
            g = g.buffer(0)
        if g.is_empty or not g.intersects(dom) or g.area < MIN_AREA:
            continue
        c = g.centroid
        if is_underground(ft.get("properties") or {}, g.area, c.x, c.y):  # 지하 구조물은 뺀다(odor_model_v1 과 같은 규칙)
            continue
        g = g.intersection(dom)
        if g.minimum_rotated_rectangle.geom_type != "Polygon":
            continue
        out.append(g)
    return out


def ring(g) -> list[tuple[int, int]]:
    """바닥 모양 하나 → 바깥 고리 꼭짓점(UNIT 칸, 반시계, 닫는 점 없음). 그릴 수 없으면 빈 목록."""
    polys = [p for p in getattr(g, "geoms", [g]) if p.geom_type == "Polygon" and not p.is_empty]
    if not polys:
        return []
    p = sg.Polygon(max(polys, key=lambda q: q.area).exterior)
    s = p.simplify(SIMPLIFY)
    if s.is_empty or s.geom_type != "Polygon" or not s.is_valid:
        s = p
    pts: list[tuple[int, int]] = []
    for x, y in orient(s, 1.0).exterior.coords[:-1]:
        q = (round((x - ORIGIN[0]) * UNIT), round((y - ORIGIN[1]) * UNIT))
        if not pts or pts[-1] != q:
            pts.append(q)
    if len(pts) > 1 and pts[0] == pts[-1]:
        pts.pop()
    return pts if len(pts) >= 3 else []


def pack(rings: list[list[tuple[int, int]]], info: list[tuple[int, int, int]] | None = None) -> bytes:
    """고리 목록(+ 건물마다 높이·용도·지붕) → 파일 내용. 그릴 수 없는 건물(빈 고리)도 자리를 지켜 순서가 밀리지 않게 한다."""
    buf = [struct.pack("<I", len(rings))]
    for r in rings:
        buf.append(struct.pack("<H", len(r)))
        buf.append(struct.pack(f"<{len(r) * 2}h", *[v for pt in r for v in pt]))
    if info is not None:
        assert len(info) == len(rings)
        buf.append(b"INFO")
        buf += [struct.pack("<HBB", *row) for row in info]
    return b"".join(buf)


def main() -> None:
    if not building_paths():
        raise SystemExit("건물 원자료가 없습니다. 먼저 scripts/fetch_buildings.py 를 실행하세요.")
    fps = footprints(load_buildings())  # odor_model_v1.real_buildings 와 같은 목록·순서
    rings = [ring(g) for g in fps]
    recs = registry_records(fps)
    info = None if recs is None else [info_of(r) if r else (0, 0, 0) for r in recs]
    OUT.write_bytes(pack(rings, info))
    if recs is not None:
        named = [(n, g.centroid.x, g.centroid.y, info_of(r)[0] / 10) for g, r in zip(fps, recs) if r and (n := name_of(r))]
        cx = complexes(named)
        places = []  # 학교·병원: [이름, x, y, 높이 m, 종류]
        for kind in ("school", "hospital"):
            pts = [(pl[0], g.centroid.x, g.centroid.y, info_of(r)[0] / 10) for g, r in zip(fps, recs) if r and (pl := place_of(r))[1] == kind]
            places += [[n, x, y, h, kind] for n, x, y, h, _ in complexes(pts)]
        NAMES.write_text(json.dumps({"label": "공개 데이터(국토교통부 건축물대장 표제부) — 공동주택 단지 이름, 학교·병원 이름", "complexes": cx, "places": places},
                                    ensure_ascii=False, separators=(",", ":")))
        print(f"  학교 {sum(q[4] == 'school' for q in places)}곳 · 병원 {sum(q[4] == 'hospital' for q in places)}곳")
        print(f"  이름 있는 공동주택 {len(named):,}동 → 단지 {len(cx):,}곳 → {NAMES.relative_to(ROOT)} ({NAMES.stat().st_size / 1e3:.0f}KB)")
    if info is None:
        print("  건축물대장·지번 경계 자료가 없어 높이·용도·지붕은 넣지 않았어요(fetch_parcels.py, fetch_bldrgst.py).")
    else:
        n = len(info)
        print(f"  건축물대장을 이은 건물 {sum(1 for h, u, r in info if u or r or h):,}동({sum(1 for h, u, r in info if u or r or h) / n * 100:.0f}%) · "
              f"높이 있음 {sum(1 for h, _, _ in info if h):,}동 · 용도 {[sum(1 for _, u, _ in info if u == k) for k in range(len(USE))]} · "
              f"지붕 {[sum(1 for _, _, r in info if r == k) for k in range(len(ROOF))]}")
    n_pts = sum(len(r) for r in rings)
    print(f"  건물 {len(rings):,}동 · 꼭짓점 {n_pts:,}개(동마다 평균 {n_pts / max(len(rings), 1):.1f}개) · 모양 없는 건물 {sum(not r for r in rings)}동")
    data = ROOT / "prototype" / "data" / "data.js"
    if data.exists():  # 상자 자료와 개수가 같은지 확인(다르면 화면이 이 파일을 쓰지 않는다)
        s = data.read_text()
        n_box = len(json.loads(s[s.index("{"):s.rindex("}") + 1])["buildings"])
        print(f"  data.js 건물 {n_box:,}동 → {'개수 같음' if n_box == len(rings) else '개수가 달라요! 화면은 상자로 그립니다'}")
    print(f"→ {OUT.relative_to(ROOT)} ({OUT.stat().st_size / 1e6:.1f}MB)")


if __name__ == "__main__":
    main()
