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


def rows_for_group(group, participants):
    submissions = list(group.group_submissions.select_related('participation').prefetch_related('answers').all())
    by_member = {s.participation_id: s for s in submissions}
    rows = []
    for member in participants:
        parent = by_member.get(member.pk)
        answers = {str(item.question_id): {'answer': item.answer, 'correct': item.is_correct}
                   for item in parent.answers.all()} if parent else {}
        rows.append({'group': member.group_name, 'submitted': parent is not None,
                     'answers': answers,
                     'correct_count': sum(item['correct'] for item in answers.values()) if parent else None,
                     'total_count': len(group.questions.all()),
                     'time': datetime.fromtimestamp(parent.accepted_at_us / 1_000_000, timezone.utc).isoformat(timespec='microseconds') if parent else None,
                     'rank': 1 + sum(s.accepted_at_us < parent.accepted_at_us for s in submissions) if parent else None})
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
        group = current.group
        if group and group.questions.count() > 1:
            own_group = group.group_submissions.filter(participation=member).prefetch_related('answers').first() if member else None
            response['current'] = {'id': current.pk, 'group_id': group.pk, 'number': group.number,
                                   'kind': 'group', 'kind_label': '題組',
                                   'submitted': own_group is not None,
                                   'answers': {str(item.question_id): item.answer for item in own_group.answers.all()} if own_group else {},
                                   'children': [{'id': child.pk, 'number': child.sub_position, 'sub_position': child.sub_position,
                                                 'kind_label': '題組 · 第 ' + str(child.sub_position) + ' 小題'}
                                                for child in group.questions.order_by('sub_position')]}
            if teacher:
                response['current']['rows'] = rows_for_group(group, participants)
        else:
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
            group = question.group
            if group and group.questions.count() > 1:
                if any(item.get('group_id') == group.pk for item in response['results']):
                    continue
                response['results'].append({'id': question.pk, 'group_id': group.pk, 'number': group.number,
                    'kind': 'group', 'kind_label': '題組', 'state': group.state, 'children': [
                        {'id': child.pk, 'number': child.sub_position, 'sub_position': child.sub_position,
                         'kind_label': '題組 · 第 ' + str(child.sub_position) + ' 小題',
                         'answers': child.answer_key.answers}
                        for child in group.questions.select_related('answer_key').order_by('sub_position').all()],
                    'rows': rows_for_group(group, participants)})
            else:
                response['results'].append({'id': question.pk, 'number': question.number,
                    'kind': 'single', 'kind_label': '單題',
                    'state': question.state, 'answers': question.answer_key.answers,
                    'rows': rows_for(question, participants)})
        elif question.state == Question.State.NOT_RUN:
            response['results'].append({'id': question.pk, 'number': question.number,
                                       'state': question.state, 'rows': []})
    return response
