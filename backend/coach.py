"""② 생활 코치: 우리 동 예보로 창문·환기·외출·마스크 시간표와 안내 문장을 만든다.

- 건강 정보와 개인 일정은 받지도 저장하지도 않는다. 우리 집 동의 예보만 쓴다(로그인 필요).
- 행동과 문장은 코드가 위험 단계로 정한다(docs/07 기준표). LLM은 부르지 않는다: 화면이 쓰는 말은 단계만으로 정해지고, 무료 하루 호출 수를 아낀다.
"""
from datetime import datetime, timedelta

from fastapi import APIRouter, Header, HTTPException

from backend.db import get_db
from backend.forecast import forecast as ensure_forecast
from backend.residents import current_user_id
from scripts.live_server import KST

router = APIRouter(prefix="/api")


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


def message(hours: list[dict], vent: dict | None) -> dict:
    now_h = hours[0]
    a = action_of(now_h["risk"])
    return {"now": ("지금은 악취가 심할 것으로 예측돼요. 창문을 닫아 주세요." + (" 외출할 때는 마스크를 써 주세요." if a["mask"] else "")
                    if now_h["risk"] >= 4 else "지금은 냄새가 조금 있을 수 있어요. 환기는 짧게 해 주세요." if now_h["risk"] == 3
                    else "지금은 악취가 덜할 것으로 보여요. 환기하기 좋아요."),
            "tip": f"{int(vent['at'][11:13])}시쯤이 환기하기 가장 좋아 보여요." if vent else ""}


@router.post("/coach")
def coach(authorization: str | None = Header(None)):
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
    vent = best_vent(hours)
    return {"zone_id": zone, "kind": "예측",
            "schedule": [{**h, **action_of(h["risk"])} for h in hours],
            "best_vent": vent, "message": message(hours, vent)}
