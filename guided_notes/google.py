import os
import re
from urllib.parse import parse_qs, urlparse
from pathlib import Path
from classroom.errors import QuizError


class SheetsError(QuizError):
    def __init__(self, message, uncertain=False):
        super().__init__(message, 503)
        self.uncertain = uncertain


def spreadsheet_id(value):
    value = value.strip()
    if value.startswith('https://'):
        parsed = urlparse(value)
        if parsed.hostname != 'docs.google.com':
            raise QuizError('請使用 Google Sheets 連結或試算表 ID。')
        found = re.match(r'/spreadsheets/d/([A-Za-z0-9_-]+)(?:/|$)', parsed.path)
        if not found:
            raise QuizError('無法辨識試算表連結。')
        value = found[1]
    if not re.fullmatch(r'[A-Za-z0-9_-]{10,200}', value):
        raise QuizError('試算表 ID 格式不正確。')
    return value


def sheet_id_from_input(value, explicit=''):
    selected = str(explicit).strip()
    if not selected:
        parsed = urlparse(value.strip())
        query = parse_qs(parsed.query, keep_blank_values=True)
        fragment = parse_qs(parsed.fragment, keep_blank_values=True)
        selected = (fragment.get('gid') or query.get('gid') or [''])[0]
    if not re.fullmatch(r'[0-9]+', selected):
        raise QuizError('請貼上包含 gid 的完整連結，或填寫分頁 gid（0 或正整數）。')
    return int(selected)


def document_from_response(book, wanted_sheet):
    sheet = next((s for s in book.get('sheets', []) if s['properties']['sheetId'] == wanted_sheet), None)
    if sheet is None:
        raise QuizError('找不到指定分頁，請確認分頁 gid。')
    values, formulas = [], {}
    for grid in sheet.get('data', []):
        start_row, start_col = grid.get('startRow', 0), grid.get('startColumn', 0)
        for ri, row in enumerate(grid.get('rowData', []), start_row):
            while len(values) <= ri:
                values.append([])
            for ci, cell in enumerate(row.get('values', []), start_col):
                while len(values[ri]) <= ci:
                    values[ri].append('')
                effective = cell.get('effectiveValue', {})
                values[ri][ci] = next(iter(effective.values()), '')
                formula = cell.get('userEnteredValue', {}).get('formulaValue')
                if formula is not None:
                    formulas[f'{ri},{ci}'] = formula
    merges = [{'r0': m.get('startRowIndex', 0), 'r1': m['endRowIndex'],
               'c0': m.get('startColumnIndex', 0), 'c1': m['endColumnIndex']} for m in sheet.get('merges', [])]
    return {'spreadsheet_id': book['spreadsheetId'], 'sheet_id': wanted_sheet,
            'title': sheet['properties']['title'], 'values': values, 'merges': merges, 'formulas': formulas}


class GoogleSheets:
    def __init__(self):
        location = os.environ.get('GOOGLE_APPLICATION_CREDENTIALS', '')
        if not location or not Path(location).is_file():
            raise SheetsError('尚未設定 Google 服務帳號憑證，請依 Google 設定文件準備。')
        try:
            import httplib2
            import google_auth_httplib2
            from google.oauth2.service_account import Credentials
            from googleapiclient.discovery import build
            credentials = Credentials.from_service_account_file(location, scopes=['https://www.googleapis.com/auth/spreadsheets'])
            http = google_auth_httplib2.AuthorizedHttp(credentials, http=httplib2.Http(timeout=20))
            self.client = build('sheets', 'v4', http=http, cache_discovery=False)
        except Exception:
            raise SheetsError('Google 憑證無法載入，請核對本機設定。') from None

    def fetch(self, book_id, sheet_id):
        try:
            book = self.client.spreadsheets().get(spreadsheetId=book_id, includeGridData=True,
                fields='spreadsheetId,sheets(properties,data(startRow,startColumn,rowData(values(effectiveValue,userEnteredValue))),merges)').execute()
            return document_from_response(book, sheet_id)
        except QuizError:
            raise
        except Exception:
            raise SheetsError('無法讀取 Google Sheets，請確認 API、分享權限及連線。') from None

    def write(self, book_id, items):
        from googleapiclient.errors import HttpError
        try:
            self.client.spreadsheets().values().batchUpdate(spreadsheetId=book_id, body={
                'valueInputOption': 'RAW',
                'data': [{'range': item['range'], 'values': [[item['after']]]} for item in items],
            }).execute(num_retries=0)
        except HttpError as error:
            uncertain = error.resp.status >= 500 or error.resp.status in (408, 429)
            raise SheetsError('Google 未確認寫入，請核對權限與匯出狀態。', uncertain=uncertain) from None
        except Exception:
            raise SheetsError('Google 寫入回應中斷，結果待核對，請勿直接重複寫入。', uncertain=True) from None
