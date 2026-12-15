"""숨길 3D 화면을 로컬에서 열고, 기상청 현재 바람과 예보를 연결한다.

실행: .venv/bin/python scripts/live_server.py   → http://localhost:8765
필요: .env 의 KMA_AWS_KEY(기상청 API허브 'AWS 매분자료'), DATA_GO_KR_KEY(공공데이터포털 '단기예보')

- 지금: AWS 846(대구서구) 10분 평균 실측. 앞으로: 단기예보 격자 88,91(염색산단).
- 지난 9시간: 종관 143(대구) 시간자료 실측. AWS 매분자료는 최근 3시간쯤만 받아져서 지난 시간은 대구 관측소 값을 쓴다.
- 확산은 다시 계산하지 않는다. prototype/data/data.js 에 미리 계산된 8방위 × 4풍속 중 가장 가까운 것을 화면이 고른다.
- 기상청은 10분에 한 번만 부른다. 실패하면 마지막으로 받은 값을 그 시각과 함께 보여 준다.
- 키는 이 서버에만 있고 화면으로 보내지 않는다.

shortcut: 내 컴퓨터에서만 열리는 시험용 서버다. 배포할 때는 팀이 정한 백엔드로 옮긴다.
"""
import json
import os
import threading
from concurrent.futures import ThreadPoolExecutor
import time
from datetime import datetime, timedelta, timezone
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote

import requests
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
PORT = 8765
# odor_model_v1.py 와 같은 값. 그 파일을 불러오면 지도 계산까지 시작돼 옮겨 적었다. 한쪽을 바꾸면 같이 바꾼다.
DIRS = [0, 45, 90, 135, 180, 225, 270, 315]
SPEEDS = [0.5, 1.0, 2.5, 5.0]


def period_of(hour: int) -> str:
    return "day" if 8 <= hour <= 16 else "night"


KST = timezone(timedelta(hours=9))
AWS_URL = "https://apihub.kma.go.kr/api/typ01/cgi-bin/url/nph-aws2_min"
FCST_URL = "https://apis.data.go.kr/1360000/VilageFcstInfoService_2.0/getVilageFcst"
ASOS_URL = "https://apihub.kma.go.kr/api/typ01/url/kma_sfctm3.php"  # 종관 시간자료(같은 API허브 키)
PAST_HOURS = 9  # 화면 막대에서 지금 앞에 보여 줄 지난 시간 수


def parse_aws(text: str) -> dict:
    """매분자료에서 값이 있는 마지막 시각의 10분 평균 바람. 아직 안 들어온 시각은 -99.9 다.
    비 양도 있으면 함께 준다: rn15 지난 15분, rn 지난 60분 강수량(mm, 칸 RN-15m·RN-60m). 값이 없으면(-99.9) 넣지 않는다."""
    for line in reversed(text.splitlines()):
        f = line.split()
        if len(f) > 8 and f[0].isdigit() and f[1] == "846" and 0 <= float(f[6]) <= 360 and 0 <= float(f[7]) < 90:
            rain = {n: float(f[i]) for i, n in ((10, "rn15"), (11, "rn")) if len(f) > i and 0 <= float(f[i]) < 500}
            return {"tm": datetime.strptime(f[0], "%Y%m%d%H%M").replace(tzinfo=KST), "wd": float(f[6]), "ws": float(f[7]), **rain}
    raise ValueError("AWS 값 없음")


def amount(text: str) -> float | None:
    """단기예보 1시간 강수량(PCP, mm)·신적설(SNO, cm) 글자를 숫자로.
    '강수없음'·'적설없음'은 0, '1mm 미만'·'1cm 미만'은 0.5(범주의 가운데로 잡은 가정값), '30.0~50.0mm'는 가운데 40, '50.0mm 이상'은 50.
    읽을 수 없는 글자는 None(자료 없음)."""
    t = str(text).strip().replace("mm", "").replace("cm", "").strip()
    if t in ("강수없음", "적설없음"):
        return 0.0
    try:
        if t.endswith("미만"):
            return float(t[:-2]) / 2
        if t.endswith("이상"):
            return float(t[:-2])
        if "~" in t:
            a, b = t.split("~")
            return (float(a) + float(b)) / 2
        return max(0.0, float(t))
    except ValueError:
        return None


def parse_asos(text: str) -> list[dict]:
    """종관 시간자료에서 정각마다의 바람. 풍향은 36방위(10도 단위)라 도(°)로 바꾼다. 값이 없는 줄(-9)은 뺀다."""
    rows = []
    for line in text.splitlines():
        f = line.split()
        if len(f) > 3 and len(f[0]) == 12 and f[0].isdigit() and f[1] == "143" and 0 <= float(f[2]) <= 36 and 0 <= float(f[3]) < 90:
            rows.append({"tm": datetime.strptime(f[0], "%Y%m%d%H%M").replace(tzinfo=KST), "wd": float(f[2]) * 10 % 360, "ws": float(f[3])})
    return rows


def parse_fcst(items: list[dict]) -> list[dict]:
    by = {}
    for i in items:
        if i["category"] in ("VEC", "WSD", "SKY", "PTY", "TMP", "REH"):  # 바람 + 하늘 상태(1 맑음, 3 구름 많음, 4 흐림)·강수 형태(0 없음, 1 비, 2 비/눈, 3 눈, 4 소나기)·기온·습도
            by.setdefault(i["fcstDate"] + i["fcstTime"], {})[i["category"]] = float(i["fcstValue"])
        elif i["category"] in ("PCP", "SNO") and amount(i["fcstValue"]) is not None:  # 1시간 강수량(mm)·신적설(cm): 지도에 내리는 비·눈의 양과 빠르기
            by.setdefault(i["fcstDate"] + i["fcstTime"], {})[i["category"]] = amount(i["fcstValue"])
    rows = [{"tm": datetime.strptime(k, "%Y%m%d%H%M").replace(tzinfo=KST), "wd": v["VEC"], "ws": v["WSD"],
             **{n: int(v[c]) for c, n in (("SKY", "sky"), ("PTY", "pty")) if c in v},  # 하늘·강수는 화면 배경 색과 학습 모델 입력에 쓴다
             **{n: v[c] for c, n in (("TMP", "ta"), ("REH", "hm")) if c in v},  # 기온(℃)·습도(%)는 학습 모델 입력
             **{n: v[c] for c, n in (("PCP", "pcp"), ("SNO", "sno")) if c in v}}  # 1시간 강수량(mm)·신적설(cm)은 지도 날씨 연출
            for k, v in sorted(by.items()) if "VEC" in v and "WSD" in v and 0 <= v["VEC"] <= 360 and 0 <= v["WSD"] < 90]
    if not rows:
        raise ValueError("예보 값 없음")
    return rows


def base_time(now: datetime) -> datetime:
    """가장 최근 단기예보 발표 시각(2, 5, 8 … 23시). 발표 후 약 10분 뒤부터 받을 수 있어 15분을 뺀다."""
    b = now - timedelta(minutes=15)
    return (b - timedelta(hours=(b.hour - 2) % 3)).replace(minute=0, second=0, microsecond=0)


WAIT = 6  # 기상청이 응답 없이 멈출 때 기다리는 초. 화면 로딩 가림막(8초)보다 짧아야 실측이 가림막 안에서 준비된다


def fetch_now(now: datetime) -> dict:
    r = requests.get(AWS_URL, timeout=WAIT, params={"tm1": f"{now - timedelta(minutes=20):%Y%m%d%H%M}", "tm2": f"{now:%Y%m%d%H%M}",
                                                  "stn": 846, "disp": 0, "help": 0, "authKey": os.environ["KMA_AWS_KEY"]})
    r.raise_for_status()
    return parse_aws(r.text)


def fetch_fcst(now: datetime) -> dict:
    b = base_time(now)
    r = requests.get(FCST_URL, timeout=WAIT, params={"serviceKey": unquote(os.environ["DATA_GO_KR_KEY"]), "dataType": "JSON", "numOfRows": 1000,
                                                   "pageNo": 1, "base_date": f"{b:%Y%m%d}", "base_time": f"{b:%H%M}", "nx": 88, "ny": 91})
    r.raise_for_status()
    return {"base": b, "rows": parse_fcst(r.json()["response"]["body"]["items"]["item"])}


def fetch_past(now: datetime, hours: int = PAST_HOURS) -> list[dict]:
    h = now.replace(minute=0, second=0, microsecond=0)
    # 지난 바람은 없어도 화면이 돌아가니 오래 기다리지 않는다(이 API가 응답 없이 멈추면 /wind.json 전체가 늦어져 로딩 화면이 먼저 걷혔다)
    r = requests.get(ASOS_URL, timeout=4, params={"tm1": f"{h - timedelta(hours=hours):%Y%m%d%H%M}", "tm2": f"{h:%Y%m%d%H%M}",
                                                   "stn": 143, "help": 0, "authKey": os.environ["KMA_AWS_KEY"]})
    r.raise_for_status()
    return parse_asos(r.text)


def past_rows(now: datetime, past: list[dict] | None) -> list[dict]:
    """지난 시간 칸: 지금 시(hour)보다 앞선 정각만, 가까운 PAST_HOURS 개를 오래된 것부터."""
    h = now.replace(minute=0, second=0, microsecond=0)
    rows = sorted((r for r in past or [] if h - timedelta(hours=PAST_HOURS) <= r["tm"] < h), key=lambda r: r["tm"])
    out, prev = [], 315
    for r in rows:
        if r["ws"] >= 0.3:  # build 와 같은 기준: 바람이 거의 없으면 직전 풍향을 잇는다
            prev = DIRS[int(((r["wd"] + 22.5) % 360) // 45)]
        day = {0: "오늘", -1: "어제"}.get((r["tm"].date() - now.date()).days, f"{r['tm'].month}/{r['tm'].day}")
        out.append({"hour": r["tm"].hour, "dir": prev, "speed": min(SPEEDS, key=lambda v: abs(v - r["ws"])), "period": period_of(r["tm"].hour),
                    "kind": "past", "ws": r["ws"], "label": f"{day} {r['tm'].hour}시"})
    return out


def build(now: datetime, obs: dict | None, fcst: dict | None, past: list[dict] | None = None) -> dict:
    """화면 시간표: 첫 칸은 실측, 나머지는 다음 정각부터의 예보. 모두 20칸. 지난 시간(past)은 시간표와 따로 준다."""
    # 실측(AWS)에는 하늘 상태가 없어, 지금 칸의 날씨는 가장 가까운 앞 시각의 예보 값을 빌린다(화면에도 '예보'라고 적는다)
    # 비 양은 지금 칸만 관측소 실측(지난 60분 강수량 rn)을 쓰고, 예보 강수량(pcp·sno)은 빌리지 않는다
    wx = next(({k: r[k] for k in ("sky", "pty") if k in r} for r in (fcst["rows"] if fcst else []) if r["tm"] > now), {})
    rows = [{**obs, **wx, "kind": "obs"}] if obs else []
    rows += [{**r, "kind": "fcst"} for r in (fcst["rows"] if fcst else []) if r["tm"] > now][:20 - len(rows)]
    out, prev = [], 315
    for r in rows:
        if r["ws"] >= 0.3:  # 바람이 거의 없으면 풍향이 의미 없어 직전 풍향을 잇는다(odor_model_v1.real_night 와 같은 기준)
            prev = DIRS[int(((r["wd"] + 22.5) % 360) // 45)]
        day = {0: "오늘", 1: "내일"}.get((r["tm"].date() - now.date()).days, f"{r['tm'].month}/{r['tm'].day}")
        out.append({"hour": r["tm"].hour, "dir": prev, "speed": min(SPEEDS, key=lambda v: abs(v - r["ws"])), "period": period_of(r["tm"].hour),
                    "kind": r["kind"], "ws": r["ws"], **{k: r[k] for k in ("sky", "pty", "pcp", "sno", "rn", "rn15") if k in r}, "label": f"{day} {r['tm']:%H:%M}" if r["kind"] == "obs" else f"{day} {r['tm'].hour}시"})
    return {"timeline": out, "past": past_rows(now, past), "stale": not obs or not fcst or now - obs["tm"] > timedelta(minutes=30) or now - fcst["base"] > timedelta(hours=4),
            "obsAt": f"{obs['tm']:%m/%d %H:%M}" if obs else None, "fcstBase": f"{fcst['base']:%m/%d %H}시" if fcst else None}


_cache, _tried, _lock = {}, {}, threading.Lock()


def cached(name: str, fetch, now: datetime, retry: int = 60):
    """10분에 한 번(실패하면 retry 초 뒤 다시) 부르고, 실패하면 마지막 값을 돌려준다."""
    if time.monotonic() >= _tried.get(name, 0):
        try:
            _cache[name] = fetch(now)
            _tried[name] = time.monotonic() + 540  # 화면이 10분마다 물으므로 조금 짧게 둔다
        except Exception as e:  # 오류 문구에 키가 든 주소가 있을 수 있어 종류만 남긴다
            print(f"{name} 받기 실패: {type(e).__name__}", flush=True)
            _tried[name] = time.monotonic() + retry
    return _cache.get(name)


def latest(now: datetime) -> dict:
    """화면에 줄 바람 시간표. 실측(AWS)·예보·지난 바람을 동시에 받아, 가장 느린 쪽만큼만 기다린다(차례로 받으면 그만큼 더 걸렸다)."""
    with _lock, ThreadPoolExecutor(3) as pool:
        obs = pool.submit(cached, "현재 바람", fetch_now, now)
        fcst = pool.submit(cached, "예보", fetch_fcst, now)
        past = pool.submit(cached, "지난 바람", fetch_past, now, 600)  # 실패하면 10분 동안 다시 묻지 않는다
        return build(now, obs.result(), fcst.result(), past.result())


class Handler(SimpleHTTPRequestHandler):
    def do_GET(self):
        if self.path.split("?")[0] != "/wind.json":
            return super().do_GET()
        now = datetime.now(KST)
        data = latest(now)
        body = json.dumps(data, ensure_ascii=False).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


def check() -> None:
    at = lambda s: datetime.strptime(s, "%Y%m%d%H%M").replace(tzinfo=KST)
    assert base_time(at("202612081614")) == at("202612081400")
    assert base_time(at("202612081714")) == at("202612081400") and base_time(at("202612081715")) == at("202612081700")
    assert base_time(at("202612090100")) == at("202612082300")
    good = "202612081617 846 312.7 3.1 333.6 3.9 301.8 2.6 11.8"
    o = parse_aws(good + "\n202612081618 846" + " -99.9" * 7 + "\n#7777END")
    assert (o["wd"], o["ws"], o["tm"]) == (301.8, 2.6, at("202612081617"))
    f = {"base": at("202612081400"), "rows": [{"tm": at("202612081600"), "wd": 0, "ws": 2}, {"tm": at("202612081700"), "wd": 350, "ws": 1.3},
                                              {"tm": at("202612090000"), "wd": 90, "ws": 0.2}]}
    t = build(at("202612081618"), o, f)
    assert [(x["label"], x["dir"], x["speed"], x["period"]) for x in t["timeline"]] == [
        ("오늘 16:17", 315, 2.5, "day"), ("오늘 17시", 0, 1.0, "night"), ("내일 0시", 0, 1.0, "night")]
    assert not t["stale"] and build(at("202612081700"), o, f)["stale"] and build(at("202612081618"), None, None)["timeline"] == []


if __name__ == "__main__":
    check()
    load_dotenv(ROOT / ".env")
    miss = [k for k in ("KMA_AWS_KEY", "DATA_GO_KR_KEY") if not os.getenv(k)]
    if miss:
        raise SystemExit(f".env 에 {', '.join(miss)} 가 없습니다.")
    print(f"http://localhost:{PORT} 에서 열어요. 끄려면 Ctrl+C", flush=True)
    ThreadingHTTPServer(("127.0.0.1", PORT), partial(Handler, directory=ROOT / "prototype")).serve_forever()
