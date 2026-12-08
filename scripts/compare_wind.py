"""846(대구서구)과 143(대구) 관측소의 매시 정각 바람 비교.

실행: .venv/bin/python scripts/compare_wind.py
입력: data/raw/wind_year/aws_846_20251208_20261207.csv, data/raw/asos_143_20251207_20261206.csv (아래 FILES)
      846 파일은 기상청 원본 풍향(0 = 북)이라, 확산 모델이 읽는 data/raw/aws_846_*.csv 와 섞이지 않게 따로 둔다.
결과: 화면에 표

- 두 관측소 값이 모두 있는 시각만 비교한다.
- 풍속 0.5m/s 미만은 '바람 거의 없음'으로 보고 풍향 비교에서 뺀다(odor_model_v1.py 와 같은 기준).
"""
import csv
from pathlib import Path

RAW = Path(__file__).resolve().parents[1] / "data" / "raw"
FILES = RAW / "wind_year" / "aws_846_20251208_20261207.csv", RAW / "asos_143_20251207_20261206.csv"
NAMES = ["북", "북동", "동", "남동", "남", "남서", "서", "북서"]


def angle(a: float, b: float) -> float:
    """두 풍향의 차이(0~180도)."""
    return abs((a - b + 180) % 360 - 180)


def sector(wd: float) -> str:
    return NAMES[int((wd + 22.5) % 360 // 45)]


def load(path: Path) -> dict[str, tuple[float, float]]:
    with path.open(encoding="utf-8-sig") as f:
        return {"".join(c for c in r["tm"] if c.isdigit())[:10]: (float(r["wd"]), float(r["ws"]))
                for r in csv.DictReader(f) if r["wd"] and r["ws"]}


def report(title: str, pairs: list) -> None:
    n = len(pairs)
    print(f"\n## {title} ({n}시간)")
    for i, name in enumerate(("846 대구서구", "143 대구")):
        ws = [p[i][1] for p in pairs]
        wind = [p[i][0] for p in pairs if p[i][1] >= 0.5]
        share = {s: sum(sector(w) == s for w in wind) / len(wind) for s in NAMES}
        print(f"{name}: 평균 {sum(ws) / n:.2f}m/s, 거의 없음(<0.5) {sum(w < 0.5 for w in ws) / n:.0%}, 약함(<1.5) {sum(w < 1.5 for w in ws) / n:.0%}, "
              + " ".join(f"{s} {v:.0%}" for s, v in share.items()))
    for low in (0.5, 1.5):
        d = [angle(a[0], b[0]) for a, b in pairs if a[1] >= low and b[1] >= low]
        same = sum(sector(a[0]) == sector(b[0]) for a, b in pairs if a[1] >= low and b[1] >= low)
        print(f"둘 다 {low}m/s 이상 {len(d)}시간: 풍향 차이 중앙값 {sorted(d)[len(d) // 2]:.0f}도, "
              f"45도 초과 {sum(x > 45 for x in d) / len(d):.0%}, 8방위 일치 {same / len(d):.0%}")


def main() -> None:
    a, b = map(load, FILES)
    keys = sorted(a.keys() & b.keys())
    print(f"846 {len(a)}시간, 143 {len(b)}시간, 함께 있는 시간 {len(keys)} ({keys[0]} ~ {keys[-1]})")
    pick = lambda ok: [(a[k], b[k]) for k in keys if ok(int(k[4:6]), int(k[8:10]))]
    report("전체", pick(lambda m, h: True))
    report("새벽 0~5시", pick(lambda m, h: h <= 5))
    report("낮 9~17시", pick(lambda m, h: 9 <= h <= 17))
    report("11~2월", pick(lambda m, h: m in (11, 12, 1, 2)))
    report("11~2월 새벽 0~5시", pick(lambda m, h: m in (11, 12, 1, 2) and h <= 5))


if __name__ == "__main__":
    assert angle(350, 10) == 20 and angle(90, 270) == 180
    assert [sector(x) for x in (0, 360, 22, 23, 270, 338)] == ["북", "북", "북", "북동", "서", "북"]
    main()
