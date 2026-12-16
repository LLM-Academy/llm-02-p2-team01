"""기상청 ASOS 시간자료 수집 (대구 지점, 기본 최근 365일).

실행: .venv/bin/python scripts/fetch_asos.py [지점번호=143] [일수=365]
결과: data/raw/asos_<지점>_<시작>_<끝>.csv
필요: .env 의 DATA_GO_KR_KEY (공공데이터포털 일반 인증키 Decoding, 'ASOS 시간자료 조회서비스' 활용신청 후)

주의
- 지점번호 143(대구)은 확인 필요값이다. 결과의 stnNm 열이 '대구'인지 확인한다.
- 이 API는 전날까지만 조회된다. 한 번에 최대 999행이라 30일씩 나눠 받는다.
- 키 값은 출력하지 않는다.
"""
import os
import sys
import time
from datetime import date, timedelta
from pathlib import Path

import pandas as pd
import requests
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
URL = "http://apis.data.go.kr/1360000/AsosHourlyInfoService/getWthrDataList"


def fetch(key: str, stn: str, start: date, end: date) -> list[dict]:
    params = {
        "serviceKey": key, "pageNo": 1, "numOfRows": 999, "dataType": "JSON",
        "dataCd": "ASOS", "dateCd": "HR", "stnIds": stn,
        "startDt": start.strftime("%Y%m%d"), "startHh": "00",
        "endDt": end.strftime("%Y%m%d"), "endHh": "23",
    }
    for wait in (5, 15, 0):  # 잠깐 끊기는 일이 있어 세 번까지 받는다
        try:
            r = requests.get(URL, params=params, timeout=30)
            body = r.json()["response"]
            if body["header"]["resultCode"] == "00":
                return body["body"]["items"]["item"]
            why = f"API 오류 {body['header']['resultCode']}: {body['header']['resultMsg']}"
        except requests.JSONDecodeError:
            why = f"JSON이 아닌 응답({r.status_code}, 키 미등록·승인 대기일 수 있음): {r.text[:200]}"
        except requests.RequestException as e:
            why = f"연결 오류 {type(e).__name__}"  # 주소에 키가 들어 있어 오류 글은 남기지 않는다
        time.sleep(wait)
    raise SystemExit(why)


def main() -> None:
    load_dotenv(ROOT / ".env")
    key = os.getenv("DATA_GO_KR_KEY")
    if not key:
        raise SystemExit(".env 에 DATA_GO_KR_KEY 가 없습니다. docs/01_도구_데이터_준비가이드.md 4-4 참고")
    stn = sys.argv[1] if len(sys.argv) > 1 else "143"
    days = int(sys.argv[2]) if len(sys.argv) > 2 else 365
    end = date.today() - timedelta(days=1)
    start = end - timedelta(days=days - 1)

    rows, s = [], start
    while s <= end:
        e = min(s + timedelta(days=29), end)
        part = fetch(key, stn, s, e)
        rows += part
        print(f"  {s} ~ {e}: {len(part)}행")
        s = e + timedelta(days=1)
        time.sleep(0.3)

    df = pd.DataFrame(rows)
    keep = [c for c in ["tm", "stnId", "stnNm", "ta", "ws", "wd", "hm", "pa", "rn", "dc10Tca", "icsr", "ss"] if c in df]
    df = df[keep]
    out = ROOT / "data" / "raw" / f"asos_{stn}_{start:%Y%m%d}_{end:%Y%m%d}.csv"
    out.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(out, index=False, encoding="utf-8-sig")
    print(f"저장: {out.relative_to(ROOT)} ({len(df)}행, 지점명 {df['stnNm'].iloc[0] if len(df) else '-'})")


if __name__ == "__main__":
    main()
