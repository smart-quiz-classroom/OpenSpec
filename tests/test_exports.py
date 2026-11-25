import copy
import uuid
from unittest.mock import patch
from django.test import TestCase, Client
from django.urls import reverse
from classroom.errors import QuizError
from guided_notes.google import SheetsError
from guided_notes.models import ExportAttempt
from guided_notes.services import preview_export, execute_export
from submissions.services import submit
from .support import build_quiz, advance, MemorySheets


class ExportTests(TestCase):
    def setUp(self):
        self.teacher, _, self.a, self.b, self.activity, _, _, self.doc = build_quiz(2)
        self.adapter = MemorySheets(self.doc)
        self.q = self.activity.questions.first()
        advance(self.teacher, self.activity, 'start')
        advance(self.teacher, self.activity, 'open', self.q)

    def answer(self, user, text, tick, question=None):
        return submit(user, self.activity.pk, (question or self.q).pk, text, uuid.uuid4(), clock=lambda:tick)

    def finish(self):
        advance(self.teacher, self.activity, 'finish')

    def test_fastest_wrong_raw_answer_and_no_answer_preservation(self):
        self.answer(self.a, '=wrong raw', 100)
        self.answer(self.b, 'CPU', 101)
        self.finish()
        before = copy.deepcopy(self.adapter.document)
        attempt = preview_export(self.teacher, self.activity.pk, self.adapter)
        self.assertEqual(len(attempt.items), 1)
        self.assertEqual(attempt.items[0]['after'], '=wrong raw')
        result = execute_export(self.teacher, attempt.pk, self.adapter)
        self.assertEqual(result.status, 'SUCCEEDED')
        self.assertEqual(self.adapter.document['values'][1][2], '=wrong raw')
        before['values'][1][2] = '=wrong raw'
        self.assertEqual(before, self.adapter.document)
        execute_export(self.teacher, attempt.pk, self.adapter)
        self.assertEqual(self.adapter.writes, 1)

    def test_tied_fastest_include_all_groups_once(self):
        self.answer(self.a, 'first', 100); self.answer(self.b, 'second', 100)
        self.finish()
        attempt = preview_export(self.teacher, self.activity.pk, self.adapter)
        self.assertEqual(attempt.items[0]['after'], 'A 組：first\nB 組：second')
        execute_export(self.teacher, attempt.pk, self.adapter)
        self.assertEqual(self.adapter.document['values'][1][2], 'A 組：first\nB 組：second')

    def test_structure_change_and_target_edit_prevent_write(self):
        self.answer(self.a, 'CPU', 100); self.finish()
        attempt = preview_export(self.teacher, self.activity.pk, self.adapter)
        self.adapter.document['values'][1][2] = 'teacher edited'
        self.assertEqual(execute_export(self.teacher, attempt.pk, self.adapter).status, 'STALE')
        self.assertEqual(self.adapter.writes, 0)
        self.adapter = MemorySheets(self.doc)
        attempt = preview_export(self.teacher, self.activity.pk, self.adapter)
        self.adapter.document['values'].insert(0, [])
        self.assertEqual(execute_export(self.teacher, attempt.pk, self.adapter).status, 'STALE')
        self.assertEqual(self.adapter.writes, 0)

    def test_timeout_after_remote_write_recovers_without_repeat(self):
        self.answer(self.a, 'CPU', 100); self.finish()
        attempt = preview_export(self.teacher, self.activity.pk, self.adapter)
        real_write = self.adapter.write
        def uncertain(*args):
            real_write(*args)
            raise SheetsError('timeout', uncertain=True)
        with patch.object(self.adapter, 'write', side_effect=uncertain):
            self.assertEqual(execute_export(self.teacher, attempt.pk, self.adapter).status, 'UNKNOWN')
        self.assertEqual(execute_export(self.teacher, attempt.pk, self.adapter).status, 'SUCCEEDED')
        self.assertEqual(self.adapter.writes, 1)

    def test_timeout_before_write_can_retry_and_permission_failure_is_failed(self):
        self.answer(self.a, 'CPU', 100); self.finish()
        attempt = preview_export(self.teacher, self.activity.pk, self.adapter)
        with patch.object(self.adapter, 'write', side_effect=SheetsError('timeout', uncertain=True)):
            self.assertEqual(execute_export(self.teacher, attempt.pk, self.adapter).status, 'UNKNOWN')
        self.assertEqual(execute_export(self.teacher, attempt.pk, self.adapter).status, 'SUCCEEDED')
        second = preview_export(self.teacher, self.activity.pk, self.adapter)
        with patch.object(self.adapter, 'write', side_effect=SheetsError('forbidden')):
            self.assertEqual(execute_export(self.teacher, second.pk, self.adapter).status, 'FAILED')

    def test_mixed_remote_content_requires_review(self):
        self.answer(self.a, 'one', 100)
        advance(self.teacher, self.activity, 'close', self.q)
        second = self.activity.questions.all()[1]
        advance(self.teacher, self.activity, 'open', second)
        self.answer(self.a, 'two', 200, second)
        self.finish()
        attempt = preview_export(self.teacher, self.activity.pk, self.adapter)
        attempt.status = 'WRITING'; attempt.save()
        self.adapter.document['values'][1][2] = 'one'
        self.assertEqual(execute_export(self.teacher, attempt.pk, self.adapter).status, 'STALE')
        self.assertEqual(self.adapter.writes, 0)

    def test_interrupted_writing_and_new_plan_cannot_bypass(self):
        self.answer(self.a, 'CPU', 100); self.finish()
        original = preview_export(self.teacher, self.activity.pk, self.adapter)
        original.status = 'WRITING'; original.save()
        new = preview_export(self.teacher, self.activity.pk, self.adapter)
        with self.assertRaisesMessage(QuizError, '另一筆'):
            execute_export(self.teacher, new.pk, self.adapter)
        self.assertEqual(execute_export(self.teacher, original.pk, self.adapter).status, 'SUCCEEDED')

    def test_no_answers_is_noop(self):
        self.finish()
        attempt = preview_export(self.teacher, self.activity.pk, self.adapter)
        self.assertEqual(attempt.items, [])
        self.assertEqual(execute_export(self.teacher, attempt.pk, self.adapter).status, 'SUCCEEDED')
        self.assertEqual(self.adapter.writes, 0)

    def test_wrong_owner_and_unfinished_rejected(self):
        with self.assertRaises(QuizError):
            preview_export(self.teacher, self.activity.pk, self.adapter)
        self.finish()
        client = Client(); client.force_login(self.a)
        self.assertEqual(client.post(reverse('export', args=[self.activity.pk]), {'action':'preview'}).status_code, 403)
        client.force_login(self.teacher)
        with patch('guided_notes.services.GoogleSheets') as google:
            self.assertEqual(client.post(reverse('export', args=[self.activity.pk]), {'action':'preview'}).status_code, 409)
            google.assert_not_called()

    def test_export_view_html_escapes_answer(self):
        self.answer(self.a, '<img src=x onerror=alert(1)>', 100); self.finish()
        attempt = preview_export(self.teacher, self.activity.pk, self.adapter)
        client = Client(); client.force_login(self.teacher)
        response = client.get(reverse('export', args=[self.activity.pk]))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, '&lt;img')
        self.assertNotContains(response, '<img src=x')

    def test_export_view_shows_first_group_subquestion(self):
        ExportAttempt.objects.create(activity=self.activity, actor=self.teacher,
            fingerprint='test', items=[{'kind': '題組', 'number': '1',
                'sub_position': 1, 'range': 'Sheet!A1', 'groups': [],
                'before': '', 'after': ''}])
        client = Client(); client.force_login(self.teacher)
        response = client.get(reverse('export', args=[self.activity.pk]))
        self.assertContains(response, '1 / 第 1 小題')
