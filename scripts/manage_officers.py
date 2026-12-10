"""구청 담당자 명단 보기와 사용 중지·다시 사용. 관리자만 실행한다(공용 DB를 바꾼다).

python -X utf8 scripts/manage_officers.py list
python -X utf8 scripts/manage_officers.py off seogu_env_01
python -X utf8 scripts/manage_officers.py on seogu_env_01
계정을 지우지 않고 막는다. 막으면 다음 요청부터 담당자 화면과 API를 쓸 수 없다.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from backend.db import get_db  # noqa: E402


def main() -> None:
    cmd, login_id = (sys.argv[1:] + ["", ""])[:2]
    table = get_db().table("officers")
    if cmd == "list":
        for o in table.select("login_id,name,department,active,created_at").order("created_at").execute().data:
            print(f"{o['login_id']:<20} {o['name'] or '-':<8} {o['department'] or '-':<12} {'사용' if o['active'] else '중지'}")
    elif cmd in ("on", "off") and login_id:
        rows = table.update({"active": cmd == "on"}).eq("login_id", login_id.lower()).execute().data
        print(f"{'다시 사용' if cmd == 'on' else '사용 중지'}: {login_id}" if rows else f"없는 아이디예요: {login_id}")
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    main()
