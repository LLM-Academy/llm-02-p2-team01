"""법 기준(OU) 단계로 바꾸기 전에 낸 예보를, 그때 예보에 쓴 바람과 그때까지의 센서 값으로 지금 식·지금 동에 맞게 다시 계산해 저장한다.

실행: python -X utf8 scripts/recalc_forecasts.py           (바뀔 것만 보여 준다. DB는 바꾸지 않는다)
      python -X utf8 scripts/recalc_forecasts.py --apply   (공용 DB 를 바꾼다. 확인받은 뒤에만. 중간에 끊기면 다시 실행한다)

- 발표(issued_at)마다 다시 계산해서 예측 검증도 "몇 시간 전 예보"를 그대로 채점할 수 있다.
- 모델은 저장소 파일을 쓴다. 2026-12-07 까지의 자료로 학습해서, 다시 채점하는 12월 10일 뒤의 센서 값은 배운 적 없는 정답이다.
- 새 동 번호 줄만 쓴다. 옛 법정동 번호 줄(그때 실제로 보인 단계)은 그대로 둔다. 바뀌는 줄은 먼저 data/backup/ 에 남긴다.
- 그때의 기온·습도·하늘은 저장하지 않아 빈 값으로 계산한다.
"""
import json
import sys
import time
from collections import Counter
from datetime import datetime, timedelta
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from backend import forecast as F  # noqa: E402
from backend import verify as V  # noqa: E402
from backend.db import get_db, pages  # noqa: E402
from scripts.live_server import KST  # noqa: E402

LAW_SINCE = datetime(2026, 12, 14, 9, 28, tzinfo=KST)  # 법 기준 단계를 쓰는 서버를 배포한 때
BACKUP = ROOT / "data" / "backup" / "forecasts_before_law.json"


def at(t: str) -> datetime:
    return datetime.fromisoformat(t).astimezone(KST)


def sensors_at(observed: dict, issued: datetime) -> dict:
    """발표 시각까지 3시간 안의 가장 최근 센서 값. F.fetch_sensors 와 같은 모양이다. observed: V.zone_observed 결과."""
    out = {}
    for (zone, t), ou in sorted(observed.items(), key=lambda x: x[0][1]):
        if issued - timedelta(hours=3) <= t <= issued:
            out[zone] = (int(ou > F.OU_EDGES[1]), t, [], ou)
    return out


def recalc(rows: list[dict], observed: dict, model: dict) -> list[dict]:
    """예전 예보 줄 → 다시 계산한 forecasts 줄. 바람은 한 발표의 같은 시각이면 모든 동이 같다."""
    runs = {}
    for r in rows:
        runs.setdefault(r["issued_at"], {})[at(r["target_at"])] = {"tm": at(r["target_at"]), "wd": r["wind_dir"], "ws": r["wind_speed"]}
    out = []
    for issued, hours in runs.items():
        for p in F.predict(F.snap([hours[t] for t in sorted(hours)]), model, sensors_at(observed, at(issued))):
            out.append({"zone_id": p["zone_id"], "target_at": p["target_at"].isoformat(), "issued_at": issued, "base_risk": p["base_risk"],
                        "risk": p["base_risk"], "adjusted_at": None, "ou": None if p["ou"] is None else round(p["ou"], 3),
                        "wind_dir": p["wind_dir"], "wind_speed": p["wind_speed"]})
    return out


def main() -> None:
    apply = "--apply" in sys.argv
    db, model, ref, cut = get_db(), F.file_model(), V.load_ref(), LAW_SINCE.isoformat()
    if apply:
        for d in (10, 11, 12, 13):  # 그때 못 받은 센서 값을 채운다
            V.fetch_obs(db, datetime(2026, 12, d).date(), ref)
    old = pages(db.table("forecasts").select("*").lt("issued_at", cut).order("issued_at").order("target_at").order("zone_id"))
    checks = pages(db.table("forecast_checks").select("*").eq("kind", "live").lt("issued_at", cut)
                   .order("issued_at").order("target_at").order("zone_id"))
    obs = V.zone_observed(pages(db.table("sensor_obs").select("node,observed_at,item,value").order("observed_at").order("node").order("item")), ref)
    new = recalc(old, obs, model)
    zones = {z["id"] for z in model["zones"]}
    if any(r["adjusted_at"] for r in old if r["zone_id"] in zones):
        sys.exit("새 동 번호에 제보를 반영한 예보가 있어요. 덮어쓰면 사라지니 멈춰요.")
    print(f"예전 발표 {len({r['issued_at'] for r in old})}번, 예보 {len(old)}줄 → 새 동 예보 {len(new)}줄 저장, 채점 {len(checks)}줄은 지우고 다시")
    print("단계별 줄 수: 예전", sorted(Counter(r["risk"] for r in old).items()), "→ 다시", sorted(Counter(r["risk"] for r in new).items()))
    if not apply:
        score = [(r["risk"], V.level_of_ou(obs[k])) for r in new if (k := (r["zone_id"], at(r["target_at"]))) in obs]
        print("센서 실측과 견준 단계 오차:", V.level_errors([a for a, _ in score], [b for _, b in score]))
        print("바꾸지 않았어요. 바꾸려면 --apply 를 붙여 다시 실행해요.")
        return
    BACKUP.parent.mkdir(parents=True, exist_ok=True)
    if not BACKUP.exists():  # 다시 실행할 때 원래 값 백업을 덮어쓰지 않는다
        BACKUP.write_text(json.dumps({"forecasts": [r for r in old if r["zone_id"] in zones], "forecast_checks": checks}, ensure_ascii=False), encoding="utf-8")
    for i in range(0, len(new), 500):
        for left in (3, 2, 1, 0):  # 같은 줄을 다시 저장해도 결과가 같아서, 연결이 끊기면 다시 보낸다
            try:
                db.table("forecasts").upsert(new[i:i + 500]).execute()
                break
            except httpx.TransportError:
                if not left:
                    raise
                time.sleep(3)
    db.table("forecast_checks").delete().eq("kind", "live").lt("issued_at", cut).execute()
    n = V.score_live(db, datetime.now(KST), ref, since=min(at(r["target_at"]) for r in old))
    print(f"저장했어요. 다시 채점 {len(n)}줄. 원래 값: {BACKUP}")


if __name__ == "__main__":
    main()
