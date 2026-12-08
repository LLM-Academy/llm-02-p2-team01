"""기상청 AWS(방재기상관측) 매시 정각 바람 수집 (기본: 846 대구서구, 최근 365일).

실행: .venv/bin/python scripts/fetch_aws.py [지점번호=846] [일수=365]
결과: data/raw/aws_<지점>_<시작>_<끝>.csv  (tm, wd, ws, ta)
필요: .env 의 KMA_AWS_KEY (기상청 API허브, 'AWS 매분자료' 활용신청 후)

주의
- wd(도)와 ws(m/s)는 정각 기준 10분 평균이다. 바람이 없으면 둘 다 0 이다.
- 한 시각에 한 번 호출한다(1년 8,760번). 중간에 끊겨도 같은 날 다시 실행하면 이어서 받는다.
- 못 받은 시각은 빼고 저장한다. 키 값은 출력하지 않는다.
"""
import csv
import os
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta
from pathlib import Path

import requests
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
URL = "https://apihub.kma.go.kr/api/typ01/cgi-bin/url/nph-aws2_min"


def parse(text: str, tm: str, stn: str) -> list[str] | None:
    """응답에서 그 시각·지점의 [tm, 풍향, 풍속, 기온]을 꺼낸다. 바람 값이 없으면 None."""
    for line in text.splitlines():
        f = line.split()
        if len(f) > 8 and f[0] == tm and f[1] == stn:
            wd, ws = float(f[6]), float(f[7])
            if 0 <= wd <= 360 and 0 <= ws < 90:
                return [tm, f[6], f[7], f[8] if float(f[8]) > -50 else ""]
    return None


def fetch(key: str, stn: str, tm: str) -> list[str] | None:
    for n in range(3):
        try:
            r = requests.get(URL, params={"tm2": tm, "stn": stn, "disp": 0, "help": 0, "authKey": key}, timeout=30)
        except requests.RequestException:
            time.sleep(2 * (n + 1))
            continue
        if r.status_code in (401, 403, 429):  # 활용신청 전이거나 호출 한도 초과: 계속 불러도 소용없다
            raise SystemExit(f"API 오류 {r.status_code}: 활용신청 또는 하루 호출 한도를 확인하세요.")
        if r.ok:
            return parse(r.text, tm, stn)
        time.sleep(2 * (n + 1))
    return None


def main() -> None:
    load_dotenv(ROOT / ".env")
    key = os.getenv("KMA_AWS_KEY")
    if not key:
        raise SystemExit(".env 에 KMA_AWS_KEY 가 없습니다.")
    stn = sys.argv[1] if len(sys.argv) > 1 else "846"
    days = int(sys.argv[2]) if len(sys.argv) > 2 else 365
    end = date.today() - timedelta(days=1)
    start = end - timedelta(days=days - 1)
    out = ROOT / "data" / "raw" / f"aws_{stn}_{start:%Y%m%d}_{end:%Y%m%d}.csv"
    out.parent.mkdir(parents=True, exist_ok=True)

    done, new = set(), not out.exists()
    if not new:
        with out.open(encoding="utf-8-sig") as f:
            done = {r["tm"] for r in csv.DictReader(f)}
    t0 = datetime(start.year, start.month, start.day)
    todo = [t for h in range(days * 24) if (t := f"{t0 + timedelta(hours=h):%Y%m%d%H%M}") not in done]

    with out.open("a", newline="", encoding="utf-8-sig" if new else "utf-8") as f, ThreadPoolExecutor(4) as pool:
        w = csv.writer(f)
        if new:
            w.writerow(["tm", "wd", "ws", "ta"])
        got = 0
        for i in range(0, len(todo), 240):
            rows = [r for r in pool.map(lambda t: fetch(key, stn, t), todo[i:i + 240]) if r]
            w.writerows(rows)
            f.flush()
            got += len(rows)
            print(f"  {todo[i][:8]}부터 {i + len(todo[i:i + 240])}/{len(todo)}시간, 받은 값 {got}", flush=True)
    print(f"저장: {out.relative_to(ROOT)} (새로 {got}시간, 못 받은 시각 {len(todo) - got})")


if __name__ == "__main__":
    s = "# 머리글\n202511110400   846   46.9    0.6   58.4    1.6   31.9    1.1    6.5    0.0\n"
    assert parse(s, "202511110400", "846") == ["202511110400", "31.9", "1.1", "6.5"]
    assert parse(s.replace("31.9", "-99.9"), "202511110400", "846") is None
    main()
