from datetime import datetime, timezone
from activities.models import Question
from activities.services import owner, participant
from accounts.models import Account


def rows_for(question, participants):
    submissions = list(question.submissions.select_related('participation').all())
    by_member = {s.participation_id: s for s in submissions}
    rows = []
    for member in participants:
        item = by_member.get(member.pk)
        rows.append({
            'group': member.group_name, 'submitted': item is not None,
            'answer': item.answer if item else None,
            'correct': item.is_correct if item else None,
            'time': datetime.fromtimestamp(item.accepted_at_us / 1_000_000, timezone.utc).isoformat(timespec='microseconds') if item else None,
            'rank': 1 + sum(s.accepted_at_us < item.accepted_at_us for s in submissions) if item else None,
        })
    return rows


def snapshot(user, activity):
    teacher = user.role == Account.Role.TEACHER
    if teacher:
        owner(user, activity)
        member = None
    else:
        member = participant(user, activity)
    participants = list(activity.participants.all())
    questions = list(activity.questions.all())
    current = next((q for q in questions if q.state == Question.State.OPEN), None)
    response = {
        'id': activity.pk, 'name': activity.name, 'state': activity.state,
        'state_label': activity.get_state_display(), 'version': activity.state_version,
        'teacher': teacher, 'current': None, 'results': [],
        'next_question': None,
    }
    if current:
        own = current.submissions.filter(participation=member).first() if member else None
        response['current'] = {'id': current.pk, 'number': current.number,
                               'submitted': own is not None, 'answer': own.answer if own else None}
        if teacher:
            response['current']['rows'] = rows_for(current, participants)
    if teacher:
        pending = next((q for q in questions if q.state == Question.State.PENDING), None)
        response['next_question'] = {'id': pending.pk, 'number': pending.number} if pending else None
    for question in questions:
        if question.state == Question.State.REVEALED:
            response['results'].append({'id': question.pk, 'number': question.number,
                'state': question.state, 'answers': question.answer_key.answers,
                'rows': rows_for(question, participants)})
        elif question.state == Question.State.NOT_RUN:
            response['results'].append({'id': question.pk, 'number': question.number,
                                       'state': question.state, 'rows': []})
    return response
