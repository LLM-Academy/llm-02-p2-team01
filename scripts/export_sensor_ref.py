"""센서 → 동, 센서·물질별 "냄새 의심" 기준값(그 물질 혼자서 3단계 = 10 OU 가 되는 ppm)을 backend/sensor_ref.json 으로 만든다. 내 컴퓨터에서 실행한다.

python -X utf8 scripts/export_sensor_ref.py   (센서 값은 학습과 같은 load_values: 저장소 1년치 + 매일 모은 날)
- ppm → OU 는 서구청 환산식(backend/odor_units.py)이다. 학습 정답·검증과 같은 단위이고, 기준값은 제보 확인·예보 설명이 "냄새 의심" 물질을 고를 때 쓴다.
- 값이 있는 물질만 적는다(값이 없는 센서는 cuts 가 비어 쓰지 않는다).
- 센서 번호와 위치만 쓴다. 센서 이름(사업장 이름이 들어 있음)은 쓰지 않는다. 출처: 대구광역시 서구청 대기정보시스템
"""
import csv
import json
import sys
from pathlib import Path

from shapely.geometry import Point

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts import geo_local as G  # noqa: E402
from scripts.rezone_backend_refs import zone_geom  # noqa: E402  여러 덩어리 동까지 읽는다
from backend.odor_units import OU_EDGES, ppm_at  # noqa: E402
from scripts.train_forecast_model import load_data_js, load_values  # noqa: E402


def main() -> None:
    zones = [(z["id"], zone_geom(z)) for z in load_data_js()["zones"] if z.get("poly")]
    nodes = {}
    with open(ROOT / "data" / "raw" / "odor_sensor" / "nodes.csv", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            p = Point(*G.to_local(float(r["lon"]), float(r["lat"])))
            zid = next((zid for zid, poly in zones if poly.contains(p)), None)
            if zid:
                nodes[r["node"]] = (zid, [round(p.x), round(p.y)])  # 지도 좌표(m). 서버가 바람 따라 냄새를 옮기는 출발점
    raw = load_values()
    items = {k for k in raw if k[0] in nodes}
    days = len({tm[:8] for series in raw.values() for tm, _ in series})
    out = {"label": "서구청 악취 센서(간이 측정, 참고용) · 출처: 대구광역시 서구청 대기정보시스템",
           "rule": f"물질마다 서구청 환산식으로 희석배수(OU)로 바꿔 {OU_EDGES[1]:g} OU(3단계, 악취방지법 엄격한 배출허용기준 하한)를 넘으면 냄새 의심",
           "days": days,
           "nodes": {n: {"zone_id": zid, "xy": xy, "cuts": {it: round(ppm_at(it, OU_EDGES[1]), 6) for nn, it in sorted(items) if nn == n}}
                     for n, (zid, xy) in sorted(nodes.items())}}
    path = ROOT / "backend" / "sensor_ref.json"
    path.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"저장: {path.relative_to(ROOT)} · 센서 {len(nodes)}곳, 동 {len({z for z, _ in nodes.values()})}곳")


if __name__ == "__main__":
    main()
