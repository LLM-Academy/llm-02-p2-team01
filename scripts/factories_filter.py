"""전국등록공장현황 CSV에서 대구 서구(염색산단 일대) 공장만 골라내기.

실행: .venv/bin/python scripts/factories_filter.py   (data/raw 아래 '등록공장현황' CSV를 자동으로 찾음)
      .venv/bin/python scripts/factories_filter.py <CSV 경로>   (파일을 직접 지정할 때)
결과: data/processed/factories_seogu.csv, 화면에 생산품·단지별 개수 요약

내려받기: 공공데이터포털 「한국산업단지공단_전국등록공장현황_등록공장현황자료」
         https://www.data.go.kr/data/15105482/fileData.do (CSV, 무료, 이용 제한 없음)
다음 단계: 주소 → 좌표는 브이월드 지오코더(VWORLD_KEY)로 변환한다.

열 이름은 파일마다 조금씩 달라서 '주소' · '단지' · '생산품' · '회사' 가 들어간 열을 자동으로 찾는다.
주민 화면에는 회사명을 쓰지 않는다(구청 모드 전용).
"""
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]


def read_any(path: Path) -> pd.DataFrame:
    for enc in ("utf-8-sig", "cp949", "euc-kr"):
        try:
            return pd.read_csv(path, encoding=enc, dtype=str, low_memory=False)
        except UnicodeDecodeError:
            continue
    raise SystemExit("인코딩을 읽지 못했습니다.")


def col(df: pd.DataFrame, word: str):
    hits = [c for c in df.columns if word in c]
    return hits[0] if hits else None


def main() -> None:
    path = Path(sys.argv[1]) if len(sys.argv) > 1 else None
    if path is None or not path.exists():
        found = sorted((ROOT / "data" / "raw").rglob("*등록공장현황*.csv"))
        if not found:
            raise SystemExit(__doc__)
        if path is not None:
            print(f"'{path}' 파일이 없어 자동으로 찾은 파일을 씁니다.")
        path = found[-1]
    print(f"읽는 파일: {path.relative_to(ROOT) if path.is_relative_to(ROOT) else path}")
    df = read_any(path)
    print(f"전체 {len(df):,}행, 열: {list(df.columns)}")
    a, d, p = col(df, "주소"), col(df, "단지"), col(df, "생산품")
    if not a:
        raise SystemExit("주소 열을 찾지 못했습니다. 위 열 목록을 보고 스크립트의 col() 단어를 바꿔 주세요.")

    # '달서구'도 '서구'를 포함하므로 시·구를 정확히 맞춘다.
    seogu = df[df[a].fillna("").str.match(r"^\s*대구(광역시)?\s+서구\s")]
    print(f"대구 서구: {len(seogu):,}곳")
    if d:
        print("\n[산업단지별]")
        print(seogu[d].fillna("(단지 외)").value_counts().head(10).to_string())
    if p:
        dye = seogu[p].fillna("").str.contains("염색|가공|날염|섬유|직물|폐수|열병합")
        print(f"\n생산품에 염색·섬유·폐수 등 키워드가 있는 곳: {dye.sum()}곳")
        print(seogu[p].fillna("").str.split(r"[,/ ]").explode().value_counts().head(15).to_string())

    out = ROOT / "data" / "processed" / "factories_seogu.csv"
    out.parent.mkdir(parents=True, exist_ok=True)
    seogu.to_csv(out, index=False, encoding="utf-8-sig")
    print(f"\n저장: {out.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
