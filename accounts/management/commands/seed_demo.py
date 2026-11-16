import getpass
import json
import os
import secrets
from pathlib import Path
from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from accounts.models import Account
from activities.services import create_activity, add_participant
from guided_notes.services import confirm_import
from guided_notes.parsing import discover


class Command(BaseCommand):
    help = '建立本機教師與兩組代表；可建立明確標示的離線示例，不能替代 Google 驗收。'

    def add_arguments(self, parser):
        parser.add_argument('--generate-access-file', action='store_true', help='產生隨機密碼至忽略的 .local/demo-access.txt')
        parser.add_argument('--with-fixture', action='store_true', help='匯入單題範例；不設定標準答案，請教師於準備頁自行設定')

    def handle(self, *args, **options):
        password = os.environ.get('QUIZ_DEMO_PASSWORD', '')
        if options['generate_access_file']:
            password = secrets.token_urlsafe(18)
        if not password:
            password = getpass.getpass('請設定本機示範帳號密碼（至少 12 字元）：')
        if len(password) < 12:
            raise CommandError('示範密碼至少 12 字元。')
        if Account.objects.filter(username__in=['teacher', 'group-a', 'group-b']).exists():
            raise CommandError('示範帳號已存在，不覆寫既有密碼；如有需要請用 changepassword。')
        with transaction.atomic():
            teacher = Account.objects.create_user('teacher', password=password, first_name='示範教師', role='TEACHER')
            a = Account.objects.create_user('group-a', password=password, first_name='A 組代表', created_by=teacher)
            b = Account.objects.create_user('group-b', password=password, first_name='B 組代表', created_by=teacher)
            activity = create_activity(teacher, '離線最小驗收示例')
            add_participant(teacher, activity.pk, a.pk, 'A 組')
            add_participant(teacher, activity.pk, b.pk, 'B 組')
            if options['with_fixture']:
                doc = json.loads((settings.BASE_DIR / 'tests' / 'fixtures' / 'single.json').read_text(encoding='utf-8'))
                confirm_import(teacher, activity.pk, doc, discover(doc))
        if options['generate_access_file']:
            target = settings.LOCAL_DIR / 'demo-access.txt'
            target.write_text('本機測試專用，不可提交或分享此檔。\n帳號：teacher、group-a、group-b\n密碼：' + password + '\n', encoding='utf-8')
            self.stdout.write('隨機登入資訊已保存到 .local/demo-access.txt（不納入 Git）。')
        self.stdout.write(f'已建立教師及兩組代表，活動編號 {activity.pk}。請在準備頁設定標準答案。')
