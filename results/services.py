from datetime import datetime, timezone

from activities.models import Question
from activities.services import owner, participant
from accounts.models import Account


def rows_for(question, participants):
    submissions = list(question.submissions.select_related('participation').all())
    by_member = {s.participation_id: s for s in submissions}
    return [{'group': member.group_name, 'submitted': (item := by_member.get(member.pk)) is not None,
             'answer': item.answer if item else None, 'correct': item.is_correct if item else None,
             'time': datetime.fromtimestamp(item.accepted_at_us / 1_000_000, timezone.utc).isoformat(timespec='microseconds') if item else None,
             'rank': 1 + sum(s.accepted_at_us < item.accepted_at_us for s in submissions) if item else None}
            for member in participants]


def rows_for_group(group, participants):
    submissions = list(group.group_submissions.select_related('participation').prefetch_related('answers').all())
    by_member = {s.participation_id: s for s in submissions}
    rows = []
    for member in participants:
        parent = by_member.get(member.pk)
        answers = {str(item.question_id): {'answer': item.answer, 'correct': item.is_correct}
                   for item in parent.answers.all()} if parent else {}
        rows.append({'group': member.group_name, 'submitted': parent is not None, 'answers': answers,
                     'correct_count': sum(item['correct'] for item in answers.values()) if parent else None,
                     'total_count': group.questions.count(),
                     'time': datetime.fromtimestamp(parent.accepted_at_us / 1_000_000, timezone.utc).isoformat(timespec='microseconds') if parent else None,
                     'rank': 1 + sum(s.accepted_at_us < parent.accepted_at_us for s in submissions) if parent else None})
    return rows


def _iso(value):
    return value.isoformat() if value else None


def _group_item(group, member, teacher, participants):
    children = list(group.questions.select_related('answer_key').order_by('sub_position'))
    parent = group.group_submissions.filter(participation=member).prefetch_related('answers').first() if member else None
    single = children[0].submissions.filter(participation=member).first() if member and len(children) == 1 else None
    own_answers = {str(item.question_id): item.answer for item in parent.answers.all()} if parent else {}
    child_items = [{'id': child.pk, 'number': child.sub_position, 'sub_position': child.sub_position,
                    'description': child.text_snapshot, 'kind_label': f'題組 · 第 {child.sub_position} 小題',
                    **({'answers': child.answer_key.answers} if group.state == 'REVEALED' else {})}
                   for child in children]
    submitted = parent is not None if len(children) > 1 else single is not None
    item = {'id': children[0].pk, 'group_id': group.pk, 'number': group.number, 'position': group.position,
            'kind': 'group' if len(children) > 1 else 'single', 'kind_label': '題組' if len(children) > 1 else '單題',
            'state': group.state, 'description': children[0].text_snapshot if len(children) == 1 else '',
            'children': child_items if len(children) > 1 else None, 'submitted': submitted,
            'answers': own_answers if len(children) > 1 else ({'answer': single.answer} if single else {})}
    if group.state == Question.State.REVEALED and len(children) == 1:
        item['standard_answers'] = children[0].answer_key.answers
    if teacher:
        if len(children) > 1:
            all_rows = rows_for_group(group, participants)
            submitted_rows = [row for row in all_rows if row['submitted']]
            wrong = any(row['correct_count'] < row['total_count'] for row in submitted_rows)
            item['navigation_status'] = 'unanswered' if not submitted_rows else ('incorrect' if wrong else ('correct' if len(submitted_rows) == len(participants) else 'submitted'))
        else:
            all_rows = rows_for(children[0], participants)
            submitted_rows = [row for row in all_rows if row['submitted']]
            item['navigation_status'] = 'unanswered' if not submitted_rows else ('incorrect' if any(not row['correct'] for row in submitted_rows) else ('correct' if len(submitted_rows) == len(participants) else 'submitted'))
    elif group.state == Question.State.REVEALED:
        if len(children) > 1:
            own = list(parent.answers.all()) if parent else []
            item['navigation_status'] = 'unanswered' if not parent else ('correct' if all(a.is_correct for a in own) else 'incorrect')
        else:
            item['navigation_status'] = 'unanswered' if not single else ('correct' if single.is_correct else 'incorrect')
    else:
        item['navigation_status'] = 'submitted' if submitted else 'pending'
    if teacher:
        item['rows'] = rows_for_group(group, participants) if len(children) > 1 else rows_for(children[0], participants)
    return item


def snapshot(user, activity):
    teacher = user.role == Account.Role.TEACHER
    member = None
    if teacher:
        owner(user, activity)
    else:
        member = participant(user, activity)
    participants = list(activity.participants.all())
    questions = [_group_item(group, member, teacher, participants)
                 for group in activity.question_groups.prefetch_related('questions__answer_key').all()]
    return {'id': activity.pk, 'name': activity.name, 'state': activity.state,
            'state_label': activity.get_state_display(), 'version': activity.state_version,
            'teacher': teacher, 'questions': questions,
            'results': [item for item in questions if item['state'] in (Question.State.REVEALED, Question.State.NOT_RUN)],
            'started_at': _iso(activity.started_at), 'finished_at': _iso(activity.finished_at)}
