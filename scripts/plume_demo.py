"""확산 예측 모델 v0 데모 — 가우시안 플룸 + 상대 위험도(1~5) 격자.

실행: .venv/bin/python scripts/plume_demo.py [풍향deg] [풍속m/s] [day|night]
예:   .venv/bin/python scripts/plume_demo.py 315 1.5 night   (북서풍, 밤)
결과: output/plume_<조건>.geojson (CesiumJS·deck.gl에 그대로 올리는 격자)
      output/plume_<조건>.html    (브라우저 미리보기)

데이터 라벨: 가상 샘플(자체 생성).
- 배출원 좌표와 배출 강도는 모두 가정값이다.
  산단 사업장 목록을 확보하면 SOURCES를 실제 위치로 바꾼다.
- 결과는 농도가 아니라 상대 위험도(1~5)로만 쓴다(기획안 리스크 대응과 동일).
"""
import json
import math
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "output"

# 가정값: 대구염색산업단지 대략 중심 부근의 가상 배출원 3곳 (위도, 경도, 상대 배출강도)
SOURCES = [
    (35.8845, 128.5655, 1.0),
    (35.8830, 128.5690, 0.7),
    (35.8860, 128.5625, 0.5),
]

# Pasquill-Gifford 안정도별 확산 계수 (Briggs 농촌 식, x는 m)
BRIGGS = {
    "B": (lambda x: 0.16 * x / np.sqrt(1 + 0.0001 * x), lambda x: 0.12 * x),
    "D": (lambda x: 0.08 * x / np.sqrt(1 + 0.0001 * x), lambda x: 0.06 * x / np.sqrt(1 + 0.0015 * x)),
    "F": (lambda x: 0.04 * x / np.sqrt(1 + 0.0001 * x), lambda x: 0.016 * x / (1 + 0.0003 * x)),
}


def stability(speed: float, period: str) -> str:
    """풍속과 낮/밤으로 대기안정도를 단순 판정한다.

    밤에 바람이 약하면 안정(F) → 냄새가 퍼지지 않고 지면에 깔린다.
    주민이 말하는 '새벽에 가장 심하다'를 설명하는 핵심 변수다.
    """
    if period == "night":
        return "F" if speed < 3 else "D"
    return "B" if speed < 3 else "D"


def plume_grid(wind_from_deg: float, speed: float, period: str,
               cell_m: float = 50.0, half_size_m: float = 2500.0):
    cls = stability(speed, period)
    sy_f, sz_f = BRIGGS[cls]
    lat0, lon0 = SOURCES[0][0], SOURCES[0][1]
    m_per_deg_lat = 111_320.0
    m_per_deg_lon = 111_320.0 * math.cos(math.radians(lat0))

    xs = np.arange(-half_size_m, half_size_m, cell_m)
    gx, gy = np.meshgrid(xs, xs)  # 동(+x), 북(+y) 방향 미터
    # 바람이 '불어 가는' 방향 단위벡터 (기상 풍향은 불어 오는 방향)
    to_rad = math.radians((wind_from_deg + 180) % 360)
    ux, uy = math.sin(to_rad), math.cos(to_rad)

    conc = np.zeros_like(gx)
    h = 15.0  # 가정값: 유효 배출 높이(m)
    for slat, slon, q in SOURCES:
        sx = (slon - lon0) * m_per_deg_lon
        sy = (slat - lat0) * m_per_deg_lat
        dx, dy = gx - sx, gy - sy
        down = dx * ux + dy * uy          # 바람 방향 거리
        cross = -dx * uy + dy * ux        # 옆 방향 거리
        mask = down > 1
        d = np.where(mask, down, 1)
        sy_, sz_ = sy_f(d), sz_f(d)
        c = q / (2 * math.pi * max(speed, 0.5) * sy_ * sz_) \
            * np.exp(-cross**2 / (2 * sy_**2)) * 2 * np.exp(-h**2 / (2 * sz_**2))
        conc += np.where(mask, c, 0)

    # 상대 위험도 1~5: 0은 제외하고 로그 스케일 5등분 (절대 농도로 해석하지 않는다)
    risk = np.zeros_like(conc, dtype=int)
    pos = conc > conc.max() * 1e-3 if conc.max() > 0 else np.zeros_like(conc, bool)
    if pos.any():
        lg = np.log10(conc[pos])
        edges = np.linspace(lg.min(), lg.max(), 6)
        risk[pos] = np.clip(np.digitize(lg, edges[1:-1]) + 1, 1, 5)

    features = []
    for (i, j), r in np.ndenumerate(risk):
        if r == 0:
            continue
        x0, y0 = gx[i, j], gy[i, j]
        lon_a, lat_a = lon0 + x0 / m_per_deg_lon, lat0 + y0 / m_per_deg_lat
        lon_b, lat_b = lon0 + (x0 + cell_m) / m_per_deg_lon, lat0 + (y0 + cell_m) / m_per_deg_lat
        features.append({
            "type": "Feature",
            "properties": {"risk": int(r), "label": "가상 샘플(예측·상대 위험도)"},
            "geometry": {"type": "Polygon", "coordinates": [[
                [lon_a, lat_a], [lon_b, lat_a], [lon_b, lat_b], [lon_a, lat_b], [lon_a, lat_a]]]},
        })
    return cls, {"type": "FeatureCollection", "features": features}


def main() -> None:
    wind = float(sys.argv[1]) if len(sys.argv) > 1 else 315.0
    speed = float(sys.argv[2]) if len(sys.argv) > 2 else 1.5
    period = sys.argv[3] if len(sys.argv) > 3 else "night"
    cls, fc = plume_grid(wind, speed, period)
    OUT.mkdir(exist_ok=True)
    tag = f"{int(wind)}deg_{speed}ms_{period}"
    gj = OUT / f"plume_{tag}.geojson"
    gj.write_text(json.dumps(fc, ensure_ascii=False))

    import folium
    colors = {1: "#ffffb2", 2: "#fecc5c", 3: "#fd8d3c", 4: "#f03b20", 5: "#bd0026"}
    m = folium.Map(location=[SOURCES[0][0], SOURCES[0][1]], zoom_start=14, tiles="OpenStreetMap")
    folium.GeoJson(fc, style_function=lambda f: {
        "fillColor": colors[f["properties"]["risk"]], "color": None, "fillOpacity": 0.45}).add_to(m)
    for slat, slon, _ in SOURCES:
        folium.CircleMarker([slat, slon], radius=4, color="black", tooltip="가상 배출원").add_to(m)
    html = OUT / f"plume_{tag}.html"
    m.save(str(html))

    counts = {r: sum(1 for f in fc["features"] if f["properties"]["risk"] == r) for r in range(1, 6)}
    print(f"조건: 풍향 {wind}° / 풍속 {speed} m/s / {period} → 안정도 {cls}")
    print(f"위험도별 격자 수(50m 칸): {counts}")
    print(f"저장: {gj.relative_to(ROOT)} , {html.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
