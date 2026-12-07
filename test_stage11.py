"""Stage 11: dashboard UX regression and teacher-specific analytics."""
from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from .models import AnalysisRun, Assessment, CompetencyProfile, Student, StudentGroup
from .views import _dashboard_chart_rows


class Stage11DashboardTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        user = get_user_model()
        cls.owner = user.objects.create_user(username="owner_stage11", password="test-pass-11")
        cls.other = user.objects.create_user(username="other_stage11", password="test-pass-12")
        cls.group = StudentGroup.objects.create(code="G11", name="Group", created_by=cls.owner)
        cls.other_group = StudentGroup.objects.create(code="OTHER11", name="Other", created_by=cls.other)
        cls.profile = CompetencyProfile.objects.create(name="Програмування", discipline="ІТ", created_by=cls.owner)
        cls.other_profile = CompetencyProfile.objects.create(name="Чужий профіль", discipline="ІТ", created_by=cls.other)
        cls.student = Student.objects.create(group=cls.group, code="11", display_name="Студент 11")
        cls.other_student = Student.objects.create(group=cls.other_group, code="22", display_name="Не показувати")
        Assessment.objects.create(student=cls.student, profile=cls.profile, created_by=cls.owner, status=Assessment.COMPLETE)
        Assessment.objects.create(student=cls.student, profile=cls.profile, created_by=cls.owner, status=Assessment.DRAFT)
        Assessment.objects.create(student=cls.other_student, profile=cls.other_profile, created_by=cls.other, status=Assessment.COMPLETE)
        AnalysisRun.objects.create(group=cls.other_group, profile=cls.other_profile, created_by=cls.other,
                                   source_snapshot={}, result_snapshot={"students": [{"name": "Не показувати", "competency_score": 99}]})
        cls.analysis = AnalysisRun.objects.create(group=cls.group, profile=cls.profile, created_by=cls.owner,
            source_snapshot={}, result_snapshot={"students": [
                {"name": "Студент 11", "competency_score": 73.5, "topsis": .4714, "vikor_q": .2455}
            ]})

    def test_dashboard_chart_data_is_scoped_and_real(self):
        self.client.force_login(self.owner)
        res = self.client.get(reverse("dashboard"))
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.context["complete_count"], 1)
        self.assertEqual(res.context["draft_count"], 1)
        self.assertEqual(res.context["chart_rows"][0]["index"], 73.5)
        self.assertEqual(res.context["chart_rows"][0]["vikor"], 75.45)
        self.assertContains(res, "dashboard-chart-data")
        self.assertContains(res, "data-theme-toggle")
        self.assertContains(res, "app-sidebar")
        self.assertNotContains(res, "Не показувати")

    def test_other_teacher_cannot_see_chart_results(self):
        self.client.force_login(self.other)
        res = self.client.get(reverse("dashboard"))
        self.assertEqual(res.status_code, 200)
        self.assertNotContains(res, "Студент 11")
        self.assertNotContains(res, "73.5")

    def test_old_snapshot_without_index_does_not_invent_value(self):
        result = _dashboard_chart_rows({"students": [
            {"name": "Перший", "topsis": 0.42, "vikor_q": 0.33},
            {"name": "Другий", "competency_score": "NaN", "topsis": None, "vikor_q": "bad"},
        ]})
        self.assertIsNone(result[0]["index"])
        self.assertEqual(result[0]["topsis"], 42)
        self.assertEqual(result[0]["vikor"], 67)
        self.assertIsNone(result[1]["index"])
        self.assertIsNone(result[1]["vikor"])
