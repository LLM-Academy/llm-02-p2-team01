"""구청 화면 의심 구역 탭에 보일 산업단지 정보: 산단마다 등록 공장 수와 생산품에 많이 나온 말, 대기배출시설 업종·종별 수.

입력
- data/raw/factories/한국산업단지공단_전국등록공장현황_…_20251231.csv
  한국산업단지공단 전국등록공장현황(공공데이터포털 15106170, 2025-12-31 기준). 단지명과 생산품만 쓴다.
- data/raw/factories/6270000_대구광역시_09_30_08_P_대기오염물질배출시설설치사업장.xlsx
  대구광역시 대기오염물질배출시설 설치 사업장(공공데이터포털 15130161, 2025년 7월 기준). 영업 중이고 좌표가 있는 사업장의 업종과 종별만 쓴다.
- data/raw/boundary/damdan_bbox.json : 브이월드 산업단지 경계. 대기배출시설 좌표가 어느 산단 안인지 가른다.
- data/raw/factories/1215_seogu_air_water_odor_facilities_20261201.xlsx
  대구광역시 서구청 정보공개 회신(2026-12-15 받음, 2026-12-01 기준). 대구염색산업단지 대기·폐수배출업소와 악취배출업소 표.
  사업장 수와 하루 조업시간(24시간인지)만 센다. 같은 사업장이 대기·폐수 두 줄로 나오면 1곳으로 센다.
- data/raw/landuse/1213_daegu_park_landuse_202610.xls
  국토교통부 산업단지 용도지역별 토지이용현황(산업입지정보시스템, 공공데이터포털 15123097, 2026년 10월 말 기준, 대구 24개 단지). 단지별 용도지역 면적(㎡).

출력: prototype/data/parks.js (window.SUMGIL_PARKS)
- 산단별 집계 숫자만 넣는다. 회사 이름, 주소, 좌표는 넣지 않는다. 로그인 없이도 받아지는 파일이라서다.
- 산단 이름은 지도 자료(data.js 의 parks, scripts/odor_model_v1.py)와 같은 이름을 쓴다.

실행: .venv/bin/python -X utf8 scripts/export_park_info.py
"""
import csv
import io
import json
import re
import warnings
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FACTORY_DIR = ROOT / "data" / "raw" / "factories" / "한국산업단지공단_전국등록공장현황_등록공장현황자료"
FACTORIES = FACTORY_DIR / "한국산업단지공단_전국등록공장현황_등록공장현황자료_20251231.csv"
EMITTERS = ROOT / "data" / "raw" / "factories" / "6270000_대구광역시_09_30_08_P_대기오염물질배출시설설치사업장.xlsx"
BOUNDARY = ROOT / "data" / "raw" / "boundary" / "damdan_bbox.json"
SEOGU = ROOT / "data" / "raw" / "factories" / "1215_seogu_air_water_odor_facilities_20261201.xlsx"
SEOGU_PARK = "염색산단"  # 서구청 표는 대구염색산업단지(1·2단지)만 담는다
LANDUSE = ROOT / "data" / "raw" / "landuse" / "1213_daegu_park_landuse_202610.xls"
OUT = ROOT / "prototype" / "data" / "parks.js"

# 브이월드 경계 이름(dan_name) → (지도 이름, 등록공장현황의 단지명). 지도 이름은 scripts/odor_model_v1.py 의 nice 와 같다
PARKS = {
    "대구염색": ("염색산단", "대구염색일반산업단지"),
    "서대구": ("서대구산단", "서대구일반산업단지"),
    "대구3": ("제3산단", "대구제3일반산업단지"),
    "성서1": ("성서1차산단", "성서지방산업단지"),
    "성서2": ("성서2차산단", "성서지방산업단지"),
    "성서3": ("성서3차산단", "성서지방산업단지"),
    "성서5": ("성서5차산단", "성서5차첨단산업단지"),
    "대구출판": ("출판산단", "대구인쇄출판밸리"),
    "왜관3": ("왜관3산단", "왜관제3일반산업단지"),
}
# 브이월드 경계 이름 → 용도지역 표의 단지명 앞부분(뒤에 '[재생사업지구]' 같은 말이 붙는다). 왜관3은 경북이라 표에 없다
LANDUSE_NAMES = {"대구염색": "대구염색일반산업단지", "서대구": "서대구산업단지", "대구3": "대구제3산업단지", "대구출판": "대구인쇄출판밸리",
                 "성서1": "성서1차일반산업단지", "성서2": "성서2차일반산업단지", "성서3": "성서3차일반산업단지", "성서5": "성서5차첨단산업단지"}
ZONES = ["공업지역", "주거지역", "상업지역", "녹지지역", "기타지역"]
SHARED = {"성서지방산업단지": "성서지방산업단지 1·2·3차 합계"}  # 등록공장현황이 차수를 나누지 않는 단지
OUTSIDE = {"왜관3"}  # 대구시 대기배출시설 자료에 없는 산단(경북 칠곡)
GRADES = ["1종", "2종", "3종", "4종", "5종"]
STOP = {"부품", "제품", "제조", "기타", "생산", "판매", "가공", "임가공", "외주가공", "및", "등", "외",  # 너무 흔해 산단을 가르지 못하는 말
        "부동산임대", "임대", "임대업"}  # 생산품이 아닌 말
SOURCES = [
    {"label": "한국산업단지공단 전국등록공장현황", "asof": "2025-12-31 기준", "url": "https://www.data.go.kr/data/15106170/fileData.do"},
    {"label": "대구광역시 대기오염물질배출시설 설치 사업장", "asof": "2025년 7월 기준", "url": "https://www.data.go.kr/data/15130161/fileData.do"},
    {"label": "산업단지 경계 브이월드", "asof": "2026-12-13 받음", "url": "https://www.vworld.kr"},
    {"label": "대구광역시 서구청 정보공개 회신(배출업소 현황)", "asof": "2026-12-01 기준", "url": ""},
    {"label": "국토교통부 산업단지 용도지역별 토지이용현황(산업입지정보시스템)", "asof": "2026년 10월 말 기준", "url": "https://www.data.go.kr/data/15123097/fileData.do"},
]


def product_words(products: list[str], top: int = 6) -> list[list]:
    """생산품 글을 쉼표·빗금·괄호로 나눠, 낱말이 나온 공장 수를 센다(한 공장에서 여러 번 나와도 1). 낱말 안 띄어쓰기는 붙인다."""
    c = Counter()
    for s in products:
        words = {re.sub(r"\s+", "", w) for w in re.split(r"[,/·()\[\]\n]+", s or "")}
        c.update(w for w in words if len(w) >= 2 and w not in STOP)
    return [[w, n] for w, n in sorted(c.items(), key=lambda kv: (-kv[1], kv[0]))[:top]]


def factory_stats(rows) -> dict:
    """rows: 등록공장현황 줄(단지명, 생산품). 단지명마다 공장 수와 생산품 낱말. 회사 이름은 읽지 않는다."""
    by = {}
    for r in rows:
        by.setdefault((r.get("단지명") or "").strip(), []).append(r.get("생산품") or "")
    return {d: {"factories": len(ps), "products": product_words(ps)} for d, ps in by.items() if d}


def industry_name(v) -> str:
    """업종 이름. 비었으면 '업종 기록 없음'. 띄어쓰기만 다른 이름(도장및기타피막처리업)은 띄어 쓴 이름으로 모은다."""
    s = str(v).strip() if v is not None else ""
    if not s or s.lower() == "nan":
        return "업종 기록 없음"
    return SPACED.get(re.sub(r"\s+", "", s), s)


SPACED = {}  # 띄어쓰기 뺀 이름 → 띄어 쓴 이름(read_emitters 가 채운다)


def emitter_stats(records) -> dict:
    """records: (산단 이름, 업종, 종별). 산단마다 사업장 수, 많은 업종 5개, 1~5종 수."""
    out = {}
    for park, industry, grade in records:
        e = out.setdefault(park, {"total": 0, "industry": Counter(), "grade": Counter()})
        e["total"] += 1
        e["industry"][industry_name(industry)] += 1
        e["grade"][grade] += 1
    return {p: {"total": e["total"], "industry": [[k, n] for k, n in sorted(e["industry"].items(), key=lambda kv: (-kv[1], kv[0]))[:5]],
                "grade": [e["grade"].get(g, 0) for g in GRADES]} for p, e in out.items()}


def landuse_stats(rows) -> dict:
    """rows: 용도지역 표의 줄(단지명, 계, 공업·주거·상업·녹지·기타 면적 ㎡). 우리 산단(브이월드 이름)마다 {"total": 계, "area": [5개 면적]}."""
    out = {}
    for r in rows:
        name = str(r[0]).strip()
        for dan, head in LANDUSE_NAMES.items():
            if name.startswith(head) and dan not in out:
                out[dan] = {"total": round(float(r[1])), "area": [round(float(v)) for v in r[2:7]]}
    return out


def seogu_stats(air: list[tuple], odor: list[tuple]) -> dict:
    """air: 대기·폐수배출업소 줄 (사업장명, 하루 조업시간). odor: 악취배출업소 줄 (사업장명,).
    사업장 이름으로 겹친 줄을 1곳으로 센 수만 돌려준다(이름은 내보내지 않는다)."""
    hours = {}
    for name, h in air:
        hours[name] = max(hours.get(name, 0), int(h or 0))
    return {"asof": "2026-12-01 기준", "odor": len({r[0] for r in odor}), "sites": len(hours),
            "allday": sum(h >= 24 for h in hours.values()), "partday": sum(0 < h < 24 for h in hours.values())}


def build(fstats: dict, estats: dict, kinds: dict, lstats: dict | None = None, seogu: dict | None = None) -> dict:
    """산단(지도 이름)마다 화면에 보일 값. 자료가 없는 칸은 None(화면이 '자료 없음'으로 보인다)."""
    parks = {}
    for dan, (name, official) in PARKS.items():
        f = fstats.get(official)
        parks[name] = {
            "official": official, "type": kinds.get(dan, ""),
            "factories": {**f, **({"shared": SHARED[official]} if official in SHARED else {})} if f else None,
            "emitters": None if dan in OUTSIDE else estats.get(name, {"total": 0, "industry": [], "grade": [0] * len(GRADES)}),
            "landuse": (lstats or {}).get(dan),
            **({"seogu": seogu} if seogu and name == SEOGU_PARK else {}),
        }
    return {"meta": {"sources": SOURCES, "grades": GRADES, "zones": ZONES,
                     "note": "산단별 집계만 담는다. 회사 이름·주소·좌표는 넣지 않는다. 대기배출시설은 영업 중이고 좌표가 있는 사업장만 센다."},
            "parks": parks}


def read_factories() -> list[dict]:
    raw = FACTORIES.read_bytes()
    try:
        txt = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        txt = raw.decode("cp949")
    wanted = {official for _, official in PARKS.values()}
    return [{"단지명": r["단지명"], "생산품": r["생산품"]} for r in csv.DictReader(io.StringIO(txt)) if (r.get("단지명") or "").strip() in wanted]


def read_emitters(geoms: dict) -> list[tuple]:
    """geoms: {지도 이름: 경위도 도형}. 영업 중이고 좌표가 있는 사업장이 어느 산단 안인지 가른다."""
    import pandas as pd
    import shapely
    from pyproj import Transformer

    warnings.filterwarnings("ignore", category=UserWarning)  # 엑셀 기본 서식 경고
    df = pd.read_excel(EMITTERS)
    df = df[df["영업상태명"].astype(str).str.startswith("영업")].dropna(subset=["좌표정보X(EPSG5174)", "좌표정보Y(EPSG5174)"])
    lon, lat = Transformer.from_crs(5174, 4326, always_xy=True).transform(df["좌표정보X(EPSG5174)"].values, df["좌표정보Y(EPSG5174)"].values)
    for v in df["업종구분명"].dropna().astype(str):  # 띄어 쓴 이름을 기준으로 삼는다
        if " " in v.strip():
            SPACED.setdefault(re.sub(r"\s+", "", v), v.strip())
    out = []
    for name, g in geoms.items():
        inside = shapely.contains_xy(g, lon, lat)
        out += [(name, str(r["업종구분명"]), str(r["종별명"])) for (_, r), hit in zip(df.iterrows(), inside) if hit]
    return out


def read_seogu() -> dict:
    """서구청 정보공개 회신 표: 시트 1 대기·폐수배출업소(연번·구분·사업장명·소재지·단지·업종·종·조업시간·가동일수), 시트 2 악취배출업소."""
    import openpyxl

    wb = openpyxl.load_workbook(SEOGU, read_only=True)
    air, odor = [[r for r in ws.iter_rows(min_row=3, values_only=True) if r[0]] for ws in wb.worksheets[:2]]
    return seogu_stats([(r[2], r[7]) for r in air], [(r[2],) for r in odor])


def read_landuse() -> list:
    """용도지역 표(.xls)에서 단지 줄만: [단지명, 계, 공업, 주거, 상업, 녹지, 기타]. 합계 줄('총', '일반  16개')과 '◇' 하위 줄은 뺀다."""
    import xlrd

    sh = xlrd.open_workbook(LANDUSE).sheet_by_index(0)
    rows = []
    for i in range(sh.nrows):
        v = [c.value for c in sh.row(i)][1:]
        name = str(v[0]).strip()
        if len(v) >= 10 and isinstance(v[4], float) and name and not name.startswith("◇") and v[2]:  # 시도 칸이 있어야 단지 줄
            rows.append([name, v[4], *v[5:10]])
    return rows


def main():
    from shapely.geometry import shape
    from shapely.ops import unary_union

    fc = json.loads(BOUNDARY.read_text(encoding="utf-8"))["features"]
    geoms = {name: unary_union([shape(f["geometry"]) for f in fc if f["properties"]["dan_name"] == dan]) for dan, (name, _) in PARKS.items()}
    kinds = {f["properties"]["dan_name"]: f["properties"].get("cat_nam", "") for f in fc}
    data = build(factory_stats(read_factories()), emitter_stats(read_emitters(geoms)), kinds, landuse_stats(read_landuse()), read_seogu())
    OUT.write_text("// scripts/export_park_info.py 가 만든 파일이다. 직접 고치지 않는다. 산단별 집계 숫자만 담는다.\n"
                   "window.SUMGIL_PARKS = " + json.dumps(data, ensure_ascii=False, separators=(",", ":")) + ";\n", encoding="utf-8")
    for name, p in data["parks"].items():
        f, e = p["factories"], p["emitters"]
        print(f"{name}: 등록 공장 {f['factories'] if f else '자료 없음'} · 대기배출시설 {e['total'] if e else '자료 없음'}"
              + (f" · {e['grade']}" if e else "") + f" · 용도지역 {p['landuse']['area'] if p['landuse'] else '자료 없음'}")
    print(f"저장: {OUT.relative_to(ROOT)} ({OUT.stat().st_size:,} bytes)")


if __name__ == "__main__":
    main()
