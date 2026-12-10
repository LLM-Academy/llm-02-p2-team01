"""지난 실제 날짜로 다시 예측해 보고 검증 에이전트로 검증한다. 그 검증(AI 등급·주장)도 정답과 맞춘다. 내 컴퓨터에서 실행한다.

python -X utf8 scripts/backtest_verify.py [--data-root 폴더] [--sensor-root 폴더] [--weeks 8] [--lead 3] [--db]

- 다시 예측: 마지막 N주 앞까지의 자료로만 학습한 모델(서버 모델과 같은 방법·입력)로 그 N주를 시간마다 예측한다.
  미래 자료가 학습에 들어가지 않게 서버에 올린 모델(전체 기간 학습)은 쓰지 않는다.
- 바람·날씨: 기상청 AWS 846(대구서구) 관측 바람과 ASOS 143(대구) 기온·습도·비·하늘을 예보처럼 쓴다("날씨 예보가 완벽했다면").
  실제 예보는 더 틀리니 운영 점수는 이보다 낮을 수 있다.
- 센서 입력: --lead 시간 전 센서 값(서버에서 "마지막 센서 값에서 몇 시간 뒤"). --lead 0 이면 센서 없이(센서 없는 동과 같다).
- 정답: 서구청 악취 센서(간이 측정, 참고용). 출처: 대구광역시 서구청 대기정보시스템
- 한 주마다 backend/verify.run(채점 → AI 평가 → 검증의 검증)을 돌리고, 결과를 research/1210/1210_backtest_verification.json 에 남긴다.
  --db 를 주면 verification_runs 표(kind=backtest)에도 넣는다(마이그레이션이 적용된 뒤).
"""
import argparse
import bisect
import json
import sys
import time
from datetime import timedelta
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from backend import verify  # noqa: E402
from scripts import geo_local as G  # noqa: E402
from scripts import train_forecast_model as T  # noqa: E402
from scripts.live_server import KST  # noqa: E402


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--data-root", default=str(ROOT), help="prototype/data/data.js 가 있는 저장소 폴더")
    ap.add_argument("--sensor-root", default=str(ROOT), help="data/raw/odor_sensor/hourly 가 있는 저장소 폴더")
    ap.add_argument("--weeks", type=int, default=8)
    ap.add_argument("--lead", type=int, default=3, help="센서 값에서 몇 시간 뒤를 예측하나. 0 이면 센서 없이")
    ap.add_argument("--db", action="store_true")
    a = ap.parse_args()
    import csv

    from dotenv import load_dotenv
    load_dotenv(Path.cwd() / ".env")  # LLM 키. 키 값은 출력하지 않는다

    import lightgbm as lgb

    T.ROOT = Path(a.data_root)  # 확산 결과(data.js)와 바람
    data = T.load_data_js()
    wind = T.load_wind()
    T.ROOT = Path(a.sensor_root)  # 센서 정답
    label = T.load_labels()
    T.ROOT = Path(a.data_root)
    weather = T.load_weather()
    rng = np.random.default_rng(0)
    ref = verify.load_ref()
    n, res, L = data["meta"]["n"], data["meta"]["res"], data["meta"]["L"]
    from shapely.geometry import Point, Polygon
    park = Polygon(data["park"])
    frames = {T.frame_key(d, s, p): T.unrle(data["frames"][T.frame_key(d, s, p)], n) for d in T.DIRS for s in T.SPEEDS for p in ("day", "night")}
    nodes = {}
    with open(ROOT / "data" / "raw" / "odor_sensor" / "nodes.csv", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            x, y = G.to_local(float(r["lon"]), float(r["lat"]))
            ix, iy = int((x + L / 2) / res), int((y + L / 2) / res)
            if r["node"] in ref["nodes"] and 1 <= ix < n - 1 and 1 <= iy < n - 1:
                nodes[r["node"]] = {"ix": ix, "iy": iy, "park_km": Point(x, y).distance(park) / 1000, "zone": ref["nodes"][r["node"]]["zone_id"]}
    X, y, meta = [], [], []
    cut_tm = max(w["tm"] for w in wind) - timedelta(days=7 * a.weeks)
    for w in wind:
        fr = frames[T.frame_key(w["dir"], w["speed"], w["period"])]
        wx = weather.get(w["tm"], (float("nan"),) * 4)
        for node, p in nodes.items():
            if (node, w["tm"]) in label:
                lv = float(fr[p["iy"] - 1:p["iy"] + 2, p["ix"] - 1:p["ix"] + 2].max())
                if w["tm"] <= cut_tm:  # 학습: 서버 모델과 같은 방법(앞 시간 하나를 골라 넣고, 일부는 비운다)
                    lead = int(rng.choice(T.LEADS))
                else:  # 시험: 정한 시간 전 센서 값(0 이면 비움)
                    lead = a.lead
                lag = label.get((node, w["tm"] - timedelta(hours=lead))) if lead else None
                drop = w["tm"] <= cut_tm and rng.random() < T.DROP
                s_, lh = (float("nan"), float("nan")) if lag is None or drop else (float(lag), float(lead))
                X.append(T.features(lv, p["park_km"], w["ws"], w["dir"], w["tm"], *wx, s_, lh))
                y.append(label[(node, w["tm"])])
                meta.append((node, w["tm"], w["wd"]))
    X, y = np.array(X, float), np.array(y)
    when = np.array([m[1] for m in meta])
    cut = when.max() - np.timedelta64(7 * a.weeks, "D")
    tr, te = when <= cut, when > cut
    params = dict(n_estimators=200, learning_rate=0.05, num_leaves=15, min_child_samples=50, subsample=0.8,
                  subsample_freq=1, colsample_bytree=0.8, verbose=-1, random_state=0)
    model = lgb.LGBMClassifier(**params).fit(X[tr], y[tr])
    xn = X[tr].copy()
    xn[:, -2:] = np.nan
    edges = list(np.percentile(model.predict_proba(xn)[:, 1], T.EDGES_PCT))  # 단계 나누기도 학습 기간으로만, 서버 모델과 같은 방법으로
    prob = model.predict_proba(X[te])[:, 1]
    # 동 · 시각 하나 = 예보 칸 하나. 동 단계는 그 동 센서 위치 예측 가운데 가장 높은 값, 정답은 하나라도 냄새 의심
    cells = {}
    for (node, tm, wd), p, obs in zip([m for m, t in zip(meta, te) if t], prob, y[te]):
        k = (nodes[node]["zone"], tm)
        c = cells.setdefault(k, {"risk": 1, "observed": False, "wind_dir": wd})
        c["risk"] = max(c["risk"], bisect.bisect(edges, p) + 1)
        c["observed"] = c["observed"] or bool(obs)
    rows = [{"zone_id": z, "target_at": tm.replace(tzinfo=KST), "lead_hours": 0, **c,
             "persist": (cells.get((z, tm - timedelta(hours=1))) or {}).get("observed")} for (z, tm), c in sorted(cells.items())]
    start = min(r["target_at"] for r in rows)
    runs = []
    for k in range(a.weeks):
        s, e = start + timedelta(days=7 * k), start + timedelta(days=7 * (k + 1))
        part = [r for r in rows if s <= r["target_at"] < e]
        if part:
            if runs:
                time.sleep(15)  # LLM(Groq) 분당 한도를 넘지 않게
            runs.append(verify.run(part, "backtest", s, e))
            m, meta_ = runs[-1]["metrics"], runs[-1]["meta"]
            print(f"{s:%m/%d}~{e:%m/%d} 칸 {m['n']} · 냄새 의심 {m['events']} · AUC {m['model']['auc']} · 규칙 등급 {meta_['rule_grade']}"
                  f" · AI 등급 일치 {meta_.get('grade_match')} · 주장 적중 {meta_.get('claim_accuracy')}")
    time.sleep(15)
    total = verify.run(rows, "backtest", start, start + timedelta(days=7 * a.weeks))
    runs.append(total)
    answered = [r["meta"] for r in runs[:-1] if "grade_match" in r["meta"]]
    claims = [c["correct"] for r in answered for c in r["claims"] if c["correct"] is not None]
    summary = {"weeks": len(runs) - 1, "agent_answered": len(answered),
               "grade_match_rate": round(sum(m["grade_match"] for m in answered) / len(answered), 3) if answered else None,
               "claim_accuracy": round(sum(claims) / len(claims), 3) if claims else None, "claims_checked": len(claims)}
    print("전체:", json.dumps(total["metrics"]["model"], ensure_ascii=False), "· 검증의 검증:", json.dumps(summary, ensure_ascii=False))
    out = ROOT / "research" / "1210" / f"1210_backtest_verification_lead{a.lead}.json"
    out.write_text(json.dumps({"note": __doc__.strip().splitlines()[0], "lead_hours": a.lead, "summary": summary, "runs": runs}, ensure_ascii=False, indent=1, default=str),
                   encoding="utf-8")
    print(f"저장: {out.relative_to(ROOT)}")
    if a.db:
        from backend.db import get_db
        get_db().table("verification_runs").insert(runs).execute()


if __name__ == "__main__":
    main()
