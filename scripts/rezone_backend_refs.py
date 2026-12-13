"""동 구역이 바뀌었을 때, 서버가 읽는 두 파일의 '동' 부분만 새 data.js 에 맞춘다. 학습은 다시 하지 않는다(lightgbm 없이 돈다).

실행: python -X utf8 scripts/rezone_backend_refs.py [결과 폴더=backend]
      (결과 폴더를 다른 곳으로 주면 backend/ 의 파일은 읽기만 하고 그 폴더에 새로 쓴다 — 먼저 견주어 볼 때)

- forecast_model.json : zones(id, park_km, xy, pts) · zone_levels · zone_sources 만 바꾼다. 나무(trees) · edges · features 는 그대로.
                        xy·pts(동 가운데와 둘레 200m 점)는 서버가 센서 냄새를 바람 따라 옮길 때 쓴다(backend/forecast.py carry).
- sensor_ref.json     : nodes 의 zone_id 만 바꾼다. 기준값(cuts)은 그대로.
                        새로 동 안에 든 센서는 기준값이 없어 넣지 않고 알려만 준다(넣으려면 export_sensor_ref.py 를 다시 돌린다).

학습을 다시 하지 않아도 되는 까닭
  학습 입력은 센서 자리의 확산 격자 칸(data.js 의 frames)과 센서에서 염색산단까지 거리다(train_forecast_model.py).
  동 경계는 학습에 쓰지 않는다. 그래서 frames 가 학습 때와 같으면 나무도 같다.
  frames 가 바뀌었으면(배출원 · 세기 · 범위를 바꿨으면) 이 스크립트가 아니라 train_forecast_model.py 로 다시 학습한다.

동 하나는 여러 덩어리일 수 있다(관문동, 비산7동). data.js 의 poly · holes · more 를 짝홀 규칙으로 읽는다(zone_geom).
센서 번호와 위치만 쓴다. 센서 이름(사업장 이름이 들어 있음)은 쓰지 않는다. 출처: 대구광역시 서구청 대기정보시스템
"""
import csv
import json
import sys
from pathlib import Path

from shapely.geometry import Point, Polygon

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from backend.forecast import frame_key  # noqa: E402  서버와 같은 확산 조건 이름
from scripts import geo_local as G  # noqa: E402
from scripts.live_server import DIRS, SPEEDS  # noqa: E402

BACKEND = ROOT / "backend"


def load_data_js() -> dict:
    s = (ROOT / "prototype" / "data" / "data.js").read_text(encoding="utf-8")
    return json.loads(s[s.index("{"):s.rindex("}") + 1])


def zone_geom(z: dict):
    """동 하나의 모양: poly(가장 큰 덩어리) · holes(구멍) · more(나머지 덩어리)를 짝홀 규칙으로 합친다."""
    g = Polygon()
    for ring in [z["poly"], *(z.get("holes") or []), *(z.get("more") or [])]:
        g = g.symmetric_difference(Polygon(ring).buffer(0))
    return g


def zone_row(z: dict, park) -> dict:
    """모델 파일의 동 한 줄: 염색산단까지 거리(가장 가까운 덩어리), 가운데, 둘레 점(덩어리마다 200m 간격). 학습(train_forecast_model.py)도 이것을 쓴다."""
    g = zone_geom(z)
    c = g.centroid
    pieces = getattr(g, "geoms", [g])
    edge = [[round(p.x), round(p.y)] for piece in pieces for ring in [piece.exterior]
            for p in (ring.interpolate(d) for d in range(0, int(ring.length), 200))]  # 연기가 꼭짓점 사이를 지나가도 닿게
    return {"id": z["id"], "park_km": round(g.distance(park) / 1000, 3), "xy": [round(c.x), round(c.y)], "pts": [[round(c.x), round(c.y)], *edge]}


def rezone_model(model: dict, data: dict) -> dict:
    park = Polygon(data["park"])
    keys = [frame_key(d, s, p) for d in DIRS for s in SPEEDS for p in ("day", "night")]
    return {**model,
            "zones": [zone_row(z, park) for z in data["zones"]],
            "zone_levels": {k: data["zoneLevels"][k] for k in keys},
            "zone_sources": {k: data["zoneSources"][k] for k in keys}}


def rezone_sensors(ref: dict, data: dict, nodes_csv: Path) -> tuple[dict, list[str], list[str]]:
    """→ (새 sensor_ref, 동 밖으로 나가 뺀 센서, 새로 동 안에 들었지만 기준값이 없어 넣지 않은 센서)"""
    zones = [(z["id"], zone_geom(z)) for z in data["zones"]]
    where = {}
    with open(nodes_csv, encoding="utf-8") as f:
        for r in csv.DictReader(f):
            p = Point(*G.to_local(float(r["lon"]), float(r["lat"])))
            where[r["node"]] = next((zid for zid, g in zones if g.contains(p)), None)
    nodes = {n: {**v, "zone_id": where[n]} for n, v in ref["nodes"].items() if where.get(n)}
    gone = sorted(set(ref["nodes"]) - set(nodes), key=int)
    new = sorted((n for n, zid in where.items() if zid and n not in ref["nodes"]), key=int)
    return {**ref, "nodes": nodes}, gone, new


def main() -> None:
    out = Path(sys.argv[1]) if len(sys.argv) > 1 else BACKEND
    out.mkdir(parents=True, exist_ok=True)
    data = load_data_js()
    name = {z["id"]: z["name"] for z in data["zones"]}

    model = json.loads((BACKEND / "forecast_model.json").read_text(encoding="utf-8"))
    new_model = rezone_model(model, data)
    (out / "forecast_model.json").write_text(json.dumps(new_model, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"forecast_model.json: 동 {len(model['zones'])}곳 → {len(new_model['zones'])}곳 · 확산 조건 {len(new_model['zone_levels'])}개 · 나무 {len(new_model['trees'])}그루 그대로")

    ref = json.loads((BACKEND / "sensor_ref.json").read_text(encoding="utf-8"))
    new_ref, gone, new = rezone_sensors(ref, data, ROOT / "data" / "raw" / "odor_sensor" / "nodes.csv")
    (out / "sensor_ref.json").write_text(json.dumps(new_ref, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"sensor_ref.json: 센서 {len(ref['nodes'])}곳 → {len(new_ref['nodes'])}곳 · " +
          ", ".join(f"{n}번 {name[v['zone_id']]}" for n, v in new_ref["nodes"].items()))
    if gone:
        print(f"  동 밖으로 나가 뺀 센서: {', '.join(gone)}")
    if new:
        print(f"  새로 동 안에 든 센서(기준값이 없어 넣지 않음, export_sensor_ref.py 로 다시 만들면 들어간다): {', '.join(new)}")
    print(f"저장: {out}")


if __name__ == "__main__":
    main()
