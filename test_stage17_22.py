"""Integration and pure-function validation for stages 17–22."""
import csv
import io
import json
from decimal import Decimal
from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.core.exceptions import ValidationError
from .models import (StudentGroup, Student, StudentAccess, CompetencyProfile, Criterion,
                     Assessment, AssessmentValue, AnalysisRun, CompetencyQuiz, QuizQuestion,
                     QuizAttempt, ExpertPanel, PanelExpert, CompetencyArea, CriterionArea,
                     DataImportBatch)
from .stage17_22_services import geometric_ahp, item_quality, fixed_scale_group_comparison, area_report
from .import_service import prepare, apply_import


class Stage17To22Tests(TestCase):
    @classmethod
    def setUpTestData(cls):
        u=get_user_model()
        cls.teacher=u.objects.create_user(username='t1722',password='test-password')
        cls.other=u.objects.create_user(username='other1722',password='test-password')
        cls.student_user=u.objects.create_user(username='stu1722',password='test-password')
        cls.group=StudentGroup.objects.create(name='Група 1',code='G1722',created_by=cls.teacher)
        cls.group2=StudentGroup.objects.create(name='Група 2',code='H1722',created_by=cls.teacher)
        cls.profile=CompetencyProfile.objects.create(name='Компетенції',discipline='Тест',created_by=cls.teacher)
        cls.a=Criterion.objects.create(profile=cls.profile,name='Знання',minimum=0,maximum=100,target=75,order=0)
        cls.b=Criterion.objects.create(profile=cls.profile,name='Час',minimum=0,maximum=100,target=30,
                                        direction='cost',order=1)
        cls.student=Student.objects.create(group=cls.group,code='S1',display_name='Студент 1')
        cls.second=Student.objects.create(group=cls.group2,code='S2',display_name='Студент 2')
        StudentAccess.objects.create(user=cls.student_user, student=cls.student, created_by=cls.teacher)
        for st, scores in [(cls.student,[80,40]),(cls.second,[60,20])]:
            assessment=Assessment.objects.create(student=st,profile=cls.profile,
                                                  created_by=cls.teacher,status='completed')
            for c,v in zip([cls.a,cls.b],scores):
                AssessmentValue.objects.create(assessment=assessment,criterion=c,value=v)
        cls.analysis=AnalysisRun.objects.create(created_by=cls.teacher,group=cls.group,profile=cls.profile,
            source_snapshot={'algorithm_version':'v3.1','v':0.5,'criteria':[
                {'id':cls.a.pk,'name':'Знання','direction':'benefit','minimum':0,'maximum':100},
                {'id':cls.b.pk,'name':'Час','direction':'cost','minimum':0,'maximum':100}],
                'students':[{'id':cls.student.pk,'name':'Студент 1','scores':[80,40]},
                            {'id':cls.second.pk,'name':'Студент 2','scores':[60,20]}]},
            result_snapshot={'weights':[{'name':'Знання','value':0.6,'percent':60},
                                         {'name':'Час','value':0.4,'percent':40}],
                'ahp':{'cr':0,'is_consistent':True},
                'students':[{'name':'Студент 1','competency_score':72,'topsis':0.7,'vikor_q':0.2,'topsis_rank':1,'vikor_rank':1},
                            {'name':'Студент 2','competency_score':44,'topsis':0.3,'vikor_q':0.8,'topsis_rank':2,'vikor_rank':2}]})

    def test_geometric_ahp_equal_experts_and_inconsistent_rejection(self):
        a=[[1,2],[.5,1]]
        result=geometric_ahp([a,a])
        self.assertAlmostEqual(result['weights'][0],2/3,places=5)
        self.assertAlmostEqual(result['matrix'][0][1],2,places=5)
        with self.assertRaises(ValueError): geometric_ahp([a])

    def test_panel_owner_invite_and_member_submit(self):
        self.client.force_login(self.teacher)
        response=self.client.post(reverse('expert_panels'), {'title':'Панель','profile':self.profile.pk})
        self.assertEqual(response.status_code,302)
        panel=ExpertPanel.objects.get(owner=self.teacher)
        self.assertEqual(len(panel.criteria_snapshot),2)
        page=reverse('panel_detail',args=[panel.pk])
        self.assertEqual(self.client.get(page).status_code,200)
        self.client.post(page,{'action':'invite','username':self.other.username})
        self.assertTrue(PanelExpert.objects.filter(panel=panel,user=self.other).exists())
        self.client.post(page,{'action':'submit','pair_0_1':'2'})
        self.client.force_login(self.other)
        self.assertEqual(self.client.post(page,{'action':'submit','pair_0_1':'3'}).status_code,302)
        self.assertContains(self.client.get(page),'Узагальнені ваги')
        self.assertIsNotNone(PanelExpert.objects.get(panel=panel,user=self.other).matrix)

    def test_panel_rejects_student_and_non_member(self):
        self.client.force_login(self.teacher)
        self.client.post(reverse('expert_panels'), {'title':'Панель','profile':self.profile.pk})
        panel=ExpertPanel.objects.get(owner=self.teacher)
        url=reverse('panel_detail',args=[panel.pk])
        self.client.post(url,{'action':'invite','username':self.student_user.username})
        self.assertFalse(PanelExpert.objects.filter(panel=panel,user=self.student_user).exists())
        self.client.force_login(self.student_user)
        self.assertEqual(self.client.get(url).status_code,403)

    def test_areas_validation_and_normalization(self):
        area=CompetencyArea(profile=self.profile,name='Програмування')
        area.full_clean();area.save()
        mapping=CriterionArea(criterion=self.a,area=area)
        mapping.full_clean();mapping.save()
        rows,unmapped=area_report(self.profile,[{'name':'С1','score_map':{self.a.pk:80,self.b.pk:40}}])
        self.assertEqual(rows[0]['students'][0]['value'],80)
        self.assertEqual([c.pk for c in unmapped],[self.b.pk])
        area.parent=area
        with self.assertRaises(ValidationError): area.full_clean()

    def test_areas_teacher_scope(self):
        self.client.force_login(self.teacher)
        url=reverse('competence_areas',args=[self.profile.pk])
        self.assertEqual(self.client.post(url,{'action':'create','name':'Розробка','description':''}).status_code,302)
        self.assertEqual(CompetencyArea.objects.filter(profile=self.profile).count(),1)
        area=CompetencyArea.objects.get(profile=self.profile)
        self.client.post(url,{'action':'assign','criterion_id':self.a.pk,'area_id':area.pk})
        self.assertEqual(CriterionArea.objects.get(criterion=self.a).area,area)
        self.client.force_login(self.other)
        self.assertEqual(self.client.get(url).status_code,404)
        self.client.force_login(self.student_user)
        self.assertEqual(self.client.get(url).status_code,403)

    def test_quality_minimum_sample_and_teacher_scope(self):
        quiz=CompetencyQuiz.objects.create(title='Тест',group=self.group,profile=self.profile,
                                           criterion=self.a,created_by=self.teacher,is_published=True)
        q1=QuizQuestion.objects.create(quiz=quiz,text='А?',options=['a','b','c','d'],correct_index=0)
        q2=QuizQuestion.objects.create(quiz=quiz,text='Б?',options=['a','b','c','d'],correct_index=1)
        self.assertIsNone(item_quality([q1,q2],[])['kr20'])
        self.client.force_login(self.teacher)
        self.assertEqual(self.client.get(reverse('quiz_quality',args=[quiz.pk])).status_code,200)
        self.client.force_login(self.other)
        self.assertEqual(self.client.get(reverse('quiz_quality',args=[quiz.pk])).status_code,404)

    def test_group_comparison_fixed_weights_and_scope(self):
        self.client.force_login(self.teacher)
        page=self.client.get(reverse('group_comparison'), {'analysis':str(self.analysis.pk)})
        self.assertEqual(page.status_code,200)
        stats=page.context['report']
        self.assertEqual(len(stats),2)
        self.assertEqual(stats[0]['mean'],72)
        self.assertEqual(stats[1]['mean'],68)
        self.client.force_login(self.other)
        self.assertEqual(self.client.get(reverse('group_comparison'), {'analysis':self.analysis.pk}).status_code,404)

    def test_import_groups_preview_commit_and_replay(self):
        data=b'code,name\nN173,New Group\n'
        self.client.force_login(self.teacher)
        url=reverse('data_import')
        for mode in ('no','yes'):
            r=self.client.post(url,{'kind':'groups','commit':mode,
                'file': __import__('django').core.files.uploadedfile.SimpleUploadedFile('groups.csv',data)})
            self.assertEqual(r.status_code,200 if mode=='no' else 302)
        self.assertEqual(StudentGroup.objects.filter(code='N173',created_by=self.teacher).count(),1)
        self.assertEqual(DataImportBatch.objects.filter(owner=self.teacher).count(),1)
        r=self.client.post(url,{'kind':'groups','commit':'yes',
            'file': __import__('django').core.files.uploadedfile.SimpleUploadedFile('groups.csv',data)})
        self.assertEqual(r.status_code,200)
        self.assertEqual(StudentGroup.objects.filter(code='N173').count(),1)

    def test_import_atomic_invalid_rows(self):
        from django.core.files.uploadedfile import SimpleUploadedFile
        self.client.force_login(self.teacher)
        r=self.client.post(reverse('data_import'),{'kind':'groups','commit':'yes',
            'file':SimpleUploadedFile('groups.csv',b'code,name\nZ171,Okay\nZ171,Duplicate\n')})
        self.assertEqual(r.status_code,200)
        self.assertFalse(StudentGroup.objects.filter(code='Z171').exists())

    def test_import_students_and_score_complete(self):
        from django.core.files.uploadedfile import SimpleUploadedFile
        self.client.force_login(self.teacher)
        u=reverse('data_import')
        self.client.post(u,{'kind':'students','commit':'yes',
            'file':SimpleUploadedFile('students.csv',b'group_code,student_code,display_name\nG1722,NEW1,New Student\n')})
        self.assertTrue(Student.objects.filter(code='NEW1').exists())
        csv_data=f'group_code,student_code,profile_id,criterion_name,value\nG1722,NEW1,{self.profile.pk},Знання,90\nG1722,NEW1,{self.profile.pk},Час,25\n'.encode('utf-8')
        response=self.client.post(u,{'kind':'scores','commit':'yes','file':SimpleUploadedFile('scores.csv',csv_data)})
        self.assertEqual(response.status_code,302)
        a=Assessment.objects.get(student__code='NEW1',profile=self.profile)
        self.assertEqual(a.status,Assessment.COMPLETE)
        self.assertEqual(a.values.count(),2)
        self.assertEqual(Assessment.objects.filter(student=self.student).count(),1)

    def test_import_questions_rejects_published(self):
        from django.core.files.uploadedfile import SimpleUploadedFile
        q=CompetencyQuiz.objects.create(title='Чернетка',created_by=self.teacher,profile=self.profile,
                                         group=self.group,criterion=self.a)
        csv_data=f'quiz_id,text,option_1,option_2,option_3,option_4,correct,difficulty\n{q.pk},Some question,A,B,C,D,2,easy\n'.encode()
        self.client.force_login(self.teacher)
        self.assertEqual(self.client.post(reverse('data_import'),{'kind':'questions','commit':'yes',
            'file':SimpleUploadedFile('q.csv',csv_data)}).status_code,302)
        self.assertEqual(q.questions.count(),1)
        self.assertEqual(q.questions.first().correct_index,1)
        q.is_published=True;q.save(update_fields=['is_published'])
        self.assertEqual(self.client.post(reverse('data_import'),{'kind':'questions','commit':'yes',
            'file':SimpleUploadedFile('q2.csv',csv_data.replace(b'Some question',b'Other question'))}).status_code,200)
        self.assertEqual(q.questions.count(),1)

    def test_research_report_json_scope_and_repeatability(self):
        self.client.force_login(self.teacher)
        url=reverse('research_report',args=[self.analysis.pk])
        self.assertEqual(self.client.get(url).status_code,200)
        result=self.client.get(url,{'format':'json'})
        self.assertEqual(result.status_code,200)
        self.assertEqual(result.content,self.client.get(url,{'format':'json'}).content)
        self.assertEqual(json.loads(result.content)['analysis_id'],self.analysis.pk)
        self.client.force_login(self.other)
        self.assertEqual(self.client.get(url).status_code,404)
        self.client.force_login(self.student_user)
        self.assertEqual(self.client.get(url).status_code,403)

    def test_parent_area_includes_child_criteria(self):
        parent=CompetencyArea.objects.create(profile=self.profile,name='Професійні навички')
        child=CompetencyArea.objects.create(profile=self.profile,name='Технології',parent=parent)
        CriterionArea.objects.create(criterion=self.a,area=child)
        result,_=area_report(self.profile,[{'name':'І','score_map':{self.a.pk:80,self.b.pk:30}}])
        self.assertEqual(result[0]['students'][0]['value'],80)
        self.assertEqual(result[1]['students'][0]['value'],80)

    def test_quality_kr20_available_for_varied_results(self):
        from types import SimpleNamespace
        questions=[SimpleNamespace(pk=i,correct_index=0,text=f'{i}') for i in range(1,4)]
        attempts=[]
        for answers in [[0,0,0],[0,0,1],[0,1,1],[1,1,1],[1,0,0],[0,1,0]]:
            attempts.append(SimpleNamespace(answers={str(i):v for i,v in enumerate(answers,1)}))
        r=item_quality(questions,attempts)
        self.assertIsNotNone(r['kr20'])
        self.assertEqual(r['attempts'],6)
        self.assertTrue(all(v['facility'] is not None for v in r['questions']))

    def test_import_excel_groups(self):
        from django.core.files.uploadedfile import SimpleUploadedFile
        from openpyxl import Workbook
        wb=Workbook();ws=wb.active
        ws.append(['code','name']);ws.append(['XLS1','Тестова з Excel'])
        f=io.BytesIO();wb.save(f)
        self.client.force_login(self.teacher)
        response=self.client.post(reverse('data_import'),{
            'kind':'groups','commit':'yes','file':SimpleUploadedFile('group.xlsx', f.getvalue())})
        self.assertEqual(response.status_code,302)
        self.assertTrue(StudentGroup.objects.filter(code='XLS1',created_by=self.teacher).exists())

    def test_collective_ahp_applied_to_new_ranking(self):
        # Need two students in the selected group; other group isn't compared in same run.
        third=Student.objects.create(group=self.group,code='S3',display_name='Студент 3')
        a=Assessment.objects.create(student=third,profile=self.profile,created_by=self.teacher,status='completed')
        AssessmentValue.objects.create(assessment=a,criterion=self.a,value=60)
        AssessmentValue.objects.create(assessment=a,criterion=self.b,value=20)
        panel=ExpertPanel.objects.create(owner=self.teacher,profile=self.profile,title='Груповий AHP',
            criteria_snapshot=[{'id':self.a.pk,'name':'Знання'},{'id':self.b.pk,'name':'Час'}])
        PanelExpert.objects.create(panel=panel,user=self.teacher,matrix=[[1,2],[.5,1]],cr=0)
        PanelExpert.objects.create(panel=panel,user=self.other,matrix=[[1,3],[1/3,1]],cr=0)
        self.client.force_login(self.teacher)
        data={'group':self.group.pk,'profile':self.profile.pk,'v':'0.5','expert_panel':panel.pk,
              f'pair_{self.a.pk}_{self.b.pk}':'1'}
        response=self.client.post(reverse('analysis_create'),data)
        self.assertEqual(response.status_code,302)
        run=AnalysisRun.objects.filter(created_by=self.teacher).order_by('-pk').first()
        self.assertEqual(run.source_snapshot['expert_panel']['expert_count'],2)
        self.assertAlmostEqual(run.source_snapshot['pairwise_matrix'][0][1], 6**.5, places=6)
        self.assertEqual(len(run.result_snapshot['students']),2)
