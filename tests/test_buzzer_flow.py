import uuid

from django.test import TestCase, Client
from django.urls import reverse
from classroom.errors import QuizError

from activities.models import Activity, Question
from activities.services import transition, save_keys
from results.services import snapshot
from submissions.services import submit, submit_group
from .support import build_quiz, advance


class BuzzerFlowTests(TestCase):
    def setUp(self):
        self.teacher, _, self.a, self.b, self.activity, _, _, _ = build_quiz()
        save_keys(self.teacher, self.activity.pk,
                  {str(q.pk): ['CPU'] for q in self.activity.questions.all()})

    def test_start_opens_all_questions_and_records_activity_start(self):
        advance(self.teacher, self.activity, 'start')
        activity = Activity.objects.get(pk=self.activity.pk)
        self.assertIsNotNone(activity.started_at)
        self.assertTrue(all(q.state == Question.State.OPEN for q in activity.questions.all()))
        self.assertTrue(all(g.state == Question.State.OPEN for g in activity.question_groups.all()))
        state = snapshot(self.a, activity)
        self.assertEqual(len(state['questions']), activity.question_groups.count())
        self.assertNotIn('elapsed_seconds', state)

    def test_any_question_can_be_submitted_and_is_locked_for_group(self):
        advance(self.teacher, self.activity, 'start')
        questions = list(self.activity.questions.order_by('position'))
        submit(self.a, self.activity.pk, questions[-1].pk, 'CPU', uuid.uuid4(), clock=lambda: 100)
        state = snapshot(self.a, Activity.objects.get(pk=self.activity.pk))
        item = next(q for q in state['questions'] if q['id'] == questions[-1].pk)
        self.assertTrue(item['submitted'])
        self.assertEqual(item['navigation_status'], 'submitted')
        self.assertFalse(next(q for q in state['questions'] if q['id'] == questions[0].pk)['submitted'])

    def test_finish_reveals_all_and_records_activity_end(self):
        advance(self.teacher, self.activity, 'start')
        question = self.activity.questions.first()
        submit(self.a, self.activity.pk, question.pk, 'CPU', uuid.uuid4(), clock=lambda: 100)
        advance(self.teacher, self.activity, 'finish')
        activity = Activity.objects.get(pk=self.activity.pk)
        state = snapshot(self.a, activity)
        self.assertEqual(state['state'], Activity.State.FINISHED)
        self.assertIsNotNone(activity.finished_at)
        self.assertNotIn('elapsed_seconds', state)
        self.assertTrue(all(q['state'] in ('REVEALED', 'NOT_RUN') for q in state['questions']))

    def test_navigation_colors_follow_each_group_result(self):
        advance(self.teacher, self.activity, 'start')
        questions = list(self.activity.questions.order_by('position'))
        submit(self.a, self.activity.pk, questions[0].pk, 'CPU', uuid.uuid4(), clock=lambda: 100)
        submit(self.a, self.activity.pk, questions[1].pk, 'wrong', uuid.uuid4(), clock=lambda: 101)
        advance(self.teacher, self.activity, 'finish')
        state = snapshot(self.a, Activity.objects.get(pk=self.activity.pk))
        self.assertEqual([q['navigation_status'] for q in state['questions']], ['correct', 'incorrect', 'unanswered'])

    def test_group_submission_keeps_atomicity_when_all_groups_are_open(self):
        from guided_notes.parsing import discover
        from guided_notes.services import confirm_import
        import json
        from pathlib import Path
        document = json.loads((Path(__file__).parent / 'fixtures' / 'group.json').read_text(encoding='utf-8'))
        confirm_import(self.teacher, self.activity.pk, document, discover(document))
        save_keys(self.teacher, self.activity.pk, {str(q.pk): ['CPU'] for q in self.activity.questions.all()})
        advance(self.teacher, self.activity, 'start')
        first = self.activity.questions.order_by('position').first()
        children = list(first.group.questions.order_by('sub_position'))
        with self.assertRaises(QuizError):
            submit_group(self.a, self.activity.pk, first.pk, {str(children[0].pk): 'CPU'}, uuid.uuid4())
        parent, replayed = submit_group(self.a, self.activity.pk, first.pk,
            {str(child.pk): 'CPU' for child in children}, uuid.uuid4(), clock=lambda: 100)
        self.assertFalse(replayed)
        self.assertEqual(parent.answers.count(), len(children))

    def test_room_state_and_template_expose_navigation_without_student_leak(self):
        advance(self.teacher, self.activity, 'start')
        submit(self.b, self.activity.pk, self.activity.questions.last().pk, 'secret-answer', uuid.uuid4(), clock=lambda: 100)
        student = Client(); student.force_login(self.a)
        state = student.get(reverse('state', args=[self.activity.pk])).json()
        self.assertIn('questions', state)
        self.assertNotIn('secret-answer', student.get(reverse('state', args=[self.activity.pk])).content.decode())
        page = student.get(reverse('room', args=[self.activity.pk]))
        self.assertContains(page, 'id="question-nav"')
        self.assertNotContains(page, 'id="timer"')
        self.assertContains(page, '題目跳轉')
        self.assertContains(page, 'u6e2c\\u8a66\\u7c21\\u7b54\\u984c 1')

