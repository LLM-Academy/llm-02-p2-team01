"""① 악취 예측 에이전트: 바람 → 확산 단계 → 학습 모델 → 동네별·시간대별 위험 단계(1~5) → LLM 이유 설명.

- 학습은 scripts/train_forecast_model.py 가 내 컴퓨터에서 하고, 결과 backend/forecast_model.json 만 서버가 읽는다.
  서버에는 lightgbm·numpy 가 없어도 되게 나무를 직접 따라간다(배포 서버 크기 제한).
- 예보는 누가 처음 물을 때 1시간마다 새로 만든다(무료 서버라 예약 실행 대신). 위험도를 먼저 저장하고 이유를 붙인다.
- 모델 파일이 없거나 읽지 못하면 확산 단계를 그대로 쓴다. LLM이 실패하면 정해진 문장을 쓴다. 예보는 멈추지 않는다.
- 사업장 이름은 쓰지 않는다. 배출원은 종류(염색산단, 처리 시설 등)만 LLM에 준다.
"""
import bisect
import json
import logging
import math
import re
from datetime import datetime, timedelta
from functools import lru_cache
from pathlib import Path

from fastapi import APIRouter, HTTPException, Query, Response

from backend.db import get_db, pages
from backend.llm import ask_json, text_ok
from backend.odor_reports import reapply, spots
from backend.odor_units import OU_EDGES, level_of_ou, ou_of
from scripts import live_server as wind

router = APIRouter(prefix="/api")
log = logging.getLogger(__name__)
MODEL_PATH = Path(__file__).with_name("forecast_model.json")
FEATURES = ["diff_lv", "park_km", "ws", "dir_sin", "dir_cos", "hour_sin", "hour_cos", "month_sin", "month_cos",
            "ta", "hm", "rain", "sky", "sensor_now", "lead_h"]  # 기온·습도·비·하늘(기상청), 그 동 센서의 최근 값(log10 OU, 옛 모델은 냄새 의심 0/1)과 그때부터 몇 시간 뒤인지
NAN = float("nan")
SENSOR_REF = Path(__file__).with_name("sensor_ref.json")  # 센서 → 동, 센서·물질별 냄새 의심 기준(scripts/export_sensor_ref.py)
REFRESH = timedelta(hours=1)
HOURS = 20
DIR_NAME = {0: "북", 45: "북동", 90: "동", 135: "남동", 180: "남", 225: "남서", 270: "서", 315: "북서"}


def frame_key(d: int, s: float, p: str) -> str:
    return f"d{d}_s{s}_{p}_b1_t1"  # data.js 의 확산 결과 이름. 건물·지형을 켠 기본 조건


def snap(rows: list[dict]) -> list[dict]:
    """바람 → 확산 조건(8방위·4풍속·낮밤). 바람이 거의 없으면 직전 풍향을 잇는다(live_server.build 와 같다)."""
    prev = 315
    for r in rows:
        if r["ws"] >= CALM:
            prev = wind.DIRS[int(((r["wd"] + 22.5) % 360) // 45)]
        r["dir"], r["speed"], r["period"] = prev, min(wind.SPEEDS, key=lambda v: abs(v - r["ws"])), wind.period_of(r["tm"].hour)
    return rows


def features(diff_lv: float, park_km: float, ws: float, d: int, tm: datetime, ta: float = NAN, hm: float = NAN, rain: float = NAN,
             sky: float = NAN, sensor_now: float = NAN, lead_h: float = NAN) -> list[float]:
    """없는 값은 NaN 으로 둔다(학습 모델이 빈 값을 따로 배웠다). 앞 9개만 쓰는 예전 모델에도 그대로 넣을 수 있다."""
    a, h, m = math.radians(d), 2 * math.pi * tm.hour / 24, 2 * math.pi * (tm.month - 1) / 12
    return [diff_lv, park_km, ws, math.sin(a), math.cos(a), math.sin(h), math.cos(h), math.sin(m), math.cos(m),
            ta, hm, rain, sky, sensor_now, lead_h]


def sky_of_cloud(tenths: float) -> float:
    """ASOS 전운량(0~10) → 단기예보 하늘 상태(1 맑음, 3 구름 많음, 4 흐림). 학습과 예보가 같은 눈금을 쓰게 한다."""
    return NAN if tenths != tenths else 1.0 if tenths <= 5 else 3.0 if tenths <= 8 else 4.0


_model_cache: dict = {}
MODEL_TTL = timedelta(hours=1)


@lru_cache(maxsize=1)
def file_model() -> dict:
    """저장소에 든 모델. 예전 예보를 다시 계산할 때(scripts/recalc_forecasts.py)도 쓴다."""
    return json.loads(MODEL_PATH.read_text(encoding="utf-8"))


def load_model() -> dict | None:
    """매일 다시 학습한 모델(forecast_models 표, .github/workflows/train.yml)이 있으면 그것을, 없거나 못 읽으면 저장소 파일을 쓴다.
    DB 는 1시간에 한 번만 본다."""
    now = datetime.now(wind.KST)
    if _model_cache.get("at") and now - _model_cache["at"] < MODEL_TTL:
        return _model_cache["model"]
    model = None
    try:
        rows = get_db().table("forecast_models").select("model").order("trained_at", desc=True).limit(1).execute().data
        model = rows[0]["model"] if rows else None
    except Exception:
        model = None  # 표가 아직 없거나(배포 전) DB 오류면 파일로
    if model and any(frame_key(wind.DIRS[0], s, "day") not in model["zone_levels"] for s in wind.SPEEDS):
        model = None  # 풍속 칸이 늘기 전에 학습한 모델. 새로 학습해 올릴 때까지 파일을 쓴다
    if not model:
        try:
            model = file_model()
        except (OSError, ValueError):
            model = None
    _model_cache.update(at=now, model=model)
    return model


def _leaf(node: dict, x: list[float]) -> float:
    while "leaf_value" not in node:  # LightGBM 숫자 나누기: 값 <= 기준이면 왼쪽. 빈 값(NaN)은 학습 때 정한 쪽(default_left)
        v, miss = x[node["split_feature"]], node.get("missing_type")
        if v != v and miss != "NaN":
            v = 0.0  # LightGBM 은 빈 값을 따로 배우지 않은 나누기에서 NaN 을 0 으로 본다
        if (v != v and miss == "NaN") or (v == 0.0 and miss == "Zero"):
            left = node["default_left"]
        else:
            left = v <= node["threshold"]
        node = node["left_child"] if left else node["right_child"]
    return node["leaf_value"]


def raw_score(model: dict, x: list[float]) -> float:
    return sum(_leaf(t["tree_structure"], x) for t in model["trees"])


def predict_prob(model: dict, x: list[float]) -> float:
    return 1 / (1 + math.exp(-raw_score(model, x)))


def ou_model(model: dict | None) -> bool:
    """OU 를 바로 예측하는 모델(2026-12-13 부터). 그 전 모델은 냄새 의심 확률을 낸다."""
    return bool(model) and model.get("target") == "log10_ou"


def level_of(model: dict | None, diff_lv: int, x: list[float]) -> int:
    if not model:
        return min(max(diff_lv, 1), 5)  # 모델이 없으면 확산 단계(0~5)를 1~5로
    if ou_model(model):  # 예측 OU 를 확산 계산과 같은 경계(edges = 1·10·15·20 OU)로 나눈다
        return bisect.bisect(model["edges"], 10 ** raw_score(model, x)) + 1
    return bisect.bisect(model["edges"], predict_prob(model, x)) + 1


PAST_H = 6        # 시간별 예보 그래프는 지금 앞뒤 6시간을 보여 준다. 지난 6시간은 그때 낸 예보(가장 늦게 낸 것)다
CALM = 0.3        # m/s. 이보다 약하면 고요(보퍼트 풍력 0)라 냄새가 흘러가지 않고 그 자리에 머문다고 본다
SENSOR_HIT = 3    # 센서 동이 이 단계 이상(10 OU, 냄새 의심)일 때만 바람 아래쪽으로 잇는다. 지도(prototype/stem.js SENSOR_HIT)와 같다
X0 = 250.0        # m. 냄새가 잡힌 센서 둘레의 기준 거리


# 바람이 한 시간 안에 좌우로 흔들리는 크기(m/s)와 쏠림이 이어지는 시간(초): [풍속 칸, σv, 시간]. AWS 846 1분 자료로 잰 값
# (data/processed/wind_meander.json, scripts/measure_wind_meander.py). 지도 prototype/stem.js MEANDER 와 같다
MEANDER = {"day": [[0.5, 0.31, 165], [1.0, 0.7, 159], [2.5, 1.25, 104], [5.0, 1.3, 90]], "night": [[0.5, 0.23, 140], [1.0, 0.46, 161], [2.5, 0.95, 162], [5.0, 0.98, 59]]}


def _sy(x: float, ws: float, night: bool) -> float:
    """바람 아래쪽 x m 에서 줄기의 옆 너비(m): Briggs 시골 식(낮 D·밤 F)에 바람의 흔들림(Taylor 1921 식)을 더한다."""
    _, sv, tl = min(MEANDER["night" if night else "day"], key=lambda m: abs(m[0] - ws))
    t = x / ws
    return math.hypot((0.04 if night else 0.08) * x / math.sqrt(1 + 0.0001 * x), sv * math.sqrt(2 * tl * (t - tl * (1 - math.exp(-t / tl)))))


def _sigma(x: float, ws: float, night: bool) -> float:
    """가우스 연기 모형의 σy·σz 곱."""
    return _sy(x, ws, night) * (0.016 * x / (1 + 0.0003 * x) if night else 0.06 * x / math.sqrt(1 + 0.0015 * x))


def carry(level: int, src: list[float], dst: list[float], wd: float, ws: float, night: bool) -> int:
    """센서(src, 단계 level)에서 냄새를 잡았을 때 바람 아래쪽 dst 의 단계. 지도의 '배출원 → 센서 → 바람 아래쪽' 줄기에서 센서 너머 부분과 같은 식이다.
    센서 자리 농도(그 단계의 아래 경계 OU)를 가우스 연기 모형으로 묽혀 같은 경계(1·10·15·20 OU)로 나눈다. 바람이 안 가는 쪽, 고요, SENSOR_HIT 아래, 2단계 아래면 0."""
    got = level_of_ou(carry_ou(level, src, dst, wd, ws, night))
    return got if got >= 2 else 0


def carry_ou(level: int, src: list[float], dst: list[float], wd: float, ws: float, night: bool) -> float:
    """carry 의 농도(OU). 잇지 않으면 0."""
    if ws < CALM or level < SENSOR_HIT:
        return 0.0
    to = math.radians(wd + 180)  # 풍향은 불어오는 쪽, 냄새는 반대쪽으로 간다
    dx, dy = dst[0] - src[0], dst[1] - src[1]
    x, y = dx * math.sin(to) + dy * math.cos(to), -dx * math.cos(to) + dy * math.sin(to)
    if x <= 0:
        return 0.0
    x = max(x, X0)  # 센서 바로 아래쪽(X0 안)은 센서 자리와 같은 단계
    sy = _sy(x, ws, night)
    ratio = _sigma(X0, ws, night) / _sigma(x, ws, night) * math.exp(-y * y / (2 * sy * sy))
    return 0.0 if ratio < 1e-9 else OU_EDGES[min(level, 5) - 2] * ratio


def damp_ratio(level: int, ou_max: float) -> float:
    """센서 동 실측(모델 단계 level)이 확산보다 낮을 때, 그 동 확산 최댓값을 단계 위 경계(1·10·15·20 OU) 안으로 묽히는 비율(≤ 1)."""
    return 1.0 if level >= 5 or ou_max <= 0 else min(1.0, OU_EDGES[max(level, 1) - 1] / ou_max)


def damp(hour: list[dict], model: dict, key: str, d: int, ws: float, own: frozenset) -> None:
    """센서 동이 확산보다 옅게 재면, 그 동을 지나 바람 아래쪽으로 가는 동(upwind 표)의 확산 농도도 같은 비율로 묽혀 단계를 낮춘다.
    배출원 쪽만 낮추고 줄기 끝은 그대로 두면 바람 아래쪽이 더 진해 보인다. 지도 fitModel 과 같은 계산(지도는 칸마다, 여기는 동마다)."""
    zo, up = model.get("zone_ou", {}).get(key), model.get("upwind", {}).get(str(d))
    if not zo or not up or ws < CALM:  # 고요하면 흘러가지 않는다
        return
    ratio = {p["zone_id"]: damp_ratio(p["base_risk"], zo.get(p["zone_id"], [0, 0])[1]) for p in hour if p["zone_id"] in own}
    for p in hour:
        r = min((ratio.get(s, 1.0) for s in up.get(p["zone_id"], [])), default=1.0)
        if r < 1 and p["zone_id"] in zo:
            p["base_risk"] = min(p["base_risk"], max(1, level_of_ou(zo[p["zone_id"]][0] * r)))
            if p.get("ou") is not None:
                p["ou"] *= r


def predict(rows: list[dict], model: dict, sensors: dict | None = None) -> list[dict]:
    """rows: 시각별 바람·날씨(snap 을 거친 것). sensors: {동: (냄새 의심 0/1, 측정 시각)}. 동네마다 시각별 단계.
    학습 모델은 학습 정답(센서)이 있는 동에만 쓴다. 센서가 없는 동은 확산 단계 그대로다(모델이 바람을 거의 안 써 그 동을 설명하지 못한다).
    센서 동이 냄새를 잡으면(SENSOR_HIT 이상) 센서 자리에서 바람 아래쪽 동으로 묽혀 잇는다(carry, 지도 줄기와 같다). 그 동 단계보다 높을 때만 올린다."""
    out, sensors, own = [], sensors or {}, sensor_zones()
    pts = {z["id"]: z.get("pts") or ([z["xy"]] if z.get("xy") else []) for z in model["zones"]}
    starts = sensor_points()
    for r in rows:
        start = len(out)
        zl = model["zone_levels"][frame_key(r["dir"], r["speed"], r["period"])]
        rain = NAN if r.get("pty") is None else float(r["pty"] > 0)
        for z in model["zones"]:
            d = zl.get(z["id"], 0)
            s = sensors.get(z["id"])
            now_v = (math.log10(max(s[3], 1e-6)) if ou_model(model) else float(s[0])) if s else NAN
            x = features(d, z["park_km"], r["ws"], r["dir"], r["tm"], r.get("ta", NAN), r.get("hm", NAN), rain, r.get("sky", NAN),
                         now_v, max(0.0, (r["tm"] - s[1]).total_seconds() / 3600) if s else NAN)
            zo = model.get("zone_ou", {}).get(frame_key(r["dir"], r["speed"], r["period"]), {}).get(z["id"])
            ou = 10 ** raw_score(model, x) if z["id"] in own and ou_model(model) else zo[0] if zo else None  # 센서 동은 학습 모델, 나머지는 동 확산 농도(95번째 백분위수)
            out.append({"zone_id": z["id"], "target_at": r["tm"], "base_risk": level_of(model if z["id"] in own else None, d, x), "ou": ou,
                        "wind_dir": r["wd"], "wind_speed": r["ws"], "dir": r["dir"], "source": model.get("zone_sources", {}).get(
                            frame_key(r["dir"], r["speed"], r["period"]), {}).get(z["id"])})
        hour = out[start:]
        damp(hour, model, frame_key(r["dir"], r["speed"], r["period"]), r["dir"], r["ws"], own)
        climb = model.get("climb", {}).get(str(r["speed"]), math.inf) if r["period"] == "night" else math.inf  # 밤공기가 못 넘는 땅 높이(m)
        for src in [p for p in hour if p["zone_id"] in own and p["base_risk"] >= SENSOR_HIT]:
            ridge = model.get("ridge", {}).get(src["zone_id"], {})
            for p in hour:
                if p is src or ridge.get(p["zone_id"], 0) > climb:  # 사이에 산이 막고 있으면 잇지 않는다
                    continue
                c = max((carry_ou(src["base_risk"], a, b, r["wd"], r["ws"], r["period"] == "night")
                         for a in starts.get(src["zone_id"], []) for b in pts.get(p["zone_id"], [])), default=0.0)
                got = level_of_ou(c) if c else 0
                if got >= 2 and got > p["base_risk"]:
                    p["base_risk"], p["ou"] = min(5, got), max(p.get("ou") or 0.0, c)
    return out


def weather_rows(now: datetime) -> list[dict]:
    """지금 실측 1칸 + 앞으로 예보. 기상청을 10분에 한 번만 부르는 live_server 캐시를 같이 쓴다."""
    obs = wind.cached("현재 바람", wind.fetch_now, now)
    fcst = wind.cached("예보", wind.fetch_fcst, now)
    ahead = [r for r in (fcst["rows"] if fcst else []) if r["tm"] > now]
    # 지금 칸은 실측 바람에 가장 가까운 예보 시각의 날씨(기온·습도·하늘·강수)를 붙인다
    weather = {k: ahead[0][k] for k in ("ta", "hm", "sky", "pty") if ahead and k in ahead[0]}
    rows = [{**weather, **obs, "tm": obs["tm"].replace(minute=0)}] if obs else []
    rows += ahead
    return snap([dict(r) for r in rows[:HOURS]])


def fetch_sensors(now: datetime) -> dict:
    """서구청 악취 센서의 가장 최근 값(3시간 안)으로 동마다 (냄새 의심 0/1, 측정 시각, 기준을 넘은 물질들, 가장 큰 OU). 센서가 있는 동만 담는다.
    물질 하나만 기준(3단계 = 10 OU 가 되는 ppm)을 넘어도 냄새 의심이다. OU 는 서구청 환산식(backend/odor_units.py)으로 바꾼 값이다. 넘은 물질 이름은 설명 에이전트가 근거로 쓴다.
    서구청 서버에 부담을 주지 않게 cached 로 10분에 한 번만 부른다. 출처: 대구광역시 서구청 대기정보시스템"""
    import time

    from scripts.fetch_odor_sensor import BASE, rows_of, session
    ref = json.loads(SENSOR_REF.read_text(encoding="utf-8"))["nodes"]
    s, token = session()
    ids = [n["id"] for n in s.post(f"{BASE}/nodes", data={"_csrf": token}, timeout=10).json() if n["id"].split(",")[-1] in ref]
    latest = {}  # 동 → (시각, 기준을 넘은 물질들, 가장 큰 OU)
    for nid in ids:
        r = s.post(f"{BASE}/chartData", timeout=10, data={"node": nid, "_csrf": token, "year": now.year, "month": now.month, "day": now.day})
        r.raise_for_status()
        for tm, node, item, _, v in rows_of(r.json(), nid):
            cut = ref[node]["cuts"].get(item)
            if cut is None or v is None or v < 0:
                continue
            t = datetime.strptime(tm, "%Y%m%d%H%M").replace(tzinfo=wind.KST)
            zid = ref[node]["zone_id"]
            old = latest.get(zid)
            over, ou = ({item} if v > cut else set()), ou_of(item, v) or 0.0
            if not old or t > old[0]:
                latest[zid] = (t, over, ou)
            elif t == old[0]:
                latest[zid] = (t, old[1] | over, max(old[2], ou))
        time.sleep(0.2)
    return {z: (int(bool(over)), t, sorted(over), ou) for z, (t, over, ou) in latest.items() if now - t <= timedelta(hours=3)}


FALLBACK_END = "바람 예보를 바탕으로 계산한 예측이에요."  # 정해진 문장의 끝. 저장된 설명을 에이전트가 썼는지 이것으로 가린다


@lru_cache(maxsize=1)
def sensor_zones() -> frozenset:
    """서구청 악취 센서가 있는 동(산업단지 둘레). 화면은 이 동들만 학습 모델 단계를 쓰고, 나머지 동은 확산 단계로 보여 준다."""
    try:
        return frozenset(v["zone_id"] for v in json.loads(SENSOR_REF.read_text(encoding="utf-8"))["nodes"].values())
    except (OSError, ValueError, KeyError):
        return frozenset()


@lru_cache(maxsize=1)
def sensor_points() -> dict:
    """동 → 그 동 센서 자리들(지도 좌표 m). 냄새를 바람 따라 옮기는 출발점이다(센서는 그 자리에서만 잰다)."""
    try:
        out = {}
        for v in json.loads(SENSOR_REF.read_text(encoding="utf-8"))["nodes"].values():
            if v.get("xy"):
                out.setdefault(v["zone_id"], []).append(v["xy"])
        return out
    except (OSError, ValueError, KeyError):
        return {}


def by_agent(e: dict | None) -> bool:
    return bool(e) and not e["reason"].endswith(FALLBACK_END)


def fallback(z: dict) -> dict:
    top = max(z["hours"], key=lambda h: h["risk"])
    action = ("창문을 닫아 두고, 외출할 때는 마스크를 챙겨 주세요." if top["risk"] >= 4 else
              "환기는 짧게 해 주세요." if top["risk"] == 3 else "환기하기 좋은 때예요.")
    s = z.get("sensor")
    if s and s["detected"]:  # 센서 근거가 있으면 바람보다 그것을 먼저 쓴다
        return {"reason": f"{s['at']}시 동네 악취 센서에서 냄새 의심 값({', '.join(s['items'])})이 잡혀 학습 모델로 {FALLBACK_END}", "action": action}
    return {"reason": f"{DIR_NAME[top['dir']]}풍 {top['ws']}m/s {FALLBACK_END}", "action": action}


def summary(z: dict, groups: list) -> dict:
    """동 하나를 LLM에 보낼 한 줄로 줄인다(Groq 무료 한도: 분당 8,000토큰)."""
    hs = z["hours"][:12]
    top = max(h["risk"] for h in hs)
    peak = [h for h in hs if h["risk"] == top]
    src = dict(zip(groups, peak[0]["source"])) if peak[0]["source"] else {}
    main = max(src, key=src.get) if src else None
    return {"zone": z["id"], "name": z["name"], "peak_risk": top, "peak_hours": [h["hour"] for h in peak][:4],
            "wind_from": DIR_NAME[peak[0]["dir"]], "wind_speed": peak[0]["ws"],
            **({"main_source": main, "source_percent": src[main]} if main else {}),
            **({"sensor": z["sensor"]} if z.get("sensor") else {})}


def action_ok(action: str, risk: int, allowed: set[str]) -> bool:
    """4단계 이상인데 환기를 권하는 글('창문을 닫고 환기하고 …')은 서로 어긋나서 버린다.
    '환기 대신'·'환기하지'·'환기는 미루고'처럼 말리는 말을 빼고도 '환기'가 남으면 권하는 글로 본다."""
    rest = re.sub(r"환기(\s*대신|하지|[는를]\s*(하지|미루|피하|나중))", "", action)
    return text_ok(action, allowed) and not (risk >= 4 and "환기" in rest)


def explain(zones: list[dict], groups: list) -> dict:
    """동마다 {reason, action}. 앞으로 12시간 단계가 3 이상인 동 중 높은 6곳만 LLM에 묻고 나머지는 정해진 문장."""
    out = {z["id"]: fallback(z) for z in zones}
    busy = sorted((z for z in zones if max(h["risk"] for h in z["hours"][:12]) >= 3),
                  key=lambda z: -max(h["risk"] for h in z["hours"][:12]))[:6]
    if not busy:
        return out
    data = {"zones": [summary(z, groups) for z in busy]}
    allowed = {str(v) for d in data["zones"] for v in (d["peak_risk"], d["wind_speed"], d.get("source_percent"), d.get("sensor", {}).get("at"),
                                                       *d["peak_hours"]) if v is not None}
    allowed |= {"1", "2", "3", "4", "5", "12"}
    ids = {z["id"] for z in busy}
    peak = {d["zone"]: d["peak_risk"] for d in data["zones"]}
    task = ('동네마다 앞으로 12시간 중 악취 위험이 가장 높은 단계(peak_risk, 1~5, 예측)와 그 시각(peak_hours), 그때 바람, 가장 큰 배출원 종류가 주어진다. '
            '동네마다 왜 그 시간에 냄새가 심할 것으로 보이는지(reason, 한 문장)와 주민이 할 행동(action: 창문·환기·외출·마스크 중, 한 문장)을 쓴다. '
            'peak_risk가 4 이상이면 환기하라고 쓰지 말고 창문을 닫아 두라고 쓴다. '
            '배출원은 main_source 이름만 쓰고 "때문"이라고 단정하지 말고 "쪽에서 바람이 불어올 것으로 보여요"처럼 쓴다. '
            'sensor가 있으면 그 동의 악취 센서(간이 측정) 결과다: detected가 true면 reason은 바람이 아니라 '
            '"at시에 동네 악취 센서에서 냄새 의심 값(items)이 잡혀서"를 근거로 쓰고, 바람이 냄새를 몰고 온다고 쓰지 않는다. '
            '답: {"zones":[{"zone":"동 코드","reason":"...","action":"..."}]}')

    def check(a):
        got = {z["zone"]: z for z in a["zones"] if z["zone"] in ids}
        return len(got) == len(ids) and all(text_ok(z["reason"], allowed) and action_ok(z["action"], peak[k], allowed)
                                            for k, z in got.items())
    answer = ask_json(task, data, check)
    for z in (answer or {}).get("zones", []):
        if z["zone"] in ids:
            out[z["zone"]] = {"reason": z["reason"].strip(), "action": z["action"].strip()}
    return out


def refresh(now: datetime) -> None:
    model, rows = load_model(), weather_rows(now)
    if not model or not rows:
        return
    db = get_db()
    sensors = wind.cached("악취 센서", fetch_sensors, now) if "sensor_now" in model.get("features", []) else None
    preds = predict(rows, model, sensors)
    own = sensor_zones()
    db.table("forecasts").insert([{"zone_id": p["zone_id"], "target_at": p["target_at"].isoformat(), "issued_at": now.isoformat(),
                                   "base_risk": p["base_risk"], "risk": p["base_risk"], "ou": None if p.get("ou") is None else round(p["ou"], 3), "wind_dir": p["wind_dir"],
                                   "wind_speed": p["wind_speed"]} for p in preds]).execute()
    try:
        reapply(db, now)  # 30분 안의 제보는 새 예보에도 남긴다
    except Exception:
        pass  # 제보 쪽 오류로 예보가 멈추지 않게 한다(예보가 먼저다)
    names = {z["id"]: z["name"] for z in db.table("zones").select("id,name").execute().data}
    zones = [{"id": zid, "name": names.get(zid, zid), "hours": [
        {"hour": p["target_at"].hour, "risk": p["base_risk"], "dir": p["dir"], "ws": p["wind_speed"], "source": p["source"]}
        for p in preds if p["zone_id"] == zid]} | ({"sensor": {"detected": bool(sensors[zid][0]), "at": sensors[zid][1].hour,
                                                              "items": sensors[zid][2]}} if zid in own and sensors and zid in sensors else {})
        for zid in names if any(p["zone_id"] == zid for p in preds)]
    texts = explain(zones, model.get("groups", []))
    db.table("explanations").upsert([{"zone_id": zid, **t, "why_changed": None, "created_at": now.isoformat()}
                                     for zid, t in texts.items()]).execute()


def latest_issued() -> datetime | None:
    rows = get_db().table("forecasts").select("issued_at").order("issued_at", desc=True).limit(1).execute().data
    return datetime.fromisoformat(rows[0]["issued_at"]) if rows else None


DAY_SPAN = 3  # 일별 예보: 오늘 앞뒤로 보여 줄 날 수. 단기예보가 사흘 뒤까지 나온다


def daily_tops(preds: list[dict], stored: list[dict], now: datetime) -> list[dict]:
    """날짜(한국 시간)마다 가장 높은 단계와 그 시각. preds: [{target_at, base_risk}]. stored: 이미 낸 예보 [{target_at(글), risk}].
    같은 시각은 stored 가 이긴다(시간별 막대·관측 이력과 같은 값, 제보 반영 포함). 자료가 없는 날은 risk=None."""
    hours = {p["target_at"].astimezone(wind.KST): p["base_risk"] for p in preds}
    hours.update({datetime.fromisoformat(s["target_at"]).astimezone(wind.KST): s["risk"] for s in stored})
    out = []
    for i in range(-DAY_SPAN, DAY_SPAN + 1):
        day = (now + timedelta(days=i)).date()
        top = max(((r, -t.hour) for t, r in hours.items() if t.date() == day), default=None)  # 같은 단계면 이른 시각
        out.append({"date": day.isoformat(), "offset": i, "risk": top[0] if top else None, "hour": -top[1] if top else None})
    return out


@router.get("/forecast/daily")
def forecast_daily(response: Response, zone: str = Query(pattern=r"^\d{8}$")):
    """한 동의 일별 단계(예측): 지난 3일(대구 관측소 실측 바람) · 오늘 · 앞으로 3일(단기예보). 로그인 없이 볼 수 있다."""
    model = load_model()
    here = [z for z in (model or {}).get("zones", []) if z["id"] == zone]
    if not here:
        raise HTTPException(404, "예보하는 동네가 아니에요.")
    now = datetime.now(wind.KST).replace(second=0, microsecond=0)
    start = now.replace(hour=0, minute=0) - timedelta(days=DAY_SPAN)
    past = wind.cached("지난 3일 바람", lambda t: wind.fetch_past(t, DAY_SPAN * 24 + t.hour), now, 600) or []
    obs, fcst = wind.cached("현재 바람", wind.fetch_now, now), wind.cached("예보", wind.fetch_fcst, now)
    rows = [r for r in past if r["tm"] < now.replace(minute=0)] + ([{**obs, "tm": obs["tm"].replace(minute=0)}] if obs else [])
    rows += [r for r in (fcst["rows"] if fcst else []) if r["tm"] > now]
    preds = predict(snap([dict(r) for r in rows]), {**model, "zones": here})
    stored = (get_db().table("latest_forecasts").select("target_at,risk").eq("zone_id", zone).gte("target_at", start.isoformat())
              .lt("target_at", (start + timedelta(days=2 * DAY_SPAN + 1)).isoformat()).execute().data)
    response.headers["Cache-Control"] = "public, max-age=0, s-maxage=600"
    return {"zone_id": zone, "kind": "예측", "days": daily_tops(preds, stored, now)}


@router.get("/forecast")
def forecast():
    """동네별 앞으로 20시간 위험 단계(예측)와 이유. 로그인 없이 볼 수 있다. 사업장 이름은 없다."""
    now = datetime.now(wind.KST).replace(second=0, microsecond=0)
    last = latest_issued()
    if not last or now - last >= REFRESH:
        try:
            refresh(now)
        except Exception:  # 새로 만들지 못해도 저장된 예보가 있으면 그것을 준다
            if not last:
                raise
            log.exception("예보를 새로 만들지 못해 저장된 예보를 줘요")
    db = get_db()
    cols = "zone_id,target_at,risk,base_risk,adjusted_at,wind_dir,wind_speed,is_virtual"
    q = lambda c: pages(db.table("latest_forecasts").select(c).gte("target_at", (now - timedelta(hours=PAST_H + 1)).isoformat())  # noqa: E731
                        .order("target_at").order("zone_id"))
    try:
        rows = q(cols + ",ou")
    except Exception:  # ou 칸 마이그레이션(20261214110000) 전 DB
        rows = q(cols)
    cut = (now - timedelta(hours=1)).isoformat()
    texts = {e["zone_id"]: e for e in db.table("explanations").select("zone_id,reason,action,why_changed").execute().data}
    model = load_model() or {}
    zones, past = {}, {}
    for r in rows:  # 지난 시간(그래프 왼쪽)은 hours 와 따로 담는다. hours 를 쓰는 다른 화면이 그대로 돌게
        (zones if datetime.fromisoformat(r["target_at"]) >= datetime.fromisoformat(cut) else past).setdefault(r["zone_id"], []).append(r)
    return {"issued_at": (latest_issued() or now).isoformat(), "kind": "예측", "label": model.get("label", "확산 계산 단계(학습 모델 없음)"),
            "report_spots": spots(db, now),
            "zones": [{"zone_id": zid, "sensor": zid in sensor_zones(), "sensor_xy": sensor_points().get(zid, []), "hours": hs, "past": past.get(zid, []), "explanation": texts.get(zid), "by_agent": by_agent(texts.get(zid))} for zid, hs in zones.items()]}
