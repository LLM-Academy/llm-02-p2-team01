"""구청 화면(prototype/screens/public.html)의 동 단계와 설명 문구가 서버 계산식과 맞는지 본다.

- 실시간 현황·시간별 예보·의심 구역 표는 같은 화면의 3D 지도(구청 지도)처럼 서버 예보(/api/forecast)의 제보 반영 전 단계를 쓴다.
- 단계 설명은 센서 동(학습 모델 확률 경계)과 나머지 동(확산 농도 경계)을 모두 적는다.
- 예측 검증의 정답 기준(상위 몇 %)은 학습·검증 코드와 같다.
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
        model = json.loads((ROOT / "backend" / "forecast_model.json").read_text(encoding="utf-8"))
        edges = "·".join(f"{round(e * 100):g}" for e in model["edges"])
        self.assertIn(f"냄새 의심 확률({edges}% 기준)", HTML)
        self.assertIn("1·3·10·15 OU 기준", HTML)
        self.assertIn("센서가 있는 동은 학습 모델이 낸 냄새 의심 확률을", HTML, "리포트 주석도 두 기준을 적는다")

    def test_verify_answer_rule_matches_training(self):
        top = int(re.search(r"^TOP = (\d+)", (ROOT / "scripts" / "train_forecast_model.py").read_text(encoding="utf-8"), re.M).group(1))
        self.assertIn(f"1년 가운데 상위 {100 - top}%를 넘으면", HTML)
        self.assertNotIn("상위 10%", HTML)


if __name__ == "__main__":
    unittest.main()
