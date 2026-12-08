import tempfile
import unittest
from pathlib import Path
from back.app.services.workbench import Workbench, check_cases


class CoreTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name) / 'test.db'
        self.app = Workbench(self.path)

    def tearDown(self):
        self.tmp.cleanup()

    def test_seed_references(self):
        data = self.app.bootstrap()
        ids = {n['id'] for n in data['knowledge']}
        self.assertGreaterEqual(len(data['scenarios']), 12)
        for s in data['scenarios']:
            self.assertTrue(set(s['knowledge_ids']) <= ids)

    def test_reject_blank_and_unknown_scenario(self):
        with self.assertRaises(ValueError):
            self.app.add_case({'scenario_id': 'unknown', 'title': 'x', 'steps': 'x', 'expected': 'x'})
        with self.assertRaises(ValueError):
            self.app.add_case({'scenario_id': 'S01', 'title': ' ', 'steps': 'x'})

    def test_persistence(self):
        self.app.add_case({'scenario_id':'S01','title':'边界','steps':'输入','expected':'拒绝','risk':'边界'})
        self.assertEqual(Workbench(self.path).bootstrap()['cases'][0]['title'], '边界')

    def test_checker_is_structural(self):
        result = check_cases([{'title':'a','expected':'','risk':'边界'}, {'title':'a','expected':'ok','risk':'边界'}], ['边界','并发'])
        self.assertEqual(result['missing_expected'], ['a'])
        self.assertEqual(result['duplicate_titles'], ['a'])
        self.assertEqual(result['uncovered_risks'], ['并发'])

    def test_demo_review_requires_reason(self):
        run = self.app.run({'scenario_id':'S01','mode':'demo','model':'A'})
        self.assertEqual(run['mode'], 'demo')
        with self.assertRaises(ValueError):
            self.app.review_run(run['id'], {'decision':'accepted','reason':''})
        self.app.review_run(run['id'], {'decision':'needs_revision','reason':'缺少并发验证'})
        self.assertEqual(self.app.bootstrap()['runs'][0]['human_review']['decision'], 'needs_revision')

    def test_live_no_config_does_not_fallback(self):
        import unittest.mock
        with unittest.mock.patch.dict('os.environ', {}, clear=True):
            with self.assertRaises(ValueError):
                self.app.run({'scenario_id':'S01','mode':'live','model':'A'})
        self.assertEqual(self.app.bootstrap()['runs'], [])

    def test_cross_review_and_history(self):
        first = self.app.run({'scenario_id':'S01','mode':'demo','model':'A'})
        second = self.app.run({'scenario_id':'S01','mode':'demo','model':'B','target_run_id':first['id']},review=True)
        self.assertEqual(second['reviewed_cases'], first['cases'])
        self.assertEqual(second['target_run_id'], first['id'])
        self.assertEqual(second['model_slot'], 'B')
        self.app.review_run(second['id'], {'decision':'rejected','reason':'初审'})
        result = self.app.review_run(second['id'], {'decision':'accepted','reason':'更正依据'})
        self.assertEqual(len(result['human_review_history']),2)

    def test_transport_reset_saved_as_error(self):
        from unittest.mock import patch, MagicMock
        import http.client
        for failure in (ConnectionResetError('private detail'), http.client.IncompleteRead(b'private detail')):
            response = MagicMock()
            response.__enter__.return_value.read.side_effect = failure
            opener = MagicMock()
            opener.open.return_value = response
            with patch.dict('os.environ', {'AI_A_BASE_URL':'https://example.invalid/v1','AI_A_MODEL':'same-name','AI_A_API_KEY':'secret'},clear=True), patch('back.app.llm.clients.openai_compatible.urllib.request.build_opener',return_value=opener):
                run = self.app.run({'scenario_id':'S01','mode':'live','model':'A'})
            self.assertEqual(run['status'],'error')
            self.assertNotIn('private detail',str(run))

    def test_live_parsing_empty_and_valid_output(self):
        from unittest.mock import patch
        import json
        config = {'AI_A_BASE_URL':'https://example.invalid/v1','AI_A_MODEL':'same-name','AI_A_API_KEY':'secret'}
        with patch.dict('os.environ',config,clear=True):
            with patch.object(self.app,'completion',return_value='[]'):
                self.assertEqual(self.app.run({'scenario_id':'S01','mode':'live','model':'A'})['status'],'error')
            output = json.dumps([{'title':'7字符','steps':'提交abcdefg','expected':'拒绝','risk':'下边界'}])
            with patch.object(self.app,'completion',return_value=output):
                run = self.app.run({'scenario_id':'S01','mode':'live','model':'A'})
                self.assertEqual(run['status'],'completed')
                self.assertEqual(run['cases'][0]['expected'],'拒绝')

    def test_note_and_export(self):
        self.app.add_note({'node_id':'K01','content':'我遗漏了下边界'})
        self.assertEqual(self.app.bootstrap()['notes'][0]['content'], '我遗漏了下边界')
        self.assertNotIn('API_KEY', str(self.app.bootstrap()))

if __name__ == '__main__':
    unittest.main()
