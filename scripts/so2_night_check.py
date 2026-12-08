"""산단이 밤에도 배출하는가? — 에어코리아 SO2 + 기상청 바람으로 간접 확인.

실행: .venv/bin/python scripts/so2_night_check.py
입력: data/raw/airkorea/airkorea_daegu_*.csv (fetch_airkorea.py), data/raw/asos_*.csv (fetch_asos.py)
결과: output/so2_night_check.png, 화면에 표

방법
1. 산단 '초과분' = 산단 근처 측정소 SO2 − 대구 나머지 측정소 SO2 중앙값(배경).
   도시 전체가 함께 겪는 날씨(밤 안정층 등) 효과를 대부분 지운다.
2. 바람이 산단 → 측정소 쪽으로 불 때(바람이 오는 방향이 측정소에서 본 산단 방향 ±45°, 풍속 0.5m/s 이상)를 '산단 바람'으로 본다.
3. 같은 풍속대끼리 낮(08~16시)과 밤(17~07시)의 초과분을 비교한다.
   산단 바람일 때 초과분이 있고 다른 바람보다 크면 → 산단에서 나온 신호.
   밤에도 그 신호가 낮만큼 있으면 → 밤에 배출이 크게 줄지 않는다는 뜻.

한계(발표 때 그대로 말할 것)
- SO2는 냄새 물질이 아니라 보일러·발전 같은 연소의 신호다.
  "공장이 돌아간다"는 간접 증거일 뿐, 냄새 배출량을 직접 재는 것이 아니다.
- 밤에는 같은 배출이라도 근처 농도가 더 높게 나오므로, 밤 초과분이 크다고 배출이 더 많다고 단정할 수 없다.
  반대로 밤 초과분이 거의 없다면 배출이 줄었다고 볼 수 있다.
- SO2 값은 0.001ppm 단위로 끊겨 있어 평균으로만 비교한다.
- 측정소 위치는 브이월드 장소 검색 결과다. 평리동 측정소는 위치를 찾지 못해 뺐다.
"""
import math
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
# 브이월드 장소 검색으로 찾은 측정소 위치(위도, 경도)
STATIONS = {
    "이현동": (35.86945, 128.54536),  # 서구 국채보상로 135
    "내당동": (35.85902, 128.55184),  # 서구 서대구로3길 46
    "침산동": (35.88640, 128.58475),  # 북구 옥산로17길 21
}
NEAR = set(STATIONS) | {"평리동"}            # 배경 계산에서 뺄 산단 근처 측정소
RURAL = {"군위읍", "유가읍", "화원읍", "다사읍"}  # 도심과 성격이 다른 외곽도 뺀다


def bearing(a, b):
    """a에서 b를 본 방위각(도, 북=0, 시계방향)."""
    (la1, lo1), (la2, lo2) = a, b
    dx = (lo2 - lo1) * 111320 * math.cos(math.radians((la1 + la2) / 2))
    dy = (la2 - la1) * 110540
    return (math.degrees(math.atan2(dx, dy)) + 360) % 360, math.hypot(dx, dy)


def main() -> None:
    ak = pd.read_csv(sorted((ROOT / "data" / "raw" / "airkorea").glob("airkorea_daegu_*.csv"))[-1], parse_dates=["tm"])
    asos = pd.read_csv(sorted((ROOT / "data" / "raw").glob("asos_*.csv"))[-1], parse_dates=["tm"])[["tm", "ws", "wd"]]
    park = pd.read_csv(ROOT / "data" / "processed" / "factories_geo.csv").dropna(subset=["lat"])
    park = (park["lat"].mean(), park["lon"].mean())

    so2 = ak.pivot_table(index="tm", columns="station", values="so2")
    bg_cols = [c for c in so2.columns if c not in NEAR | RURAL]
    bg = so2[bg_cols].median(axis=1)
    df = so2[list(STATIONS)].sub(bg, axis=0).mul(1000)  # ppb 단위 초과분
    df = df.join(asos.set_index("tm"), how="inner").dropna(subset=["ws", "wd"])
    df["night"] = (df.index.hour >= 17) | (df.index.hour <= 7)
    df["wsbin"] = pd.cut(df["ws"], [0.5, 1.5, 3.0, 20], right=False, labels=["0.5~1.5", "1.5~3", "3 이상"])
    print(f"기간 {df.index.min():%Y-%m-%d} ~ {df.index.max():%Y-%m-%d} ({len(df):,}시간), 배경 측정소 {len(bg_cols)}곳")

    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    plt.rcParams["font.family"] = ["AppleGothic", "sans-serif"]
    plt.rcParams["axes.unicode_minus"] = False
    fig, axes = plt.subplots(1, len(STATIONS), figsize=(5 * len(STATIONS), 3.8), sharey=True)
    summary = []
    for ax, (st, loc) in zip(axes, STATIONS.items()):
        to_park, dist = bearing(loc, park)  # 측정소에서 본 산단 방향 = 산단 바람이 '오는' 방향
        diff = (df["wd"] - to_park + 180) % 360 - 180
        from_park = (diff.abs() <= 45) & (df["ws"] >= 0.5) & (df["wd"] > 0)
        other = ~from_park & (df["ws"] >= 0.5) & (df["wd"] > 0)
        x = df[st]
        print(f"\n[{st}] 산단에서 {dist / 1000:.1f}km, 산단 바람 = {to_park:.0f}°±45° 에서 오는 바람"
              f" ({from_park.sum()}시간, 그중 밤 {(from_park & df.night).sum()}시간)")
        t = pd.DataFrame({
            "산단 바람·낮": x[from_park & ~df.night].groupby(df["wsbin"]).agg(["mean", "count"]).round(2).astype(str).agg(" (n=".join, axis=1) + ")",
            "산단 바람·밤": x[from_park & df.night].groupby(df["wsbin"]).agg(["mean", "count"]).round(2).astype(str).agg(" (n=".join, axis=1) + ")",
            "다른 바람·밤": x[other & df.night].groupby(df["wsbin"]).agg(["mean", "count"]).round(2).astype(str).agg(" (n=".join, axis=1) + ")",
        })
        print("초과분 평균(ppb), 풍속대별:")
        print(t.to_string())
        d_day, d_night, o_night = x[from_park & ~df.night].mean(), x[from_park & df.night].mean(), x[other & df.night].mean()
        summary.append((st, dist, d_day, d_night, o_night))

        hr = x[from_park].groupby(df.index[from_park].hour).agg(["mean", "count"])
        hr_o = x[other].groupby(df.index[other].hour).mean()
        ax.bar(hr.index, hr["mean"], color=["#d6423f" if (h >= 17 or h <= 7) else "#9aa5ad" for h in hr.index], label="산단 바람일 때")
        ax.plot(hr_o.index, hr_o.values, "k.-", lw=1, label="다른 바람일 때")
        ax.axhline(0, color="#555", lw=.6)
        ax.set_title(f"{st} (산단에서 {dist / 1000:.1f}km)")
        ax.set_xticks(range(0, 24, 3)); ax.set_xlabel("시")
    axes[0].set_ylabel("SO₂ 초과분 (ppb, 배경 대비)")
    axes[-1].legend(loc="upper right", fontsize=8)
    fig.suptitle("산단 쪽에서 바람이 불 때 SO₂가 얼마나 더 높은가 — 붉은 막대 = 밤(17~07시)", y=1.03)
    png = ROOT / "output" / "so2_night_check.png"
    png.parent.mkdir(exist_ok=True)
    fig.savefig(png, dpi=120, bbox_inches="tight")

    print("\n[요약] 초과분 평균(ppb): 산단 바람 낮 / 산단 바람 밤 / 다른 바람 밤")
    for st, dist, a, b, c in summary:
        print(f"  {st:<4} {a:6.2f} / {b:6.2f} / {c:6.2f}")
    print(f"그림: {png.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
