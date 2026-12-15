"""한 시간 안에 바람이 좌우로 얼마나 흔들리고(σv, m/s) 한쪽으로 얼마나 오래 쏠리는지(tl, 초)를 기상청 AWS 846(대구서구) 1분 자료로 잰다.

    .venv/Scripts/python -X utf8 scripts/measure_wind_meander.py
결과: data/processed/wind_meander.json   (필요: .env 의 KMA_AWS_KEY)

확산 모델(odor_model_v1.py)은 한 시간 평균 바람으로 계산해서, 흔들림을 넣지 않으면 냄새가 한 줄로만 간다.
1분 풍향·풍속을 시간마다 평균 바람 방향과 그 옆 방향으로 나눠, 옆 방향 성분의 표준편차와 지속 시간(자기상관을 0 이 될 때까지 더한 값)을
모델의 낮밤 × 풍속 칸마다 가운데 값으로 모은다.
"""
import json
import math
import os
import random
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from pathlib import Path

import numpy as np
import requests
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts.live_server import AWS_URL, SPEEDS, period_of  # noqa: E402

OUT = ROOT / "data" / "processed" / "wind_meander.json"
CACHE = ROOT / "data" / "raw" / "wind_1min" / "aws_846_hours.json"  # 받은 시간의 1분 바람. 다시 실행하면 빠진 시간만 받는다
NEED = 10  # 조건(낮밤 × 풍속)마다 잴 시간 수


def meander(wd, ws) -> tuple[float, float]:
    """1분 바람 → (평균 바람에 직각인 성분의 표준편차 m/s, 그 성분의 지속 시간 초)."""
    a, s = np.radians(np.asarray(wd, float)), np.asarray(ws, float)
    u, v = -s * np.sin(a), -s * np.cos(a)
    m = math.atan2(v.mean(), u.mean())
    c = v * math.cos(m) - u * math.sin(m)
    c = c - c.mean()
    var = float((c * c).mean())
    if var <= 0:
        return 0.0, 60.0
    tl = 0.5
    for k in range(1, len(c) // 2):
        r = float((c[:-k] * c[k:]).mean()) / var
        if r <= 0:
            break
        tl += r
    return math.sqrt(var), tl * 60


def parse(text: str) -> dict:
    """{시각(시): [(풍향, 풍속), ...]}. 1분 평균 칸(WD1, WS1)만 쓰고 빈 값(-99.9)은 뺀다."""
    out = {}
    for line in text.splitlines():
        f = line.split()
        if len(f) > 8 and f[0].isdigit() and f[1] == "846" and 0 <= float(f[2]) <= 360 and 0 <= float(f[3]) < 90:
            out.setdefault(datetime.strptime(f[0][:10], "%Y%m%d%H"), []).append((float(f[2]), float(f[3])))
    return out


def fetch(a: datetime) -> list:
    """a 시의 1분 바람. 두 번 해도 못 받으면 빈 목록(그 시간은 뺀다). 주소에 키가 들어 있어 오류 글은 찍지 않는다."""
    for _ in range(2):
        try:
            r = requests.get(AWS_URL, timeout=20, params={"tm1": f"{a:%Y%m%d%H%M}", "tm2": f"{a + timedelta(minutes=59):%Y%m%d%H%M}",
                                                          "stn": 846, "disp": 0, "help": 0, "authKey": os.environ["KMA_AWS_KEY"]})
            r.raise_for_status()
            return parse(r.text).get(a, [])
        except requests.RequestException:
            time.sleep(1)
    return []


def main() -> None:
    from scripts.train_forecast_model import load_wind
    load_dotenv(ROOT / ".env")
    CACHE.parent.mkdir(parents=True, exist_ok=True)
    cache = json.loads(CACHE.read_text(encoding="utf-8")) if CACHE.exists() else {}
    bins = {f"{p}_{s}": [] for p in ("day", "night") for s in SPEEDS}

    def add(k: str) -> None:
        rows = cache[k]
        if len(rows) >= 50:
            ws = float(np.mean([s for _, s in rows]))  # 칸은 그 한 시간의 실제 평균 풍속으로 나눈다
            bins[f"{period_of(int(k[8:]))}_{min(SPEEDS, key=lambda v: abs(v - ws))}"].append(meander(*zip(*rows)))

    for k in cache:
        add(k)
    # 1년치 시간별 바람에서 조건마다 시간을 무작위로(고정된 순서로) 골라 1분 자료를 받는다. 조건이 NEED 시간씩 차면 멈춘다
    todo = {b: [] for b in bins}
    for w in load_wind():
        todo[f"{w['period']}_{w['speed']}"].append(f"{w['tm']:%Y%m%d%H}")
    for v in todo.values():
        random.Random(7).shuffle(v)
    fails = 0
    while fails < 100 and (short := [b for b in bins if len(bins[b]) < NEED]):
        ks = [k for k in (next((k for k in iter(lambda: todo[b].pop(0) if todo[b] else None, None) if k not in cache), None) for b in short) if k]
        if not ks:
            break
        with ThreadPoolExecutor(4) as ex:  # 서버가 한 번에 20초 넘게 걸릴 때가 있어 4개씩 함께 받는다
            for k, got in zip(ks, ex.map(lambda k: fetch(datetime.strptime(k, "%Y%m%d%H")), ks)):
                if got:
                    cache[k] = got
                    add(k)
                else:
                    fails += 1
        CACHE.write_text(json.dumps(cache, separators=(",", ":")), encoding="utf-8")
        print({b: len(v) for b, v in bins.items()}, "못 받음", fails, flush=True)
    days = sorted(k[:8] for k in cache)
    out = {"source": "기상청 AWS 846(대구서구) 1분 자료", "period": [days[0], days[-1]] if days else [],
           "hours": {k: len(v) for k, v in bins.items()}, "sigma_v": {k: round(float(np.median([a for a, _ in v])), 2) if v else None for k, v in bins.items()},
           "tl": {k: round(float(np.median([b for _, b in v]))) if v else None for k, v in bins.items()}}
    print(json.dumps(out, ensure_ascii=False, indent=1))
    if min(len(v) for v in bins.values()) < NEED:
        sys.exit("잰 시간이 모자라 저장하지 않았어요. 다시 실행하면 빠진 시간만 이어서 받아요.")
    OUT.write_text(json.dumps(out, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
