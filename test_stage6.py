"""Stage 6: access isolation, profile timeline and password lifecycle."""
from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from .models import (StudentAccess, StudentGroup, Student, CompetencyProfile, Criterion,
                     Assessment, AssessmentValue, AnalysisRun)


class StudentPortalTests(TestCase):
    def setUp(self):
        U = get_user_model()
        self.teacher = U.objects.create_user(username='teacher6', password='secure-demo-12345')
        self.other_teacher = U.objects.create_user(username='other_teacher6', password='secure-demo-67890')
        self.student_user = U.objects.create_user(username='account_student6', password='secure-demo-12345')
        self.group = StudentGroup.objects.create(name='Демо', code='G6', created_by=self.teacher)
        self.student = Student.objects.create(group=self.group, code='S6', display_name='Унікальний студент')
        self.other_student = Student.objects.create(group=self.group, code='S7', display_name='Інший секретний студент')
        self.access = StudentAccess.objects.create(user=self.student_user, student=self.student, created_by=self.teacher)
        self.profile = CompetencyProfile.objects.create(name='Курс', discipline='Тест', created_by=self.teacher)
        self.criterion = Criterion.objects.create(profile=self.profile,name='Навички',unit='бали',
                                                  minimum=0,maximum=100,target=80,direction='benefit')
        for value in (65,75):
            record = Assessment.objects.create(student=self.student,profile=self.profile,
                         created_by=self.teacher,status=Assessment.COMPLETE)
            AssessmentValue.objects.create(assessment=record,criterion=self.criterion,value=value)
        other = Assessment.objects.create(student=self.other_student,profile=self.profile,
                                         created_by=self.teacher,status=Assessment.COMPLETE)
        AssessmentValue.objects.create(assessment=other,criterion=self.criterion,value=99)
        self.run = AnalysisRun.objects.create(group=self.group,profile=self.profile,created_by=self.teacher,
           source_snapshot={'profile_name':'Курс','profile_version':1,'students':[
                     {'id':self.student.pk,'scores':[75]}, {'id':self.other_student.pk,'scores':[99]}]},
           result_snapshot={'students':[
                   {'student_id':self.student.pk,'name':'Унікальний студент', 'topsis':0.55,'topsis_rank':2,
                    'vikor_q':0.4,'vikor_rank':2,'recommendations':[{'description':'Повтори вправи'}],
                    'target_summary':{'message':'Потрібна практика'}},
                   {'student_id':self.other_student.pk,'name':'Інший секретний студент',
                    'topsis':0.9,'topsis_rank':1,'vikor_q':0.1,'vikor_rank':1,
                    'recommendations':[{'description':'Секрет іншого'}]}]})

    def test_teacher_can_provision_student_account_and_cannot_cross_own(self):
        self.client.force_login(self.teacher)
        self.assertEqual(self.client.get(reverse('student_account',args=[self.group.pk,self.student.pk])).status_code,200)
        existing=self.client.get(reverse('student_account',args=[self.group.pk,self.student.pk]))
        self.assertContains(existing,self.student_user.username)
        self.client.force_login(self.other_teacher)
        self.assertEqual(self.client.get(reverse('student_account',args=[self.group.pk,self.student.pk])).status_code,404)
        self.assertEqual(self.client.post(reverse('student_account_toggle',args=[self.group.pk,self.student.pk])).status_code,404)

    def test_teacher_creates_new_student_account(self):
        newstudent=Student.objects.create(group=self.group,display_name='Новий',code='S8')
        self.client.force_login(self.teacher)
        result=self.client.post(reverse('student_account',args=[self.group.pk,newstudent.pk]),{
            'username':'new_pupil6','password1':'long-strong-pass-2000','password2':'long-strong-pass-2000'})
        self.assertEqual(result.status_code,302)
        access=StudentAccess.objects.get(student=newstudent)
        self.assertEqual(access.user.username,'new_pupil6')
        self.assertTrue(access.user.check_password('long-strong-pass-2000'))
        self.assertFalse(access.user.is_staff)

    def test_only_own_data_in_portal_and_progress(self):
        self.client.force_login(self.student_user)
        resp=self.client.get(reverse('student_portal'))
        self.assertEqual(resp.status_code,200)
        self.assertContains(resp,'Унікальний студент')
        self.assertContains(resp,'Повтори вправи')
        self.assertNotContains(resp,'Інший секретний студент')
        self.assertNotContains(resp,'Секрет іншого')
        self.assertContains(resp,'75,00')
        self.assertContains(resp,'65,00')
        self.assertContains(resp,'student-progress-data')
        self.assertEqual(self.client.get(reverse('dashboard')).status_code,302)
        self.assertEqual(self.client.get(reverse('dashboard')).url,reverse('student_portal'))

    def test_student_cannot_use_teacher_routes_even_with_guessed_urls(self):
        self.client.force_login(self.student_user)
        teacher_urls=[
            reverse('group_detail',args=[self.group.pk]),reverse('assessment_detail',args=[Assessment.objects.first().pk]),
            reverse('analysis_detail',args=[self.run.pk]),reverse('analysis_analytics',args=[self.run.pk]),
            reverse('analysis_report',args=[self.run.pk]),reverse('analysis_export_pdf',args=[self.run.pk]),
            reverse('analysis_export_xlsx',args=[self.run.pk]),reverse('analysis_sensitivity',args=[self.run.pk]),
            reverse('analysis_create'),reverse('group_create'),
            reverse('student_account',args=[self.group.pk,self.student.pk])]
        for url in teacher_urls:
            with self.subTest(url=url): self.assertEqual(self.client.get(url).status_code,403)
        self.assertEqual(self.client.post(reverse('analysis_sensitivity_csv',args=[self.run.pk])).status_code,403)

    def test_revocation_closes_access_and_password_reset(self):
        self.client.force_login(self.teacher)
        response=self.client.post(reverse('student_account_password',args=[self.group.pk,self.student.pk]),{
            'password1':'brand-new-strong-pass-2026','password2':'brand-new-strong-pass-2026'})
        self.assertEqual(response.status_code,302)
        self.student_user.refresh_from_db()
        self.assertTrue(self.student_user.check_password('brand-new-strong-pass-2026'))
        self.client.force_login(self.student_user)
        self.assertEqual(self.client.get(reverse('student_portal')).status_code,200)
        self.client.force_login(self.teacher)
        self.client.post(reverse('student_account_toggle',args=[self.group.pk,self.student.pk]))
        self.student_user.refresh_from_db(); self.access.refresh_from_db()
        self.assertFalse(self.student_user.is_active)
        self.assertFalse(self.access.is_active)
        self.client.force_login(self.student_user)
        self.assertIn(self.client.get(reverse('student_portal')).status_code,(302,403))
        self.client.logout()
        self.assertFalse(self.client.login(username='account_student6',password='brand-new-strong-pass-2026'))

    def test_teacher_without_student_mapping_cannot_see_student_portal(self):
        self.client.force_login(self.teacher)
        self.assertEqual(self.client.get(reverse('student_portal')).status_code,403)

    def test_anonymous_cannot_open_or_create_account(self):
        self.assertEqual(self.client.get(reverse('student_portal')).status_code,302)
        self.assertEqual(self.client.post(reverse('student_account',args=[self.group.pk,self.student.pk]),
                          {'username':'nope'}).status_code,302)

    def test_old_analysis_without_id_does_not_leak_by_name(self):
        self.run.result_snapshot={'students':[{'name':'Унікальний студент','recommendations':[{'description':'Небезпечний збіг'}]}]}
        self.run.save(update_fields=['result_snapshot'])
        self.client.force_login(self.student_user)
        response=self.client.get(reverse('student_portal'))
        self.assertNotContains(response,'Небезпечний збіг')
