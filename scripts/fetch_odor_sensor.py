"""서구 대기정보시스템 악취 센서 20곳의 시간별 값 수집 (학습 정답용).

실행: python -X utf8 scripts/fetch_odor_sensor.py [시작일=20251208] [끝일=20261207]
결과: data/raw/odor_sensor/hourly/YYYYMMDD.csv (tm, node, item, unit, value)
      data/raw/odor_sensor/nodes.csv (node, lat, lon)

- 2026-12-09 서구청 생활환경과에서 자동으로 받아도 된다는 답을 받았다(research/1208/1208_odor_sensor_note.md).
- 공식 API가 아니라 화면이 쓰는 주소(/airinfo/chartData)다. 한 번에 센서 하나의 하루 24시간이 온다.
- 센서 이름에 사업장 이름이 들어 있어 저장하지 않는다. 번호와 위치만 남긴다.
- 하루씩 파일로 남기고, 이미 받은 날짜는 다시 부르지 않는다. 못 받은 날짜는 빼고 넘어간다.
- 서버에 부담을 주지 않게 요청 사이를 띄운다.
"""
import csv
import sys
import time
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import requests

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data" / "raw" / "odor_sensor"
BASE = "http://222.104.245.139:8080/airinfo"
KST = ZoneInfo("Asia/Seoul")
WAIT = 0.3  # 초. 요청 사이 간격


def session() -> tuple[requests.Session, str]:
    s = requests.Session()
    html = s.get(f"{BASE}/monitor/moni1.html", timeout=20).text
    token = html.split("Csrf.TOKEN = '", 1)[1].split("'", 1)[0]
    return s, token


def save_nodes(s: requests.Session, token: str) -> list[str]:
    nodes = s.post(f"{BASE}/nodes", data={"_csrf": token}, timeout=20).json()
    with open(OUT / "nodes.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["node", "lat", "lon"])
        for n in nodes:
            w.writerow([n["nodeId"], n["latitude"], n["longitude"]])
    return [n["id"] for n in nodes]


def rows_of(day_json: list, node: str) -> list[list]:
    rows = []
    for item in day_json:
        for p in item["points"]:
            tm = datetime.fromtimestamp(p["time"] / 1000, KST).strftime("%Y%m%d%H%M")
            rows.append([tm, node.split(",")[-1], item["name"], item["unit"], p["value"]])
    return rows


def main() -> None:
    start = datetime.strptime(sys.argv[1] if len(sys.argv) > 1 else "20251208", "%Y%m%d").date()
    end = datetime.strptime(sys.argv[2] if len(sys.argv) > 2 else "20261207", "%Y%m%d").date()
    (OUT / "hourly").mkdir(parents=True, exist_ok=True)
    s, token = session()
    nodes = save_nodes(s, token)
    d, done, skipped = start, 0, []
    while d <= end:
        path = OUT / "hourly" / f"{d:%Y%m%d}.csv"
        if not path.exists() and d < date.today():
            rows = []
            try:
                for node in nodes:
                    r = s.post(f"{BASE}/chartData", timeout=30,
                               data={"node": node, "_csrf": token, "year": d.year, "month": d.month, "day": d.day})
                    r.raise_for_status()
                    rows += rows_of(r.json(), node)
                    time.sleep(WAIT)
            except (requests.RequestException, ValueError):
                skipped.append(f"{d:%Y%m%d}")
                s, token = session()  # 세션이 끊겼을 수 있으니 새로 연다
            else:
                with open(path, "w", newline="", encoding="utf-8") as f:
                    csv.writer(f).writerows([["tm", "node", "item", "unit", "value"], *rows])
                done += 1
                if done % 10 == 0:
                    print(f"{d:%Y-%m-%d}까지 {done}일 받음", flush=True)
        d += timedelta(days=1)
    print(f"새로 받은 날 {done}일, 못 받은 날 {len(skipped)}일 {skipped[:10]}")


if __name__ == "__main__":
    main()
