"""Stage 9 tests: teacher ownership, one attempt, deterministic scoring and import."""
from decimal import Decimal
from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from .models import (Assessment, AssessmentValue, CompetencyProfile, CompetencyQuiz,
                     Criterion, QuizAttempt, QuizGradeImport, QuizQuestion, Student,
                     StudentAccess, StudentGroup)
from .quiz_service import grade, transfer_quiz_results


class QuizWorkflowTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        U = get_user_model()
        cls.teacher = U.objects.create_user(username="quiz_teacher", password="goodpass!123")
        cls.other_teacher = U.objects.create_user(username="quiz_teacher_other", password="goodpass!123")
        cls.student_user = U.objects.create_user(username="quiz_student", password="goodpass!123")
        cls.other_student_user = U.objects.create_user(username="quiz_student_other", password="goodpass!123")
        cls.group = StudentGroup.objects.create(name="Тестова", code="QUIZ-A", created_by=cls.teacher)
        cls.other_group = StudentGroup.objects.create(name="Чужа", code="QUIZ-B", created_by=cls.other_teacher)
        cls.student = Student.objects.create(group=cls.group, display_name="Студент A", code="QA")
        cls.other_student = Student.objects.create(group=cls.other_group, display_name="Студент B", code="QB")
        StudentAccess.objects.create(user=cls.student_user, student=cls.student, created_by=cls.teacher)
        StudentAccess.objects.create(user=cls.other_student_user, student=cls.other_student, created_by=cls.other_teacher)
        cls.profile = CompetencyProfile.objects.create(name="Програмування", discipline="ІА", created_by=cls.teacher)
        cls.knowledge = Criterion.objects.create(profile=cls.profile, name="Знання", minimum=10,
                                                  maximum=90, direction=Criterion.BENEFIT, order=0)
        cls.skills = Criterion.objects.create(profile=cls.profile, name="Навички", minimum=0,
                                               maximum=100, direction=Criterion.BENEFIT, order=1)
        cls.time = Criterion.objects.create(profile=cls.profile, name="Час", minimum=1,
                                             maximum=120, direction=Criterion.COST, order=2)
        cls.quiz = CompetencyQuiz.objects.create(title="Базовий тест", group=cls.group,
                         profile=cls.profile, criterion=cls.knowledge,
                         created_by=cls.teacher)
        cls.q1 = QuizQuestion.objects.create(quiz=cls.quiz, text="Скільки?", options=["1", "2", "3", "4"],
                                             correct_index=1, order=0)
        cls.q2 = QuizQuestion.objects.create(quiz=cls.quiz, text="Що краще?", options=["A", "B", "C", "D"],
                                             correct_index=0, order=1)

    def publish(self):
        self.client.force_login(self.teacher)
        response = self.client.post(reverse("quiz_publish", args=[self.quiz.pk]))
        self.assertEqual(response.status_code, 302)
        self.quiz.refresh_from_db()
        self.assertTrue(self.quiz.is_published)
        return response

    def submit(self, answer1="1", answer2="2"):
        self.client.force_login(self.student_user)
        return self.client.post(reverse("quiz_take", args=[self.quiz.pk]), {
            f"question_{self.q1.pk}": answer1, f"question_{self.q2.pk}": answer2,
        })

    def test_teacher_create_quiz_and_add_question(self):
        self.client.force_login(self.teacher)
        create = self.client.post(reverse("quiz_create"), {
            "title": "Додатковий", "description": "Приклад", "group": self.group.pk,
            "profile": self.profile.pk, "criterion": self.skills.pk,
        })
        self.assertEqual(create.status_code, 302)
        q = CompetencyQuiz.objects.get(title="Додатковий")
        self.assertEqual(q.created_by, self.teacher)
        response = self.client.post(reverse("quiz_detail", args=[q.pk]), {
            "text": "Тестове питання", "option_0": "А", "option_1": "Б",
            "option_2": "В", "option_3": "Г", "correct_index": "3",
        })
        self.assertEqual(response.status_code, 302)
        self.assertEqual(q.questions.get().correct_index, 3)

    def test_cross_profile_and_cost_criteria_rejected(self):
        self.client.force_login(self.teacher)
        res = self.client.post(reverse("quiz_create"), {
            "title": "Неправильний", "group": self.group.pk,
            "profile": self.profile.pk, "criterion": self.time.pk,
        })
        self.assertEqual(res.status_code, 200)
        self.assertFalse(CompetencyQuiz.objects.filter(title="Неправильний").exists())
        other_profile = CompetencyProfile.objects.create(name="Інший", discipline="М", created_by=self.teacher)
        response = self.client.post(reverse("quiz_create"), {
            "title": "Чужий критерій", "group": self.group.pk,
            "profile": other_profile.pk, "criterion": self.knowledge.pk,
        })
        self.assertEqual(response.status_code, 200)
        self.assertFalse(CompetencyQuiz.objects.filter(title="Чужий критерій").exists())

    def test_unpublished_quiz_not_visible_to_student(self):
        self.client.force_login(self.student_user)
        self.assertEqual(self.client.get(reverse("quiz_take", args=[self.quiz.pk])).status_code, 404)
        self.assertNotContains(self.client.get(reverse("my_quizzes")), "Базовий тест")

    def test_correct_grade_and_locked_one_attempt(self):
        self.publish()
        response = self.submit("1", "2")  # one out of two = 50%, 10..90 => 50
        self.assertRedirects(response, reverse("quiz_result", args=[self.quiz.pk]))
        attempt = QuizAttempt.objects.get(quiz=self.quiz, student=self.student)
        self.assertEqual(attempt.correct_count, 1)
        self.assertEqual(attempt.percentage, Decimal("50.00"))
        self.assertEqual(attempt.criterion_score, Decimal("50.00"))
        self.assertContains(self.client.get(reverse("quiz_result", args=[self.quiz.pk])), "50,00")
        # Further POSTs cannot change results.
        res = self.submit("1", "0")
        self.assertEqual(res.status_code, 302)
        self.assertEqual(QuizAttempt.objects.filter(quiz=self.quiz, student=self.student).count(), 1)
        self.assertEqual(QuizAttempt.objects.get(quiz=self.quiz).correct_count, 1)

    def test_incomplete_or_invalid_submit_does_not_create_attempt(self):
        self.publish()
        self.client.force_login(self.student_user)
        res = self.client.post(reverse("quiz_take", args=[self.quiz.pk]), {
            f"question_{self.q1.pk}": "1",
        })
        self.assertEqual(res.status_code, 200)
        self.assertEqual(QuizAttempt.objects.count(), 0)
        res = self.submit("99", "0")
        self.assertEqual(res.status_code, 200)
        self.assertEqual(QuizAttempt.objects.count(), 0)

    def test_other_teachers_and_students_cannot_see_quiz(self):
        self.publish()
        self.client.force_login(self.other_teacher)
        self.assertEqual(self.client.get(reverse("quiz_detail", args=[self.quiz.pk])).status_code, 404)
        self.assertEqual(self.client.post(reverse("quiz_import", args=[self.quiz.pk])).status_code, 404)
        self.client.force_login(self.other_student_user)
        self.assertEqual(self.client.get(reverse("quiz_take", args=[self.quiz.pk])).status_code, 404)
        self.assertEqual(self.client.get(reverse("quiz_result", args=[self.quiz.pk])).status_code, 404)
        self.assertEqual(self.client.get(reverse("quiz_list")).status_code, 403)

    def test_after_publishing_questions_are_immutable(self):
        self.publish()
        self.client.force_login(self.teacher)
        res = self.client.post(reverse("quiz_detail", args=[self.quiz.pk]), {
            "text": "Підміна", "option_0": "а", "option_1": "б",
            "option_2": "в", "option_3": "г", "correct_index": "0",
        })
        self.assertEqual(res.status_code, 404)
        res = self.client.post(reverse("quiz_question_delete", args=[self.quiz.pk, self.q1.pk]))
        self.assertEqual(res.status_code, 302)
        self.assertEqual(QuizQuestion.objects.filter(quiz=self.quiz).count(), 2)

    def test_close_quiz_prevents_new_attempt(self):
        self.publish()
        self.client.force_login(self.teacher)
        self.client.post(reverse("quiz_toggle", args=[self.quiz.pk]))
        self.client.force_login(self.student_user)
        self.assertEqual(self.client.get(reverse("quiz_take", args=[self.quiz.pk])).status_code, 404)

    def test_transfer_copies_existing_values_without_overwriting(self):
        self.publish()
        baseline = Assessment.objects.create(student=self.student, profile=self.profile,
                            created_by=self.teacher, status=Assessment.COMPLETE)
        for criterion, val in [(self.knowledge, 70), (self.skills, 88), (self.time, 25)]:
            AssessmentValue.objects.create(assessment=baseline, criterion=criterion, value=val)
        self.submit("1", "2")
        self.client.force_login(self.teacher)
        response = self.client.post(reverse("quiz_import", args=[self.quiz.pk]))
        self.assertEqual(response.status_code, 302)
        record = QuizGradeImport.objects.get(attempt__quiz=self.quiz)
        new_assessment = record.assessment
        self.assertEqual(new_assessment.status, Assessment.COMPLETE)
        self.assertNotEqual(new_assessment.pk, baseline.pk)
        values = dict(new_assessment.values.values_list("criterion_id", "value"))
        self.assertEqual(values, {self.knowledge.pk: Decimal(50), self.skills.pk: Decimal(88),
                                  self.time.pk: Decimal(25)})
        self.assertEqual(baseline.values.get(criterion=self.knowledge).value, Decimal(70))
        self.client.post(reverse("quiz_import", args=[self.quiz.pk]))
        self.assertEqual(Assessment.objects.count(), 2)
        self.assertEqual(QuizGradeImport.objects.count(), 1)

    def test_transfer_without_baseline_creates_prefilled_draft(self):
        self.publish()
        self.submit("1", "0")
        self.client.force_login(self.teacher)
        complete, drafts = transfer_quiz_results(self.quiz, self.teacher)
        self.assertEqual((complete, drafts), (0, 1))
        result = QuizGradeImport.objects.get(attempt__quiz=self.quiz).assessment
        self.assertEqual(result.status, Assessment.DRAFT)
        self.assertEqual(result.values.count(), 1)
        self.assertEqual(result.values.get().value, Decimal("90.00"))
        # Teacher can fill remaining criteria using existing AssessmentScoresForm.
        response = self.client.post(reverse("assessment_detail", args=[result.pk]), {
            f"score_{self.knowledge.pk}": "90", f"score_{self.skills.pk}": "60",
            f"score_{self.time.pk}": "28",
        })
        self.assertEqual(response.status_code, 302)
        result.refresh_from_db()
        self.assertEqual(result.status, Assessment.COMPLETE)

    def test_grade_import_is_used_by_next_analysis_without_changing_snapshot(self):
        from .analysis_service import load_students
        self.publish()
        second = Student.objects.create(group=self.group, display_name="Студент B", code="QC")
        for student, values in [(self.student, (70, 80, 22)), (second, (65, 75, 30))]:
            previous = Assessment.objects.create(student=student, profile=self.profile,
                         created_by=self.teacher, status=Assessment.COMPLETE)
            for criterion, val in zip((self.knowledge, self.skills, self.time), values):
                AssessmentValue.objects.create(assessment=previous, criterion=criterion, value=val)
        _, students_before = load_students(self.group, self.profile)
        self.assertEqual(students_before[0]["scores"][0], 70.0)
        self.submit("1", "0")
        transfer_quiz_results(self.quiz, self.teacher)
        _, students_after = load_students(self.group, self.profile)
        self.assertEqual(students_after[0]["scores"][0], 90.0)
        self.assertEqual(students_after[0]["scores"][1:], [80.0, 22.0])
        self.assertEqual(students_after[1]["scores"], [65.0, 75.0, 30.0])
        self.assertEqual(students_before[0]["scores"], [70.0, 80.0, 22.0])

    def test_teacher_result_page_and_student_answers_not_exposed(self):
        self.publish()
        self.submit("1", "2")
        self.client.force_login(self.teacher)
        r = self.client.get(reverse("quiz_detail", args=[self.quiz.pk]))
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, "Студент A")
        self.client.force_login(self.student_user)
        r = self.client.get(reverse("my_quizzes"))
        self.assertContains(r, "Мій результат")
        r = self.client.get(reverse("quiz_result", args=[self.quiz.pk]))
        self.assertEqual(r.status_code, 200)
        self.assertNotContains(r, "correct_index")

    def test_empty_test_cannot_publish(self):
        empty = CompetencyQuiz.objects.create(title="Порожній", group=self.group,
                     profile=self.profile, criterion=self.knowledge, created_by=self.teacher)
        self.client.force_login(self.teacher)
        self.client.post(reverse("quiz_publish", args=[empty.pk]))
        empty.refresh_from_db()
        self.assertFalse(empty.is_published)

    def test_only_post_mutates_quiz_and_import(self):
        self.client.force_login(self.teacher)
        self.assertEqual(self.client.get(reverse("quiz_publish", args=[self.quiz.pk])).status_code, 405)
        self.assertEqual(self.client.get(reverse("quiz_import", args=[self.quiz.pk])).status_code, 405)
