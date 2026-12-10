"""숨길 관리자(admin) 계정을 만든다. 공용 DB에 계정이 생기니 팀장만 실행한다.

python -X utf8 scripts/create_admin.py admin@example.com
비밀번호는 화면에 보이지 않게 입력받고 어디에도 남기지 않는다.
"""
import getpass
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from backend.db import get_db  # noqa: E402


def main() -> None:
    email = (sys.argv[1] if len(sys.argv) > 1 else "").strip().lower()
    if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
        sys.exit("이메일을 넣어 주세요. 예: python -X utf8 scripts/create_admin.py admin@example.com")
    password = getpass.getpass("비밀번호(12자 이상): ")
    if len(password) < 12 or password != getpass.getpass("한 번 더: "):
        sys.exit("비밀번호가 12자보다 짧거나 두 번 쓴 값이 달라요.")
    db = get_db()
    user = db.auth.admin.create_user({"email": email, "password": password, "email_confirm": True}).user
    try:
        db.table("profiles").upsert({"id": user.id, "role": "admin"}).execute()
    except Exception:
        db.auth.admin.delete_user(user.id)  # 역할 없는 반쪽 계정이 남지 않게
        raise
    print("만들었어요.")


if __name__ == "__main__":
    main()
