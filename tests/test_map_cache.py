"""3D 지도가 지도 자료를 받을 때, 배포 사이트에서는 브라우저가 저장해 둔 것을 다시 쓰는지 본다(화면 코드의 약속 확인).

주소 끝에 매번 다른 숫자를 붙이면 열 때마다 지도 자료(압축 기준 약 3.2MB)를 처음부터 다시 받는다.
내 컴퓨터에서만 숫자를 붙이고, 배포 사이트에서는 붙이지 않는다.
어느 주소가 '내 컴퓨터'인지 가르는 규칙은 node 로 화면 코드를 직접 돌려 확인한다. node 가 없는 컴퓨터에서는 그 테스트만 건너뛴다.

실행: .venv/bin/python -m unittest discover -s tests
"""
import json
import re
import shutil
import subprocess
import unittest
from pathlib import Path

HTML = (Path(__file__).resolve().parents[1] / "prototype" / "index.html").read_text(encoding="utf-8")
FILES = ("data.js", "layers.js", "nearby.js", "buildings.bin", "bldnames.json", "places.json")


def find_node():
    for c in (shutil.which("node"), str(Path.home() / ".local" / "node" / "bin" / "node")):
        if c and Path(c).exists():
            return c
    return None


NODE = find_node()


def version_tag(host: str) -> str:
    """화면 코드에서 SUMGIL_V 를 정하는 부분만 떼어, 그 주소(host)로 열었을 때의 값을 돌려준다."""
    i = HTML.index("(function () {\n  var h = location.hostname;")
    code = HTML[i:HTML.index("})();", i) + 5]
    run = f"globalThis.window = globalThis; globalThis.location = {{ hostname: {json.dumps(host)} }};\n{code}\nconsole.log(JSON.stringify(SUMGIL_V));"
    out = subprocess.run([NODE, "-e", run], capture_output=True, text=True, timeout=30)
    if out.returncode:
        raise AssertionError(out.stderr)
    return json.loads(out.stdout)


class MapDataCacheTest(unittest.TestCase):
    def test_no_data_request_adds_a_fresh_number_itself(self):
        """지도 자료 주소에 그때그때 숫자를 직접 붙이는 곳이 없다."""
        made = re.findall(r"\?v=['\"]\s*\+\s*Date\.now\(\)[^\n]*", HTML)
        self.assertEqual(len(made), 1)  # 숫자를 만드는 곳은 SUMGIL_V 를 정하는 한 줄뿐
        self.assertIn("window.SUMGIL_V = local ?", HTML[HTML.index(made[0]) - 40:HTML.index(made[0])])

    def test_every_data_file_uses_the_shared_tag(self):
        """자료 파일 여섯 개가 모두 같은 꼬리말(SUMGIL_V)을 쓴다."""
        for name in FILES:
            with self.subTest(name=name):
                self.assertRegex(HTML, rf"data/{re.escape(name)}['\"] \+ SUMGIL_V")

    def test_tag_is_set_before_the_first_data_file(self):
        """꼬리말을 정한 뒤에 첫 자료 파일을 부른다."""
        self.assertLess(HTML.index("window.SUMGIL_V ="), HTML.index("data/data.js' + SUMGIL_V"))


@unittest.skipUnless(NODE, "node 가 없어 주소 가르기 테스트를 건너뛴다")
class LocalHostRuleTest(unittest.TestCase):
    def test_deployed_site_adds_nothing(self):
        """배포 사이트에서는 붙이지 않는다(브라우저가 저장해 둔 자료를 다시 쓴다)."""
        for host in ("soomgil-daegu.vercel.app", "example.com", "172.32.0.1", "11.0.0.1", "localhost.example.com"):
            with self.subTest(host=host):
                self.assertEqual(version_tag(host), "")

    def test_own_computer_always_reads_fresh(self):
        """내 컴퓨터(localhost · 집 안 주소 · 파일로 열기)에서는 매번 새로 읽는다."""
        for host in ("localhost", "127.0.0.1", "[::1]", "", "192.168.0.12", "10.0.0.5", "172.16.3.4", "172.31.255.1", "sumgil.localhost", "mac.local"):
            with self.subTest(host=host):
                self.assertRegex(version_tag(host), r"^\?v=\d+$")


if __name__ == "__main__":
    unittest.main()
