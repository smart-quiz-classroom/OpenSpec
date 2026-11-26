import json
import uuid
from functools import wraps
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ObjectDoesNotExist, PermissionDenied
from django.db import IntegrityError, OperationalError, transaction
from django.http import JsonResponse, Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST
from django.views.decorators.cache import never_cache
from accounts.models import Account
from accounts.forms import RepresentativeForm
from activities.models import Activity
from activities.services import owner, create_activity, add_participant, remove_participant, save_keys, transition
from audit.services import log
from classroom.errors import QuizError
from classroom.locking import WRITE_LOCK
from guided_notes.google import GoogleSheets, spreadsheet_id, sheet_id_from_input
from guided_notes.parsing import discover
from guided_notes.services import confirm_import, preview_export, execute_export
from guided_notes.models import ExportAttempt
from results.services import snapshot
from submissions.services import submit, submit_group


def errors(view):
    @wraps(view)
    def wrapped(request, *args, **kwargs):
        try:
            return view(request, *args, **kwargs)
        except ObjectDoesNotExist:
            raise Http404
        except (QuizError, ValueError, TypeError, IntegrityError, OperationalError) as error:
            if isinstance(error, QuizError):
                text, status = str(error), error.status
            elif isinstance(error, (IntegrityError, OperationalError)):
                text, status = '資料未完成儲存，請重新載入確認後重試。', 503
            else:
                text, status = '輸入格式不正確，請重新確認。', 400
            if request.path.startswith('/api/'):
                return JsonResponse({'error': text}, status=status)
            return render(request, 'error.html', {'error': text, 'activity_id': kwargs.get('activity_id')}, status=status)
    return wrapped


def teacher(user):
    if user.role != Account.Role.TEACHER:
        raise PermissionDenied('此功能僅供教師使用。')


def offline_source(activity):
    return hasattr(activity, 'source') and activity.source.spreadsheet_id.startswith('fixture_only_')


@login_required
@errors
def dashboard(request):
    if request.user.role == Account.Role.TEACHER:
        if request.method == 'POST':
            activity = create_activity(request.user, request.POST.get('name', ''))
            return redirect('prepare', activity_id=activity.pk)
        activities = Activity.objects.filter(owner=request.user)
    else:
        if request.method != 'GET':
            raise PermissionDenied
        activities = Activity.objects.filter(participants__account=request.user)
    tab = 'history' if request.GET.get('tab') == 'history' else 'current'
    if tab == 'history':
        activities = activities.filter(state=Activity.State.FINISHED)
    else:
        activities = activities.exclude(state=Activity.State.FINISHED)
    return render(request, 'dashboard.html', {'activities': activities, 'active_tab': tab})


@login_required
def account_info(request):
    return render(request, 'account.html')


@login_required
def learning_analytics(request):
    return render(request, 'analytics.html')


@login_required
@errors
def representatives(request):
    teacher(request.user)
    form = RepresentativeForm(request.POST or None)
    if request.method == 'POST' and form.is_valid():
        with WRITE_LOCK, transaction.atomic():
            account = form.save(commit=False)
            account.role, account.created_by = Account.Role.GROUP, request.user
            account.save()
            log(request.user, None, 'representative.created', summary=f'帳號 {account.pk}')
        messages.success(request, '代表帳號已建立，可在活動準備頁加入。')
        return redirect('representatives')
    return render(request, 'representatives.html', {'form': form,
        'representatives': Account.objects.filter(created_by=request.user, role=Account.Role.GROUP)})


@login_required
@errors
def prepare(request, activity_id):
    activity = get_object_or_404(Activity, pk=activity_id)
    owner(request.user, activity)
    session_key = f'import_preview_{activity.pk}'
    if request.method == 'POST':
        action = request.POST.get('action')
        if action == 'add':
            add_participant(request.user, activity_id, request.POST.get('account_id'), request.POST.get('group_name', ''))
        elif action == 'remove':
            remove_participant(request.user, activity_id, request.POST.get('member_id'))
        elif action == 'keys':
            save_keys(request.user, activity_id, {str(q.pk): request.POST.get(f'key_{q.pk}', '').splitlines()
                                                 for q in activity.questions.all()})
            messages.success(request, '已儲存所有答案')
        elif action == 'cancel_preview':
            request.session.pop(session_key, None)
        elif action == 'preview':
            if activity.state != Activity.State.PREPARING:
                raise QuizError('活動已開始，不能重新匯入。', 409)
            overrides = {}
            for line in request.POST.get('mapping', '').splitlines():
                if line.strip():
                    number, cell = line.split(',', 1)
                    if number.strip() in overrides:
                        raise QuizError('校正對應題號重複。')
                    overrides[number.strip()] = cell.strip()
            try:
                link = request.POST.get('spreadsheet', '')
                book_id = spreadsheet_id(link)
                selected_sheet = sheet_id_from_input(link, request.POST.get('sheet_id', ''))
                doc = GoogleSheets().fetch(book_id, selected_sheet)
                mapping = discover(doc, overrides)
            except QuizError:
                log(request.user, activity, 'notes.preview_failed', success=False, summary='匯入預覽未完成')
                raise
            request.session[session_key] = {'document': doc, 'mapping': mapping, 'token': str(uuid.uuid4())}
        elif action == 'confirm_import':
            preview = request.session.get(session_key)
            if not preview or request.POST.get('token') != preview['token']:
                raise QuizError('匯入預覽已過期，請重新預覽。', 409)
            imported_count = confirm_import(
                request.user, activity_id, preview['document'], preview['mapping'])
            request.session.pop(session_key, None)
            messages.success(request, f'已匯入 {imported_count} 題題目')
        else:
            raise QuizError('不支援的準備操作。')
        return redirect('prepare', activity_id=activity.pk)
    questions = list(activity.questions.select_related('answer_key'))
    for question in questions:
        question.answer_text = '\n'.join(question.answer_key.answers) if hasattr(question, 'answer_key') else ''
        is_group = question.group_id and question.group.questions.count() > 1
        question.kind_label = '題組' if is_group else '單題'
        question.kind_class = 'tag-group' if is_group else 'tag-single'
    return render(request, 'prepare.html', {'activity': activity, 'questions': questions,
        'members': activity.participants.select_related('account'),
        'accounts': Account.objects.filter(created_by=request.user, role=Account.Role.GROUP, is_active=True),
        'preview': request.session.get(session_key), 'offline': offline_source(activity),
        'has_imported_source': hasattr(activity, 'source')})


@login_required
@never_cache
@errors
def room(request, activity_id):
    activity = get_object_or_404(Activity, pk=activity_id)
    state = snapshot(request.user, activity)
    return render(request, 'room.html', {'activity': activity, 'initial_state': state,
                                        'offline': offline_source(activity)})


@login_required
@require_POST
@errors
def control(request, activity_id, action):
    transition(request.user, activity_id, action, int(request.POST.get('version', '-1')),
               int(request.POST['question_id']) if request.POST.get('question_id') else None)
    return redirect('room', activity_id=activity_id)


@login_required
@never_cache
@errors
def state(request, activity_id):
    return JsonResponse(snapshot(request.user, get_object_or_404(Activity, pk=activity_id)))


@login_required
@require_POST
@errors
def submit_answer(request, activity_id, question_id):
    try:
        data = json.loads(request.body)
    except (ValueError, UnicodeDecodeError):
        raise QuizError('提交內容必須是有效 JSON。')
    if not isinstance(data, dict) or any(key in data for key in ['group_id', 'account_id', 'participation_id']):
        raise QuizError('組別身分由登入帳號決定，不可指定其他組別。', 403)
    if 'answers' in data:
        item, replayed = submit_group(request.user, activity_id, question_id, data.get('answers'), data.get('request_id'))
        return JsonResponse({'saved': True, 'group_submission': item.pk, 'replayed': replayed})
    item, replayed = submit(request.user, activity_id, question_id, data.get('answer'), data.get('request_id'))
    return JsonResponse({'saved': True, 'submission': item.pk, 'replayed': replayed})


@login_required
@never_cache
@errors
def export_page(request, activity_id):
    activity = get_object_or_404(Activity, pk=activity_id)
    owner(request.user, activity)
    offline = offline_source(activity)
    source = activity.source if hasattr(activity, 'source') and not offline else None
    if request.method == 'POST':
        if offline:
            raise QuizError('此活動使用離線示例，不能寫回 Google；請另建活動匯入真實 Sheets。', 409)
        if request.POST.get('action') == 'preview':
            attempt = preview_export(request.user, activity_id)
        elif request.POST.get('action') == 'execute':
            attempt = get_object_or_404(ExportAttempt, pk=request.POST.get('attempt_id'), activity=activity)
            attempt = execute_export(request.user, attempt.pk)
        else:
            raise QuizError('不支援的匯出操作。')
        return redirect('export', activity_id=activity.pk)
    return render(request, 'export.html', {'activity': activity,
        'attempts': activity.exports.order_by('-created_at'),
        'no_answer': [q.number for q in activity.questions.all() if not q.submissions.exists()],
        'offline': offline, 'source': source})
