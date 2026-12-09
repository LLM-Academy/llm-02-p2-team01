"""ASOS 시간자료로 '냄새가 잘 고이는 시간'을 눈으로 확인하는 그림 4장.

실행: .venv/bin/python scripts/viz_wind.py data/raw/asos_143_....csv
결과: output/wind_report.html (그림 4장 + 숫자 요약)

그림
1. 낮/밤 바람장미 — 밤에 어느 방향 바람이 많은가
2. 시각 × 월 '고임 지수' 히트맵 — 몇 시·몇 월에 바람이 약한가(냄새가 고이기 쉬운가)
3. 시각별 평균 풍속 — 새벽에 바람이 가장 약한가 (주민 증언 '새벽에 심하다' 확인)
4. 산단 → 주거지 방향 바람 빈도 — 비산·평리 쪽으로 부는 시간 비율

데이터 라벨: 공개 데이터(기상청 ASOS).
'고임 지수'는 풍속 < 1.5m/s 이고 밤(17~07시)인 시간 비율로, 팀이 정한 단순 지표다(가정값).
산단→주거지 방향(북서~북, 293~22.5°)은 가정 좌표 기준이며 실제 사업장 위치를 받으면 다시 정한다.
"""
import base64
import io
import sys
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from windrose import WindroseAxes

ROOT = Path(__file__).resolve().parents[1]
plt.rcParams["font.family"] = ["AppleGothic", "sans-serif"]
plt.rcParams["axes.unicode_minus"] = False


def img(fig) -> str:
    buf = io.BytesIO()
    fig.savefig(buf, format="png", dpi=130, bbox_inches="tight")
    plt.close(fig)
    return base64.b64encode(buf.getvalue()).decode()


def main() -> None:
    path = Path(sys.argv[1]) if len(sys.argv) > 1 else sorted((ROOT / "data" / "raw").glob("asos_*.csv"))[-1]
    df = pd.read_csv(path)
    df["tm"] = pd.to_datetime(df["tm"])
    df = df.dropna(subset=["ws", "wd"])
    df["hour"], df["month"] = df["tm"].dt.hour, df["tm"].dt.month
    df["night"] = (df["hour"] >= 17) | (df["hour"] <= 7)
    df["stagnant"] = (df["ws"] < 1.5) & df["night"]
    to_res = ((df["wd"] >= 292.5) | (df["wd"] <= 22.5)) & (df["ws"] > 0)

    figs = []
    fig = plt.figure(figsize=(10, 4.6))
    for i, (flag, name) in enumerate([(False, "낮 (08~16시)"), (True, "밤 (17~07시)")]):
        ax = fig.add_subplot(1, 2, i + 1, projection="windrose")
        d = df[df["night"] == flag]
        ax.bar(d["wd"], d["ws"], normed=True, bins=[0, 1, 1.5, 3, 5], opening=0.85, edgecolor="white", cmap=plt.cm.viridis_r)
        ax.set_title(name)
        if i == 1:
            ax.set_legend(title="풍속 m/s", loc="lower right", bbox_to_anchor=(1.35, 0))
    figs.append(("1. 낮과 밤의 바람장미", img(fig)))

    pv = df.pivot_table(index="hour", columns="month", values="ws", aggfunc=lambda s: (s < 1.5).mean() * 100)
    fig, ax = plt.subplots(figsize=(8, 5.5))
    im = ax.imshow(pv.values, aspect="auto", cmap="OrRd", origin="lower")
    ax.set_xticks(range(len(pv.columns)), [f"{m}월" for m in pv.columns])
    ax.set_yticks(range(0, 24, 3), [f"{h}시" for h in range(0, 24, 3)])
    fig.colorbar(im, label="바람이 약한 시간 비율 (%)")
    ax.set_title("시각 × 월: 바람이 1.5m/s보다 약한 비율")
    figs.append(("2. 냄새가 고이기 쉬운 시각과 달", img(fig)))

    hr = df.groupby("hour")["ws"].mean()
    fig, ax = plt.subplots(figsize=(8, 3.6))
    ax.plot(hr.index, hr.values, marker="o", color="#2f6f8f")
    ax.axvspan(-0.5, 7.5, color="#d6423f", alpha=.08); ax.axvspan(16.5, 23.5, color="#d6423f", alpha=.08)
    ax.set_xticks(range(0, 24, 2)); ax.set_xlabel("시"); ax.set_ylabel("평균 풍속 (m/s)")
    ax.set_title("시각별 평균 풍속 (붉은 띠 = 밤)")
    figs.append(("3. 하루 중 바람이 가장 약한 때", img(fig)))

    share = df.assign(to_res=to_res).groupby("hour")["to_res"].mean() * 100
    fig, ax = plt.subplots(figsize=(8, 3.6))
    ax.bar(share.index, share.values, color=["#d6423f" if (h >= 17 or h <= 7) else "#9aa5ad" for h in share.index])
    ax.set_xticks(range(0, 24, 2)); ax.set_xlabel("시"); ax.set_ylabel("%")
    ax.set_title("산단 → 비산·평리 쪽(북서~북풍)으로 부는 시간 비율 [방향은 가정값]")
    figs.append(("4. 냄새가 주거지로 향하는 시간", img(fig)))

    summary = [
        ("기간", f"{df['tm'].min():%Y-%m-%d} ~ {df['tm'].max():%Y-%m-%d} ({len(df):,}시간)"),
        ("지점", str(df["stnNm"].iloc[0]) if "stnNm" in df else "-"),
        ("밤 평균 풍속 / 낮 평균 풍속", f"{df[df.night].ws.mean():.2f} / {df[~df.night].ws.mean():.2f} m/s"),
        ("밤 시간 중 바람 약함(<1.5m/s) 비율", f"{(df[df.night].ws < 1.5).mean() * 100:.1f}%"),
        ("가장 바람이 약한 시각", f"{hr.idxmin()}시 ({hr.min():.2f} m/s)"),
        ("밤 + 약풍 + 주거지 방향이 겹친 시간", f"{(df.stagnant & to_res).sum():,}시간 / 연"),
    ]
    html = ["<!doctype html><meta charset='utf-8'><title>바람 분석</title>",
            "<style>body{font-family:system-ui,sans-serif;max-width:900px;margin:24px auto;padding:0 16px;color:#1f2328}"
            "img{max-width:100%}td{padding:4px 12px;border-bottom:1px solid #eee}</style>",
            f"<h1>대구 바람 분석 — 냄새가 고이는 시간</h1><p>데이터: 공개 데이터(기상청 ASOS) · 파일 {path.name}</p><table>"]
    html += [f"<tr><td>{k}</td><td><b>{v}</b></td></tr>" for k, v in summary]
    html.append("</table>")
    html += [f"<h2>{t}</h2><img src='data:image/png;base64,{b}'>" for t, b in figs]
    out = ROOT / "output" / "wind_report.html"
    out.parent.mkdir(exist_ok=True)
    out.write_text("\n".join(html), encoding="utf-8")
    for k, v in summary:
        print(f"{k}: {v}")
    print(f"저장: {out.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
