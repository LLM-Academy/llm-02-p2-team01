"""① 악취 예측 에이전트: 바람 → 확산 단계 → 학습 모델 → 동네별·시간대별 위험 단계(1~5) → LLM 이유 설명.

- 학습은 scripts/train_forecast_model.py 가 내 컴퓨터에서 하고, 결과 backend/forecast_model.json 만 서버가 읽는다.
  서버에는 lightgbm·numpy 가 없어도 되게 나무를 직접 따라간다(배포 서버 크기 제한).
- 예보는 누가 처음 물을 때 1시간마다 새로 만든다(무료 서버라 예약 실행 대신). 위험도를 먼저 저장하고 이유를 붙인다.
- 모델 파일이 없거나 읽지 못하면 확산 단계를 그대로 쓴다. LLM이 실패하면 정해진 문장을 쓴다. 예보는 멈추지 않는다.
- 사업장 이름은 쓰지 않는다. 배출원은 종류(염색산단, 처리 시설 등)만 LLM에 준다.
"""
import bisect
import json
import math
import re
from datetime import datetime, timedelta
from functools import lru_cache
from pathlib import Path

from fastapi import APIRouter

from backend.db import get_db
from backend.llm import ask_json, text_ok
from backend.odor_reports import reapply
from scripts import live_server as wind

router = APIRouter(prefix="/api")
MODEL_PATH = Path(__file__).with_name("forecast_model.json")
FEATURES = ["diff_lv", "park_km", "ws", "dir_sin", "dir_cos", "hour_sin", "hour_cos", "month_sin", "month_cos"]
REFRESH = timedelta(hours=1)
HOURS = 20
DIR_NAME = {0: "북", 45: "북동", 90: "동", 135: "남동", 180: "남", 225: "남서", 270: "서", 315: "북서"}


def frame_key(d: int, s: float, p: str) -> str:
    return f"d{d}_s{s}_{p}_b1_t1"  # data.js 의 확산 결과 이름. 건물·지형을 켠 기본 조건


def snap(rows: list[dict]) -> list[dict]:
    """바람 → 확산 조건(8방위·3풍속·낮밤). 바람이 거의 없으면 직전 풍향을 잇는다(live_server.build 와 같다)."""
    prev = 315
    for r in rows:
        if r["ws"] >= 0.5:
            prev = wind.DIRS[int(((r["wd"] + 22.5) % 360) // 45)]
        r["dir"], r["speed"], r["period"] = prev, min(wind.SPEEDS, key=lambda v: abs(v - r["ws"])), wind.period_of(r["tm"].hour)
    return rows


def features(diff_lv: float, park_km: float, ws: float, d: int, tm: datetime) -> list[float]:
    a, h, m = math.radians(d), 2 * math.pi * tm.hour / 24, 2 * math.pi * (tm.month - 1) / 12
    return [diff_lv, park_km, ws, math.sin(a), math.cos(a), math.sin(h), math.cos(h), math.sin(m), math.cos(m)]


@lru_cache(maxsize=1)
def load_model() -> dict | None:
    try:
        return json.loads(MODEL_PATH.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _leaf(node: dict, x: list[float]) -> float:
    while "leaf_value" not in node:  # LightGBM 숫자 나누기: 값 <= 기준이면 왼쪽
        node = node["left_child"] if x[node["split_feature"]] <= node["threshold"] else node["right_child"]
    return node["leaf_value"]


def predict_prob(model: dict, x: list[float]) -> float:
    return 1 / (1 + math.exp(-sum(_leaf(t["tree_structure"], x) for t in model["trees"])))


def level_of(model: dict | None, diff_lv: int, x: list[float]) -> int:
    if not model:
        return min(max(diff_lv, 1), 5)  # 모델이 없으면 확산 단계(0~5)를 1~5로
    return bisect.bisect(model["edges"], predict_prob(model, x)) + 1


def predict(rows: list[dict], model: dict) -> list[dict]:
    """rows: 시각별 바람(snap 을 거친 것). 동네마다 시각별 단계."""
    out = []
    for r in rows:
        zl = model["zone_levels"][frame_key(r["dir"], r["speed"], r["period"])]
        for z in model["zones"]:
            d = zl.get(z["id"], 0)
            out.append({"zone_id": z["id"], "target_at": r["tm"], "base_risk": level_of(model, d, features(d, z["park_km"], r["ws"], r["dir"], r["tm"])),
                        "wind_dir": r["wd"], "wind_speed": r["ws"], "dir": r["dir"], "source": model.get("zone_sources", {}).get(
                            frame_key(r["dir"], r["speed"], r["period"]), {}).get(z["id"])})
    return out


def weather_rows(now: datetime) -> list[dict]:
    """지금 실측 1칸 + 앞으로 예보. 기상청을 10분에 한 번만 부르는 live_server 캐시를 같이 쓴다."""
    obs = wind.cached("현재 바람", wind.fetch_now, now)
    fcst = wind.cached("예보", wind.fetch_fcst, now)
    rows = [{**obs, "tm": obs["tm"].replace(minute=0)}] if obs else []
    rows += [r for r in (fcst["rows"] if fcst else []) if r["tm"] > now]
    return snap([dict(r) for r in rows[:HOURS]])


def fallback(z: dict) -> dict:
    top = max(z["hours"], key=lambda h: h["risk"])
    action = ("창문을 닫아 두고, 외출할 때는 마스크를 챙겨 주세요." if top["risk"] >= 4 else
              "환기는 짧게 해 주세요." if top["risk"] == 3 else "환기하기 좋은 때예요.")
    return {"reason": f"{DIR_NAME[top['dir']]}풍 {top['ws']}m/s 바람 예보를 바탕으로 계산한 예측이에요.", "action": action}


def summary(z: dict, groups: list) -> dict:
    """동 하나를 LLM에 보낼 한 줄로 줄인다(Groq 무료 한도: 분당 8,000토큰)."""
    hs = z["hours"][:12]
    top = max(h["risk"] for h in hs)
    peak = [h for h in hs if h["risk"] == top]
    src = dict(zip(groups, peak[0]["source"])) if peak[0]["source"] else {}
    main = max(src, key=src.get) if src else None
    return {"zone": z["id"], "name": z["name"], "peak_risk": top, "peak_hours": [h["hour"] for h in peak][:4],
            "wind_from": DIR_NAME[peak[0]["dir"]], "wind_speed": peak[0]["ws"],
            **({"main_source": main, "source_percent": src[main]} if main else {})}


def action_ok(action: str, risk: int, allowed: set[str]) -> bool:
    """4단계 이상인데 환기를 권하는 글('창문을 닫고 환기하고 …')은 서로 어긋나서 버린다.
    '환기 대신'·'환기하지'·'환기는 미루고'처럼 말리는 말을 빼고도 '환기'가 남으면 권하는 글로 본다."""
    rest = re.sub(r"환기(\s*대신|하지|[는를]\s*(하지|미루|피하|나중))", "", action)
    return text_ok(action, allowed) and not (risk >= 4 and "환기" in rest)


def explain(zones: list[dict], groups: list) -> dict:
    """동마다 {reason, action}. 앞으로 12시간 단계가 3 이상인 동 중 높은 6곳만 LLM에 묻고 나머지는 정해진 문장."""
    out = {z["id"]: fallback(z) for z in zones}
    busy = sorted((z for z in zones if max(h["risk"] for h in z["hours"][:12]) >= 3),
                  key=lambda z: -max(h["risk"] for h in z["hours"][:12]))[:6]
    if not busy:
        return out
    data = {"zones": [summary(z, groups) for z in busy]}
    allowed = {str(v) for d in data["zones"] for v in (d["peak_risk"], d["wind_speed"], d.get("source_percent"), *d["peak_hours"]) if v is not None}
    allowed |= {"1", "2", "3", "4", "5", "12"}
    ids = {z["id"] for z in busy}
    peak = {d["zone"]: d["peak_risk"] for d in data["zones"]}
    task = ('동네마다 앞으로 12시간 중 악취 위험이 가장 높은 단계(peak_risk, 1~5, 예측)와 그 시각(peak_hours), 그때 바람, 가장 큰 배출원 종류가 주어진다. '
            '동네마다 왜 그 시간에 냄새가 심할 것으로 보이는지(reason, 한 문장)와 주민이 할 행동(action: 창문·환기·외출·마스크 중, 한 문장)을 쓴다. '
            'peak_risk가 4 이상이면 환기하라고 쓰지 말고 창문을 닫아 두라고 쓴다. '
            '배출원은 main_source 이름만 쓰고 "때문"이라고 단정하지 말고 "쪽에서 바람이 불어올 것으로 보여요"처럼 쓴다. '
            '답: {"zones":[{"zone":"동 코드","reason":"...","action":"..."}]}')

    def check(a):
        got = {z["zone"]: z for z in a["zones"] if z["zone"] in ids}
        return len(got) == len(ids) and all(text_ok(z["reason"], allowed) and action_ok(z["action"], peak[k], allowed)
                                            for k, z in got.items())
    answer = ask_json(task, data, check)
    for z in (answer or {}).get("zones", []):
        if z["zone"] in ids:
            out[z["zone"]] = {"reason": z["reason"].strip(), "action": z["action"].strip()}
    return out


def refresh(now: datetime) -> None:
    model, rows = load_model(), weather_rows(now)
    if not model or not rows:
        return
    db = get_db()
    preds = predict(rows, model)
    db.table("forecasts").insert([{"zone_id": p["zone_id"], "target_at": p["target_at"].isoformat(), "issued_at": now.isoformat(),
                                   "base_risk": p["base_risk"], "risk": p["base_risk"], "wind_dir": p["wind_dir"],
                                   "wind_speed": p["wind_speed"]} for p in preds]).execute()
    try:
        reapply(db, now)  # 30분 안의 제보는 새 예보에도 남긴다
    except Exception:
        pass  # 제보 쪽 오류로 예보가 멈추지 않게 한다(예보가 먼저다)
    names = {z["id"]: z["name"] for z in db.table("zones").select("id,name").execute().data}
    zones = [{"id": zid, "name": names.get(zid, zid), "hours": [
        {"hour": p["target_at"].hour, "risk": p["base_risk"], "dir": p["dir"], "ws": p["wind_speed"], "source": p["source"]}
        for p in preds if p["zone_id"] == zid]} for zid in names if any(p["zone_id"] == zid for p in preds)]
    texts = explain(zones, model.get("groups", []))
    db.table("explanations").upsert([{"zone_id": zid, **t, "why_changed": None, "created_at": now.isoformat()}
                                     for zid, t in texts.items()]).execute()


def latest_issued() -> datetime | None:
    rows = get_db().table("forecasts").select("issued_at").order("issued_at", desc=True).limit(1).execute().data
    return datetime.fromisoformat(rows[0]["issued_at"]) if rows else None


@router.get("/forecast")
def forecast():
    """동네별 앞으로 20시간 위험 단계(예측)와 이유. 로그인 없이 볼 수 있다. 사업장 이름은 없다."""
    now = datetime.now(wind.KST).replace(second=0, microsecond=0)
    last = latest_issued()
    if not last or now - last >= REFRESH:
        refresh(now)
    db = get_db()
    rows = (db.table("latest_forecasts").select("zone_id,target_at,risk,base_risk,adjusted_at,wind_dir,wind_speed,is_virtual")
            .gte("target_at", (now - timedelta(hours=1)).isoformat()).order("target_at").execute().data)
    texts = {e["zone_id"]: e for e in db.table("explanations").select("zone_id,reason,action,why_changed").execute().data}
    model = load_model() or {}
    zones = {}
    for r in rows:
        zones.setdefault(r["zone_id"], []).append(r)
    return {"issued_at": (latest_issued() or now).isoformat(), "kind": "예측", "label": model.get("label", "확산 계산 단계(학습 모델 없음)"),
            "zones": [{"zone_id": zid, "hours": hs, "explanation": texts.get(zid)} for zid, hs in zones.items()]}
