"""Stage 7 acceptance/regression checks for the graduation project.

These tests use Django's isolated TEST database; they never touch db.sqlite3.
To execute: python manage.py test assessment.test_stage7 -v 2
"""
from copy import deepcopy
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import Client, TestCase
from django.urls import reverse

from .analysis_service import calculate_snapshot, load_students
from .models import (AnalysisRun, Assessment, AssessmentValue, CompetencyProfile,
                     Criterion, Student, StudentAccess, StudentGroup)
from .sensitivity_service import prepare_snapshot, scenario


class Stage7AcceptanceTests(TestCase):
    """Check the full three-student mathematical case and access boundaries."""

    def setUp(self):
        U = get_user_model()
        self.teacher = U.objects.create_user(username="stage7_teacher", password="stage7-demo-pass-12345")
        self.other_teacher = U.objects.create_user(username="stage7_other", password="stage7-demo-pass-67890")
        self.student_user = U.objects.create_user(username="stage7_student", password="stage7-demo-pass-12345")
        self.group = StudentGroup.objects.create(name="Тестова група", code="S7", created_by=self.teacher)
        self.profile = CompetencyProfile.objects.create(name="Основи програмування", discipline="Основи програмування",
                                                        version=2, created_by=self.teacher)
        specs = [
            ("Теоретичні знання", "бали", 0, 100, 80, Criterion.BENEFIT),
            ("Практичні навички", "бали", 0, 100, 80, Criterion.BENEFIT),
            ("Час виконання", "хв", 0, 60, 30, Criterion.COST),
        ]
        self.criteria = [Criterion.objects.create(profile=self.profile, name=name, unit=unit,
                        minimum=lower, maximum=upper, target=target, direction=direction, order=index)
                         for index, (name, unit, lower, upper, target, direction) in enumerate(specs)]
        self.assessments = []
        self.students = []
        for code, scores in [("А", [82, 75, 30]), ("Б", [74, 90, 35]), ("В", [88, 70, 28])]:
            student = Student.objects.create(group=self.group, display_name=f"Студент {code}", code=code)
            self.students.append(student)
            assessment = Assessment.objects.create(student=student, profile=self.profile,
                         created_by=self.teacher, status=Assessment.COMPLETE)
            for criterion, value in zip(self.criteria, scores):
                AssessmentValue.objects.create(assessment=assessment, criterion=criterion, value=value)
            self.assessments.append(assessment)
        StudentAccess.objects.create(user=self.student_user, student=self.students[0], created_by=self.teacher)
        self.pairwise = [[1.0, 5 / 3, 5 / 2], [3 / 5, 1.0, 3 / 2], [2 / 5, 2 / 3, 1.0]]

    def make_run(self):
        criteria, students = load_students(self.group, self.profile)
        source, result = calculate_snapshot(self.group, self.profile, criteria, students, self.pairwise, 0.5)
        run = AnalysisRun.objects.create(group=self.group, profile=self.profile, created_by=self.teacher,
                                         source_snapshot=source, result_snapshot=result)
        return run

    def test_control_values_and_cost_criterion(self):
        run = self.make_run()
        rows = {row["name"]: row for row in run.result_snapshot["students"]}
        self.assertEqual({name: row["topsis_rank"] for name, row in rows.items()},
                         {"Студент А": 2, "Студент Б": 3, "Студент В": 1})
        self.assertEqual({name: row["vikor_rank"] for name, row in rows.items()},
                         {"Студент А": 2, "Студент Б": 3, "Студент В": 1})
        self.assertAlmostEqual(rows["Студент В"]["topsis"], 0.5600, places=4)
        self.assertAlmostEqual(rows["Студент А"]["vikor_q"], 0.2455, places=4)
        self.assertAlmostEqual(rows["Студент Б"]["vikor_q"], 1.0, places=4)
        self.assertAlmostEqual(run.result_snapshot["ahp"]["cr"], 0.0, places=6)
        self.assertEqual(run.source_snapshot["criteria"][2]["direction"], "cost")

    def test_targets_and_recommendations_are_specific(self):
        run = self.make_run()
        rows = {row["name"]: row for row in run.result_snapshot["students"]}
        self.assertEqual(len(rows["Студент А"]["recommendations"]), 1)
        self.assertEqual(len(rows["Студент Б"]["recommendations"]), 2)
        self.assertEqual(len(rows["Студент В"]["recommendations"]), 1)
        text = " ".join(str(item) for item in rows["Студент Б"]["recommendations"])
        self.assertIn("теоретичні знання", text.casefold())
        self.assertIn("час", text.casefold())

    def test_historical_analysis_does_not_change_when_score_is_edited(self):
        run = self.make_run()
        old_source = deepcopy(run.source_snapshot)
        old_result = deepcopy(run.result_snapshot)
        score = AssessmentValue.objects.get(assessment=self.assessments[0], criterion=self.criteria[1])
        score.value = Decimal("85")
        score.full_clean()
        score.save()
        run.refresh_from_db()
        self.assertEqual(run.source_snapshot, old_source)
        self.assertEqual(run.result_snapshot, old_result)
        # The already-saved analysis is still based on 75, not on updated 85.
        self.assertEqual(run.source_snapshot["students"][0]["scores"][1], 75)

    def test_sensitivity_is_read_only(self):
        run = self.make_run()
        stored = deepcopy(run.result_snapshot)
        prepared = prepare_snapshot(run.source_snapshot, run.result_snapshot)
        recalculated = scenario(prepared, [0.1, 0.8, 0.1], 0.5)
        self.assertIn("Студент Б", recalculated["top_leaders"])
        self.assertIn("Студент Б", recalculated["vikor_leaders"])
        run.refresh_from_db()
        self.assertEqual(run.result_snapshot, stored)
        self.assertEqual(AnalysisRun.objects.count(), 1)

    def test_student_cannot_open_any_teacher_reports_or_sensitivity(self):
        run = self.make_run()
        self.client.force_login(self.student_user)
        for route in ("analysis_detail", "analysis_analytics", "analysis_report", "analysis_export_pdf",
                      "analysis_export_xlsx", "analysis_sensitivity"):
            with self.subTest(route=route):
                self.assertEqual(self.client.get(reverse(route, args=[run.pk])).status_code, 403)
        self.assertEqual(self.client.get(reverse("student_portal")).status_code, 200)

    def test_another_teacher_cannot_open_foreign_data(self):
        run = self.make_run()
        self.client.force_login(self.other_teacher)
        for url in (reverse("group_detail", args=[self.group.pk]),
                    reverse("profile_detail", args=[self.profile.pk]),
                    reverse("analysis_detail", args=[run.pk]),
                    reverse("analysis_export_xlsx", args=[run.pk]),
                    reverse("analysis_sensitivity", args=[run.pk])):
            with self.subTest(url=url):
                self.assertEqual(self.client.get(url).status_code, 404)

    def test_post_actions_require_csrf_token(self):
        csrf_client = Client(enforce_csrf_checks=True)
        csrf_client.force_login(self.teacher)
        url = reverse("group_archive_toggle", args=[self.group.pk])
        self.assertEqual(csrf_client.post(url).status_code, 403)
        self.group.refresh_from_db()
        self.assertFalse(self.group.is_archived)

    def test_profile_copy_does_not_copy_assessments(self):
        self.client.force_login(self.teacher)
        self.make_run()
        response = self.client.post(reverse("profile_copy", args=[self.profile.pk]))
        self.assertEqual(response.status_code, 302)
        copied = CompetencyProfile.objects.get(created_by=self.teacher, name=self.profile.name, version=3)
        self.assertEqual(copied.criteria.count(), 3)
        self.assertEqual(copied.assessments.count(), 0)
        self.assertEqual(copied.analysis_runs.count(), 0)
        self.assertEqual(self.profile.assessments.count(), 3)
