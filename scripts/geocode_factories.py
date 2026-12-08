"""서구 공장 주소 → 좌표 (브이월드 지오코더).

실행: .venv/bin/python scripts/geocode_factories.py            (염색산단만)
      .venv/bin/python scripts/geocode_factories.py --all      (서구 공장 전체 1,068곳)
입력: data/processed/factories_seogu.csv  (factories_filter.py 결과)
결과: data/processed/factories_geo.csv    (위도·경도·변환 방식 추가)
필요: .env 의 VWORLD_KEY

- 도로명 주소로 먼저 찾고, 실패하면 지번 주소로 다시 찾는다.
- 이미 찾은 주소는 data/processed/geocode_cache.json 에 저장해 다시 부르지 않는다.
- 키 값은 출력하지 않는다.
- 회사명은 구청 모드 전용이다.
  주민 화면(prototype)에는 좌표 묶음만 넘기고 회사명은 넘기지 않는다.
"""
import json
import os
import re
import sys
import time
from pathlib import Path

import pandas as pd
import requests
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "data" / "processed" / "factories_seogu.csv"
OUT = ROOT / "data" / "processed" / "factories_geo.csv"
CACHE = ROOT / "data" / "processed" / "geocode_cache.json"
URL = "https://api.vworld.kr/req/address"


def clean(addr: str) -> str:
    """'대구광역시 서구 북비산로 1, (1블록) (비산동)' → '대구광역시 서구 북비산로 1'"""
    a = re.sub(r"\(.*?\)", " ", addr)
    a = a.split(",")[0]
    return re.sub(r"\s+", " ", a).strip()


def geocode(key: str, addr: str, kind: str):
    params = {"service": "address", "request": "getcoord", "version": "2.0", "crs": "epsg:4326",
              "address": addr, "refine": "true", "simple": "false", "format": "json", "type": kind, "key": key}
    r = requests.get(URL, params=params, timeout=15)
    r.raise_for_status()
    res = r.json()["response"]
    if res["status"] == "OK":
        p = res["result"]["point"]
        return float(p["y"]), float(p["x"])
    if res["status"] == "ERROR":
        raise SystemExit(f"브이월드 오류: {res['error'].get('text', res['error'])}")
    return None


def main() -> None:
    load_dotenv(ROOT / ".env")
    key = os.getenv("VWORLD_KEY")
    if not key:
        raise SystemExit(".env 에 VWORLD_KEY 가 없습니다.")
    df = pd.read_csv(SRC, dtype=str).fillna("")
    if "--all" not in sys.argv:
        df = df[df["단지명"].str.contains("염색")]
    cache = json.loads(CACHE.read_text()) if CACHE.exists() else {}

    lat, lon, how = [], [], []
    for i, addr in enumerate(df["공장주소"], 1):
        a = clean(addr)
        if a not in cache:
            got, kind = None, "-"
            for k in ("road", "parcel"):
                got = geocode(key, a, k)
                if got:
                    kind = k
                    break
                time.sleep(0.05)
            cache[a] = [got[0], got[1], kind] if got else [None, None, "실패"]
            time.sleep(0.05)
        y, x, k = cache[a]
        lat.append(y); lon.append(x); how.append(k)
        if i % 25 == 0:
            print(f"  {i}/{len(df)}")
            CACHE.write_text(json.dumps(cache, ensure_ascii=False))
    CACHE.write_text(json.dumps(cache, ensure_ascii=False))

    df = df.assign(lat=lat, lon=lon, 변환=how)
    df.to_csv(OUT, index=False, encoding="utf-8-sig")
    ok = df["lat"].notna().sum()
    print(f"좌표 변환 {ok}/{len(df)}곳 성공 ({df['변환'].value_counts().to_dict()})")
    print(f"저장: {OUT.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
