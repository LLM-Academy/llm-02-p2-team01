"""매일 다시 학습한 모델(backend/forecast_model.json)을 forecast_models 표에 올린다. GitHub Actions(train.yml)가 학습 뒤에 부른다.

실행: python -X utf8 scripts/upload_model.py
필요: 환경 변수 SUPABASE_URL, SUPABASE_SECRET_KEY (backend/db.py 와 같다)
- 7일보다 오래된 모델은 지운다(표가 커지지 않게). 가장 최근 하나는 늘 남는다.
"""
import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from backend.db import get_db  # noqa: E402

KEEP = timedelta(days=7)


def main() -> None:
    model = json.loads((ROOT / "backend" / "forecast_model.json").read_text(encoding="utf-8"))
    db = get_db()
    db.table("forecast_models").insert({"period_start": model["period"][0], "period_end": model["period"][1],
                                        "test_auc": model["test_auc"], "model": model}).execute()
    db.table("forecast_models").delete().lt("trained_at", (datetime.now(timezone.utc) - KEEP).isoformat()).execute()
    print(f"올림: 학습 자료 {model['period'][0]} ~ {model['period'][1]}, 시험 AUC {model['test_auc']}")


if __name__ == "__main__":
    main()
