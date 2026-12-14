"""구청 화면(prototype/screens/public.html)의 동 단계와 설명 문구가 서버 계산식과 맞는지 본다.

- 실시간 현황·시간별 예보·의심 구역 표는 같은 화면의 3D 지도(구청 지도)처럼 서버 예보(/api/forecast)의 제보 반영 전 단계를 쓴다.
- 단계 설명의 OU 경계와 센서 동·나머지 동 설명은 서버 계산식과 같다.
- 예측 검증의 정답 기준은 검증 코드와 같다.
"""
import json
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HTML = (ROOT / "prototype" / "screens" / "public.html").read_text(encoding="utf-8")
MAP = (ROOT / "prototype" / "index.html").read_text(encoding="utf-8")


class OfficerForecastLevelsTest(unittest.TestCase):
    def test_tables_use_server_forecast(self):
        self.assertIn('fetch("/api/forecast"', HTML)
        lv = re.search(r"const lvOf = .*", HTML).group(0)
        self.assertIn("FC[zid].byHour[t.hour]", lv)
        self.assertIn("isLiveT(t)", lv, "지난 기록 칸은 확산 단계 그대로")
        self.assertIn("diffLv(t, zid)", lv, "예보를 못 받으면 확산 단계로")

    def test_same_value_as_officer_map(self):
        # 구청 지도는 제보 반영 전 단계(base_risk)를 칠한다. 표도 같은 값을 써야 지도 색과 맞는다
        self.assertIn("IS_OFFICER ? h.base_risk : h.risk", MAP)
        self.assertIn("h.base_risk != null ? h.base_risk : h.risk", HTML)

    def test_legend_matches_level_edges(self):
        # 확산 계산·센서 동 모델·검증 정답이 모두 같은 OU 경계를 쓴다(backend/odor_units.py)
        from backend.odor_units import OU_EDGES
        model = json.loads((ROOT / "backend" / "forecast_model.json").read_text(encoding="utf-8"))
        self.assertEqual(model["edges"], OU_EDGES)
        edges = "·".join(f"{e:g}" for e in OU_EDGES)
        self.assertIn(f"악취 농도({edges} OU 기준", HTML)
        self.assertIn(f"악취 농도({edges} OU)로 나누며, 센서가 있는 동은 센서로 학습한 모델이", HTML, "리포트 주석")
        self.assertNotIn("냄새 의심 확률", HTML)

    def test_verify_answer_rule_matches_server(self):
        from backend.odor_units import OU_EDGES
        src = (ROOT / "backend" / "verify.py").read_text(encoding="utf-8")
        self.assertIn('3단계 이상이면 "냄새 의심"', src)
        self.assertIn(f"3단계({OU_EDGES[1]:g} OU) 이상이면 '냄새 의심'", HTML)
        self.assertNotIn("상위 10%", HTML)
        self.assertNotIn("상위 1%를", HTML)


if __name__ == "__main__":
    unittest.main()
