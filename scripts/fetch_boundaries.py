"""브이월드 2D 데이터 — 계산 범위 전체(16km × 9.6km 직사각형, geo_local.py)의 경계 자료.

경계 자료는 작아서 원자료 칸(geo_local.RAW_PARTS)으로 나누지 않고 계산 범위 전체를 한 번에 받는다(레이어마다 몇 쪽).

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
import os
import sys
from pathlib import Path

import requests
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data" / "raw" / "boundary"
sys.path.insert(0, str(ROOT / "scripts"))
import geo_local as G  # noqa: E402

LAYERS = {"emd_bbox.json": "LT_C_ADEMD_INFO", "rivers_bbox.json": "LT_C_WKMSTRM", "damdan_bbox.json": "LT_C_DAMDAN"}


def main() -> None:
    load_dotenv(ROOT / ".env")
    key = os.getenv("VWORLD_KEY")
    if not key:
        raise SystemExit(".env 에 VWORLD_KEY 가 없습니다.")
    box = "BOX({},{},{},{})".format(*G.bbox_lonlat(200))
    OUT.mkdir(parents=True, exist_ok=True)
    for fname, layer in LAYERS.items():
        feats, page = [], 1
        while True:  # 한 번에 1,000개까지라 쪽을 넘겨 받는다
            p = dict(service="data", request="GetFeature", data=layer, key=key, domain="localhost", geomFilter=box,
                     format="json", size=1000, page=page, crs="EPSG:4326", geometry="true", attribute="true")
            res = requests.get("https://api.vworld.kr/req/data", params=p, timeout=60).json()["response"]
            if res["status"] != "OK":
                print(f"  {layer}: {res['status']} {res.get('error', {}).get('text', '')}")
                break
            feats += res["result"]["featureCollection"]["features"]
            if page >= int(res["page"]["total"]):
                break
            page += 1
        if not feats:
            continue
        fc = {"type": "FeatureCollection", "features": feats}
        (OUT / fname).write_text(json.dumps(fc, ensure_ascii=False))
        names = sorted({next((v for k, v in ft["properties"].items() if k in ("full_nm", "riv_nm", "dan_name")), "?")
                        for ft in fc["features"]})
        print(f"  {layer}: {len(fc['features'])}개 → {fname}  {names}")


if __name__ == "__main__":
    main()
