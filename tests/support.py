import copy
import json
from pathlib import Path
from accounts.models import Account
from activities.services import create_activity, add_participant, save_keys, transition
from guided_notes.parsing import discover, a1_range, value_at
from guided_notes.services import confirm_import

FIXTURES = Path(__file__).parent / 'fixtures'


def fixture(name='single'):
    return json.loads((FIXTURES / f'{name}.json').read_text(encoding='utf-8'))


def simple_document(count=3, row_offset=0, col_offset=0):
    values = [[''] * (3 + col_offset) for _ in range(row_offset)]
    values += [[''] * col_offset + ['題號', '題目', '作答']]
    for i in range(count):
        values.append([''] * col_offset + [i + 1, f'測試簡答題 {i + 1}', ''])
    return {'spreadsheet_id': 'fixture_only_shifted', 'sheet_id': 7, 'title': "測試'分頁",
            'values': values, 'merges': [], 'formulas': {}}


def build_quiz(count=3):
    teacher = Account.objects.create_user('teacher', password='test-only-secret', role='TEACHER')
    other = Account.objects.create_user('other', password='test-only-secret', role='TEACHER')
    a = Account.objects.create_user('a', password='test-only-secret', created_by=teacher)
    b = Account.objects.create_user('b', password='test-only-secret', created_by=teacher)
    activity = create_activity(teacher, '測試活動')
    pa = add_participant(teacher, activity.pk, a.pk, 'A 組')
    pb = add_participant(teacher, activity.pk, b.pk, 'B 組')
    doc = simple_document(count)
    confirm_import(teacher, activity.pk, doc, discover(doc))
    save_keys(teacher, activity.pk, {str(q.pk): ['CPU', '處理器'] for q in activity.questions.all()})
    return teacher, other, a, b, activity, pa, pb, doc


def advance(user, activity, action, question=None):
    activity.refresh_from_db()
    return transition(user, activity.pk, action, activity.state_version, question.pk if question else None)


class MemorySheets:
    """A network-free adapter, never used as a real Google integration result."""
    def __init__(self, document):
        self.document = copy.deepcopy(document)
        self.writes = 0

    def fetch(self, book_id, sheet_id):
        return copy.deepcopy(self.document)

    def write(self, book_id, items):
        self.writes += 1
        for item in items:
            r, c = item['row'], item['col']
            while len(self.document['values'][r]) <= c:
                self.document['values'][r].append('')
            self.document['values'][r][c] = item['after']
