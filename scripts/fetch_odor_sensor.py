"""서구 대기정보시스템 악취·기상 센서 22곳의 시간별 값 수집.

실행: .venv/bin/python -X utf8 scripts/fetch_odor_sensor.py            (어제까지 최근 365일)
      .venv/bin/python -X utf8 scripts/fetch_odor_sensor.py 2026-11-01 2026-11-30
결과:
  data/raw/odor_sensor/odor_sensor_nodes.csv                       센서 id·이름·위도·경도
  data/raw/odor_sensor/odor_sensor_hourly_<시작>_<끝>.csv          센서·시각·항목·단위·값 (긴 형식)
  data/raw/odor_sensor_cache/YYYYMMDD.csv                          날짜별 캐시. 다시 실행하면 이미 받은 날짜는 건너뛴다

- 출처: 대구 서구청 서구 대기정보시스템 (http://222.104.245.139:8080/airinfo/) "통계 및 트렌드" 화면이 쓰는 값.
  공식 API가 아니다. 서버에 부담이 가지 않게 요청 사이에 DELAY초를 쉰다.
- 데이터 라벨: 실제 (간이 측정). 서구청은 "센서방식에 의한 간이 측정"이며 참고자료라고 안내한다.
- 항목: NH₃·H₂S·TVOC(ppm), 온도·습도, 기상 센서는 풍향·풍속도 있다. 값은 화면과 같은 단위로 저장한다.
- 센서 이름에 사업장 이름이 들어 있다. 주민 화면·주민용 API에는 이름을 그대로 내보내지 않는다.
- 시각은 한국 시간(Asia/Seoul), 각 시간 구간의 시작 시각이다.
"""
import re
import sys
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pandas as pd
import requests

ROOT = Path(__file__).resolve().parents[1]
BASE = "http://222.104.245.139:8080/airinfo"
OUT_DIR = ROOT / "data" / "raw" / "odor_sensor"
CACHE_DIR = ROOT / "data" / "raw" / "odor_sensor_cache"
KST = timezone(timedelta(hours=9))
DELAY = 0.5  # 요청 사이 쉬는 시간(초)
HEADERS = {"User-Agent": "Mozilla/5.0 (education project; odor forecast validation)"}


class Session:
    """화면을 한 번 열어 세션 쿠키와 CSRF 토큰을 받는다. 만료되면 다시 받는다."""

    def __init__(self) -> None:
        self.s = requests.Session()
        self.s.headers.update(HEADERS)
        self.token = ""
        self.refresh()

    def refresh(self) -> None:
        html = self.s.get(f"{BASE}/monitor/moni1.html", timeout=30).text
        m = re.search(r"Csrf\.TOKEN = '([^']+)'", html)
        if not m:
            raise SystemExit("CSRF 토큰을 찾지 못했습니다. 사이트 구조가 바뀌었는지 확인하세요.")
        self.token = m.group(1)

    def post(self, path: str, data: dict) -> list:
        for attempt in range(4):
            try:
                r = self.s.post(f"{BASE}/{path}", data={**data, "_csrf": self.token}, timeout=30)
                if r.status_code == 200 and r.text.lstrip().startswith("["):
                    return r.json()
            except requests.RequestException:
                pass
            time.sleep(2 * (attempt + 1))
            self.refresh()
        raise RuntimeError(f"{path} {data} 요청 실패")


def fetch_nodes(sess: Session) -> pd.DataFrame:
    nodes = sess.post("nodes", {})
    df = pd.DataFrame(nodes)[["id", "name", "latitude", "longitude"]]
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    df.to_csv(OUT_DIR / "odor_sensor_nodes.csv", index=False, encoding="utf-8-sig")
    return df


def to_rows(node_id: str, series: list) -> list:
    rows = []
    for e in series:
        unit = e.get("unit", "")
        # 화면(moni3_c.html)과 같게: ppm이 아닌 항목은 1000을 곱해야 실제 단위가 된다
        scale = 1 if unit == "ppm" else 1000
        for p in e.get("points", []):
            if p.get("value") is None:
                continue
            tm = datetime.fromtimestamp(p["time"] / 1000, KST).strftime("%Y-%m-%d %H:%M")
            rows.append({"node_id": node_id, "tm": tm, "item": e["name"], "unit": unit, "value": p["value"] * scale})
    return rows


def fetch_day(sess: Session, node_ids: list, d: date) -> pd.DataFrame:
    rows = []
    for nid in node_ids:
        series = sess.post("chartData", {"node": nid, "year": d.year, "month": d.month, "day": d.day})
        rows += to_rows(nid, series)
        time.sleep(DELAY)
    return pd.DataFrame(rows, columns=["node_id", "tm", "item", "unit", "value"])


def main() -> None:
    if len(sys.argv) == 3:
        start, end = date.fromisoformat(sys.argv[1]), date.fromisoformat(sys.argv[2])
    else:
        end = datetime.now(KST).date() - timedelta(days=1)
        start = end - timedelta(days=364)
    sess = Session()
    nodes = fetch_nodes(sess)
    node_ids = nodes["id"].tolist()
    print(f"센서 {len(node_ids)}곳, {start} ~ {end}")

    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    days = [start + timedelta(days=i) for i in range((end - start).days + 1)]
    for i, d in enumerate(days, 1):
        path = CACHE_DIR / f"{d:%Y%m%d}.csv"
        if path.exists():
            continue
        try:
            df = fetch_day(sess, node_ids, d)
        except RuntimeError as err:
            print(f"  {d}: 건너뜀 ({err})")  # 못 받은 날짜는 빼고 계속한다
            continue
        df.to_csv(path, index=False, encoding="utf-8-sig")
        print(f"  [{i}/{len(days)}] {d}: {len(df):,}행", flush=True)

    files = [CACHE_DIR / f"{d:%Y%m%d}.csv" for d in days if (CACHE_DIR / f"{d:%Y%m%d}.csv").exists()]
    df = pd.concat([pd.read_csv(f, dtype={"node_id": str}) for f in files], ignore_index=True)
    df = df.merge(nodes.rename(columns={"id": "node_id", "name": "node_name"}), on="node_id", how="left")
    out = OUT_DIR / f"odor_sensor_hourly_{start:%Y%m%d}_{end:%Y%m%d}.csv"
    df.to_csv(out, index=False, encoding="utf-8-sig")
    print(f"저장: {out.relative_to(ROOT)} ({len(df):,}행, {len(files)}/{len(days)}일)")


if __name__ == "__main__":
    main()
