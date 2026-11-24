import copy
import os
from unittest.mock import patch, MagicMock
from django.test import SimpleTestCase
from classroom.errors import QuizError
from grading.services import check, acceptable_answers
from guided_notes.parsing import discover, fingerprint, a1_range
from guided_notes.google import GoogleSheets, SheetsError, spreadsheet_id, document_from_response
from .support import fixture, simple_document


class ParsingTests(SimpleTestCase):
    def test_original_single_and_merged_answer_anchor(self):
        mapping = discover(fixture())
        self.assertEqual(len(mapping), 6)
        self.assertEqual([m['number'] for m in mapping], ['1', '2', '3', '4', '5', '6'])
        self.assertEqual(mapping[0]['cell'], 'G5')
        self.assertEqual(mapping[-1]['cell'], 'G15')

    def test_changed_count_rows_and_columns(self):
        document = simple_document(8, 5, 4)
        mapping = discover(document)
        self.assertEqual(len(mapping), 8)
        self.assertEqual(mapping[0]['cell'], 'G7')
        self.assertEqual(mapping[-1]['cell'], 'G14')

    def test_groups_are_discovered_with_child_questions(self):
        mapping = discover(fixture('group'))
        self.assertEqual(len(mapping), 6)
        self.assertEqual([m['group_number'] for m in mapping], ['1', '1', '2', '2', '3', '4'])
        self.assertEqual([m['sub_position'] for m in mapping], [1, 2, 1, 2, 1, 1])
        self.assertEqual([m['cell'] for m in mapping[:4]], ['H5', 'H6', 'H8', 'H9'])
        self.assertEqual([m['kind_label'] for m in mapping], ['題組', '題組', '題組', '題組', '單題', '單題'])

    def test_duplicate_numbers_and_empty_sheet(self):
        doc = simple_document()
        doc['values'][2][0] = 1
        with self.assertRaisesMessage(QuizError, '重複'):
            discover(doc)
        with self.assertRaisesMessage(QuizError, '沒有有效題組'):
            discover(simple_document(0))

    def test_manual_correction_and_formula_rejection(self):
        doc = simple_document(1)
        doc['values'][1].extend([''])
        self.assertEqual(discover(doc, {'1': 'D2'})[0]['cell'], 'D2')
        with self.assertRaisesMessage(QuizError, '題號或題目'):
            discover(doc, {'1': 'A2'})
        doc['formulas']['1,2'] = '=SUM(1,2)'
        with self.assertRaisesMessage(QuizError, '公式'):
            discover(doc)

    def test_fingerprint_ignores_only_target_values(self):
        doc = simple_document(2)
        mapping = discover(doc)
        original = fingerprint(doc, mapping)
        doc['values'][1][2] = '=text answer'
        self.assertEqual(original, fingerprint(doc, mapping))
        doc['values'][1][1] = 'changed question'
        self.assertNotEqual(original, fingerprint(doc, mapping))
        self.assertEqual(a1_range("老師'的表", 'G12'), "'老師''的表'!G12")

    def test_normalization_does_not_guess_semantics(self):
        self.assertTrue(check(' ｃｐｕ ', ['CPU']))
        self.assertTrue(check('處理器', ['CPU', '處理器']))
        self.assertFalse(check('central processing unit', ['CPU']))
        self.assertFalse(check('C PU', ['CPU']))
        self.assertFalse(check('CPU!', ['CPU']))
        self.assertEqual(acceptable_answers(['CPU', ' cpu ', ' ', '處理器']), ['CPU', '處理器'])

    def test_google_link_validation(self):
        self.assertEqual(spreadsheet_id('https://docs.google.com/spreadsheets/d/test_long_id/edit#gid=0'), 'test_long_id')
        for invalid in ['http://localhost/secrets', 'https://evil.example/spreadsheets/d/test_long_id/edit', 'short']:
            with self.assertRaises(QuizError):
                spreadsheet_id(invalid)

    @patch.dict(os.environ, {}, clear=True)
    def test_missing_credentials_has_controlled_error(self):
        with self.assertRaisesMessage(SheetsError, '尚未設定'):
            GoogleSheets()

    def test_google_response_offsets_merges_and_formulas(self):
        response = {'spreadsheetId': 'test_long_id', 'sheets': [{'properties': {'sheetId': 2, 'title': '測試'},
            'data': [{'startRow': 3, 'startColumn': 2, 'rowData': [{'values': [
                {'effectiveValue': {'numberValue': 1}},
                {'effectiveValue': {'stringValue': '題目'}},
                {'effectiveValue': {'numberValue': 3}, 'userEnteredValue': {'formulaValue': '=1+2'}}]}]}],
            'merges': [{'startRowIndex': 3, 'endRowIndex': 4, 'startColumnIndex': 4, 'endColumnIndex': 6}]}]}
        doc = document_from_response(response, 2)
        self.assertEqual(doc['values'][3][2], 1)
        self.assertEqual(doc['formulas']['3,4'], '=1+2')
        self.assertEqual(doc['merges'][0]['c1'], 6)

    def test_google_adapter_raw_only_writes_selected_ranges(self):
        adapter = object.__new__(GoogleSheets)
        adapter.client = MagicMock()
        adapter.write('test_long_id', [{'range': "'sheet'!H12", 'after': '=untrusted'}])
        call = adapter.client.spreadsheets.return_value.values.return_value.batchUpdate.call_args
        self.assertEqual(call.kwargs['body'], {'valueInputOption': 'RAW', 'data': [
            {'range': "'sheet'!H12", 'values': [['=untrusted']]}]})

    def test_google_fetch_denial_does_not_expose_raw_error(self):
        adapter = object.__new__(GoogleSheets)
        adapter.client = MagicMock()
        adapter.client.spreadsheets.return_value.get.return_value.execute.side_effect = RuntimeError('private-key-marker')
        with self.assertRaises(SheetsError) as result:
            adapter.fetch('test_long_id', 0)
        self.assertNotIn('private-key-marker', str(result.exception))
