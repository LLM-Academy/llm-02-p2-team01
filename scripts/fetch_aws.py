"""기상청 API허브 방재기상관측(AWS) 매분자료 → 시간자료로 정리해 저장.

실행: .venv/bin/python scripts/fetch_aws.py [지점번호=846] [일수=31]
결과: data/raw/aws_<지점>_<시작>_<끝>.csv (ASOS 파일과 같은 칸: tm, stnId, stnNm, ta, ws, wd)
필요: .env 의 KMA_APIHUB_KEY 또는 KMA_AWS_KEY ('방재기상관측(AWS 매분자료)' 활용신청 후)

- 매시 정각의 10분 평균 풍향·풍속(WD10, WS10)을 그 시각의 값으로 쓴다(ASOS 시간자료와 같은 정의).
- AWS 풍향은 0 = 북, 360 = 무풍이다. ASOS 와 맞추려고 무풍은 0, 북은 360 으로 바꿔 저장한다.
- -50 이하 값은 결측이다.
- 하루씩 받아 data/raw/aws_cache/ 에 원문을 남긴다. 이미 받은 지난 날짜는 다시 부르지 않는다.
- 응답이 중간에 끊기면(끝 표시 #7777END 없음) 버리고 다시 받는다.
- 일부 날짜를 못 받으면 그 날짜만 빼고 저장한다.
"""
import csv
import os
import sys
import time
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import requests
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
URL = "https://apihub.kma.go.kr/api/typ01/cgi-bin/url/nph-aws2_min"
KST = ZoneInfo("Asia/Seoul")
# 지점 이름(기상청 날씨누리 AWS 매분관측자료 화면에서 확인). 846: 대구광역시 서구 중리동, 해발 76m
NAMES = {"846": "대구서구"}


def load_key() -> str:
    load_dotenv(ROOT / ".env")
    key = os.getenv("KMA_APIHUB_KEY") or os.getenv("KMA_AWS_KEY")
    if not key:
        raise SystemExit(".env 에 KMA_APIHUB_KEY(또는 KMA_AWS_KEY)가 없습니다.")
    return key


def fetch_range(key: str, stn: str, tm1: str, tm2: str) -> str | None:
    """응답이 중간에 끊기는 일이 있어 끝 표시(#7777END)까지 온 응답만 받아들인다."""
    params = {"tm1": tm1, "tm2": tm2, "stn": stn, "disp": "0", "help": "0", "authKey": key}
    for _ in range(3):
        try:
            r = requests.get(URL, params=params, timeout=30)
            if r.status_code in (401, 403):
                raise SystemExit(f"API 거절({r.status_code}): 키와 'AWS 매분자료' 활용신청을 확인해 주세요.")
            if r.status_code == 200 and "#START7777" in r.text and "#7777END" in r.text:
                return r.text
        except requests.RequestException:
            pass
        time.sleep(2)
    return None


def fetch_day(key: str, stn: str, day: datetime, cache: Path) -> str | None:
    fp = cache / f"{stn}_{day:%Y%m%d}.txt"
    today = datetime.now(KST).date()
    if fp.exists() and day.date() < today:
        text = fp.read_text(encoding="utf-8")
        if "#7777END" in text:
            return text
    text = fetch_range(key, stn, f"{day:%Y%m%d}0000", f"{day:%Y%m%d}2359")
    if text is None:  # 하루치가 안 오면 6시간씩 나눠 받는다
        parts = [fetch_range(key, stn, f"{day:%Y%m%d}{h:02d}00", f"{day:%Y%m%d}{h + 5:02d}59") for h in (0, 6, 12, 18)]
        if any(x is None for x in parts):
            return None
        text = "\n".join(parts)
    if day.date() < today:
        fp.write_text(text, encoding="utf-8")
    return text


def hourly_rows(text: str, stn: str):
    for line in text.splitlines():
        if not line or line.startswith("#"):
            continue
        p = line.split()
        if len(p) < 9 or p[1] != stn or not p[0].endswith("00"):
            continue
        tm = datetime.strptime(p[0], "%Y%m%d%H%M")
        wd, ws, ta = float(p[6]), float(p[7]), float(p[8])
        if wd <= -50 or ws <= -50:
            continue
        wd = 0.0 if round(wd) == 360 else (360.0 if round(wd) == 0 else wd)  # ASOS 규칙으로
        yield {"tm": f"{tm:%Y-%m-%d %H:%M}", "stnId": stn, "stnNm": NAMES.get(stn, stn),
               "ta": "" if ta <= -50 else ta, "ws": ws, "wd": round(wd)}


def main():
    stn = sys.argv[1] if len(sys.argv) > 1 else "846"
    days = int(sys.argv[2]) if len(sys.argv) > 2 else 31
    key = load_key()
    cache = ROOT / "data" / "raw" / "aws_cache"
    cache.mkdir(parents=True, exist_ok=True)
    end = datetime.now(KST).replace(hour=0, minute=0, second=0, microsecond=0, tzinfo=None) - timedelta(days=1)
    start = end - timedelta(days=days - 1)
    rows, miss = [], []
    for i in range(days):
        d = start + timedelta(days=i)
        text = fetch_day(key, stn, d, cache)
        got = list(hourly_rows(text, stn)) if text else []
        if not got:
            miss.append(f"{d:%m-%d}")
        rows += got
        time.sleep(0.3)
    if not rows:
        raise SystemExit("받은 자료가 없습니다. 활용신청과 키를 확인해 주세요.")
    for old in (ROOT / "data" / "raw").glob(f"aws_{stn}_*.csv"):
        old.unlink()
    out = ROOT / "data" / "raw" / f"aws_{stn}_{start:%Y%m%d}_{end:%Y%m%d}.csv"
    with out.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=["tm", "stnId", "stnNm", "ta", "ws", "wd"])
        w.writeheader()
        w.writerows(rows)
    print(f"저장: {out.relative_to(ROOT)} ({len(rows)}시간)")
    if miss:
        print(f"못 받은 날짜(제외): {', '.join(miss)}")


if __name__ == "__main__":
    main()
