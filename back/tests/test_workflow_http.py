"""Random-port HTTP workflow integration; explicit temporary SQLite only."""
import http.client
import json
import threading
from http.server import ThreadingHTTPServer

import pytest

from back.app.api.server import make_handler
from back.app.services.workbench import Workbench


@pytest.fixture
def endpoint(tmp_path):
    app = Workbench(tmp_path / 'http-workflow.db')
    server = ThreadingHTTPServer(('127.0.0.1', 0), make_handler(app))
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    def request(path='/api/workflow/run', data=None, headers=None, raw=None):
        connection = http.client.HTTPConnection('127.0.0.1', server.server_port, timeout=5)
        body = raw if raw is not None else json.dumps(data if data is not None else {'scenario_id':'S01','mode':'demo','generator':'A'})
        connection.request('POST', path, body=body, headers={'Content-Type':'application/json', **(headers or {})})
        response = connection.getresponse()
        result = response.status, json.loads(response.read())
        connection.close()
        return result
    yield app, request
    server.shutdown()
    thread.join()
    server.server_close()


def test_demo_returns_200_and_old_routes_unchanged(endpoint):
    app, request = endpoint
    status, result = request()
    assert status == 200
    assert result['status'] == 'completed'
    rid = result['generation']['id']
    assert request('/api/runs/'+rid+'/review', {'decision':'accepted','reason':'人工检查'})[0] == 201
    assert request('/api/runs', {'scenario_id':'S01','mode':'demo','model':'A'})[0] == 201
    assert request('/api/review', {'scenario_id':'S01','mode':'demo','model':'B','target_run_id':rid})[0] == 201


@pytest.mark.parametrize('path,data,headers,raw,expected', [
    ('/api/workflow/run?x=1', None, None, None, 400),
    ('/api/workflow/run', {'scenario_id':'S01','mode':'demo','generator':'A','target_run_id':'fake'}, None, None, 400),
    ('/api/workflow/run', None, {'Origin':'http://evil.invalid'}, None, 403),
    ('/api/workflow/run', None, {'Content-Type':'text/plain'}, None, 415),
    ('/api/workflow/run', None, None, '[]', 400),
    ('/api/workflow/run', None, None, '{', 400),
    ('/api/workflow/run', None, None, 'x'*1_000_001, 400),
])
def test_existing_http_gates_and_query_rejection(endpoint, path, data, headers, raw, expected):
    app, request = endpoint
    assert request(path, data, headers, raw)[0] == expected
    assert app.records('run') == []


@pytest.mark.parametrize('stage', [1, 2])
@pytest.mark.parametrize('error_type', [ValueError, RuntimeError])
def test_persistence_returns_generic_500_without_claimed_success(endpoint, monkeypatch, stage, error_type):
    app, request = endpoint
    save = app.store.save
    count = []
    def failure(kind, data):
        count.append(kind)
        if len(count) == stage:
            raise error_type('SENTINEL_STORE')
        return save(kind, data)
    monkeypatch.setattr(app.store, 'save', failure)
    assert request() == (500, {'error':'服务内部错误，请查看本地服务状态'})
    assert len(app.records('run')) == stage-1


@pytest.mark.parametrize('error_type', [ValueError, TypeError, RuntimeError])
@pytest.mark.parametrize('path,payload', [('/api/workflow/run', {'scenario_id':'S01','mode':'live','generator':'A'}),
                                          ('/api/runs', {'scenario_id':'S01','mode':'live','model':'A'})])
def test_preflight_config_error_is_fixed_400(endpoint, monkeypatch, error_type, path, payload):
    app, request = endpoint
    monkeypatch.setattr(app, 'config', lambda slot: (_ for _ in ()).throw(error_type('SENTINEL_CONFIG')))
    status, body = request(path, payload)
    assert status == 400
    assert 'SENTINEL_CONFIG' not in json.dumps(body)
    assert app.records('run') == []


def test_failed_actual_stage_returns_200(endpoint, monkeypatch):
    app, request = endpoint
    monkeypatch.setattr(app, 'config', lambda slot: {'MODEL':'fake','BASE_URL':'https://example.invalid','API_KEY':'fake'})
    monkeypatch.setattr(app, 'completion', lambda *args: (_ for _ in ()).throw(ValueError('SENTINEL_TRANSPORT')))
    status, body = request(data={'scenario_id':'S01','mode':'live','generator':'A'})
    assert status == 200
    assert body['status'] == 'generation_failed'
    assert body['review'] is None
    assert 'SENTINEL_TRANSPORT' not in json.dumps(body)
