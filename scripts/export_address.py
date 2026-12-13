"""장소 찾기용 주소 목록 — 예보하는 동(서구 + 북구 아래쪽)의 도로명 주소와 지번을 지도 좌표로.

실행: .venv/bin/python scripts/export_address.py
결과: prototype/data/address.json   화면(index.html)의 장소 찾기가 처음 쓸 때 한 번 읽는다
필요: data/raw/bldrgst (scripts/fetch_bldrgst.py, 주소 칸 platPlc·newPlatPlc 포함)
      data/raw/parcels/cbnd*.geojson (scripts/fetch_parcels.py, 지번 경계. 원자료 칸마다 한 파일)

- 지번: 지번 경계 하나하나의 안쪽 한 점. 건물이 없는 땅도 찾을 수 있다.
- 도로명: 건축물대장의 도로명 주소를 그 건물이 놓인 지번의 점에 붙인다.
- 이름은 넣지 않는다. 가게·공장 같은 사업장 이름은 주민 화면에 보내지 않는다는 규칙 때문이고,
  공동주택·학교·병원 이름은 이미 bldnames.json 에 있다.
- 검색은 화면 안에서만 하므로 사람이 친 주소는 서버로 가지 않는다.
- 데이터 라벨: 공개 데이터(국토교통부 건축물대장 표제부, 브이월드 연속지적도).
"""
import json
import re
import sys
from pathlib import Path

import shapely.geometry as sg

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import geo_local as G  # noqa: E402
from fetch_parcels import all_paths as parcel_paths  # noqa: E402

RGST = ROOT / "data" / "raw" / "bldrgst"
OUT = ROOT / "prototype" / "data" / "address.json"

# "대구광역시 서구 국채보상로 341 (평리동)" → ("국채보상로", 341, 0).  "평리로12길 5-3" → ("평리로12길", 5, 3)
ROAD_RE = re.compile(r"([가-힣A-Za-z0-9·.]+(?:로|길))\s+(\d+)(?:-(\d+))?")


def parse_road(addr: str | None) -> tuple[str, int, int] | None:
    """도로명 주소에서 길 이름과 건물 번호. 시·구 이름과 괄호 안 동 이름은 버린다."""
    if not addr:
        return None
    body = re.sub(r"\(.*?\)", " ", addr)
    hits = ROAD_RE.findall(body)
    if not hits:
        return None
    road, main, sub = hits[-1]
    return road, int(main), int(sub or 0)


def jibun_of(pnu: str) -> tuple[str, int, int, int]:
    """pnu 19자리 → (법정동 8자리, 산 여부, 본번, 부번). 11번째 자리 2 = 산."""
    return pnu[:8], int(pnu[10] == "2"), int(pnu[11:15]), int(pnu[15:19])


def pnu_of(emd: str, rec: dict) -> str:
    return f"{emd}00{'2' if rec.get('platGbCd') == '1' else '1'}{(rec.get('bun') or '').zfill(4)}{(rec.get('ji') or '').zfill(4)}"


def main() -> None:
    files = sorted(RGST.glob("*.json"))
    if not files or not parcel_paths():
        raise SystemExit("data/raw/bldrgst 와 data/raw/parcels/cbnd.geojson 이 필요합니다.")
    dongs, reg = {}, []
    for fn in files:
        d = json.loads(fn.read_text())
        dongs[d["emd"]] = d["name"]
        reg += [(d["emd"], r) for r in d["items"]]
    if not any("newPlatPlc" in r for _, r in reg):
        raise SystemExit("대장에 주소 칸이 없습니다. scripts/fetch_bldrgst.py 를 다시 실행하세요.")

    pts = {}  # pnu → (x, y). 칸마다 받은 지번 파일을 합치고, 칸끼리 겹친 곳의 같은 지번은 먼저 읽은 것만
    feats = [f for path in parcel_paths() for f in json.loads(path.read_text())["features"]]
    for f in feats:
        pnu = f["properties"]["pnu"]
        if pnu[:8] in dongs and pnu not in pts:
            p = G.geom_to_local(sg.shape(f["geometry"])).representative_point()
            pts[pnu] = (round(p.x), round(p.y))

    jibun: dict[str, list] = {e: [] for e in dongs}
    for pnu, (x, y) in pts.items():
        emd, san, bun, ji = jibun_of(pnu)
        jibun[emd].append([bun, ji, san, x, y])
    road: dict[str, dict] = {}
    for emd, r in reg:
        a = parse_road(r.get("newPlatPlc"))
        xy = pts.get(pnu_of(emd, r))
        if a and xy:
            road.setdefault(a[0], {})[f"{a[1]}-{a[2]}"] = [a[1], a[2], *xy, emd]
    out = {
        "label": "공개 데이터(국토교통부 건축물대장 표제부, 브이월드 연속지적도) — 예보하는 동의 도로명 주소·지번 위치",
        "dongs": dongs,
        "road": {k: sorted(v.values()) for k, v in sorted(road.items())},
        "jibun": {k: sorted(v) for k, v in jibun.items()},
    }
    OUT.write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")))
    n_road = sum(len(v) for v in out["road"].values())
    n_jibun = sum(len(v) for v in jibun.values())
    print(f"→ {OUT.relative_to(ROOT)} ({OUT.stat().st_size / 1e6:.1f}MB) 도로명 {n_road:,}곳 · 길 {len(road):,}개 · 지번 {n_jibun:,}곳 · 동 {len(dongs)}곳")


if __name__ == "__main__":
    main()
