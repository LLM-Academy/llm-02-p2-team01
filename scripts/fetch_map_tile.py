"""브이월드 2D 데이터 — 지도만 넓힌 칸(geo_local.MAP_TILES, 예: 다사읍)의 3D 지도 원자료.

실행: .venv/bin/python scripts/fetch_map_tile.py dasa            (이미 받은 파일은 건너뛴다)
      .venv/bin/python scripts/fetch_map_tile.py dasa --force    (다시 받는다)
결과: data/raw/map_tiles/<칸 이름>/
      bldginfo.geojson       건물 외곽선·층수 (LT_C_BLDGINFO, GIS건물통합정보)        scripts/fetch_buildings.py 와 같은 방식(500m 칸으로 나눠 받기)
      roads_moctlink.json    도로 이름·등급 (LT_L_MOCTLINK)                           ┐
      roads_centerline.json  도로 폭·차로 수 (LT_L_N3A0020000)                        │ scripts/fetch_layers.py 와 같은 레이어
      green_facility.json    공원·녹지 (LT_C_UPISUQ153)                               │
      green_zone.json        녹지지역 (LT_C_UQ111)                                    ┘
      rivers.json            하천 면 (LT_C_WKMSTRM)                                   scripts/fetch_boundaries.py 와 같은 레이어
      damdan.json            산업단지 경계 (LT_C_DAMDAN)                              공장 건물 높이(층당 5m)를 고를 때만 쓴다
      ri.json                법정리 경계 (LT_C_ADRI_INFO)                             RI_OF 의 읍·면 안 리만 남긴다(지도에 리 이름을 쓴다)
필요: .env 의 VWORLD_KEY

이 칸은 지도만 보여 주고 확산 계산은 하지 않는다. 화면용 자료는 scripts/export_map_tile.py 가 만든다.
무료 API 호출을 아끼려고 받은 원자료는 파일로 두고 다시 쓴다.
데이터 라벨: 공개 데이터(브이월드). 키 값은 출력하지 않는다.
"""
import hashlib
import json
import os
import sys
import time
from pathlib import Path

import requests
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import geo_local as G  # noqa: E402
from fetch_layers import LAYERS, fetch  # noqa: E402

URL = "https://api.vworld.kr/req/data"
OUT_ROOT = ROOT / "data" / "raw" / "map_tiles"
BLDG_TILES = 16  # 8km 칸을 500m 칸으로 나눠 받는다(한 번에 1,000건까지)
BOUNDARY = {"rivers.json": "LT_C_WKMSTRM", "damdan.json": "LT_C_DAMDAN"}
# 칸마다 리 경계를 받을 읍·면(전체 이름에 든 낱말). 다사읍은 행정 경계로는 읍 하나라 법정리로 나눠 보여 준다(2026-12-12 결정)
RI_OF = {"dasa": " 다사읍 "}


def out_dir(name: str) -> Path:
    return OUT_ROOT / name


def save(path: Path, feats: list[dict]) -> None:
    path.write_text(json.dumps({"type": "FeatureCollection", "features": feats}, ensure_ascii=False))
    print(f"  → {path.relative_to(ROOT)} ({len(feats):,}개, {path.stat().st_size / 1e6:.1f}MB)", flush=True)


def fetch_buildings(name: str, key: str) -> list[dict]:
    w, s, e, n = G.tile_bbox_lonlat(name, 100)
    feats, seen = [], set()
    for i in range(BLDG_TILES):
        for j in range(BLDG_TILES):
            x0, y0 = w + (e - w) * i / BLDG_TILES, s + (n - s) * j / BLDG_TILES
            box = f"BOX({x0},{y0},{x0 + (e - w) / BLDG_TILES},{y0 + (n - s) / BLDG_TILES})"
            page = 1
            while True:
                p = dict(service="data", request="GetFeature", data="LT_C_BLDGINFO", key=key, domain="localhost",
                         geomFilter=box, format="json", size=1000, page=page, crs="EPSG:4326",
                         geometry="true", attribute="true")
                res = requests.get(URL, params=p, timeout=60).json()["response"]
                if res["status"] == "NOT_FOUND":
                    break
                if res["status"] != "OK":
                    raise SystemExit(f"브이월드 오류: {res.get('error', {}).get('text', res['status'])}")
                for ft in res["result"]["featureCollection"]["features"]:
                    h = hashlib.md5(json.dumps(ft["geometry"]["coordinates"]).encode()).hexdigest()
                    if h not in seen:  # 칸 경계에 걸친 건물은 두 번 받힐 수 있다
                        seen.add(h)
                        feats.append(ft)
                if page >= int(res["page"]["total"]):
                    break
                page += 1
                time.sleep(0.1)
            done = i * BLDG_TILES + j + 1
            if done % 32 == 0:
                print(f"  건물 칸 {done}/{BLDG_TILES ** 2}: 누적 {len(feats):,}동", flush=True)
    return feats


def main() -> None:
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    force = "--force" in sys.argv
    if len(args) != 1 or args[0] not in G.MAP_TILES:
        raise SystemExit(f"칸 이름을 하나 주세요: {', '.join(G.MAP_TILES)}")
    name = args[0]
    load_dotenv(ROOT / ".env")
    key = os.getenv("VWORLD_KEY")
    if not key:
        raise SystemExit(".env 에 VWORLD_KEY 가 없습니다.")
    out = out_dir(name)
    out.mkdir(parents=True, exist_ok=True)
    box = "BOX({},{},{},{})".format(*G.tile_bbox_lonlat(name, 200))
    jobs = [(fname, layer, keep) for fname, (layer, keep, _) in LAYERS.items()] + [(f, l, None) for f, l in BOUNDARY.items()]
    if name in RI_OF:
        jobs.append(("ri.json", "LT_C_ADRI_INFO", lambda p: RI_OF[name] in (p.get("full_nm") or "")))
    for fname, layer, keep in jobs:
        if (out / fname).exists() and not force:
            print(f"  {fname}: 이미 있어 건너뜀")
            continue
        feats = fetch(layer, key, box)
        if keep:
            feats = [f for f in feats if keep(f["properties"])]
        save(out / fname, feats)
    if (out / "bldginfo.geojson").exists() and not force:
        print("  bldginfo.geojson: 이미 있어 건너뜀")
    else:
        save(out / "bldginfo.geojson", fetch_buildings(name, key))


if __name__ == "__main__":
    main()
