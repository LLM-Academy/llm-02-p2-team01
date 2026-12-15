"""② 생활 코치 에이전트: 로그인한 주민의 우리 동 예보로 창문·환기·외출·마스크 시간표를 만들고, AI가 그 동네에 맞는 안내 글을 쓴다.

- 건강 정보와 개인 일정은 받지도 저장하지도 않는다. 계정에서는 우리 집 동만 쓰고, AI에는 동 이름과 예보 요약만 보낸다.
- 행동은 코드가 위험 단계로 정한다(docs/07 기준표). AI는 그 요약을 글로 쓰고, 시각·숫자·행동이 요약과 어긋나면 코드가 버린다.
- 쓴 글은 동마다 한 줄 저장해(explanations.coach) 같은 동 사람들이 같이 본다. 예보 요약이 바뀔 때만 새로 쓴다(무료 호출 수).
"""
import re
from datetime import datetime, timedelta

from fastapi import APIRouter, Header, HTTPException

from backend.db import get_db
from backend.forecast import DIR_NAME, action_ok
from backend.forecast import forecast as ensure_forecast
from backend.llm import ask_json, text_ok
from backend.report_check import wind_sources
from backend.residents import current_user_id
from scripts.live_server import KST

router = APIRouter(prefix="/api")
WORD = ["", "냄새 거의 없음", "약함", "보통", "짙음", "매우 짙음"]  # 화면(resident.js WORD)과 같다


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


def clock(at: str, today) -> str:
    """'2026-12-15T19:00' → '저녁 7시'. 화면(index.html clockWord)과 같은 말이다."""
    t = datetime.fromisoformat(at)
    h = t.hour
    word = ("밤 12시" if h == 0 else f"새벽 {h}시" if h < 5 else f"오전 {h}시" if h < 12 else "낮 12시" if h == 12
            else f"오후 {h - 12}시" if h < 18 else f"저녁 {h - 12}시" if h < 21 else f"밤 {h - 12}시")
    return ("내일 " if h >= 6 and t.date() != today else "") + word


def facts(name: str, hours: list[dict], vent: dict | None) -> dict:
    """AI에 줄 이 동의 앞으로 12시간 예보 요약. 사람에 대한 정보는 없다."""
    soon, today = hours[:12], datetime.fromisoformat(hours[0]["at"]).date()
    flow = []
    for h in soon:
        if not flow or flow[-1]["level"] != h["risk"]:
            flow.append({"from": clock(h["at"], today) if flow else "지금", "level": h["risk"], "smell": WORD[h["risk"]], **action_of(h["risk"])})
    top = max(soon, key=lambda h: h["risk"])
    out = {"dong": name, "flow": flow[:5], "best_vent": ("지금" if vent["at"] == hours[0]["at"] else clock(vent["at"], today)) if vent else None}
    if top["risk"] >= 2 and top.get("wind_dir") is not None:
        out["wind_from"] = DIR_NAME[int(((top["wind_dir"] + 22.5) % 360) // 45) * 45]
        src = wind_sources(top["zone_id"], top["wind_dir"], top["wind_speed"], datetime.fromisoformat(top["at"]))
        if src:
            out["smell_source"] = src[0][0]
    return out


def message_ok(a: dict, f: dict) -> bool:
    """AI 글이 예보 요약과 맞나: 요약에 있는 시각만 쓰고, 단계가 정한 행동과 어긋나지 않는다."""
    both = f"{a['now']} {a['tip']}".replace(f["dong"], "")  # '평리6동'의 6 을 시각으로 보지 않게
    times = {w.removeprefix("내일 ") for w in [*(x["from"] for x in f["flow"]), f["best_vent"]] if w}
    for word, n in re.findall(r"(새벽|오전|낮|오후|저녁|밤)?\s*(\d+)시(?!간)", both):
        if (f"{word} {n}시" not in times) if word else not any(t.endswith(f" {n}시") for t in times):
            return False
    if not re.search(r"예측|보여|보이", a["tip"]):  # 앞일은 예측이라고 밝힌다
        return False
    allowed = {"12"} | {str(x["level"]) for x in f["flow"]} | {n for t in times for n in re.findall(r"\d+", t)}
    lv = [x["level"] for x in f["flow"]]
    if (re.search(r"짙어[지질져]|심해[지질져]", both) and not any(b > a for a, b in zip(lv, lv[1:]))
            or re.search(r"옅어[지질져]|약해[지질져]|줄어", both) and not any(b < a for a, b in zip(lv, lv[1:]))
            or "바람" in both and "wind_from" not in f):  # 예보에 없는 변화나 바람을 지어낸 글
        return False
    if max(lv) >= 4:
        if "닫" not in both:
            return False
    elif re.search(r"닫아|닫고|마스크", both):
        return False
    return (len(both) <= 130 and action_ok(a["now"].replace(f["dong"], ""), lv[0], allowed)
            and text_ok(a["tip"].replace(f["dong"], ""), allowed))


def ai_message(f: dict) -> dict | None:
    task = ("주민의 우리 동네 생활 코치로서, 이 동네(dong)의 앞으로 12시간 예보 요약을 보고 안내 글을 쓴다. "
            "flow 는 시각 순서대로 단계(level 1~5, 예측)가 바뀌는 때와 그때부터의 행동이고 첫 줄이 지금이다. best_vent 는 환기하기 가장 좋은 때, "
            "flow 가 한 줄이면 12시간 내내 그대로라는 뜻이니 짙어지거나 옅어진다고 쓰지 않는다. wind_from 은 바람이 불어오는 쪽(없으면 바람 이야기를 하지 않는다), smell_source 는 냄새가 올 만한 배출원 종류다. "
            "now: 지금 이 동네 상황과 할 일 한 문장. tip: 앞으로 어떻게 달라지는지와 그에 맞춰 미리 할 일 한 문장. 두 글은 서로 다른 내용으로, 각각 55자 안으로 쓴다. "
            "tip 은 '~할 것으로 예측돼요'나 '~할 것으로 보여요'를 꼭 넣는다. 외출하라고 권하지 않는다. 동네 이름은 한 번만 쓴다. 시각은 입력에 있는 말 그대로 쓰고 새 시각을 만들지 않는다. 행동은 window·outing·mask 를 따른다: "
            "level 4 이상인 때에는 환기하라고 쓰지 말고 그 전에 창문을 닫아 두라고 쓴다. level 이 모두 3 이하이면 창문을 닫으라거나 마스크를 쓰라고 하지 않는다. "
            "배출원은 단정하지 말고 '쪽에서 바람이 불어올 것으로 보여요'처럼 쓴다. "
            '답: {"now":"...","tip":"..."}')
    a = ask_json(task, f, lambda x: message_ok(x, f))
    return a and {"now": a["now"].strip(), "tip": a["tip"].strip()}


def message(db, zone: str, name: str, hours: list[dict], vent: dict | None) -> dict:
    """이 동의 안내 글. 저장한 글이 지금 예보 요약으로 쓴 것이면 그대로 쓴다. ai=False 면 화면은 코드가 고른 한 줄만 보여 준다."""
    f = facts(name, hours, vent)
    try:
        rows = db.table("explanations").select("coach").eq("zone_id", zone).execute().data
    except Exception:
        return {"ai": False}  # coach 칸 마이그레이션(20261215150000) 전 DB. 저장할 곳이 없으면 10분마다 새로 부르게 되므로 AI 를 쓰지 않는다
    old = (rows[0]["coach"] if rows else None) or {}
    if old.get("facts") == f:
        return {"ai": True, "now": old["now"], "tip": old["tip"]}
    a = ai_message(f)
    if not a:
        return {"ai": False}
    db.table("explanations").update({"coach": {"facts": f, **a}}).eq("zone_id", zone).execute()
    return {"ai": True, **a}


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
    rows = (db.table("latest_forecasts").select("target_at,risk,wind_dir,wind_speed").eq("zone_id", zone)
            .gte("target_at", (now - timedelta(hours=1)).isoformat()).order("target_at").execute().data)
    if not rows:
        raise HTTPException(503, "아직 예보가 없어요. 잠시 뒤 다시 해 주세요.")
    hours = [{"at": datetime.fromisoformat(r["target_at"]).astimezone(KST).isoformat(), "risk": r["risk"],
              "zone_id": zone, "wind_dir": r["wind_dir"], "wind_speed": r["wind_speed"]} for r in rows]
    vent = best_vent(hours)
    name = db.table("zones").select("name").eq("id", zone).execute().data[0]["name"]
    return {"zone_id": zone, "kind": "예측",
            "schedule": [{"at": h["at"], "risk": h["risk"], **action_of(h["risk"])} for h in hours],
            "best_vent": vent and {"at": vent["at"], "risk": vent["risk"]}, "message": message(db, zone, name, hours, vent)}
