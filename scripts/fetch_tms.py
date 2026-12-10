"""굴뚝 자동측정기기(TMS) 측정결과: 키가 되는지 확인하고 대구 자료를 받아 둔다.

실행: .venv/Scripts/python -X utf8 scripts/fetch_tms.py   (Mac: .venv/bin/python)
결과: data/raw/tms/tms_daegu_<시각>.json
필요: .env 의 TMS_KEY (비우면 DATA_GO_KR_KEY). '한국환경공단_굴뚝 자동측정기기 측정결과' 활용신청이 승인된 계정의 일반 인증키(Decoding).

- 데이터 라벨: 공개 데이터(한국환경공단 굴뚝 자동측정기기). 사업장 이름은 구청 화면에만 "의심 후보"로 쓴다.
- 키 값은 출력하지 않는다.
shortcut: 지금은 대구 첫 페이지만 받아 키와 응답 모양을 확인한다. 배출량 보정에 쓸 때 사업장·항목별로 나눠 받는다.
"""
import json
import os
from datetime import datetime
from pathlib import Path

import requests
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]


def main() -> None:
    load_dotenv(ROOT / ".env")
    key = os.getenv("TMS_KEY") or os.getenv("DATA_GO_KR_KEY")
    if not key:
        raise SystemExit(".env 에 TMS_KEY 를 넣어 주세요(비우면 DATA_GO_KR_KEY 를 써요).")
    base = os.getenv("TMS_API_ENDPOINT") or "https://apis.data.go.kr/B552584/cleansys"
    r = requests.get(f"{base}/rltmMesureResult", timeout=30,
                     params={"serviceKey": key, "returnType": "json", "numOfRows": 100, "pageNo": 1, "areaNm": "대구"})
    text = r.text.replace(key, "***")
    if r.status_code != 200 or "SERVICE_KEY" in text:
        raise SystemExit(f"받지 못했어요({r.status_code}). 키가 이 API에 승인된 계정의 것인지 확인해 주세요.\n{text[:300]}")
    try:
        body = r.json()["response"]["body"]
    except (ValueError, KeyError):
        raise SystemExit(f"응답 모양이 달라요:\n{text[:300]}")
    out = ROOT / "data" / "raw" / "tms" / f"tms_daegu_{datetime.now():%Y%m%d_%H%M}.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(body, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"키 정상 · 전체 {body.get('totalCount')}건 중 {len(body.get('items') or [])}건 저장: {out.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
