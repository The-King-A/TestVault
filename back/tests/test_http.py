import json
import tempfile
import threading
import unittest
import urllib.request
import urllib.error
from pathlib import Path
from back.app.api.server import create_server


class HttpTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.server = create_server(0, Path(self.tmp.name)/'http.db')
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.url = f'http://127.0.0.1:{self.server.server_port}'

    def tearDown(self):
        self.server.shutdown()
        self.thread.join()
        self.server.server_close()
        self.tmp.cleanup()

    def request(self, path, data=None, origin=None):
        headers = {'Content-Type':'application/json'}
        if origin:
            headers['Origin']=origin
        req = urllib.request.Request(self.url+path, data=json.dumps(data).encode() if data is not None else None, headers=headers)
        try:
            with urllib.request.urlopen(req) as res:
                return res.status, json.loads(res.read())
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read())

    def test_case_run_review_export(self):
        status, seed = self.request('/api/bootstrap')
        self.assertEqual(status,200)
        self.assertEqual(len(seed['scenarios']),12)
        status, case = self.request('/api/cases', {'scenario_id':'S01','title':'7字符密码','steps':'提交7个字符','expected':'拒绝并无会话'})
        self.assertEqual(status,201)
        status, run = self.request('/api/runs', {'scenario_id':'S01','mode':'demo','model':'A'})
        self.assertEqual(run['status'],'completed')
        status, reviewed = self.request('/api/runs/'+run['id']+'/review', {'decision':'needs_revision','reason':'补充具体断言'})
        self.assertEqual(status,201)
        status, export = self.request('/api/export')
        self.assertEqual(export['cases'][0]['id'], case['id'])
        self.assertEqual(export['runs'][0]['human_review']['reason'],'补充具体断言')

    def test_bad_payload_and_cross_origin(self):
        self.assertEqual(self.request('/api/cases',[])[0],400)
        self.assertEqual(self.request('/api/cases',{},'http://evil.example')[0],403)
        self.assertEqual(self.request('/api/does-not-exist',{})[0],404)
        self.assertEqual(self.request('/../core.py')[0],404)

    def test_live_failure_saved_without_demo(self):
        from unittest.mock import patch
        with patch.dict('os.environ',{'AI_A_BASE_URL':'http://127.0.0.1:1/v1','AI_A_MODEL':'local-test','AI_A_API_KEY':'test-secret'},clear=True):
            status, run = self.request('/api/runs',{'scenario_id':'S01','mode':'live','model':'A'})
        self.assertEqual(status,201)
        self.assertEqual(run['status'],'error')
        self.assertEqual(run['cases'],[])
        self.assertNotIn('test-secret',json.dumps(run))
        self.assertEqual(self.request('/api/export')[1]['runs'][0]['status'],'error')

if __name__ == '__main__':
    unittest.main()
