import hashlib
import json
import re
from grading.services import normalize
from classroom.errors import QuizError


def column_name(index):
    result = ''
    while index >= 0:
        index, remainder = divmod(index, 26)
        result = chr(65 + remainder) + result
        index -= 1
    return result


def cell_name(row, col):
    return f'{column_name(col)}{row + 1}'


def parse_cell(text):
    match = re.fullmatch(r'([A-Za-z]+)([1-9][0-9]*)', text.strip())
    if not match:
        raise QuizError('填空位置必須是單格 A1 座標，例如 H12。')
    col = 0
    for char in match[1].upper():
        col = col * 26 + ord(char) - 64
    return int(match[2]) - 1, col - 1


def value_at(doc, row, col):
    rows = doc['values']
    return rows[row][col] if row < len(rows) and col < len(rows[row]) else ''


def question_label(value):
    if isinstance(value, bool):
        raise QuizError('題號不能是布林值。')
    if isinstance(value, (int, float)) and value == int(value):
        return str(int(value))
    return str(value).strip()


def subquestion_marker(value):
    """Return whether a cell contains a displayed subquestion marker."""
    return bool(re.fullmatch(r'[\(（]\s*[0-9]+\s*[\)）]', str(value or '').strip()))


def discover(doc, overrides=None):
    overrides = overrides or {}
    candidates = []
    for r, row in enumerate(doc['values']):
        labels = [normalize(str(v)) for v in row]
        if '題號' in labels:
            candidates.append((r, labels.index('題號'), labels.index('作答') if '作答' in labels else None,
                               labels.index('題目') if '題目' in labels else None))
    if len(candidates) != 1:
        raise QuizError('找不到唯一的「題號」標頭，請選擇正確分頁並修正標頭。')
    header, number_col, answer_col, description_col = candidates[0]
    if answer_col is None and not overrides:
        raise QuizError('找不到「作答」標頭；請補上標頭或提供每題填空對應。')
    mapping, seen, targets = [], set(), set()
    group_labels = set()
    groups = []
    current = None
    group_ranges = {}
    for merge in doc.get('merges', []):
        if merge['c0'] <= number_col < merge['c1']:
            group_ranges[merge['r0']] = merge
    for row in range(header + 1, len(doc['values'])):
        raw = value_at(doc, row, number_col)
        description = value_at(doc, row, description_col) if description_col is not None else ''
        if raw not in ('', None):
            label = question_label(raw)
            if not label or label in group_labels:
                raise QuizError('題號空白或重複，請先修正學習單。')
            group_labels.add(label)
            current = {'number': label, 'position': len(groups) + 1, 'rows': []}
            groups.append(current)
        elif description in ('', None):
            current = None
            continue
        if current is None:
            raise QuizError('找不到子題所屬的題組，請確認題號與題目列。')
        current['rows'].append((row, description))
        if row in group_ranges and group_ranges[row]['r1'] > row + 1:
            current['merge'] = group_ranges[row]
    if not groups:
        raise QuizError('學習單沒有有效題組。')

    for group in groups:
        label = group['number']
        sub_count = len(group['rows'])
        for sub_position, (row, description) in enumerate(group['rows'], 1):
            override_key = f'{label}.{sub_position}' if sub_count > 1 else label
            if override_key in overrides:
                target_row, target_col = parse_cell(overrides[override_key])
            elif answer_col is not None:
                # In the sample sheet the answer column contains the visible
                # subquestion marker (e.g. ``(1)`` in G5); the writable answer
                # cell is the next column (H5). Single questions keep the
                # ordinary answer column because it is blank.
                target_row = row
                target_col = answer_col + 1 if subquestion_marker(value_at(doc, row, answer_col)) else answer_col
            else:
                raise QuizError(f'第 {label} 題組第 {sub_position} 個子題缺少填空對應。')
            if target_row != row or target_col in {number_col, description_col}:
                raise QuizError('填空必須位於該子題同列，且不能覆蓋題號或題目。')
            area = {'r0': target_row, 'r1': target_row + 1, 'c0': target_col, 'c1': target_col + 1}
            for merge in doc.get('merges', []):
                if merge['r0'] <= target_row < merge['r1'] and merge['c0'] <= target_col < merge['c1']:
                    area = dict(merge)
                    target_row, target_col = merge['r0'], merge['c0']
            if area['r0'] != row or area['r1'] != row + 1 or area['c0'] <= number_col < area['c1'] or (description_col is not None and area['c0'] <= description_col < area['c1']):
                raise QuizError('填空合併範圍跨題或覆蓋其他欄位，請先修正。')
            occupied = {(r, c) for r in range(area['r0'], area['r1']) for c in range(area['c0'], area['c1'])}
            if occupied & targets:
                raise QuizError('不同子題的填空範圍重疊。')
            if f'{target_row},{target_col}' in doc.get('formulas', {}):
                raise QuizError('填空位置包含公式，請改選可寫入的作答格。')
            targets.update(occupied)
            mapping.append({'number': label, 'group_number': label, 'sub_position': sub_position,
                            'group_position': group['position'], 'group_size': sub_count,
                            'kind': 'group' if sub_count > 1 else 'single',
                            'kind_label': '題組' if sub_count > 1 else '單題',
                            'description': description or '', 'row': row, 'col': target_col,
                            'target_row': target_row, 'target_col': target_col,
                            'cell': cell_name(target_row, target_col), 'area': area})
        seen.add(label)
    if not mapping:
        raise QuizError('學習單沒有有效題組。')
    valid_override_keys = {m['number'] for m in mapping} | {f"{m['number']}.{m['sub_position']}" for m in mapping}
    if set(overrides) - valid_override_keys:
        raise QuizError('校正對應包含來源中不存在的題號。')
    return mapping


def fingerprint(doc, mapping):
    excluded = {(m['target_row'], m['target_col']) for m in mapping}
    cells = {f'{r},{c}': value for r, row in enumerate(doc['values']) for c, value in enumerate(row)
             if (r, c) not in excluded and value not in ('', None)}
    structural = {'sheet_id': doc['sheet_id'], 'title': doc['title'], 'cells': cells,
                  'merges': doc.get('merges', []), 'formulas': doc.get('formulas', {}), 'mapping': mapping}
    return hashlib.sha256(json.dumps(structural, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def a1_range(title, cell):
    return "'" + title.replace("'", "''") + "'!" + cell
