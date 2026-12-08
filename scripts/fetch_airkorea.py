"""에어코리아 대구 전 측정소 시간자료(최근 3개월) 수집.

실행: .venv/bin/python scripts/fetch_airkorea.py
결과: data/raw/airkorea/airkorea_daegu_<시작>_<끝>.csv  (측정소·시각·SO2·NO2·CO·O3·PM10·PM2.5)
필요: .env 의 DATA_GO_KR_KEY ('한국환경공단_에어코리아_대기오염정보' 활용신청)

- 실시간 조회 API라 최근 3개월까지만 시간자료를 준다(그 이전은 에어코리아 확정자료 내려받기로 따로 받아야 함).
- 데이터 라벨: 공개 데이터(한국환경공단 에어코리아).
- 키 값은 출력하지 않는다.
"""
import os
import time
from pathlib import Path

import pandas as pd
import requests
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
BASE = "http://apis.data.go.kr/B552584/ArpltnInforInqireSvc"


def main() -> None:
    load_dotenv(ROOT / ".env")
    key = os.getenv("DATA_GO_KR_KEY")
    if not key:
        raise SystemExit(".env 에 DATA_GO_KR_KEY 가 없습니다.")
    common = dict(serviceKey=key, returnType="json", ver="1.3")
    r = requests.get(f"{BASE}/getCtprvnRltmMesureDnsty", params=dict(common, sidoName="대구", numOfRows=100, pageNo=1), timeout=30)
    stations = [it["stationName"] for it in r.json()["response"]["body"]["items"]]
    print(f"대구 측정소 {len(stations)}곳")
    rows = []
    for s in stations:
        r = requests.get(f"{BASE}/getMsrstnAcctoRltmMesureDnsty",
                         params=dict(common, stationName=s, dataTerm="3MONTH", numOfRows=3000, pageNo=1), timeout=60)
        items = r.json()["response"]["body"]["items"]
        for it in items:
            rows.append({"station": s, "dataTime": it["dataTime"],
                         **{k: it.get(f"{k}Value") for k in ("so2", "no2", "co", "o3", "pm10", "pm25")},
                         "so2Flag": it.get("so2Flag")})
        print(f"  {s}: {len(items)}시간")
        time.sleep(0.2)
    df = pd.DataFrame(rows)
    # 에어코리아는 자정을 '24:00'으로 적는다 → 다음 날 00:00
    t = df["dataTime"].str.replace(" 24:00", " 00:00")
    df["tm"] = pd.to_datetime(t) + pd.to_timedelta(df["dataTime"].str.endswith("24:00").astype(int), unit="D")
    for c in ("so2", "no2", "co", "o3", "pm10", "pm25"):
        df[c] = pd.to_numeric(df[c], errors="coerce")
    out = ROOT / "data" / "raw" / "airkorea" / f"airkorea_daegu_{df.tm.min():%Y%m%d}_{df.tm.max():%Y%m%d}.csv"
    out.parent.mkdir(parents=True, exist_ok=True)
    df.drop(columns="dataTime").to_csv(out, index=False, encoding="utf-8-sig")
    print(f"저장: {out.relative_to(ROOT)} ({len(df):,}행)")


if __name__ == "__main__":
    main()
