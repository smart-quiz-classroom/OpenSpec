from django.db import transaction
from activities.models import Activity, Question, QuestionGroup
from activities.services import owner, preparing
from audit.services import log
from classroom.errors import QuizError
from classroom.locking import WRITE_LOCK, EXPORT_LOCK
from .models import GuidedNotesSource, ExportAttempt
from .parsing import discover, fingerprint, value_at, a1_range
from .google import GoogleSheets, SheetsError


def _mapping_overrides(mapping):
    return {f"{m['number']}.{m['sub_position']}" if m.get('group_size', 1) > 1 else m['number']: m['cell']
            for m in mapping}


def confirm_import(user, activity_id, document, mapping):
    # Revalidate browser preview data and source-derived mappings before any mutation.
    checked = discover(document, _mapping_overrides(mapping))
    if checked != mapping:
        raise QuizError('預覽對應已變更，請重新產生。', 409)
    with WRITE_LOCK, transaction.atomic():
        activity = Activity.objects.get(pk=activity_id)
        owner(user, activity)
        preparing(activity)
        activity.questions.all().delete()
        activity.question_groups.all().delete()
        GuidedNotesSource.objects.update_or_create(activity=activity, defaults={
            'spreadsheet_id': document['spreadsheet_id'], 'sheet_id': document['sheet_id'],
            'sheet_title': document['title'], 'snapshot': document,
            'mapping': checked, 'fingerprint': fingerprint(document, checked)})
        groups = {}
        for m in checked:
            groups.setdefault(m['number'], QuestionGroup(
                activity=activity, number=m['number'], position=m['group_position']))
        QuestionGroup.objects.bulk_create(groups.values())
        groups = {g.number: g for g in activity.question_groups.all()}
        Question.objects.bulk_create([
            Question(activity=activity, group=groups[m['number']], number=m['number'],
                     position=i, sub_position=m['sub_position'],
                     text_snapshot=m.get('description', ''), target=m)
            for i, m in enumerate(checked, 1)
        ])
        activity.state_version += 1
        activity.save(update_fields=['state_version'])
        log(user, activity, 'notes.imported', summary=f'{len(checked)} 題')
    return len(checked)


def current_document(adapter, source):
    doc = adapter.fetch(source.spreadsheet_id, source.sheet_id)
    # Re-discover with explicit mappings: also detects new/removed questions and groups.
    try:
        checked = discover(doc, _mapping_overrides(source.mapping))
    except QuizError:
        raise QuizError('學習單結構或填空對應已改變，請核對原來源。', 409) from None
    if checked != source.mapping or fingerprint(doc, checked) != source.fingerprint:
        raise QuizError('學習單結構或題目已改變，請停止寫回並核對原來源。', 409)
    return doc


def preview_export(user, activity_id, adapter=None):
    activity = Activity.objects.get(pk=activity_id)
    owner(user, activity)
    if activity.state != Activity.State.FINISHED:
        raise QuizError('整場活動結束後才可匯出。', 409)
    adapter = adapter or GoogleSheets()
    source = activity.source
    doc = current_document(adapter, source)
    items = []
    for question in activity.questions.all():
        submissions = list(question.submissions.select_related('participation').order_by('accepted_at_us', 'participation__position'))
        if not submissions:
            continue
        earliest = submissions[0].accepted_at_us
        winners = [s for s in submissions if s.accepted_at_us == earliest]
        after = winners[0].answer if len(winners) == 1 else '\n'.join(f'{s.participation.group_name}：{s.answer}' for s in winners)
        target = question.target
        items.append({'number': question.number, 'cell': target['cell'],
                      'kind': '題組' if question.group and question.group.questions.count() > 1 else '單題',
                      'sub_position': question.sub_position,
                      'row': target['target_row'], 'col': target['target_col'],
                      'range': a1_range(doc['title'], target['cell']),
                      'before': value_at(doc, target['target_row'], target['target_col']),
                      'after': after, 'groups': [s.participation.group_name for s in winners]})
    with WRITE_LOCK, transaction.atomic():
        attempt = ExportAttempt.objects.create(activity=activity, actor=user,
            fingerprint=source.fingerprint, items=items)
        log(user, activity, 'export.previewed', summary=f'{len(items)} 個填空')
        return attempt


def _status(attempt, status, message, user):
    with WRITE_LOCK, transaction.atomic():
        attempt.status, attempt.message = status, message
        attempt.save(update_fields=['status', 'message', 'updated_at'])
        log(user, attempt.activity, 'export.' + status.lower(),
            success=status == ExportAttempt.Status.SUCCEEDED, summary=message)
    return attempt


def execute_export(user, attempt_id, adapter=None):
    # Serializes exports only, never blocks the quiz submission lock during networking.
    with EXPORT_LOCK:
        attempt = ExportAttempt.objects.select_related('activity').get(pk=attempt_id)
        owner(user, attempt.activity)
        if attempt.status == ExportAttempt.Status.SUCCEEDED:
            return attempt
        if attempt.status == ExportAttempt.Status.STALE:
            raise QuizError('此預覽已過期，請重新預覽。', 409)
        if attempt.activity.state != Activity.State.FINISHED:
            raise QuizError('活動尚未結束。', 409)
        source = attempt.activity.source
        adapter = adapter or GoogleSheets()
        try:
            doc = current_document(adapter, source)
        except QuizError as error:
            if error.status == 409:
                return _status(attempt, ExportAttempt.Status.STALE, '來源結構已變更，未寫入。', user)
            if attempt.status == ExportAttempt.Status.WRITING:
                _status(attempt, ExportAttempt.Status.UNKNOWN, '先前寫入尚待核對。', user)
            raise
        values = [value_at(doc, item['row'], item['col']) for item in attempt.items]
        desired = [item['after'] for item in attempt.items]
        before = [item['before'] for item in attempt.items]
        recovering = attempt.status in (ExportAttempt.Status.UNKNOWN, ExportAttempt.Status.WRITING)
        if recovering and values == desired:
            return _status(attempt, ExportAttempt.Status.SUCCEEDED, '遠端內容已確認一致。', user)
        if values != before:
            return _status(attempt, ExportAttempt.Status.STALE, '遠端內容與預覽不同，請人工核對並重新預覽。', user)
        # Prevent a second plan from bypassing an interrupted export's recovery.
        other = attempt.activity.exports.filter(status__in=['WRITING', 'UNKNOWN']).exclude(pk=attempt.pk).exists()
        if other:
            raise QuizError('另一筆匯出尚待核對，請先處理原匯出紀錄。', 409)
        if not attempt.items:
            return _status(attempt, ExportAttempt.Status.SUCCEEDED, '沒有有效答案，原學習單保持不變。', user)
        _status(attempt, ExportAttempt.Status.WRITING, '正在寫入指定填空。', user)
        try:
            adapter.write(source.spreadsheet_id, attempt.items)
            updated = current_document(adapter, source)
            if [value_at(updated, i['row'], i['col']) for i in attempt.items] != desired:
                return _status(attempt, ExportAttempt.Status.UNKNOWN, '寫後內容尚未完全一致，請人工核對。', user)
        except SheetsError as error:
            status = ExportAttempt.Status.UNKNOWN if error.uncertain else ExportAttempt.Status.FAILED
            # Read-back failure is always uncertain after a write was attempted.
            if not error.uncertain and '讀取' in str(error):
                status = ExportAttempt.Status.UNKNOWN
            return _status(attempt, status, '寫入未確認，請核對原學習單後重試。', user)
        except Exception:
            return _status(attempt, ExportAttempt.Status.UNKNOWN, '寫入結果待核對，請檢查原學習單。', user)
        return _status(attempt, ExportAttempt.Status.SUCCEEDED, '答案已寫回並完成回讀確認。', user)
