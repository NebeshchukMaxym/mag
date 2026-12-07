from decimal import Decimal
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.test import TestCase
from django.urls import reverse
from .models import Assessment, AssessmentValue, CompetencyProfile, Criterion, Student, StudentGroup


class AssessmentFlowTests(TestCase):
    def setUp(self):
        User = get_user_model()
        self.teacher = User.objects.create_user(username="teacher", password="safe-pass-12345")
        self.another = User.objects.create_user(username="another", password="safe-pass-67890")
        self.group = StudentGroup.objects.create(name="Демо", code="TEST01", created_by=self.teacher)
        self.student = Student.objects.create(group=self.group, display_name="Студент А", code="A1")
        self.profile = CompetencyProfile.objects.create(
            name="Тестовий профіль", discipline="Основи програмування", created_by=self.teacher
        )
        self.knowledge = Criterion.objects.create(
            profile=self.profile, name="Знання", unit="бали", minimum=Decimal(0),
            maximum=Decimal(100), target=Decimal(75), direction=Criterion.BENEFIT
        )
        self.time = Criterion.objects.create(
            profile=self.profile, name="Час", unit="хв", minimum=Decimal(1),
            maximum=Decimal(120), target=Decimal(30), direction=Criterion.COST
        )

    def test_login_required(self):
        response = self.client.get(reverse("dashboard"))
        self.assertEqual(response.status_code, 302)
        self.assertIn("/accounts/login/", response.url)

    def test_other_teacher_cannot_view_group(self):
        self.client.force_login(self.another)
        response = self.client.get(reverse("group_detail", kwargs={"pk": self.group.pk}))
        self.assertEqual(response.status_code, 404)

    def test_other_teacher_cannot_use_student_in_assessment(self):
        self.client.force_login(self.another)
        other_profile = CompetencyProfile.objects.create(name="Інший", discipline="Тест", created_by=self.another)
        Criterion.objects.create(profile=other_profile, name="Тест", minimum=0, maximum=100)
        response = self.client.post(reverse("assessment_create"), {
            "student": self.student.pk, "profile": other_profile.pk,
        })
        self.assertEqual(response.status_code, 200)
        self.assertEqual(Assessment.objects.count(), 0)

    def test_invalid_criterion_bounds(self):
        invalid = Criterion(profile=self.profile, name="Помилка", minimum=100, maximum=50)
        with self.assertRaises(ValidationError):
            invalid.full_clean()

    def test_invalid_score_range(self):
        assessment = Assessment.objects.create(
            student=self.student, profile=self.profile, created_by=self.teacher
        )
        invalid = AssessmentValue(assessment=assessment, criterion=self.knowledge, value=Decimal(101))
        with self.assertRaises(ValidationError):
            invalid.full_clean()

    def test_cross_profile_criterion_rejected(self):
        assessment = Assessment.objects.create(
            student=self.student, profile=self.profile, created_by=self.teacher
        )
        second_profile = CompetencyProfile.objects.create(name="Другий", discipline="Мова", created_by=self.teacher)
        another_criterion = Criterion.objects.create(profile=second_profile, name="Мова")
        with self.assertRaises(ValidationError):
            AssessmentValue(assessment=assessment, criterion=another_criterion, value=Decimal(50)).full_clean()

    def test_score_entry_and_completion(self):
        self.client.force_login(self.teacher)
        response = self.client.post(reverse("assessment_create"), {
            "student": self.student.pk, "profile": self.profile.pk,
        })
        self.assertEqual(response.status_code, 302)
        assessment = Assessment.objects.get()
        self.assertEqual(assessment.status, Assessment.DRAFT)
        response = self.client.post(reverse("assessment_detail", kwargs={"pk": assessment.pk}), {
            f"score_{self.knowledge.pk}": "82", f"score_{self.time.pk}": "30",
        })
        self.assertEqual(response.status_code, 302)
        assessment.refresh_from_db()
        self.assertEqual(assessment.status, Assessment.COMPLETE)
        self.assertEqual(assessment.values.count(), 2)

    def test_invalid_score_cannot_complete(self):
        self.client.force_login(self.teacher)
        assessment = Assessment.objects.create(student=self.student, profile=self.profile, created_by=self.teacher)
        response = self.client.post(reverse("assessment_detail", kwargs={"pk": assessment.pk}), {
            f"score_{self.knowledge.pk}": "110", f"score_{self.time.pk}": "30",
        })
        self.assertEqual(response.status_code, 200)
        assessment.refresh_from_db()
        self.assertEqual(assessment.status, Assessment.DRAFT)
        self.assertEqual(assessment.values.count(), 0)

    def test_no_adding_criterion_after_assessment_started(self):
        self.client.force_login(self.teacher)
        Assessment.objects.create(student=self.student, profile=self.profile, created_by=self.teacher)
        response = self.client.post(reverse("profile_detail", kwargs={"pk": self.profile.pk}), {
            "name": "Новий", "unit": "бали", "minimum": "0", "maximum": "100",
            "direction": Criterion.BENEFIT,
        })
        self.assertEqual(response.status_code, 302)
        self.assertFalse(Criterion.objects.filter(profile=self.profile, name="Новий").exists())


class AnalysisFlowTests(TestCase):
    """Integration checks for the stage-2 user journey and permissions."""

    def setUp(self):
        from .models import AnalysisRun
        self.AnalysisRun = AnalysisRun
        User = get_user_model()
        self.teacher = User.objects.create_user(username="owner", password="safe-pass-12345")
        self.other = User.objects.create_user(username="other", password="safe-pass-67890")
        self.group = StudentGroup.objects.create(code="IA-01", name="Тестова група", created_by=self.teacher)
        self.profile = CompetencyProfile.objects.create(
            name="Основи програмування", discipline="Програмування", created_by=self.teacher
        )
        self.knowledge = Criterion.objects.create(profile=self.profile, name="Знання", unit="бали",
                                                   minimum=0, maximum=100, target=80, order=0)
        self.skill = Criterion.objects.create(profile=self.profile, name="Навички", unit="бали",
                                               minimum=0, maximum=100, target=80, order=1)
        self.time = Criterion.objects.create(profile=self.profile, name="Час", unit="хв",
                                              minimum=0, maximum=120, target=30, order=2,
                                              direction=Criterion.COST)
        for idx, row in enumerate([(82, 75, 30), (74, 90, 35), (88, 70, 28)]):
            student = Student.objects.create(group=self.group, display_name=f"Студент {idx}", code=f"S{idx}")
            assessment = Assessment.objects.create(student=student, profile=self.profile,
                                                   created_by=self.teacher, status=Assessment.COMPLETE)
            for criterion, value in zip([self.knowledge, self.skill, self.time], row):
                AssessmentValue.objects.create(assessment=assessment, criterion=criterion, value=value)

    def _calculate(self):
        return self.client.post(reverse("analysis_create"), {
            "group": self.group.pk, "profile": self.profile.pk,
            f"pair_{self.knowledge.pk}_{self.skill.pk}": "1.666667",
            f"pair_{self.knowledge.pk}_{self.time.pk}": "2.5",
            f"pair_{self.skill.pk}_{self.time.pk}": "1.5", "v": "0.5",
        })

    def test_saved_snapshot_and_result(self):
        self.client.force_login(self.teacher)
        response = self._calculate()
        self.assertEqual(response.status_code, 302)
        run = self.AnalysisRun.objects.get()
        self.assertEqual(len(run.result_snapshot["students"]), 3)
        self.assertAlmostEqual(run.result_snapshot["students"][2]["topsis"], 0.55998798, places=5)
        self.assertEqual([row["topsis_rank"] for row in run.result_snapshot["students"]], [2, 3, 1])
        self.assertEqual(run.source_snapshot["students"][0]["scores"], [82.0, 75.0, 30.0])
        self.assertContains(self.client.get(reverse("analysis_detail", kwargs={"pk": run.pk})),
                            "Результати аналізу компетенцій")

    def test_snapshots_unchanged_after_new_scores(self):
        self.client.force_login(self.teacher)
        self._calculate()
        run = self.AnalysisRun.objects.get()
        original = run.source_snapshot["students"][0]["scores"][:]
        AssessmentValue.objects.filter(assessment_id=run.source_snapshot["students"][0]["assessment_id"],
                                       criterion=self.knowledge).update(value=55)
        run.refresh_from_db()
        self.assertEqual(run.source_snapshot["students"][0]["scores"], original)

    def test_owner_restriction(self):
        self.client.force_login(self.teacher)
        self._calculate()
        run = self.AnalysisRun.objects.get()
        self.client.force_login(self.other)
        response = self.client.get(reverse("analysis_detail", kwargs={"pk": run.pk}))
        self.assertEqual(response.status_code, 404)
        response = self.client.post(reverse("analysis_create"), {
            "group": self.group.pk, "profile": self.profile.pk, "v": "0.5"
        })
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.AnalysisRun.objects.count(), 1)

class Stage3MaintenanceTests(TestCase):
    """Stage 3: permissions, archiving, safe profile versioning and edit workflow."""

    def setUp(self):
        User = get_user_model()
        self.teacher = User.objects.create_user(username="stage3owner", password="safe-pass-12345")
        self.other = User.objects.create_user(username="stage3other", password="safe-pass-67890")
        self.group = StudentGroup.objects.create(name="Група", code="TEST3", created_by=self.teacher)
        self.student = Student.objects.create(group=self.group, code="S1", display_name="Студент А")
        self.profile = CompetencyProfile.objects.create(
            name="Програмування", discipline="Основи", created_by=self.teacher
        )
        self.criterion = Criterion.objects.create(
            profile=self.profile, name="Час", unit="бали", minimum=0, maximum=100,
            target=30, direction=Criterion.BENEFIT,
        )

    def test_edit_group_and_student(self):
        self.client.force_login(self.teacher)
        response = self.client.post(reverse("group_edit", kwargs={"pk": self.group.pk}), {
            "name": "Нова назва", "code": "TEST33",
        })
        self.assertEqual(response.status_code, 302)
        self.group.refresh_from_db()
        self.assertEqual(self.group.code, "TEST33")
        response = self.client.post(reverse("student_edit", kwargs={
            "group_pk": self.group.pk, "pk": self.student.pk,
        }), {"display_name": "Студент Альфа", "code": "S100"})
        self.assertEqual(response.status_code, 302)
        self.student.refresh_from_db()
        self.assertEqual(self.student.display_name, "Студент Альфа")

    def test_other_user_denied_edit_clone_archive(self):
        self.client.force_login(self.other)
        urls = [
            reverse("group_edit", kwargs={"pk": self.group.pk}),
            reverse("student_edit", kwargs={"group_pk": self.group.pk, "pk": self.student.pk}),
            reverse("profile_copy", kwargs={"pk": self.profile.pk}),
            reverse("criterion_edit", kwargs={"profile_pk": self.profile.pk, "pk": self.criterion.pk}),
            reverse("group_archive_toggle", kwargs={"pk": self.group.pk}),
            reverse("student_archive_toggle", kwargs={"group_pk": self.group.pk, "pk": self.student.pk}),
        ]
        for url in urls:
            with self.subTest(url=url):
                self.assertEqual(self.client.post(url, {}).status_code, 404)

    def test_archive_is_post_only(self):
        self.client.force_login(self.teacher)
        urls = [
            reverse("group_archive_toggle", kwargs={"pk": self.group.pk}),
            reverse("student_archive_toggle", kwargs={"group_pk": self.group.pk, "pk": self.student.pk}),
            reverse("profile_copy", kwargs={"pk": self.profile.pk}),
        ]
        for url in urls:
            with self.subTest(url=url):
                self.assertEqual(self.client.get(url).status_code, 405)

    def test_archive_student_keeps_assessments_but_filters_new(self):
        assessment = Assessment.objects.create(
            student=self.student, profile=self.profile, created_by=self.teacher, status=Assessment.COMPLETE
        )
        self.client.force_login(self.teacher)
        self.client.post(reverse("student_archive_toggle", kwargs={
            "group_pk": self.group.pk, "pk": self.student.pk,
        }))
        self.student.refresh_from_db()
        self.assertTrue(self.student.is_archived)
        self.assertTrue(Assessment.objects.filter(pk=assessment.pk).exists())
        response = self.client.get(reverse("assessment_create"))
        self.assertNotContains(response, "Студент А")
        self.client.post(reverse("student_archive_toggle", kwargs={
            "group_pk": self.group.pk, "pk": self.student.pk,
        }))
        self.student.refresh_from_db()
        self.assertFalse(self.student.is_archived)

    def test_archived_group_does_not_accept_new_student(self):
        self.client.force_login(self.teacher)
        self.client.post(reverse("group_archive_toggle", kwargs={"pk": self.group.pk}))
        response = self.client.post(reverse("group_detail", kwargs={"pk": self.group.pk}), {
            "display_name": "Невідомий", "code": "S2",
        })
        self.assertEqual(response.status_code, 302)
        self.assertEqual(self.group.students.count(), 1)

    def test_clone_then_edit_cost_criterion_keeps_old_version(self):
        Assessment.objects.create(student=self.student, profile=self.profile,
                                  created_by=self.teacher)
        self.client.force_login(self.teacher)
        response = self.client.post(reverse("profile_copy", kwargs={"pk": self.profile.pk}))
        self.assertEqual(response.status_code, 302)
        clone = CompetencyProfile.objects.get(pk__gt=self.profile.pk)
        self.assertEqual(clone.version, 2)
        self.assertEqual(clone.criteria.count(), 1)
        cloned_criterion = clone.criteria.get()
        self.assertEqual(cloned_criterion.direction, Criterion.BENEFIT)
        response = self.client.post(reverse("criterion_edit", kwargs={
            "profile_pk": clone.pk, "pk": cloned_criterion.pk,
        }), {
            "name": "Час", "unit": "хв", "minimum": "0", "maximum": "60",
            "target": "30", "direction": Criterion.COST,
        })
        self.assertEqual(response.status_code, 302)
        cloned_criterion.refresh_from_db()
        self.criterion.refresh_from_db()
        self.assertEqual(cloned_criterion.direction, Criterion.COST)
        self.assertEqual(cloned_criterion.unit, "хв")
        self.assertEqual(self.criterion.direction, Criterion.BENEFIT)
        self.assertEqual(self.criterion.unit, "бали")

    def test_original_profile_rejects_criterion_edit_after_assessment(self):
        Assessment.objects.create(student=self.student, profile=self.profile, created_by=self.teacher)
        self.client.force_login(self.teacher)
        response = self.client.post(reverse("criterion_edit", kwargs={
            "profile_pk": self.profile.pk, "pk": self.criterion.pk,
        }), {"name": "Час", "unit": "хв", "minimum": "0", "maximum": "60",
            "direction": Criterion.COST, "target": "30"})
        self.assertEqual(response.status_code, 302)
        self.criterion.refresh_from_db()
        self.assertEqual(self.criterion.direction, Criterion.BENEFIT)

    def test_analysis_run_also_locks_profile(self):
        from .models import AnalysisRun
        AnalysisRun.objects.create(
            group=self.group, profile=self.profile, created_by=self.teacher,
            source_snapshot={}, result_snapshot={},
        )
        self.client.force_login(self.teacher)
        response = self.client.post(reverse("criterion_edit", kwargs={
            "profile_pk": self.profile.pk, "pk": self.criterion.pk,
        }), {"name": "Час", "unit": "хв", "minimum": "0", "maximum": "60",
            "direction": Criterion.COST, "target": "30"})
        self.assertEqual(response.status_code, 302)
        self.criterion.refresh_from_db()
        self.assertEqual(self.criterion.direction, Criterion.BENEFIT)
