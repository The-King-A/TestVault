"""Case execution: real HTTP against a stub service, recorded honestly."""
import json
import threading
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from back.app.db import eval_schema
from back.app.db.repositories.store import Store
from back.app.services.eval_executor import ExecutorService, lookup

CASES = [{'title': '库存刚好为 1 时下单成功', 'expected': '下单成功'},
         {'title': '库存为 0 时被拒绝', 'expected': '提示库存不足'},
         {'title': '重复支付回调只入账一次', 'expected': '只入账一次'}]


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def _send(self, status, payload, kind='application/json'):
        body = payload if isinstance(payload, bytes) else json.dumps(payload, ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header('Content-Type', kind)
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path == '/ok':
            self._send(200, {'ok': True, 'items': [{'id': 1}, {'id': 2}]})
        elif self.path == '/fail':
            self._send(500, {'error': 'boom'})
        elif self.path == '/text':
            self._send(200, b'hello', 'text/plain')
        elif self.path == '/redirect':
            self.send_response(302)
            self.send_header('Location', '/ok')
            self.end_headers()
        else:
            self._send(404, {'error': 'not found'})

    def do_POST(self):
        length = int(self.headers.get('Content-Length') or 0)
        raw = self.rfile.read(length) if length else b'{}'
        try:
            payload = json.loads(raw)
        except json.JSONDecodeError:
            payload = None
        self._send(200, {'echo': payload})


@pytest.fixture(scope='module')
def sut():
    server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield f'http://127.0.0.1:{server.server_port}'
    server.shutdown()
    thread.join(5)
    server.server_close()


@pytest.fixture
def store(tmp_path):
    database = Store(tmp_path / 'eval-exec.db')
    with database.connect() as db:
        database.dialect.begin(db, write=True)
        eval_schema.upgrade(db, database.dialect.name)
    return database


def seed_run(store, status='completed', cases=None):
    run_id = uuid.uuid4().hex
    with store.connect() as db:
        store.dialect.begin(db, write=True)
        db.execute('INSERT INTO eval_runs (id,scope_kind,scope_id,scope_title,mode,generator_slot,generator_model,status,context_json,prompt_text,prompt_hash,cases_json,error,notice,duration_ms,created_at,updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)',
                   (run_id, 'scenario', 'S01', '下单', 'live', 'flash', 'flash-model', status,
                    json.dumps({'id': 'S01'}, ensure_ascii=False), '提示词', '0' * 64,
                    json.dumps({'cases': cases or CASES, 'open_questions': [], 'assumptions': []}, ensure_ascii=False),
                    None, '测试用记录', 10, '2026-12-06T00:00:00+00:00', '2026-12-06T00:00:00+00:00'))
    return run_id


def test_pass_fail_skip_and_error_are_recorded_separately(store, sut):
    run_id = seed_run(store)
    service = ExecutorService(store)
    body = service.run({'run_id': run_id, 'base_url': sut, 'cases': [
        {'case_index': 0, 'method': 'GET', 'path': '/ok', 'expect': {'status': 200, 'json': {'ok': True, 'items.1.id': 2}}},
        {'case_index': 1, 'method': 'GET', 'path': '/fail', 'expect': {'status': 200}},
        {'case_index': 2, 'method': 'GET', 'path': '/ok'},
    ]})
    statuses = [item['status'] for item in body['results']]
    assert statuses == ['pass', 'fail', 'skipped']
    assert body['summary'] == {'pass': 1, 'fail': 1, 'skipped': 1, 'error': 0}
    assert body['results'][1]['mismatched'] == [{'field': 'status', 'expected': 200, 'actual': 500}]
    assert body['results'][1]['http_status'] == 500
    assert '没有填写断言' in body['results'][2]['note']
    assert body['results'][0]['duration_ms'] >= 0
    assert '未执行' in body['notice']


def test_unreachable_target_is_an_error_not_a_pass(store):
    run_id = seed_run(store)
    body = ExecutorService(store).run({'run_id': run_id, 'base_url': 'http://127.0.0.1:9', 'timeout': 1,
                                       'cases': [{'case_index': 0, 'path': '/ok', 'expect': {'status': 200}}]})
    assert body['results'][0]['status'] == 'error'
    assert body['summary']['pass'] == 0
    assert body['results'][0]['error']


def test_body_and_json_assertions_round_trip(store, sut):
    run_id = seed_run(store)
    body = ExecutorService(store).run({'run_id': run_id, 'base_url': sut, 'cases': [
        {'case_index': 0, 'method': 'POST', 'path': '/echo', 'body': {'qty': 1},
         'expect': {'status': 200, 'json': {'echo.qty': 1}}}]})
    assert body['results'][0]['status'] == 'pass'
    assert body['results'][0]['matched'][1] == {'field': 'echo.qty', 'expected': 1, 'actual': 1}


def test_redirect_is_not_followed(store, sut):
    run_id = seed_run(store)
    body = ExecutorService(store).run({'run_id': run_id, 'base_url': sut,
                                       'cases': [{'case_index': 0, 'path': '/redirect', 'expect': {'status': 200}}]})
    assert body['results'][0]['http_status'] == 302
    assert body['results'][0]['status'] == 'fail'


def test_history_groups_by_batch(store, sut):
    run_id = seed_run(store)
    service = ExecutorService(store)
    first = service.run({'run_id': run_id, 'base_url': sut, 'cases': [{'case_index': 0, 'path': '/ok'}]})
    service.run({'run_id': run_id, 'base_url': sut, 'cases': [{'case_index': 1, 'path': '/ok'}]})
    history = service.history(run_id)
    assert len(history['batches']) == 2
    newest = history['batches'][0]
    assert newest['batch_id'] != first['batch_id']
    assert newest['base_url'] == sut
    assert newest['summary']['skipped'] == 1
    assert newest['results'][0]['case_index'] == 1


@pytest.mark.parametrize('changes, message', [
    ({'unknown': 1}, '未知字段'),
    ({'base_url': 'ftp://example.invalid'}, 'http'),
    ({'timeout': 99}, 'timeout'),
    ({'cases': []}, 'cases'),
    ({'cases': [{'case_index': 9, 'path': '/ok'}]}, 'case_index'),
    ({'cases': [{'case_index': 0, 'path': '/ok'}, {'case_index': 0, 'path': '/ok'}]}, '一次'),
    ({'cases': [{'case_index': 0, 'path': 'ok'}]}, '路径'),
    ({'cases': [{'case_index': 0, 'path': '/ok', 'expect': {'status': 99}}]}, 'status'),
    ({'cases': [{'case_index': 0, 'path': '/ok', 'expect': {'text': 'x'}}]}, 'expect'),
    ({'cases': [{'case_index': 0, 'method': 'GET', 'path': '/ok', 'body': {'a': 1}}]}, 'body'),
    ({'cases': [{'case_index': 0, 'method': 'TRACE', 'path': '/ok'}]}, 'method'),
])
def test_invalid_execution_payloads_are_refused(store, sut, changes, message):
    run_id = seed_run(store)
    payload = {'run_id': run_id, 'base_url': sut, 'cases': [{'case_index': 0, 'path': '/ok'}], **changes}
    with pytest.raises(ValueError) as caught:
        ExecutorService(store).run(payload)
    assert message in str(caught.value)


def test_only_completed_runs_can_execute(store, sut):
    run_id = seed_run(store, status='running')
    with pytest.raises(ValueError) as caught:
        ExecutorService(store).run({'run_id': run_id, 'base_url': sut,
                                    'cases': [{'case_index': 0, 'path': '/ok'}]})
    assert '已完成' in str(caught.value)


def test_unknown_run_is_a_key_error(store, sut):
    with pytest.raises(KeyError):
        ExecutorService(store).run({'run_id': 'missing', 'base_url': sut,
                                    'cases': [{'case_index': 0, 'path': '/ok'}]})


def test_missing_extension_is_reported(tmp_path):
    database = Store(tmp_path / 'bare.db')
    with pytest.raises(Exception) as caught:
        ExecutorService(database).run({'run_id': 'x', 'base_url': 'http://127.0.0.1:9', 'cases': []})
    assert 'upgrade_eval' in str(caught.value)


def test_version_one_database_upgrades_without_losing_rows(tmp_path):
    database = Store(tmp_path / 'v1.db')
    with database.connect() as db:
        database.dialect.begin(db, write=True)
        for ddl in eval_schema.SQLITE_DDL[:4]:
            db.execute(ddl)
        db.execute('INSERT INTO eval_runs (id,scope_kind,scope_id,scope_title,mode,generator_slot,generator_model,status,context_json,prompt_text,prompt_hash,cases_json,error,notice,duration_ms,created_at,updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)',
                   ('old', 'scenario', 'S01', '下单', 'live', 'flash', 'm', 'completed', '{}', 'p', '0' * 64,
                    json.dumps({'cases': CASES}), None, 'n', 0, 't', 't'))
        db.execute('INSERT INTO eval_schema_migrations(version,checksum) VALUES (1,?)', ('old',))
    with database.connect() as db:
        database.dialect.begin(db, write=True)
        assert eval_schema.extension_present(db, 'sqlite') is True
        result = eval_schema.upgrade(db, 'sqlite')
    assert result['version'] == eval_schema.VERSION
    with database.connect() as db:
        database.dialect.begin(db)
        assert db.execute('SELECT id FROM eval_runs').fetchone()['id'] == 'old'
        assert db.execute("SELECT name FROM sqlite_master WHERE name='eval_executions'").fetchone()
        assert db.execute('SELECT MAX(version) AS version FROM eval_schema_migrations').fetchone()['version'] == eval_schema.VERSION


def test_lookup_reads_nested_json():
    assert lookup({'a': {'b': [{'c': 3}]}}, 'a.b.0.c') == 3
    assert repr(lookup({'a': 1}, 'a.b')) == '<missing>'
    assert repr(lookup({}, 'x')) == '<missing>'


def _request(server, target, method='GET', body=None):
    import urllib.error
    import urllib.request
    payload = None if body is None else json.dumps(body).encode()
    request = urllib.request.Request(f'http://127.0.0.1:{server.server_port}{target}', method=method,
                                     data=payload, headers={'Content-Type': 'application/json'})
    try:
        response = urllib.request.urlopen(request)
    except urllib.error.HTTPError as error:
        response = error
    with response:
        return response.code, json.loads(response.read())


def test_http_round_trip_records_execution(store, sut):
    from back.app.api.server import create_server
    run_id = seed_run(store)
    server = create_server(0, store.path)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        code, body = _request(server, '/api/eval/executions', 'POST', {
            'run_id': run_id, 'base_url': sut,
            'cases': [{'case_index': 0, 'path': '/ok', 'expect': {'status': 200}}]})
        assert code == 200 and body['summary']['pass'] == 1
        code, listing = _request(server, '/api/eval/executions?run_id=' + run_id)
        assert code == 200 and len(listing['batches']) == 1
        assert listing['batches'][0]['results'][0]['case_index'] == 0
        code, refused = _request(server, '/api/eval/executions?other=1')
        assert code == 400 and 'run_id' in refused['error']
        code, missing = _request(server, '/api/eval/executions', 'POST', {
            'run_id': 'missing', 'base_url': sut, 'cases': [{'case_index': 0, 'path': '/ok'}]})
        assert code == 404
    finally:
        server.shutdown()
        thread.join(5)
        server.server_close()
