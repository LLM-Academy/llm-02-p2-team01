"""동 구역이 바뀌었을 때, 서버가 읽는 두 파일의 '동' 부분만 새 data.js 에 맞춘다. 학습은 다시 하지 않는다(lightgbm 없이 돈다).

실행: python -X utf8 scripts/rezone_backend_refs.py [결과 폴더=backend]
      (결과 폴더를 다른 곳으로 주면 backend/ 의 파일은 읽기만 하고 그 폴더에 새로 쓴다 — 먼저 견주어 볼 때)

- forecast_model.json : zones(id, park_km, xy, pts) · zone_levels · zone_sources 만 바꾼다. 나무(trees) · edges · features 는 그대로.
                        xy·pts(동 가운데와 둘레 200m 점)는 서버가 센서 냄새를 바람 따라 옮길 때 쓴다(backend/forecast.py carry).
                        이웃 동(prototype/data/nearby.js, 예보 보기만 하는 동)도 zones · zone_levels 에 더한다(add_nearby).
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

import numpy as np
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


def load_nearby() -> list[dict]:
    """이웃 동(예보 대상 밖, 예보 보기만): [{id, name, gu, labelAt, cells}]. 자료가 없으면 []."""
    p = ROOT / "prototype" / "data" / "nearby.js"
    if not p.exists():
        return []
    s = p.read_text(encoding="utf-8")
    return json.loads(s[s.index("{"):s.rindex("}") + 1])["dongs"]


def grid_of(meta: dict) -> tuple[float, float, int, int, float]:
    """data.js meta → 화면 격자 (x0, y0, nx, ny, res). 칸 i 의 가운데는 x0 + (i % nx + 0.5)·res, y0 + (i // nx + 0.5)·res.
    2026-12-13 계산 범위를 넓혀 직사각형(x0·y0·nx·ny)이 됐다. 그 전 정사각형 자료(L·n, 가운데가 원점)도 같은 칸으로 읽는다.
    scripts/train_forecast_model.py 의 grid_of 와 같은 식이다(이 파일은 lightgbm 없이 돌아야 해서 따로 둔다)."""
    if "nx" in meta:
        return meta["x0"], meta["y0"], meta["nx"], meta["ny"], meta["res"]
    return -meta["L"] / 2, -meta["L"] / 2, meta["n"], meta["n"], meta["res"]


def cells_of(runs: list[int]) -> np.ndarray:
    """[시작, 개수, ...] → 칸 번호(r * nx + c)."""
    return np.concatenate([np.arange(a, a + k) for a, k in zip(runs[::2], runs[1::2])]) if runs else np.array([], int)


def unrle(s: str, n: int) -> np.ndarray:
    out = []
    for part in s.split(","):
        out += [int(part[0])] * int(part[1:], 36)
    return np.array(out, np.uint8)


def add_nearby(zones: list[dict], levels: dict, data: dict, park, nearby: list[dict]) -> None:
    """이웃 동을 모델의 zones · zone_levels 에 더한다. 단계는 예보 동과 같게 동 안 칸의 95번째 백분위수다(odor_model_v1.py).
    계산 범위 안에 든 칸만 쓴다. 둘레 점(pts)은 칸 가운데를 고르게 40개까지 뽑는다(센서 냄새 옮기기용).
    DB 동 표(zones)에 있는 이웃 동(nearby.js 의 server)만 더한다. 예보 표(forecasts.zone_id)가 동 표를 참조해서,
    표에 없는 동(리, 범위를 넓혀 새로 든 동)이 모델에 들어가면 예보를 한꺼번에 넣다가 새로 고침 전체가 실패한다.
    server 표시가 없는 옛 nearby.js(2026-12-13 전)의 동은 모두 동 표에 있다."""
    have = {z["id"] for z in zones}
    rows = [(d, cells_of(d["cells"])) for d in nearby
            if d["id"] not in have and d["cells"] and d.get("server", True) and not d.get("ri")]
    if not rows:
        return
    x0, y0, nx, _, res = grid_of(data["meta"])
    for d, idx in rows:
        xs, ys = x0 + (idx % nx + 0.5) * res, y0 + (idx // nx + 0.5) * res
        cx, cy = round(float(xs.mean())), round(float(ys.mean()))
        pick = idx[:: max(1, len(idx) // 40)]
        pts = [[round(float(x0 + (i % nx + 0.5) * res)), round(float(y0 + (i // nx + 0.5) * res))] for i in pick]
        km = min(Point(float(x), float(y)).distance(park) for x, y in zip(xs[::10], ys[::10])) / 1000
        zones.append({"id": d["id"], "park_km": round(km, 3), "xy": [cx, cy], "pts": [[cx, cy], *pts], "nearby": True})
    for k in levels:
        f = unrle(data["frames"][k], nx)
        levels[k] = {**levels[k], **{d["id"]: int(np.percentile(f[idx], 95)) for d, idx in rows}}


def rezone_model(model: dict, data: dict, nearby: list[dict] | None = None) -> dict:
    park = Polygon(data["park"])
    keys = [frame_key(d, s, p) for d in DIRS for s in SPEEDS for p in ("day", "night")]
    zones, levels = [zone_row(z, park) for z in data["zones"]], {k: dict(data["zoneLevels"][k]) for k in keys}
    add_nearby(zones, levels, data, park, load_nearby() if nearby is None else nearby)
    return {**model, "zones": zones, "zone_levels": levels, "zone_sources": {k: data["zoneSources"][k] for k in keys}}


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
