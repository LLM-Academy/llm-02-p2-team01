"""점검한 날과 센서가 고장 난 기간의 값이 학습 정답에서 빠지는지 본다(1216_bad_periods.csv, load_bad)."""
import csv
import unittest

from scripts import train_forecast_model as T


class BadPeriodTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.vals = T.load_values()

    def days(self, node, item):
        return {tm[:8] for tm, _ in self.vals[(node, item)]}

    def test_check_day_is_removed_but_next_day_stays(self):
        days = self.days("16", "H₂S")  # 2026-06-19 점검
        self.assertNotIn("20260619", days)
        self.assertLessEqual({"20260618", "20260620"}, days)

    def test_broken_h2s_removes_all_items(self):
        for item in T.ITEMS:  # 15번 H₂S 센서는 2026-09-02 에 교체했다
            days = self.days("15", item)
            self.assertFalse({"20260707", "20260801", "20260902"} & days)
            self.assertIn("20260903", days)

    def test_broken_nh3_keeps_other_items(self):
        self.assertNotIn("20260201", self.days("16", "NH₃"))
        self.assertIn("20260201", self.days("16", "H₂S"))

    def test_table_uses_known_sensors_and_no_place_names(self):
        base = T.ROOT / "data" / "raw" / "odor_sensor"
        nodes = {r["node"] for r in csv.DictReader((base / "nodes.csv").read_text(encoding="utf-8").splitlines())}
        rows = list(csv.DictReader((base / "1216_bad_periods.csv").read_text(encoding="utf-8").splitlines()))
        self.assertTrue(rows)
        for r in rows:
            self.assertIn(r["node"], nodes)
            self.assertIn(r["item"], ("전체", *T.ITEMS))
            self.assertLessEqual(r["from"], r["to"])
        self.assertEqual(set(rows[0]), {"node", "item", "from", "to", "reason", "log_no"})


if __name__ == "__main__":
    unittest.main()
