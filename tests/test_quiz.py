import copy
import json
import uuid
from unittest.mock import patch
from django.core.exceptions import PermissionDenied
from django.db import OperationalError, close_old_connections
from django.test import TestCase, Client
from django.urls import reverse
from accounts.models import Account
from activities.models import Activity, Question, QuestionGroup
from activities.services import create_activity, add_participant, remove_participant, save_keys, transition
from audit.models import OperationLog
from classroom.errors import QuizError
from guided_notes.parsing import discover
from guided_notes.services import confirm_import
from results.services import snapshot, rows_for
from submissions.models import Submission, GroupSubmission
from submissions.services import submit, submit_group
from .support import build_quiz, advance, simple_document


class QuizTests(TestCase):
    def setUp(self):
        self.teacher, self.other, self.a, self.b, self.activity, self.pa, self.pb, self.doc = build_quiz()
        self.q = self.activity.questions.first()

    def start(self):
        advance(self.teacher, self.activity, 'start')

    def test_group_import_creates_group_and_child_questions_atomically(self):
        group_doc = json.loads((__import__('pathlib').Path(__file__).parent / 'fixtures' / 'group.json').read_text(encoding='utf-8'))
        mapping = discover(group_doc)
        confirm_import(self.teacher, self.activity.pk, group_doc, mapping)
        self.assertEqual(QuestionGroup.objects.filter(activity=self.activity).count(), 4)
        self.assertEqual(self.activity.questions.count(), 6)
        self.assertEqual(list(self.activity.questions.values_list('number', 'sub_position')),
                         [('1', 1), ('1', 2), ('2', 1), ('2', 2), ('3', 1), ('4', 1)])

    def test_group_submission_is_atomic_and_shares_server_time(self):
        group_doc = json.loads((__import__('pathlib').Path(__file__).parent / 'fixtures' / 'group.json').read_text(encoding='utf-8'))
        confirm_import(self.teacher, self.activity.pk, group_doc, discover(group_doc))
        save_keys(self.teacher, self.activity.pk, {str(q.pk): ['CPU'] for q in self.activity.questions.all()})
        advance(self.teacher, self.activity, 'start')
        first = self.activity.questions.order_by('position').first()
        children = list(first.group.questions.order_by('sub_position'))
        with self.assertRaises(QuizError):
            submit_group(self.a, self.activity.pk, first.pk, {str(children[0].pk): 'CPU'}, uuid.uuid4(), clock=lambda: 100)
        parent, replayed = submit_group(self.a, self.activity.pk, first.pk,
            {str(children[0].pk): 'CPU', str(children[1].pk): 'wrong'}, uuid.uuid4(), clock=lambda: 100)
        self.assertFalse(replayed)
        self.assertEqual(parent.answers.count(), 2)
        self.assertEqual(set(parent.answers.values_list('accepted_at_us', flat=True)), {100})
        self.assertEqual(list(parent.answers.order_by('question__sub_position').values_list('is_correct', flat=True)), [True, False])
        self.assertEqual(GroupSubmission.objects.count(), 1)
        advance(self.teacher, self.activity, 'finish')
        state = snapshot(self.teacher, self.activity)
        self.assertEqual(len(state['results']), 4)
        self.assertEqual(len(state['results'][0]['children']), 2)
        self.assertEqual([child['sub_position'] for child in state['results'][0]['children']], [1, 2])
        self.assertEqual(state['results'][0]['rows'][0]['rank'], 1)
        self.assertEqual(state['results'][0]['rows'][0]['correct_count'], 1)
        self.assertEqual(state['results'][0]['rows'][0]['total_count'], 2)

    def test_teacher_sees_unannounced_group_correctness_but_students_do_not(self):
        group_doc = json.loads((__import__('pathlib').Path(__file__).parent / 'fixtures' / 'group.json').read_text(encoding='utf-8'))
        confirm_import(self.teacher, self.activity.pk, group_doc, discover(group_doc))
        questions = list(self.activity.questions.all())
        save_keys(self.teacher, self.activity.pk, {str(question.pk): ['CPU'] for question in questions})
        advance(self.teacher, self.activity, 'start')
        first = self.activity.questions.order_by('position').first()
        children = list(first.group.questions.order_by('sub_position'))
        submit_group(self.b, self.activity.pk, first.pk,
                     {str(children[0].pk): 'CPU', str(children[1].pk): 'wrong answer'},
                     uuid.uuid4())

        teacher_client = Client()
        teacher_client.force_login(self.teacher)
        teacher_response = teacher_client.get(reverse('state', args=[self.activity.pk]))
        teacher_payload = teacher_response.json()
        first_item = teacher_payload['questions'][0]
        self.assertIn('rows', first_item)
        submitted = next(row for row in first_item['rows'] if row['group'] == 'B 組')
        self.assertTrue(submitted['submitted'])
        self.assertEqual(
            [submitted['answers'][str(child.pk)]['correct'] for child in children],
            [True, False])
        self.assertEqual(
            [submitted['answers'][str(child.pk)]['answer'] for child in children],
            ['CPU', 'wrong answer'])
        unanswered = next(row for row in first_item['rows'] if row['group'] == 'A 組')
        self.assertFalse(unanswered['submitted'])
        self.assertEqual(unanswered['answers'], {})

        student_client = Client()
        student_client.force_login(self.a)
        student_response = student_client.get(reverse('state', args=[self.activity.pk]))
        student_payload = student_response.json()
        self.assertNotIn('rows', student_payload['questions'][0])
        self.assertEqual(student_payload['questions'][0]['answers'], {})
        self.assertNotIn('wrong answer', student_response.content.decode())
        self.assertNotIn('"correct"', student_response.content.decode())
        self.assertNotIn('CPU', student_response.content.decode())

    def test_mixed_results_keep_group_answer_order_and_question_kinds(self):
        group_doc = json.loads((__import__('pathlib').Path(__file__).parent / 'fixtures' / 'group.json').read_text(encoding='utf-8'))
        confirm_import(self.teacher, self.activity.pk, group_doc, discover(group_doc))
        questions = list(self.activity.questions.all())
        keys = {str(question.pk): [f'標準答案{question.pk}'] for question in questions}
        save_keys(self.teacher, self.activity.pk, keys)
        advance(self.teacher, self.activity, 'start')
        for group in self.activity.question_groups.all():
            children = list(group.questions.order_by('sub_position'))
            first = children[0]
            if len(children) > 1:
                submit_group(self.a, self.activity.pk, first.pk,
                    {str(child.pk): f'提交答案{child.pk}' for child in children}, uuid.uuid4())
            else:
                submit(self.a, self.activity.pk, first.pk, f'提交答案{first.pk}', uuid.uuid4())
        advance(self.teacher, self.activity, 'finish')

        payload = snapshot(self.a, Activity.objects.get(pk=self.activity.pk))
        group_results = [result for result in payload['results'] if result.get('kind') == 'group']
        single_results = [result for result in payload['results'] if result.get('kind') == 'single']
        self.assertTrue(group_results)
        self.assertTrue(single_results)
        group_result = group_results[0]
        self.assertEqual(group_result['kind_label'], '題組')
        self.assertEqual([child['sub_position'] for child in group_result['children']], [1, 2])
        self.assertEqual([child['answers'] for child in group_result['children']],
                         [[f'標準答案{child["id"]}'] for child in group_result['children']])
        self.assertEqual(single_results[0]['kind_label'], '單題')
        self.assertEqual(single_results[0]['standard_answers'], [f'標準答案{single_results[0]["id"]}'])

    def send(self, user=None, answer='CPU', tick=100, identifier=None, question=None):
        return submit(user or self.a, self.activity.pk, (question or self.q).pk, answer,
                      identifier or uuid.uuid4(), clock=lambda: tick)

    def test_representative_and_activity_name_constraints(self):
        with self.assertRaises(QuizError):
            add_participant(self.teacher, self.activity.pk, self.a.pk, 'new')
        with self.assertRaises(QuizError):
            add_participant(self.teacher, self.activity.pk, self.b.pk, 'A 組')
        other_activity = create_activity(self.teacher, self.activity.name)
        self.assertNotEqual(other_activity.pk, self.activity.pk)

    def test_owner_and_participation_isolation(self):
        with self.assertRaises(PermissionDenied):
            snapshot(self.other, self.activity)
        outsider = Account.objects.create_user('outsider', password='test-only-secret')
        with self.assertRaises(PermissionDenied):
            snapshot(outsider, self.activity)
        with self.assertRaises(PermissionDenied):
            add_participant(self.a, self.activity.pk, self.a.pk, 'fake')

    def test_required_keys_and_preparation_freeze(self):
        self.q.answer_key.delete()
        with self.assertRaisesMessage(QuizError, '尚缺'):
            advance(self.teacher, self.activity, 'start')
        with self.assertRaises(QuizError):
            save_keys(self.teacher, self.activity.pk, {str(q.pk): [' '] for q in self.activity.questions.all()})
        save_keys(self.teacher, self.activity.pk, {str(q.pk): ['CPU', '處理器'] for q in self.activity.questions.all()})
        self.start()
        with self.assertRaises(QuizError):
            save_keys(self.teacher, self.activity.pk, {})
        with self.assertRaises(QuizError):
            remove_participant(self.teacher, self.activity.pk, self.pa.pk)
        with self.assertRaises(QuizError):
            confirm_import(self.teacher, self.activity.pk, self.doc, discover(self.doc))

    def test_once_only_empty_and_raw_answer(self):
        self.start()
        with self.assertRaises(QuizError):
            self.send(answer='　 ')
        item, replay = self.send(answer=' ｃｐｕ ')
        self.assertTrue(item.is_correct)
        self.assertEqual(item.answer, ' ｃｐｕ ')
        with self.assertRaisesMessage(QuizError, '已提交'):
            self.send(answer='changed', tick=101)
        self.assertEqual(Submission.objects.count(), 1)

    def test_idempotent_retry_before_and_after_close(self):
        self.start()
        identifier = uuid.uuid4()
        original, _ = self.send(identifier=identifier)
        repeated, replay = self.send(identifier=identifier, tick=999)
        self.assertTrue(replay)
        self.assertEqual(original.pk, repeated.pk)
        advance(self.teacher, self.activity, 'finish')
        self.assertTrue(self.send(identifier=identifier)[1])
        with self.assertRaises(QuizError):
            self.send(identifier=identifier, answer='changed')
        with self.assertRaises(QuizError):
            self.send(user=self.b, identifier=identifier)

    def test_finish_then_submit_is_rejected(self):
        self.start()
        self.send()
        advance(self.teacher, self.activity, 'finish')
        with self.assertRaises(QuizError):
            self.send(user=self.b)
        self.assertEqual(Submission.objects.count(), 1)

    def test_all_results_are_revealed_together(self):
        self.start()
        teacher_state = snapshot(self.teacher, Activity.objects.get(pk=self.activity.pk))
        self.assertEqual(teacher_state['results'], [])
        self.send()
        first_result_id = self.q.pk
        next_question = self.activity.questions.order_by('position')[1]
        teacher_state = snapshot(self.teacher, Activity.objects.get(pk=self.activity.pk))
        student_state = snapshot(self.a, Activity.objects.get(pk=self.activity.pk))
        self.assertEqual(len(teacher_state['questions']), 3)
        self.assertEqual(teacher_state['results'], [])

        submit(self.a, self.activity.pk, next_question.pk, 'CPU', uuid.uuid4())
        advance(self.teacher, self.activity, 'finish')
        all_results = snapshot(self.a, Activity.objects.get(pk=self.activity.pk))['results']
        self.assertEqual([result['number'] for result in all_results], ['1', '2', '3'])

    def test_double_open_stale_version_and_reopen(self):
        self.start()
        with self.assertRaises(QuizError):
            advance(self.teacher, self.activity, 'open', self.activity.questions.all()[1])
        with self.assertRaises(QuizError):
            transition(self.teacher, self.activity.pk, 'close', -1, self.q.pk)
        advance(self.teacher, self.activity, 'finish')
        with self.assertRaises(QuizError):
            advance(self.teacher, self.activity, 'close', self.q)

    def test_speed_correctness_and_competition_ranks(self):
        self.start()
        self.send(answer='wrong', tick=100)
        self.send(user=self.b, tick=100)
        c = Account.objects.create_user('c')
        # Build the extra roster only in this test, not through a mutable live UI.
        from activities.models import ActivityParticipation
        pc = ActivityParticipation.objects.create(activity=self.activity, account=c, group_name='C 組', position=3)
        self.send(user=c, tick=101)
        rows = rows_for(self.q, self.activity.participants.all())
        self.assertEqual([r['rank'] for r in rows], [1, 1, 3])
        self.assertEqual([r['correct'] for r in rows], [False, True, True])
        Submission.objects.filter(participation=self.pb).update(accepted_at_us=101)
        self.assertEqual([r['rank'] for r in rows_for(self.q, self.activity.participants.all())], [1, 2, 2])
        d = Account.objects.create_user('d')
        ActivityParticipation.objects.create(activity=self.activity, account=d, group_name='D 組', position=4)
        self.send(user=d, tick=102)
        self.assertEqual([r['rank'] for r in rows_for(self.q, self.activity.participants.all())], [1, 2, 2, 4])

    def test_scoring_rank_excludes_wrong_answers_but_keeps_speed_rank(self):
        self.start()
        self.send(answer='wrong', tick=100)
        self.send(user=self.b, tick=101)
        c = Account.objects.create_user('c-score')
        from activities.models import ActivityParticipation
        ActivityParticipation.objects.create(activity=self.activity, account=c, group_name='C 組', position=3)
        self.send(user=c, tick=102)
        rows = rows_for(self.q, self.activity.participants.all())
        self.assertEqual([(row['rank'], row['scoring_rank'], row['score']) for row in rows],
                         [(1, None, 0), (2, 1, 3), (3, 2, 2)])
        advance(self.teacher, self.activity, 'finish')
        state = snapshot(self.teacher, self.activity)
        self.assertEqual([(row['rank'], row['scoring_rank'], row['score']) for row in state['results'][0]['rows']],
                         [(1, None, 0), (2, 1, 3), (3, 2, 2)])
        self.assertEqual([row['group'] for row in state['results'][0]['score_rows']], ['B 組', 'C 組', 'A 組'])
        self.assertEqual([(row['rank'], row['group'], row['total_score']) for row in state['total_leaderboard']],
                         [(1, 'B 組', 3), (2, 'C 組', 2), (3, 'A 組', 0)])

    def test_clock_rollback_does_not_spend_attempt(self):
        self.start()
        self.send(tick=100)
        with self.assertRaises(QuizError):
            self.send(user=self.b, tick=99)
        self.assertFalse(Submission.objects.filter(participation=self.pb).exists())
        self.send(user=self.b, tick=101)

    def test_failed_save_rolls_back(self):
        self.start()
        with patch('submissions.services.Submission.objects.create', side_effect=OperationalError('busy')):
            with self.assertRaises(QuizError):
                self.send()
        self.assertEqual(Submission.objects.count(), 0)
        self.send()

    def test_early_finish_and_missing_answers(self):
        self.start()
        self.send()
        advance(self.teacher, self.activity, 'finish')
        self.activity.refresh_from_db()
        state = snapshot(self.teacher, self.activity)
        self.assertEqual(state['state'], 'FINISHED')
        self.assertEqual([q['state'] for q in state['results']], ['REVEALED', 'REVEALED', 'REVEALED'])
        missing = state['results'][0]['rows'][1]
        self.assertIsNone(missing['rank'])
        self.assertIsNone(missing['correct'])
        self.assertIsNone(missing['time'])

    def test_import_rollback_and_independent_activity_copy(self):
        before = list(self.activity.questions.values_list('id', flat=True))
        broken = discover(self.doc)
        broken[0]['cell'] = 'A1'
        with self.assertRaises(QuizError):
            confirm_import(self.teacher, self.activity.pk, self.doc, broken)
        self.assertEqual(before, list(self.activity.questions.values_list('id', flat=True)))
        second = create_activity(self.teacher, 'copy')
        confirm_import(self.teacher, second.pk, self.doc, discover(self.doc))
        self.assertTrue(set(before).isdisjoint(second.questions.values_list('id', flat=True)))

    def test_logs_controlled_no_answers_or_passwords(self):
        self.start()
        self.send(answer='private-student-answer')
        summaries = json.dumps(list(OperationLog.objects.values('event', 'summary')))
        self.assertNotIn('private-student-answer', summaries)
        self.assertNotIn('test-only-secret', summaries)
        self.assertIn('activity.start', summaries)

    def test_http_privacy_forgery_and_permissions(self):
        self.start()
        self.send(answer='hidden-B-marker', user=self.b)
        student = Client(); student.force_login(self.a)
        response = student.get(reverse('state', args=[self.activity.pk]))
        payload = response.json()
        self.assertNotIn('hidden-B-marker', response.content.decode())
        self.assertNotIn('rows', payload['questions'][0])
        self.assertNotIn('correct', payload['questions'][0])
        self.assertEqual(payload['results'], [])
        fake = student.post(reverse('submit', args=[self.activity.pk, self.q.pk]),
            data=json.dumps({'answer':'CPU','request_id':str(uuid.uuid4()),'group_id':self.pb.pk}), content_type='application/json')
        self.assertEqual(fake.status_code, 403)
        self.assertEqual(student.post(reverse('control', args=[self.activity.pk, 'finish']), {'version':2}).status_code, 403)
        self.assertEqual(student.get(reverse('prepare', args=[self.activity.pk])).status_code, 403)
        self.assertEqual(student.get(reverse('export', args=[self.activity.pk])).status_code, 403)
        outsider = Client(); outsider.force_login(self.other)
        self.assertEqual(outsider.get(reverse('state', args=[self.activity.pk])).status_code, 403)
        self.assertEqual(Client().get(reverse('state', args=[self.activity.pk])).status_code, 302)

    def test_http_csrf_and_submit_does_not_reveal_grading(self):
        self.start()
        strict = Client(enforce_csrf_checks=True); strict.force_login(self.a)
        path = reverse('submit', args=[self.activity.pk, self.q.pk])
        self.assertEqual(strict.post(path, data='{}', content_type='application/json').status_code, 403)
        client = Client(); client.force_login(self.a)
        response = client.post(path, data=json.dumps({'answer':'CPU','request_id':str(uuid.uuid4()),'time':0}), content_type='application/json')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(set(response.json()), {'saved', 'submission', 'replayed'})

    def test_room_templates_render_and_answers_are_escaped(self):
        teacher_client = Client(); teacher_client.force_login(self.teacher)
        for name in ['dashboard', 'representatives']:
            self.assertEqual(teacher_client.get(reverse(name)).status_code, 200)
        for name in ['prepare', 'room', 'export']:
            self.assertEqual(teacher_client.get(reverse(name, args=[self.activity.pk])).status_code, 200)
        teacher_room = teacher_client.get(reverse('room', args=[self.activity.pk]))
        teacher_html = teacher_room.content.decode()
        self.assertLess(teacher_html.index('class="card control-panel"'),
                        teacher_html.index('id="question-nav"'))
        self.assertLess(teacher_html.index('id="question-nav"'),
                        teacher_html.index('id="latest-result"'))
        student = Client(); student.force_login(self.a)
        student_room = student.get(reverse('room', args=[self.activity.pk]))
        self.assertNotContains(student_room, 'control-panel')
        self.assertContains(student_room, 'id="latest-result"')
        self.assertContains(student_room, 'id="latest-result" class="card latest-result" aria-live="polite" hidden')
        self.assertContains(student_room, 'id="scoreboard"')
        self.start()
        self.send(answer='<script>alert(1)</script>')
        advance(self.teacher, self.activity, 'finish')
        student = Client(); student.force_login(self.b)
        response = student.get(reverse('room', args=[self.activity.pk]))
        self.assertNotIn('<script>alert(1)</script>', response.content.decode())

    def test_saved_state_survives_new_client_and_connection(self):
        self.start(); item, _ = self.send()
        close_old_connections()
        client = Client(); client.force_login(self.a)
        state = client.get(reverse('state', args=[self.activity.pk])).json()
        item_state = next(q for q in state['questions'] if q['id'] == self.q.pk)
        self.assertTrue(item_state['submitted'])
        self.assertEqual(item_state['answers']['answer'], item.answer)
