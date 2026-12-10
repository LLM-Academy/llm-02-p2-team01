"""건축물대장 표제부(국토교통부 건축HUB) — 예보하는 동(서구 + 북구 아래쪽)의 건물 이름·높이·층수·주용도·지붕.

실행: .venv/bin/python scripts/fetch_bldrgst.py
결과: data/raw/bldrgst/<법정동코드 8자리>.json   동마다 한 파일(다 받은 동은 건너뛰어 이어 받기가 된다)
필요: .env 의 DATA_GO_KR_KEY  (공공데이터포털에서 '국토교통부_건축HUB_건축물대장정보 서비스' 활용 신청)

- 한 번에 100건이라 동마다 쪽을 넘겨 받는다. 21개 동에 1,500번쯤 부른다(하루 호출 한도 안).
- 받는 동 목록은 data/raw/boundary 가 아니라 화면 자료(prototype/data/data.js)의 동 목록을 따른다 — 화면에 있는 동만 필요해서다.
- 건물 모양에는 지번이 없어서, 지번 경계(scripts/fetch_parcels.py)로 건물이 놓인 지번을 찾아 이 자료와 잇는다.
- 주소(지번·도로명)는 건물 자리이지 사람 정보가 아니다. 소유자 같은 개인정보는 표제부에 없다. 화면에 필요한 항목(KEEP)만 남긴다.
- 데이터 라벨: 공개 데이터(국토교통부 건축물대장 표제부, 공공데이터포털).
- 키 값은 출력하지 않는다.
"""
import json
import os
import time
import xml.etree.ElementTree as ET
from pathlib import Path

import requests
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data" / "raw" / "bldrgst"
URL = "https://apis.data.go.kr/1613000/BldRgstHubService/getBrTitleInfo"
KEEP = ("platGbCd", "bun", "ji", "regstrKindCdNm", "mainAtchGbCdNm", "bldNm", "dongNm", "mainPurpsCdNm", "heit", "grndFlrCnt",
        "roofCdNm", "strctCdNm", "archArea", "totArea", "useAprDay",
        "platPlc", "newPlatPlc")  # 지번·도로명 주소: 장소 찾기(scripts/export_address.py)에 쓴다


def zone_codes() -> list[tuple[str, str]]:
    s = (ROOT / "prototype" / "data" / "data.js").read_text()
    return [(z["id"], z["name"]) for z in json.loads(s[s.index("{"):s.rindex("}") + 1])["zones"]]


def page(key: str, emd: str, no: int) -> tuple[int, list[dict]]:
    """한 쪽 받기 → (전체 건수, 항목들). 서버가 자주 끊겨 여러 번 다시 부른다."""
    last = ""
    for attempt in range(8):
        try:
            r = requests.get(URL, params=dict(serviceKey=key, sigunguCd=emd[:5], bjdongCd=emd[5:] + "00", numOfRows=100, pageNo=no), timeout=60)
            if r.status_code == 200 and r.text.lstrip().startswith("<response"):
                root = ET.fromstring(r.text)
                if root.findtext("header/resultCode") == "00":
                    items = [{c.tag: (c.text or "").strip() for c in it if c.tag in KEEP} for it in root.iter("item")]
                    return int(root.findtext("body/totalCount") or 0), items
            last = f"{r.status_code} {r.text[:120]}".replace(key, "***")
        except (requests.RequestException, ET.ParseError) as e:
            last = type(e).__name__
        time.sleep(3 * (attempt + 1))
    raise RuntimeError(f"{emd} {no}쪽을 받지 못함: {last}")


def main() -> None:
    load_dotenv(ROOT / ".env")
    key = os.getenv("DATA_GO_KR_KEY")
    if not key:
        raise SystemExit(".env 에 DATA_GO_KR_KEY 가 없습니다.")
    OUT.mkdir(parents=True, exist_ok=True)
    for emd, name in zone_codes():
        path = OUT / f"{emd}.json"
        if path.exists() and all(k in json.loads(path.read_text())["items"][0] for k in KEEP):  # 항목(KEEP)을 늘리면 다시 받는다
            print(f"  {name}: 이미 받음", flush=True)
            continue
        items, no, total = [], 1, None
        try:
            while total is None or len(items) < total:
                total, got = page(key, emd, no)
                if not got:
                    break
                items += got
                no += 1
                time.sleep(0.15)
        except RuntimeError as e:  # 이 동은 저장하지 않고 넘어간다(다음에 실행하면 다시 받는다)
            print(f"  {name}: 실패 — {e}", flush=True)
            continue
        path.write_text(json.dumps({"emd": emd, "name": name, "fetched": time.strftime("%Y-%m-%d %H:%M"), "items": items}, ensure_ascii=False))
        print(f"  {name}: {len(items):,}건 (전체 {total:,}건)", flush=True)


if __name__ == "__main__":
    main()
