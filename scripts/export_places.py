"""지하철역·지상철 노선·공원·호수·유원지·공공시설 — 3D 지도에 그리고 장소 찾기에 넣을 공개 자료.

실행: .venv/bin/python scripts/export_places.py            (받아 둔 원자료가 있으면 그것을 쓴다)
      .venv/bin/python scripts/export_places.py --refresh  (OpenStreetMap 에서 다시 받는다)
결과: data/raw/osm/places.json   원자료(Overpass API 응답 그대로, 받은 날짜 포함)
      prototype/data/places.json      화면(index.html)이 읽는 지도 좌표 자료
공공시설 원자료(data/raw/public_places/vworld_places.json)는 scripts/fetch_public_places.py 가 받는다. 있으면 함께 싣는다.

- 자료: OpenStreetMap(© OpenStreetMap contributors, ODbL). 키가 필요 없는 공개 API(Overpass)를 한 번 부르고 결과를 저장해 둔다.
- 역: 대구 도시철도 1·2·3호선과 기차역. 같은 이름의 역 점이 여럿이면(노선별·방향별) 하나로 합친다.
- 노선: 땅 위로 다니는 것만 그린다. 3호선(모노레일)은 고가, 경부선 같은 일반 철도는 땅 위.
  1·2호선은 지하라 노선을 그리지 않고 역만 넣는다.
- 장소: 이름이 '공원'·'숲'으로 끝나는 공원, '못'·'지'·'호'로 끝나는 호수, 유원지.
  가게·공장·교회 같은 사업장·단체 이름은 넣지 않는다(주민 화면 규칙). 유원지는 학교·병원처럼 누구나 아는 장소 이름으로 본다.
- 호수는 모양(바깥 테두리)도 함께 넣어 지도 바닥에 물로 칠한다. 화면에만 쓰고 확산 계산에는 넣지 않는다.
- 3D 범위(scripts/geo_local.py 의 L) 안쪽 것만 남긴다. 범위 밖은 예측이 없다.
- 공공시설(public): 관공서·공공기관·도서관·문화·체육·복지 시설. 브이월드 검색 API 의 분류로 고르고(PUBLIC_RULES) 장소 찾기에만 쓴다.
  가게·학원·교회 같은 사업장·단체, 냄새 시설 이름이 든 곳(ODOR_NAME), 위치를 알리면 안 되는 보호 시설(SHELTER_NAME)은 싣지 않는다.
  같은 곳이 이름만 조금 달리 여러 번 나오므로 하나로 합친다(merge_public).
"""
import argparse
import datetime as dt
import difflib
import json
import re
import sys
from pathlib import Path

import requests
import shapely.geometry as sg

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import geo_local as G  # noqa: E402

RAW = ROOT / "data" / "raw" / "osm" / "places.json"
PUBLIC_RAW = ROOT / "data" / "raw" / "public_places" / "vworld_places.json"
TILE_RAW = ROOT / "data" / "raw" / "map_tiles"  # 지도만 넓힌 칸의 원자료(osm_places.json, vworld_places.json)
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


def inside(x: float, y: float, pad: float = 0, dx: float = 0.0, dy: float = 0.0) -> bool:
    """(dx, dy) 가운데 한 변 L 네모(+pad) 안인지. 기본은 계산 범위, 지도만 넓힌 칸은 geo_local.MAP_TILES 의 자리를 넘긴다."""
    return abs(x - dx) < HALF + pad and abs(y - dy) < HALF + pad


def center_of(el: dict) -> tuple[float, float] | None:
    if el["type"] == "node":
        return el["lon"], el["lat"]
    b = el.get("bounds")
    if b:
        return (b["minlon"] + b["maxlon"]) / 2, (b["minlat"] + b["maxlat"]) / 2
    return None


def build(raw: dict, dx: float = 0.0, dy: float = 0.0) -> dict:
    """OpenStreetMap 원자료 → 화면 자료. (dx, dy): 네모 가운데(기본은 계산 범위, 지도만 넓힌 칸은 그 칸 자리)."""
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
            clip = ln.intersection(sg.box(dx - HALF - 300, dy - HALF - 300, dx + HALF + 300, dy + HALF + 300)).simplify(SIMPLIFY_M)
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
            if not inside(x, y, 0, dx, dy) or (name, k) in seen:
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
    stations = [s for s in merge_stations(pts) if inside(s[2], s[3], 0, dx, dy)]
    return {
        "label": "공개 데이터(OpenStreetMap, © OpenStreetMap contributors, ODbL)",
        "fetched": raw.get("fetched", ""),
        "rails": rails,
        "stations": sorted(stations, key=lambda s: s[0]),
        "places": sorted(places, key=lambda s: (s[1], s[0])),
        "lakes": lakes,
    }


# ---------- 공공시설(장소 찾기에만 쓴다)
# 종류: gov 관공서, agency 공공기관, library 도서관, culture 문화시설, sports 체육시설, welfare 복지시설
PUBLIC_NAME = re.compile(r"^(대구광역시|대구|서구|북구|중구|남구|달서)[가-힣]*(문화예술회관|문화회관|아트센터|학생문화센터)")  # 공립 문화시설 이름
PUBLIC_SPORT = re.compile(r"국민체육센[터타]|구민운동장|시민운동장|문화체육센터|^두류|유니버시아드|^대구광역시")       # 공공 체육시설 이름
NOT_A_DONG_OFFICE = re.compile(r"^(?!.*(복지센터|주민센터|주민자치센터)).*$")  # 행정복지센터는 옛 이름·오타가 섞인 묶음 대신 '동행정복지센터' 분류에서만 싣는다
PUBLIC_SMALL_LIB = re.compile(r"\d*동(작은|어린이|드림|마을)?도서관|구청|구립|시립|공립|주민")                       # 동·구가 꾸리는 작은도서관
# (분류, 종류, 이름 조건) — 분류가 "…*" 이면 그 말로 시작하는 분류 전부. 이름 조건이 있으면 그 말이 든 이름만 싣는다.
# 여기 없는 분류(학교도서관, 독서실, 민방위대피소, 무인민원발급기, 공기업 지사의 줄인 이름, 민간 체육·공연 시설 등)는 싣지 않는다.
PUBLIC_RULES = [
    ("지방행정기관 > 구청", "gov", None), ("지방행정기관 > 동행정복지센터", "gov", None), ("지방행정기관", "gov", NOT_A_DONG_OFFICE),
    ("지방행정기관 > 읍행정복지센터", "gov", None), ("지방행정기관 > 면행정복지센터", "gov", None),  # 지도만 넓힌 칸의 읍·면(다사읍·하빈면)
    ("중앙행정기관 > 경찰청 > *", "gov", None), ("중앙행정기관 > 소방청 > *", "gov", None),
    ("중앙행정기관 > 우정사업본부 > 우체국", "gov", None), ("중앙행정기관 > 국세청 > 세무서", "gov", None),
    ("중앙행정기관 > 법무부 > 등기소", "gov", None), ("중앙행정기관 > 법무부 > 법원민원실", "gov", None),
    ("중앙행정기관 > 검찰청 > *", "gov", None), ("중앙행정기관 > 교육부 > 교육지원청", "gov", None), ("중앙행정기관", "gov", None),
    ("지방법원", "gov", None), ("가정법원", "gov", None), ("공중보건의료업", "gov", None),
    ("공공기관", "agency", None),
    ("공공도서관", "library", None), ("도서관", "library", None), ("기타도서관 > 장애인도서관", "library", None),
    ("작은도서관", "library", PUBLIC_SMALL_LIB),
    ("공립박물관", "culture", None), ("공립미술관", "culture", None), ("대학미술관", "culture", None),
    ("도서관,사적지및유사여가관련서비스업 > 박물관및사적지관리운영업 > 전시관", "culture", None),
    ("창작및예술관련서비스업 > 공연시설운영업 > 문화예술회관", "culture", None),
    ("창작및예술관련서비스업 > 공연시설운영업 > 문화센터", "culture", None),
    ("창작및예술관련서비스업 > 기타창작및예술관련서비스업 > 생활문화센터", "culture", None),
    ("창작및예술관련서비스업 > 공연시설운영업", "culture", PUBLIC_NAME),
    ("창작및예술관련서비스업 > 공연시설운영업 > 공연장/소극장", "culture", PUBLIC_NAME),
    ("그외기타교육기관 > 사회교육시설", "culture", PUBLIC_NAME),
    ("생활스포츠시설*", "sports", None), ("전문스포츠시설", "sports", None),
    ("스포츠서비스업 > 경기장운영업", "sports", PUBLIC_SPORT),
    ("비거주복지시설운영업 > 기타비거주복지서비스업 > 사회복지관", "welfare", None),
    ("비거주복지시설운영업 > 기타비거주복지서비스업 > 노인복지관", "welfare", None),
    ("비거주복지시설운영업 > 기타비거주복지서비스업 > 장애인복지관", "welfare", None),
    ("비거주복지시설운영업 > 기타비거주복지서비스업 > 다문화가족지원센터", "welfare", None),
    ("비거주복지시설운영업 > 기타비거주복지서비스업 > 자원봉사자센터", "welfare", None),
    ("비거주복지시설운영업 > 기타비거주복지서비스업 > 청소년상담복지센터", "welfare", None),
    ("비거주복지시설운영업 > 기타비거주복지서비스업 > 고용센터", "welfare", None),
    ("기타정보서비스업 > 고용복지플러스센터", "welfare", None),
    ("비거주복지시설운영업 > 치매안심센터", "welfare", None),
    ("스포츠및레크리에이션 > 청소년수련시설", "welfare", None),
]
# 이름에 이 말이 들면 싣지 않는다
ODOR_NAME = re.compile("환경공단|환경자원|환경사업소|하수|폐수|위생처리|음식물|소각|매립|자원회수|분뇨|폐기물|염색|산업단지|산단|공단우편|열병합|정화조")  # 냄새 시설·산단 이름(주민 화면 규칙)
SHELTER_NAME = re.compile("쉼터|1366|해바라기|보호시설|모자가족|미혼모")           # 위치를 알리면 안 되는 보호 시설
NOT_A_PLACE = re.compile(r"어린이집|입구$|앞$|주차장|정류장|발급기|충전|대피소|안내센터$|클럽|신협|\(주\)|㈜|주식회사|케이티엔지")  # 딸린 시설·길 표시·회사·단체
SAME_M = 400.0   # 이름이 같으면 이 거리(m) 안은 한 곳으로 본다(같은 곳이 조금 다른 좌표로 여러 번 나온다)
NEAR_M = 80.0    # 이름이 비슷하면(한쪽이 다른 쪽의 뒷부분이거나 거의 같으면) 이 거리 안은 한 곳으로 본다
ALIKE = 0.85     # '거의 같다'로 보는 글자 닮음 정도(오타: 센타/센터). 딸린 시설(○○센터수영장)은 따로 남도록 높게 잡는다
PUBLIC_LABEL = "공개 데이터(브이월드 검색 API, 국토교통부)"


def public_kind(title: str, category: str) -> tuple[str, int] | None:
    """(종류, 규칙 순번) 또는 None(싣지 않는다)."""
    if not title or ODOR_NAME.search(title) or SHELTER_NAME.search(title) or NOT_A_PLACE.search(title):
        return None
    for i, (cat, kind, name_ok) in enumerate(PUBLIC_RULES):
        hit = category.startswith(cat[:-1]) if cat.endswith("*") else category == cat
        if hit and (name_ok is None or name_ok.search(title)):
            return ("library" if kind == "gov" and "도서관" in title else kind), i  # 행정기관으로 잘못 묶인 도서관
    return None


def public_name(title: str) -> str:
    """화면에 보일 이름: 앞에 붙은 '(대구)' 같은 괄호와 제어 문자를 떼고 '센타'는 '센터'로 적는다. 그 밖에는 자료 그대로."""
    return re.sub(r"^\([^)]*\)", "", re.sub(r"[\x00-\x1f]", "", title)).strip().replace("센타", "센터")


def _cmp_key(name: str) -> str:
    """같은 곳인지 견줄 때 쓰는 글자: 띄어쓰기·괄호 안·'광역시'를 뺀다."""
    return re.sub(r"\([^)]*\)|\s|광역시", "", name).lower()


def area_of(parcel: str, road: str) -> str:
    """주소에서 동 이름('상리동'), 없으면 길 이름('서변남로'). 이름이 같은 다른 곳을 가를 때만 쓴다."""
    for text, ends in ((parcel, ("동", "가", "리")), (road, ("로", "길"))):
        for word in (text or "").split()[2:]:  # 앞의 '대구광역시 서구' 는 건너뛴다
            if word.endswith(ends) and not word[0].isdigit():
                return word
    return ""


def merge_public(rows: list[tuple]) -> list[list]:
    """[(이름, 종류, 규칙 순번, x, y, 동 이름)] 에서 같은 곳을 하나로 합쳐 [[이름, 종류, x, y]] 로. 동 이름은 없어도 된다.

    같은 곳: 견줄 글자가 같고 SAME_M 안, 또는 NEAR_M 안에서 한쪽이 다른 쪽의 뒷부분('서구청' ⊂ '대구광역시서구청')이거나 거의 같을 때.
    이름은 가장 짧은 것(길이가 같으면 더 자주 나온 것, 그다음 규칙 순번이 앞선 것), 종류와 자리는 규칙 순번이 가장 앞선 것을 따른다.
    합친 뒤에도 이름이 같은 곳이 둘 이상이면(멀리 떨어진 다른 곳) 이름 뒤에 동 이름을 붙여 가른다: '한국도로공사 (상리동)'.
    """
    keys = [_cmp_key(r[0]) for r in rows]
    root = list(range(len(rows)))

    def find(i: int) -> int:
        while root[i] != i:
            root[i] = root[root[i]]
            i = root[i]
        return i

    for i in range(len(rows)):
        for j in range(i + 1, len(rows)):
            d = max(abs(rows[i][3] - rows[j][3]), abs(rows[i][4] - rows[j][4]))
            if d >= SAME_M:
                continue
            a, b = sorted((keys[i], keys[j]), key=len)
            same = a == b or d < NEAR_M and (b.endswith(a) or difflib.SequenceMatcher(None, a, b).ratio() >= ALIKE)
            if same:
                root[find(i)] = find(j)
    groups: dict[int, list[int]] = {}
    for i in range(len(rows)):
        groups.setdefault(find(i), []).append(i)
    out = []
    for members in groups.values():
        count: dict[str, int] = {}
        best: dict[str, int] = {}
        for i in members:
            count[rows[i][0]] = count.get(rows[i][0], 0) + 1
            best[rows[i][0]] = min(best.get(rows[i][0], 10**6), rows[i][2])
        name = min(count, key=lambda n: (len(n), -count[n], best[n], n))
        lead = min(members, key=lambda i: (rows[i][2], rows[i][0] != name, i))
        out.append([name, rows[lead][1], round(rows[lead][3]), round(rows[lead][4]), rows[lead][5] if len(rows[lead]) > 5 else ""])
    names = [r[0] for r in out]
    out = [[f"{n} ({area})" if area and names.count(n) > 1 else n, k, x, y] for n, k, x, y, area in out]
    return sorted(out, key=lambda r: (r[1], r[0], r[2], r[3]))


def build_public(raw: dict, dx: float = 0.0, dy: float = 0.0) -> list[list]:
    """공공시설 원자료 → [[이름, 종류, x, y]] ((dx, dy) 가운데 네모 안, 같은 곳은 하나)."""
    rows = []
    for it in raw.get("items", []):
        name = public_name(it.get("title", ""))
        hit = public_kind(name, it.get("category", ""))
        if not hit:
            continue
        x, y = G.to_local(it["lon"], it["lat"])
        if inside(float(x), float(y), 0, dx, dy):
            rows.append((name, hit[0], hit[1], float(x), float(y), area_of(it.get("parcel", ""), it.get("road", ""))))
    return merge_public(rows)


def with_tile_date(base: str, tile: str, date: str) -> str:
    """받은 날 글. 지도만 넓힌 칸을 다른 날 받았으면 '2026-12-11, 다사읍 쪽 2026-12-12' 처럼 함께 적는다."""
    return base if not date or date == base else f"{base}, {G.MAP_TILE_NAMES.get(tile, tile)} 쪽 {date}"


def merge_tile(out: dict, t: dict) -> None:
    """지도만 넓힌 칸의 자료 t 를 계산 범위 자료 out 에 잇는다. 이름이 같은 역·같은 이름과 종류의 장소는 한 번만."""
    names = {s[0] for s in out["stations"]}
    out["stations"] = sorted(out["stations"] + [s for s in t["stations"] if s[0] not in names], key=lambda s: s[0])
    seen = {(p[0], p[1]) for p in out["places"]}
    out["places"] = sorted(out["places"] + [p for p in t["places"] if (p[0], p[1]) not in seen], key=lambda s: (s[1], s[0]))
    out["rails"] += t["rails"]
    out["lakes"] += t["lakes"]
    if "public" in out and t.get("public"):
        out["public"] += t["public"]


def fetch(bbox: tuple[float, float, float, float] | None = None) -> dict:
    r = requests.post(OVERPASS, data={"data": query(bbox or G.bbox_lonlat(400))}, timeout=120,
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
    if PUBLIC_RAW.exists():  # 공공시설: scripts/fetch_public_places.py 가 받아 둔 것이 있을 때만
        pub = json.loads(PUBLIC_RAW.read_text(encoding="utf-8"))
        out.update({"public": build_public(pub), "publicLabel": PUBLIC_LABEL, "publicFetched": pub.get("fetched", "")})
    for name, (dx, dy) in G.MAP_TILES.items():  # 지도만 넓힌 칸(예: 다사읍)의 역·공원·호수·공공시설도 같은 목록에 잇는다
        raw_t = TILE_RAW / name / "osm_places.json"
        if args.refresh or not raw_t.exists():
            raw_t.parent.mkdir(parents=True, exist_ok=True)
            raw_t.write_text(json.dumps(fetch(G.tile_bbox_lonlat(name, 400)), ensure_ascii=False), encoding="utf-8")
        t = build(json.loads(raw_t.read_text(encoding="utf-8")), dx, dy)
        out["fetched"] = with_tile_date(out["fetched"], name, t["fetched"])
        pub_t = TILE_RAW / name / "vworld_places.json"
        if pub_t.exists():
            pub = json.loads(pub_t.read_text(encoding="utf-8"))
            t["public"] = build_public(pub, dx, dy)
            if out.get("publicFetched"):
                out["publicFetched"] = with_tile_date(out["publicFetched"], name, pub.get("fetched", ""))
        merge_tile(out, t)
    OUT.write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"역 {len(out['stations'])}곳, 땅 위 노선 {len(out['rails'])}조각, 장소 {len(out['places'])}곳, 호수 모양 {len(out['lakes'])}개, "
          f"공공시설 {len(out.get('public', []))}곳 → {OUT.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
