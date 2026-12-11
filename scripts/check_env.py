"""숨길 개발 환경 점검 스크립트.

실행: python -X utf8 scripts/check_env.py  (가상환경을 켠 상태, Windows·Mac 같음)
설치된 패키지와 .env에 넣은 API 키 존재 여부(값은 출력하지 않음)를 확인한다.
"""
import importlib
import os
import shutil
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

PACKAGES = [
    ("pandas", "표 데이터 정제"),
    ("numpy", "수치 계산"),
    ("scipy", "확산 모델 수식"),
    ("shapely", "도형 연산"),
    ("pyproj", "좌표계 변환(EPSG:5186 ↔ 4326)"),
    ("folium", "2D 지도 미리보기"),
    ("windrose", "바람장미 그림"),
    ("rasterio", "지형 파일 읽기, 건물 격자 만들기"),
    ("matplotlib", "분석 그림"),
    ("fastapi", "백엔드 API"),
    ("uvicorn", "백엔드 실행"),
    ("supabase", "DB 연결"),
    ("requests", "공공 API 호출"),
    ("dotenv", ".env에서 키 읽기"),
    ("pywebpush", "브라우저 알림 보내기"),
]

KEYS = ["DATA_GO_KR_KEY", "VWORLD_KEY", "KMA_AWS_KEY", "SUPABASE_URL", "SUPABASE_SECRET_KEY", "GROQ_API_KEY", "CRON_SECRET", "TMS_KEY",
        "VAPID_PUBLIC_KEY", "VAPID_PRIVATE_KEY", "KAKAO_REST_API_KEY", "KAKAO_CLIENT_SECRET", "FCM_SERVICE_ACCOUNT"]


def main() -> None:
    print("== Python 패키지 ==")
    for mod, why in PACKAGES:
        try:
            m = importlib.import_module(mod)
            print(f"  [OK]  {mod:<10} {getattr(m, '__version__', ''):<10} {why}")
        except Exception as e:  # noqa: BLE001
            print(f"  [없음] {mod:<10} {why} ({e.__class__.__name__})")

    print("\n== 외부 프로그램 ==")
    for name, cmd in [("node", ["node", "--version"]), ("git", ["git", "--version"]),
                      ("gh", ["gh", "--version"]), ("codex", ["codex", "--version"])]:
        if shutil.which(name):
            out = subprocess.run(cmd, capture_output=True, text=True).stdout.splitlines()
            print(f"  [OK]  {name:<10} {out[0] if out else ''}")
        else:
            print(f"  [없음] {name}")
    blender = Path("/Applications/Blender.app/Contents/MacOS/Blender")
    print(f"  [{'OK' if blender.exists() else '없음'}]  Blender")

    print("\n== API 키 (.env, 값은 표시하지 않음) ==")
    try:
        from dotenv import load_dotenv
        load_dotenv(ROOT / ".env")
    except ImportError:
        pass
    for k in KEYS:
        print(f"  [{'있음' if os.getenv(k) else '아직 없음'}] {k}")


if __name__ == "__main__":
    main()
