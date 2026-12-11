"""③ 리포트 에이전트: 코드가 집계하고 LLM이 글을 쓴다. 구청 담당자에게만 보낸다.

- 주간 리포트: 매주 월요일 9시(Vercel 예약 실행, /api/cron/weekly-report). 지난 7일과 그 전 7일 비교.
- 현황 리포트: 구청 화면의 "리포트 작성" 버튼(POST /api/officer/reports). 담당자가 고른 기간(최대 31일)의 예측과 제보 건수.
  기간이 오늘까지면 앞으로 24시간 예측과 작성할 때의 지도 그림도 넣는다.
- 숫자는 모두 코드가 낸다(stats). LLM이 실패하면 글(content) 없이 집계표만 저장한다.
- LLM에는 사업장 이름을 주지 않는다. 주민 제보는 동별 건수만 넣고 내용, 계정, 위치는 넣지 않는다.
"""
import os
import re
from datetime import date, datetime, time, timedelta

from fastapi import APIRouter, Header, HTTPException
from pydantic import BaseModel, Field, model_validator

from backend.db import get_db
from backend.forecast import forecast as ensure_forecast
from backend.llm import REPORT_STYLE, ask_json, text_ok
from backend.officers import current_officer_id
from backend.report_check import SMELL_KO
from scripts.live_server import KST

router = APIRouter(prefix="/api")
HIGH = 4       # "짙음 이상"으로 세는 단계
MAX_DAYS = 31  # 한 리포트에 담는 가장 긴 기간


class Range(BaseModel):
    start: date
    end: date
    image: str | None = Field(None, max_length=300_000, pattern=r"^data:image/jpeg;base64,[A-Za-z0-9+/=]+$")  # 작성할 때의 지도 그림

    @model_validator(mode="after")
    def check(self):
        if self.start > self.end:
            raise ValueError("시작일이 종료일보다 늦어요.")
        if (self.end - self.start).days >= MAX_DAYS:
            raise ValueError(f"기간은 {MAX_DAYS}일까지 고를 수 있어요.")
        if self.end > datetime.now(KST).date():
            raise ValueError("오늘까지의 날짜만 고를 수 있어요.")
        return self


def hour_of(ts: str) -> datetime:
    return datetime.fromisoformat(ts).astimezone(KST).replace(minute=0, second=0, microsecond=0)


def pages(query) -> list[dict]:
    """Supabase 는 한 번에 1000줄까지만 준다. 끝까지 나눠 받는다(query 는 순서를 정해 둔다)."""
    out = []
    while True:
        rows = query.range(len(out), len(out) + 999).execute().data
        out += rows
        if len(rows) < 1000:
            return out


def period_stats(fc: list[dict], reports: list[dict], zones: dict, start: datetime, end: datetime) -> dict:
    """기간 안의 예측(동별·날짜별·시각별)과 동별 제보 건수. 예보를 만들지 않은 날은 max_risk=None(자료 없음)이다."""
    cells = {(f["zone_id"], hour_of(f["target_at"])): f["risk"] for f in fc}  # 동 하나 × 1시간 = 칸 하나
    per, clock = {}, [0] * 24
    days = {d: {"date": d.isoformat(), "max_risk": None, "high_hours": 0}
            for d in (start.date() + timedelta(days=i) for i in range((end - timedelta(microseconds=1)).date().toordinal() - start.date().toordinal() + 1))}
    for (zid, at), risk in cells.items():
        z = per.setdefault(zones.get(zid, zid), {"high_hours": 0, "max_risk": 0})
        z["max_risk"] = max(z["max_risk"], risk)
        if d := days.get(at.date()):
            d["max_risk"] = max(d["max_risk"] or 0, risk)
        if risk >= HIGH:
            z["high_hours"] += 1
            clock[at.hour] += 1
            if d:
                d["high_hours"] += 1
    by_zone, smells = {}, {}
    for r in reports:
        z = by_zone.setdefault(zones.get(r["zone_id"], r["zone_id"]), {"count": 0, "applied": 0})
        z["count"] += 1
        z["applied"] += r["status"] == "applied"
        name = SMELL_KO.get(r["smell"], "기타")
        smells[name] = smells.get(name, 0) + 1
    return {"zones": per, "days": list(days.values()), "clock": clock,
            "reports": {"total": len(reports), "zones": by_zone, "smells": smells}}


def load_period(db, zones: dict, start: datetime, end: datetime) -> dict:
    """제보는 걸러 낸 것과 취소한 것을 뺀다. 동, 냄새, 처리 상태만 읽는다."""
    fc = pages(db.table("latest_forecasts").select("zone_id,target_at,risk").gte("target_at", start.isoformat())
               .lt("target_at", end.isoformat()).order("target_at").order("zone_id"))
    reps = pages(db.table("reports").select("zone_id,smell,status").gte("occurred_at", start.isoformat()).lt("occurred_at", end.isoformat())
                 .eq("is_virtual", False).not_.in_("status", ["filtered", "canceled"]).order("id"))
    return period_stats(fc, reps, zones, start, end)


def next_day(db, zones: dict, now: datetime) -> dict:
    fc = (db.table("latest_forecasts").select("zone_id,target_at,risk").gte("target_at", now.isoformat())
          .lt("target_at", (now + timedelta(hours=24)).isoformat()).execute().data)
    out = {}
    for zid, name in zones.items():
        rs = [f["risk"] for f in fc if f["zone_id"] == zid]
        if rs and max(rs) >= 3:
            out[name] = {"max_risk": max(rs), "high_hours": sum(1 for r in rs if r >= 4)}
    return out


def formal(text: str) -> bool:
    """보고서 문체인가: '~해요'처럼 '요'로 끝나는 문장이 없다."""
    return not re.search(r"(?<![필중주])요([.!](\s|$)|$)", text.strip())


def now_levels(db, zones: dict, now: datetime) -> dict:
    """지금 시간대의 3단계(보통) 이상인 동과 예측 단계."""
    fc = (db.table("latest_forecasts").select("zone_id,risk").gt("target_at", (now - timedelta(hours=1)).isoformat())
          .lte("target_at", now.isoformat()).order("target_at").execute().data)
    cur = {zones.get(f["zone_id"], f["zone_id"]): f["risk"] for f in fc}
    return {n: r for n, r in cur.items() if r >= 3}


def for_llm(stats: dict) -> dict:
    """LLM 에 줄 집계표: 뜻을 잘못 읽지 않게 4단계 이상이 있던 동만 한국어 이름으로 준다. 날짜·시간대별 값은 화면 그래프로만 보여 준다."""
    def one(p):
        return {"동별 예측 4단계 이상 시간 수": {n: z["high_hours"] for n, z in p["zones"].items() if z["high_hours"]},
                "4단계 이상이 있던 동의 최고 예측 단계": {n: z["max_risk"] for n, z in p["zones"].items() if z["high_hours"]},
                "동별 주민 제보 건수": {n: z["count"] for n, z in p["reports"]["zones"].items()}}
    names = {"this_week": "이번 주", "last_week": "지난주", "period": "대상 기간"}
    out = {ko: one(stats[k]) for k, ko in names.items() if k in stats}
    if "next_24_hours" in stats:
        out["앞으로 24시간 3단계 이상 예측 동"] = {n: {"최고 단계": z["max_risk"], "4단계 이상 시간 수": z["high_hours"]} for n, z in stats["next_24_hours"].items()}
    return out


def write(kind: str, stats: dict) -> dict | None:
    data = for_llm(stats)
    allowed = {"7", "24", "1", "2", "3", "4", "5"}

    def walk(v):
        if isinstance(v, dict):
            [walk(x) for x in v.values()]
        elif isinstance(v, list):
            [walk(x) for x in v]
        elif isinstance(v, (int, float)) and not isinstance(v, bool):
            allowed.add(str(v))
    walk(data)
    task = ("구청 환경 담당자가 읽을 서구·북구 하단 악취 " + ("주간 보고서(지난 7일과 그 전 7일 비교)" if kind == "weekly" else "현황 보고서") +
            "의 '분석 의견'을 쓴다. 입력 집계표의 숫자만 쓴다. 집계표에 있는 동 이름과 값만 그대로 옮기고, 합계·순위 밖의 판단('다수', '급증', '집중')이나 추측을 쓰지 않는다. "
            "외출 제한, 단속, 체계 강화 같은 조치를 요구하지 않는다. 앞으로의 참고 사항은 '어느 동의 예측 추이를 확인할 필요가 있습니다' 정도로만 쓴다. "
            "'최고 5단계'와 '4단계 이상 시간 수'를 섞어 쓰지 않는다. "
            "단계와 시간 수는 모두 예측이라 '발생했다'고 쓰지 않고 '예측됐다'고 쓴다. 비교할 자료가 비어 있으면 비교하지 않는다. "
            '답: {"summary":["핵심 요약 2~3개"],"changes":["눈여겨볼 점 1~3개"],"now":["앞으로의 전망 또는 구청이 참고할 점 1~2개"]}')

    def check(a):
        return all(isinstance(a[k], list) and 1 <= len(a[k]) <= 4 and all(text_ok(x, allowed) and formal(x) for x in a[k])
                   for k in ("summary", "changes", "now"))
    a = ask_json(task, data, check, REPORT_STYLE)
    return {k: a[k] for k in ("summary", "changes", "now")} if a else None


def make_report(kind: str, now: datetime, span: Range | None = None) -> dict:
    db = get_db()
    zones = {z["id"]: z["name"] for z in db.table("zones").select("id,name").execute().data}
    if kind == "weekly":
        start, end = now - timedelta(days=7), now
        stats = {"this_week": load_period(db, zones, start, end), "last_week": load_period(db, zones, start - timedelta(days=7), start)}
    else:
        start = datetime.combine(span.start, time(), KST)
        end = min(datetime.combine(span.end + timedelta(days=1), time(), KST), now)
        today = span.end == now.date()
        if today:
            ensure_forecast()  # 예보가 1시간보다 오래됐으면 새로 만든다
        stats = {"range": {"start": span.start.isoformat(), "end": span.end.isoformat()}, "period": load_period(db, zones, start, end)}
        if today:
            stats["now"] = now_levels(db, zones, now)
            stats["next_24_hours"] = next_day(db, zones, now)
    row = {"kind": kind, "period_start": start.isoformat(), "period_end": end.isoformat(),
           "content": write(kind, stats), "has_virtual": False}
    if span and span.image and "next_24_hours" in stats:
        stats["image"] = span.image  # LLM 에는 주지 않는다
    return db.table("district_reports").insert({**row, "stats": stats}).execute().data[0]


@router.post("/officer/reports")
def create_report(body: Range | None = None, authorization: str | None = Header(None)):
    """'리포트 작성' 버튼. 기간을 주지 않으면 오늘까지 7일이다. 1분 안에 같은 기간을 다시 누르면 방금 만든 것을 준다."""
    current_officer_id(authorization)
    now = datetime.now(KST)
    span = body or Range(start=now.date() - timedelta(days=6), end=now.date())
    recent = (get_db().table("district_reports").select("*").eq("kind", "current")
              .gte("created_at", (now - timedelta(minutes=1)).isoformat()).order("created_at", desc=True).execute().data)
    same = [r for r in recent if r["stats"].get("range") == {"start": span.start.isoformat(), "end": span.end.isoformat()}]
    return same[0] if same else make_report("current", now, span)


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
