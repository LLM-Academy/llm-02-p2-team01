"""공공시설(관공서·공공기관·도서관·문화·체육·복지 시설) 이름과 자리 — 3D 지도의 장소 찾기에 넣을 공개 자료를 받는다.

실행: .venv/bin/python scripts/fetch_public_places.py          (받은 뒤 scripts/export_places.py 를 돌리면 화면 자료에 들어간다)
      .venv/bin/python scripts/fetch_public_places.py dasa     지도만 넓힌 칸(geo_local.MAP_TILES)
결과: data/raw/public_places/vworld_places.json   원자료(공공시설 후보만, 받은 날짜 포함)
      data/raw/map_tiles/<칸>/vworld_places.json   칸 이름을 주었을 때
필요: .env 의 VWORLD_KEY

- 자료: 브이월드 검색 API(type=place, 국토교통부). 3D 범위(scripts/geo_local.py) 안에서 낱말(KEYWORDS)마다 한 번씩 찾고 결과를 저장해 둔다.
- 검색 API 는 낱말이 있어야 찾으므로, 공공시설 이름에 들어가는 낱말을 넓게 넣고 분류(category)로 다시 거른다.
- 원자료에는 분류가 공공시설 후보(CANDIDATE)인 것만 남긴다. 가게·학원 같은 사업장 장소는 저장소에 두지 않는다.
- 위치를 알리면 안 되는 보호 시설(쉼터 등, export_places.SHELTER_NAME)은 원자료에도 남기지 않는다.
- 어떤 것을 화면에 싣는지(종류 나누기, 냄새 시설·보호 시설 이름 빼기, 같은 곳 합치기)는 scripts/export_places.py 가 정한다.
"""
import datetime as dt
import json
import os
import re
import sys
import time
from pathlib import Path

import requests
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import geo_local as G  # noqa: E402
from export_places import SHELTER_NAME  # noqa: E402

RAW = ROOT / "data" / "raw" / "public_places" / "vworld_places.json"
URL = "https://api.vworld.kr/req/search"
PAGE = 1000  # 한 번에 받는 수(검색 API 가 허용하는 최대)
KEYWORDS = [
    "행정복지센터", "주민센터", "구청", "시청", "군청", "경찰서", "지구대", "파출소", "치안센터", "소방서", "안전센터", "119",
    "우체국", "세무서", "법원", "검찰", "등기소", "보건소", "보건지소", "교육청", "교육지원청",
    "도서관", "박물관", "미술관", "기념관", "전시관", "역사관", "문화회관", "문화예술회관", "문화센터", "아트센터", "시민회관",
    "수영장", "체육관", "체육센터", "스포츠센터", "운동장", "경기장", "야구장", "축구장", "테니스장", "게이트볼", "풋살",
    "복지관", "치매안심센터", "고용", "청소년", "가족지원센터", "자원봉사",
    "공단", "공사", "진흥원", "센터", "지사", "본부", "사업소",
]
# 분류 이름에 이 말이 들어 있으면 공공시설 후보로 원자료에 남긴다
CANDIDATE = re.compile(
    "행정기관|공공기관|도서관|박물관|미술관|전시관|생활스포츠시설|전문스포츠시설|경기장운영업|공연시설운영업|생활문화센터|사회교육시설"
    "|복지관|치매안심센터|고용센터|고용복지플러스센터|청소년수련시설|가족지원센터|자원봉사자센터|청소년상담복지센터|공중보건의료업|법원|검찰")


def search(key: str, q: str, bbox: tuple[float, float, float, float]) -> list[dict]:
    """낱말 하나로 찾은 장소 전부(여러 쪽이면 끝까지)."""
    w, s, e, n = bbox
    items, page = [], 1
    while True:
        r = requests.get(URL, timeout=30, params={
            "service": "search", "request": "search", "version": "2.0", "crs": "EPSG:4326", "size": PAGE, "page": page,
            "bbox": f"{w},{s},{e},{n}", "query": q, "type": "place", "format": "json", "errorformat": "json", "key": key})
        r.raise_for_status()
        res = json.loads(r.text, strict=False)["response"]  # 이름에 줄바꿈 같은 제어 문자가 섞여 오기도 한다
        if res.get("status") == "NOT_FOUND":
            return items
        if res.get("status") != "OK":
            raise SystemExit(f"브이월드 검색 실패({q}): {res.get('status')} {str(res.get('error', ''))[:200]}")
        items += res["result"]["items"]
        if page >= int(res["page"]["total"]):
            return items
        page += 1
        time.sleep(0.3)


def slim(item: dict) -> dict | None:
    """원자료에 남길 칸만. 좌표가 없으면 None."""
    try:
        lon, lat = float(item["point"]["x"]), float(item["point"]["y"])
    except (KeyError, TypeError, ValueError):
        return None
    addr = item.get("address") or {}
    return {"id": str(item.get("id", "")), "title": re.sub(r"\s+", " ", item.get("title") or "").strip(),
            "category": (item.get("category") or "").strip(), "road": addr.get("road") or "", "parcel": addr.get("parcel") or "",
            "lon": round(lon, 6), "lat": round(lat, 6)}


def main() -> None:
    load_dotenv(ROOT / ".env")
    key = os.getenv("VWORLD_KEY")
    if not key:
        raise SystemExit(".env 에 VWORLD_KEY 가 없습니다.")
    tile = sys.argv[1] if len(sys.argv) > 1 else None
    if tile and tile not in G.MAP_TILES:
        raise SystemExit(f"칸 이름은 {', '.join(G.MAP_TILES)} 가운데 하나예요.")
    bbox = G.tile_bbox_lonlat(tile, 0) if tile else G.bbox_lonlat(0)
    out = ROOT / "data" / "raw" / "map_tiles" / tile / "vworld_places.json" if tile else RAW
    found, hits = {}, {}
    for q in KEYWORDS:
        got = [s for s in map(slim, search(key, q, bbox)) if s and s["id"] and s["title"]]
        keep = [s for s in got if CANDIDATE.search(s["category"]) and not SHELTER_NAME.search(s["title"])]
        hits[q] = [len(got), len(keep)]
        for s in keep:
            found[s["id"]] = s
        print(f"  {q}: {len(got)}건 중 후보 {len(keep)}건")
        time.sleep(0.3)
    raw = {
        "source": "브이월드 검색 API(type=place), 국토교통부",
        "fetched": dt.datetime.now(dt.timezone(dt.timedelta(hours=9))).strftime("%Y-%m-%d"),
        "bbox": [round(v, 5) for v in bbox], "keywords": hits,
        "items": sorted(found.values(), key=lambda s: (s["category"], s["title"], s["id"])),
    }
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(raw, ensure_ascii=False, indent=0), encoding="utf-8")
    print(f"공공시설 후보 {len(raw['items'])}건 → {out.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
