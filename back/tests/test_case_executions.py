"""Manual execution log: the learner records what actually happened when running a case.

Uses disposable SQLite on port zero; never touches environment settings or a real
provider. These entries must never change a case's AI review or its score.
"""
import json
import threading
import urllib.error
import urllib.request

import pytest

from back.app.api.server import create_server
from back.app.db.repositories.store import Store
from back.app.services.case_executions import CaseExecutionService, CaseExecutionUnavailableError


@pytest.fixture
def http(tmp_path):
    from back.app.db.learning_schema import upgrade_sqlite
    from back.app.db.study_schema import upgrade
    store = Store(tmp_path / 'executions.db')
    upgrade_sqlite(store)
    upgrade(store)
    server = create_server(0, store.path)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()

    def request(path, data=None):
        req = urllib.request.Request(
            f'http://127.0.0.1:{server.server_port}' + path,
            data=None if data is None else json.dumps(data).encode(),
            headers={'Content-Type': 'application/json'})
        try:
            response = urllib.request.urlopen(req)
        except urllib.error.HTTPError as error:
            response = error
        with response:
            return response.code, json.loads(response.read())

    yield request
    server.shutdown()
    thread.join()
    server.server_close()


def make_case(request, title='库存为 0 时下单被拒绝'):
    code, scenario = request('/api/assets/scenarios', {
        'title': '登录密码边界', 'domain': '认证', 'difficulty': '中等',
        'requirement': '密码 8 到 20 位'})
    assert code == 201
    code, case = request('/api/assets/cases', {
        'scenario_id': scenario['id'], 'title': title, 'precondition': '库存为 0',
        'steps': '提交订单', 'expected': 'HTTP 400', 'risk_note': '漏测会超卖'})
    assert code == 201
    return case['id']


def entry(**changes):
    base = {'result': 'passed', 'executed_on': '2026-12-07', 'environment': '本地 SQLite',
            'actual': '返回 400，错误码 STOCK_EMPTY，订单表无新行',
            'evidence': '截图 exec-01.png；日志 12:31:07 POST /orders 400'}
    base.update(changes)
    return base


def test_a_hand_run_is_stored_and_listed(http):
    case_id = make_case(http)
    code, created = http(f'/api/cases/{case_id}/executions', entry())
    assert code == 201
    assert created['result'] == 'passed'
    assert created['result_label'] == '通过'
    assert created['executed_on'] == '2026-12-07'
    code, listed = http(f'/api/cases/{case_id}/executions')
    assert code == 200
    assert listed['case_title'] == '库存为 0 时下单被拒绝'
    assert [item['actual'] for item in listed['entries']] == ['返回 400，错误码 STOCK_EMPTY，订单表无新行']
    assert listed['summary']['total'] == 1
    assert listed['summary']['last_result'] == 'passed'


def test_a_case_without_runs_is_empty_not_an_error(http):
    case_id = make_case(http)
    code, listed = http(f'/api/cases/{case_id}/executions')
    assert code == 200
    assert listed['entries'] == []
    assert listed['summary'] == {'total': 0, 'passed': 0, 'failed': 0, 'blocked': 0,
                                 'last_result': '', 'last_executed_on': ''}


def test_runs_are_ordered_newest_first_and_counted(http):
    case_id = make_case(http)
    assert http(f'/api/cases/{case_id}/executions', entry(executed_on='2026-12-05', result='failed'))[0] == 201
    assert http(f'/api/cases/{case_id}/executions', entry(executed_on='2026-12-07', result='passed'))[0] == 201
    assert http(f'/api/cases/{case_id}/executions', entry(executed_on='2026-12-07', result='blocked'))[0] == 201
    _, listed = http(f'/api/cases/{case_id}/executions')
    assert [item['executed_on'] for item in listed['entries']] == ['2026-12-07', '2026-12-07', '2026-12-05']
    assert listed['summary']['total'] == 3
    assert listed['summary']['passed'] == listed['summary']['failed'] == listed['summary']['blocked'] == 1
    assert listed['summary']['last_result'] == 'blocked'


@pytest.mark.parametrize('changes', [
    {'result': 'ok'}, {'result': ''}, {'executed_on': '2026-13-01'}, {'executed_on': '2999-01-01'},
    {'actual': '   '}, {'evidence': 'x' * 4001}, {'environment': 'x' * 121}, {'extra': 'nope'},
])
def test_bad_entries_are_refused_without_writing(http, changes):
    case_id = make_case(http)
    payload = entry(**changes)
    if 'extra' in payload:
        payload['extra'] = 'nope'
    code, body = http(f'/api/cases/{case_id}/executions', payload)
    assert code == 400
    assert isinstance(body['error'], str) and body['error']
    _, listed = http(f'/api/cases/{case_id}/executions')
    assert listed['summary']['total'] == 0


def test_unknown_case_is_a_404_for_both_methods(http):
    assert http('/api/cases/does-not-exist/executions')[0] == 404
    assert http('/api/cases/does-not-exist/executions', entry())[0] == 404


def test_a_hand_run_does_not_touch_the_case_itself(http):
    case_id = make_case(http)
    _, before = http(f'/api/assets/cases/{case_id}')
    http(f'/api/cases/{case_id}/executions', entry(result='failed'))
    _, after = http(f'/api/assets/cases/{case_id}')
    assert after['version'] == before['version']
    assert after['title'] == before['title'] == '库存为 0 时下单被拒绝'


def test_the_log_refuses_to_guess_when_the_extension_is_missing(tmp_path):
    from back.app.db.learning_schema import upgrade_sqlite
    store = Store(tmp_path / 'no-study.db')
    upgrade_sqlite(store)
    service = CaseExecutionService(store)
    with pytest.raises(CaseExecutionUnavailableError):
        service.list('anything')
