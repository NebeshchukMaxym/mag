"""Stage 8 regression tests: consistent snapshots, fallback and student isolation."""
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from .analysis_service import calculate_snapshot, load_students
from .models import (AnalysisRun, Assessment, AssessmentValue, CompetencyProfile,
                     Criterion, Student, StudentAccess, StudentGroup)


class Stage8AssessmentTests(TestCase):
    def setUp(self):
        U = get_user_model()
        self.teacher = U.objects.create_user(username="stage8_teacher", password="secure-stage8-pass-123")
        self.student_login = U.objects.create_user(username="stage8_student", password="secure-stage8-pass-456")
        self.group = StudentGroup.objects.create(name="Експериментальна", code="EX8", created_by=self.teacher)
        self.profile = CompetencyProfile.objects.create(name="Профіль 8", discipline="Інформатика", created_by=self.teacher)
        self.criteria = [
            Criterion.objects.create(profile=self.profile, name="Знання", minimum=0,
                                     maximum=100, direction="benefit", order=0),
            Criterion.objects.create(profile=self.profile, name="Час", minimum=0,
                                     maximum=60, direction="cost", order=1),
        ]
        self.students = [Student.objects.create(group=self.group, code=f"S{i}", display_name=f"Студент {i}")
                         for i in range(2)]
        for student, row in zip(self.students, [[80, 30], [60, 45]]):
            self._make_assessment(student, row)
        StudentAccess.objects.create(user=self.student_login, student=self.students[0], created_by=self.teacher)

    def _make_assessment(self, student, scores):
        obj = Assessment.objects.create(student=student, profile=self.profile,
                                        created_by=self.teacher, status=Assessment.COMPLETE)
        for criterion, score in zip(self.criteria, scores):
            AssessmentValue.objects.create(assessment=obj, criterion=criterion, value=Decimal(score))
        return obj

    def _run(self):
        criteria, students = load_students(self.group, self.profile)
        source, result = calculate_snapshot(self.group, self.profile, criteria, students,
                                            [[1, 1], [1, 1]], 0.5)
        return AnalysisRun.objects.create(group=self.group, profile=self.profile, created_by=self.teacher,
                                          source_snapshot=source, result_snapshot=result)

    def test_index_is_saved_per_student_and_in_report(self):
        run = self._run()
        scores = {row["name"]: row["competency_score"] for row in run.result_snapshot["students"]}
        self.assertEqual(scores, {"Студент 0": 65.0, "Студент 1": 42.5})
        self.assertEqual(run.source_snapshot["algorithm_version"], "v3.1")
        self.client.force_login(self.teacher)
        for name in ("analysis_detail", "analysis_report"):
            with self.subTest(name=name):
                response = self.client.get(reverse(name, args=[run.pk]))
                self.assertContains(response, "65,00")
                self.assertContains(response, "Індекс")
        response = self.client.get(reverse("analysis_export_xlsx", args=[run.pk]))
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.content.startswith(b"PK"))
        response = self.client.get(reverse("analysis_export_pdf", args=[run.pk]))
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.content.startswith(b"%PDF"))

    def test_latest_invalid_completed_entry_falls_back_to_older_complete(self):
        previous = Assessment.objects.get(student=self.students[0])
        self._make_assessment(self.students[0], [99])  # incorrectly marked complete
        _, students = load_students(self.group, self.profile)
        selected = next(row for row in students if row["id"] == self.students[0].pk)
        self.assertEqual(selected["assessment_id"], previous.pk)
        self.assertEqual(selected["scores"], [80, 30])

    def test_student_sees_own_index_but_cannot_see_teacher_report(self):
        run = self._run()
        self.client.force_login(self.student_login)
        result = self.client.get(reverse("student_portal"))
        self.assertContains(result, "65,00")
        self.assertNotContains(result, "Студент 1")
        self.assertEqual(self.client.get(reverse("analysis_detail", args=[run.pk])).status_code, 403)

    def test_older_snapshot_without_index_stays_renderable(self):
        run = self._run()
        for row in run.result_snapshot["students"]:
            del row["competency_score"]
        run.save(update_fields=["result_snapshot"])
        self.client.force_login(self.teacher)
        for name in ("analysis_detail", "analysis_report", "analysis_export_xlsx", "analysis_export_pdf"):
            with self.subTest(name=name):
                self.assertEqual(self.client.get(reverse(name, args=[run.pk])).status_code, 200)
