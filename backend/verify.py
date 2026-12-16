"""⑤ 예측 검증 에이전트: 예보가 맞았는지 센서 정답과 맞춰 채점하고, AI가 평가 글과 "어디서 틀리는지" 주장을 쓴다.
그 주장도 정답과 다시 맞춰 본다(검증의 검증).

- 정답: 서구청 악취 센서(간이 측정, 참고용). 물질(NH₃, H₂S, TVOC)마다 서구청 환산식으로 희석배수(OU)로 바꿔 가장 큰 값을 1~5단계로 나눈다
  (확산 계산·학습과 같은 경계 1·10·15·20 OU, backend/odor_units.py). 3단계 이상이면 "냄새 의심".
  동 정답 = 그 동 센서 가운데 가장 큰 OU 의 단계. 센서가 없는 동은 채점하지 않는다. 출처: 대구광역시 서구청 대기정보시스템
- 채점(코드): 예보 3단계 이상을 "냄새 예보"로 보고 적중률·헛경보율·정확도, 단계 자체로 AUC를 낸다. 단계 오차(예보 단계 - 실제 단계)도 낸다.
  기준 예측 둘과 비교한다: "늘 냄새 없음", "그대로 예측"(발표 시각에 냄새 의심이었으면 계속 그렇다고 봄).
- 평가(AI): 코드 숫자로 등급(좋음·보통·나쁨·판단 보류)과 요약, 조건별 주장(예: 서풍일 때 과대 예측)을 쓴다. 숫자는 만들지 않는다.
  지난 7일 채점표로 하루 한 번만 쓴다. 나머지 시간의 줄은 content 가 비어 있다.
- 검증의 검증(코드): AI 등급이 코드 규칙 등급과 같은지, 주장마다 그 조건에서 정말 과대·과소였는지 맞춰 적중 비율을 낸다.
- 운영: 매시 7분 Supabase pg_cron 이 /api/cron/verify 를 부른다(supabase/migrations/20261212210000_schedule_verify.sql). GitHub Actions 는 예비다. 예보를 새로 만들고(오래됐으면), 시각이 지난 예보 칸을 채점한다.
"""
import json
import os
from datetime import datetime, timedelta
from pathlib import Path

from fastapi import APIRouter, Header, HTTPException

from backend.db import get_db, pages
from backend.llm import ask_json, text_ok
from backend.odor_units import level_of_ou, ou_of
from scripts import live_server as wind

router = APIRouter(prefix="/api")
REF = Path(__file__).with_name("sensor_ref.json")  # scripts/export_sensor_ref.py 가 만든 센서 → 동, 센서·물질별 기준값
EVENT = 3          # 이 단계 이상이면 "냄새 예보"
MIN_N, MIN_EVENTS = 30, 5
BIAS = 0.05        # 주장이 맞았다고 볼 과대·과소 차이
GRADES = ("좋음", "보통", "나쁨", "판단 보류")
DIR_KO = {0: "북", 45: "북동", 90: "동", 135: "남동", 180: "남", 225: "남서", 270: "서", 315: "북서"}


def load_ref() -> dict:
    return json.loads(REF.read_text(encoding="utf-8")) if REF.exists() else {"nodes": {}}


def zone_observed(obs: list[dict], ref: dict) -> dict:
    """센서 값 [{node, observed_at, item, value}] → {(zone_id, 정시 datetime): 그 동 센서·물질 가운데 가장 큰 OU}."""
    out = {}
    for o in obs:
        n = ref["nodes"].get(str(o["node"]))
        ou = n and ou_of(o["item"], o["value"])
        if ou is None:
            continue
        t = datetime.fromisoformat(o["observed_at"]).astimezone(wind.KST).replace(minute=0, second=0, microsecond=0)
        k = (n["zone_id"], t)
        out[k] = max(out.get(k, 0.0), ou)
    return out


def level_errors(pred: list[int], truth: list[int]) -> dict:
    """단계 오차(예보 - 실제). 대부분 2단계라 전체 평균은 작게 나와서, 실제 3단계 이상인 시간만 따로 본다(event_mae, event_bias: -면 낮게 예보)."""
    err = [p - t for p, t in zip(pred, truth)]
    ev = [e for e, t in zip(err, truth) if t >= EVENT]
    n = len(err)
    return {"n": n, "mae": round(sum(map(abs, err)) / n, 3) if n else None, "exact": round(sum(e == 0 for e in err) / n, 3) if n else None,
            "within1": round(sum(abs(e) <= 1 for e in err) / n, 3) if n else None, "events": len(ev),
            "event_mae": round(sum(map(abs, ev)) / len(ev), 2) if ev else None, "event_bias": round(sum(ev) / len(ev), 2) if ev else None}


def auc(scores: list[float], labels: list[bool]) -> float | None:
    """순위로 계산한 AUC(같은 점수는 평균 순위). 한쪽 정답만 있으면 None."""
    pos = sum(labels)
    neg = len(labels) - pos
    if not pos or not neg:
        return None
    order = sorted(range(len(scores)), key=lambda i: scores[i])
    ranks, i = [0.0] * len(scores), 0
    while i < len(order):
        j = i
        while j + 1 < len(order) and scores[order[j + 1]] == scores[order[i]]:
            j += 1
        for k in range(i, j + 1):
            ranks[order[k]] = (i + j) / 2 + 1
        i = j + 1
    return round((sum(r for r, y in zip(ranks, labels) if y) - pos * (pos + 1) / 2) / (pos * neg), 3)


def table(pred: list[bool], obs: list[bool]) -> dict:
    h = sum(p and o for p, o in zip(pred, obs))
    m = sum(not p and o for p, o in zip(pred, obs))
    f = sum(p and not o for p, o in zip(pred, obs))
    n = len(obs)
    return {"hit_rate": round(h / (h + m), 3) if h + m else None,            # 냄새 의심 때 예보가 맞힌 비율
            "false_alarm": round(f / (h + f), 3) if h + f else None,         # 냄새 예보 가운데 헛경보 비율
            "accuracy": round((n - m - f) / n, 3) if n else None}


def lead_bucket(h: int) -> str:
    return "0~2시간" if h <= 2 else "3~5시간" if h <= 5 else "6~11시간" if h <= 11 else "12시간 이상"


def metrics(rows: list[dict]) -> dict:
    """rows: [{risk, observed, lead_hours, wind_dir, target_at(datetime), persist(bool|None)}] → 코드가 낸 채점표."""
    obs = [r["observed"] for r in rows]
    pred = [r["risk"] >= EVENT for r in rows]
    out = {"n": len(rows), "events": sum(obs), "event_rate": round(sum(obs) / len(rows), 3) if rows else None,
           "model": {**table(pred, obs), "auc": auc([r["risk"] for r in rows], obs)},
           "never": table([False] * len(rows), obs)}
    lv = [r for r in rows if r.get("observed_level") is not None]
    if lv:
        out["level_error"] = level_errors([r["risk"] for r in lv], [r["observed_level"] for r in lv])
    pr = [r for r in rows if r.get("persist") is not None]
    if pr:
        out["persistence"] = {**table([r["persist"] for r in pr], [r["observed"] for r in pr]), "n": len(pr)}
    groups = {}
    for r in rows:
        keys = [f"예보 시간:{lead_bucket(r['lead_hours'])}", f"낮밤:{'낮' if wind.period_of(r['target_at'].hour) == 'day' else '밤'}"]
        if r.get("wind_dir") is not None:
            keys.append(f"풍향:{DIR_KO[wind.DIRS[int(((r['wind_dir'] + 22.5) % 360) // 45)]]}")
        for k in keys:
            g = groups.setdefault(k, [0, 0, 0])
            g[0] += 1
            g[1] += r["risk"] >= EVENT
            g[2] += r["observed"]
    out["groups"] = {k: {"n": n, "pred_rate": round(p / n, 3), "obs_rate": round(o / n, 3), "bias": round((p - o) / n, 3)}
                     for k, (n, p, o) in sorted(groups.items())}
    return out


def grade_rule(m: dict) -> str:
    """코드 규칙 등급. AI 등급이 이것과 같은지로 AI 평가를 검증한다."""
    a = m["model"]["auc"]
    if m["n"] < MIN_N or m["events"] < MIN_EVENTS or a is None:
        return "판단 보류"
    base = m.get("persistence")
    beats = not base or (m["model"]["hit_rate"] or 0) >= (base["hit_rate"] or 0)
    return "좋음" if a >= 0.65 and beats else "보통" if a >= 0.55 else "나쁨"


def claim_ok(claim: dict, groups: dict) -> bool | None:
    """주장 {group, problem: over|under} 이 정답과 맞나. 조건 자료가 20칸보다 적으면 판정하지 않는다(None)."""
    g = groups.get(claim.get("group"))
    if not g or g["n"] < 20:
        return None
    return g["bias"] > BIAS if claim["problem"] == "over" else g["bias"] < -BIAS


def meta_check(content: dict | None, m: dict) -> dict:
    """검증의 검증: AI 등급·주장을 코드 정답과 맞춘다."""
    rule = grade_rule(m)
    if not content:
        return {"rule_grade": rule, "agent": "답 없음"}
    judged = [{**c, "correct": claim_ok(c, m["groups"])} for c in content.get("claims", [])]
    scored = [c["correct"] for c in judged if c["correct"] is not None]
    return {"rule_grade": rule, "grade_match": content["grade"] == rule, "claims": judged,
            "claim_accuracy": round(sum(scored) / len(scored), 3) if scored else None}


def evaluate(m: dict) -> dict | None:
    """AI 평가. 숫자는 채점표에 있는 것만 쓴다."""
    allowed = set()

    def walk(v):
        if isinstance(v, dict):
            [walk(x) for x in v.values()]
        elif isinstance(v, (int, float)) and not isinstance(v, bool):
            allowed.update({str(v), str(round(v * 100)), f"{v * 100:g}"})
    walk(m)
    allowed |= {"1", "2", "3", "4", "5", "0.5", "0.55", "0.65", "50", "55", "65", "10", str(MIN_N), str(MIN_EVENTS)}  # 등급 기준과 정답 규칙의 숫자
    task = ("악취 예보를 센서 정답과 맞춘 채점표를 보고 숨길 관리자가 읽을 평가를 쓴다. "
            "model 은 숨길 예보, never 는 '늘 냄새 없음' 기준, persistence 는 '그대로 예측' 기준이다. hit_rate 적중률, false_alarm 헛경보율, auc 구분력(0.5는 찍기). "
            "level_error 는 단계 오차(예보 - 실제): mae 평균 차이, exact 같은 비율, within1 한 단계 안 비율, event_mae·event_bias 는 실제 3단계 이상인 시간만(-면 낮게 예보). "
            "groups 는 조건별 pred_rate(냄새 예보 비율)와 obs_rate(실제 냄새 의심 비율), bias(차이, +면 과대 예측)다. "
            f"등급: n<{MIN_N} 또는 events<{MIN_EVENTS} 또는 auc 없음이면 '판단 보류', auc 0.65 이상이고 persistence 가 없거나 그보다 적중률이 같거나 높으면 '좋음', "
            "auc 0.55 이상이면 '보통', 그 밖은 '나쁨'. 센서는 간이 측정값이라 참고용 정답이다. "
            "claims 에는 groups 의 이름을 그대로 쓰고, 과대 예측이면 over, 과소 예측이면 under 로 많아야 3개 쓴다. "
            '답: {"grade":"좋음|보통|나쁨|판단 보류","summary":"요약 두세 문장","claims":[{"group":"groups 이름","problem":"over|under"}],"advice":"고칠 점 한 문장"}')

    def check(a):
        return (a["grade"] in GRADES and text_ok(a["summary"], allowed) and text_ok(a["advice"], allowed)
                and isinstance(a["claims"], list) and len(a["claims"]) <= 3
                and all(c["group"] in m["groups"] and c["problem"] in ("over", "under") for c in a["claims"]))
    a = ask_json(task, m, check)
    return a and {k: a[k] for k in ("grade", "summary", "claims", "advice")}


def run(rows: list[dict], kind: str, start: datetime, end: datetime, ask: bool = True) -> dict:
    """채점 → AI 평가(ask 일 때만) → 검증의 검증. 저장할 한 줄을 돌려준다."""
    m = metrics(rows)
    content = evaluate(m) if rows and ask else None
    return {"kind": kind, "period_start": start.isoformat(), "period_end": end.isoformat(),
            "metrics": m, "content": content, "meta": meta_check(content, m)}


# ---------- 운영 중 검증 ----------

def fetch_obs(db, day, ref: dict) -> int:
    """하루치 센서 값을 서구청 대기정보시스템에서 받아 sensor_obs 에 넣는다. 센서마다 한 번씩만 부른다."""
    import time

    from scripts.fetch_odor_sensor import BASE, rows_of, session
    s, token = session()
    ids = [n["id"] for n in s.post(f"{BASE}/nodes", data={"_csrf": token}, timeout=20).json()
           if n["id"].split(",")[-1] in ref["nodes"]]
    rows = []
    for node in ids:
        r = s.post(f"{BASE}/chartData", timeout=30, data={"node": node, "_csrf": token, "year": day.year, "month": day.month, "day": day.day})
        r.raise_for_status()
        rows += [{"node": n, "observed_at": datetime.strptime(tm, "%Y%m%d%H%M").replace(tzinfo=wind.KST).isoformat(), "item": it, "value": v}
                 for tm, n, it, _, v in rows_of(r.json(), node) if it in ("NH₃", "H₂S", "TVOC") and v is not None and v >= 0]
        time.sleep(0.3)  # 서구청 서버에 부담을 주지 않게
    if rows:
        db.table("sensor_obs").upsert(rows).execute()
    return len(rows)


def score_live(db, now: datetime, ref: dict, since: datetime | None = None) -> list[dict]:
    """시각이 1시간 넘게 지난 최신 예보 칸(since 부터, 없으면 지난 48시간)을 센서 정답과 맞춰 forecast_checks 에 넣는다."""
    zones = {n["zone_id"] for n in ref["nodes"].values()}
    since = since or now - timedelta(hours=48)
    # 예보는 발표마다 줄이 쌓여 48시간에도 1000줄을 넘는다. 모두 나눠 받는다(전에는 1000줄에서 잘려 새 칸을 채점하지 못했다)
    fc = pages(db.table("forecasts").select("zone_id,target_at,issued_at,risk,wind_dir").in_("zone_id", sorted(zones))
               .gte("target_at", since.isoformat()).lte("target_at", (now - timedelta(hours=1)).isoformat()).order("target_at").order("zone_id").order("issued_at"))
    done = {(c["zone_id"], c["target_at"], c["issued_at"]) for c in
            pages(db.table("forecast_checks").select("zone_id,target_at,issued_at").eq("kind", "live").gte("target_at", since.isoformat())
                  .order("target_at").order("zone_id").order("issued_at"))}
    obs = zone_observed(pages(db.table("sensor_obs").select("node,observed_at,item,value").gte("observed_at", (since - timedelta(hours=24)).isoformat())
                              .order("observed_at").order("node").order("item")), ref)
    new = []
    for f in fc:
        t = datetime.fromisoformat(f["target_at"]).astimezone(wind.KST)
        if (f["zone_id"], f["target_at"], f["issued_at"]) in done or (f["zone_id"], t) not in obs:
            continue
        issued = datetime.fromisoformat(f["issued_at"]).astimezone(wind.KST)
        if issued > t:  # 예보 시각이 지난 뒤 다시 계산해 채운 줄(scripts/backfill_forecasts.py)은 미리 낸 예보가 아니라 채점하지 않는다
            continue
        level, then = level_of_ou(obs[(f["zone_id"], t)]), obs.get((f["zone_id"], issued.replace(minute=0, second=0, microsecond=0)))
        new.append({"zone_id": f["zone_id"], "target_at": f["target_at"], "issued_at": f["issued_at"], "kind": "live",
                    "lead_hours": max(0, round((t - issued).total_seconds() / 3600)), "risk": f["risk"],
                    "observed": level >= EVENT, "observed_level": level, "wind_dir": f["wind_dir"],
                    "persist": None if then is None else level_of_ou(then) >= EVENT})
    if new:
        db.table("forecast_checks").upsert(new).execute()
    return new


def evaluated_today(db, now: datetime) -> bool:
    """오늘(한국 시간) AI 평가 글을 이미 받았나. 채점은 매시간 하지만 AI 평가는 무료 호출 수를 아껴 하루 한 번만 받는다(실패하면 다음 시간에 다시)."""
    day = now.astimezone(wind.KST).replace(hour=0, minute=0, second=0, microsecond=0)
    return bool(db.table("verification_runs").select("id").eq("kind", "live").not_.is_("content", "null")
                .gte("created_at", day.isoformat()).limit(1).execute().data)


@router.get("/cron/verify")
def cron_verify(authorization: str | None = Header(None)):
    """1시간마다(GitHub Actions). 예보 새로 만들기 → 센서 받기 → 지난 예보 칸 채점 → 지난 7일로 검증 에이전트 실행 → 주민 알림."""
    secret = os.getenv("CRON_SECRET")
    if not secret or authorization != f"Bearer {secret}":
        raise HTTPException(401, "예약 실행만 부를 수 있어요.")
    from backend.forecast import forecast as ensure_forecast
    ensure_forecast()
    db, now, ref = get_db(), datetime.now(wind.KST), load_ref()
    got = 0
    for day in sorted({(now - timedelta(hours=h)).date() for h in (1, 3)}):  # 자정 직후에는 어제 끝 시간도 받는다
        try:
            got += fetch_obs(db, day, ref)
        except Exception:
            pass  # 센서 서버가 안 되면 이미 받은 값으로만 채점한다
    new = score_live(db, now, ref)
    start = now - timedelta(days=7)
    checks = pages(db.table("forecast_checks").select("*").eq("kind", "live").gte("target_at", start.isoformat())
                   .order("target_at").order("zone_id").order("issued_at"))  # 7일이면 1000줄을 넘는다
    rows = [{**c, "target_at": datetime.fromisoformat(c["target_at"]).astimezone(wind.KST)} for c in checks]
    result = run(rows, "live", start, now, ask=not evaluated_today(db, now))
    db.table("verification_runs").insert(result).execute()
    try:  # 새 예보로 주민 알림을 보낸다(backend/alerts.py). 알림이 실패해도 검증 결과는 남긴다
        from backend.alerts import send_due
        sent = send_due(now)
    except Exception as e:
        sent = {"error": type(e).__name__}
    return {"sensor_rows": got, "new_checks": len(new), "grade": result["meta"]["rule_grade"], "alerts": sent}


@router.get("/verification")
def latest_verification():
    """가장 최근 검증 결과(운영 중, 지난 날짜 다시 예측). 동 단위 숫자와 평가 글만 담는다."""
    db = get_db()
    out = {}
    for kind in ("live", "backtest"):
        rows = (db.table("verification_runs").select("kind,period_start,period_end,metrics,content,meta,created_at")
                .eq("kind", kind).order("created_at", desc=True).limit(1).execute().data)
        out[kind] = rows[0] if rows else None
    return out
