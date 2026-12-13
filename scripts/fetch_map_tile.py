"""브이월드 2D 데이터 — 넓힌 원자료 칸(geo_local.RAW_PARTS 의 dasa·north)의 3D 지도 원자료.

실행: .venv/bin/python scripts/fetch_map_tile.py north            (이미 받은 파일은 건너뛴다)
      .venv/bin/python scripts/fetch_map_tile.py north --force    (다시 받는다)
결과: data/raw/map_tiles/<칸 이름>/
      bldginfo.geojson       건물 외곽선·층수 (LT_C_BLDGINFO, GIS건물통합정보)        scripts/fetch_buildings.py 와 같은 방식(약 500m 네모로 나눠 받기)
      roads_moctlink.json    도로 이름·등급 (LT_L_MOCTLINK)                           ┐
      roads_centerline.json  도로 폭·차로 수 (LT_L_N3A0020000)                        │ scripts/fetch_layers.py 와 같은 레이어
      green_facility.json    공원·녹지 (LT_C_UPISUQ153)                               │
      green_zone.json        녹지지역 (LT_C_UQ111)                                    ┘
      ri.json                법정리 경계 (LT_C_ADRI_INFO)                             RI_OF 에 적은 칸만. 읍·면 안 리만 남긴다(지도에 리 이름을 쓴다)
필요: .env 의 VWORLD_KEY

처음 범위(main)는 fetch_buildings.py·fetch_layers.py 로 받는다. 칸마다 따로 받아 두고 화면 자료를 만들 때 합친다.
하천·산업단지·법정동·행정동 경계는 계산 범위 전체를 한 번에 받으므로(fetch_boundaries.py, fetch_admdong.py) 여기서 받지 않는다.
장소는 export_places.py(오픈스트리트맵)와 fetch_public_places.py <칸>(브이월드 검색)이, 지번은 fetch_parcels.py <칸> 이 받는다.
무료 API 호출을 아끼려고 받은 원자료는 파일로 두고 다시 쓴다.
데이터 라벨: 공개 데이터(브이월드). 키 값은 출력하지 않는다.
"""
import json
import os
import sys
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import fetch_buildings  # noqa: E402
import geo_local as G  # noqa: E402
from fetch_layers import LAYERS, fetch  # noqa: E402

# 칸마다 리 경계를 받을 읍·면(전체 이름에 든 낱말). 다사읍은 행정 경계로는 읍 하나라 법정리로 나눠 보여 준다(2026-12-12 결정)
RI_OF = {"dasa": " 다사읍 "}
PARTS = [n for n in G.RAW_PARTS if n != "main"]


def save(path: Path, feats: list[dict]) -> None:
    path.write_text(json.dumps({"type": "FeatureCollection", "features": feats}, ensure_ascii=False))
    print(f"  → {path.relative_to(ROOT)} ({len(feats):,}개, {path.stat().st_size / 1e6:.1f}MB)", flush=True)


def main() -> None:
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    force = "--force" in sys.argv
    if len(args) != 1 or args[0] not in PARTS:
        raise SystemExit(f"칸 이름을 하나 주세요: {', '.join(PARTS)}")
    name = args[0]
    load_dotenv(ROOT / ".env")
    key = os.getenv("VWORLD_KEY")
    if not key:
        raise SystemExit(".env 에 VWORLD_KEY 가 없습니다.")
    out = G.part_dir(name)
    out.mkdir(parents=True, exist_ok=True)
    box = "BOX({},{},{},{})".format(*G.part_bbox_lonlat(name, 200))
    jobs = [(fname, layer, keep) for fname, (layer, keep, _) in LAYERS.items()]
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
        save(out / "bldginfo.geojson", fetch_buildings.fetch(key, name))


if __name__ == "__main__":
    main()
