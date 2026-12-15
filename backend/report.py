"""③ 리포트 에이전트: 코드가 집계하고 LLM이 글을 쓴다. 구청 담당자에게만 보낸다.

- 주간 리포트: 매주 월요일 9시(Vercel 예약 실행, /api/cron/weekly-report). 지난 7일과 그 전 7일 비교.
- 현황 리포트: 구청 화면의 "리포트 작성" 버튼(POST /api/officer/reports). 담당자가 고른 기간(최대 31일)의 예측과 제보 건수.
  기간이 오늘까지면 앞으로 24시간 예측과 작성할 때의 지도 그림도 넣는다.
  범위는 구 하나(gu) 또는 동 여러 개(zones)로 고르고, 둘 다 비우면 전체(서구·북구 하단)다. 고른 범위는 stats.scope 에 남긴다.
- 현황 리포트는 작성한 담당자만 지울 수 있다(DELETE /api/officer/reports/{id}). 작성자는 stats.by 에 남기고 화면에는 보내지 않는다.
  주간 리포트와 작성자 기록이 없는 예전 리포트는 지울 수 없다.
- 현황 리포트 제목: 담당자가 적으면 stats.title 에 남기고, 작성한 담당자만 바꿀 수 있다(PATCH /api/officer/reports/{id}).
  적지 않으면 화면이 대상 기간과 대상 지역으로 제목을 만든다. 제목은 AI 글에 주지 않는다.
- 숫자는 모두 코드가 낸다(stats). LLM이 실패하면 글(content) 없이 집계표만 저장한다.
- LLM 글은 '종합 의견'(content.links): 동마다 기간 예측·앞으로 전망·접수 제보를 이어 읽는 2~3문장이다. 숫자는 쓰지 않는다.
- 주민 제보는 건수, 처리 결과(status), 반영하지 않은 이유의 종류(reason_code)만 넣는다. 내용, 계정, 위치, 자유 글 이유는 넣지 않는다.
- LLM에는 사업장 이름을 주지 않는다.
"""
import os
import re
from datetime import date, datetime, time, timedelta
from typing import Literal

from fastapi import APIRouter, Header, HTTPException
from pydantic import BaseModel, Field, model_validator

from backend.db import get_db, pages
from backend.forecast import forecast as ensure_forecast
from backend.llm import REPORT_STYLE, ask_json, text_ok
from backend.officers import current_officer_id
from backend.report_check import REASONS, SMELL_KO
from scripts.live_server import KST

router = APIRouter(prefix="/api")
HIGH = 4       # "짙음 이상"으로 세는 단계
MAX_DAYS = 31  # 한 리포트에 담는 가장 긴 기간
TITLE_MAX = 80  # 담당자가 적는 리포트 제목 글자 수


def clean_title(t: str | None) -> str | None:
    """담당자가 적은 제목: 줄바꿈·겹친 빈칸을 한 칸으로. 비면 None(자동 제목)."""
    t = " ".join((t or "").split())
    return t or None


class Range(BaseModel):
    start: date
    end: date
    gu: Literal["서구", "북구"] | None = None  # 구 하나를 통째로 담을 때(북구는 하단 일부만 예보한다)
    zones: list[str] | None = Field(None, max_length=60)  # 동을 골라 담을 때 동 번호. gu·zones 를 모두 비우면 전체
    image: str | None = Field(None, max_length=300_000, pattern=r"^data:image/jpeg;base64,[A-Za-z0-9+/=]+$")  # 작성할 때의 지도 그림
    title: str | None = Field(None, max_length=TITLE_MAX * 2)  # 담당자가 적은 제목. 비우면 화면이 기간·지역으로 만든다

    @model_validator(mode="after")
    def check(self):
        self.title = clean_title(self.title)
        if self.title and len(self.title) > TITLE_MAX:
            raise ValueError(f"제목은 {TITLE_MAX}자까지 쓸 수 있어요.")
        if self.start > self.end:
            raise ValueError("시작일이 종료일보다 늦어요.")
        if (self.end - self.start).days >= MAX_DAYS:
            raise ValueError(f"기간은 {MAX_DAYS}일까지 고를 수 있어요.")
        if self.end > datetime.now(KST).date():
            raise ValueError("오늘까지의 날짜만 고를 수 있어요.")
        if self.gu and self.zones:
            raise ValueError("구와 동 가운데 하나만 골라 주세요.")
        return self


class Title(BaseModel):
    """제목 바꾸기. 비우면 자동 제목(대상 기간과 대상 지역)으로 돌아간다."""
    title: str | None = Field(None, max_length=TITLE_MAX * 2)

    @model_validator(mode="after")
    def check(self):
        self.title = clean_title(self.title)
        if self.title and len(self.title) > TITLE_MAX:
            raise ValueError(f"제목은 {TITLE_MAX}자까지 쓸 수 있어요.")
        return self


GU_NAME = {"서구": "서구", "북구": "북구 하단"}  # 화면과 같은 구 이름(북구는 하단 일부만 예보한다)
ALL_AREA = "서구·북구 하단"


def scope_of(gu: str | None, ids: list[str] | None, rows: list[dict]) -> dict | None:
    """고른 구 또는 동 번호 → 리포트 범위 {"zones": [...], "label": "...", ("gu": "...")}. 아무것도 안 골랐거나 전체를 고르면 None(전체).
    rows 는 지금 예보하는 동(zones 표의 active)이다. 한 구의 동을 모두 고르면 구로 본다. 모르는 동 번호가 있으면 400."""
    if gu:
        return {"gu": gu, "zones": [r["id"] for r in rows if r["gu"] == gu], "label": GU_NAME[gu]}
    if not ids:
        return None
    known = {r["id"] for r in rows}
    if set(ids) - known:
        raise HTTPException(400, "고른 동 가운데 예보하지 않는 동이 있어요. 화면을 새로 고친 뒤 다시 골라 주세요.")
    picked = [r for r in rows if r["id"] in set(ids)]  # 동 표 순서대로
    if len(picked) == len(rows):
        return None
    for gu, name in GU_NAME.items():
        if {r["id"] for r in picked} == {r["id"] for r in rows if r["gu"] == gu}:
            return {"gu": gu, "zones": [r["id"] for r in picked], "label": name}
    names = [r["name"] for r in picked]
    return {"zones": [r["id"] for r in picked], "label": " · ".join(names) if len(names) <= 3 else f"{names[0]} 외 {len(names) - 1}곳"}


def shown(row: dict, oid: str) -> dict:
    """화면에 보낼 리포트 한 건: 작성자 번호는 빼고, 지금 담당자가 직접 작성한 현황 리포트인지(mine)만 알려 준다."""
    stats = dict(row.get("stats") or {})
    by = stats.pop("by", None)
    return {**row, "stats": stats, "mine": row.get("kind") == "current" and by is not None and by == oid}


def hour_of(ts: str) -> datetime:
    return datetime.fromisoformat(ts).astimezone(KST).replace(minute=0, second=0, microsecond=0)


def period_stats(fc: list[dict], reports: list[dict], zones: dict, start: datetime, end: datetime) -> dict:
    """기간 안의 예측(동별·날짜별·시각별)과 동별 제보 건수. 예보를 만들지 않은 날은 max_risk=None(자료 없음)이다."""
    cells = {(f["zone_id"], hour_of(f["target_at"])): f["risk"] for f in fc if f["zone_id"] in zones}  # 동 하나 × 1시간 = 칸 하나. 이웃 동(예보 보기만)은 뺀다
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
    status = dict.fromkeys(("applied", "dismissed", "filtered", "pending", "held"), 0)
    reasons = {"dismissed": {}, "filtered": {}}
    for r in reports:
        z = by_zone.setdefault(zones.get(r["zone_id"], r["zone_id"]), {"count": 0, "applied": 0})
        z["count"] += 1
        z["applied"] += r["status"] == "applied"
        name = SMELL_KO.get(r["smell"], "기타")
        smells[name] = smells.get(name, 0) + 1
        if r["status"] in status:
            status[r["status"]] += 1
        if r["status"] in reasons:
            why = REASONS.get(r.get("reason_code"), "이유 기록 없음")  # 이유 종류를 저장하기 전의 제보
            reasons[r["status"]][why] = reasons[r["status"]].get(why, 0) + 1
    return {"zones": per, "days": list(days.values()), "clock": clock,
            "reports": {"total": len(reports), "zones": by_zone, "smells": smells, "status": status, "reasons": reasons}}


def load_period(db, zones: dict, start: datetime, end: datetime, only: list[str] | None = None) -> dict:
    """제보는 주민이 스스로 취소한 것만 뺀다(AI가 걸러 낸 것도 센다). 동, 냄새, 처리 상태, 이유 종류만 읽는다.
    only: 범위를 고른 현황 리포트면 그 동 번호들만 읽는다."""
    old = {z["id"] for z in db.table("zones").select("id").eq("active", False).execute().data}  # 옛 법정동 예보는 옛 단계 기준이라 뺀다. 같은 때의 새 동 예보가 있다
    fc = db.table("latest_forecasts").select("zone_id,target_at,risk").gte("target_at", start.isoformat()).lt("target_at", end.isoformat())
    reps = (db.table("reports").select("zone_id,smell,status,reason_code").gte("occurred_at", start.isoformat()).lt("occurred_at", end.isoformat())
            .eq("is_virtual", False).neq("status", "canceled"))
    if only:
        fc, reps = fc.in_("zone_id", only), reps.in_("zone_id", only)
    return period_stats([f for f in pages(fc.order("target_at").order("zone_id")) if f["zone_id"] not in old], pages(reps.order("id")), zones, start, end)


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
    cur = {zones[f["zone_id"]]: f["risk"] for f in fc if f["zone_id"] in zones}  # 범위 밖의 동은 뺀다
    return {n: r for n, r in cur.items() if r >= 3}


# 연결표의 짝: AI 가 그대로 옮겨도 읽히도록 문장 조각으로 쓴다('높음 + 제보 있음' 같은 기호는 쓰지 않는다)
PAIR = {"high_ahead": "대상 기간에 예측 단계가 높고, 앞으로도 높은 단계가 예측됨", "high_report": "대상 기간에 예측 단계가 높고, 접수된 제보가 있음",
        "some_no_report": "대상 기간에 보통 이상 단계가 예측되었으나, 접수된 제보는 없음", "report_low": "접수된 제보가 있으나, 예측 단계는 낮음"}


def link_rows(p: dict, nxt: dict | None = None, prev: dict | None = None) -> dict:
    """종합 의견의 연결표: 동마다 기간 예측·앞으로 24시간·접수 제보를 한 줄로 묶고, 코드가 짝 표시를 붙인다.
    nxt: 앞으로 24시간 3단계 이상 동(오늘이 든 현황 리포트만). prev: 지난주 기간 집계(주간 리포트만). 짝이 없는 동은 뺀다."""
    zs, rz = p["zones"], p["reports"]["zones"]
    names = {n for n, z in zs.items() if z["high_hours"] or z["max_risk"] >= 3} | set(rz) | set(nxt or {})
    if prev:
        names |= {n for n, z in prev["zones"].items() if z["high_hours"]}
    out = {}
    for n in sorted(names):
        z, r = zs.get(n, {"high_hours": 0, "max_risk": None}), rz.get(n, {"count": 0, "applied": 0})
        hh, mx, cnt = z["high_hours"], z["max_risk"] or 0, r["count"]
        ahead = (nxt or {}).get(n, {}).get("max_risk", 0)
        row = {"대상 기간 4단계 이상 예측 시간": hh, "대상 기간 최고 예측 단계": z["max_risk"] or "자료 없음"}
        if nxt is not None:
            row["앞으로 24시간 최고 예측 단계"] = ahead or "3단계 미만"
        if prev is not None:
            row["지난주 4단계 이상 예측 시간"] = prev["zones"].get(n, {}).get("high_hours", 0)
        row |= {"접수 제보 건수": cnt, "예보 반영 제보 건수": r["applied"]}
        pairs = []
        if hh and ahead >= HIGH:
            pairs.append(PAIR["high_ahead"])
        if hh and cnt:
            pairs.append(PAIR["high_report"])
        if (hh or mx >= 3 or ahead >= 3) and not cnt:
            pairs.append(PAIR["some_no_report"])
        if cnt and mx <= 2 and ahead < 3:
            pairs.append(PAIR["report_low"])
        if prev is not None and hh != row["지난주 4단계 이상 예측 시간"]:
            pairs.append("지난주보다 4단계 이상 예측이 길어짐" if hh > row["지난주 4단계 이상 예측 시간"] else "지난주보다 4단계 이상 예측이 짧아짐")
        if pairs:
            out[n] = {**row, "짝": pairs}
    return out


def for_llm(stats: dict) -> dict:
    """LLM 에 줄 연결표. 날짜·시간대별 값과 제보 처리 결과는 다른 절(코드가 쓴 글·그래프)에만 둔다."""
    if "this_week" in stats:
        return {"동별 연결표(이번 주)": link_rows(stats["this_week"], prev=stats.get("last_week"))}
    if "period" in stats:
        return {"동별 연결표(대상 기간)": link_rows(stats["period"], stats.get("next_24_hours"))}
    return {}


def no_numbers(text: str, names: list[str]) -> bool:
    """동 이름(평리1동처럼 숫자가 든 이름도 있다)을 뺀 글에 숫자가 없다."""
    rest = text
    for n in sorted(names, key=len, reverse=True):
        rest = rest.replace(n, "")
    return not re.search(r"\d", rest) and text_ok(text, set(re.findall(r"\d+", "".join(names))))  # 금지어·문체 검사는 원래 글로


def natural(text: str, names: list[str]) -> bool:
    """종합 의견 한 문장이 읽히는가: 동 이름이 들어 있고, 연결표 말투('+', '높음과', '연결되어')를 옮기지 않았다."""
    return any(n in text for n in names) and not re.search(r"\+|높음과|낮음과|있음과|없음과|연결되어", text)


def write(kind: str, stats: dict) -> dict | None:
    """종합 의견(AI 작성). 연결표가 비면 부르지 않는다. 답: {"links": ["문장", ...]}"""
    data = for_llm(stats)
    table = next(iter(data.values()), {})
    if not table:
        return None
    area = (stats.get("scope") or {}).get("label") or ALL_AREA
    task = (f"구청 환경 담당자가 읽을 {area} 악취 " + ("주간 보고서" if kind == "weekly" else "현황 보고서") +
            "의 '종합 의견'을 쓴다. 다른 절이 이미 숫자를 다 적었으니, 너는 여러 절의 사실을 이어서 읽어 주는 일만 한다. "
            "문장마다 두 가지 이상의 사실을 잇는다: 대상 기간 예측, 앞으로의 전망(또는 지난주와의 비교), 접수된 제보 가운데 둘 이상. "
            "연결표의 '짝'을 근거로 쓰고, 연결표에 없는 동이나 사실을 만들지 않는다. "
            "문장마다 동 이름을 넣고, '대상 기간에 → 동 이름 → 이어 읽는 사실들(~며, ~고) → 그래서 필요한 일' 순서로 자연스럽게 쓴다. "
            "예: '대상 기간에 평리1동은 예측 단계가 높으며 접수된 제보가 있어 현황 파악이 필요합니다.' "
            "'짝' 글을 그대로 붙여 쓰거나, '높음과', '+', '연결되어 있어' 같은 표 말투를 쓰지 않는다. "
            "숫자를 쓰지 않는다. 동 이름과 '가장 길었다', '같은 방향을 가리킨다', '제보는 없다' 같은 관계 말만 쓴다. "
            "단계는 모두 예측이라 '발생했다'고 쓰지 않는다. 원인을 단정하지 않는다. "
            "외출 제한, 단속, 체계 강화 같은 조치를 요구하지 않고 '확인할 필요가 있습니다'까지만 쓴다. "
            '2~3문장. 답: {"links":["문장", ...]}')
    names = list(table)

    def check(a):
        return (isinstance(a.get("links"), list) and 2 <= len(a["links"]) <= 3
                and all(isinstance(x, str) and len(x) <= 200 and no_numbers(x, names) and formal(x) and natural(x, names) for x in a["links"]))
    a = ask_json(task, data, check, REPORT_STYLE)
    return {"links": [x.strip() for x in a["links"]]} if a else None


def make_report(kind: str, now: datetime, span: Range | None = None, scope: dict | None = None, by: str | None = None) -> dict:
    """scope: 고른 범위(scope_of). 없으면 전체. by: 작성한 담당자(현황 리포트만, 지울 때 확인한다)."""
    db = get_db()
    # 구청 리포트는 서비스 동(서구·북구 하단)만. 지난 기록을 위해 옛 법정동(active=false)은 남기고 이웃 동(service=false)은 뺀다
    only = scope["zones"] if scope else None
    zones = {z["id"]: z["name"] for z in db.table("zones").select("id,name").eq("service", True).execute().data if not only or z["id"] in only}
    if kind == "weekly":
        start, end = now - timedelta(days=7), now
        stats = {"this_week": load_period(db, zones, start, end), "last_week": load_period(db, zones, start - timedelta(days=7), start)}
    else:
        start = datetime.combine(span.start, time(), KST)
        end = min(datetime.combine(span.end + timedelta(days=1), time(), KST), now)
        today = span.end == now.date()
        if today:
            ensure_forecast()  # 예보가 1시간보다 오래됐으면 새로 만든다
        stats = {"range": {"start": span.start.isoformat(), "end": span.end.isoformat()}, "period": load_period(db, zones, start, end, only)}
        if scope:
            stats["scope"] = scope
        if today:
            stats["now"] = now_levels(db, zones, now)
            stats["next_24_hours"] = next_day(db, zones, now)
    row = {"kind": kind, "period_start": start.isoformat(), "period_end": end.isoformat(),
           "content": write(kind, stats), "has_virtual": False}
    if span and span.image and "next_24_hours" in stats:
        stats["image"] = span.image  # LLM 에는 주지 않는다
    if span and span.title:
        stats["title"] = span.title  # 담당자가 적은 제목. LLM 에는 주지 않는다
    if by:
        stats["by"] = by  # 작성자. 화면에는 보내지 않는다(shown)
    return db.table("district_reports").insert({**row, "stats": stats}).execute().data[0]


@router.post("/officer/reports")
def create_report(body: Range | None = None, authorization: str | None = Header(None)):
    """'리포트 작성' 버튼. 기간을 주지 않으면 오늘까지 7일, 범위(구 또는 동)를 주지 않으면 전체다.
    1분 안에 같은 담당자가 같은 기간·범위·제목으로 다시 누르면 방금 만든 것을 준다."""
    oid = current_officer_id(authorization)
    now = datetime.now(KST)
    span = body or Range(start=now.date() - timedelta(days=6), end=now.date())
    db = get_db()
    scope = scope_of(span.gu, span.zones, db.table("zones").select("id,name,gu").eq("active", True).eq("service", True).order("id").execute().data)  # 옛 법정동·이웃 동 줄은 빼고
    want = ({"start": span.start.isoformat(), "end": span.end.isoformat()}, scope, span.title)  # 제목이 다르면 새 리포트다
    recent = (db.table("district_reports").select("*").eq("kind", "current")
              .gte("created_at", (now - timedelta(minutes=1)).isoformat()).order("created_at", desc=True).execute().data)
    same = [r for r in recent if (r["stats"].get("range"), r["stats"].get("scope"), r["stats"].get("title")) == want and r["stats"].get("by") == oid]
    return shown(same[0] if same else make_report("current", now, span, scope, oid), oid)


@router.get("/officer/reports")
def list_reports(authorization: str | None = Header(None)):
    oid = current_officer_id(authorization)
    rows = get_db().table("district_reports").select("*").order("created_at", desc=True).limit(20).execute().data
    return [shown(r, oid) for r in rows]


@router.delete("/officer/reports/{rid}")
def delete_report(rid: int, authorization: str | None = Header(None)):
    """리포트 삭제 버튼. 직접 작성한 현황 리포트만 지운다. 리포트 목록은 담당자 모두가 같이 보므로 모두의 화면에서 사라지고, 되돌릴 수 없다."""
    oid = current_officer_id(authorization)
    db = get_db()
    rows = db.table("district_reports").select("id,kind,stats").eq("id", rid).execute().data
    if not rows:
        raise HTTPException(404, "리포트를 찾지 못했어요. 이미 지웠을 수 있어요.")
    if rows[0]["kind"] != "current" or (rows[0]["stats"] or {}).get("by") != oid:
        raise HTTPException(403, "직접 작성한 현황 리포트만 지울 수 있어요.")
    db.table("district_reports").delete().eq("id", rid).eq("kind", "current").execute()
    return {"ok": True, "id": rid}


@router.patch("/officer/reports/{rid}")
def rename_report(rid: int, body: Title, authorization: str | None = Header(None)):
    """리포트 제목 바꾸기. 직접 작성한 현황 리포트만 바꾼다. 제목을 비우면 자동 제목(대상 기간과 대상 지역)으로 돌아간다."""
    oid = current_officer_id(authorization)
    db = get_db()
    rows = db.table("district_reports").select("id,kind,stats").eq("id", rid).execute().data
    if not rows:
        raise HTTPException(404, "리포트를 찾지 못했어요. 이미 지웠을 수 있어요.")
    if rows[0]["kind"] != "current" or (rows[0]["stats"] or {}).get("by") != oid:
        raise HTTPException(403, "직접 작성한 현황 리포트만 제목을 바꿀 수 있어요.")
    stats = dict(rows[0]["stats"] or {})
    if body.title:
        stats["title"] = body.title
    else:
        stats.pop("title", None)
    out = db.table("district_reports").update({"stats": stats}).eq("id", rid).eq("kind", "current").execute().data
    if not out:  # 그사이 지워졌으면
        raise HTTPException(404, "리포트를 찾지 못했어요. 이미 지웠을 수 있어요.")
    return shown(out[0], oid)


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
