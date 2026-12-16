"""알림 설정을 못 불러왔을 때 원래 설정을 덮어쓰지 않고, 로그아웃하면 이 기기 알림 등록을 푸는지 확인한다. 날씨 자료는 끊겨도 다시 받는다."""
import json
import shutil
import subprocess
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import MagicMock, patch

import requests

from scripts import fetch_asos

ROOT = Path(__file__).resolve().parents[1]
NODE = shutil.which("node")


def run(file: str, js: str):
    code = (ROOT / "prototype" / file).read_text(encoding="utf-8")
    return json.loads(subprocess.run([NODE, "-e", js.replace("CODE;", code + "\n")], capture_output=True, text=True, encoding="utf-8", check=True).stdout)


@unittest.skipUnless(NODE, "node 가 없어 건너뛴다")
class ScreenTest(unittest.TestCase):
    def test_failed_settings_show_retry_not_defaults(self):
        out = run("alerts.js", """
let n = 0; const els = { al: { innerHTML: "", classList: { add() {}, remove() {} } }, alRetry: {} }, $ = id => els[id];
const S = { logged: true, token: "t" }, window = {}, navigator = {}, location = { search: "" };
const sb = { auth: { getSession: async () => ({ data: {} }) } }, toast = () => {};
globalThis.fetch = () => { n++; return n > 20 ? new Promise(() => {}) : Promise.resolve({ ok: false }); };
CODE;
const wait = () => new Promise(r => setTimeout(r, 50));
(async () => { renderAlerts(); await wait(); const a = [n, AL, els.al.innerHTML.includes("다시 불러오기"), els.al.innerHTML.includes("alSave")];
  els.alRetry.onclick(); await wait(); console.log(JSON.stringify([...a, n])); })();""")
        self.assertEqual(out, [1, None, True, False, 2])  # 저장 단추가 없고, 누를 때만 다시 부른다

    def test_logout_unsubscribes_this_device(self):
        out = run("usermenu.js", """
const document = { getElementById: () => 1 }, log = [], window = globalThis, localStorage = { getItem: () => "1", removeItem: k => log.push(k) };
window.Capacitor = { isNativePlatform: () => true, nativePromise: async (p, m) => { log.push(m); } };
Object.defineProperty(globalThis, "navigator", { value: { serviceWorker: { getRegistration: async () => ({ pushManager: { getSubscription: async () => ({ unsubscribe: () => log.push("web") }) } }) } } });
CODE;
SUMGIL_MENU.clear(); setTimeout(() => console.log(JSON.stringify(log)), 50);""")
        self.assertEqual(sorted(out), ["sumgil-app-push", "unregister", "web"])


class AsosRetryTest(unittest.TestCase):
    def get(self, *answers):
        with patch.object(fetch_asos.requests, "get", side_effect=answers), patch.object(fetch_asos.time, "sleep"):
            return fetch_asos.fetch("SECRET", "143", date(2026, 12, 8), date(2026, 12, 9))

    def test_retries_then_gives_up_without_the_key(self):
        ok = MagicMock(json=lambda: {"response": {"header": {"resultCode": "00"}, "body": {"items": {"item": [1]}}}})
        bad = requests.ConnectionError("...serviceKey=SECRET")
        self.assertEqual(self.get(bad, ok), [1])
        with self.assertRaises(SystemExit) as e:
            self.get(bad, bad, bad)
        self.assertNotIn("SECRET", str(e.exception))


if __name__ == "__main__":
    unittest.main()
