import json
import uuid
from unittest.mock import patch
from django.test import TestCase, Client
from django.urls import reverse
from accounts.models import Account
from activities.models import Activity
from guided_notes.services import execute_export
from guided_notes.models import ExportAttempt
from .support import simple_document, MemorySheets


class HttpWorkflowTests(TestCase):
    def test_import_preview_uses_gid_from_complete_link_without_separate_field(self):
        teacher = Account.objects.create_user('t', role='TEACHER')
        client = Client(); client.force_login(teacher)
        activity = Activity.objects.create(owner=teacher, name='分頁辨識')
        url = reverse('prepare', args=[activity.pk])
        for suffix, explicit, wanted in [('?gid=1560725402#gid=1560725402', '', 1560725402),
                                         ('#gid=7', '', 7), ('?gid=7', '', 7),
                                         ('?gid=7', '0', 0)]:
            with self.subTest(suffix=suffix, explicit=explicit):
                document = simple_document(2)
                document['sheet_id'] = wanted
                with patch('classroom.views.GoogleSheets') as google:
                    google.return_value.fetch.return_value = document
                    response = client.post(url, {'action':'preview', 'spreadsheet':
                        'https://docs.google.com/spreadsheets/d/test_google_sheet_id/edit'+suffix,
                        'sheet_id':explicit})
                    self.assertEqual(response.status_code, 302)
                    google.return_value.fetch.assert_called_once_with('test_google_sheet_id', wanted)
                preview = client.session[f'import_preview_{activity.pk}']
                self.assertEqual(preview['document']['sheet_id'], wanted)
                self.assertEqual(len(preview['mapping']), 2)

    def test_missing_or_invalid_gid_does_not_contact_google(self):
        teacher = Account.objects.create_user('t', role='TEACHER')
        client = Client(); client.force_login(teacher)
        activity = Activity.objects.create(owner=teacher, name='分頁驗證')
        for suffix in ['', '?gid=-1', '#gid=abc']:
            with self.subTest(suffix=suffix), patch('classroom.views.GoogleSheets') as google:
                response = client.post(reverse('prepare', args=[activity.pk]), {
                    'action':'preview','spreadsheet':
                    'https://docs.google.com/spreadsheets/d/test_google_sheet_id/edit'+suffix})
                self.assertEqual(response.status_code, 400)
                self.assertContains(response, '請貼上包含 gid 的完整連結', status_code=400)
                google.assert_not_called()

    def test_teacher_two_groups_full_workflow_with_google_mock(self):
        teacher = Account.objects.create_user('t', password='test-only-secret', role='TEACHER')
        a = Account.objects.create_user('a', password='test-only-secret', created_by=teacher)
        b = Account.objects.create_user('b', password='test-only-secret', created_by=teacher)
        clients = [Client() for _ in range(3)]
        for client, username in zip(clients, ['t', 'a', 'b']):
            self.assertTrue(client.login(username=username, password='test-only-secret'))
        t, ca, cb = clients
        self.assertEqual(t.post('/', {'name':'完整流程'}).status_code, 302)
        activity = Activity.objects.get(name='完整流程')
        prepare = reverse('prepare', args=[activity.pk])
        for account, name in [(a,'A'),(b,'B')]:
            self.assertEqual(t.post(prepare, {'action':'add','account_id':account.pk,'group_name':name}).status_code,302)
        adapter = MemorySheets(simple_document(2,3,2))
        adapter.document['spreadsheet_id'] = 'test_google_sheet_id'
        with patch('classroom.views.GoogleSheets', return_value=adapter):
            self.assertEqual(t.post(prepare, {'action':'preview','spreadsheet':'fixture_only_shifted','sheet_id':7}).status_code,302)
        token = t.session[f'import_preview_{activity.pk}']['token']
        self.assertEqual(t.post(prepare, {'action':'confirm_import','token':token}).status_code,302)
        questions = list(activity.questions.all())
        self.assertEqual(t.post(prepare, {'action':'keys',**{f'key_{q.pk}':'test-key' for q in questions}}).status_code,302)
        state_url = reverse('state',args=[activity.pk])
        def control(action,question=None):
            version=t.get(state_url).json()['version']
            data={'version':version}
            if question: data['question_id']=question.pk
            self.assertEqual(t.post(reverse('control',args=[activity.pk,action]),data).status_code,302)
        control('start')
        for question in questions:
            control('open',question)
            for client, answer in [(ca,'wrong-first'),(cb,'test-key')]:
                response=client.post(reverse('submit',args=[activity.pk,question.pk]),
                    json.dumps({'answer':answer,'request_id':str(uuid.uuid4())}),content_type='application/json')
                self.assertEqual(response.status_code,200)
            self.assertNotIn('rows',ca.get(state_url).json()['current'])
            control('close',question)
        control('finish')
        final=ca.get(state_url).json()
        self.assertEqual(len(final['results']),2)
        self.assertEqual(final['results'][0]['rows'][0]['rank'],1)
        with patch('guided_notes.services.GoogleSheets',return_value=adapter):
            self.assertEqual(t.post(reverse('export',args=[activity.pk]),{'action':'preview'}).status_code,302)
            attempt=ExportAttempt.objects.get(activity=activity)
            self.assertEqual(t.post(reverse('export',args=[activity.pk]),{'action':'execute','attempt_id':attempt.pk}).status_code,302)
        attempt.refresh_from_db()
        self.assertEqual(attempt.status,'SUCCEEDED')
        self.assertTrue(all(item['after']=='wrong-first' for item in attempt.items))

    def test_teacher_representative_creation_and_invalid_password(self):
        teacher=Account.objects.create_user('t',password='test-only-secret',role='TEACHER')
        client=Client(); client.force_login(teacher)
        response=client.post(reverse('representatives'),{'username':'representative','first_name':'A 組',
            'password1':'a-distinct-long-test-password','password2':'a-distinct-long-test-password'})
        self.assertEqual(response.status_code,302)
        account=Account.objects.get(username='representative')
        self.assertEqual(account.role,'GROUP'); self.assertEqual(account.created_by,teacher)
        response=client.post(reverse('representatives'),{'username':'bad','password1':'123','password2':'123'})
        self.assertEqual(response.status_code,200)
        self.assertFalse(Account.objects.filter(username='bad').exists())
