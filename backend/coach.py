"""② 생활 코치 에이전트: 우리 동 예보로 창문·환기·외출·마스크 시간표를 만들고, LLM이 안내 문장을 쓴다.

- 건강 정보는 받지도 저장하지도 않는다. 우리 집 동의 예보만 쓴다(로그인 필요).
- 행동은 코드가 위험 단계로 정한다(docs/07 기준표). LLM은 문장만 쓰고, 실패하면 정해진 문장을 쓴다.
- 외출 계획 문장(선택)은 LLM이 날짜·시각으로만 바꾼다. 문장은 저장하지도 로그에 남기지도 않는다.
"""
from datetime import datetime, timedelta

from fastapi import APIRouter, Header, HTTPException
from pydantic import BaseModel, Field

from backend.db import get_db
from backend.forecast import forecast as ensure_forecast
from backend.llm import ask_json, text_ok
from backend.residents import current_user_id
from scripts.live_server import KST

router = APIRouter(prefix="/api")


class CoachIn(BaseModel):
    plan: str | None = Field(None, max_length=200)  # 예: "내일 아침 8시 등원"


def action_of(risk: int) -> dict:
    """docs/07 생활 코치 기준표. 팀이 정한 시작값이며 의학적 기준이 아니다."""
    if risk >= 4:
        return {"window": "창문 닫기", "outing": "가능하면 더 낮은 시간에", "mask": True}
    if risk == 3:
        return {"window": "짧게 환기", "outing": "평소대로", "mask": False}
    return {"window": "환기하기 좋음", "outing": "평소대로", "mask": False}


def best_vent(hours: list[dict]) -> dict | None:
    """앞으로 12시간 중 위험 단계가 가장 낮은 첫 시간."""
    soon = hours[:12]
    return min(soon, key=lambda h: h["risk"]) if soon else None


def parse_plans(plan: str, now: datetime, hours: list[dict]) -> tuple[list[dict], bool]:
    """외출 계획 문장 → [{what, at}] . 날짜나 시각을 알 수 없으면 (빈 목록, True=되묻기)."""
    task = ('주민이 쓴 외출 계획 문장을 날짜와 시각으로 바꾼다. now 는 지금 한국 시간이다. "내일"은 now 의 다음 날이다. '
            '나이·병 이름 같은 건강 정보는 옮기지 않는다. 날짜나 시각을 알 수 없으면 missing 에 적는다. '
            '답: {"plans":[{"what":"무엇(짧게)","date":"YYYY-MM-DD","time":"HH:MM"}],"missing":["빠진 것"]}')

    def check(a):
        for p in a["plans"]:
            datetime.strptime(p["date"] + p["time"], "%Y-%m-%d%H:%M")
        return isinstance(a["missing"], list)
    a = ask_json(task, {"now": f"{now:%Y-%m-%d %H:%M}", "text": plan}, check)
    if not a or a["missing"] or not a["plans"]:
        return [], True
    by_hour = {h["at"][:13]: h for h in hours}
    out = []
    for p in a["plans"][:3]:
        at = datetime.strptime(p["date"] + p["time"], "%Y-%m-%d%H:%M").replace(tzinfo=KST)
        h = by_hour.get(f"{at:%Y-%m-%dT%H}")
        out.append({"what": str(p["what"])[:20], "at": at.isoformat(), "risk": h["risk"] if h else None,
                    **(action_of(h["risk"]) if h else {"note": "아직 예보가 없는 시각이에요."})})
    return out, False


def message(hours: list[dict], vent: dict | None, plans: list[dict]) -> dict:
    now_h = hours[0]
    a = action_of(now_h["risk"])
    fixed = {"now": ("지금은 악취가 심할 것으로 예측돼요. 창문을 닫아 주세요." + (" 외출할 때는 마스크를 써 주세요." if a["mask"] else "")
                     if now_h["risk"] >= 4 else "지금은 냄새가 조금 있을 수 있어요. 환기는 짧게 해 주세요." if now_h["risk"] == 3
                     else "지금은 악취가 덜할 것으로 보여요. 환기하기 좋아요."),
             "tip": f"{int(vent['at'][11:13])}시쯤이 환기하기 가장 좋아 보여요." if vent else ""}
    data = {"hours": [{"hour": int(h["at"][11:13]), "risk": h["risk"], **action_of(h["risk"])} for h in hours[:12]],
            "best_vent_hour": int(vent["at"][11:13]) if vent else None,
            "plans": [{"what": p["what"], "hour": int(p["at"][11:13]), "risk": p["risk"]} for p in plans]}
    allowed = {str(v) for h in data["hours"] for v in (h["hour"], h["risk"])} | {str(p["hour"]) for p in data["plans"]} | {"12", "1", "2", "3", "4", "5"}
    task = ('주민에게 앞으로 12시간의 창문·환기·외출·마스크 안내를 쓴다. 위험 단계(1~5)는 예측이다. 행동은 입력의 window·outing·mask 를 그대로 따른다. '
            'plans 가 있으면 그 시간에 맞춘 안내를 넣는다. 답: {"now":"지금 할 일 한두 문장","tip":"앞으로 시간 안내 한두 문장"}')
    a = ask_json(task, data, lambda x: text_ok(x["now"], allowed) and text_ok(x["tip"], allowed))
    return {"now": a["now"].strip(), "tip": a["tip"].strip()} if a else fixed


@router.post("/coach")
def coach(body: CoachIn, authorization: str | None = Header(None)):
    uid = current_user_id(authorization)
    db = get_db()
    me = db.table("profiles").select("home_zone_id").eq("id", uid).execute().data
    zone = me[0]["home_zone_id"] if me else None
    if not zone:
        raise HTTPException(400, "우리 집 주소(서비스 지역 안)를 먼저 등록해 주세요.")
    ensure_forecast()
    now = datetime.now(KST)
    rows = (db.table("latest_forecasts").select("target_at,risk").eq("zone_id", zone)
            .gte("target_at", (now - timedelta(hours=1)).isoformat()).order("target_at").execute().data)
    if not rows:
        raise HTTPException(503, "아직 예보가 없어요. 잠시 뒤 다시 해 주세요.")
    hours = [{"at": datetime.fromisoformat(r["target_at"]).astimezone(KST).isoformat(), "risk": r["risk"]} for r in rows]
    plans, ask_again = parse_plans(body.plan, now, hours) if body.plan and body.plan.strip() else ([], False)
    vent = best_vent(hours)
    return {"zone_id": zone, "kind": "예측",
            "schedule": [{**h, **action_of(h["risk"])} for h in hours],
            "best_vent": vent, "plans": plans,
            "ask": "언제인지 날짜와 시각을 함께 써 주세요. 예: 내일 아침 8시 등원" if ask_again else None,
            "message": message(hours, vent, plans)}
