"""국토지리정보원 수치표고모델(DEM 5m) → 확산 모델 격자(15m, 3km × 3km).

실행: .venv/bin/python scripts/dem_to_grid.py
입력: data/raw/dem/ 아래 파일 전부 (하위 폴더 포함, zip은 미리 풀어 둘 것)
      - 래스터: .tif .tiff .img .asc  (rasterio로 읽음)
      - 점 자료: .txt .xyz .csv       (한 줄에 x y z 세 값)
결과: data/processed/dem_grid.npz  (odor_model_v1.py 의 terrain() 이 자동으로 읽음)
      output/dem_check.png         (눈으로 확인하는 그림)

- 모델 중심은 염색산단 공장 좌표 평균(data/processed/factories_geo.csv)이다.
- 좌표계는 파일에 적힌 것을 쓰고, 없으면 한국에서 쓰는 좌표계 후보 중 이 지역이 파일 범위 안에 들어오는 것을 고른다.
- 데이터 라벨: 공개 데이터(국토지리정보원 수치표고모델, 또는 Copernicus GLO-30 DSM 30m).
- Copernicus 는 지표면 높이(DSM)라 큰 건물·나무 높이가 일부 섞인다.
"""
import math
from pathlib import Path

import numpy as np
import pandas as pd
from pyproj import Transformer

ROOT = Path(__file__).resolve().parents[1]
DEM_DIR = ROOT / "data" / "raw" / "dem"
OUT = ROOT / "data" / "processed" / "dem_grid.npz"
L, RES = 3000.0, 15.0
N = int(L / RES)
CANDIDATES = [5186, 5187, 5185, 5188, 5179, 5174, 5176, 2097, 32652]  # 중부·동부·서부·동해 원점, UTM-K, 옛 Bessel, UTM52N


def model_points():
    import sys
    sys.path.insert(0, str(ROOT / "scripts"))
    import geo_local as G  # 모델과 같은 현장 중심 투영
    xs = (np.arange(N) + 0.5) * RES - L / 2
    X, Y = np.meshgrid(xs, xs)
    lon, lat = G.to_lonlat(X, Y)
    return G.center(), lon, lat


def guess_crs(xmin, ymin, xmax, ymax, lat0, lon0):
    for epsg in CANDIDATES:
        x, y = Transformer.from_crs(4326, epsg, always_xy=True).transform(lon0, lat0)
        if xmin - 500 <= x <= xmax + 500 and ymin - 500 <= y <= ymax + 500:
            return epsg
    return None


def from_rasters(files, lon, lat, center):
    import rasterio
    z = np.full(lon.shape, np.nan)
    used = []
    for fp in files:
        with rasterio.open(fp) as ds:
            b = ds.bounds
            crs = ds.crs.to_epsg() if ds.crs else guess_crs(b.left, b.bottom, b.right, b.top, *center)
            if crs is None:
                print(f"  건너뜀(좌표계를 알 수 없음): {fp.name}")
                continue
            tx, ty = Transformer.from_crs(4326, crs, always_xy=True).transform(lon, lat)
            inside = (tx >= b.left) & (tx <= b.right) & (ty >= b.bottom) & (ty <= b.top) & np.isnan(z)
            if not inside.any():
                continue
            vals = np.array([v[0] for v in ds.sample(zip(tx[inside], ty[inside]))], dtype=float)
            if ds.nodata is not None:
                vals[vals == ds.nodata] = np.nan
            vals[vals < -100] = np.nan
            z[inside] = vals
            used.append(f"{fp.name}(EPSG:{crs})")
    return z, used


def from_points(files, lon, lat, center):
    from scipy.interpolate import griddata
    parts = []
    for fp in files:
        d = pd.read_csv(fp, sep=r"[\s,]+", header=None, engine="python", usecols=[0, 1, 2], comment="#")
        d = d.apply(pd.to_numeric, errors="coerce").dropna()
        parts.append(d.to_numpy())
    p = np.vstack(parts)
    crs = guess_crs(p[:, 0].min(), p[:, 1].min(), p[:, 0].max(), p[:, 1].max(), *center)
    if crs is None:
        raise SystemExit("점 자료의 좌표계를 알 수 없습니다. 파일 앞부분을 확인해 주세요.")
    tx, ty = Transformer.from_crs(4326, crs, always_xy=True).transform(lon, lat)
    pad = 200
    keep = (p[:, 0] > tx.min() - pad) & (p[:, 0] < tx.max() + pad) & (p[:, 1] > ty.min() - pad) & (p[:, 1] < ty.max() + pad)
    p = p[keep]
    if len(p) < 100:
        raise SystemExit("받은 점 자료가 모델 범위(염색산단 주변 3km)를 거의 덮지 못합니다. 도엽을 확인해 주세요.")
    z = griddata(p[:, :2], p[:, 2], (tx, ty), method="linear")
    return z, [f"{len(files)}개 점 파일(EPSG:{crs}, {len(p):,}점)"]


def main() -> None:
    files = [f for f in DEM_DIR.rglob("*") if f.is_file()]
    rast = [f for f in files if f.suffix.lower() in (".tif", ".tiff", ".img", ".asc")]
    pts = [f for f in files if f.suffix.lower() in (".txt", ".xyz", ".csv")]
    if not rast and not pts:
        raise SystemExit(f"{DEM_DIR.relative_to(ROOT)} 에 DEM 파일이 없습니다. zip이면 먼저 풀어 주세요.")
    center, lon, lat = model_points()
    z, used = from_rasters(rast, lon, lat, center) if rast else from_points(pts, lon, lat, center)

    miss = np.isnan(z).mean()
    print(f"사용한 파일: {', '.join(used)}")
    print(f"모델 범위 덮은 비율: {(1 - miss) * 100:.1f}%")
    if miss > 0.3:
        raise SystemExit("모델 범위의 30% 이상이 비어 있습니다. 옆 도엽도 받아 주세요.")
    if miss > 0:  # 빈 칸은 가까운 값으로 채운다
        from scipy.ndimage import distance_transform_edt
        idx = distance_transform_edt(np.isnan(z), return_distances=False, return_indices=True)
        z = z[tuple(idx)]
    print(f"높이 범위: {np.nanmin(z):.1f} ~ {np.nanmax(z):.1f} m (평균 {np.nanmean(z):.1f} m)")

    cop = any("Copernicus" in u for u in used)
    org = ("Copernicus GLO-30 DSM 30m, 유럽우주국 · 지표면 높이라 큰 건물·나무가 일부 섞임" if cop
           else "국토지리정보원 수치표고모델")
    OUT.parent.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(OUT, z=z.astype(np.float32), center=np.array(center), res=RES, L=L,
                        source=np.array(f"공개 데이터({org})"))
    print(f"저장: {OUT}")

    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    plt.rcParams["font.family"] = ["AppleGothic", "sans-serif"]
    fig, ax = plt.subplots(figsize=(6, 5.4))
    im = ax.imshow(z, origin="lower", extent=[-L / 2, L / 2, -L / 2, L / 2], cmap="terrain")
    ax.contour(np.linspace(-L / 2, L / 2, N), np.linspace(-L / 2, L / 2, N), z, levels=12, colors="k", linewidths=.4)
    ax.plot(0, 0, "r^", ms=9); ax.annotate("염색산단 중심", (0, 0), (60, 60), textcoords="offset points", color="r")
    ax.set_xlabel("동쪽 (m)"); ax.set_ylabel("북쪽 (m)"); fig.colorbar(im, label="높이 (m)")
    try:  # 위치 대조용: 금호강 근사선(서구·북구 경계)과 산단 구역
        import sys
        sys.path.insert(0, str(ROOT / "scripts"))
        import odor_model_v1 as om
        for i, l in enumerate(om.RIVER):
            a = np.array(l); ax.plot(a[:, 0], a[:, 1], "b-", lw=2, label="금호강 근사선(구 경계)" if i == 0 else None)
        for i, w in enumerate(om.WATER_OUT):
            a = np.array(w["poly"]); ax.fill(a[:, 0], a[:, 1], fc="none", ec="c", lw=1.4, label="하천 면(브이월드)" if i == 0 else None)
        for i, pk in enumerate(p for p in om.PARKS_OUT if p.get("dye")):
            a = np.array(pk["poly"]); ax.plot(a[:, 0], a[:, 1], "r--", lw=1.2, label="염색산단 공식 경계" if i == 0 else None)
        ax.legend(loc="lower left", fontsize=8)
    except Exception as e:
        print(f"(대조선 생략: {e})")
    ax.set_title(f"모델 범위의 실제 지형 ({'Copernicus 30m' if cop else '국토지리정보원 DEM'})")
    png = ROOT / "output" / "dem_check.png"
    png.parent.mkdir(exist_ok=True)
    fig.savefig(png, dpi=120, bbox_inches="tight")
    print(f"확인 그림: {png.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
