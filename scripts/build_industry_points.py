"""다른 산단(서대구) 안의 섬유 염색·가공 사업장 위치를 뽑아 확산 모델 배출원 파일로 저장한다.

왜: 서대구산단 주변 냄새의 원인으로 논문(이명숙 외, 2021)은 산단 안 섬유 염색·가공 업체를 든다.
    산단 전체에 고르게 뿌리던 세기를 이 업체 자리에만 둔다.

입력
- data/raw/factories/6270000_대구광역시_09_30_08_P_대기오염물질배출시설설치사업장.xlsx
  대구시 대기오염물질배출시설 설치 사업장(공공데이터포털 15130161, 자료 기준 2025년 7월)
- data/raw/boundary/damdan_bbox.json : 브이월드 산업단지 경계

고르는 기준
- 영업 중이고 좌표가 있는 사업장
- 좌표(EPSG:5174)가 산단 경계 안에 든다
- 업종 이름에 '염색'이 들어간다
  (섬유 염색 및 가공업 · 섬유제품 염색, 정리 및 마무리 가공업 · 직물 및 편조원단 염색 가공업)

출력: data/processed/industry_point_sources.csv
- 사업장 이름과 주소는 넣지 않는다. 주민 화면 자료(data.js)에 이름이 섞이지 않게 하려는 것이다.

실행: .venv/bin/python -X utf8 scripts/build_industry_points.py
"""
import json
import warnings
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "data" / "raw" / "factories" / "6270000_대구광역시_09_30_08_P_대기오염물질배출시설설치사업장.xlsx"
BOUNDARY = ROOT / "data" / "raw" / "boundary" / "damdan_bbox.json"
OUT = ROOT / "data" / "processed" / "industry_point_sources.csv"
PARKS = ["서대구"]  # 점 배출원으로 바꿀 산단. 제3산단은 염색 업체가 3곳뿐이라 면 배출원으로 둔다
KEYWORD = "염색"


def pick(df, parks_geom):
    """영업 중 · 산단 경계 안 · 업종에 KEYWORD 가 든 사업장만 남긴다. parks_geom: {산단 이름: shapely 도형(경위도)}."""
    import shapely
    from pyproj import Transformer

    df = df[df["영업상태명"].astype(str).str.startswith("영업")]
    df = df.dropna(subset=["좌표정보X(EPSG5174)", "좌표정보Y(EPSG5174)"])
    df = df[df["업종구분명"].astype(str).str.contains(KEYWORD)].copy()
    lon, lat = Transformer.from_crs(5174, 4326, always_xy=True).transform(
        df["좌표정보X(EPSG5174)"].values, df["좌표정보Y(EPSG5174)"].values)
    df["lon"], df["lat"] = lon, lat
    rows = []
    for park, g in parks_geom.items():
        inside = shapely.contains_xy(g, df["lon"].values, df["lat"].values)
        for _, r in df[inside].iterrows():
            rows.append({
                "park": park,
                "industry": r["업종구분명"],
                "grade": r["종별명"],
                "lat": round(float(r["lat"]), 6),
                "lon": round(float(r["lon"]), 6),
                "op_hours": r["배출시설조업시간"],
                "op_days": r["배출시설연간가동일수"],
            })
    return rows


def main():
    import pandas as pd
    from shapely.geometry import shape
    from shapely.ops import unary_union

    warnings.filterwarnings("ignore", category=UserWarning)  # 엑셀 기본 서식 경고
    fc = json.loads(BOUNDARY.read_text(encoding="utf-8"))
    parks = {p: unary_union([shape(f["geometry"]) for f in fc["features"] if f["properties"]["dan_name"] == p])
             for p in PARKS}
    rows = pick(pd.read_excel(SRC), parks)
    out = pd.DataFrame(rows).sort_values(["park", "lat", "lon"])
    out["source"] = "대구시 대기오염물질배출시설 설치 사업장(공공데이터포털 15130161, 2025년 7월 기준) 좌표 EPSG:5174 → WGS84"
    out.to_csv(OUT, index=False, encoding="utf-8")
    for p in PARKS:
        print(f"{p}: {sum(out['park'] == p)}곳")
    print(out["industry"].value_counts().to_string())
    print(f"저장: {OUT.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
