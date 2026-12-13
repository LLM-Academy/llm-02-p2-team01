"""브이월드 2D 데이터 — 3D 지도에 깔 도로·녹지 레이어 원자료(처음 범위 main 칸 8km, geo_local.RAW_PARTS).

실행: .venv/bin/python scripts/fetch_layers.py
      (넓힌 칸 dasa·north 의 같은 레이어는 scripts/fetch_map_tile.py <칸> 이 data/raw/map_tiles/<칸>/ 에 받는다)
결과: data/raw/layers/
      roads_moctlink.json   도로 링크 (LT_L_MOCTLINK, 국가교통정보 표준노드링크)  선 · 도로 이름·등급·제한속도
      roads_centerline.json 도로중심선 (LT_L_N3A0020000, 국토지리정보원 연속수치지형도) 선 · 도로구분·차로 수·도로 폭·포장·일방통행(골목길 포함)
      green_facility.json   공원·녹지 (LT_C_UPISUQ153, 도시계획 공간시설)          면 · 공원·녹지·광장 등
      green_zone.json       녹지지역 (LT_C_UQ111, 용도지역 중 이름에 '녹지'가 든 것) 면 · 자연·생산·보전녹지
필요: .env 의 VWORLD_KEY  (브이월드는 domain 을 함께 보내야 통과한다)

데이터 라벨: 공개 데이터(브이월드). 도시계획 자료라 계획만 있고 아직 만들지 않은 시설이 섞여 있다
(green_facility 의 exc_nam 이 '집행완료'가 아닌 것). 화면에 깔 때 걸러 쓴다.
키 값은 출력하지 않는다.
"""
import json
import os
import sys
from collections import Counter
from pathlib import Path

import requests
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data" / "raw" / "layers"
sys.path.insert(0, str(ROOT / "scripts"))
import geo_local as G  # noqa: E402

# 파일 이름: (레이어, 남길 조건, 요약에 쓸 속성)
LAYERS = {
    "roads_moctlink.json": ("LT_L_MOCTLINK", None, "rd_rank_h"),
    "roads_centerline.json": ("LT_L_N3A0020000", None, "rddv"),
    "green_facility.json": ("LT_C_UPISUQ153", None, "dgm_nm"),
    "green_zone.json": ("LT_C_UQ111", lambda p: "녹지" in (p.get("uname") or ""), "uname"),
}


def fetch(layer: str, key: str, box: str) -> list[dict]:
    feats, page = [], 1
    while True:  # 한 번에 1,000개까지라 쪽을 넘겨 받는다
        p = dict(service="data", request="GetFeature", data=layer, key=key, domain="localhost", geomFilter=box,
                 format="json", size=1000, page=page, crs="EPSG:4326", geometry="true", attribute="true")
        res = requests.get("https://api.vworld.kr/req/data", params=p, timeout=90).json()["response"]
        if res["status"] != "OK":
            print(f"  {layer}: {res['status']} {res.get('error', {}).get('text', '')}")
            break
        feats += res["result"]["featureCollection"]["features"]
        if page >= int(res["page"]["total"]):
            break
        page += 1
    return feats


def main() -> None:
    load_dotenv(ROOT / ".env")
    key = os.getenv("VWORLD_KEY")
    if not key:
        raise SystemExit(".env 에 VWORLD_KEY 가 없습니다.")
    box = "BOX({},{},{},{})".format(*G.part_bbox_lonlat("main", 200))
    OUT.mkdir(parents=True, exist_ok=True)
    only = set(sys.argv[1:])  # 파일 이름을 주면 그것만 다시 받는다 (예: python scripts/fetch_layers.py roads_centerline.json)
    for fname, (layer, keep, attr) in LAYERS.items():
        if only and fname not in only:
            continue
        feats = fetch(layer, key, box)
        if keep:
            feats = [f for f in feats if keep(f["properties"])]
        if not feats:
            continue
        path = OUT / fname
        path.write_text(json.dumps({"type": "FeatureCollection", "features": feats}, ensure_ascii=False))
        kinds = Counter(f["properties"].get(attr) or "?" for f in feats).most_common(8)
        print(f"  {layer}: {len(feats):,}개 → {fname} ({path.stat().st_size / 1e6:.1f}MB)  {kinds}")


if __name__ == "__main__":
    main()
