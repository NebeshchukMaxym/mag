"""Django integration checks for Stage 4 report endpoints and authorization."""
from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from .models import StudentGroup, CompetencyProfile, AnalysisRun


class Stage4ReportEndpointsTest(TestCase):
    def setUp(self):
        User = get_user_model()
        self.owner = User.objects.create_user("owner", password="pass-owner-12345")
        self.other = User.objects.create_user("other", password="pass-other-67890")
        group = StudentGroup.objects.create(code="A-1", name="Тест", created_by=self.owner)
        profile = CompetencyProfile.objects.create(name="Основи", discipline="Основи", created_by=self.owner)
        self.analysis = AnalysisRun.objects.create(
            group=group, profile=profile, created_by=self.owner,
            source_snapshot={"group_name":"А-1", "profile_name":"Основи", "profile_version":1,
                             "criteria":[{"name":"Знання", "unit":"бали", "minimum":0, "maximum":100, "direction":"benefit"},
                                         {"name":"Практика", "unit":"бали", "minimum":0, "maximum":100, "direction":"benefit"},
                                         {"name":"Час", "unit":"хв", "minimum":0, "maximum":60, "direction":"cost"}],
                             "students":[{"name":"А", "scores":[82,75,30]},{"name":"Б", "scores":[74,90,35]}]},
            result_snapshot={"weights":[{"name":"Знання", "value":.5, "percent":50},
                                        {"name":"Практика", "value":.3, "percent":30},
                                        {"name":"Час", "value":.2, "percent":20}],
                             "ahp":{"cr":0,"is_consistent":True},
                             "vikor":{"v":.5,"compromise_names":["А", "Б"]},
                             "students":[{"name":"А", "scores":[82,75,30], "topsis":.56, "topsis_rank":1,
                                          "vikor_s":.3, "vikor_r":.22, "vikor_q":.1, "vikor_rank":1,
                                          "recommendations":[], "target_summary":{"message":"Цілі не задано"}},
                                         {"name":"Б", "scores":[74,90,35], "topsis":.4, "topsis_rank":2,
                                          "vikor_s":.7,"vikor_r":.5,"vikor_q":.9,"vikor_rank":2,
                                          "recommendations":[], "target_summary":{"message":"Цілі не задано"}}]})

    def test_anonymous_redirects(self):
        self.assertEqual(self.client.get(reverse("analysis_export_pdf", args=[self.analysis.pk])).status_code, 302)

    def test_another_teacher_cannot_read_or_download(self):
        self.client.force_login(self.other)
        for name in ["analysis_analytics", "analysis_report", "analysis_export_pdf", "analysis_export_xlsx"]:
            self.assertEqual(self.client.get(reverse(name, args=[self.analysis.pk])).status_code, 404)

    def test_owner_can_open_analytics_and_report(self):
        self.client.force_login(self.owner)
        for name in ["analysis_analytics", "analysis_report"]:
            response = self.client.get(reverse(name, args=[self.analysis.pk]))
            self.assertEqual(response.status_code, 200)
            self.assertContains(response, "Основи")

    def test_owner_can_export_pdf_excel(self):
        self.client.force_login(self.owner)
        pdf = self.client.get(reverse("analysis_export_pdf", args=[self.analysis.pk]))
        self.assertEqual(pdf.status_code, 200)
        self.assertEqual(pdf["Content-Type"], "application/pdf")
        self.assertTrue(pdf.content.startswith(b"%PDF"))
        excel = self.client.get(reverse("analysis_export_xlsx", args=[self.analysis.pk]))
        self.assertEqual(excel.status_code, 200)
        self.assertTrue(excel.content.startswith(b"PK"))
