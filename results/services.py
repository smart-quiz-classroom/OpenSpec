from datetime import datetime, timezone

from activities.models import Question
from activities.services import owner, participant
from accounts.models import Account

SCORING = {1: 3, 2: 2, 3: 1}
SCORING_TOOLTIP = '每題只有答對才計分；題組須全部子題答對。答對者依速度順位前 3 名得 3、2、1 分；並列名次順延，答錯仍顯示速度順位但不計分。'


def _rank(value, values):
    return 1 + sum(other < value for other in values)


def _descending_rank(value, values):
    return 1 + sum(other > value for other in values)


def _score_rank(accepted_at_us, eligible_times):
    return _rank(accepted_at_us, eligible_times) if accepted_at_us is not None else None


def _score(rank):
    return SCORING.get(rank, 0)


def _single_correctness(correct):
    return 'O 正確' if correct else 'X 錯誤'


def _leaderboard_rows(rows, eligible):
    eligible_times = [row['_time_value'] for row in rows if row['_time_value'] is not None and eligible(row)]
    result = []
    for row in rows:
        scoring_rank = _score_rank(row['_time_value'], eligible_times) if eligible(row) else None
        result.append({**row, 'scoring_rank': scoring_rank, 'score': _score(scoring_rank), '_time_value': None})
    return result


def rows_for(question, participants):
    submissions = list(question.submissions.select_related('participation').all())
    by_member = {s.participation_id: s for s in submissions}
    rows = [{'group': member.group_name, 'submitted': (item := by_member.get(member.pk)) is not None,
             'answer': item.answer if item else None, 'correct': item.is_correct if item else None,
             'time': datetime.fromtimestamp(item.accepted_at_us / 1_000_000, timezone.utc).isoformat(timespec='microseconds') if item else None,
             'rank': _rank(item.accepted_at_us, [s.accepted_at_us for s in submissions]) if item else None,
             'correctness': _single_correctness(item.is_correct) if item else None,
             '_time_value': item.accepted_at_us if item else None}
            for member in participants]
    return _leaderboard_rows(rows, lambda row: row['submitted'] and row['correct'])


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
                     'rank': _rank(parent.accepted_at_us, [s.accepted_at_us for s in submissions]) if parent else None,
                     'correctness': f"{sum(item['correct'] for item in answers.values())}/{group.questions.count()}" if parent else None,
                     '_time_value': parent.accepted_at_us if parent else None})
    return _leaderboard_rows(rows, lambda row: row['submitted'] and row['correct_count'] == row['total_count'])


def _public_leaderboard(rows):
    ordered = sorted(rows, key=lambda row: -row.get('score', 0))
    return [{key: value for key, value in row.items() if not key.startswith('_')}
            for row in ordered]


def _activity_leaderboard(items, participants):
    totals = {member.group_name: 0 for member in participants}
    for item in items:
        for row in item.get('rows', []):
            totals[row['group']] += row.get('score', 0)
    ordered = sorted(((group, score, index) for index, (group, score) in enumerate(totals.items())),
                     key=lambda value: (-value[1], value[2]))
    scores = [value[1] for value in ordered]
    return [{'rank': _descending_rank(score, scores), 'group': group, 'total_score': score}
            for group, score, _ in ordered]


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
    elif group.state in (Question.State.REVEALED, Question.State.NOT_RUN):
        rows = rows_for_group(group, participants) if len(children) > 1 else rows_for(children[0], participants)
        item['rows'] = _public_leaderboard(rows)
    if group.state in (Question.State.REVEALED, Question.State.NOT_RUN):
        item['scoring_tooltip'] = SCORING_TOOLTIP
        item['score_rows'] = _public_leaderboard(item.get('rows', []))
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
    published = [item for item in questions if item['state'] in (Question.State.REVEALED, Question.State.NOT_RUN)]
    return {'id': activity.pk, 'name': activity.name, 'state': activity.state,
            'state_label': activity.get_state_display(), 'version': activity.state_version,
            'teacher': teacher, 'questions': questions,
            'results': published,
            'total_leaderboard': _activity_leaderboard(published, participants) if published else [],
            'scoring_tooltip': SCORING_TOOLTIP,
            'started_at': _iso(activity.started_at), 'finished_at': _iso(activity.finished_at)}
