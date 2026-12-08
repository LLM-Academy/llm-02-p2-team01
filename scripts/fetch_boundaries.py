"""브이월드 2D 데이터 — 모델 범위(염색산단 주변 3km)의 경계 자료.

실행: .venv/bin/python scripts/fetch_boundaries.py
결과: data/raw/boundary/
      emd_bbox.json     법정동 경계 (LT_C_ADEMD_INFO)
      rivers_bbox.json  하천 중심선 (LT_C_WKMSTRM)  금호강·달서천 등
      damdan_bbox.json  산업단지 경계 (LT_C_DAMDAN)  대구염색일반산업단지 등
필요: .env 의 VWORLD_KEY  (브이월드는 domain 을 함께 보내야 통과한다)

데이터 라벨: 공개 데이터(브이월드).
키 값은 출력하지 않는다.
"""
import json
import math
import os
from pathlib import Path

import pandas as pd
import requests
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data" / "raw" / "boundary"
LAYERS = {"emd_bbox.json": "LT_C_ADEMD_INFO", "rivers_bbox.json": "LT_C_WKMSTRM", "damdan_bbox.json": "LT_C_DAMDAN"}
HALF = 1500


def main() -> None:
    load_dotenv(ROOT / ".env")
    key = os.getenv("VWORLD_KEY")
    if not key:
        raise SystemExit(".env 에 VWORLD_KEY 가 없습니다.")
    f = pd.read_csv(ROOT / "data" / "processed" / "factories_geo.csv").dropna(subset=["lat", "lon"])
    lat0, lon0 = f["lat"].mean(), f["lon"].mean()
    dlat, dlon = HALF / 110540, HALF / (111320 * math.cos(math.radians(lat0)))
    box = f"BOX({lon0 - dlon},{lat0 - dlat},{lon0 + dlon},{lat0 + dlat})"
    OUT.mkdir(parents=True, exist_ok=True)
    for fname, layer in LAYERS.items():
        p = dict(service="data", request="GetFeature", data=layer, key=key, domain="localhost", geomFilter=box,
                 format="json", size=1000, crs="EPSG:4326", geometry="true", attribute="true")
        res = requests.get("https://api.vworld.kr/req/data", params=p, timeout=30).json()["response"]
        if res["status"] != "OK":
            print(f"  {layer}: {res['status']} {res.get('error', {}).get('text', '')}")
            continue
        fc = res["result"]["featureCollection"]
        (OUT / fname).write_text(json.dumps(fc, ensure_ascii=False))
        names = sorted({next((v for k, v in ft["properties"].items() if k in ("full_nm", "riv_nm", "dan_name")), "?")
                        for ft in fc["features"]})
        print(f"  {layer}: {len(fc['features'])}개 → {fname}  {names}")


if __name__ == "__main__":
    main()
