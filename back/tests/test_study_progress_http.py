"""Progress HTTP contracts on explicit disposable SQLite and loopback port zero."""
import json
import threading
import urllib.error
import urllib.request
from contextlib import contextmanager

import pytest
from back.app.api.server import create_server, STATIC_FILES
from back.app.db.repositories.store import Store
from back.app.db.study_schema import upgrade


@contextmanager
def running(path, migrated=True):
    store = Store(path)
    if migrated:
        upgrade(store)
    server = create_server(0, store.path)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()

    def request(path, method='GET'):
        req = urllib.request.Request(
            f'http://127.0.0.1:{server.server_port}{path}', method=method,
            data=b'{}' if method == 'POST' else None,
            headers={'Content-Type': 'application/json'})
        try:
            response = urllib.request.urlopen(req)
        except urllib.error.HTTPError as error:
            response = error
        with response:
            raw = response.read()
            return response.code, json.loads(raw) if 'application/json' in response.headers.get('Content-Type', '') else raw

    try:
        yield request
    finally:
        server.shutdown()
        thread.join(5)
        server.server_close()


@pytest.fixture
def http(tmp_path):
    with running(tmp_path / 'progress.db') as request:
        yield request


def test_stats_export_success(http):
    code, stats = http('/api/study/stats')
    assert code == 200
    assert len(stats['days']) == 14
    assert stats['days'][-1]['date'] == stats['today']
    assert stats['summary']['study_event_count'] == 0
    code, exported = http('/api/study/export')
    assert code == 200
    assert exported['format_version'] == 3 and exported['journals'] == []
    assert exported['timezone'] == 'Asia/Shanghai'
    assert exported['stats'] == stats
    assert isinstance(exported['knowledge'], list)
    assert exported['submissions'] == []


@pytest.mark.parametrize('route', ['/api/study/stats', '/api/study/export'])
def test_no_query_or_post(http, route):
    for query in ('x=1', 'x=', 'x=1&x=2', 'unexpected'):
        assert http(route + '?' + query)[0] == 400
    assert http(route, 'POST')[0] == 404
    assert http(route + '/missing')[0] == 404


def test_missing_extension_generic_500(tmp_path):
    with running(tmp_path / 'unupgraded.db', migrated=False) as request:
        for route in ('/api/study/stats', '/api/study/export'):
            code, body = request(route)
            assert code == 500
            assert body == {'error': '服务内部错误，请查看本地服务状态'}


def test_static_progress_and_navigation(http):
    assert STATIC_FILES.get('/progress.html') == 'pages/progress.html'
    assert STATIC_FILES.get('/progress.js') == 'assets/js/progress.js'
    for route in ('/progress.html', '/progress.js'):
        assert http(route)[0] == 200
    for route in ('/study.html', '/practice.html'):
        assert b'href="/progress.html"' in http(route)[1]


def test_progress_page_accepts_current_export_format():
    from pathlib import Path
    script = (Path(__file__).resolve().parents[2] / 'front/assets/js/progress.js').read_text(encoding='utf-8')
    assert 'data.format_version === 3' in script
    assert "'journals'" in script and "'project_progress'" in script
