"""내 숨길: 출석 도장, 포인트, 회원 탈퇴(screens/mypage.html, prototype/mypage.js).

포인트 숫자는 BM 최종본(research/1211/1211_BM모델_최종본.md 14절)의 가정값이다. 화면에도 "가정"으로 적는다.
- 출석 +10P, 연속 7일째마다 +20P, 연속 30일째마다 +120P. 하루 빠지면 연속은 처음부터다.
- 제보 보상: 예보에 반영된 제보(status = applied)만. 그날(한국 시간) 첫 번째 +50P, 두 번째 +100P, 하루 2건, 한 달 450P 까지.
  거짓 제보로 바뀌면(filtered·dismissed 등) applied 가 아니게 되어 보상이 저절로 빠진다.
- 적립한 날부터 1년 뒤 사라진다. 쿠폰 교환은 아직 없다(쓴 포인트 0).
포인트는 따로 저장하지 않고 출석 기록(attendance)과 제보로 그때그때 계산한다.
"""
from datetime import date, datetime, timedelta

from fastapi import APIRouter, Header, HTTPException

from backend.db import get_db
from backend.residents import current_user_id
from scripts.live_server import KST

router = APIRouter(prefix="/api")
ATTEND_P, WEEK_P, MONTH_P = 10, 20, 120  # 가정값(BM 최종본 14절)
REPORT_P, MONTH_REPORT_MAX = (50, 100), 450
KEEP, WARN = timedelta(days=365), timedelta(days=30)  # 1년 뒤 사라짐, 30일 안에 사라질 포인트를 따로 보여 준다


def kst_day(at: str) -> date:
    return datetime.fromisoformat(at).astimezone(KST).date()


def ledger(days: list[date], reports: list[dict]) -> list[dict]:
    """출석한 날과 반영된 제보 → 포인트 내역 [{kind, title, day, p}] (날짜 순). reports: [{created_at}] (applied 만)."""
    out, run, prev = [], 0, None
    for d in sorted(set(days)):
        run = run + 1 if prev and d - prev == timedelta(days=1) else 1
        prev = d
        out.append({"kind": "att", "title": "출석 도장", "day": d, "p": ATTEND_P})
        if run % 30 == 0:
            out.append({"kind": "bonus", "title": "30일 연속 출석", "day": d, "p": MONTH_P})
        elif run % 7 == 0:
            out.append({"kind": "bonus", "title": "7일 연속 출석", "day": d, "p": WEEK_P})
    per_day, per_month = {}, {}
    for r in sorted(reports, key=lambda r: r["created_at"]):
        d = kst_day(r["created_at"])
        n, m = per_day.get(d, 0), (d.year, d.month)
        if n >= len(REPORT_P):
            continue
        p = min(REPORT_P[n], MONTH_REPORT_MAX - per_month.get(m, 0))
        if p <= 0:
            continue
        per_day[d], per_month[m] = n + 1, per_month.get(m, 0) + p
        out.append({"kind": "report", "title": f"제보 반영 ({'첫' if n == 0 else '두'} 번째)", "day": d, "p": p})
    return sorted(out, key=lambda h: h["day"])


def streak_of(days: list[date], today: date) -> int:
    """오늘(또는 어제)까지 이어진 연속 출석 일수. 어제도 안 했으면 0."""
    s = set(days)
    d = today if today in s else today - timedelta(days=1)
    n = 0
    while d in s:
        n, d = n + 1, d - timedelta(days=1)
    return n


def summary(days: list[date], reports: list[dict], now: datetime) -> dict:
    """GET /api/me/points 응답(prototype/mypage.js 맨 위 주석의 모양)."""
    today = now.astimezone(KST).date()
    live = [h for h in ledger(days, reports) if h["day"] + KEEP > today]  # 1년 지난 포인트는 사라졌다
    by = lambda k: sum(h["p"] for h in live if h["kind"] == k)  # noqa: E731
    months = {}
    for d in sorted(set(days)):
        months.setdefault(f"{d.year}-{d.month:02d}", []).append(d.day)
    this = f"{today.year}-{today.month:02d}"
    return {
        "total": sum(h["p"] for h in live), "att": by("att"), "bonus": by("bonus"), "report": by("report"),
        "month": {"report": sum(h["p"] for h in live if h["kind"] == "report" and (h["day"].year, h["day"].month) == (today.year, today.month))},
        "expiring": sum(h["p"] for h in live if h["day"] + KEEP <= today + WARN),
        "streak": streak_of(days, today), "today": today in set(days),
        "days": months.pop(this, []), "months": months,
        "history": [{"kind": h["kind"], "title": h["title"], "p": h["p"],
                     "at": int(datetime.combine(h["day"], datetime.min.time(), KST).timestamp() * 1000)} for h in reversed(live)][:100],
        "assumed": True,  # 포인트 숫자는 가정값
    }


def load(db, uid: str) -> tuple[list[date], list[dict]]:
    since = (datetime.now(KST) - KEEP - timedelta(days=31)).date()  # 연속 출석은 1년 넘게 이어질 수 있지만 보상 계산엔 이만큼이면 충분하다
    days = [date.fromisoformat(r["day"]) for r in db.table("attendance").select("day").eq("user_id", uid)
            .gte("day", since.isoformat()).execute().data]
    reps = (db.table("reports").select("created_at").eq("user_id", uid).eq("status", "applied")
            .gte("created_at", since.isoformat()).execute().data)
    return days, reps


@router.get("/me/points")
def points(authorization: str | None = Header(None)):
    uid = current_user_id(authorization)
    return summary(*load(get_db(), uid), datetime.now(KST))


@router.post("/me/attend")
def attend(authorization: str | None = Header(None)):
    """오늘(한국 시간) 출석. 하루 한 번이고, 이미 했으면 그대로 돌려준다. got: 이번에 받은 포인트(이미 했으면 0)."""
    uid = current_user_id(authorization)
    db, now = get_db(), datetime.now(KST)
    days, reps = load(db, uid)
    today = now.date()
    if today in days:
        return {**summary(days, reps, now), "got": 0}
    db.table("attendance").upsert({"user_id": uid, "day": today.isoformat()}, on_conflict="user_id,day", ignore_duplicates=True).execute()
    out = summary([*days, today], reps, now)
    return {**out, "got": sum(h["p"] for h in ledger([*days, today], []) if h["day"] == today)}


@router.delete("/me")
def leave(authorization: str | None = Header(None)):
    """회원 탈퇴: 계정을 지운다. 포인트·출석·우리 집·알림 설정·제보 내역은 계정을 따라 지워진다(DB on delete cascade). 되돌릴 수 없다.
    관리자·구청 계정은 여기서 지우지 않는다."""
    uid = current_user_id(authorization)
    db = get_db()
    rows = db.table("profiles").select("role").eq("id", uid).execute().data
    if rows and rows[0].get("role", "resident") != "resident":
        raise HTTPException(403, "관리자·구청 계정은 여기서 탈퇴할 수 없어요.")
    db.auth.admin.delete_user(uid)
    return {"ok": True}
