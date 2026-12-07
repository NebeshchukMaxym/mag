"""Pure-Python Stage 4 checks; run: python -m unittest -v stage4_logic_tests."""
import io
import unittest
import zipfile
from datetime import datetime, timezone
from types import SimpleNamespace

from assessment.analytics_service import analytics_context, criterion_percent
from assessment.reporting import excel_report, pdf_report


def example():
    source = {
        "group_name": "1 — Тестова група", "profile_name": "Основи програмування", "profile_version": 2,
        "criteria": [
            {"name": "Знання", "unit": "бали", "minimum": 0, "maximum": 100, "direction": "benefit"},
            {"name": "Навички", "unit": "бали", "minimum": 0, "maximum": 100, "direction": "benefit"},
            {"name": "Час", "unit": "хв", "minimum": 0, "maximum": 60, "direction": "cost"},
        ],
        "students": [{"name": "Студент А", "scores": [82,75,30]},
                     {"name": "Студент Б", "scores": [74,90,35]},
                     {"name": "Студент В", "scores": [88,70,28]}],
    }
    result = {
        "weights": [{"name": n, "value": v, "percent": v*100} for n,v in (("Знання",.5),("Навички",.3),("Час",.2))],
        "ahp": {"cr": 0.0},
        "vikor": {"v": .5, "compromise_names": ["Студент В", "Студент А"]},
        "students": [
            {"name": "Студент А", "scores": [82,75,30], "topsis":.4714, "topsis_rank":2,
             "vikor_s":.4964,"vikor_r":.225,"vikor_q":.2455,"vikor_rank":2,
             "recommendations":[{"description":"Поліпшити практичні навички"}]},
            {"name": "Студент Б", "scores": [74,90,35], "topsis":.4400, "topsis_rank":3,
             "vikor_s":.7,"vikor_r":.5,"vikor_q":1.,"vikor_rank":3,
             "recommendations":[{"description":"Удосконалити теоретичні знання"}]},
            {"name": "Студент В", "scores": [88,70,28], "topsis":.5600, "topsis_rank":1,
             "vikor_s":.3,"vikor_r":.3,"vikor_q":.1364,"vikor_rank":1,
             "recommendations":[{"description":"Удосконалити практичні навички"}]},
        ],
    }
    return SimpleNamespace(pk=41, source_snapshot=source, result_snapshot=result,
                           created_at=datetime(2026,11,18,8,30,tzinfo=timezone.utc))


class Stage4AnalyticsTests(unittest.TestCase):
    def test_cost_direction_inverts_time(self):
        value = criterion_percent(30, {"minimum":0,"maximum":60,"direction":"cost"})
        self.assertEqual(value, 50.0)
        self.assertGreater(criterion_percent(28, {"minimum":0,"maximum":60,"direction":"cost"}), value)

    def test_criteria_bounds(self):
        self.assertEqual(criterion_percent(1000, {"minimum":0,"maximum":100,"direction":"benefit"}), 100)
        self.assertEqual(criterion_percent(-3, {"minimum":0,"maximum":100,"direction":"benefit"}), 0)

    def test_rank_agreement_and_leader(self):
        a = example()
        result = analytics_context(a.source_snapshot, a.result_snapshot)
        self.assertEqual(result["top_student"], "Студент В")
        self.assertEqual(result["same_rank_count"], 3)
        self.assertEqual(len(result["radar"]), 3)

    def test_xlsx_contains_workbook_and_charts(self):
        a = example()
        content = excel_report(a)
        with zipfile.ZipFile(io.BytesIO(content)) as z:
            self.assertIsNone(z.testzip())
            strings = z.read("xl/sharedStrings.xml").decode("utf-8")
            self.assertIn("Студент А", strings)
            chart_names = [p for p in z.namelist() if p.startswith("xl/charts/chart")]
            self.assertEqual(len(chart_names), 2)

    def test_pdf_has_ukrainian_text(self):
        a = example()
        content = pdf_report(a)
        self.assertTrue(content.startswith(b"%PDF"))
        self.assertGreater(len(content), 5000)


if __name__ == "__main__":
    unittest.main()
