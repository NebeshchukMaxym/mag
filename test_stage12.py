"""Stage 12: descriptive statistics, old snapshots, access and safe exports."""
import csv
import io
from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from .comparison_service import compare_snapshots, _average_ranks
from .models import AnalysisRun, CompetencyProfile, StudentGroup, Student, StudentAccess


def sample_result():
    return {
        "ahp": {"cr": 0.0, "is_consistent": True},
        "students": [
            {"name": "А", "student_id": 1, "competency_score": 73.5, "topsis": .4714, "vikor_q": .2455},
            {"name": "Б", "student_id": 2, "competency_score": 72.33, "topsis": .44, "vikor_q": 1.0},
            {"name": "В", "student_id": 3, "competency_score": 75.67, "topsis": .56, "vikor_q": .1364},
        ],
    }


class ComparisonMathTests(TestCase):
    def test_sample_has_all_three_agree_and_spearman_one(self):
        report = compare_snapshots({}, sample_result())
        self.assertTrue(report["all_agree"])
        self.assertEqual(report["discrepancy_count"], 0)
        self.assertEqual([p["rho"] for p in report["pairs"]], [1.0, 1.0, 1.0])
        self.assertEqual([r["topsis_rank"] for r in report["rows"]], [2, 3, 1])
        self.assertEqual(report["count"], 3)

    def test_reverse_order_yields_negative_correlation_and_three_reversals(self):
        data = sample_result()
        for i, row in enumerate(data["students"]):
            row["vikor_q"] = [0.0, .5, 1.0][i]
        report = compare_snapshots({}, data)
        pair = next(p for p in report["pairs"] if p["left"] == "TOPSIS" and p["right"] == "VIKOR")
        self.assertEqual(pair["rho"], -0.5)  # TOPSIS order В, А, Б vs VIKOR А, Б, В
        self.assertEqual(pair["reversals"], 2)
        self.assertGreater(report["discrepancy_count"], 0)

    def test_mean_tie_ranks_and_undefined_constant(self):
        self.assertEqual(_average_ranks([0.1, .1, .9], True), [2.5, 2.5, 1.0])
        data = sample_result()
        for row in data["students"]:
            row["topsis"] = .5
        report = compare_snapshots({}, data)
        pair = next(p for p in report["pairs"] if p["left"] == "Індекс компетенцій" and p["right"] == "TOPSIS")
        self.assertIsNone(pair["rho"])
        self.assertEqual(pair["ties"], 3)

    def test_partial_old_snapshot_has_no_fake_index(self):
        data = sample_result()
        for row in data["students"]:
            row.pop("competency_score")
        report = compare_snapshots({}, data)
        self.assertEqual(report["complete_count"], 0)
        self.assertFalse(report["all_agree"])
        self.assertIsNone(report["rows"][0]["index"])
        self.assertIsNone(report["pairs"][0]["rho"])
        self.assertEqual(report["pairs"][-1]["rho"], 1.0)

    def test_invalid_scores_not_interpreted_as_valid(self):
        data = sample_result()
        data["students"][0]["competency_score"] = "NaN"
        data["students"][1]["topsis"] = "inf"
        data["students"][2]["vikor_q"] = -0.3
        report = compare_snapshots({}, data)
        self.assertIsNone(report["rows"][0]["index"])
        self.assertIsNone(report["rows"][1]["topsis"])
        self.assertIsNone(report["rows"][2]["vikor"])

    def test_malformed_snapshots_error_gracefully(self):
        for result in [{}, {"students": []}, {"students": ["invalid", {}]}]:
            with self.assertRaises(ValueError):
                compare_snapshots({}, result)


class ComparisonViewsTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        user = get_user_model()
        cls.owner = user.objects.create_user(username="compare_owner", password="pass123")
        cls.other = user.objects.create_user(username="compare_other", password="pass123")
        cls.student_user = user.objects.create_user(username="compare_student", password="pass123")
        cls.group = StudentGroup.objects.create(code="COM12", name="Група", created_by=cls.owner)
        cls.profile = CompetencyProfile.objects.create(name="Тест", discipline="ІТ", created_by=cls.owner)
        cls.analysis = AnalysisRun.objects.create(group=cls.group, profile=cls.profile,
                                                  created_by=cls.owner, source_snapshot={}, result_snapshot=sample_result())
        student = Student.objects.create(group=cls.group, code="S12", display_name="Студент тест")
        StudentAccess.objects.create(user=cls.student_user, student=student, created_by=cls.owner)

    def test_teacher_can_open_overview_and_saved_comparison(self):
        self.client.force_login(self.owner)
        list_response = self.client.get(reverse("comparison_overview"))
        self.assertEqual(list_response.status_code, 200)
        self.assertContains(list_response, f"№{self.analysis.pk}")
        response = self.client.get(reverse("analysis_comparison", args=[self.analysis.pk]))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["report"]["discrepancy_count"], 0)
        self.assertContains(response, "comparison-stage12-data")
        self.assertContains(response, "Спірмена")
        self.assertContains(response, "75,67")
        self.assertEqual(self.client.get(reverse("dashboard")).status_code, 200)

    def test_other_teacher_cannot_see_the_run(self):
        self.client.force_login(self.other)
        self.assertNotContains(self.client.get(reverse("comparison_overview")), "COM12")
        self.assertEqual(self.client.get(reverse("analysis_comparison", args=[self.analysis.pk])).status_code, 404)
        self.assertEqual(self.client.get(reverse("comparison_csv", args=[self.analysis.pk])).status_code, 404)

    def test_student_has_no_teacher_comparison_access(self):
        self.client.force_login(self.student_user)
        self.assertEqual(self.client.get(reverse("comparison_overview")).status_code, 403)
        self.assertEqual(self.client.get(reverse("analysis_comparison", args=[self.analysis.pk])).status_code, 403)
        self.assertEqual(self.client.get(reverse("comparison_csv", args=[self.analysis.pk])).status_code, 403)

    def test_csv_export_and_no_formula_injection(self):
        record = self.analysis.result_snapshot
        record["students"][0]["name"] = "=HYPERLINK(\"x\")"
        self.analysis.result_snapshot = record
        self.analysis.save(update_fields=["result_snapshot"])
        self.client.force_login(self.owner)
        response = self.client.get(reverse("comparison_csv", args=[self.analysis.pk]))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Cache-Control"], "private, no-store")
        decoded = response.content.decode('utf-8-sig')
        records = list(csv.reader(io.StringIO(decoded), delimiter=";"))
        self.assertEqual(records[1][0], "'=HYPERLINK(\"x\")")
        self.assertIn("Спірмен rho", decoded)

    def test_old_incomplete_snapshot_still_renders(self):
        self.analysis.result_snapshot = {"students": [{"name": "А"}, {"name": "Б"}]}
        self.analysis.save(update_fields=["result_snapshot"])
        self.client.force_login(self.owner)
        response = self.client.get(reverse("analysis_comparison", args=[self.analysis.pk]))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "недостатньо")
        self.assertContains(response, "—")

    def test_invalid_snapshot_reports_error_without_500(self):
        self.analysis.result_snapshot = {"students": []}
        self.analysis.save(update_fields=["result_snapshot"])
        self.client.force_login(self.owner)
        response = self.client.get(reverse("analysis_comparison", args=[self.analysis.pk]))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "щонайменше двох")
        self.assertEqual(self.client.get(reverse("comparison_csv", args=[self.analysis.pk])).status_code, 422)
