"""④ 제보 확인 에이전트(거짓 제보 거르기): 새 주민 제보를 신고 시각의 자료와 맞춰 보고 믿을 만한지 판단한다.

판단 재료(모두 코드가 모은다)
1. 악취 센서: 그 동 서구청 센서의 신고 시각 값이 "냄새 의심"(물질 하나라도 서구청 환산식으로 10 OU = 3단계 이상, sensor_ref.json 의 기준 ppm)인가.
   센서는 5개 동(평리3·5·6동, 상중이동, 비산7동)에만 있다. 출처: 대구광역시 서구청 대기정보시스템
2. 기상청 바람: 신고 시각의 풍향·풍속, 그 바람에서 이 동 냄새의 배출원 종류별 몫(확산 계산, 사업장 이름 없음).
3. 신고 시각의 예보 단계와 같은 계정의 최근 제보 수·동 수.
코드가 세 자료를 묶어 data_support(맞음·안 맞음·판단 어려움)를 정하고, LLM은 메모 내용과 함께 ok·suspect·unsure 와 이유를 낸다.

- ok → pending(사람 수에 넣음), suspect → filtered(걸러 냄), unsure 또는 답 없음 → held(관리자가 봄).
- 걸러 낼 때는 이유의 종류(REASONS 코드)도 고른다. 구청 리포트에는 이 종류별 건수만 가고, 자유 글 이유(reason)는 관리자만 본다.
- 센서는 간이 측정이라 자료가 안 맞는다는 것만으로 바로 거르지 않고, 센서·바람·예보가 모두 안 맞을 때만 거짓 후보로 본다.
- 센서가 없는 동은 바람으로 확인한다. 바람 위쪽에 배출원이 있으면 통과, 없으면 보류(held)다. 자료만으로 거르지 않는다(WIND_ONLY).
- 보내는 것: 냄새 종류·세기·시각·장소·메모·기타 냄새 글과 코드 집계. 계정, 주소, 좌표는 보내지 않는다.
"""
import json
import re
import time
from datetime import datetime, timedelta
from pathlib import Path

from backend.llm import ask_json, text_ok

VERDICT_STATUS = {"ok": "pending", "suspect": "filtered", "unsure": "held"}
# 반영하지 않은 이유의 종류(reports.reason_code). 관리자의 "반영 안 함"과 에이전트의 걸러 냄이 같이 쓴다
REASONS = {"below_need": "반영 기준에 못 미침", "data_mismatch": "바람 방향·센서 값과 맞지 않음",
           "duplicate": "같은 사람·같은 집의 중복 제보", "unrelated": "악취와 관계없는 내용", "other": "기타(확인 불가)"}
AI_REASONS = ("data_mismatch", "duplicate", "unrelated", "other")  # 기준 미달은 사람 수를 세는 코드가 정하는 일이라 에이전트는 고르지 않는다
SMELL_KO = {"ironing": "탄 내", "burnt": "타는 냄새", "sewage": "하수·분뇨 냄새", "food": "음식물 냄새",
            "chemical": "화학약품 냄새", "other": "기타"}
DIR_KO = {0: "북", 45: "북동", 90: "동", 135: "남동", 180: "남", 225: "남서", 270: "서", 315: "북서"}
ITEMS = ("NH₃", "H₂S", "TVOC")
SOURCE_MIN = 20  # 바람 위쪽 배출원 몫이 이 % 이상이면 "냄새가 올 만한 바람"
WIND_ONLY = "바람 안 맞음"  # 센서 없는 동에서 바람 위쪽에 배출원이 없을 때. 걸러 내지 않고 보류한다
WIND_HOLD = "센서가 없는 동이라 바람으로 확인했는데, 그 시각 바람 위쪽에 냄새가 날 만한 시설이 없어 관리자 확인이 필요해요."
REF = Path(__file__).with_name("sensor_ref.json")
_cache: dict = {}  # (동, 10분 칸) → 센서 결과. 서구청 서버에 부담을 주지 않게 같은 동은 10분에 한 번만 묻는다
TASK = ("주민이 보낸 악취 제보 하나가 믿을 만한지 판단한다. 입력의 data_support 는 코드가 신고 시각의 악취 센서·기상청 바람·예보를 맞춰 본 결과다. "
        "세기가 '거의 없음'이면 예보와 달리 냄새가 안 난다는 제보다. 그 자체로 의심하지 않고, 이때 data_support 는 센서가 냄새를 못 잡았으면 '맞음'이다. "
        "suspect(거짓·장난으로 보임): 메모가 냄새와 상관없거나 장난·광고·욕설이다, 세기가 '거의 없음'이 아닌데 메모가 냄새가 없다고 한다, "
        "같은 계정이 1시간 안에 여러 동에서 제보했다(recent_zones_1h 가 3 이상), data_support 가 '안 맞음'이고 메모도 근거가 약하다. "
        "unsure(사람이 봐야 함): data_support 가 '판단 어려움'이나 '바람 안 맞음'(센서 없는 동)이고 메모가 없거나 애매하다, 근거가 엇갈린다. "
        "ok: data_support 가 '맞음'이거나 메모가 구체적이고 자연스럽다. "
        "센서는 간이 측정이라 틀릴 수 있다. "
        "suspect 이면 reason_code 로 이유의 종류를 하나 고른다: data_mismatch(바람 방향·센서 값과 맞지 않음), "
        "duplicate(같은 사람의 중복·여러 동 제보), unrelated(악취와 관계없는 내용), other(기타). ok·unsure 이면 null. "
        '답: {"verdict":"ok|suspect|unsure","reason":"관리자가 읽을 이유 한 문장(~해요체)","reason_code":"data_mismatch|duplicate|unrelated|other|null"}')


def load_ref() -> dict:
    return json.loads(REF.read_text(encoding="utf-8")) if REF.exists() else {"nodes": {}}


def sensor_at(zone_id: str, at: datetime, ref: dict) -> dict | None:
    """그 동 센서들의 신고 시각(정시) 값. 센서가 없으면 None, 서구청 서버가 안 되면 {"error": True}."""
    nodes = {n: v for n, v in ref["nodes"].items() if v["zone_id"] == zone_id}
    if not nodes:
        return None
    key = (zone_id, at.replace(minute=at.minute // 10 * 10, second=0, microsecond=0))
    if key in _cache:
        return _cache[key]
    from scripts.fetch_odor_sensor import BASE, KST, rows_of, session
    try:
        s, token = session()
        ids = [n["id"] for n in s.post(f"{BASE}/nodes", data={"_csrf": token}, timeout=10).json() if n["id"].split(",")[-1] in nodes]
        hour, over, seen = at.astimezone(KST).strftime("%Y%m%d%H"), set(), 0
        for nid in ids:
            r = s.post(f"{BASE}/chartData", timeout=10, data={"node": nid, "_csrf": token, "year": at.year, "month": at.month, "day": at.day})
            r.raise_for_status()
            for tm, node, item, _, v in rows_of(r.json(), nid):
                cut = nodes[node]["cuts"].get(item)
                if item in ITEMS and tm.startswith(hour) and cut is not None and v is not None and v >= 0:
                    seen += 1
                    if v > cut:
                        over.add(item)
            time.sleep(0.2)
        out = {"sensors": len(ids), "values": seen, "suspect": bool(over) if seen else None, "items_over": sorted(over)}
    except Exception:
        out = {"error": True}
    _cache[key] = out
    return out


def wind_sources(zone_id: str, wind_dir: float | None, wind_speed: float | None, at: datetime) -> list[list]:
    """그 바람에서 이 동 냄새의 배출원 종류별 몫(%), 큰 것부터. 확산 계산 결과(forecast_model.json)를 쓴다."""
    from backend import forecast
    from scripts import live_server as wind
    model = forecast.load_model()
    if not model or wind_dir is None or wind_speed is None:
        return []
    row = forecast.snap([{"tm": at, "wd": wind_dir, "ws": wind_speed}])[0]
    shares = model.get("zone_sources", {}).get(forecast.frame_key(row["dir"], row["speed"], row["period"]), {}).get(zone_id) or []
    return sorted([[g, v] for g, v in zip(model["groups"], shares) if v > 0], key=lambda x: -x[1])[:3]


def support(sensor: dict | None, sources: list[list], level: int | None, wind_known: bool = False, faint: bool = False) -> str:
    """세 자료로 본 제보의 뒷받침: 맞음 · 안 맞음 · 바람 안 맞음(센서 없는 동) · 판단 어려움.
    faint: 세기 1(거의 없음) 제보. 냄새가 안 난다는 제보라 센서가 냄새를 못 잡았으면 맞음, 잡았으면 안 맞음, 센서가 없으면 판단 어려움."""
    upwind = any(v >= SOURCE_MIN for _, v in sources)
    has_sensor = bool(sensor) and sensor.get("suspect") is not None
    if faint:
        return ("안 맞음" if sensor["suspect"] else "맞음") if has_sensor else "판단 어려움"
    if (has_sensor and sensor["suspect"]) or upwind or (level or 0) >= 3:
        return "맞음"
    if has_sensor and not sensor["suspect"] and not upwind and (level or 1) <= 2:
        return "안 맞음"
    if sensor is None and wind_known:  # 센서 없는 동: 바람 위쪽에 배출원이 없다
        return WIND_ONLY
    return "판단 어려움"


def facts(body, forecast_row: dict | None, mine: list[dict], now: datetime, sensor: dict | None, sources: list[list]) -> dict:
    """에이전트에 줄 판단 재료. mine: 같은 계정의 최근 24시간 제보(zone_id, created_at)."""
    hour_ago = now - timedelta(hours=1)
    last_hour = [r for r in mine if datetime.fromisoformat(r["created_at"]) > hour_ago]
    level = forecast_row and forecast_row["risk"]
    wd, ws = (forecast_row or {}).get("wind_dir"), (forecast_row or {}).get("wind_speed")
    return {"smell": SMELL_KO[body.smell], "strength": ["", "거의 없음", "약함", "보통", "짙음", "매우 짙음"][body.strength], "score_1_to_10": body.score,
            "minutes_ago": body.minutes_ago, "place": {"out": "실외", "in": "실내 유입"}.get(body.place),
            "other_smell": body.other_smell, "memo": body.memo,
            "sensor": ("이 동에는 센서가 없어요" if sensor is None else "센서 서버에 연결하지 못했어요" if sensor.get("error")
                       else "그 시각 값이 아직 없어요" if sensor["suspect"] is None
                       else f"냄새 의심({', '.join(sensor['items_over'])})" if sensor["suspect"] else "냄새 의심 아님"),
            "wind": f"{DIR_KO[int(((wd + 22.5) % 360) // 45) * 45]}풍 {ws}m/s" if wd is not None and ws is not None else "자료 없음",
            "upwind_sources_percent": sources, "forecast_level_now": level,
            "data_support": support(sensor, sources, level, wd is not None and ws is not None, body.strength == 1),
            "recent_reports_24h": len(mine), "recent_zones_1h": len({r["zone_id"] for r in last_hour})}


def check(data: dict, fallback: bool = False) -> dict:
    """{"verdict", "reason", "status", "reason_code"}. LLM 이 답하지 못하면 verdict 없이 held. reason_code 는 걸러 낼 때만 있다."""
    allowed = {str(v) for v in data.values() if isinstance(v, (int, float)) and not isinstance(v, bool)} | {"1", "3", "24", "30"}
    allowed |= {str(v) for _, v in data.get("upwind_sources_percent") or []}
    allowed |= set(re.findall(r"\d+(?:\.\d+)?", data.get("wind") or ""))
    a = ask_json(TASK, data, lambda a: a["verdict"] in VERDICT_STATUS and text_ok(a["reason"], allowed) and len(a["reason"]) <= 300
                 and (a["verdict"] != "suspect" or a.get("reason_code") in AI_REASONS),
                 fallback=fallback)  # 평소 제보는 첫 모델만 판단한다(예비 gpt-oss-20b 는 시험에서 장난 제보를 ok 로 봤다). 한도를 다 쓰면 보류해 관리자가 본다
    if not a:
        return {"verdict": None, "reason": "제보 확인 에이전트가 답하지 못해 관리자 확인이 필요해요.", "status": "held", "reason_code": None}
    if data.get("data_support") == WIND_ONLY and (a["verdict"] == "ok" or a.get("reason_code") == "data_mismatch"):
        # 센서 없는 동은 바람만으로 통과시키거나 걸러 내지 않는다. 메모가 장난·중복이라 거른 것은 그대로 둔다
        return {"verdict": "unsure", "reason": WIND_HOLD, "status": "held", "reason_code": None}
    return {"verdict": a["verdict"], "reason": a["reason"].strip(), "status": VERDICT_STATUS[a["verdict"]],
            "reason_code": a.get("reason_code") if a["verdict"] == "suspect" else None}
