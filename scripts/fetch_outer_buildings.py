"""브이월드 GIS건물통합정보 — 지도 둘레(계산 범위 밖, 28km 네모 안) 전체의 건물.

실행: .venv/bin/python scripts/fetch_outer_buildings.py           (이미 받은 칸은 건너뛴다. 끊겨도 다시 돌리면 이어 받는다)
결과: data/raw/map_tiles/outer/cells/<x>_<y>.json   1km 칸마다 건물 원자료(위경도, 원자료 속성 그대로)
      data/raw/map_tiles/outer/damdan.json         28km 네모 안 산업단지 경계(LT_C_DAMDAN). 산단 기호 자리에 쓴다
필요: .env 의 VWORLD_KEY

- 둘레 건물은 보여 주기만 한다. 냄새 계산(확산 모델)과 예보 동에는 쓰지 않는다.
- 28km 네모는 둘레 바닥 그림(export_context.py 의 CONTEXT_L)과 같다. 도로·녹지·물·산 음영은 그 그림에 이미 있다.
- 1km 칸 가운데 계산 범위 안에 다 드는 칸만 받지 않는다. 칸에 걸친 계산 범위 안 건물은 화면 자료를 만들 때 뺀다(export_outer.py).
  (처음에는 이름표가 보이는 동 66곳만 받았다. 그 밖의 동에서 건물이 뚝 끊겨 보여 28km 네모 전체로 넓혔다.)
- 무료 API 호출을 아끼려고 받은 칸은 파일로 두고 다시 받지 않는다.
- 데이터 라벨: 공개 데이터(국토교통부 GIS건물통합정보, 브이월드 제공). 키 값은 출력하지 않는다.
"""
import json
import os
import sys
from pathlib import Path

import shapely.geometry as sg
from dotenv import load_dotenv
from shapely.ops import unary_union

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import fetch_buildings  # noqa: E402
import geo_local as G  # noqa: E402

HALF = 14000.0  # 28km 네모의 반(export_context.CONTEXT_L / 2)
CELL = 1000.0   # 칸 한 변(m)
OUT = G.PART_RAW / "outer" / "cells"
ADM = ROOT / "data" / "raw" / "boundary" / "admdong_bbox.json"


def labelled_area():
    """이름표 동(행정동 66곳)을 합친 로컬 좌표 도형."""
    feats = json.loads(ADM.read_text(encoding="utf-8"))["features"]
    return unary_union([G.geom_to_local(sg.shape(f["geometry"])) for f in feats])


def cells(area=None) -> list[tuple[float, float]]:
    """받을 1km 칸의 남서쪽 모서리(로컬 m). area 를 주면 그 도형에 닿는 칸만, 안 주면 계산 범위 밖 전부."""
    X0, Y0, X1, Y1 = G.box()
    out = []
    n = int(2 * HALF / CELL)
    for i in range(n):
        for j in range(n):
            x, y = -HALF + i * CELL, -HALF + j * CELL
            if X0 <= x and x + CELL <= X1 and Y0 <= y and y + CELL <= Y1:
                continue
            if area is None or area.intersects(sg.box(x, y, x + CELL, y + CELL)):
                out.append((x, y))
    return out


def main() -> None:
    load_dotenv(ROOT / ".env")
    key = os.getenv("VWORLD_KEY")
    if not key:
        raise SystemExit(".env 에 VWORLD_KEY 가 없습니다.")
    OUT.mkdir(parents=True, exist_ok=True)
    todo = cells()
    total = 0
    for k, (x, y) in enumerate(todo, 1):
        path = OUT / f"{int(x)}_{int(y)}.json"
        if not path.exists():
            (w, s), (e, n) = G.to_lonlat(x, y), G.to_lonlat(x + CELL, y + CELL)
            feats = fetch_buildings.fetch_bbox(key, (w, s, e, n), 2, 2, quiet=True)
            path.write_text(json.dumps({"type": "FeatureCollection", "features": feats}, ensure_ascii=False))
        total += len(json.loads(path.read_text(encoding="utf-8"))["features"])
        if k % 20 == 0 or k == len(todo):
            print(f"  칸 {k}/{len(todo)}: 누적 {total:,}동", flush=True)
    damdan = OUT.parent / "damdan.json"
    if not damdan.exists():
        from fetch_layers import fetch
        (w, s), (e, n) = G.to_lonlat(-HALF, -HALF), G.to_lonlat(HALF, HALF)
        feats = fetch("LT_C_DAMDAN", key, f"BOX({w},{s},{e},{n})")
        damdan.write_text(json.dumps({"type": "FeatureCollection", "features": feats}, ensure_ascii=False))
        print(f"저장: {damdan.relative_to(ROOT)} (산단 조각 {len(feats)}개)")
    size = sum(p.stat().st_size for p in OUT.glob("*.json"))
    print(f"저장: {OUT.relative_to(ROOT)} ({len(todo)}칸, {total:,}동, {size / 1e6:.1f}MB)")


if __name__ == "__main__":
    main()
