"""브이월드 연속지적도(LP_PA_CBND_BUBUN) — 모델 범위(8km) 지번 경계. 건물 모양을 건축물대장(지번 기준)과 잇는 데 쓴다.

실행: .venv/bin/python scripts/fetch_parcels.py
결과: data/raw/parcels/cbnd.geojson  (위경도, 속성은 pnu·지번만)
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
TILES = 16  # 8km 범위를 500m 칸으로 나눈다
sys.path.insert(0, str(ROOT / "scripts"))
import geo_local as G  # noqa: E402


def get(params: dict) -> dict:
    for attempt in range(6):
        try:
            return requests.get(URL, params=params, timeout=90).json()["response"]
        except (requests.RequestException, ValueError, KeyError):
            time.sleep(3 * (attempt + 1))
    raise SystemExit("브이월드에서 지번 경계를 받지 못했습니다. 잠시 뒤 다시 실행하세요.")


def main() -> None:
    load_dotenv(ROOT / ".env")
    key = os.getenv("VWORLD_KEY")
    if not key:
        raise SystemExit(".env 에 VWORLD_KEY 가 없습니다.")
    w, s, e, n = G.bbox_lonlat(100)
    feats, seen = [], set()
    for i in range(TILES):
        for j in range(TILES):
            x0, y0 = w + (e - w) * i / TILES, s + (n - s) * j / TILES
            box = f"BOX({x0},{y0},{x0 + (e - w) / TILES},{y0 + (n - s) / TILES})"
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
            if (i * TILES + j + 1) % 16 == 0:
                print(f"  칸 {i * TILES + j + 1}/{TILES * TILES}: 누적 {len(feats):,}필지", flush=True)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps({"type": "FeatureCollection", "features": feats}, ensure_ascii=False))
    print(f"저장: {OUT.relative_to(ROOT)} ({len(feats):,}필지, {OUT.stat().st_size / 1e6:.1f}MB)")


if __name__ == "__main__":
    main()
