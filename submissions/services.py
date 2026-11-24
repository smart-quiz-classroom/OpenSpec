import time
import uuid
from django.db import transaction, IntegrityError, OperationalError
from django.db.models import Max
from activities.models import Activity, Question
from activities.services import participant
from classroom.errors import QuizError
from classroom.locking import WRITE_LOCK
from grading.services import normalize, check
from .models import Submission, GroupSubmission


def utc_microseconds():
    return time.time_ns() // 1000


def submit(user, activity_id, question_id, answer, request_id, clock=None):
    if not isinstance(answer, str) or not normalize(answer):
        raise QuizError('請填寫非空白答案。')
    if len(answer) > 10000:
        raise QuizError('答案過長，最多 10000 字。')
    try:
        request_id = uuid.UUID(str(request_id))
    except (ValueError, TypeError, AttributeError):
        raise QuizError('提交識別無效，請重新整理。')
    try:
        with WRITE_LOCK, transaction.atomic():
            activity = Activity.objects.get(pk=activity_id)
            member = participant(user, activity)
            previous = Submission.objects.filter(request_id=request_id).first()
            if previous:
                if previous.participation_id == member.pk and previous.question_id == question_id and previous.answer == answer:
                    return previous, True
                raise QuizError('提交識別已被使用，不能變更內容。', 409)
            question = activity.questions.filter(pk=question_id).first()
            if not question or activity.state != Activity.State.RUNNING or question.state != Question.State.OPEN:
                raise QuizError('此題尚未開放或已結束。', 409)
            if Submission.objects.filter(question=question, participation=member).exists():
                raise QuizError('本組已提交，不能再次作答或修改。', 409)
            tick = (clock or utc_microseconds)()
            last_tick = question.submissions.aggregate(t=Max('accepted_at_us'))['t']
            if last_tick is not None and tick < last_tick:
                raise QuizError('伺服器時間暫時不同步，請重試；本次未計入。', 503)
            key = question.answer_key
            item = Submission.objects.create(question=question, participation=member, request_id=request_id,
                answer=answer, accepted_at_us=tick, is_correct=check(answer, key.answers), answer_key_version=key.version)
            return item, False
    except IntegrityError:
        raise QuizError('本組已提交或提交識別重複，請重新載入確認。', 409)
    except OperationalError:
        raise QuizError('儲存暫時無法完成，請重試；尚未確認的提交不計入。', 503)


def submit_group(user, activity_id, question_id, answers, request_id, clock=None):
    if not isinstance(answers, dict):
        raise QuizError('題組答案必須是子題識別到答案的 mapping。')
    try:
        request_id = uuid.UUID(str(request_id))
    except (ValueError, TypeError, AttributeError):
        raise QuizError('提交識別無效，請重新整理。')
    with WRITE_LOCK, transaction.atomic():
        activity = Activity.objects.get(pk=activity_id)
        member = participant(user, activity)
        question = activity.questions.select_related('group').filter(pk=question_id).first()
        group = question.group if question else None
        if not group:
            raise QuizError('此題尚未建立題組資料。', 409)
        questions = list(group.questions.select_related('answer_key').order_by('sub_position'))
        expected = {str(q.pk): q for q in questions}
        if set(answers) != set(expected):
            raise QuizError('請一次提交題組內全部子題答案。')
        cleaned = {}
        for key, answer in answers.items():
            if not isinstance(answer, str) or not normalize(answer):
                raise QuizError('請填寫題組內全部非空白答案。')
            if len(answer) > 10000:
                raise QuizError('答案過長，最多 10000 字。')
            cleaned[key] = answer
        previous = GroupSubmission.objects.filter(request_id=request_id).first()
        if previous:
            old = {str(item.question_id): item.answer for item in previous.answers.all()}
            if previous.participation_id == member.pk and previous.question_group_id == group.pk and old == cleaned:
                return previous, True
            raise QuizError('提交識別已被使用，不能變更內容。', 409)
        if not group or group.state != Question.State.OPEN or activity.state != Activity.State.RUNNING:
            raise QuizError('此題組尚未開放或已結束。', 409)
        if GroupSubmission.objects.filter(question_group=group, participation=member).exists():
            raise QuizError('本組已提交，不能再次作答或修改。', 409)
        tick = (clock or utc_microseconds)()
        last_tick = group.group_submissions.aggregate(t=Max('accepted_at_us'))['t']
        if last_tick is not None and tick < last_tick:
            raise QuizError('伺服器時間暫時不同步，請重試；本次未計入。', 503)
        parent = GroupSubmission.objects.create(question_group=group, participation=member,
                                                request_id=request_id, accepted_at_us=tick)
        Submission.objects.bulk_create([
            Submission(question=q, participation=member, group_submission=parent,
                       request_id=uuid.uuid4(), answer=cleaned[str(q.pk)], accepted_at_us=tick,
                       is_correct=check(cleaned[str(q.pk)], q.answer_key.answers),
                       answer_key_version=q.answer_key.version)
            for q in questions
        ])
        return parent, False
