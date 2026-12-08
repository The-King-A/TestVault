"""AI evaluation pipeline: deterministic fake transports, no network."""
import json

import pytest

from back.app.db import eval_schema
from back.app.services.assets import AssetService
from back.app.llm.prompts import case_eval
from back.app.services.eval_workflow import (EvalService, EvalUnavailableError, aggregate, compare,
                                             parse_generation, parse_review)
from back.app.services.workbench import Workbench

CASES = [
    {'title': '库存刚好时下单成功', 'type': 'boundary', 'priority': 'P0',
     'precondition': '商品库存为 1，用户已登录', 'steps': ['打开下单页', '购买 1 件并提交'],
     'expected': '订单创建成功，库存变为 0', 'risk': '库存超卖', 'trace': '需求 3.2', 'data': '数量=1'},
    {'title': '库存不足时拒绝下单', 'type': 'exception', 'priority': 'P0',
     'precondition': '商品库存为 0', 'steps': ['购买 1 件并提交'],
     'expected': '返回错误码 STOCK_SHORT，订单未创建', 'risk': '库存超卖', 'trace': '需求 3.3', 'data': '数量=1'},
]


def generation_text(cases=None):
    return json.dumps({'cases': cases or CASES, 'open_questions': ['付款超时如何处理？'],
                       'assumptions': ['库存扣减与订单创建在同一个事务内']}, ensure_ascii=False)


def review_text(low=False, rewrite=None, evidence=True):
    """A review as the v4 prompt expects it: gaps, never grades.

    `low=True` marks every check missing, which the parser turns into zeros;
    the high variant lists no gaps at all, i.e. "nothing is wrong with it".
    """
    dims = ('executable', 'verifiable', 'coverage', 'independence', 'clarity', 'traceable')
    gaps = ({name: {key: 'missing' for key, _, _ in items} for name, items in case_eval.CHECKS}
            if low else {})
    body = {'cases': [{'index': index,
                       'gaps': gaps,
                       'evidence': {name: '引用原文：步骤 2 写入库存快照' for name in dims} if evidence else {},
                       'defects': [{'severity': 'major', 'where': '第 1 步',
                                    'problem': '缺少前置数据', 'fix': '补库存快照'}] if low else [],
                       'rewrite': rewrite} for index in range(len(CASES))],
            'rank': list(range(len(CASES))),
            'weakest_index': len(CASES) - 1,
            'summary': {'overall_comment': '结构完整，但缺少异常路径的观测手段', 'top_risks': ['库存超卖']}}
    return json.dumps(body, ensure_ascii=False)


class Fake:
    def __init__(self, review='high', fail_slots=(), broken_generation=False):
        self.review = review
        self.fail_slots = set(fail_slots)
        self.broken_generation = broken_generation
        self.calls = []

    def __call__(self, slot, messages, json_mode=None, **kwargs):
        prompt = messages[0]['content']
        self.calls.append((slot['id'], 'review' if '待评审用例' in prompt else 'refine' if '原用例（第' in prompt else 'generate'))
        if slot['id'] in self.fail_slots:
            raise ValueError('模型端点暂时不可用；请稍后重试')
        if '待评审用例' in prompt:
            text = review_text() if self.review == 'high' else review_text(low=True)
        elif '原用例（第' in prompt:
            case = dict(CASES[0])
            case['title'] = '库存刚好时下单成功（已补数据快照）'
            text = json.dumps({'case': case, 'changes': ['补上前置数据快照']}, ensure_ascii=False)
        else:
            text = '不是 JSON' if self.broken_generation else generation_text()
        return {'text': text, 'model': slot['model'], 'usage': {}, 'duration_ms': 1, 'host': 'fake'}


MODELS = {'slots': [
    {'id': 'flash', 'label': '假生成器', 'base_url': 'https://example.invalid/v1', 'model': 'flash-model',
     'api_key': 'test-key', 'temperature': 0.2, 'max_tokens': 4096, 'timeout': 30},
    {'id': 'pro', 'label': '假评审 A', 'base_url': 'https://example.invalid/v1', 'model': 'pro-model',
     'api_key': 'test-key', 'temperature': 0.1, 'max_tokens': 8192, 'timeout': 30},
    {'id': 'flash-x', 'label': '假评审 B', 'base_url': 'https://example.invalid/v1', 'model': 'flash-model',
     'api_key': 'test-key', 'temperature': 0.1, 'max_tokens': 8192, 'timeout': 30},
]}


@pytest.fixture
def service(tmp_path, monkeypatch):
    config = tmp_path / 'models.json'
    config.write_text(json.dumps(MODELS), encoding='utf-8')
    monkeypatch.setenv('AI_MODELS_FILE', str(config))
    app = Workbench(tmp_path / 'eval.db')
    with app.connect() as db:
        app.store.dialect.begin(db, write=True)
        eval_schema.upgrade(db, app.store.dialect.name)
    return app


def start(app, **changes):
    payload = {'scope_kind': 'scenario', 'scope_id': 'S01', 'generator': 'flash',
               'judges': ['pro', 'flash-x'], 'count': 6, **changes}
    return EvalService(app.store, completer=Fake(), synchronous=True).start(payload)


def test_missing_extension_is_reported_before_any_model_call(tmp_path):
    app = Workbench(tmp_path / 'plain.db')
    with pytest.raises(EvalUnavailableError):
        EvalService(app.store, completer=Fake(), synchronous=True).listing()


def test_pipeline_scores_cases_and_records_judges(service):
    record = start(service)
    assert record['status'] == 'completed', record['error']
    assert len(record['cases']['cases']) == 2
    assert record['cases']['open_questions']
    assert sorted(item['slot'] for item in record['judgements']) == ['flash-x', 'pro']
    assert all(item['status'] == 'completed' for item in record['judgements'])
    section = record['aggregate']
    assert section['judge_count'] == 2
    # The judge listed no gaps, but the deterministic check still found that
    # the expected value never names where it would be observed: 0.35 of the
    # verifiable dimension is gone, so the case cannot reach 5.
    assert section['cases'][0]['overall'] == 4.06
    assert section['cases'][0]['mean_dimensions']['verifiable'] == 3.8
    assert any('证据' in text for text in section['cases'][0]['gaps'])
    assert section['rubric'] == case_eval.RUBRIC and section['score_max'] == case_eval.SCORE_MAX
    assert section['cases'][0]['verdicts'] == ['accept']
    assert section['weakest_index'] == len(CASES) - 1
    assert section['disagreement_count'] == 0
    assert '不是准确率' in record['notice']


def test_disagreement_between_judges_is_flagged(service):
    fake = Fake()
    original = fake.__call__

    def mixed(slot, messages, json_mode=None, **kwargs):
        if '待评审用例' in messages[0]['content'] and slot['id'] == 'pro':
            return {'text': review_text(low=True), 'model': slot['model'], 'usage': {}, 'duration_ms': 1, 'host': 'fake'}
        return original(slot, messages, json_mode=json_mode, **kwargs)

    service_completer = mixed
    payload = {'scope_kind': 'scenario', 'scope_id': 'S01', 'generator': 'flash',
               'judges': ['pro', 'flash-x'], 'count': 6}
    record = EvalService(service.store, completer=service_completer, synchronous=True).start(payload)
    section = record['aggregate']
    assert section['disagreement_count'] == 2
    assert section['cases'][0]['disagreement'] is True
    assert any('评审结论不一致' in reason for reason in section['cases'][0]['disagreement_reasons'])
    assert record['suggestions'], 'disagreement should produce a rewrite suggestion'
    assert record['suggestions'][0]['status'] == 'pending'


def test_failed_judge_is_recorded_without_losing_the_run(service):
    payload = {'scope_kind': 'scenario', 'scope_id': 'S01', 'generator': 'flash',
               'judges': ['pro', 'flash-x'], 'count': 6}
    record = EvalService(service.store, completer=Fake(fail_slots={'pro'}), synchronous=True).start(payload)
    assert record['status'] == 'completed'
    failed = [item for item in record['judgements'] if item['status'] == 'error']
    assert [item['slot'] for item in failed] == ['pro']
    assert '模型端点暂时不可用' in failed[0]['error']
    assert record['aggregate']['judge_count'] == 1
    assert '有评审模型调用失败' in record['notice']


def test_all_judges_failing_marks_run_as_error(service):
    payload = {'scope_kind': 'scenario', 'scope_id': 'S01', 'generator': 'flash',
               'judges': ['pro', 'flash-x'], 'count': 6}
    record = EvalService(service.store, completer=Fake(fail_slots={'pro', 'flash-x'}), synchronous=True).start(payload)
    assert record['status'] == 'error'
    assert '所有评审模型都失败' in record['error']


def test_generation_that_is_not_json_keeps_the_run_visible(service):
    payload = {'scope_kind': 'scenario', 'scope_id': 'S01', 'generator': 'flash',
               'judges': ['pro', 'flash-x'], 'count': 6}
    record = EvalService(service.store, completer=Fake(broken_generation=True), synchronous=True).start(payload)
    assert record['status'] == 'error'
    assert '不是合法 JSON' in record['error']
    assert record['cases']['cases'] == []


def test_accepting_a_suggestion_creates_a_provenance_kept_case(service):
    payload = {'scope_kind': 'scenario', 'scope_id': 'S01', 'generator': 'flash',
               'judges': ['pro', 'flash-x'], 'count': 6}
    fake = Fake()
    original = fake.__call__

    def disagreeing(slot, messages, json_mode=None, **kwargs):
        if '待评审用例' in messages[0]['content'] and slot['id'] == 'pro':
            return {'text': review_text(low=True, rewrite=CASES[0]), 'model': slot['model'], 'usage': {}, 'duration_ms': 1, 'host': 'fake'}
        return original(slot, messages, json_mode=json_mode, **kwargs)

    record = EvalService(service.store, completer=disagreeing, synchronous=True).start(payload)
    suggestion = record['suggestions'][0]
    accepted = EvalService(service.store, completer=Fake(), synchronous=True).accept(suggestion['id'], {'scenario_id': 'S01', 'note': '人工确认可执行'})
    assert accepted['status'] == 'accepted'
    assert accepted['case']['source'] == 'ai_adopted'
    assert accepted['case']['source_run_id'] == accepted['run_id']
    assert accepted['case']['scenario_id'] == 'S01'
    with pytest.raises(ValueError):
        EvalService(service.store, completer=Fake(), synchronous=True).accept(suggestion['id'], {'scenario_id': 'S01'})
    assert AssetService(service.store).list('cases')[-1]['title']


def test_rejecting_a_suggestion_keeps_the_library_untouched(service):
    payload = {'scope_kind': 'scenario', 'scope_id': 'S01', 'generator': 'flash',
               'judges': ['pro', 'flash-x'], 'count': 6}
    fake = Fake()
    original = fake.__call__

    def disagreeing(slot, messages, json_mode=None, **kwargs):
        if '待评审用例' in messages[0]['content'] and slot['id'] == 'pro':
            return {'text': review_text(low=True, rewrite=CASES[0]), 'model': slot['model'], 'usage': {}, 'duration_ms': 1, 'host': 'fake'}
        return original(slot, messages, json_mode=json_mode, **kwargs)

    record = EvalService(service.store, completer=disagreeing, synchronous=True).start(payload)
    before = len(AssetService(service.store).list('cases'))
    result = EvalService(service.store, completer=Fake(), synchronous=True).reject(record['suggestions'][0]['id'], {'note': '与已有用例重复'})
    assert result['status'] == 'rejected'
    assert len(AssetService(service.store).list('cases')) == before


@pytest.mark.parametrize('changes,message', [
    ({'generator': 'pro', 'judges': ['pro']}, '生成模型不能同时作为评审模型'),
    ({'judges': []}, 'judges 需要 1 到 3 个评审模型槽位'),
    ({'judges': ['pro', 'pro']}, '评审槽位不能重复'),
    ({'count': 3}, 'count 必须是 6 到 20 的整数'),
    ({'scope_kind': 'module', 'scope_id': 'missing-doc'}, '模块文档不存在或已归档'),
    ({'scope_kind': 'scenario', 'scope_id': 'S99'}, '场景不存在或已归档'),
    ({'judges': ['nope']}, '模型槽位 nope 不存在'),
])
def test_invalid_start_requests_are_refused(service, changes, message):
    payload = {'scope_kind': 'scenario', 'scope_id': 'S01', 'generator': 'flash',
               'judges': ['pro', 'flash-x'], 'count': 6, **changes}
    with pytest.raises(ValueError) as error:
        EvalService(service.store, completer=Fake(), synchronous=True).start(payload)
    assert message in str(error.value)


def test_project_scope_collects_the_whole_published_set(service):
    from back.app.services.assets import AssetService
    from back.app.services.eval_workflow import scope_context
    assets = AssetService(service.store)
    document = assets.create('documents', {'title': '订单需求说明', 'content': '下单需校验库存。',
                                           'source_type': 'manual', 'source_ref': 'req.md',
                                           'document_version': 'v1'})
    assets.create('clauses', {'document_id': document['id'], 'clause_number': '2.1',
                              'title': '库存校验', 'content': '库存不足时不得下单。'})
    scope = scope_context(service.store, 'project', 'project')
    assert scope['kind'] == 'project'
    assert scope['scenarios'], 'seeded scenarios should be collected'
    assert [item['title'] for item in scope['documents']] == ['订单需求说明']
    assert [item['clause_number'] for item in scope['clauses']] == ['2.1']
    assert all('requirement' in item for item in scope['scenarios'])


def test_aggregate_flags_missing_judges_as_needing_no_rewrite():
    cases = [{'title': 'A'}, {'title': 'B'}]
    rows = aggregate(cases, [])
    assert rows['judge_count'] == 0
    assert all(row['overall'] is None for row in rows['cases'])
    assert all(row['needs_rewrite'] is True for row in rows['cases'])


def test_generation_parser_rejects_wrong_shapes():
    with pytest.raises(ValueError):
        parse_generation('{"cases": []}')
    with pytest.raises(ValueError):
        parse_generation(json.dumps({'cases': [{'title': ''}]}))
    with pytest.raises(ValueError):
        parse_generation(json.dumps({'cases': [{'title': 'x', 'steps': [], 'expected': 'y'}]}))


def test_compare_lists_two_directions_and_their_deltas(service):
    first = start(service, generator='flash', judges=['pro'])
    second = start(service, generator='pro', judges=['flash'])
    reader = EvalService(service.store, completer=Fake(), synchronous=True)
    result = compare(reader.get(first['id']), reader.get(second['id']))
    assert result['a']['generator'] == 'flash' and result['b']['generator'] == 'pro'
    assert result['a']['judges'] == ['pro'] and result['b']['judges'] == ['flash']
    assert result['a']['case_count'] == 2 and result['b']['case_count'] == 2
    assert set(result['a']['dimensions']) == {name for name, _ in case_eval.DIMENSIONS}
    assert set(result['delta']) == set(result['a']['dimensions'])
    assert result['overall_delta'] == 0
    assert '排名' in result['notice']


def test_compare_refuses_one_run_compared_with_itself(service):
    reader = EvalService(service.store, completer=Fake(), synchronous=True)
    record = reader.get(start(service)['id'])
    with pytest.raises(ValueError) as error:
        compare(record, record)
    assert '同一条' in str(error.value)


def test_a_judge_that_scores_every_case_alike_is_named():
    """Equal totals are still reported, because equal scores separate nothing.

    Rank used to be blended into the score, which hid this; now the score is
    pure rubric arithmetic, so a flat jury is visible instead of disguised.
    """
    parsed = parse_review(review_text(), len(CASES), 'P')
    summary = aggregate(CASES, [{'slot': 'P', 'judge_slot': 'P', 'status': 'completed', 'verdict': parsed}])
    assert summary['flat_judges'] == ['P']


def test_a_rank_does_not_paper_over_equal_scores():
    """A rank is presentation order, not evidence that the cases differ."""
    body = json.loads(review_text())
    body['rank'] = [1, 0]
    parsed = parse_review(json.dumps(body, ensure_ascii=False), len(CASES), 'P')
    summary = aggregate(CASES, [{'slot': 'P', 'judge_slot': 'P', 'status': 'completed', 'verdict': parsed}])
    assert summary['flat_judges'] == ['P']
    assert [row['overall'] for row in summary['cases']] == [5.0, 5.0]


def test_gap_weighted_scores_reach_the_page():
    body = {'cases': [{'index': 0, 'gaps': {'executable': {'data_values': 'missing'}},
                       'evidence': {name: '引用原文' for name, _ in case_eval.DIMENSIONS}, 'defects': []},
                      {'index': 1, 'gaps': {}, 'evidence': {name: '引用原文' for name, _ in case_eval.DIMENSIONS},
                       'defects': []}],
            'rank': [1, 0], 'weakest_index': 0, 'summary': {}}
    parsed = parse_review(json.dumps(body, ensure_ascii=False), len(CASES), 'P')
    summary = aggregate(CASES, [{'slot': 'P', 'judge_slot': 'P', 'status': 'completed', 'verdict': parsed}])
    assert summary['cases'][0]['overall'] == 4.4
    assert summary['cases'][0]['gaps'] and '具体值' in summary['cases'][0]['gaps'][0]
    assert summary['cases'][1]['gaps'] == []
    assert summary['flat_judges'] == []




def test_aggregate_says_when_a_batch_has_no_spread():
    """Six near-identical scores are not proof the cases are equal; the record
    has to say so instead of letting the mean pass as a ranking."""
    verdict = parse_review(review_text(), len(CASES), 'P')
    section = aggregate(CASES, [{'slot': 'P', 'judge_slot': 'P', 'status': 'completed',
                                 'verdict': verdict}])
    assert section['spread'] == 0.0
    assert '不要据此排名' in section['score_note']


def test_no_spread_note_wins_over_the_near_perfect_warning():
    """Two problems at once: the batch is bunched up *and* near the ceiling.

    The bunching note is the one that matters, because it also tells the reader
    not to rank the cases — so it takes priority over the ceiling warning."""
    verdict = parse_review(review_text(), len(CASES), 'P')
    section = aggregate(CASES, [{'slot': 'P', 'judge_slot': 'P', 'status': 'completed',
                                 'verdict': verdict}])
    assert section['mean_overall'] >= 4.8 and section['spread'] == 0.0
    assert '不要据此排名' in section['score_note']
    assert '接近满分' not in section['score_note']
