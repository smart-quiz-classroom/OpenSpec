import json
import uuid
from unittest.mock import patch
from django.test import TestCase, Client
from django.urls import reverse
from accounts.models import Account
from activities.models import Activity, ActivityParticipation
from guided_notes.services import execute_export, confirm_import
from guided_notes.parsing import discover
from guided_notes.models import ExportAttempt
from .support import simple_document, MemorySheets


class HttpWorkflowTests(TestCase):
    def test_dashboard_current_and_history_tabs_filter_by_role_and_state(self):
        teacher = Account.objects.create_user('dashboard-teacher', role='TEACHER')
        group = Account.objects.create_user('dashboard-group')
        activities = {}
        for state, name in [
            (Activity.State.PREPARING, '準備中課堂'),
            (Activity.State.RUNNING, '進行中課堂'),
            (Activity.State.FINISHED, '已結束課堂'),
        ]:
            activity = Activity.objects.create(owner=teacher, name=name, state=state)
            activities[state] = activity
            ActivityParticipation.objects.create(
                activity=activity, account=group, group_name=f'{name}組', position=1)

        teacher_client = Client()
        teacher_client.force_login(teacher)
        current = teacher_client.get(reverse('dashboard'))
        self.assertContains(current, '準備中課堂')
        self.assertContains(current, '進行中課堂')
        self.assertNotContains(current, '已結束課堂')
        self.assertContains(current, 'href="?tab=current" class="active"')
        self.assertContains(current, 'badge state-preparing')
        self.assertContains(current, 'badge state-running')

        history = teacher_client.get(reverse('dashboard'), {'tab': 'history'})
        self.assertContains(history, '已結束課堂')
        self.assertNotContains(history, '準備中課堂')
        self.assertNotContains(history, '進行中課堂')
        self.assertContains(history, 'href="?tab=history" class="active"')
        self.assertContains(history, 'badge state-finished')

        group_client = Client()
        group_client.force_login(group)
        current = group_client.get(reverse('dashboard'))
        self.assertContains(current, '準備中課堂')
        self.assertContains(current, '進行中課堂')
        self.assertNotContains(current, '已結束課堂')
        history = group_client.get(reverse('dashboard'), {'tab': 'history'})
        self.assertContains(history, '已結束課堂')
        self.assertNotContains(history, '準備中課堂')

        empty_teacher = Account.objects.create_user('empty-teacher', role='TEACHER')
        empty_client = Client()
        empty_client.force_login(empty_teacher)
        self.assertContains(empty_client.get(reverse('dashboard')),
                            '目前沒有準備中或進行中的活動')
        self.assertContains(empty_client.get(reverse('dashboard'), {'tab': 'history'}),
                            '尚無歷史活動')

        empty_group = Account.objects.create_user('empty-group')
        empty_group_client = Client()
        empty_group_client.force_login(empty_group)
        self.assertContains(empty_group_client.get(reverse('dashboard')),
                            '目前沒有可參與的活動')
        self.assertContains(empty_group_client.get(reverse('dashboard'), {'tab': 'history'}),
                            '尚無歷史活動')

    def test_sidebar_account_page_and_analytics_placeholder(self):
        teacher = Account.objects.create_user(
            'teacher-profile', password='test-only-secret', first_name='Tina',
            last_name='Teacher', email='teacher@example.test', role='TEACHER')
        other = Account.objects.create_user(
            'other-profile', password='other-test-secret', email='other@example.test')
        anonymous = Client()
        account_url = reverse('account')
        response = anonymous.get(account_url)
        self.assertRedirects(response, f'{reverse("login")}?next={account_url}')
        self.assertContains(anonymous.get(reverse('login')), '登入')

        client = Client()
        client.force_login(teacher)
        response = client.get(account_url)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'id="sidebar-toggle"')
        self.assertContains(response, 'aria-controls="site-sidebar"')
        self.assertContains(response, 'src="/static/site.js"')
        self.assertContains(response, 'teacher-profile')
        self.assertContains(response, 'Tina Teacher')
        self.assertContains(response, 'teacher@example.test')
        self.assertContains(response, '教師')
        self.assertNotContains(response, 'other-profile')
        self.assertNotContains(response, 'other@example.test')
        self.assertNotContains(response, 'test-only-secret')
        self.assertNotContains(response, 'other-test-secret')

        response = client.get(f'{account_url}?user_id={other.pk}')
        self.assertNotContains(response, 'other-profile')
        analytics = client.get(reverse('learning_analytics'))
        self.assertContains(analytics, '此功能尚未實作，敬請期待')
        self.assertNotContains(analytics, '正確率')
        self.assertContains(analytics, '帳號資訊')

        logout = client.post(reverse('logout'))
        self.assertEqual(logout.status_code, 302)
        self.assertEqual(logout.url, reverse('login'))
        self.assertRedirects(client.get(account_url),
                             f'{reverse("login")}?next={account_url}')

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

    def test_import_preview_cancel_preserves_answers_and_confirm_replaces_them(self):
        teacher = Account.objects.create_user('import-owner', role='TEACHER')
        client = Client()
        client.force_login(teacher)
        activity = Activity.objects.create(owner=teacher, name='匯入確認')
        prepare_url = reverse('prepare', args=[activity.pk])
        first_document = simple_document(2)
        first_document['spreadsheet_id'] = 'test_google_sheet_id'
        first_adapter = MemorySheets(first_document)
        with patch('classroom.views.GoogleSheets', return_value=first_adapter):
            self.assertEqual(client.post(prepare_url, {
                'action': 'preview', 'spreadsheet': 'test_google_sheet_id', 'sheet_id': 7,
            }).status_code, 302)
            session_key = f'import_preview_{activity.pk}'
            token = client.session[session_key]['token']
            first_preview = client.get(prepare_url)
            self.assertContains(first_preview, 'class="import-modal-backdrop"')
            self.assertContains(first_preview, 'class="card import-preview-modal"')
            self.assertContains(first_preview, 'role="dialog" aria-modal="true"')
            self.assertContains(first_preview, 'aria-labelledby="import-preview-title"')
            self.assertNotContains(first_preview, 'class="import-warning"')
            self.assertEqual(client.post(prepare_url, {
                'action': 'confirm_import', 'token': token,
            }).status_code, 302)

        first_questions = list(activity.questions.all())
        self.assertEqual(len(first_questions), 2)
        self.assertEqual(client.post(prepare_url, {
            'action': 'keys',
            **{f'key_{question.pk}': '保留的答案' for question in first_questions},
        }).status_code, 302)
        client.get(prepare_url)
        original_ids = [question.pk for question in first_questions]

        second_document = simple_document(3, row_offset=2)
        second_document['spreadsheet_id'] = 'test_google_sheet_id'
        second_adapter = MemorySheets(second_document)
        with patch('classroom.views.GoogleSheets', return_value=second_adapter):
            self.assertEqual(client.post(prepare_url, {
                'action': 'preview', 'spreadsheet': 'test_google_sheet_id', 'sheet_id': 7,
            }).status_code, 302)
            token = client.session[session_key]['token']
            second_preview = client.get(prepare_url)
            self.assertContains(second_preview, 'class="import-warning"')
            self.assertContains(second_preview, '注意:重新匯入會清除原答案設定。')
            self.assertContains(second_preview, '確認匯入')
            self.assertContains(second_preview, '取消')
            self.assertEqual(client.post(prepare_url, {'action': 'cancel_preview'}).status_code, 302)

            self.assertNotIn(session_key, client.session)
            self.assertEqual(list(activity.questions.values_list('id', flat=True)), original_ids)
            self.assertTrue(all(
                question.answer_key.answers == ['保留的答案']
                for question in activity.questions.select_related('answer_key')))

            self.assertEqual(client.post(prepare_url, {
                'action': 'preview', 'spreadsheet': 'test_google_sheet_id', 'sheet_id': 7,
            }).status_code, 302)
            token = client.session[session_key]['token']
            self.assertEqual(client.post(prepare_url, {
                'action': 'confirm_import', 'token': token,
            }).status_code, 302)
            confirmation = client.get(prepare_url)
            self.assertContains(confirmation, '已匯入 3 題題目')

        imported_questions = list(activity.questions.all())
        self.assertEqual(len(imported_questions), 3)
        self.assertFalse(any(hasattr(question, 'answer_key') for question in imported_questions))

    def test_export_page_links_real_source_in_new_tab_only_for_owner(self):
        teacher = Account.objects.create_user('sheet-owner', role='TEACHER')
        other_teacher = Account.objects.create_user('other-sheet-owner', role='TEACHER')
        client = Client()
        client.force_login(teacher)
        document = simple_document(1)
        document['spreadsheet_id'] = 'test_google_sheet_id'
        activity = Activity.objects.create(owner=teacher, name='真實來源')
        confirm_import(teacher, activity.pk, document, discover(document))
        activity.state = Activity.State.FINISHED
        activity.save(update_fields=['state'])

        response = client.get(reverse('export', args=[activity.pk]))
        self.assertContains(response, '查看原始 Google Sheet')
        self.assertContains(
            response,
            'href="https://docs.google.com/spreadsheets/d/test_google_sheet_id/edit#gid=7"')
        self.assertContains(response, 'target="_blank" rel="noopener noreferrer"')

        other_client = Client()
        other_client.force_login(other_teacher)
        self.assertEqual(other_client.get(reverse('export', args=[activity.pk])).status_code, 403)

        offline_document = simple_document(1)
        offline_document['spreadsheet_id'] = 'fixture_only_local'
        offline_activity = Activity.objects.create(owner=teacher, name='離線來源')
        confirm_import(teacher, offline_activity.pk, offline_document, discover(offline_document))
        offline_activity.state = Activity.State.FINISHED
        offline_activity.save(update_fields=['state'])
        offline_response = client.get(reverse('export', args=[offline_activity.pk]))
        self.assertNotContains(offline_response, '查看原始 Google Sheet')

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
        import_page = t.get(prepare)
        self.assertContains(import_page, 'class="toast-container"')
        self.assertContains(import_page, 'class="toast toast-success"')
        self.assertContains(import_page, '已匯入 2 題題目')
        questions = list(activity.questions.all())
        self.assertEqual(t.post(prepare, {'action':'keys',**{f'key_{q.pk}':'test-key' for q in questions}}).status_code,302)
        keys_page = t.get(prepare)
        self.assertContains(keys_page, 'class="toast-container"')
        self.assertContains(keys_page, 'class="toast toast-success"')
        self.assertContains(keys_page, '已儲存所有答案')
        invalid_keys = {f'key_{questions[0].pk}': 'valid-answer'}
        failed_save = t.post(prepare, {'action':'keys', **invalid_keys})
        self.assertEqual(failed_save.status_code, 400)
        self.assertNotContains(failed_save, '已儲存所有答案', status_code=400)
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
        notification = client.get(reverse('representatives'))
        self.assertContains(notification, 'class="toast-container"')
        self.assertContains(notification, 'class="toast toast-success"')
        self.assertContains(notification, '代表帳號已建立')
        response=client.post(reverse('representatives'),{'username':'bad','password1':'123','password2':'123'})
        self.assertEqual(response.status_code,200)
        self.assertFalse(Account.objects.filter(username='bad').exists())
