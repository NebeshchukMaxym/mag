"""Django integration: access control and saved-analysis immutability for Stage 5."""
from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from .models import AnalysisRun, CompetencyProfile, StudentGroup
from .decision_methods import topsis, vikor


class SensitivityEndpointsTest(TestCase):
    def setUp(self):
        User=get_user_model()
        self.owner=User.objects.create_user('sensitivity_owner',password='secure-demo-12345')
        self.other=User.objects.create_user('sensitivity_other',password='secure-demo-67890')
        group=StudentGroup.objects.create(code='SEN5',name='Тестова',created_by=self.owner)
        profile=CompetencyProfile.objects.create(name='Основи',discipline='Основи',created_by=self.owner)
        matrix=[[82,75,30],[74,90,35],[88,70,28]]
        names=['Студент А','Студент Б','Студент В']
        t=topsis(matrix,[.5,.3,.2],['benefit','benefit','cost'])
        v=vikor(matrix,[.5,.3,.2],['benefit','benefit','cost'],.5)
        self.run=AnalysisRun.objects.create(group=group,profile=profile,created_by=self.owner,
            source_snapshot={'group_name':'SEN5','profile_name':'Основи','profile_version':1,
                'criteria':[{'name':'Знання','unit':'бали','direction':'benefit'},
                            {'name':'Навички','unit':'бали','direction':'benefit'},
                            {'name':'Час','unit':'хв','direction':'cost'}],
                'students':[{'name':name,'scores':scores} for name,scores in zip(names,matrix)],'v':.5},
            result_snapshot={'weights':[{'name':name,'value':weight} for name,weight in zip(['Знання','Навички','Час'],[.5,.3,.2])],
                'students':[{'name':name,'topsis_rank':t.ranks[i],'vikor_rank':v.ranks[i]} for i,name in enumerate(names)],
                'vikor':{'v':.5}})

    def form_data(self):
        return {'w_0':'10','w_1':'80','w_2':'10','v':'0.50','criterion':'1'}

    def test_anonymous_redirect(self):
        self.assertEqual(self.client.get(reverse('analysis_sensitivity',args=[self.run.pk])).status_code,302)

    def test_non_owner_cannot_open_or_export(self):
        self.client.force_login(self.other)
        self.assertEqual(self.client.get(reverse('analysis_sensitivity',args=[self.run.pk])).status_code,404)
        self.assertEqual(self.client.post(reverse('analysis_sensitivity_csv',args=[self.run.pk]),self.form_data()).status_code,404)

    def test_owner_get_and_post_do_not_modify_snapshot(self):
        original=self.run.result_snapshot.copy()
        self.client.force_login(self.owner)
        response=self.client.get(reverse('analysis_sensitivity',args=[self.run.pk]))
        self.assertEqual(response.status_code,200)
        self.assertContains(response,'Аналіз чутливості рейтингів')
        post=self.client.post(reverse('analysis_sensitivity',args=[self.run.pk]),self.form_data())
        self.assertEqual(post.status_code,200)
        self.assertContains(post,'21')
        self.run.refresh_from_db()
        self.assertEqual(self.run.result_snapshot,original)
        self.assertEqual(AnalysisRun.objects.count(),1)

    def test_invalid_sum_yields_message(self):
        self.client.force_login(self.owner)
        data=self.form_data(); data['w_2']='20'
        response=self.client.post(reverse('analysis_sensitivity',args=[self.run.pk]),data)
        self.assertEqual(response.status_code,200)
        self.assertContains(response,'Сума ваг повинна дорівнювати 100%')

    def test_csv_download_and_bad_request(self):
        self.client.force_login(self.owner)
        response=self.client.post(reverse('analysis_sensitivity_csv',args=[self.run.pk]),self.form_data())
        self.assertEqual(response.status_code,200)
        self.assertEqual(response['Content-Type'],'text/csv; charset=utf-8')
        self.assertTrue(response.content.startswith(b'\xef\xbb\xbf'))
        self.assertEqual(len(response.content.decode('utf-8-sig').splitlines()),64)
        wrong=self.form_data();wrong['criterion']='1000'
        self.assertEqual(self.client.post(reverse('analysis_sensitivity_csv',args=[self.run.pk]),wrong).status_code,400)
