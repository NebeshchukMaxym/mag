"""Integration, isolation and reproducibility checks for stages 13–16."""
from datetime import timedelta
from decimal import Decimal
from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone
from .models import (AnalysisRun, AuditEvent, CompetencyProfile, CompetencyQuiz, Criterion,
                     QuizAttempt, QuizQuestion, QuizSession, Student, StudentAccess, StudentGroup)
from .learning_plan import learning_plans
from .experiment_service import experiment_report


class NewStageTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        U = get_user_model()
        cls.teacher = U.objects.create_user(username='owner161', password='test-password')
        cls.other = U.objects.create_user(username='other161', password='test-password')
        cls.student_user = U.objects.create_user(username='student161', password='test-password')
        cls.student_user2 = U.objects.create_user(username='student162', password='test-password')
        cls.group = StudentGroup.objects.create(created_by=cls.teacher, name='Група', code='ST161')
        cls.profile = CompetencyProfile.objects.create(created_by=cls.teacher, name='Базовий', discipline='ІТ')
        cls.c1 = Criterion.objects.create(profile=cls.profile, name='Знання', target=Decimal('80'), minimum=0, maximum=100)
        cls.c2 = Criterion.objects.create(profile=cls.profile, name='Час', target=Decimal('30'), minimum=0, maximum=100, direction='cost', order=1)
        cls.student = Student.objects.create(group=cls.group, display_name='Перший', code='161')
        cls.second = Student.objects.create(group=cls.group, display_name='Другий', code='162')
        StudentAccess.objects.create(student=cls.student, user=cls.student_user, created_by=cls.teacher)
        StudentAccess.objects.create(student=cls.second, user=cls.student_user2, created_by=cls.teacher)
        cls.quiz = CompetencyQuiz.objects.create(title='Основи', group=cls.group, profile=cls.profile,
                     criterion=cls.c1, created_by=cls.teacher, time_limit_minutes=2,
                     is_published=True, is_open=True)
        cls.q1 = QuizQuestion.objects.create(quiz=cls.quiz, text='Питання A', options=['а','б','в','г'], correct_index=0, difficulty='hard')
        cls.q2 = QuizQuestion.objects.create(quiz=cls.quiz, text='Питання B', options=['а','б','в','г'], correct_index=1)
        cls.source = {
            'v': .5,
            'criteria': [
                {'name': 'Знання', 'unit': 'балів', 'minimum':0, 'maximum':100, 'target':80, 'direction':'benefit'},
                {'name': 'Час', 'unit': 'хв', 'minimum':0, 'maximum':100, 'target':30, 'direction':'cost'}],
            'students': [
                {'id': cls.student.pk, 'name': 'Перший', 'scores':[60,40]},
                {'id': cls.second.pk, 'name': 'Другий', 'scores':[90,20]},
            ]}
        cls.result = {
            'weights': [{'name':'Знання', 'value': .6}, {'name':'Час','value':.4}],
            'students':[{'student_id':cls.student.pk,'competency_score':60},
                        {'student_id':cls.second.pk,'competency_score':90}],
        }
        cls.analysis = AnalysisRun.objects.create(group=cls.group, profile=cls.profile,
                     created_by=cls.teacher, source_snapshot=cls.source, result_snapshot=cls.result)

    def test_stable_question_shuffle_and_time_tracking(self):
        self.client.force_login(self.student_user)
        url = reverse('quiz_take', args=[self.quiz.pk])
        self.assertEqual(self.client.get(url).status_code, 200)
        first = QuizSession.objects.get(student=self.student, quiz=self.quiz)
        self.assertEqual(self.client.get(url).status_code, 200)
        self.assertEqual(QuizSession.objects.filter(quiz=self.quiz, student=self.student).count(), 1)
        response = self.client.post(url, {f'question_{self.q1.pk}': '0', f'question_{self.q2.pk}': '1'})
        self.assertEqual(response.status_code, 302)
        attempt = QuizAttempt.objects.get(student=self.student, quiz=self.quiz)
        self.assertEqual(set(attempt.question_order), {self.q1.pk, self.q2.pk})
        self.assertIsNotNone(attempt.duration_seconds)
        self.assertEqual(attempt.correct_count, 2)
        self.assertEqual(QuizAttempt.objects.filter(quiz=self.quiz, student=self.student).count(), 1)
        self.assertTrue(AuditEvent.objects.filter(action='quiz_submitted', owner=self.teacher).exists())

    def test_expired_session_refuses_late_submission(self):
        self.client.force_login(self.student_user)
        url = reverse('quiz_take', args=[self.quiz.pk])
        self.client.get(url)
        QuizSession.objects.filter(student=self.student).update(started_at=timezone.now()-timedelta(minutes=5))
        self.assertEqual(self.client.post(url, {f'question_{self.q1.pk}':'0', f'question_{self.q2.pk}':'1'}).status_code,403)
        self.assertFalse(QuizAttempt.objects.filter(student=self.student).exists())

    def test_teacher_can_reopen_only_expired_unsubmitted_session(self):
        self.client.force_login(self.student_user)
        self.client.get(reverse('quiz_take', args=[self.quiz.pk]))
        self.client.force_login(self.teacher)
        reset = reverse('quiz_reset_session', args=[self.quiz.pk, self.student.pk])
        # Cannot reset while still active.
        self.assertEqual(self.client.post(reset).status_code, 302)
        self.assertEqual(QuizSession.objects.filter(quiz=self.quiz, student=self.student).count(), 1)
        QuizSession.objects.filter(student=self.student).update(started_at=timezone.now()-timedelta(minutes=5))
        self.assertEqual(self.client.post(reset).status_code, 302)
        self.assertEqual(QuizSession.objects.filter(quiz=self.quiz, student=self.student).count(), 0)
        self.assertTrue(AuditEvent.objects.filter(action='quiz_session_reopened').exists())
        self.client.force_login(self.student_user)
        self.assertEqual(self.client.get(reverse('quiz_take', args=[self.quiz.pk])).status_code, 200)

    def test_question_difficulty_statistics(self):
        self.client.force_login(self.student_user)
        self.client.post(reverse('quiz_take',args=[self.quiz.pk]),
             {f'question_{self.q1.pk}':'2',f'question_{self.q2.pk}':'1'})
        self.client.force_login(self.teacher)
        response=self.client.get(reverse('quiz_detail',args=[self.quiz.pk]))
        self.assertEqual(response.status_code,200)
        self.assertContains(response,'Статистика складності')
        stats=response.context['question_stats']
        self.assertEqual(stats[self.q1.pk]['wrong'],1)
        self.assertEqual(stats[self.q2.pk]['correct'],1)

    def test_learning_plan_is_specific_and_based_on_explicit_targets(self):
        rows=learning_plans(self.source,self.result)
        self.assertEqual(len(rows),2)
        self.assertEqual(rows[0]['top_priority'],'Знання')
        self.assertEqual(len(rows[1]['priority_items']),0)
        self.client.force_login(self.student_user)
        page=self.client.get(reverse('my_learning_plan',args=[self.analysis.pk]))
        self.assertEqual(page.status_code,200)
        self.assertContains(page,'Перший')
        self.assertNotContains(page,'Другий')
        self.client.force_login(self.student_user2)
        page=self.client.get(reverse('my_learning_plan',args=[self.analysis.pk]))
        self.assertEqual(page.status_code,200)
        self.assertNotContains(page,'Перший')

    def test_experiment_is_reproducible_without_mutation(self):
        before=self.analysis.result_snapshot
        r=experiment_report(self.source,self.result)
        self.assertEqual(r,experiment_report(self.source,self.result))
        self.assertEqual(r['total'],4)
        self.assertEqual(self.analysis.result_snapshot,before)
        self.client.force_login(self.teacher)
        self.assertEqual(self.client.get(reverse('experiments',args=[self.analysis.pk])).status_code,200)
        self.assertEqual(self.client.get(reverse('experiments_csv',args=[self.analysis.pk])).status_code,200)

    def test_older_incomplete_analysis_graceful(self):
        self.client.force_login(self.teacher)
        self.analysis.source_snapshot={}
        self.analysis.save(update_fields=['source_snapshot'])
        self.assertEqual(self.client.get(reverse('experiments',args=[self.analysis.pk])).status_code,200)
        self.assertEqual(self.client.get(reverse('experiments_csv',args=[self.analysis.pk])).status_code,422)
        self.assertEqual(self.client.get(reverse('learning_plans',args=[self.analysis.pk])).status_code,200)

    def test_audit_is_private(self):
        AuditEvent.objects.create(actor=self.student_user, owner=self.teacher,
                                  action='quiz_submitted', entity='quiz', entity_id=self.quiz.pk)
        self.client.force_login(self.teacher)
        self.assertContains(self.client.get(reverse('audit_log')), 'quiz_submitted')
        self.client.force_login(self.other)
        self.assertNotContains(self.client.get(reverse('audit_log')), 'quiz_submitted')
        self.client.force_login(self.student_user)
        self.assertEqual(self.client.get(reverse('audit_log')).status_code, 403)

    def test_only_owner_can_view_teacher_reports(self):
        self.client.force_login(self.other)
        for route in ('learning_plans','experiments','experiments_csv'):
            self.assertEqual(self.client.get(reverse(route,args=[self.analysis.pk])).status_code,404)
        self.client.force_login(self.student_user)
        for route in ('learning_plans','experiments','experiments_csv'):
            self.assertEqual(self.client.get(reverse(route,args=[self.analysis.pk])).status_code,403)

    def test_new_quiz_form_ukrainian_and_time_limit_validation(self):
        self.client.force_login(self.teacher)
        bad = self.client.post(reverse('quiz_create'), {
            'title':'Перевищення', 'group':self.group.pk, 'profile':self.profile.pk,
            'criterion':self.c1.pk, 'time_limit_minutes':999})
        self.assertEqual(bad.status_code,200)
        self.assertFalse(CompetencyQuiz.objects.filter(title='Перевищення').exists())
        self.assertContains(self.client.get(reverse('quiz_create')), 'Час на виконання')
