"""브라우저 웹 푸시 키(VAPID)를 만들어 .env 에 넣는다. 키 값은 화면에 출력하지 않는다.

실행: python -X utf8 scripts/make_vapid.py
- 이미 키가 있으면 바꾸지 않는다(바꾸면 지금까지 구독한 기기가 모두 끊긴다).
- 배포 서버에는 Vercel 환경 변수에 VAPID_PUBLIC_KEY, VAPID_PRIVATE_KEY 를 .env 와 같은 값으로 넣는다.
"""
import base64
import re
from pathlib import Path

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec

ENV = Path(__file__).resolve().parents[1] / ".env"
b64 = lambda b: base64.urlsafe_b64encode(b).rstrip(b"=").decode()


def make() -> tuple[str, str]:
    key = ec.generate_private_key(ec.SECP256R1())
    private = b64(key.private_numbers().private_value.to_bytes(32, "big"))
    public = b64(key.public_key().public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint))
    return public, private


def main() -> None:
    text = ENV.read_text(encoding="utf-8") if ENV.exists() else ""
    if re.search(r"^VAPID_PRIVATE_KEY=\S", text, re.M):
        print("이미 VAPID 키가 있어서 그대로 뒀어요.")
        return
    public, private = make()
    text = re.sub(r"^VAPID_(PUBLIC|PRIVATE)_KEY=.*\n?", "", text, flags=re.M).rstrip("\n")
    ENV.write_text(f"{text}\nVAPID_PUBLIC_KEY={public}\nVAPID_PRIVATE_KEY={private}\n", encoding="utf-8")
    print(".env 에 VAPID_PUBLIC_KEY, VAPID_PRIVATE_KEY 를 넣었어요(값은 출력하지 않아요).")


if __name__ == "__main__":
    main()
