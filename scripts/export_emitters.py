"""구청 화면 의심 구역이 쓸 '다른 산업단지' 배출원 점: 확산 모델(scripts/odor_model_v1.py)이 냄새를 내보내는 자리와 같은 점.

왜: 지도 자료(data.js)의 sources 에는 염색산단 공장 점만 들어 있다.
    모델은 서대구산단 냄새를 산단 안 섬유 염색·가공 사업장 19곳 자리에서 내보내는데(industry_points), 그 점이 화면에 없어
    의심 후보 목록에 서대구산단이 나오지 않았다(2026-12-15 이찬영 요청으로 넣음).
    제3산단은 염색 업체가 3곳뿐이라 모델이 산단 안에 고르게 나눠 계산한다(면 배출원). 그래서 점이 없다.

입력: data/processed/industry_point_sources.csv (scripts/build_industry_points.py 결과, 이름·주소 없음)
출력: prototype/data/emitters.js (window.SUMGIL_EMITTERS)
- 좌표는 모델과 같은 로컬 좌표(m, scripts/geo_local.py)를 모델처럼 0.1m 단위로 반올림한다.
- 사업장 이름·주소·사업자번호는 넣지 않는다. 로그인 없이도 받아지는 파일이라서다(data.js 의 염색산단 공장 점과 같다).

실행: .venv/bin/python -X utf8 scripts/export_emitters.py
"""
import csv
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import geo_local as G  # noqa: E402

SRC = ROOT / "data" / "processed" / "industry_point_sources.csv"
OUT = ROOT / "prototype" / "data" / "emitters.js"
NAMES = {"서대구": "서대구산단", "대구3": "제3산단"}  # 지도 이름(scripts/odor_model_v1.py 의 nice 와 같다)


def points(rows: list[dict]) -> list[dict]:
    """CSV 줄 → [{park, x, y}]. 모델의 industry_points 와 같은 변환(위경도 → 로컬 m)이다."""
    out = []
    for r in rows:
        x, y = G.to_local(float(r["lon"]), float(r["lat"]))
        out.append({"park": NAMES.get(r["park"], r["park"]), "x": round(float(x), 1), "y": round(float(y), 1)})
    return out


def main() -> None:
    with SRC.open(encoding="utf-8") as f:
        pts = points(list(csv.DictReader(f)))
    data = {"meta": {"group": "industry", "about": "확산 모델이 '다른 산업단지' 냄새를 내보내는 점(서대구산단 섬유 염색·가공 사업장)",
                     "source": "대구시 대기오염물질배출시설 설치 사업장(공공데이터포털 15130161, 2025년 7월 기준)"},
            "industry": pts}
    OUT.write_text("// scripts/export_emitters.py 가 만든 파일이다. 직접 고치지 않는다. 이름 없이 좌표만 담는다.\n"
                   f"window.SUMGIL_EMITTERS = {json.dumps(data, ensure_ascii=False, separators=(',', ':'))};\n", encoding="utf-8")
    print(f"{OUT.relative_to(ROOT)}: 점 {len(pts)}곳")


if __name__ == "__main__":
    main()
