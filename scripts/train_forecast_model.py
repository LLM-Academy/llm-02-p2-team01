"""악취 예측 학습 모델 (LightGBM). 내 컴퓨터에서만 실행한다.

실행: python -X utf8 scripts/train_forecast_model.py
필요: data/raw/odor_sensor/hourly/*.csv (scripts/fetch_odor_sensor.py), data/raw/wind_year/aws_846_*.csv,
      prototype/data/data.js (scripts/odor_model_v1.py 가 만든 확산 결과)
결과: backend/forecast_model.json — 서버가 lightgbm 없이 읽는 모델(나무 목록)과 동네 입력값

무엇을 배우나
- 정답: 악취 센서 20곳의 시간별 값을 서구청 환산식으로 희석배수(OU)로 바꾼 값(물질 셋 중 가장 큰 값, backend/odor_units.py).
  모델은 log10(OU)를 바로 예측하고, 확산 계산과 같은 경계(1·10·15·20 OU, 최소감지·악취방지법 배출허용기준)로 1~5단계를 정한다.
  확률을 단계로 나누는 가정 경계는 쓰지 않는다. 센서는 공인 측정이 아닌 간이 측정이라 참고용 정답이다.
- 입력: 그 시각 846 관측소 바람으로 고른 확산 단계(그 위치), 염색산단까지 거리, 풍속, 풍향, 시각, 달,
  기온·습도·비·하늘(ASOS 143 대구, 서버에서는 기상청 단기예보), 센서의 최근 값(log10 OU)과 그때부터 몇 시간 뒤인지(lead_h).
  확산은 다시 계산하지 않고 data.js 에 미리 계산된 8방위 × 4풍속 × 낮·밤 결과에서 고른다(서버와 같은 방법).
- 센서 입력: 표본마다 앞 시간(LEADS 중 하나)의 같은 센서 값(log10 OU)을 넣는다. 서버는 예보 시각마다 "마지막 센서 값에서 몇 시간 뒤"를 넣는다.
  센서가 없는 동도 예측해야 해서 표본의 DROP 만큼은 센서 입력을 비워(NaN) 학습한다.
- 자료: 저장소에 올린 1년치에 매일 모은 날을 더한다(.github/workflows/train.yml 이 매일 모으고 다시 학습한다).
- 평가: 마지막 2달을 떼어 시험한다. 센서 없이, 센서 1·3·6·12시간 전 값으로 나눠 보고, 확산 단계만으로 맞힌 것과 비교한다.
  운영 채점과 같은 기준(EVENT 단계 이상 = 냄새 예보)의 적중률·헛경보율과 단계 오차(예보 단계 - 실제 단계)를 내고, '그대로 예측'(그 시간 전 센서 단계)과 비교한다.

shortcut: 센서 위치는 주변 3×3칸(120m) 최댓값, 동네는 data.js 의 동 단계(동 안 95백분위)를 쓴다.
  둘의 뜻이 조금 다르다. 동마다 센서가 생기거나 민원 원자료가 오면 동 단위 정답으로 다시 학습한다.
"""
import base64
import csv
import json
import math
import sys
from datetime import datetime, timedelta
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from backend.forecast import FEATURES, features, frame_key, snap  # noqa: E402  서버와 같은 입력 만들기
from backend.odor_units import OU_EDGES, level_of_ou, ou_of  # noqa: E402  확산 계산과 같은 단위·경계
from backend.verify import EVENT, level_errors, table  # noqa: E402  운영 채점(예측 검증)과 같은 적중률·헛경보율·단계 오차
from scripts import geo_local as G  # noqa: E402
from scripts.live_server import DIRS, SPEEDS  # noqa: E402

OUT = ROOT / "backend" / "forecast_model.json"
ITEMS = ("NH₃", "H₂S", "TVOC")
TEST_DAYS = 61
LEADS = (1, 2, 3, 4, 6, 9, 12, 18)  # 센서 값에서 몇 시간 뒤를 예측하나(서버 예보는 20시간까지)
DROP = 0.3  # 센서 입력을 비우는 표본 비율(센서 없는 동)


def load_weather() -> dict:
    """{시각: (기온, 습도, 비 0/1, 하늘 1·3·4)} ASOS 143(대구) 시간 자료."""
    from backend.forecast import sky_of_cloud
    out = {}
    for path in sorted((ROOT / "data" / "raw").glob("asos_143_*.csv")):
        with open(path, encoding="utf-8-sig") as f:
            for r in csv.DictReader(f):
                num = lambda k: float(r[k]) if r[k] else math.nan  # noqa: E731
                out[datetime.strptime(r["tm"], "%Y-%m-%d %H:%M")] = (num("ta"), num("hm"), float(bool(r["rn"]) and float(r["rn"]) > 0),
                                                                     sky_of_cloud(num("dc10Tca")))
    return out


def load_data_js() -> dict:
    s = (ROOT / "prototype" / "data" / "data.js").read_text(encoding="utf-8")
    return json.loads(s[s.index("{"):s.rindex("}") + 1])


def unrle(s: str, nx: int, ny: int | None = None) -> np.ndarray:
    """data.js 의 단계 묶음 → (행 ny, 열 nx) 격자. 행 0 = 남쪽."""
    out = []
    for part in s.split(","):
        out += [int(part[0])] * int(part[1:], 36)
    return np.array(out, np.uint8).reshape(ny or nx, nx)


def grid_of(meta: dict) -> tuple[float, float, int, int, float]:
    """data.js 화면 격자 (서 끝 x0, 남 끝 y0, 열 수 nx, 행 수 ny, 칸 크기 res).
    2026-12-13 범위를 직사각형으로 넓힌 뒤로는 x0·y0·nx·ny 를 적는다. 그 전 정사각형 자료(L, n, 가운데 = 원점)도 읽는다."""
    if "nx" in meta:
        return meta["x0"], meta["y0"], meta["nx"], meta["ny"], meta["res"]
    return -meta["L"] / 2, -meta["L"] / 2, meta["n"], meta["n"], meta["res"]


def cell_of(x: float, y: float, grid: tuple) -> tuple[int, int] | None:
    """지도 좌표 → 격자 칸 (열 ix, 행 iy). 둘레 3×3칸을 읽을 수 있게 가장자리 한 칸 안쪽만 돌려주고, 밖이면 None."""
    x0, y0, nx, ny, res = grid
    ix, iy = int((x - x0) // res), int((y - y0) // res)
    return (ix, iy) if 1 <= ix < nx - 1 and 1 <= iy < ny - 1 else None


REACH_M = 5000  # 확산 계산이 입자를 따라가는 거리(odor_model_v1.simulate: 5,000m 를 갈 때까지)


def damp_tables(data: dict, keys: list[str], nearby: list[dict]) -> tuple[dict, dict]:
    """센서 동 실측으로 확산 줄기를 묽힐 때 서버가 쓰는 표(backend/forecast.py damp, 지도 prototype/index.html fitModel 과 같은 계산).
    zone_ou[조건][동] = [동 안 확산 농도(OU) 95번째 백분위수, 최댓값]. 구청 시뮬레이션 자료(sim.js, 예보와 같은 b1_t1)의 배출원별 농도 합이다.
    upwind[풍향][동] = 그 동 칸의 절반 이상에서 바람 위쪽으로 REACH_M 안에 지나가는 센서 동들(냄새가 그 동을 지나온다)."""
    from backend.forecast import sensor_zones
    from scripts.rezone_backend_refs import cells_of
    s = (ROOT / "prototype" / "data" / "sim.js").read_text(encoding="utf-8")
    S = json.loads(s[s.index("{"):s.rindex("}") + 1])
    m = S["meta"]
    nx, ny, res, n = m["nx"], m["ny"], m["res"], m["nx"] * m["ny"]
    zg = np.concatenate([np.full(int(c), int(v)) for v, c in (t.split(":") for t in S["zoneGrid"].split(","))])
    cells = {zid: np.flatnonzero(zg == i) for i, zid in enumerate(S["zones"])}
    cells.update({d["id"]: cells_of(d["cells"]) for d in nearby if d["cells"] and d["id"] not in cells})
    sens = [z for z in S["zones"] if z in sensor_zones()]

    def ou(k: str) -> np.ndarray:  # public-sim.html dec 와 같다: [건너뛸 칸, 이어진 칸, 값…], 값 = log10 눈금
        a = np.zeros(n)
        for b in S["fields"][k.removesuffix("_b1_t1")]:
            u = np.frombuffer(base64.b64decode(b), "<u2")
            i = p = 0
            while i < u.size:
                p += int(u[i]); c = int(u[i + 1]); i += 2
                a[p:p + c] += 10 ** ((u[i:i + c].astype(np.int64) - 1) / m["scale"] + m["lmin"])
                p += c; i += c
        return a
    zone_ou = {}
    for k in keys:
        f = ou(k)
        zone_ou[k] = {z: [round(float(np.percentile(f[c], 95)), 3), round(float(f[c].max()), 3)] for z, c in cells.items() if c.size}
    grid = zg.reshape(ny, nx)
    upwind = {}
    for d in DIRS:
        hit = {z: np.zeros((ny, nx), bool) for z in sens}
        for step in range(int(REACH_M / res) + 1):  # 칸에서 바람이 불어오는 쪽으로 한 칸씩
            dc, dr = round(step * math.sin(math.radians(d))), round(step * math.cos(math.radians(d)))  # 행 0 = 남쪽
            sh = np.full((ny, nx), 255)
            sh[max(0, -dr):ny - max(0, dr), max(0, -dc):nx - max(0, dc)] = grid[max(0, dr):ny + min(0, dr), max(0, dc):nx + min(0, dc)]
            for z in sens:
                hit[z] |= sh == S["zones"].index(z)
        upwind[str(d)] = {p: [z for z in sens if z != p and hit[z].ravel()[c].mean() >= 0.5]
                          for p, c in cells.items() if c.size and p not in sens}
        upwind[str(d)] = {p: v for p, v in upwind[str(d)].items() if v}
    return zone_ou, upwind


def ridges(data: dict, zones: list[dict]) -> dict:
    """{센서 동: {동: 땅 높이 m}}: 센서에서 그 동까지 곧게 갈 때 넘어야 하는 가장 높은 땅(점이 여럿이면 가장 낮은 길).
    밤에 공기가 못 넘는 높이(data.js meta.climb)보다 높으면 서버가 냄새를 잇지 않는다(backend/forecast.py predict, 지도 stem.js hillOpen 과 같다)."""
    from backend.forecast import sensor_points
    x0, y0, nx, ny, res = grid_of(data["meta"])
    Z = np.array(data["terrain"], float).reshape(ny, nx)

    def top(a, b) -> float:
        n = int(math.hypot(b[0] - a[0], b[1] - a[1]) / res) + 2
        x, y = np.linspace(a[0], b[0], n), np.linspace(a[1], b[1], n)
        return float(Z[np.clip(((y - y0) // res).astype(int), 0, ny - 1), np.clip(((x - x0) // res).astype(int), 0, nx - 1)].max())
    pts = {z["id"]: z.get("pts") or ([z["xy"]] if z.get("xy") else []) for z in zones}
    return {s: {z: round(min(top(a, b) for a in ps for b in q), 1) for z, q in pts.items() if q and z != s} for s, ps in sensor_points().items() if ps}


def parse_tm(t: str) -> datetime:
    return datetime.strptime(t, "%Y%m%d%H%M") if t[:8].isdigit() and len(t) == 12 else datetime.strptime(t[:16], "%Y-%m-%d %H:%M")


def load_wind() -> list[dict]:
    """846 바람. 저장소의 1년치(wind_year/)에 매일 모은 것(data/raw/aws_846_*.csv, scripts/fetch_aws.py)을 더한다. 같은 시각은 하나만."""
    rows = {}
    raw = ROOT / "data" / "raw"
    for path in sorted((raw / "wind_year").glob("aws_846_*.csv")) + sorted(raw.glob("aws_846_*.csv")):
        with open(path, encoding="utf-8-sig") as f:
            for r in csv.DictReader(f):
                try:
                    wd, ws = float(r["wd"]), float(r["ws"])
                except ValueError:
                    continue
                if 0 <= wd <= 360 and 0 <= ws < 90:
                    tm = parse_tm(r["tm"])
                    rows[tm] = {"tm": tm, "wd": wd, "ws": ws}
    return snap(sorted(rows.values(), key=lambda r: r["tm"]))


def load_bad() -> dict:
    """{(node, 'YYYYMMDD'): 빼야 할 물질들}. 서구청 점검·교정 기록에서 옮긴 기간표(1216_bad_periods.csv)다.
    점검한 날은 표준가스를 넣어 값이 튀고, 고장 난 센서는 바로 앞 정상 점검일부터 고친 날까지 믿을 수 없다.
    값의 98%를 정하는 H₂S 가 고장이면 나머지 물질만으로는 냄새가 낮게 나오니 그 기간은 전체를 뺀다."""
    bad = {}
    with open(ROOT / "data" / "raw" / "odor_sensor" / "1216_bad_periods.csv", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            day, end = datetime.fromisoformat(r["from"]), datetime.fromisoformat(r["to"])
            while day <= end:
                bad.setdefault((r["node"], f"{day:%Y%m%d}"), set()).update(ITEMS if r["item"] == "전체" else (r["item"],))
                day += timedelta(days=1)
    return bad


def load_values() -> dict:
    """{(node, item): [(tm 'YYYYMMDDHHMM', 값)]}. 저장소에 올린 1년치(.csv.gz)에 매일 모은 하루 파일(hourly/, scripts/fetch_odor_sensor.py)을 더한다.
    같은 센서·물질·시각은 하루 파일 값을 쓰고, 점검한 날과 센서가 고장 난 기간(load_bad)은 뺀다. 출처: 대구광역시 서구청 대기정보시스템"""
    import gzip
    base = ROOT / "data" / "raw" / "odor_sensor"
    got = {}
    for gz in sorted(base.glob("odor_sensor_hourly_*.csv.gz")):
        with gzip.open(gz, "rt", encoding="utf-8-sig") as f:
            for r in csv.DictReader(f):
                if r["item"] in ITEMS and r["value"]:
                    got[(r["node_id"].split(",")[-1], r["item"], f"{parse_tm(r['tm']):%Y%m%d%H%M}")] = float(r["value"])
    for path in sorted((base / "hourly").glob("*.csv")):
        with open(path, encoding="utf-8") as f:
            for r in csv.DictReader(f):
                if r["item"] in ITEMS and r["value"]:
                    got[(r["node"], r["item"], r["tm"])] = float(r["value"])
    vals, bad = {}, load_bad()
    for (node, item, tm), v in sorted(got.items(), key=lambda kv: kv[0][2]):
        if v >= 0 and item not in bad.get((node, tm[:8]), ()):
            vals.setdefault((node, item), []).append((tm, v))
    return vals


def load_labels() -> dict:
    """{(node, tm): OU}. 물질마다 OU 로 바꾸고 가장 큰 값(서구청 화면과 같다)."""
    label = {}
    for (node, item), series in load_values().items():
        for tm, v in series:
            k = (node, datetime.strptime(tm, "%Y%m%d%H%M"))
            label[k] = max(label.get(k, 0.0), ou_of(item, v))
    return label


def main() -> None:
    import lightgbm as lgb
    from shapely.geometry import Point, Polygon
    from sklearn.metrics import roc_auc_score

    data = load_data_js()
    grid = grid_of(data["meta"])
    park = Polygon(data["park"])
    frames = {frame_key(d, s, p): unrle(data["frames"][frame_key(d, s, p)], grid[2], grid[3]) for d in DIRS for s in SPEEDS for p in ("day", "night")}

    nodes = {}
    with open(ROOT / "data" / "raw" / "odor_sensor" / "nodes.csv", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            x, y = G.to_local(float(r["lon"]), float(r["lat"]))
            cell = cell_of(x, y, grid)
            if cell:
                nodes[r["node"]] = {"ix": cell[0], "iy": cell[1], "park_km": Point(x, y).distance(park) / 1000}

    wind = load_wind()
    label = load_labels()
    weather = load_weather()
    rng = np.random.default_rng(0)
    X, y, when, lag_of = [], [], [], []
    for w in wind:
        fr = frames[frame_key(w["dir"], w["speed"], w["period"])]
        wx = weather.get(w["tm"], (math.nan,) * 4)
        for node, p in nodes.items():
            if (node, w["tm"]) in label:
                lv = float(fr[p["iy"] - 1:p["iy"] + 2, p["ix"] - 1:p["ix"] + 2].max())
                lead = int(rng.choice(LEADS))
                lag = label.get((node, w["tm"] - timedelta(hours=lead)))
                s, lh = (math.nan, math.nan) if lag is None or rng.random() < DROP else (math.log10(lag), float(lead))
                X.append(features(lv, p["park_km"], w["ws"], w["dir"], w["tm"], *wx, s, lh))
                y.append(math.log10(label[(node, w["tm"])]))
                when.append(w["tm"])
                lag_of.append({h: label.get((node, w["tm"] - timedelta(hours=h))) for h in (1, 3, 6, 12)})
    X, y, when = np.array(X, float), np.array(y), np.array(when)
    if len(y) < 1000:
        sys.exit(f"학습 자료가 너무 적어요({len(y)}건). 센서값을 먼저 모아 주세요.")
    truth = np.digitize(10 ** y, OU_EDGES) + 1  # 실제 단계
    cut = when.max() - np.timedelta64(TEST_DAYS, "D")
    tr, te = when <= cut, when > cut
    print(f"자료 {len(y):,}건 (센서 {len(nodes)}곳, {when.min():%Y-%m-%d} ~ {when.max():%Y-%m-%d}), {EVENT}단계 이상 비율 {np.mean(truth >= EVENT):.1%}")

    params = dict(n_estimators=200, learning_rate=0.05, num_leaves=15, min_child_samples=50, subsample=0.8,
                  subsample_freq=1, colsample_bytree=0.8, verbose=-1, random_state=0)
    model = lgb.LGBMRegressor(**params).fit(X[tr], y[tr])
    level = lambda xs: np.digitize(10 ** model.predict(xs), OU_EDGES) + 1  # noqa: E731  운영과 같다: 예측 OU → 확산과 같은 경계
    event = truth[te] >= EVENT
    auc_diff = roc_auc_score(event, X[te][:, 0])
    xt = X[te].copy()
    xt[:, -2:] = math.nan
    auc = {"no_sensor": round(roc_auc_score(event, model.predict(xt)), 3)}
    scores = {"no_sensor": table(list(level(xt) >= EVENT), list(event))}
    errors = {"no_sensor": level_errors(level(xt).tolist(), truth[te].tolist())}
    errors["diffusion_only"] = level_errors(np.clip(X[te][:, 0], 1, 5).astype(int).tolist(), truth[te].tolist())  # 확산 단계(0 = 0.3 OU 미만은 1단계로) 그대로
    lags = [lag_of[i] for i in np.flatnonzero(te)]
    for h in (1, 3, 6, 12):
        ok = np.array([g[h] is not None for g in lags])
        xh = X[te][ok].copy()
        xh[:, -2] = [math.log10(g[h]) for g, k in zip(lags, ok) if k]
        xh[:, -1] = h
        th, keep = truth[te][ok], np.array([level_of_ou(g[h]) for g, k in zip(lags, ok) if k])  # 그 시간 전 센서 단계 그대로
        auc[f"sensor_{h}h"] = round(roc_auc_score(th >= EVENT, model.predict(xh)), 3)
        scores[f"sensor_{h}h"] = table(list(level(xh) >= EVENT), list(th >= EVENT))
        scores[f"persistence_{h}h"] = table(list(keep >= EVENT), list(th >= EVENT))
        errors[f"sensor_{h}h"] = level_errors(level(xh).tolist(), th.tolist())
        errors[f"persistence_{h}h"] = level_errors(keep.tolist(), th.tolist())
    auc_model = auc["no_sensor"]
    print(f"시험 {EVENT}단계 이상 = 냄새 예보: " + " · ".join(f"{k} 적중 {v['hit_rate']} 헛경보 {v['false_alarm']}" for k, v in scores.items()))
    print("시험 단계 오차(3단계 이상 시간의 평균 |예보 - 실제|): " + " · ".join(f"{k} {v['event_mae']}" for k, v in errors.items()))
    print(f"시험(마지막 {TEST_DAYS}일) AUC: 센서 없이 {auc['no_sensor']:.3f} · " +
          " · ".join(f"센서 {h}시간 전 {auc[f'sensor_{h}h']:.3f}" for h in (1, 3, 6, 12)) + f" / 확산 단계만 {auc_diff:.3f} (0.5 = 찍기)")

    model = lgb.LGBMRegressor(**params).fit(X, y)  # 시험이 끝나면 전체 자료로 다시 학습해 저장한다
    from scripts.rezone_backend_refs import add_nearby, load_nearby, zone_row  # 여러 덩어리 동(관문동·비산7동)까지 읽는다. 동 번호만 바꾸는 도구와 같은 식
    zones = [zone_row(z, park) for z in data["zones"]]
    shares = np.bincount(level(X) - 1, minlength=5) / len(X)
    print("단계별 비율(학습 자료, 센서 입력 포함): " + " · ".join(f"{i + 1}단계 {v:.1%}" for i, v in enumerate(shares)))
    keys = [frame_key(d, s, p) for d in DIRS for s in SPEEDS for p in ("day", "night")]
    levels = {k: dict(data["zoneLevels"][k]) for k in keys}
    add_nearby(zones, levels, data, park, load_nearby())  # 이웃 동(예보 보기만)도 확산 단계로 예보한다
    zone_ou, upwind = damp_tables(data, keys, load_nearby())
    out = {
        "label": f"학습 정답: 서구 악취 센서 {len(nodes)}곳 간이 측정값(참고용, 출처: 대구광역시 서구청 대기정보시스템) · 바람: 기상청 846 · 확산: 숨길 확산 모델 v1(염색산단 배출총량·복합악취 평균은 2024 악취실태조사 실측, 처리 시설은 부지경계선 실측에 맞춤)",
        "trained": datetime.now().strftime("%Y-%m-%d %H:%M"),
        "period": [f"{when.min():%Y-%m-%d}", f"{when.max():%Y-%m-%d}"],
        "test_auc": {"model": round(auc_model, 3), **auc, "diffusion_only": round(auc_diff, 3)},
        "test_scores": scores,  # 적중률·헛경보율·정확도(운영 채점과 같은 식)
        "test_level_errors": errors,  # 단계 오차(예보 단계 - 실제 단계)
        "features": FEATURES,
        "target": "log10_ou",  # 나무 합 = log10(OU). 서버는 10^합을 edges(OU)로 나눈다
        "edges": OU_EDGES,
        "zones": zones,
        "zone_levels": levels,
        "zone_ou": zone_ou,  # 센서 실측으로 줄기를 묽히는 계산용(damp_tables)
        "upwind": upwind,
        "ridge": ridges(data, zones),
        "climb": data["meta"]["climb"],  # 풍속 칸마다 밤공기가 못 넘는 땅 높이(m)
        "zone_sources": {k: data["zoneSources"][k] for k in keys},  # 동네 냄새의 배출원 종류별 비율(%)
        "groups": [g["label"] for g in data["meta"]["groups"]],  # 종류 이름만. 사업장 이름은 없다
        "trees": model.booster_.dump_model()["tree_info"],
    }
    OUT.write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"저장: {OUT.relative_to(ROOT)} ({OUT.stat().st_size / 1024:.0f}KB)")


if __name__ == "__main__":
    main()
