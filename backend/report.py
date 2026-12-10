"""③ 리포트 에이전트: 코드가 집계하고 LLM이 글을 쓴다. 구청 담당자에게만 보낸다.

- 주간 리포트: 매주 월요일 9시(Vercel 예약 실행, /api/cron/weekly-report). 지난 7일과 그 전 7일 비교.
- 현황 리포트: 구청 화면의 "리포트 작성" 버튼(POST /api/officer/reports). 지금과 앞으로 24시간, 최근 7일 예측.
- 숫자는 모두 코드가 낸다(stats). LLM이 실패하면 글(content) 없이 집계표만 저장한다.
- LLM에는 사업장 이름을 주지 않는다. 주민 제보는 넣지 않는다(제보는 숨길 관리자가 처리한다).
"""
import os
from datetime import datetime, timedelta

from fastapi import APIRouter, Header, HTTPException

from backend.db import get_db
from backend.forecast import forecast as ensure_forecast
from backend.llm import ask_json, text_ok
from backend.officers import current_officer_id
from scripts.live_server import KST

router = APIRouter(prefix="/api")


def hour_of(ts: str) -> datetime:
    return datetime.fromisoformat(ts).astimezone(KST).replace(minute=0, second=0, microsecond=0)


def week_stats(db, zones: dict, start: datetime, end: datetime) -> dict:
    """기간 안의 동별 위험 4~5단계(예측) 시간 수. 주민 제보는 구청에 보내지 않는다(관리자가 처리)."""
    fc = (db.table("latest_forecasts").select("zone_id,target_at,risk").gte("target_at", start.isoformat())
          .lt("target_at", end.isoformat()).execute().data)
    per_zone = {}
    for zid, name in zones.items():
        hours = sum(1 for f in fc if f["zone_id"] == zid and f["risk"] >= 4)
        if hours:
            per_zone[name] = {"high_hours": hours}
    return {"zones": per_zone}


def next_day(db, zones: dict, now: datetime) -> dict:
    fc = (db.table("latest_forecasts").select("zone_id,target_at,risk").gte("target_at", now.isoformat())
          .lt("target_at", (now + timedelta(hours=24)).isoformat()).execute().data)
    out = {}
    for zid, name in zones.items():
        rs = [f["risk"] for f in fc if f["zone_id"] == zid]
        if rs and max(rs) >= 3:
            out[name] = {"max_risk": max(rs), "high_hours": sum(1 for r in rs if r >= 4)}
    return out


def write(kind: str, stats: dict) -> dict | None:
    allowed = set()

    def walk(v):
        if isinstance(v, dict):
            [walk(x) for x in v.values()]
        elif isinstance(v, (int, float)) and not isinstance(v, bool):
            allowed.add(str(v))
    walk(stats)
    allowed |= {"7", "24", "1", "2", "3", "4", "5"}
    task = ("구청 담당자가 읽을 서구 악취 " + ("주간 리포트(지난 7일과 그 전 7일 비교)" if kind == "weekly" else "현황 리포트(지금과 앞으로 24시간, 최근 7일 예측)") +
            "를 쓴다. 입력 집계표의 숫자만 쓴다. 위험 단계와 시간 수는 모두 예측이라 측정한 것처럼 '발생했다'고 쓰지 않고 '예측됐다'고 쓴다. 비교할 자료가 없으면 비교하지 않는다. "
            '답: {"title":"제목","summary":"한 문단 요약","changes":["달라진 점 또는 눈여겨볼 점"],"now":"현재와 앞으로의 상황"}')

    def check(a):
        return all(text_ok(a[k], allowed) for k in ("title", "summary", "now")) and \
            isinstance(a["changes"], list) and all(text_ok(c, allowed) for c in a["changes"])
    a = ask_json(task, stats, check)
    if not a:
        return None
    content = {k: a[k] for k in ("title", "summary", "changes", "now")}
    content["limits"] = None
    return content


def make_report(kind: str, now: datetime) -> dict:
    db = get_db()
    zones = {z["id"]: z["name"] for z in db.table("zones").select("id,name").execute().data}
    if kind == "weekly":
        start = now - timedelta(days=7)
        stats = {"this_week": week_stats(db, zones, start, now), "last_week": week_stats(db, zones, start - timedelta(days=7), start)}
    else:
        start = now - timedelta(days=7)
        ensure_forecast()  # 예보가 1시간보다 오래됐으면 새로 만든다
        stats = {"last_7_days": week_stats(db, zones, start, now), "next_24_hours": next_day(db, zones, now)}
    row = {"kind": kind, "period_start": start.isoformat(), "period_end": now.isoformat(), "stats": stats,
           "content": write(kind, stats), "has_virtual": False}
    return db.table("district_reports").insert(row).execute().data[0]


@router.post("/officer/reports")
def create_report(authorization: str | None = Header(None)):
    """'리포트 작성' 버튼. 1분 안에 다시 누르면 새로 만들지 않고 방금 만든 것을 준다."""
    current_officer_id(authorization)
    now = datetime.now(KST)
    recent = (get_db().table("district_reports").select("*").eq("kind", "current")
              .gte("created_at", (now - timedelta(minutes=1)).isoformat()).limit(1).execute().data)
    return recent[0] if recent else make_report("current", now)


@router.get("/officer/reports")
def list_reports(authorization: str | None = Header(None)):
    current_officer_id(authorization)
    return get_db().table("district_reports").select("*").order("created_at", desc=True).limit(20).execute().data


@router.get("/cron/weekly-report")
def weekly_report(authorization: str | None = Header(None)):
    """Vercel 예약 실행만 부른다(CRON_SECRET). 같은 주에 두 번 불려도 하나만 남는다(DB 규칙)."""
    secret = os.getenv("CRON_SECRET")
    if not secret or authorization != f"Bearer {secret}":
        raise HTTPException(401, "예약 실행만 부를 수 있어요.")
    now = datetime.now(KST).replace(hour=9, minute=0, second=0, microsecond=0)
    try:
        return make_report("weekly", now)
    except Exception as e:  # 같은 주 리포트가 이미 있으면 DB가 막는다
        if "district_reports_one_weekly" in str(e) or "duplicate" in str(e):
            return {"ok": True, "note": "이번 주 리포트가 이미 있어요."}
        raise
