"""Eval HTTP contracts on explicit disposable SQLite and loopback port zero."""
import json
import os
import threading
import urllib.error
import urllib.request
from contextlib import contextmanager

import pytest

from back.app.api.server import create_server
from back.app.db import eval_schema
from back.app.db.repositories.store import Store

MODELS = {'slots': [
    {'id': 'flash', 'label': '桩生成', 'base_url': 'https://example.invalid/v1', 'model': 'flash-model',
     'api_key': 'secret-flash', 'temperature': 0.2, 'max_tokens': 8000, 'timeout': 30},
    {'id': 'pro', 'label': '桩评审', 'base_url': 'https://example.invalid/v1', 'model': 'pro-model',
     'api_key': 'secret-pro', 'temperature': 0.1, 'max_tokens': 16000, 'timeout': 30},
]}

CASES = [{'title': '库存刚好为 1 时下单成功', 'type': 'boundary', 'priority': 'P0',
          'precondition': '库存 1', 'steps': ['下单'], 'data': '库存 1',
          'expected': '下单成功', 'risk': '下边界', 'trace': '需求'},
         {'title': '库存为 0 时被拒绝', 'type': 'exception', 'priority': 'P0',
          'precondition': '库存 0', 'steps': ['下单'], 'data': '库存 0',
          'expected': '提示库存不足', 'risk': '无效输入', 'trace': '需求'}]


def generation_text():
    return json.dumps({'cases': CASES, 'open_questions': ['库存是否与订单同事务？'],
                       'assumptions': ['同步调用']}, ensure_ascii=False)


def review_text():
    judged = [{'index': index,
               'scores': {'executable': 3, 'verifiable': 3, 'coverage': 1 if index == 0 else 4,
                          'independence': 3, 'clarity': 3, 'traceable': 3},
               'evidence': {name: '引用原文：并发两次下单后库存为 0'
                            for name in ('executable', 'verifiable', 'coverage',
                                         'independence', 'clarity', 'traceable')},
               'defects': [{'severity': 'major', 'where': '第 2 步',
                            'problem': '缺少并发校验', 'fix': '补并发步骤'}] if index == 0 else [],
               'rewrite': '补充并发步骤' if index == 0 else ''}
              for index in range(len(CASES))]
    return json.dumps({'verdict': 'reject', 'overall_note': '整体可执行', 'cases': judged}, ensure_ascii=False)


def refine_text():
    case = dict(CASES[0])
    case['title'] = '库存为 1 且并发下单只成功一次'
    case['steps'] = ['库存置 1', '并发两次下单']
    return json.dumps({'case': case, 'changes': '补并发', 'reason': '覆盖缺口'}, ensure_ascii=False)


def fake(slot, messages, json_mode=None, **kwargs):
    text = messages[0]['content']
    if '待评审用例' in text:
        reply = review_text()
    elif '原用例（第' in text:
        reply = refine_text()
    else:
        reply = generation_text()
    return {'text': reply, 'model': slot['model'], 'usage': {}, 'duration_ms': 1, 'host': 'fake'}


@contextmanager
def running(path):
    server = create_server(0, path)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()

    def request(target, method='GET', body=None):
        payload = None if body is None else json.dumps(body).encode()
        req = urllib.request.Request(f'http://127.0.0.1:{server.server_port}{target}', method=method,
                                     data=payload, headers={'Content-Type': 'application/json'})
        try:
            response = urllib.request.urlopen(req)
        except urllib.error.HTTPError as error:
            response = error
        with response:
            raw = response.read()
            return response.code, json.loads(raw)

    try:
        yield request
    finally:
        server.shutdown()
        thread.join(5)
        server.server_close()


@pytest.fixture
def http(tmp_path, monkeypatch):
    config = tmp_path / 'models.json'
    config.write_text(json.dumps(MODELS), encoding='utf-8')
    monkeypatch.setenv('AI_MODELS_FILE', str(config))
    store = Store(tmp_path / 'eval-http.db')
    with store.connect() as db:
        store.dialect.begin(db, write=True)
        eval_schema.upgrade(db, store.dialect.name)
    from back.app.api import eval_http
    monkeypatch.setattr(eval_http, 'EvalService', lambda store_: _service(store_))
    with running(store.path) as request:
        yield request


def _service(store):
    from back.app.services.eval_workflow import EvalService
    return EvalService(store, completer=fake, synchronous=True)


PAYLOAD = {'scope_kind': 'scenario', 'scope_id': 'S01', 'generator': 'flash',
           'judges': ['pro'], 'count': 6}


def test_models_hide_credentials_and_explain_the_limits(http):
    code, body = http('/api/eval/models')
    assert code == 200
    assert [slot['id'] for slot in body['slots']] == ['flash', 'pro']
    assert '不是准确率' in body['notice']
    assert 'secret' not in json.dumps(body, ensure_ascii=False)


def test_run_listing_starts_empty(http):
    code, body = http('/api/eval/runs')
    assert code == 200
    assert body['runs'] == []


def test_unknown_run_is_not_found(http):
    code, body = http('/api/eval/runs/missing')
    assert code == 404
    assert body['error'] == '路径不存在'


def test_creating_a_run_returns_a_scored_record(http):
    code, body = http('/api/eval/runs', 'POST', PAYLOAD)
    assert code == 202
    assert body['status'] == 'completed'
    assert body['generator_slot'] == 'flash'
    assert body['aggregate']['judge_count'] == 1
    assert body['aggregate']['cases'][0]['disagreement'] is True
    assert body['suggestions'], '分歧应产生改写建议'
    code, again = http('/api/eval/runs')
    assert code == 200 and len(again['runs']) == 1


@pytest.mark.parametrize('changes', [
    {'scope_kind': 'nope'},
    {'judges': []},
    {'judges': ['pro', 'pro']},
    {'generator': 'pro', 'judges': ['pro']},
    {'count': 99},
    {'unknown': 1},
])
def test_invalid_payloads_are_refused_with_chinese_messages(http, changes):
    code, body = http('/api/eval/runs', 'POST', {**PAYLOAD, **changes})
    assert code == 400
    assert any('\u4e00' <= char <= '\u9fff' for char in body['error'])


def test_unknown_scope_is_refused_with_a_chinese_message(http):
    code, body = http('/api/eval/runs', 'POST', {**PAYLOAD, 'scope_id': 'S99'})
    assert code == 400
    assert '场景' in body['error']


def test_accept_writes_a_case_with_provenance(http):
    _, record = http('/api/eval/runs', 'POST', PAYLOAD)
    suggestion = record['suggestions'][0]
    code, body = http(f"/api/eval/suggestions/{suggestion['id']}/accept", 'POST', {'note': '人工确认'})
    assert code == 200
    assert body['status'] == 'accepted'
    assert body['case']['source'] == 'ai_adopted'
    _, detail = http(f"/api/eval/runs/{record['id']}")
    assert detail['suggestions'][0]['status'] == 'accepted'
    assert detail['suggestions'][0]['adopted_case_id'] == body['case']['id']


def test_reject_is_one_shot(http):
    _, record = http('/api/eval/runs', 'POST', PAYLOAD)
    target = record['suggestions'][0]['id']
    code, body = http(f'/api/eval/suggestions/{target}/reject', 'POST', {'note': '不需要'})
    assert code == 200 and body['status'] == 'rejected'
    code, _ = http(f'/api/eval/suggestions/{target}/reject', 'POST', {})
    assert code == 400


def test_unknown_suggestion_is_not_found(http):
    code, _ = http('/api/eval/suggestions/missing/accept', 'POST', {})
    assert code == 404


def test_unsupported_suggestion_action_is_refused(http):
    code, body = http('/api/eval/suggestions/any/approve', 'POST', {})
    assert code == 400
    assert 'accept' in body['error']


def test_compare_two_directions_lists_deltas(http):
    _, first = http('/api/eval/runs', 'POST', {**PAYLOAD, 'generator': 'flash', 'judges': ['pro']})
    _, second = http('/api/eval/runs', 'POST', {**PAYLOAD, 'generator': 'pro', 'judges': ['flash']})
    code, body = http('/api/eval/compare', 'POST', {'run_a': first['id'], 'run_b': second['id']})
    assert code == 200
    assert (body['a']['generator'], body['b']['generator']) == ('flash', 'pro')
    assert (body['a']['judges'], body['b']['judges']) == (['pro'], ['flash'])
    assert body['a']['case_count'] == 2
    assert set(body['delta']) == {'executable', 'verifiable', 'coverage', 'independence', 'clarity', 'traceable'}
    assert body['overall_delta'] == 0
    assert '排名' in body['notice']


def test_compare_refuses_the_same_run_twice(http):
    _, record = http('/api/eval/runs', 'POST', PAYLOAD)
    code, body = http('/api/eval/compare', 'POST', {'run_a': record['id'], 'run_b': record['id']})
    assert code == 400
    assert '同一条' in body['error']


@pytest.mark.parametrize('payload', [{}, {'run_a': 'x'}, {'run_a': 'x', 'run_b': 'y', 'extra': 1}])
def test_compare_requires_exactly_two_run_ids(http, payload):
    code, body = http('/api/eval/compare', 'POST', payload)
    assert code == 400
    assert 'run_a' in body['error']


def test_batch_route_is_gone(http):
    code, body = http('/api/eval/batches', 'POST', {**{k: v for k, v in PAYLOAD.items() if k != 'scope_id'},
                                                    'scope_ids': ['S01']})
    assert code == 404


@pytest.mark.parametrize('path', ['/api/eval/report', '/api/eval/report?ids=a,b'])
def test_old_multi_report_route_is_gone(http, path):
    assert http(path)[0] in (400, 404)


def test_single_record_report_covers_exactly_one_run(http):
    code, created = http('/api/eval/runs', 'POST', PAYLOAD)
    assert code == 202
    code, body = http('/api/eval/runs/' + created['id'] + '/report')
    assert code == 200
    assert body['aggregate']['run_count'] == 1
    assert body['aggregate']['case_count'] >= 1
    assert '# AI 用例评测报告' in body['markdown']
    assert '不是准确率' in body['markdown']
    assert created['id'] in body['markdown']


def test_single_record_report_refuses_query_and_unknown_run(http):
    code, created = http('/api/eval/runs', 'POST', PAYLOAD)
    code, body = http('/api/eval/runs/' + created['id'] + '/report?extra=1')
    assert code == 400
    assert http('/api/eval/runs/does-not-exist/report')[0] == 404


def test_ping_proves_a_slot_answers_without_spending_a_run(http, monkeypatch):
    from back.app.api import eval_http
    seen = {}

    def fake_ping(slot):
        seen['id'] = slot['id']
        return {'model': slot['model'], 'duration_ms': 12, 'usage': {'completion_tokens': 3}, 'text': '可用'}

    monkeypatch.setattr(eval_http.client, 'ping', fake_ping)
    code, body = http('/api/eval/models/pro/ping')
    assert code == 200
    assert seen['id'] == 'pro'
    assert body['model'] == 'pro-model'
    assert body['duration_ms'] == 12
    assert body['thinking'] == 'enabled'
    assert '不代表生成或评审质量' in body['notice']
    assert 'secret' not in json.dumps(body, ensure_ascii=False)


def test_ping_rejects_an_unknown_slot(http):
    code, body = http('/api/eval/models/missing/ping')
    assert code == 400
    assert '不存在' in body['error']


def test_ping_reports_a_broken_slot_as_a_clear_error(http, monkeypatch):
    from back.app.api import eval_http

    def boom(slot):
        raise ValueError('模型把 8000 字推理过程用光了 max_tokens（finish_reason=length），没有留下正文')

    monkeypatch.setattr(eval_http.client, 'ping', boom)
    code, body = http('/api/eval/models/flash/ping')
    assert code == 400
    assert 'finish_reason=length' in body['error']
