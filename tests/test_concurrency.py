import threading
import uuid
from concurrent.futures import ThreadPoolExecutor
from django.db import connections, close_old_connections
from django.test import TransactionTestCase
from classroom.errors import QuizError
from submissions.models import Submission
from submissions.services import submit
from .support import build_quiz, advance


class ConcurrencyTests(TransactionTestCase):
    def setUp(self):
        self.teacher, _, self.a, self.b, self.activity, _, _, _ = build_quiz(1)
        self.q = self.activity.questions.first()
        advance(self.teacher, self.activity, 'start')
        advance(self.teacher, self.activity, 'open', self.q)

    def test_two_connections_same_group_accept_at_most_once(self):
        gate = threading.Barrier(2)
        def send(answer):
            close_old_connections()
            try:
                gate.wait(timeout=5)
                item, _ = submit(self.a, self.activity.pk, self.q.pk, answer, uuid.uuid4())
                return 'saved', item.pk
            except QuizError:
                return 'rejected', None
            finally:
                connections.close_all()
        with ThreadPoolExecutor(max_workers=2) as pool:
            outcomes = list(pool.map(send, ['CPU', 'other']))
        self.assertEqual([o[0] for o in outcomes].count('saved'), 1)
        self.assertEqual(Submission.objects.count(), 1)

    def test_submission_in_progress_finishes_before_close(self):
        accepted = threading.Event(); release = threading.Event(); closing = threading.Event()
        def clock():
            accepted.set()
            if not release.wait(5):
                raise RuntimeError('test synchronization timeout')
            return 100
        def send():
            close_old_connections()
            try:
                return submit(self.a, self.activity.pk, self.q.pk, 'CPU', uuid.uuid4(), clock=clock)
            finally:
                connections.close_all()
        def close():
            close_old_connections()
            try:
                closing.set()
                return advance(self.teacher, self.activity, 'close', self.q)
            finally:
                connections.close_all()
        with ThreadPoolExecutor(max_workers=2) as pool:
            future = pool.submit(send)
            self.assertTrue(accepted.wait(5))
            closer = pool.submit(close)
            self.assertTrue(closing.wait(5))
            release.set()
            future.result(timeout=10); closer.result(timeout=10)
        self.q.refresh_from_db()
        self.assertEqual(self.q.state, 'REVEALED')
        self.assertEqual(self.q.submissions.count(), 1)

    def test_close_completed_before_new_request(self):
        advance(self.teacher, self.activity, 'close', self.q)
        with self.assertRaises(QuizError):
            submit(self.b, self.activity.pk, self.q.pk, 'CPU', uuid.uuid4())
        self.assertFalse(Submission.objects.exists())
