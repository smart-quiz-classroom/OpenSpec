import uuid
from django.core.exceptions import PermissionDenied
from django.db import transaction, IntegrityError
from django.db.models import Max
from django.utils import timezone
from accounts.models import Account
from audit.services import log
from classroom.errors import QuizError
from classroom.locking import WRITE_LOCK
from grading.models import AnswerKey
from grading.services import acceptable_answers
from .models import Activity, ActivityParticipation, Question, QuestionGroup


def owner(user, activity):
    if user.role != Account.Role.TEACHER or activity.owner_id != user.pk:
        raise PermissionDenied('僅活動所屬教師可操作。')


def participant(user, activity):
    if user.role != Account.Role.GROUP:
        raise PermissionDenied('需要組別代表帳號。')
    try:
        return activity.participants.get(account=user)
    except ActivityParticipation.DoesNotExist:
        raise PermissionDenied('你未參加此活動。')


def preparing(activity):
    if activity.state != Activity.State.PREPARING:
        raise QuizError('活動已開始，題目、答案與名單已固定。', 409)


def create_activity(user, name):
    if user.role != Account.Role.TEACHER:
        raise PermissionDenied
    name = name.strip()
    if not name or len(name) > 160:
        raise QuizError('活動名稱請填寫 1 至 160 字。')
    with WRITE_LOCK, transaction.atomic():
        activity = Activity.objects.create(owner=user, name=name)
        log(user, activity, 'activity.created')
        return activity


def add_participant(user, activity_id, account_id, group_name):
    with WRITE_LOCK, transaction.atomic():
        activity = Activity.objects.get(pk=activity_id)
        owner(user, activity)
        preparing(activity)
        account = Account.objects.filter(pk=account_id, role=Account.Role.GROUP,
                                         created_by=user, is_active=True).first()
        if not account:
            raise QuizError('請選擇你建立的有效組別代表。')
        group_name = group_name.strip()
        if not group_name or len(group_name) > 80:
            raise QuizError('組名請填寫 1 至 80 字。')
        if activity.participants.filter(account=account).exists() or activity.participants.filter(group_name__iexact=group_name).exists():
            raise QuizError('代表或組名已在名單中。', 409)
        position = (activity.participants.aggregate(p=Max('position'))['p'] or 0) + 1
        member = ActivityParticipation.objects.create(activity=activity, account=account,
                                                       group_name=group_name, position=position)
        log(user, activity, 'participant.added', summary=f'參加紀錄 {member.pk}')
        return member


def remove_participant(user, activity_id, member_id):
    with WRITE_LOCK, transaction.atomic():
        activity = Activity.objects.get(pk=activity_id)
        owner(user, activity)
        preparing(activity)
        activity.participants.filter(pk=member_id).delete()
        log(user, activity, 'participant.removed')


def save_keys(user, activity_id, values):
    with WRITE_LOCK, transaction.atomic():
        activity = Activity.objects.get(pk=activity_id)
        owner(user, activity)
        preparing(activity)
        questions = list(activity.questions.all())
        cleaned = {}
        for question in questions:
            answers = acceptable_answers(values.get(str(question.pk), []))
            if not answers:
                raise QuizError(f'第 {question.number} 題尚無有效標準答案。')
            cleaned[question.pk] = answers
        for question in questions:
            AnswerKey.objects.update_or_create(question=question, defaults={
                'answers': cleaned[question.pk], 'version': uuid.uuid4(), 'normalizer_version': 1})
        log(user, activity, 'keys.saved', summary=f'{len(questions)} 題')


def transition(user, activity_id, action, version, question_id=None):
    with WRITE_LOCK, transaction.atomic():
        activity = Activity.objects.get(pk=activity_id)
        owner(user, activity)
        if activity.state_version != version:
            raise QuizError('畫面已更新，請重新載入後操作。', 409)
        now = timezone.now()
        if action == 'start':
            preparing(activity)
            if not hasattr(activity, 'source') or not activity.questions.exists() or not activity.participants.exists():
                raise QuizError('請完成學習單匯入及組別名單。')
            missing = [q.number for q in activity.questions.all() if not hasattr(q, 'answer_key') or not acceptable_answers(q.answer_key.answers)]
            if missing:
                raise QuizError('尚缺標準答案：' + '、'.join(missing))
            activity.state, activity.started_at = Activity.State.RUNNING, now
        elif action == 'open':
            if activity.state != Activity.State.RUNNING or activity.question_groups.filter(state=Question.State.OPEN).exists():
                raise QuizError('活動未進行或仍有題目作答中。', 409)
            question = activity.questions.select_related('group').filter(pk=question_id, state=Question.State.PENDING).first()
            group = question.group if question else None
            if not group or group.state != Question.State.PENDING:
                raise QuizError('請依順序開放下一題，已公布題目不能重開。', 409)
            next_group = activity.question_groups.filter(state=Question.State.PENDING).first()
            if group.pk != next_group.pk:
                raise QuizError('請依順序開放下一題，已公布題目不能重開。', 409)
            group.state, group.opened_at = Question.State.OPEN, now
            group.save(update_fields=['state', 'opened_at'])
            activity.questions.filter(group=group).update(state=Question.State.OPEN, opened_at=now)
        elif action == 'close':
            if activity.state != Activity.State.RUNNING:
                raise QuizError('活動未進行。', 409)
            question = activity.questions.select_related('group').filter(pk=question_id).first()
            group = question.group if question else None
            if not group or group.state != Question.State.OPEN:
                raise QuizError('此題未開放或已結束。', 409)
            group.state, group.closed_at = Question.State.REVEALED, now
            group.save(update_fields=['state', 'closed_at'])
            activity.questions.filter(group=group).update(state=Question.State.REVEALED, closed_at=now)
        elif action == 'finish':
            if activity.state != Activity.State.RUNNING:
                raise QuizError('僅進行中的活動可結束。', 409)
            activity.question_groups.filter(state=Question.State.OPEN).update(state=Question.State.REVEALED, closed_at=now)
            activity.question_groups.filter(state=Question.State.PENDING).update(state=Question.State.NOT_RUN)
            activity.questions.filter(state=Question.State.OPEN).update(state=Question.State.REVEALED, closed_at=now)
            activity.questions.filter(state=Question.State.PENDING).update(state=Question.State.NOT_RUN)
            activity.state, activity.finished_at = Activity.State.FINISHED, now
        else:
            raise QuizError('不支援的操作。')
        activity.state_version += 1
        activity.save()
        log(user, activity, f'activity.{action}', summary=f'版本 {activity.state_version}')
        return activity
