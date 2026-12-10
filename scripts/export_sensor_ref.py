"""센서 → 동, 센서·물질별 "냄새 의심" 기준값(1년 중 상위 10%)을 backend/sensor_ref.json 으로 만든다. 내 컴퓨터에서 실행한다.

python -X utf8 scripts/export_sensor_ref.py [센서 시간별 폴더=data/raw/odor_sensor/hourly]
- 기준값은 학습 정답(scripts/train_forecast_model.py 의 load_labels)과 같은 방법이다. 검증 에이전트(backend/verify.py)가 쓴다.
- 센서 번호와 위치만 쓴다. 센서 이름(사업장 이름이 들어 있음)은 쓰지 않는다. 출처: 대구광역시 서구청 대기정보시스템
"""
import csv
import json
import sys
from pathlib import Path

import numpy as np
from shapely.geometry import Point, Polygon

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts import geo_local as G  # noqa: E402
from scripts.train_forecast_model import ITEMS, TOP, load_data_js  # noqa: E402


def main() -> None:
    hourly = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "data" / "raw" / "odor_sensor" / "hourly"
    zones = [(z["id"], Polygon(z["poly"], z.get("holes") or [])) for z in load_data_js()["zones"] if z.get("poly")]
    nodes = {}
    with open(ROOT / "data" / "raw" / "odor_sensor" / "nodes.csv", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            p = Point(*G.to_local(float(r["lon"]), float(r["lat"])))
            zid = next((zid for zid, poly in zones if poly.contains(p)), None)
            if zid:
                nodes[r["node"]] = zid
    vals = {}
    for path in sorted(hourly.glob("*.csv")):
        with open(path, encoding="utf-8") as f:
            for r in csv.DictReader(f):
                if r["item"] in ITEMS and r["node"] in nodes and float(r["value"]) >= 0:
                    vals.setdefault((r["node"], r["item"]), []).append(float(r["value"]))
    out = {"label": "서구청 악취 센서(간이 측정, 참고용) · 출처: 대구광역시 서구청 대기정보시스템",
           "rule": f"센서·물질마다 {TOP}백분위를 넘으면 냄새 의심", "days": len(list(hourly.glob('*.csv'))),
           "nodes": {n: {"zone_id": zid, "cuts": {it: round(float(np.percentile(v, TOP)), 6) for (nn, it), v in vals.items() if nn == n}}
                     for n, zid in sorted(nodes.items())}}
    path = ROOT / "backend" / "sensor_ref.json"
    path.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"저장: {path.relative_to(ROOT)} · 센서 {len(nodes)}곳, 동 {len(set(nodes.values()))}곳")


if __name__ == "__main__":
    main()
