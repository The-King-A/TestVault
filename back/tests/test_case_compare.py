"""对照练习：我的用例和 AI 用例按检查项对比。"""
import importlib
import json
import threading
import urllib.error
import urllib.request

import pytest

from back.app.db.repositories.store import Store
from back.app.db import eval_schema
from back.app.llm.prompts import case_eval


def service():
    return importlib.import_module('back.app.services.case_compare')


GOOD = {
    'title': '库存不足时下单被拒绝',
    'precondition': '商品 ID=S01 库存为 0，账号为 buyer',
    'steps': ['用账号 buyer 提交订单，商品 S01 数量 1', '查询订单表与库存表'],
    'expected': 'HTTP 400，响应 error=库存不足，订单表无新记录，库存仍为 0',
    'risk_note': '漏掉会放行无库存订单，导致超卖和资损',
}

THIN = {
    'title': '库存下单',
    'precondition': '',
    'steps': ['验证是否正常'],
    'expected': '成功',
    'risk_note': '无',
}


def test_two_sides_get_per_dimension_scores():
    result = service().compare([GOOD], [GOOD, THIN])
    assert [row['key'] for row in result['dimensions']] == [name for name, _ in case_eval.CHECKS]
    assert all(0 <= row['mine'] <= 5 and 0 <= row['ai'] <= 5 for row in result['dimensions'])
    # The same case on both sides must score the same: the checks are deterministic.
    assert [row['mine'] for row in result['dimensions']] == [row['ai'] for row in result['dimensions']]


def test_a_thin_case_loses_points_and_names_what_is_missing():
    result = service().compare([THIN], [GOOD])
    summary = result['summary']
    assert summary['only_ai'] > 0
    assert result['only_ai'][0]['text']
    assert result['only_ai'][0]['case_title'] == GOOD['title']
    assert result['only_ai'][0]['case_index'] == 0
    assert summary['mine_overall'] < summary['ai_overall']


def test_only_mine_lists_what_the_model_missed():
    result = service().compare([GOOD], [THIN])
    assert result['summary']['only_mine'] > 0
    assert all(row['case_title'] == GOOD['title'] for row in result['only_mine'])


def test_both_missing_is_reported_for_two_thin_sides():
    result = service().compare([THIN], [THIN])
    assert result['summary']['only_ai'] == 0 and result['summary']['only_mine'] == 0
    assert result['summary']['both_missing'] > 0


def test_steps_may_be_a_multiline_string():
    case = dict(GOOD, steps='第一步\n第二步')
    result = service().compare([case], [GOOD])
    assert result['summary']['mine_cases'] == 1
    assert result['summary']['only_ai'] == 0


@pytest.mark.parametrize('payload,message', [
    ({'mine': [], 'ai': [GOOD]}, '至少要有一条用例'),
    ({'mine': 'x', 'ai': [GOOD]}, '必须是用例数组'),
    ({'mine': [{'title': 'x', 'steps': []}], 'ai': [GOOD]}, '缺少步骤'),
    ({'mine': [{'steps': ['a']}], 'ai': [GOOD]}, '缺少标题'),
    ({'mine': [GOOD] * 21, 'ai': [GOOD]}, '最多 20 条'),
    ({'mine': [GOOD], 'ai': ['x']}, '不是对象'),
])
def test_bad_payloads_are_rejected(payload, message):
    with pytest.raises(ValueError) as caught:
        service().compare(payload['mine'], payload['ai'])
    assert message in str(caught.value)


@pytest.mark.parametrize('payload', [{'mine': [GOOD]}, {'ai': [GOOD]}, {'mine': [GOOD], 'ai': [GOOD], 'extra': 1}, {}])
def test_http_rejects_anything_but_two_arrays(payload):
    with pytest.raises(ValueError) as caught:
        importlib.import_module('back.app.api.eval_http')._dispatch(
            None, 'POST', __import__('urllib.parse', fromlist=['urlsplit']).urlsplit('/api/compare'), payload)
    assert 'mine' in str(caught.value)


def test_http_returns_the_comparison(tmp_path):
    from back.app.api.server import create_server
    path = tmp_path / 'w.db'
    store = Store(path)
    with store.connect() as db:
        store.dialect.begin(db, write=True)
        eval_schema.upgrade(db, store.dialect.name)
    server = create_server(0, path)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    url = 'http://127.0.0.1:%d/api/compare' % server.server_address[1]
    try:
        body = json.dumps({'mine': [THIN], 'ai': [GOOD]}).encode()
        request = urllib.request.Request(url, data=body, headers={'Content-Type': 'application/json'})
        with urllib.request.urlopen(request, timeout=10) as response:
            result = json.loads(response.read())
        assert result['summary']['ai_cases'] == 1
        bad = urllib.request.Request(url, data=json.dumps({'mine': [GOOD]}).encode(),
                                     headers={'Content-Type': 'application/json'})
        with pytest.raises(urllib.error.HTTPError) as caught:
            urllib.request.urlopen(bad, timeout=10)
        assert caught.value.code == 400
    finally:
        server.shutdown()
        server.server_close()
