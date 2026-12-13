"""행정동 경계(admdongkor) — 계산 범위(16km × 9.6km 직사각형, geo_local.py)에 걸친 행정동만 골라 저장한다.

실행: .venv/bin/python scripts/fetch_admdong.py            (약 35MB를 임시 폴더에 받아 고른 뒤 지운다)
      .venv/bin/python scripts/fetch_admdong.py <받아 둔 geojson>   (이미 받은 파일로 다시 만들 때)
결과: data/raw/boundary/admdong_bbox.json   GeoJSON. meta 에 출처·판·받은 날, features 에 행정동마다
      adm_nm(이름) · adm_cd2(행정안전부 행정기관코드 10자리) · adm_cd(통계청 코드 8자리) · sggnm(구·군)
      서구·북구는 예보 동 구역(admdong_zones.py)에, 다른 구·군은 이웃 동 이름표(export_nearby.py)에 쓴다.

브이월드에는 행정동 경계가 없다(경계 서비스는 시도·시군구·법정동·리 4종). 그래서 이 자료를 쓴다.
이 자료의 선은 실제 경계와 어긋나는 곳이 있어(자료 설명서에도 적혀 있다) 그대로 쓰지 않는다:
동 바깥 경계는 브이월드 법정동 경계를 쓰고, 한 법정동이 여러 행정동으로 나뉘는 곳의 안쪽 선에만 쓴다(odor_model_v1.py).

데이터 라벨: 공개 데이터. 출처 표기(자료 라이선스가 요구하는 문장)는 아래 ATTRIBUTION.
"""
import json
import sys
import tempfile
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import requests

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data" / "raw" / "boundary" / "admdong_bbox.json"
sys.path.insert(0, str(ROOT / "scripts"))
import geo_local as G  # noqa: E402
VERSION = "ver20261001"
URL = f"https://raw.githubusercontent.com/vuski/admdongkor/master/{VERSION}/HangJeongDong_{VERSION}.geojson"
ATTRIBUTION = ("본 데이터는 통계청 통계지리정보서비스(SGIS, https://sgis.kostat.go.kr)에서 공공누리 제1유형으로 개방한 행정동 경계를 "
               "가공한 것이며(가공: vuski/admdongkor, https://github.com/vuski/admdongkor), CC BY 4.0으로 배포됩니다.")
KEEP = ("adm_nm", "adm_cd2", "adm_cd", "sggnm")


def pick(src: Path) -> dict:
    from shapely.geometry import box, shape
    area = box(*G.bbox_lonlat(200))  # 법정동 경계(fetch_boundaries.py)와 같은 범위
    feats = []
    for ft in json.loads(src.read_text(encoding="utf-8"))["features"]:
        p = ft["properties"]
        if shape(ft["geometry"]).intersects(area):
            feats.append({"type": "Feature", "properties": {k: p[k] for k in KEEP}, "geometry": ft["geometry"]})
    feats.sort(key=lambda ft: ft["properties"]["adm_cd2"])
    meta = {"source": URL, "version": VERSION, "license": "CC BY 4.0", "attribution": ATTRIBUTION,
            "fetched": datetime.now(ZoneInfo("Asia/Seoul")).strftime("%Y-%m-%d"), "crs": "EPSG:4326"}
    return {"type": "FeatureCollection", "meta": meta, "features": feats}


def main() -> None:
    if len(sys.argv) > 1:
        fc = pick(Path(sys.argv[1]))
    else:
        with tempfile.TemporaryDirectory() as tmp:  # 전국 파일(약 35MB)은 저장소에 두지 않는다
            src = Path(tmp) / "admdong.geojson"
            with requests.get(URL, stream=True, timeout=120) as r:
                r.raise_for_status()
                with src.open("wb") as f:
                    for chunk in r.iter_content(1 << 20):
                        f.write(chunk)
            fc = pick(src)
    if not fc["features"]:
        raise SystemExit("계산 범위에 걸친 행정동을 찾지 못했습니다. 자료 형식이 바뀌었는지 확인하세요.")
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(fc, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    by = {}
    for ft in fc["features"]:
        by[ft["properties"]["sggnm"]] = by.get(ft["properties"]["sggnm"], 0) + 1
    print(f"행정동 {len(fc['features'])}곳 {by} → {OUT.relative_to(ROOT)} ({OUT.stat().st_size // 1024}KB) · {VERSION}")


if __name__ == "__main__":
    main()
