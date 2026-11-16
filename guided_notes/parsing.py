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
    for row in range(header + 1, len(doc['values'])):
        raw = value_at(doc, row, number_col)
        description = value_at(doc, row, description_col) if description_col is not None else ''
        if raw in ('', None):
            if description not in ('', None):
                raise QuizError('偵測到同一主題號的子題；MVP 尚未支援題組同時提交。')
            continue
        label = question_label(raw)
        if not label or label in seen:
            raise QuizError('題號空白或重複，請先修正學習單。')
        for merge in doc.get('merges', []):
            if merge['r0'] <= row < merge['r1'] and merge['c0'] <= number_col < merge['c1'] and merge['r1'] - merge['r0'] > 1:
                raise QuizError('偵測到合併主題號；MVP 尚未支援題組同時提交。')
        if label in overrides:
            target_row, target_col = parse_cell(overrides[label])
        elif answer_col is not None:
            target_row, target_col = row, answer_col
        else:
            raise QuizError(f'第 {label} 題缺少填空對應。')
        if target_row != row or target_col in {number_col, description_col}:
            raise QuizError('填空必須位於該題同列，且不能覆蓋題號或題目。')
        area = {'r0': target_row, 'r1': target_row + 1, 'c0': target_col, 'c1': target_col + 1}
        for merge in doc.get('merges', []):
            if merge['r0'] <= target_row < merge['r1'] and merge['c0'] <= target_col < merge['c1']:
                area = dict(merge)
                target_row, target_col = merge['r0'], merge['c0']
        if area['r0'] != row or area['r1'] != row + 1 or area['c0'] <= number_col < area['c1'] or (description_col is not None and area['c0'] <= description_col < area['c1']):
            raise QuizError('填空合併範圍跨題或覆蓋其他欄位，請先修正。')
        occupied = {(r, c) for r in range(area['r0'], area['r1']) for c in range(area['c0'], area['c1'])}
        if occupied & targets:
            raise QuizError('不同題目的填空範圍重疊。')
        if f'{target_row},{target_col}' in doc.get('formulas', {}):
            raise QuizError('填空位置包含公式，請改選可寫入的作答格。')
        targets.update(occupied)
        seen.add(label)
        mapping.append({'number': label, 'row': row, 'col': target_col, 'target_row': target_row,
                        'target_col': target_col, 'cell': cell_name(target_row, target_col), 'area': area})
    if not mapping:
        raise QuizError('學習單沒有有效單題。')
    if set(overrides) - seen:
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
