"""브이월드 GIS건물통합정보(LT_C_BLDGINFO) — 모델 범위(염색산단 주변 3km) 건물 외곽선·높이·층수·용도.

실행: .venv/bin/python scripts/fetch_buildings.py
결과: data/raw/buildings/bldginfo.geojson  (위경도, 원자료 속성 그대로)
필요: .env 의 VWORLD_KEY

- 한 번에 1,000건까지라 범위를 작은 칸으로 나누고 쪽(page)을 넘겨 받는다.
- 칸 경계에 걸친 건물은 두 번 받힐 수 있어 외곽선이 같으면 하나만 남긴다.
- 데이터 라벨: 공개 데이터(국토교통부 GIS건물통합정보, 브이월드 제공).
- 키 값은 출력하지 않는다.
"""
import hashlib
import json
import math
import os
import time
from pathlib import Path

import pandas as pd
import requests
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data" / "raw" / "buildings" / "bldginfo.geojson"
URL = "https://api.vworld.kr/req/data"
HALF = 1600  # m, 모델 범위(1500) + 여유
TILES = 6


def main() -> None:
    load_dotenv(ROOT / ".env")
    key = os.getenv("VWORLD_KEY")
    if not key:
        raise SystemExit(".env 에 VWORLD_KEY 가 없습니다.")
    f = pd.read_csv(ROOT / "data" / "processed" / "factories_geo.csv").dropna(subset=["lat", "lon"])
    lat0, lon0 = f["lat"].mean(), f["lon"].mean()
    dlat, dlon = HALF / 110540, HALF / (111320 * math.cos(math.radians(lat0)))
    feats, seen = [], set()
    for i in range(TILES):
        for j in range(TILES):
            x0 = lon0 - dlon + 2 * dlon * i / TILES
            y0 = lat0 - dlat + 2 * dlat * j / TILES
            box = f"BOX({x0},{y0},{x0 + 2 * dlon / TILES},{y0 + 2 * dlat / TILES})"
            page = 1
            while True:
                p = dict(service="data", request="GetFeature", data="LT_C_BLDGINFO", key=key, domain="localhost",
                         geomFilter=box, format="json", size=1000, page=page, crs="EPSG:4326",
                         geometry="true", attribute="true")
                res = requests.get(URL, params=p, timeout=30).json()["response"]
                if res["status"] == "NOT_FOUND":
                    break
                if res["status"] != "OK":
                    raise SystemExit(f"브이월드 오류: {res.get('error', {}).get('text', res['status'])}")
                for ft in res["result"]["featureCollection"]["features"]:
                    h = hashlib.md5(json.dumps(ft["geometry"]["coordinates"]).encode()).hexdigest()
                    if h not in seen:
                        seen.add(h)
                        feats.append(ft)
                total = int(res["page"]["total"])
                if page >= total:
                    break
                page += 1
                time.sleep(0.1)
            print(f"  칸 {i * TILES + j + 1}/{TILES * TILES}: 누적 {len(feats):,}동")
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps({"type": "FeatureCollection", "features": feats}, ensure_ascii=False))
    print(f"저장: {OUT.relative_to(ROOT)} ({len(feats):,}동, {OUT.stat().st_size / 1e6:.1f}MB)")


if __name__ == "__main__":
    main()
