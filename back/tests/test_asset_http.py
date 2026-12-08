"""Real loopback HTTP integration; every server uses a disposable database."""
import json
import sqlite3
import threading
import urllib.error
import urllib.request
from unittest.mock import patch

import pytest

from back.app.api.server import create_server


@pytest.fixture
def http(tmp_path):
    database = tmp_path / 'http.db'
    server = create_server(0, database)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base = f'http://127.0.0.1:{server.server_port}'

    def request(path, data=None, origin=None, raw=None, content_type='application/json'):
        headers = {'Content-Type': content_type}
        if origin:
            headers['Origin'] = origin
        body = raw if raw is not None else (json.dumps(data).encode() if data is not None else None)
        req = urllib.request.Request(base + path, data=body, headers=headers)
        try:
            response = urllib.request.urlopen(req)
        except urllib.error.HTTPError as exc:
            response = exc
        with response:
            payload = response.read()
            if response.headers.get('Content-Type', '').startswith('application/json'):
                payload = json.loads(payload)
            return response.code, payload, response.headers

    request.base = base
    request.database = database
    yield request
    server.shutdown()
    thread.join()
    server.server_close()


def create(http, kind, data):
    code, result, _ = http('/api/assets/' + kind, data)
    assert code == 201, result
    return result


def chain(http):
    document = create(http, 'documents', {'title':'Policy', 'content':'Original', 'document_version':'2026'})
    clause = create(http, 'clauses', {'document_id':document['id'], 'clause_number':'1', 'title':'Rule', 'content':'Must validate'})
    knowledge = create(http, 'knowledge', {'title':'Boundary', 'summary':'Check edges', 'clause_ids':[clause['id']], 'related_ids':['K01']})
    scenario = create(http, 'scenarios', {'title':'Flow', 'domain':'web', 'difficulty':'basic', 'requirement':'Validate input', 'knowledge_ids':[knowledge['id']], 'clause_ids':[clause['id']], 'risks':['Wrong input']})
    case = create(http, 'cases', {'scenario_id':scenario['id'], 'title':'Boundary input', 'steps':'Submit', 'expected':'Rejected', 'knowledge_ids':[knowledge['id']], 'clause_ids':[clause['id']], 'risk_ids':[scenario['risk_items'][0]['id']]})
    return document, clause, knowledge, scenario, case


def test_crud_links_archive_restore_and_conflict(http):
    document, clause, knowledge, scenario, case = chain(http)
    for kind, item in zip(('documents','clauses','knowledge','scenarios','cases'), (document,clause,knowledge,scenario,case)):
        assert http(f'/api/assets/{kind}/{item["id"]}')[1] == item
        code, edited, _ = http(f'/api/assets/{kind}/{item["id"]}', {'expected_version':1, 'title':'Edited'})
        assert code == 200
        assert edited['version'] == 2
        code, _, _ = http(f'/api/assets/{kind}/{item["id"]}', {'expected_version':1, 'title':'Lost write'})
        assert code == 409
        assert http(f'/api/assets/{kind}/{item["id"]}')[1] == edited
        code, archived, _ = http(f'/api/assets/{kind}/{item["id"]}', {'expected_version':2, 'status':'archived'})
        assert code == 200
        assert item['id'] not in [x['id'] for x in http(f'/api/assets/{kind}')[1]]
        assert archived in http(f'/api/assets/{kind}?include_archived=1')[1]
        assert http(f'/api/assets/{kind}/{item["id"]}')[1]['status'] == 'archived'
        code, restored, _ = http(f'/api/assets/{kind}/{item["id"]}', {'expected_version':3, 'status':'active'})
        assert code == 200 and restored['version'] == 4
        revisions = http(f'/api/assets/{kind}/{item["id"]}/revisions')[1]
        assert [r['version'] for r in revisions] == [1,2,3,4]
        assert revisions[0]['body'] == item
    assert http('/api/assets/cases/' + case['id'])[1]['risk_ids'] == case['risk_ids']


def test_run_snapshot_review_and_adoption(http):
    document, clause, knowledge, scenario, case = chain(http)
    # Newly authored scenarios have no Demo samples; use the seeded Demo scenario
    # with real newly linked context rather than inventing candidate evidence.
    assert http('/api/assets/scenarios/S01', {'expected_version':1, 'knowledge_ids':[knowledge['id']], 'clause_ids':[clause['id']]})[0] == 200
    code, run, _ = http('/api/runs', {'scenario_id':'S01', 'mode':'demo', 'model':'A'})
    assert code == 201 and run['status'] == 'completed'
    code, adopted, _ = http('/api/runs/' + run['id'] + '/adopt', {'index':0})
    assert code == 201
    assert adopted['source_run_id'] == run['id'] and adopted['source'] == 'ai_adopted'
    assert adopted['provenance']['mode'] == 'demo'
    for decision in ('needs_revision','accepted'):
        assert http('/api/runs/' + run['id'] + '/review', {'decision':decision, 'reason':'Human checked'})[0] == 201
    assert http('/api/assets/clauses/' + clause['id'], {'expected_version':1, 'content':'Changed now'})[0] == 200
    detail = http('/api/runs/' + run['id'])[1]
    assert detail['snapshot'] == run['snapshot']
    assert len(detail['human_review_history']) == 2
    assert detail['human_review']['decision'] == 'accepted'
    for index in (-1, True, '0', 10000):
        assert http('/api/runs/' + run['id'] + '/adopt', {'index':index})[0] == 400


def test_complete_export_includes_archived_tables_and_forensic_payload(http):
    document, clause, knowledge, scenario, case = chain(http)
    _, run, _ = http('/api/runs', {'scenario_id':'S01', 'mode':'demo', 'model':'A'})
    http('/api/runs/' + run['id'] + '/review', {'decision':'accepted','reason':'Checked'})
    http('/api/notes', {'content':'Evidence note', 'knowledge_ids':[knowledge['id']], 'scenario_ids':[scenario['id']], 'case_ids':[case['id']]})
    http('/api/assets/documents/' + document['id'], {'expected_version':1, 'status':'archived'})
    with sqlite3.connect(http.database) as db:
        db.execute('UPDATE run_snapshots SET legacy_source_json=? WHERE run_id=?', (json.dumps({'forensic':'preserved'}), run['id']))
        # Old installations retain this read-only migration source table.
        db.execute('CREATE TABLE records (id TEXT PRIMARY KEY, kind TEXT, body TEXT)')
        db.execute('INSERT INTO records VALUES (?,?,?)', ('legacy-evidence','run','{"forensic":"original"}'))
    with patch.dict('os.environ', {'AI_A_API_KEY':'NEVER_EXPORT_CONFIG_SECRET'}):
        code, exported, headers = http('/api/export')
    assert code == 200 and 'attachment' in headers['Content-Disposition']
    assert {'knowledge','scenarios','cases','runs','notes','models','summary','schema_version','assets','revisions','tables'} <= exported.keys()
    assert next(d for d in exported['assets']['documents'] if d['id'] == document['id'])['status'] == 'archived'
    assert any(r['asset_id'] == document['id'] and r['version'] == 2 for r in exported['revisions'])
    required = {'knowledge_nodes','knowledge_relations','documents','clauses','knowledge_clause_links','scenarios','scenario_knowledge_links','scenario_clause_links','scenario_risks','scenario_samples','test_cases','case_knowledge_links','case_clause_links','case_risk_links','notes','note_knowledge_links','note_scenario_links','note_case_links','ai_runs','run_snapshots','human_reviews','asset_revisions','schema_migrations','seed_imports'}
    assert required <= exported['tables'].keys()
    with sqlite3.connect(http.database) as db:
        for table in required:
            assert len(exported['tables'][table]) == db.execute('SELECT COUNT(*) FROM ' + table).fetchone()[0]
    snap = next(s for s in exported['tables']['run_snapshots'] if s['run_id'] == run['id'])
    assert json.loads(snap['legacy_source_json']) == {'forensic':'preserved'}
    assert exported['tables']['records'] == [{'id':'legacy-evidence','kind':'run','body':'{"forensic":"original"}'}]
    assert 'NEVER_EXPORT_CONFIG_SECRET' not in json.dumps(exported)
    assert 'API_KEY' not in json.dumps(exported)


@pytest.mark.parametrize('path', ['/api/assets/bogus','/api/assets/documents/missing','/api/assets/documents/missing/revisions','/api/assets/documents/x/extra','/api/assets/documents/','/api/assets/documents/x/revisions/extra','/api/runs/missing','/api/runs/','/api/runs//review','/api/runs/x/extra','/api/assets/knowledge%3BDROP'])
def test_unknown_get_routes_and_ids(http, path):
    assert http(path)[0] == 404


@pytest.mark.parametrize('path', ['/api/assets/bogus','/api/assets/documents/missing','/api/runs/missing/adopt','/api/runs/missing/review','/api/assets/documents/x/extra'])
def test_unknown_post_routes_and_ids(http, path):
    assert http(path, {'expected_version':1,'index':0})[0] == 404


def test_rejected_body_drain_is_bounded():
    from back.app.api.server import make_handler
    from types import SimpleNamespace
    handler=object.__new__(make_handler(SimpleNamespace(store=None)))
    drain=getattr(handler,'discard_rejected_body',None)
    assert callable(drain), 'rejected oversized uploads need bounded draining before response'
    class Connection:
        timeout=None
        def gettimeout(self): return self.timeout
        def settimeout(self,value): self.timeout=value
    class Body:
        count=0
        def read1(self,size): self.count+=size; return b'x'*size
    handler.connection=Connection(); handler.rfile=Body()
    drain(10**12)
    assert handler.rfile.count<=1_065_536
    assert handler.connection.timeout is None


def test_huge_declared_body_short_upload_does_not_hang(http):
    import socket
    import time
    from urllib.parse import urlsplit
    # HTTP fixture owns a temp SQLite DB and exposes its raw transport URL.
    address=urlsplit(http.base)
    with socket.create_connection((address.hostname,address.port),timeout=2) as connection:
        started=time.monotonic()
        connection.sendall(b'POST /api/assets/documents HTTP/1.0\r\nHost: localhost\r\nContent-Type: application/json\r\nContent-Length: 999999999999\r\n\r\nx')
        response=connection.recv(65536)
        assert b'400' in response
        assert time.monotonic()-started<2


def test_oversized_requests_receive_json_rejection_repeatedly(http):
    for _ in range(12):
        code,body,headers=http('/api/assets/documents',raw=b'x'*1_000_001)
        assert code==400 and 'error' in body
        assert headers['X-Content-Type-Options']=='nosniff'


def test_validation_origin_and_security_headers(http):
    for payload in ({}, {'title':'x','content':'y','unexpected':1}, {'title':{},'content':'y'}):
        assert http('/api/assets/documents', payload)[0] == 400
    assert http('/api/assets/clauses', {'document_id':'absent','clause_number':'1','title':'x','content':'y'})[0] == 400
    assert http('/api/assets/documents?include_archived=bad')[0] == 400
    assert http('/api/assets/documents', [])[0] == 400
    assert http('/api/assets/documents', raw=b'{')[0] == 400
    assert http('/api/assets/documents', raw=b'x' * 1_000_001)[0] == 400
    assert http('/api/assets/documents', {}, content_type='text/plain')[0] == 415
    for path in ('/api/assets/documents','/api/assets/documents/x','/api/runs/x/adopt'):
        assert http(path, {}, origin='http://evil.example')[0] == 403
    for path in ('/../server.py','/web/assets.html','/assets.html/extra','/data/workbench.db','/api/backup','/api/restore'):
        assert http(path)[0] == 404
    _, _, headers = http('/api/bootstrap')
    assert headers['X-Content-Type-Options'] == 'nosniff'
    assert "script-src 'self'" in headers['Content-Security-Policy']


def test_sql_errors_safe_for_get_and_post(http):
    with patch('back.app.db.repositories.store.Store.bootstrap', side_effect=sqlite3.OperationalError('SELECT private SQL SECRET')):
        code, body, _ = http('/api/bootstrap')
        assert code == 500 and 'SECRET' not in json.dumps(body)
    with patch('back.app.services.assets.AssetService.list', side_effect=sqlite3.OperationalError('SELECT private SQL SECRET')):
        code, body, _ = http('/api/assets/documents')
        assert code == 500 and 'SECRET' not in json.dumps(body)
    with patch('back.app.services.assets.AssetService.create', side_effect=sqlite3.OperationalError('SELECT private SQL SECRET')):
        code, body, _ = http('/api/assets/documents', {'title':'x','content':'y'})
        assert code == 500 and 'SECRET' not in json.dumps(body)


def test_exact_future_static_whitelist(http, tmp_path):
    import back.app.api.server as server
    front = tmp_path / 'front'
    for filename in (*server.STATIC_FILES.values(), 'secret.txt'):
        target = front / filename
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text('fixture', encoding='utf-8')
    with patch.object(server, 'FRONT_ROOT', front):
        for filename in ('assets.html','assets.js','assets.css'):
            assert http('/' + filename)[0] == 200
        assert http('/secret.txt')[0] == 404
