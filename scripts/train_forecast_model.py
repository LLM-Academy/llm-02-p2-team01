"""악취 예측 학습 모델 (LightGBM). 내 컴퓨터에서만 실행한다.

실행: python -X utf8 scripts/train_forecast_model.py
필요: data/raw/odor_sensor/hourly/*.csv (scripts/fetch_odor_sensor.py), data/raw/wind_year/aws_846_*.csv,
      prototype/data/data.js (scripts/odor_model_v1.py 가 만든 확산 결과)
결과: backend/forecast_model.json — 서버가 lightgbm 없이 읽는 모델(나무 목록)과 동네 입력값

무엇을 배우나
- 정답: 악취 센서 20곳의 시간별 값. 센서·물질(NH3, H2S, TVOC)마다 1년 중 상위 1%(99백분위)를 넘고 평소값보다 최소 오름폭(MIN_RISE) 이상 오르면
  "냄새 의심 시간"(1). 물질 하나만 넘어도 의심이다.
  센서는 공인 측정이 아닌 간이 측정이라 참고용 정답이다.
- 입력: 그 시각 846 관측소 바람으로 고른 확산 단계(그 위치), 염색산단까지 거리, 풍속, 풍향, 시각, 달,
  기온·습도·비·하늘(ASOS 143 대구, 서버에서는 기상청 단기예보), 센서의 최근 냄새 의심과 그때부터 몇 시간 뒤인지(lead_h).
  확산은 다시 계산하지 않고 data.js 에 미리 계산된 8방위 × 3풍속 × 낮·밤 결과에서 고른다(서버와 같은 방법).
- 센서 입력: 표본마다 앞 시간(LEADS 중 하나)의 같은 센서 정답을 넣는다. 서버는 예보 시각마다 "마지막 센서 값에서 몇 시간 뒤"를 넣는다.
  센서가 없는 동도 예측해야 해서 표본의 DROP 만큼은 센서 입력을 비워(NaN) 학습한다.
- 자료: 저장소에 올린 1년치에 매일 모은 날을 더한다(.github/workflows/train.yml 이 매일 모으고 다시 학습한다).
- 평가: 마지막 2달을 떼어 시험한다. 센서 없이, 센서 1·3·6·12시간 전 값으로 나눠 보고, 확산 단계만으로 맞힌 것과 비교한다.
  AUC 와 함께 운영 채점과 같은 기준(EVENT 단계 이상 = 냄새 예보)의 적중률·헛경보율을 내고, '그대로 예측'(그 시간 전 센서 정답)과 비교한다.

shortcut: 센서 위치는 주변 3×3칸(120m) 최댓값, 동네는 data.js 의 동 단계(동 안 95백분위)를 쓴다.
  둘의 뜻이 조금 다르다. 동마다 센서가 생기거나 민원 원자료가 오면 동 단위 정답으로 다시 학습한다.
"""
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
from backend.verify import EVENT, table  # noqa: E402  운영 채점(예측 검증)과 같은 적중률·헛경보율
from scripts import geo_local as G  # noqa: E402
from scripts.live_server import DIRS, SPEEDS  # noqa: E402

OUT = ROOT / "backend" / "forecast_model.json"
ITEMS = ("NH₃", "H₂S", "TVOC")
TOP = 99          # 센서·물질마다 이 백분위를 넘으면 냄새 의심 시간. 90 이면 시간의 25%가 의심이라 간이 센서의 작은 흔들림에도 걸렸다(2026-12-12)
# 최소 오름폭(ppm): 평소값(중앙값)보다 이만큼은 올라야 냄새 의심이다. 값이 거의 늘 바닥(0.001ppm)에 붙은 센서는 상위 1%가 0.0011ppm 이라
# 측정 흔들림만으로 냄새 의심이 켜졌다(2026-12-13, 상중이동 19번). 값은 센서마다 7일 이동 중앙값을 빼고 그 시각 모든 센서가 같이 오른 만큼을 뺀
# '그 자리만의 오름'의 전체 센서 99백분위다(2025-12 ~ 2026-12 1년치, 2026-12-13 분석).
MIN_RISE = {"NH₃": 0.13, "H₂S": 0.03, "TVOC": 0.27}
# 1~5단계 경계: 앞으로 냄새 의심(상위 1%)일 확률의 절대 기준. 자료 분포로 다시 나누지 않는다(상대 단계 금지).
# 1년 평균이 약 3%라 2단계 = 평소보다 높음, 3단계 = 평소의 약 3배, 4단계 = 약 5배, 5단계 = 약 10배
EDGES = [0.03, 0.08, 0.15, 0.30]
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


def load_values() -> dict:
    """{(node, item): [(tm 'YYYYMMDDHHMM', 값)]}. 저장소에 올린 1년치(.csv.gz)에 매일 모은 하루 파일(hourly/, scripts/fetch_odor_sensor.py)을 더한다.
    같은 센서·물질·시각은 하루 파일 값을 쓴다. 출처: 대구광역시 서구청 대기정보시스템"""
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
    vals = {}
    for (node, item, tm), v in sorted(got.items(), key=lambda kv: kv[0][2]):
        if v >= 0:
            vals.setdefault((node, item), []).append((tm, v))
    return vals


def cut_of(values, item: str) -> float:
    """냄새 의심 기준값: 상위 1%(TOP) 와 평소값 + 최소 오름폭(MIN_RISE) 가운데 큰 값. 센서 기준값 파일(export_sensor_ref.py)도 이것을 쓴다."""
    return float(max(np.percentile(values, TOP), np.median(values) + MIN_RISE.get(item, 0.0)))


def load_labels() -> dict:
    """{(node, tm): 0/1}. 센서·물질마다 기준값(cut_of)을 넘은 물질이 하나라도 있으면 1."""
    label = {}
    for (node, item), series in load_values().items():
        cut = cut_of([v for _, v in series], item)
        for tm, v in series:
            k = (node, datetime.strptime(tm, "%Y%m%d%H%M"))
            label[k] = max(label.get(k, 0), int(v > cut))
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
                s, lh = (math.nan, math.nan) if lag is None or rng.random() < DROP else (float(lag), float(lead))
                X.append(features(lv, p["park_km"], w["ws"], w["dir"], w["tm"], *wx, s, lh))
                y.append(label[(node, w["tm"])])
                when.append(w["tm"])
                lag_of.append({h: label.get((node, w["tm"] - timedelta(hours=h))) for h in (1, 3, 6, 12)})
    X, y, when = np.array(X, float), np.array(y), np.array(when)
    if len(y) < 1000:
        sys.exit(f"학습 자료가 너무 적어요({len(y)}건). 센서값을 먼저 모아 주세요.")
    cut = when.max() - np.timedelta64(TEST_DAYS, "D")
    tr, te = when <= cut, when > cut
    print(f"자료 {len(y):,}건 (센서 {len(nodes)}곳, {when.min():%Y-%m-%d} ~ {when.max():%Y-%m-%d}), 냄새 의심 비율 {y.mean():.1%}")

    params = dict(n_estimators=200, learning_rate=0.05, num_leaves=15, min_child_samples=50, subsample=0.8,
                  subsample_freq=1, colsample_bytree=0.8, verbose=-1, random_state=0)
    model = lgb.LGBMClassifier(**params).fit(X[tr], y[tr])
    auc_diff = roc_auc_score(y[te], X[te][:, 0])
    xt = X[te].copy()
    xt[:, -2:] = math.nan
    auc = {"no_sensor": round(roc_auc_score(y[te], model.predict_proba(xt)[:, 1]), 3)}
    lags = [lag_of[i] for i in np.flatnonzero(te)]
    for h in (1, 3, 6, 12):
        ok = np.array([g[h] is not None for g in lags])
        xh = X[te][ok].copy()
        xh[:, -2] = [g[h] for g, k in zip(lags, ok) if k]
        xh[:, -1] = h
        auc[f"sensor_{h}h"] = round(roc_auc_score(y[te][ok], model.predict_proba(xh)[:, 1]), 3)
    auc_model = auc["no_sensor"]
    # 운영 채점과 같은 기준: 단계(확률 → EDGES)가 EVENT 이상이면 냄새 예보
    level = lambda xs: np.digitize(model.predict_proba(xs)[:, 1], EDGES) + 1
    scores = {"no_sensor": table(list(level(xt) >= EVENT), list(y[te].astype(bool)))}
    for h in (1, 3, 6, 12):
        ok = np.array([g[h] is not None for g in lags])
        xh = X[te][ok].copy()
        xh[:, -2] = [g[h] for g, k in zip(lags, ok) if k]
        xh[:, -1] = h
        scores[f"sensor_{h}h"] = table(list(level(xh) >= EVENT), list(y[te][ok].astype(bool)))
        scores[f"persistence_{h}h"] = table([bool(g[h]) for g, k in zip(lags, ok) if k], list(y[te][ok].astype(bool)))  # 그 시간 전 센서 그대로
    print(f"시험 {EVENT}단계 이상 = 냄새 예보: " + " · ".join(f"{k} 적중 {v['hit_rate']} 헛경보 {v['false_alarm']}" for k, v in scores.items()))
    print(f"시험(마지막 {TEST_DAYS}일) AUC: 센서 없이 {auc['no_sensor']:.3f} · " +
          " · ".join(f"센서 {h}시간 전 {auc[f'sensor_{h}h']:.3f}" for h in (1, 3, 6, 12)) + f" / 확산 단계만 {auc_diff:.3f} (0.5 = 찍기)")

    model = lgb.LGBMClassifier(**params).fit(X, y)  # 시험이 끝나면 전체 자료로 다시 학습해 저장한다
    from scripts.rezone_backend_refs import add_nearby, load_nearby, zone_row  # 여러 덩어리 동(관문동·비산7동)까지 읽는다. 동 번호만 바꾸는 도구와 같은 식
    zones = [zone_row(z, park) for z in data["zones"]]
    shares = np.bincount(np.digitize(model.predict_proba(X)[:, 1], EDGES), minlength=5) / len(X)
    print("단계별 비율(학습 자료, 센서 입력 포함): " + " · ".join(f"{i + 1}단계 {v:.1%}" for i, v in enumerate(shares)))
    keys = [frame_key(d, s, p) for d in DIRS for s in SPEEDS for p in ("day", "night")]
    levels = {k: dict(data["zoneLevels"][k]) for k in keys}
    add_nearby(zones, levels, data, park, load_nearby())  # 이웃 동(예보 보기만)도 확산 단계로 예보한다
    out = {
        "label": "학습 정답: 서구 악취 센서 20곳 간이 측정값(참고용, 출처: 대구광역시 서구청 대기정보시스템) · 바람: 기상청 846 · 확산: 숨길 확산 모델 v1(염색산단 배출 세기는 2024 악취 실태조사 값, 나머지 시설은 가정)",
        "trained": datetime.now().strftime("%Y-%m-%d %H:%M"),
        "period": [f"{when.min():%Y-%m-%d}", f"{when.max():%Y-%m-%d}"],
        "test_auc": {"model": round(auc_model, 3), **auc, "diffusion_only": round(auc_diff, 3)},
        "test_scores": scores,  # 적중률·헛경보율·정확도(운영 채점과 같은 식)
        "features": FEATURES,
        "edges": EDGES,
        "zones": zones,
        "zone_levels": levels,
        "zone_sources": {k: data["zoneSources"][k] for k in keys},  # 동네 냄새의 배출원 종류별 비율(%)
        "groups": [g["label"] for g in data["meta"]["groups"]],  # 종류 이름만. 사업장 이름은 없다
        "trees": model.booster_.dump_model()["tree_info"],
    }
    OUT.write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"저장: {OUT.relative_to(ROOT)} ({OUT.stat().st_size / 1024:.0f}KB)")


if __name__ == "__main__":
    main()
