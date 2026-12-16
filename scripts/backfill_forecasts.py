"""예보를 저장하기 전(2026-12-10 저녁 전) 지난 날짜의 단계를, 그날 실제로 분 바람으로 지금 예보 계산(backend/forecast.py predict)에 넣어 채운다.
지난 예보 화면(/api/history)이 "자료 없음"으로 비던 날을 채우려는 것이다.

실행: python -X utf8 scripts/backfill_forecasts.py           (채울 줄 수만 보여 준다. DB는 바꾸지 않는다)
      python -X utf8 scripts/backfill_forecasts.py --apply   (공용 DB 에 넣는다. 확인받은 뒤에만. 중간에 끊기면 다시 실행한다)

- 바람: 기상청 대구 종관 관측(ASOS 143) 시간자료. 지난 3일 일별 예보(/api/forecast/daily)와 같은 관측소다.
- 센서 값은 넣지 않는다(빈 값). 그 시각 센서 값은 맞혀야 할 정답이라, 넣으면 실제보다 잘 맞는 것처럼 보인다.
  기온·습도·하늘도 저장해 둔 것이 없어 빈 값이다(recalc_forecasts.py 와 같다).
- 예보 저장이 시작된 시각(DB 의 가장 이른 예보 시각)보다 앞선 시각만 채운다. 그 뒤는 그때 낸 예보가 있다.
- 발표 시각(issued_at)은 그 저장 시작 시각으로 둔다. 그래서 넣는 줄은 모두 발표 시각이 예보 시각보다 늦다 = 나중에 다시 계산한 값이고,
  지난 예보 화면은 이것을 "다시 계산"으로 표시하고, 예측 검증(verify.score_live)은 채점하지 않는다.
  "지금"으로 두지 않는 까닭: 서버는 가장 최근 발표 시각(forecast.latest_issued)을 보고 1시간마다 예보를 새로 내는데, 그게 밀리면 안 된다.
"""
import sys
import time
from collections import Counter
from datetime import datetime, timedelta
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from backend import forecast as F  # noqa: E402
from backend.db import get_db, pages  # noqa: E402
from scripts import live_server as W  # noqa: E402

START = datetime(2026, 11, 17, tzinfo=W.KST)  # 지난 예보 화면이 보는 4주(28일) 앞
CHUNK = timedelta(days=3)  # 기상청에 한 번에 묻는 길이


def past_wind(start: datetime, end: datetime) -> list[dict]:
    """start ~ end(앞쪽 포함, 뒤쪽 빼고) 정각 관측 바람. 3일씩 나눠 받는다."""
    out, t = {}, start
    while t < end:
        u = min(t + CHUNK, end)
        for left in (2, 1, 0):
            try:
                r = W.requests.get(W.ASOS_URL, timeout=30, params={"tm1": f"{t:%Y%m%d%H%M}", "tm2": f"{u:%Y%m%d%H%M}",
                                                                  "stn": 143, "help": 0, "authKey": W.os.environ["KMA_AWS_KEY"]})
                r.raise_for_status()
                break
            except W.requests.RequestException:
                if not left:
                    raise
                time.sleep(5)
        for row in W.parse_asos(r.text):
            if start <= row["tm"] < end:
                out[row["tm"]] = row
        t = u
        time.sleep(1)
    return [out[k] for k in sorted(out)]


def main() -> None:
    apply = "--apply" in sys.argv
    W.load_dotenv(ROOT / ".env")
    db, model = get_db(), F.file_model()
    zones = {z["id"] for z in model["zones"]}
    head = db.table("forecasts").select("target_at").order("target_at").limit(1).execute().data
    if not head:
        sys.exit("DB 에 예보가 하나도 없어요. 저장 시작 시각을 알 수 없어 멈춰요.")
    first = datetime.fromisoformat(head[0]["target_at"]).astimezone(W.KST)
    end = first.replace(minute=0, second=0, microsecond=0)  # 이 시각 앞만 채운다
    taken = {(r["zone_id"], datetime.fromisoformat(r["target_at"]).astimezone(W.KST))
             for r in pages(db.table("forecasts").select("zone_id,target_at").lt("target_at", end.isoformat()).order("target_at").order("zone_id"))}
    rows = past_wind(START, end)
    if not rows:
        sys.exit("기상청에서 지난 바람을 받지 못했어요. 키와 연결을 확인해 주세요.")
    hours = int((end - START).total_seconds() // 3600)
    print(f"바람 {len(rows)}시간 받음 (필요 {hours}시간, {START:%m/%d} ~ {end - timedelta(hours=1):%m/%d %H}시). 예보 저장 시작: {first:%m/%d %H:%M}")
    issued = end.isoformat()
    new = [{"zone_id": p["zone_id"], "target_at": p["target_at"].isoformat(), "issued_at": issued, "base_risk": p["base_risk"],
            "risk": p["base_risk"], "adjusted_at": None, "ou": None if p["ou"] is None else round(p["ou"], 3),
            "wind_dir": p["wind_dir"], "wind_speed": p["wind_speed"]}
           for p in F.predict(F.snap([dict(r) for r in rows]), model)
           if p["zone_id"] in zones and (p["zone_id"], p["target_at"]) not in taken]
    days = Counter(r["target_at"][:10] for r in new)
    print(f"새로 넣을 예보 {len(new)}줄, {len(days)}일 ({min(days)} ~ {max(days)}), 동 {len({r['zone_id'] for r in new})}곳")
    print("단계별 줄 수:", sorted(Counter(r["risk"] for r in new).items()))
    if not apply:
        print("바꾸지 않았어요. 넣으려면 --apply 를 붙여 다시 실행해요.")
        return
    for i in range(0, len(new), 500):
        for left in (3, 2, 1, 0):  # 같은 줄을 다시 보내도 결과가 같아서, 연결이 끊기면 다시 보낸다
            try:
                db.table("forecasts").upsert(new[i:i + 500]).execute()
                break
            except httpx.TransportError:
                if not left:
                    raise
                time.sleep(3)
    print(f"넣었어요. 발표 시각 {issued} 로 {len(new)}줄. 되돌리려면 발표 시각이 이 값이고 예보 시각이 그보다 앞선 줄만 지우면 돼요.")


if __name__ == "__main__":
    main()
