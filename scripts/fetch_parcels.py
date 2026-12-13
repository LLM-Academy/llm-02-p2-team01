"""브이월드 연속지적도(LP_PA_CBND_BUBUN) — 원자료 칸(geo_local.RAW_PARTS) 하나의 지번 경계.
건물 모양을 건축물대장(지번 기준)과 잇고(export_buildings.py), 장소 찾기 주소를 만드는 데(export_address.py) 쓴다.

실행: .venv/bin/python scripts/fetch_parcels.py           (처음 범위 main)
      .venv/bin/python scripts/fetch_parcels.py north     (넓힌 칸. 관문동 북쪽처럼 예보 동이 새로 들어온 칸만 받으면 된다)
결과: main  → data/raw/parcels/cbnd.geojson           (위경도, 속성은 pnu·지번만)
      그 밖 → data/raw/parcels/cbnd_<칸>.geojson
필요: .env 의 VWORLD_KEY

- 한 번에 1,000건까지라 범위를 작은 칸으로 나누고 쪽을 넘겨 받는다. 칸 경계에 걸친 지번은 pnu 가 같으면 하나만 남긴다.
- pnu(19자리) = 법정동코드 10 + 대지구분 1(1 일반, 2 산) + 본번 4 + 부번 4.
- 데이터 라벨: 공개 데이터(국토교통부 연속지적도, 브이월드 제공). 지적도는 실제 땅 경계와 조금 어긋날 수 있다.
- 키 값은 출력하지 않는다.
"""
import json
import os
import sys
import time
from pathlib import Path

import requests
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data" / "raw" / "parcels" / "cbnd.geojson"
URL = "https://api.vworld.kr/req/data"
sys.path.insert(0, str(ROOT / "scripts"))
import geo_local as G  # noqa: E402
from fetch_buildings import split_counts  # noqa: E402  칸을 약 500m 네모로 나누는 방법은 건물과 같다


def out_path(part: str) -> Path:
    return OUT if part == "main" else OUT.with_name(f"cbnd_{part}.geojson")


def all_paths() -> list[Path]:
    """받아 둔 지번 파일 전부(칸 순서). 칸끼리 겹친 곳의 같은 지번은 읽는 쪽에서 pnu 로 하나만 남긴다."""
    return [p for p in (out_path(n) for n in G.RAW_PARTS) if p.exists()]


def get(params: dict) -> dict:
    for attempt in range(6):
        try:
            return requests.get(URL, params=params, timeout=90).json()["response"]
        except (requests.RequestException, ValueError, KeyError):
            time.sleep(3 * (attempt + 1))
    raise SystemExit("브이월드에서 지번 경계를 받지 못했습니다. 잠시 뒤 다시 실행하세요.")


def main() -> None:
    part = sys.argv[1] if len(sys.argv) > 1 else "main"
    if part not in G.RAW_PARTS:
        raise SystemExit(f"칸 이름은 {', '.join(G.RAW_PARTS)} 가운데 하나예요.")
    load_dotenv(ROOT / ".env")
    key = os.getenv("VWORLD_KEY")
    if not key:
        raise SystemExit(".env 에 VWORLD_KEY 가 없습니다.")
    w, s, e, n = G.part_bbox_lonlat(part, 100)
    ni, nj = split_counts(part)
    feats, seen = [], set()
    for i in range(ni):
        for j in range(nj):
            x0, y0 = w + (e - w) * i / ni, s + (n - s) * j / nj
            box = f"BOX({x0},{y0},{x0 + (e - w) / ni},{y0 + (n - s) / nj})"
            page = 1
            while True:
                res = get(dict(service="data", request="GetFeature", data="LP_PA_CBND_BUBUN", key=key, domain="localhost",
                               geomFilter=box, format="json", size=1000, page=page, crs="EPSG:4326",
                               geometry="true", attribute="true"))
                if res["status"] == "NOT_FOUND":
                    break
                if res["status"] != "OK":
                    raise SystemExit(f"브이월드 오류: {res.get('error', {}).get('text', res['status'])}")
                for ft in res["result"]["featureCollection"]["features"]:
                    pnu = ft["properties"].get("pnu")
                    if pnu and pnu not in seen:
                        seen.add(pnu)
                        feats.append({"type": "Feature", "geometry": ft["geometry"],
                                      "properties": {"pnu": pnu, "jibun": ft["properties"].get("jibun")}})
                if page >= int(res["page"]["total"]):
                    break
                page += 1
                time.sleep(0.1)
            if (i * nj + j + 1) % 16 == 0:
                print(f"  네모 {i * nj + j + 1}/{ni * nj}: 누적 {len(feats):,}필지", flush=True)
    out = out_path(part)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps({"type": "FeatureCollection", "features": feats}, ensure_ascii=False))
    print(f"저장: {out.relative_to(ROOT)} ({len(feats):,}필지, {out.stat().st_size / 1e6:.1f}MB)")


if __name__ == "__main__":
    main()
