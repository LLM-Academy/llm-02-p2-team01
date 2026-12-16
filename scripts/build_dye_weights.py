"""염색산단 공장마다의 배출 세기 비율: 서구청에 악취배출업소로 신고한 곳에만, 하루 조업시간에 비례해 둔다.

실행: .venv/bin/python -X utf8 scripts/build_dye_weights.py
결과: data/processed/dye_source_weights.csv (순번, hours, by) — scripts/odor_model_v1.py 가 읽는다. 회사 이름은 적지 않는다.

왜 만드나 (2026-12-16 팀 결정, research/1216/1216_seogu_disclosure_match_note.md)
- 예전에는 한국산업단지공단 등록 공장 155곳에 세기를 똑같이 나눴다(가정). 생산품이 냄새와 상관없는 공장도 같은 세기였다.
- 서구청 정보공개 회신(2026-12-01 기준)으로 악취배출업소 신고 사업장과 하루 조업시간을 알게 됐다.
- 규칙: 악취배출업소로 신고한 곳만 배출원으로 두고, 세기는 하루 조업시간 / 24 에 비례한다(24시간 1, 8시간 1/3).
  염색산단 전체 세기(대구시 2024 실태조사 악취배출총량)는 그대로다. 공장끼리 나누는 비율만 바뀐다.

어떻게 맞추나
- 입력 1: data/raw/factories/1215_seogu_air_water_odor_facilities_20261201.xlsx
  시트 1 대기·폐수배출업소(사업장명·소재지·조업시간), 시트 2 악취배출업소(사업장명·소재지).
- 입력 2: data/processed/factories_geo.csv (등록 공장 주소 → 좌표, scripts/geocode_factories.py). 좌표가 있는 줄만 쓴다.
- 이름("(주)"·"㈜"·"주식회사"·띄어쓰기를 뺀 것)이 같으면 그 공장, 없으면 도로명 + 건물번호가 같은 공장 자리에 둔다.
  같은 이름의 공장이 여럿이면 주소까지 같은 줄을 먼저 고른다. 같은 주소는 좌표가 같아 어느 줄이든 자리가 같다.
- 조업시간은 대기·폐수 표의 값이다(같은 사업장이 두 줄이면 큰 값). 표에 없으면 넣지 않는다.
- 맞는 공장 점이 없는 신고 업소(연구원, 따로 배출원으로 둔 공동폐수처리장)는 넣지 않는다(2026-12-16 이찬영 확인: 연구원 자리는 넣지 않는다).

한계: 조업시간은 하루 몇 시간인지만 있어 하루 평균 세기로만 쓴다(몇 시에 시작하는지는 자료 없음). 업소마다의 배출량 실측은 없다.
"""
import csv
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SEOGU = ROOT / "data" / "raw" / "factories" / "1215_seogu_air_water_odor_facilities_20261201.xlsx"
GEO = ROOT / "data" / "processed" / "factories_geo.csv"
OUT = ROOT / "data" / "processed" / "dye_source_weights.csv"


def norm_name(s) -> str:
    """회사 이름에서 법인 표시와 띄어쓰기·기호를 뺀다."""
    return re.sub(r"\(주\)|㈜|\(유\)|\(합\)|주식회사|유한회사|\s|[()·.,\-]", "", str(s or ""))


def road_key(s):
    """주소에서 (도로명, 건물번호). 못 찾으면 None."""
    m = re.search(r"([가-힣]+로(?:\s*\d+길)?)\s*(\d+(?:-\d+)?)", str(s or ""))
    return (re.sub(r"\s", "", m.group(1)), m.group(2)) if m else None


def assign(geo: list[dict], air: list[tuple], odor: list[tuple]) -> dict:
    """geo: 좌표 있는 등록 공장 줄({순번, 회사명, 공장주소}). air: (사업장명, 소재지, 조업시간). odor: (사업장명, 소재지).
    순번 → {"hours": 그 자리 신고 업소들의 조업시간 합, "by": "name" 또는 "addr"}. 같은 업소(이름)는 한 자리에 한 번만 센다."""
    hours = {}
    for name, _, h in air:
        hours[norm_name(name)] = max(hours.get(norm_name(name), 0), int(h or 0))
    by_name, by_addr = {}, {}
    for g in geo:
        by_name.setdefault(norm_name(g["회사명"]), []).append(g)
        by_addr.setdefault(road_key(g["공장주소"]), []).append(g)
    out, seen = {}, set()
    for name, addr in odor:
        n, a = norm_name(name), road_key(addr)
        rows, how = by_name.get(n) or [], "name"
        if len(rows) > 1 and a:
            rows = [g for g in rows if road_key(g["공장주소"]) == a] or rows
        if not rows:
            rows, how = (by_addr.get(a) or []) if a else [], "addr"
        if not rows or not hours.get(n) or (rows[0]["순번"], n) in seen:
            continue
        seen.add((rows[0]["순번"], n))
        o = out.setdefault(rows[0]["순번"], {"hours": 0, "by": how})
        o["hours"] += hours[n]
    return out


def read_inputs():
    import openpyxl

    geo = [r for r in csv.DictReader(GEO.open(encoding="utf-8-sig")) if r["lat"] and r["lon"]]
    wb = openpyxl.load_workbook(SEOGU, read_only=True)
    air, odor = [[r for r in ws.iter_rows(min_row=3, values_only=True) if r[0]] for ws in wb.worksheets[:2]]
    return geo, [(r[2], r[3], r[7]) for r in air], [(r[2], r[3]) for r in odor]


def main():
    geo, air, odor = read_inputs()
    w = assign(geo, air, odor)
    with OUT.open("w", encoding="utf-8", newline="") as f:
        f.write("순번,hours,by\n")
        for sid in sorted(w, key=int):
            f.write(f"{sid},{w[sid]['hours']},{w[sid]['by']}\n")
    names = {norm_name(n) for n, _ in odor}
    print(f"등록 공장(좌표 있음) {len(geo)}곳 · 서구청 악취배출업소 {len(names)}곳 → 배출원 자리 {len(w)}곳 "
          f"(이름으로 {sum(v['by'] == 'name' for v in w.values())}, 주소로 {sum(v['by'] == 'addr' for v in w.values())})")
    print(f"조업시간 합 {sum(v['hours'] for v in w.values())}시간 · 24시간 자리 {sum(v['hours'] >= 24 for v in w.values())}곳")
    print(f"저장: {OUT.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
