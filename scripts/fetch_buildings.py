"""브이월드 GIS건물통합정보(LT_C_BLDGINFO) — 원자료 칸(geo_local.RAW_PARTS) 하나의 건물 외곽선·높이·층수·용도.

실행: .venv/bin/python scripts/fetch_buildings.py            (처음 범위 main, 서구 전체를 덮는 8km 정사각형)
      .venv/bin/python scripts/fetch_buildings.py north      (넓힌 칸. 보통은 scripts/fetch_map_tile.py north 가 함께 받는다)
결과: main  → data/raw/buildings/bldginfo.geojson  (위경도, 원자료 속성 그대로)
      그 밖 → data/raw/map_tiles/<칸>/bldginfo.geojson
필요: .env 의 VWORLD_KEY

- 한 번에 1,000건까지라 칸을 약 500m 네모로 나누고 쪽(page)을 넘겨 받는다.
- 네모 경계에 걸친 건물은 두 번 받힐 수 있어 외곽선이 같으면 하나만 남긴다.
  칸끼리 맞닿은 곳(여유 100m)에서 두 칸에 함께 든 건물은 화면 자료를 만들 때 뺀다(bldg_filter.load_buildings).
- 데이터 라벨: 공개 데이터(국토교통부 GIS건물통합정보, 브이월드 제공).
- 키 값은 출력하지 않는다.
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
OUT = ROOT / "data" / "raw" / "buildings" / "bldginfo.geojson"
URL = "https://api.vworld.kr/req/data"
CELL_M = 500  # 칸을 이 크기 안팎의 네모로 나눠 받는다(한 번에 1,000건까지)
PAD_M = 100   # 칸 둘레로 더 받는 여유(m)
sys.path.insert(0, str(ROOT / "scripts"))
import geo_local as G  # noqa: E402


def split_counts(part: str, pad: float = PAD_M, cell: float = CELL_M) -> tuple[int, int]:
    """칸(+pad)을 가로·세로 몇 개로 나눌지. 처음 범위(8.2km)는 16 × 16 이다."""
    x0, y0, x1, y1 = G.part_box(part, pad)
    return max(1, round((x1 - x0) / cell)), max(1, round((y1 - y0) / cell))


def out_path(part: str) -> Path:
    return OUT if part == "main" else G.part_dir(part) / "bldginfo.geojson"


def fetch(key: str, part: str = "main") -> list[dict]:
    """칸 하나의 건물(외곽선이 같은 것은 하나만)."""
    return fetch_bbox(key, G.part_bbox_lonlat(part, PAD_M), *split_counts(part))


def fetch_bbox(key: str, bbox: tuple[float, float, float, float], ni: int = 1, nj: int = 1, quiet: bool = False) -> list[dict]:
    """위경도 상자(서, 남, 동, 북)를 ni × nj 네모로 나눠 받은 건물(외곽선이 같은 것은 하나만)."""
    w, s, e, n = bbox
    feats, seen = [], set()
    for i in range(ni):
        for j in range(nj):
            x0, y0 = w + (e - w) * i / ni, s + (n - s) * j / nj
            box = f"BOX({x0},{y0},{x0 + (e - w) / ni},{y0 + (n - s) / nj})"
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
                    if h not in seen:
                        seen.add(h)
                        feats.append(ft)
                if page >= int(res["page"]["total"]):
                    break
                page += 1
                time.sleep(0.1)
            done = i * nj + j + 1
            if done % 16 == 0 and not quiet:
                print(f"  건물 네모 {done}/{ni * nj}: 누적 {len(feats):,}동", flush=True)
    return feats


def main() -> None:
    part = sys.argv[1] if len(sys.argv) > 1 else "main"
    if part not in G.RAW_PARTS:
        raise SystemExit(f"칸 이름은 {', '.join(G.RAW_PARTS)} 가운데 하나예요.")
    load_dotenv(ROOT / ".env")
    key = os.getenv("VWORLD_KEY")
    if not key:
        raise SystemExit(".env 에 VWORLD_KEY 가 없습니다.")
    feats = fetch(key, part)
    out = out_path(part)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps({"type": "FeatureCollection", "features": feats}, ensure_ascii=False))
    print(f"저장: {out.relative_to(ROOT)} ({len(feats):,}동, {out.stat().st_size / 1e6:.1f}MB)")


if __name__ == "__main__":
    main()
