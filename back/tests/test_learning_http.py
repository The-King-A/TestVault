"""Loopback HTTP, explicitly migrated disposable SQLite; never production."""
import json
import threading
import urllib.error
import urllib.request
from unittest.mock import patch

import pytest

from back.app.api.server import create_server
from back.app.db.repositories.store import Store
from back.tests.test_learning import payload


@pytest.fixture
def http(tmp_path):
    from back.app.db.learning_schema import upgrade_sqlite
    from back.app.services.learning import LearningService
    path = tmp_path/'http.db'
    store = Store(path)
    upgrade_sqlite(store)
    server = create_server(0, path)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    def request(route, data=None):
        req = urllib.request.Request(f'http://127.0.0.1:{server.server_port}'+route, data=None if data is None else json.dumps(data).encode(), headers={'Content-Type':'application/json'})
        try: response = urllib.request.urlopen(req)
        except urllib.error.HTTPError as exc: response = exc
        with response: return response.code, json.loads(response.read())
    request.service = LearningService(store)
    yield request
    server.shutdown()
    thread.join()
    server.server_close()


def test_learning_static_routes_are_explicit_and_compatible():
    from back.app.api.server import STATIC_FILES
    assert STATIC_FILES['/'] == STATIC_FILES['/study.html'] == 'pages/study.html'
    assert STATIC_FILES['/learning.html'] == 'pages/learning.html'
    assert '/workbench.html' not in STATIC_FILES
    assert STATIC_FILES['/tutorial.html'] == 'pages/tutorial.html'
    assert STATIC_FILES['/learning.js'] == 'assets/js/learning.js'
    assert STATIC_FILES['/learning.css'] == 'assets/css/learning.css'
    assert STATIC_FILES['/assets.html'] == 'pages/assets.html'


def test_learning_get_write_errors_and_export(http):
    code, initial = http('/api/learning')
    assert code == 200 and set(initial) == {'catalog','progress','plan','today'}
    data = payload(http.service, submit=True)
    code, saved = http('/api/learning/tasks/T01', data)
    assert code == 200 and saved['version'] == 1
    assert http('/api/learning/tasks/T01', data)[0] == 409
    assert http('/api/learning/tasks/missing', data)[0] == 404
    assert http('/api/learning/tasks/T01', {'expected_version':True})[0] == 400
    assert http('/api/learning/plan', {'expected_version':0,'task_ids':[]})[0] == 200
    assert http('/api/learning/plan', {'expected_version':0,'task_ids':[]})[0] == 409
    assert http('/api/learning')[1]['progress']['T01'] == saved
    exported = http('/api/export')[1]['tables']
    assert set(('learning_progress','learning_plans','learning_schema_migrations')) <= set(exported)
    assert json.loads(exported['learning_progress'][0]['body_json']) == saved
    assert http('/api/bootstrap')[0] == 200


def test_learning_internal_errors_are_safe(http):
    from back.app.services.learning import LearningService
    with patch.object(LearningService, 'bootstrap', side_effect=RuntimeError('sensitive-driver-canary')):
        code, result = http('/api/learning')
    assert code == 500 and 'canary' not in json.dumps(result)


def test_learning_unavailable_has_clear_safe_upgrade_message(http):
    from back.app.services.learning import LearningService, LearningUnavailableError
    with patch.object(LearningService, 'bootstrap', side_effect=LearningUnavailableError()):
        code, result = http('/api/learning')
    assert code == 500 and 'upgrade_learning' in result['error']


def test_base_only_remains_usable_without_implicit_extension(tmp_path):
    from back.app.services.workbench import Workbench
    from back.app.api.server import export_data
    from back.app.services.learning import LearningService
    from back.app.db.learning_schema import extension_present
    app = Workbench(tmp_path/'base.db')
    assert 'learning_progress' not in export_data(app)['tables']
    with pytest.raises(RuntimeError, match='explicit'):
        LearningService(app.store).bootstrap()
    with app.store.connect() as db: assert not extension_present(db, 'sqlite')
