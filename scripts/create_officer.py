"""구청 담당자 계정을 만든다. 관리자만 실행한다(공용 DB에 계정이 생긴다).

python -X utf8 scripts/create_officer.py seogu_env_01
비밀번호는 화면에 보이지 않게 입력받고 어디에도 남기지 않는다.
"""
import getpass
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from backend.db import get_db  # noqa: E402
from backend.officers import OFFICER_DOMAIN  # noqa: E402


def main() -> None:
    login_id = (sys.argv[1] if len(sys.argv) > 1 else "").strip().lower()
    if not re.fullmatch(r"[a-z0-9_]{3,30}", login_id):
        sys.exit("아이디는 영어 소문자, 숫자, _ 로 3~30자예요. 예: seogu_env_01")
    password = getpass.getpass("비밀번호(10자 이상): ")
    if len(password) < 10 or password != getpass.getpass("한 번 더: "):
        sys.exit("비밀번호가 10자보다 짧거나 두 번 쓴 값이 달라요.")
    db = get_db()
    user = db.auth.admin.create_user({"email": f"{login_id}@{OFFICER_DOMAIN}", "password": password, "email_confirm": True}).user
    db.table("profiles").upsert({"id": user.id, "role": "officer"}).execute()
    print(f"만들었어요: {login_id}")


if __name__ == "__main__":
    main()
