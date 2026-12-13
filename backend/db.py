"""Supabase 연결. 비밀 키를 쓰므로 백엔드에서만 부른다.

연결 확인: python -X utf8 backend/db.py
"""
import os
from functools import lru_cache
from pathlib import Path

from dotenv import load_dotenv
from supabase import Client, create_client


@lru_cache
def get_db() -> Client:
    load_dotenv(Path(__file__).resolve().parents[1] / ".env")
    miss = [k for k in ("SUPABASE_URL", "SUPABASE_SECRET_KEY") if not os.getenv(k)]
    if miss:
        raise RuntimeError(f".env 에 {', '.join(miss)} 가 없습니다.")
    return create_client(os.environ["SUPABASE_URL"], os.environ["SUPABASE_SECRET_KEY"])


def pages(query) -> list[dict]:
    """Supabase 는 한 번에 1000줄까지만 준다. 끝까지 나눠 받는다(query 는 순서를 정해 둔다)."""
    out = []
    while True:
        rows = query.range(len(out), len(out) + 999).execute().data
        out += rows
        if len(rows) < 1000:
            return out


if __name__ == "__main__":
    print(f"연결됨: 동네 {len(get_db().table('zones').select('id').eq('active', True).execute().data)}곳 (22곳이면 정상, 배포 전에는 active 칸이 없어 오류)")
