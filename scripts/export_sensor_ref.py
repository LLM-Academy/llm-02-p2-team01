"""센서 → 동, 센서·물질별 "냄새 의심" 기준값(1년 중 상위 1%와 평소값 + 최소 오름폭 가운데 큰 값, cut_of)을 backend/sensor_ref.json 으로 만든다. 내 컴퓨터에서 실행한다.

python -X utf8 scripts/export_sensor_ref.py   (센서 값은 학습과 같은 load_values: 저장소 1년치 + 매일 모은 날)
- 기준값은 학습 정답(scripts/train_forecast_model.py 의 load_labels)과 같은 방법이다. 검증 에이전트(backend/verify.py)가 쓴다.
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
from scripts.train_forecast_model import MIN_RISE, TOP, cut_of, load_data_js, load_values  # noqa: E402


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
    vals = {k: [v for _, v in series] for k, series in raw.items() if k[0] in nodes}
    days = len({tm[:8] for series in raw.values() for tm, _ in series})
    out = {"label": "서구청 악취 센서(간이 측정, 참고용) · 출처: 대구광역시 서구청 대기정보시스템",
           "rule": f"센서·물질마다 {TOP}백분위와 평소값(중앙값) + 최소 오름폭 {MIN_RISE}ppm 가운데 큰 값을 넘으면 냄새 의심", "days": days,
           "nodes": {n: {"zone_id": zid, "xy": xy, "cuts": {it: round(cut_of(v, it), 6) for (nn, it), v in vals.items() if nn == n}}
                     for n, (zid, xy) in sorted(nodes.items())}}
    path = ROOT / "backend" / "sensor_ref.json"
    path.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"저장: {path.relative_to(ROOT)} · 센서 {len(nodes)}곳, 동 {len({z for z, _ in nodes.values()})}곳")


if __name__ == "__main__":
    main()
