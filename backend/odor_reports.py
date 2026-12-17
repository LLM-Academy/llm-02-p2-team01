"""주민 악취 제보 API, 예보 반영 계산, 숨길 관리자(admin)의 제보 처리. 구청 담당자는 제보를 보지 않는다.

흐름: 주민 제보 → 제보 확인 에이전트(report_check.py)가 거짓 제보를 거른다 → 코드 규칙으로 자동 반영 → 남은 것은 관리자가 처리.
- 제보 위치는 동과 약 100m로 줄인 좌표만 저장한다. 주소와 정확한 좌표는 저장하지 않는다. 지도에는 반영된 제보의 자리만 준다. 메모 등 내용(report_details)은 관리자만 본다.
- 에이전트: ok → pending(사람 수에 넣음), suspect → filtered(걸러 냄), unsure 또는 답 없음 → held(보류).
  같은 계정이 30분 안에 다시 제보하면(냄새·동이 달라 따로 저장된 제보) 에이전트가 ok 여도 held 로 두고 관리자가 본다.
- 자동 반영(코드 규칙): 같은 동에서 30분 안에 에이전트가 믿을 만하다고 본(ok) 서로 다른 계정이 3명(NEED) 모이면
  그 동 예보를 올리고 그 제보들을 applied 로 바꾼다. 예보가 없어 못 올리면 held 로 둔다. 반영은 처리한 때부터 2시간(AHEAD) 이어진다.
- 보류(held), 걸러 낸 제보(filtered), 세기 1 제보(pending)는 관리자가 반영·반영 안 함·되살리기로 처리한다.
- 주민은 예보에 반영되기 전(OPEN)인 자기 제보를 취소할 수 있다(canceled). 지우지 않고 사람 수에서만 빠진다.
- 반영 규칙은 가정이다: 세기는 지도 예보와 같은 1~5단계다. 1(거의 없음)도 센다(예보는 짙은데 실제로 냄새가 안 나는 제보).
  사람마다 가장 센 세기의 중앙값 단계로 지금 시간대부터 2시간 뒤까지 맞춘다. 예보보다 낮으면 내린다(작업자 결정 2026-12-14).
"""
from datetime import datetime, timedelta
from statistics import median_low
from typing import Literal

from fastapi import APIRouter, Header, HTTPException, Path, Query
from pydantic import BaseModel, Field, model_validator

from backend import report_check
from backend.admins import current_admin_id
from backend.db import get_db
from backend.residents import current_user_id
from scripts import live_server as wind

router = APIRouter(prefix="/api")
WINDOW, AHEAD, NEED = timedelta(minutes=30), timedelta(hours=2), 3  # NEED: 같은 동 30분 안 믿을 만한 제보를 낸 서로 다른 계정 수
OPEN = ("pending", "held", "filtered")  # 관리자가 처리하거나 주민이 취소할 수 있는 상태
COUNTED = ("pending", "applied")        # 사람 수에 넣는 상태
NO_FORECAST = "그 시간 예보가 없어 자동으로 반영하지 못했어요."
HOLD = False  # 시연 동안 끔(2026-12-17). 시연이 끝나면 True 로 되돌린다: 끄면 모든 제보를 신뢰 가능(ok)으로 사람 수에 넣는다. AI가 통과시킨 것이 아니면 이유 글에 그렇게 적는다
AGAIN = "같은 계정이 30분 안에 다시 제보해 숨길이 확인하고 있어요."


class Report(BaseModel):
    zone_id: str = Field(min_length=1, max_length=20)
    smell: Literal["ironing", "burnt", "sewage", "food", "chemical", "other"]
    strength: int = Field(ge=1, le=5)  # 지도 예보와 같은 1~5단계
    minutes_ago: int = Field(0, ge=0, le=24 * 60)  # 냄새가 난 때(지금부터 몇 분 전)
    score: int | None = Field(None, ge=1, le=10)
    place: Literal["out", "in"] | None = None
    other_smell: str | None = Field(None, max_length=30)
    memo: str | None = Field(None, max_length=200)
    lat: float | None = Field(None, ge=35.7, le=36.1)  # 냄새가 난 자리. 약 100m로 줄여 저장한다
    lon: float | None = Field(None, ge=128.3, le=128.8)


class Handle(BaseModel):
    ids: list[int] = Field(min_length=1, max_length=100)
    action: Literal["apply", "dismiss", "restore", "withdraw"]  # restore: 걸러 냈거나 보류한 제보를 사람 수에 다시 넣는다 · withdraw: 제보 반영 철회
    level: int | None = Field(None, ge=1, le=5)  # 반영할 단계. 비우면 제보 세기로 정한다
    note: str | None = Field(None, max_length=300)
    reason: Literal["below_need", "data_mismatch", "duplicate", "unrelated", "other"] | None = None  # 반영 안 함의 이유 종류(report_check.REASONS)

    @model_validator(mode="after")
    def need_reason(self):
        if self.action in ("dismiss", "withdraw") and not self.reason:
            raise ValueError("제보를 거절하거나 반영을 철회하는 이유의 종류를 골라 주세요.")
        return self


def people_by_zone(reports: list[dict]) -> dict[str, dict]:
    """제보로 동마다 서로 다른 계정 수와 맞출 단계를 낸다. 세기는 예보와 같은 1~5단계라 맞출 단계 = 세기 (가정)."""
    zones: dict[str, dict] = {}
    for r in reports:
        z = zones.setdefault(r["zone_id"], {})
        z[r["user_id"]] = max(z.get(r["user_id"], 0), r["strength"])
    return {zid: {"people": len(p), "target": median_low(list(p.values()))} for zid, p in zones.items()}


def adjusted(rows: list[dict], target: int) -> list[dict]:
    """반영 구간의 예보 칸 가운데 제보 단계와 다른 칸만 그 단계로 바꾼 값으로 돌려준다. 올리기도 내리기도 한다."""
    return [{**r, "risk": target} for r in rows if target != r["risk"]]


def recent(db, now: datetime, zone_id: str | None = None) -> dict[str, dict]:
    """냄새가 난 시각이 30분 안이고 사람 수에 넣는 상태(pending, applied)인 제보로 동별 사람 수를 센다."""
    q = (db.table("reports").select("user_id,zone_id,strength").gt("occurred_at", (now - WINDOW).isoformat())
         .in_("status", list(COUNTED)))
    return people_by_zone((q.eq("zone_id", zone_id) if zone_id else q).execute().data)


def window_rows(db, zone_id: str, now: datetime) -> list[dict]:
    """지금 시간대(정시 예보 칸)부터 2시간 뒤까지의 최신 예보."""
    return (db.table("latest_forecasts").select("zone_id,target_at,issued_at,risk,base_risk,wind_dir,wind_speed").eq("zone_id", zone_id)
            .gt("target_at", (now - timedelta(hours=1)).isoformat()).lte("target_at", (now + AHEAD).isoformat())
            .order("target_at").execute().data)


def apply(db, zone_id: str, target: int, now: datetime, rows: list[dict] | None = None) -> bool:
    """예보를 제보 단계로 맞춘다(올리거나 내린다). 예보 칸이 하나도 없으면 False."""
    rows = rows if rows is not None else window_rows(db, zone_id, now)
    for r in adjusted(rows, target):
        (db.table("forecasts").update({"risk": r["risk"], "adjusted_at": now.isoformat()})
         .eq("zone_id", zone_id).eq("target_at", r["target_at"]).eq("issued_at", r["issued_at"]).execute())
    return bool(rows)


def unraise(db, zone_id: str, now: datetime) -> None:
    """제보로 바꾼 그 동 예보 칸(지금부터 2시간)을 제보 전 단계(base_risk)로 되돌린다. 남은 반영 제보는 reapply 가 다시 얹는다."""
    for r in window_rows(db, zone_id, now):
        if r["risk"] != r["base_risk"]:
            (db.table("forecasts").update({"risk": r["base_risk"], "adjusted_at": None})
             .eq("zone_id", zone_id).eq("target_at", r["target_at"]).eq("issued_at", r["issued_at"]).execute())


def spots(db, now: datetime) -> dict[str, list]:
    """지금 예보에 반영 중인 제보의 자리(동별, 약 100m 단위). 누가, 몇 명이 제보했는지는 주지 않는다."""
    out: dict[str, set] = {}
    for r in (db.table("reports").select("zone_id,spot_lat,spot_lon").eq("status", "applied")
              .gt("handled_at", (now - AHEAD).isoformat()).execute().data):
        if r["spot_lat"] is not None:
            out.setdefault(r["zone_id"], set()).add((float(r["spot_lat"]), float(r["spot_lon"])))
    return {z: sorted(p) for z, p in out.items()}


def reapply(db, now: datetime) -> None:
    """예보를 새로 만든 뒤, 처리한 지 2시간(AHEAD) 안의 반영된 제보를 새 예보에도 반영한다.
    지도에 주는 제보 자리(spots)와 같은 기간이라 동 단계·'제보 반영' 표시·지도 색이 함께 오르고 내린다."""
    rows = (db.table("reports").select("user_id,zone_id,strength").eq("status", "applied")
            .gt("handled_at", (now - AHEAD).isoformat()).execute().data)
    for zid, z in people_by_zone(rows).items():
        apply(db, zid, z["target"], now)


def auto_handle(db, zone_id: str, now: datetime, rows: list[dict]) -> dict:
    """자동 처리: 기준을 채우면 반영하고 그 동의 30분 안 제보를 applied, 못 올리면 held 로 바꾼다."""
    z = recent(db, now, zone_id).get(zone_id, {"people": 0, "target": 0})
    if z["people"] < NEED:
        return {**z, "status": "pending"}
    try:
        ok = apply(db, zone_id, z["target"], now, rows)
        status, note = ("applied", None) if ok else ("held", NO_FORECAST)
    except Exception:
        status, note = "held", "예보를 고치다 오류가 나 자동으로 반영하지 못했어요."
    (db.table("reports").update({"status": status, "handled_by": "auto" if status == "applied" else None,
                                 "handled_at": now.isoformat(), "handle_note": note})
     .eq("zone_id", zone_id).eq("status", "pending").gt("occurred_at", (now - WINDOW).isoformat()).execute())
    return {**z, "status": status}


def again(mine: list[dict], report_id: int, now: datetime) -> bool:
    """같은 계정이 30분 안에 다른 제보를 이미 냈는가. 잘못 골라 한 번 취소하고 다시 낸 것은 괜찮지만, 취소를 되풀이하면 다시 낸 것으로 본다."""
    others = [r for r in mine if r["id"] != report_id and datetime.fromisoformat(r["created_at"]) > now - WINDOW]
    return len(others) > 1 or any(r.get("status") != "canceled" for r in others)


@router.post("/reports")
def submit(body: Report, authorization: str | None = Header(None)):
    """악취 제보. 로그인해야 쓴다. 에이전트가 확인하고, 기준을 채우면 그 동 예보를 바로 올린다."""
    uid = current_user_id(authorization)
    db = get_db()
    if not db.table("zones").select("id").eq("id", body.zone_id).eq("active", True).eq("service", True).execute().data:  # 옛 법정동·이웃 동(예보 보기만)은 받지 않는다
        raise HTTPException(400, "서비스 지역(서구, 북구 하단)의 동이 아니에요.")
    now = datetime.now(wind.KST)
    rows = window_rows(db, body.zone_id, now)
    before = rows[0]["risk"] if rows else None
    saved = db.rpc("submit_report", {"p_user_id": uid, "p_zone_id": body.zone_id, "p_smell": body.smell,
                                     "p_strength": body.strength, "p_forecast_risk": before,
                                     "p_occurred_at": (now - timedelta(minutes=body.minutes_ago)).isoformat()}).execute().data
    saved = saved[0] if isinstance(saved, list) else saved
    detail = {"score": body.score, "place": body.place, "other_smell": (body.other_smell or "").strip() or None,
              "memo": (body.memo or "").strip() or None}
    db.table("report_details").upsert({"report_id": saved["id"], **detail}).execute()
    if body.lat is not None and body.lon is not None:
        db.table("reports").update({"spot_lat": round(body.lat, 3), "spot_lon": round(body.lon, 3)}).eq("id", saved["id"]).execute()
    if saved["created_at"] == saved["updated_at"] or (not HOLD and saved.get("status") in ("held", "filtered")):  # 새 제보만 확인한다(같은 냄새를 다시 누르면 세기만 바뀐다)
        mine = (db.table("reports").select("id,zone_id,created_at,status").eq("user_id", uid)
                .gt("created_at", (now - timedelta(hours=24)).isoformat()).execute().data)
        at = now - timedelta(minutes=body.minutes_ago)  # 신고한 냄새가 난 시각의 자료로 본다
        row = rows[0] if rows else None
        sensor = report_check.sensor_at(body.zone_id, at, report_check.load_ref())
        sources = report_check.wind_sources(body.zone_id, row and row.get("wind_dir"), row and row.get("wind_speed"), at)
        f = report_check.facts(body, row, [m for m in mine if m["status"] != "canceled"], now, sensor, sources)  # 취소한 제보는 여러 동 제보로 세지 않는다
        # 30분 안에 다시 낸 제보는 어차피 보류라 AI를 부르지 않는다(한 계정이 하루 100번 한도를 다 쓰지 못하게)
        c = ({"status": "held", "verdict": None, "reason": AGAIN, "reason_code": None} if HOLD and again(mine, saved["id"], now)
             else report_check.check(f, fallback=not HOLD))
        if not HOLD and c["verdict"] != "ok":
            c = {"status": "pending", "verdict": "ok", "reason_code": None,
                 "reason": "시연 설정으로 통과했어요. " + (f"AI 의견: {c['reason']}" if c["verdict"] else "AI는 답하지 못했어요.")}
        evidence = {k: f[k] for k in ("sensor", "wind", "upwind_sources_percent", "forecast_level_now", "data_support")}  # 관리자 화면 처리 단계용
        (db.table("reports").update({"status": c["status"], "ai_verdict": c["verdict"], "ai_reason": c["reason"], "reason_code": c["reason_code"],
                                     "ai_facts": evidence, **({"handle_note": AGAIN} if c["reason"] == AGAIN else {})})
         .eq("id", saved["id"]).neq("status", "canceled").execute())  # 확인하는 사이 취소했으면 그대로 둔다
    z = auto_handle(db, body.zone_id, now, rows)
    reflected = z["status"] == "applied"
    return {"report": {k: saved[k] for k in ("smell", "strength", "forecast_risk", "occurred_at", "created_at", "updated_at")},
            "zone_id": body.zone_id, "people": z["people"], "need": NEED, "status": z["status"], "reflected": reflected,
            "before": before, "after": z["target"] if reflected and before else before}


@router.get("/reports/count")
def count(zone: str = Query(min_length=1, max_length=20)):
    """동의 최근 30분 제보 사람 수. 로그인 없이 볼 수 있고, 사람 수만 담는다."""
    people = recent(get_db(), datetime.now(wind.KST), zone).get(zone, {"people": 0})["people"]
    return {"zone_id": zone, "people": people, "need": NEED, "reflected": people >= NEED}


@router.get("/me/reports")
def my_reports(authorization: str | None = Header(None)):
    """내 냄새 기록: 최근 50건. 처리 결과(상태, 숨길이 남긴 말, 반영하지 않은 이유의 종류)는 주고, 에이전트 판단 이유는 주지 않는다."""
    uid = current_user_id(authorization)
    rows = (get_db().table("reports")
            .select("id,zone_id,smell,strength,forecast_risk,occurred_at,created_at,status,handled_by,handled_at,handle_note,reason_code,"
                    "wind:ai_facts->>wind,report_details(score,place,other_smell,memo)")
            .eq("user_id", uid).order("created_at", desc=True).limit(50).execute().data)
    # 걸러 낸 제보는 주민에게 "확인 중"으로 보이므로 이유도 주지 않는다. 관리자가 반영하지 않은 제보만 준다
    return {"reports": [{**r, "reason_code": r["reason_code"] if r["status"] == "dismissed" else None} for r in rows]}


@router.post("/me/reports/{report_id}/cancel")
def cancel_report(report_id: int = Path(ge=1, le=2**63 - 1), authorization: str | None = Header(None)):
    """내 제보 취소. 아직 예보에 반영되기 전인 제보만 된다. 반영 전이라 예보는 다시 계산하지 않는다."""
    uid = current_user_id(authorization)
    db = get_db()
    done = (db.table("reports").update({"status": "canceled", "handled_at": datetime.now(wind.KST).isoformat()})
            .eq("id", report_id).eq("user_id", uid).in_("status", list(OPEN)).execute().data)
    if not done:
        if db.table("reports").select("id").eq("id", report_id).eq("user_id", uid).execute().data:
            raise HTTPException(409, "이미 처리된 제보라 취소할 수 없어요.")
        raise HTTPException(404, "제보를 찾지 못했어요.")
    return {"id": report_id, "status": "canceled"}


@router.get("/admin/reports")
def admin_list(status: Literal["open", "pending", "held", "filtered", "applied", "dismissed", "all"] = "open",
               days: int = Query(7, ge=1, le=90), authorization: str | None = Header(None)):
    """숨길 관리자: 제보 목록과 내용, 에이전트 판단. open 은 처리할 제보(pending, held, filtered)다. 제보한 사람의 계정은 주지 않는다."""
    current_admin_id(authorization)
    q = (get_db().table("reports")
         .select("id,zone_id,smell,strength,forecast_risk,occurred_at,created_at,status,ai_verdict,ai_reason,ai_facts,handled_by,handled_at,"
                 "handle_note,reason_code,zones(name,gu),report_details(score,place,other_smell,memo)")
         .gte("created_at", (datetime.now(wind.KST) - timedelta(days=days)).isoformat()))
    q = q.in_("status", list(OPEN)) if status == "open" else q if status == "all" else q.eq("status", status)
    return {"reports": q.order("created_at", desc=True).limit(500).execute().data, "need": NEED}


@router.post("/admin/reports/handle")
def admin_handle(body: Handle, authorization: str | None = Header(None)):
    """숨길 관리자: 기다리는·보류된·걸러 낸 제보를 제보 반영, 제보 거절, 되살리기(사람 수에 다시 넣고 자동 처리)로 처리한다.
    거절한 제보는 다시 반영하거나 되살릴 수 있다. 반영된 제보는 '제보 반영 철회'(withdraw)로 거절 상태로 바꾸고 그 동 예보를 되돌린다.
    note 는 주민의 내 제보 내역에 보인다."""
    aid = current_admin_id(authorization)
    db, now = get_db(), datetime.now(wind.KST)
    reps = db.table("reports").select("id,zone_id,strength,status").in_("id", body.ids).execute().data
    allowed = {"dismiss": OPEN, "withdraw": ("applied",)}.get(body.action, (*OPEN, "dismissed"))  # 거절한 제보도 다시 반영하거나 되살릴 수 있다
    if len(reps) != len(set(body.ids)) or any(r["status"] not in allowed for r in reps):
        raise HTTPException(409, "이미 처리됐거나 없는 제보가 있어요. 목록을 새로 불러와 주세요.")
    zones = sorted({r["zone_id"] for r in reps})
    if body.action == "apply":
        targets = {z: body.level or max(r["strength"] for r in reps if r["zone_id"] == z) for z in zones}
        rows = {z: window_rows(db, z, now) for z in zones}
        if not all(rows.values()):  # 한 동이라도 예보가 없으면 아무것도 바꾸지 않는다
            raise HTTPException(409, "지금 예보가 없는 동이 있어 반영할 수 없어요. 예보가 나온 뒤 다시 눌러 주세요.")
        for z in zones:
            apply(db, z, targets[z], now, rows[z])
    status = {"apply": "applied", "dismiss": "dismissed", "restore": "pending", "withdraw": "dismissed"}[body.action]
    (db.table("reports").update({"status": status, "handled_by": None if status == "pending" else "admin", "admin_id": aid,
                                 "handled_at": now.isoformat(), "handle_note": (body.note or "").strip() or None,
                                 "reason_code": body.reason if body.action in ("dismiss", "withdraw") else None})  # 반영·되살리기면 걸러 낸 이유를 지운다
     .in_("id", body.ids).execute())
    if body.action == "withdraw":  # 그 동 예보를 제보 전으로 되돌린 뒤, 아직 반영 중인 다른 제보는 다시 얹는다
        for z in zones:
            unraise(db, z, now)
        reapply(db, now)
    if body.action == "restore":
        for z in zones:
            auto_handle(db, z, now, window_rows(db, z, now))
    return {"handled": len(reps), "status": status}


BLOCK = 3  # 관측 이력: 하루를 3시간 칸으로 묶는다
# 새 행정동 → 통째로 들어간 옛 법정동(2026-12-13 전 제보의 동 번호). 근거: research/1212/1212_admin_dong_handover_note.md
# 여러 행정동으로 나뉜 내당·비산·평리·침산동은 제보가 어느 새 동 것인지 알 수 없어 넣지 않는다
OLD_ZONES = {
    "27170675": ("27170104", "27170105", "27170106"),                          # 상중이동 ← 상리·중리·이현동
    "27170695": ("27170107", "27170108", "27170109"),                          # 원대동 ← 원대동1~3가
    "27230510": ("27230103", "27230104", "27230105"),                          # 고성동 ← 고성동1~3가
    "27230790": ("27230107", "27230108", "27230109"),                          # 노원동 ← 노원동1~3가
    "27230715": ("27230117", "27230127", "27230128", "27230129", "27230130"),  # 관문동 ← 노곡·매천·팔달·금호·사수동
}


def smell_names(reports: list[dict]) -> list[str]:
    """제보에 나온 냄새 종류 이름. 그 냄새를 제보한 서로 다른 사람이 많은 순."""
    who = {}
    for r in reports:
        who.setdefault(r["smell"], set()).add(r["user_id"])
    return [report_check.SMELL_KO[s] for s in sorted(who, key=lambda s: -len(who[s])) if s in report_check.SMELL_KO]


def history_days(forecasts: list[dict], reports: list[dict], start: datetime, days: int) -> list[dict]:
    """날짜마다(한국 시간) 3시간 칸의 가장 높은 예측 단계와 제보한 서로 다른 사람 수, 냄새 종류 이름(kinds). 예보가 없는 칸은 lv=None.
    hours: 0시부터 23시까지 1시간마다의 예측 단계(없으면 None). 화면이 하루를 한 줄로 그린다.
    recalc: 그날 단계에 예보 시각이 지난 뒤 다시 계산한 줄(발표 시각 > 예보 시각, scripts/backfill_forecasts.py)이 섞였는지. 화면이 "다시 계산"으로 적는다.
    kind(가장 많은 냄새 하나)는 화면(prototype/history.js)이 kinds 로 바뀌면 뺀다."""
    kst = lambda t: datetime.fromisoformat(t).astimezone(wind.KST)
    out = []
    for i in range(days):
        day = (start + timedelta(days=i)).date()
        blocks = [{"h": h, "lv": None, "reports": []} for h in range(0, 24, BLOCK)]
        hours = [None] * 24
        recalc = False
        for f in forecasts:
            t = kst(f["target_at"])
            if t.date() == day:
                b = blocks[t.hour // BLOCK]
                b["lv"] = max(b["lv"] or 0, f["risk"])
                hours[t.hour] = max(hours[t.hour] or 0, f["risk"])
                recalc = recalc or bool(f.get("issued_at")) and kst(f["issued_at"]) > t
        smells = {}
        for r in reports:
            t = kst(r["occurred_at"])
            if t.date() == day:
                blocks[t.hour // BLOCK]["reports"].append(r)
                smells[r["smell"]] = smells.get(r["smell"], 0) + 1
        lvs = [b["lv"] for b in blocks if b["lv"]]
        all_day = [r for b in blocks for r in b["reports"]]
        out.append({"date": day.isoformat(), "top": max(lvs) if lvs else None, "total": len({r["user_id"] for r in all_day}), "recalc": recalc,
                    "kind": report_check.SMELL_KO.get(max(smells, key=smells.get)) if smells else None,
                    "kinds": smell_names(all_day), "hours": hours,
                    "blocks": [{"h": b["h"], "lv": b["lv"], "people": len({r["user_id"] for r in b["reports"]}), "kinds": smell_names(b["reports"])} for b in blocks]})
    return out


@router.get("/history")
def history(zone: str = Query(..., min_length=8, max_length=8), days: int = Query(14, ge=1, le=28)):
    """관측 이력(주민 화면): 지난 날짜마다 그 동의 예측 단계(그 시각에 가장 가까운 예보)와 제보한 사람 수. 동 단위만 주고 개인 정보는 없다.
    거짓 의심으로 걸러 낸 제보와 주민이 취소한 제보는 세지 않는다. 오늘은 넣지 않고 어제부터 거꾸로 센다.
    단계는 모두 지금 법 기준이다(예전 예보는 scripts/recalc_forecasts.py 가 다시 계산해 저장했다). 제보는 옛 동이 통째로 들어간 새 동에만 이어 준다."""
    db = get_db()
    today = datetime.now(wind.KST).replace(hour=0, minute=0, second=0, microsecond=0)
    start = today - timedelta(days=days)
    fc = (db.table("latest_forecasts").select("target_at,issued_at,risk").eq("zone_id", zone)
          .gte("target_at", start.isoformat()).lt("target_at", today.isoformat()).limit(2000).execute().data)
    reps = (db.table("reports").select("user_id,occurred_at,smell").in_("zone_id", [zone, *OLD_ZONES.get(zone, ())])
            .gte("occurred_at", start.isoformat()).lt("occurred_at", today.isoformat())
            .not_.in_("status", ["filtered", "canceled"]).limit(5000).execute().data)
    return {"zone_id": zone, "days": list(reversed(history_days(fc, reps, start, days)))}
