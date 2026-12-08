"""Slot config, request body and parse tolerance for the DeepSeek chat API."""
import json

import pytest

from back.app.llm import client, registry
from back.app.llm.prompts import case_eval
from back.app.llm.prompts.case_eval import DIMENSIONS
from back.app.services import eval_workflow as workflow


def slot(**extra):
    base = {'id': 'flash', 'label': 'Flash', 'base_url': 'https://api.deepseek.com/v1',
            'model': 'deepseek-flash', 'api_key': 'k', 'temperature': 0.2,
            'max_tokens': 8000, 'timeout': 60, 'json_mode': False,
            'thinking': 'enabled', 'reasoning_effort': None}
    base.update(extra)
    return base


def test_payload_sends_thinking_disabled_without_temperature_conflict():
    body = client.payload(slot(thinking='disabled'), [{'role': 'user', 'content': 'hi'}])
    assert body['thinking'] == {'type': 'disabled'}
    assert body['temperature'] == 0.2
    assert 'reasoning_effort' not in body


def test_payload_sends_effort_only_when_thinking_is_on():
    body = client.payload(slot(thinking='enabled', reasoning_effort='low'), [{'role': 'user', 'content': 'hi'}])
    assert body['thinking'] == {'type': 'enabled'}
    assert body['reasoning_effort'] == 'low'
    assert 'temperature' not in body


def test_payload_keeps_json_mode_independent_of_thinking():
    body = client.payload(slot(thinking='disabled'), [{'role': 'user', 'content': 'hi'}], json_mode=True)
    assert body['response_format'] == {'type': 'json_object'}


def test_registry_accepts_and_publicly_reports_thinking(tmp_path):
    path = tmp_path / 'models.json'
    path.write_text(json.dumps({'slots': [
        {'id': 'flash', 'base_url': 'https://api.deepseek.com/v1', 'model': 'deepseek-flash',
         'api_key': 'k', 'thinking': 'disabled'}]}), encoding='utf-8')
    table = registry.load(path)
    assert table['flash']['thinking'] == 'disabled'
    assert table['flash']['reasoning_effort'] is None
    public = registry.public(path)
    assert public[0]['thinking'] == 'disabled'
    assert 'api_key' not in public[0]


@pytest.mark.parametrize('bad', [{'thinking': 'sometimes'}, {'reasoning_effort': 'extreme'}])
def test_registry_rejects_unknown_thinking_values(tmp_path, bad):
    path = tmp_path / 'models.json'
    path.write_text(json.dumps({'slots': [
        {'id': 'flash', 'base_url': 'https://api.deepseek.com/v1', 'model': 'deepseek-flash',
         'api_key': 'k', **bad}]}), encoding='utf-8')
    with pytest.raises(ValueError):
        registry.load(path)


def review_payload(index=0, gaps=None, evidence=None, defects=None, rank=None, weakest=0,
                   case_count=1):
    quote = {name: '引用：步骤 2 断言库存' for name, _ in DIMENSIONS}
    return {'cases': [{'index': index,
                       'gaps': gaps if gaps is not None else {},
                       'evidence': evidence if evidence is not None else quote,
                       'defects': defects or []} for index in (list(range(case_count)) if rank is not None else [index])],
            'rank': rank if rank is not None else None,
            'weakest_index': weakest,
            'summary': {'overall_comment': 'ok', 'top_risks': []}}


def test_a_case_with_no_gaps_gets_full_marks():
    parsed = workflow.parse_review(json.dumps(review_payload()), 1, 'F')
    case = parsed['cases'][0]
    assert case['dimensions'] == {name: 5.0 for name, _ in DIMENSIONS}
    assert case['overall'] == 5.0
    assert case['verdict'] == 'accept'
    assert case['gaps'] == []


def test_one_missing_check_lowers_only_that_dimension():
    """Costing is per check weight, so a gap has a size instead of a vibe."""
    gaps = {'executable': {'data_values': 'missing'}}
    case = workflow.parse_review(json.dumps(review_payload(gaps=gaps)), 1, 'F')['cases'][0]
    # data_values carries 0.25 of executable, so the dimension keeps 0.75.
    assert case['dimensions']['executable'] == 3.8
    assert case['dimensions']['verifiable'] == 5.0
    # 60% of the mean plus 40% of the worst dimension: one weak dimension is
    # what a tester acts on, so it cannot be averaged away.
    assert case['overall'] == 4.4
    assert any('测试数据给出了具体值' in text for text in case['gaps'])


def test_a_partial_check_is_worth_less_than_half():
    gaps = {'traceable': {'trace_point': 'partial'}}
    case = workflow.parse_review(json.dumps(review_payload(gaps=gaps)), 1, 'F')['cases'][0]
    assert case['dimensions']['traceable'] == 2.9
    assert any(text.startswith('部分：') for text in case['gaps'])


def test_an_empty_gaps_object_is_a_claim_of_full_marks():
    """Leaving it out must not be read as "nothing to check" or as a failure."""
    payload = review_payload()
    del payload['cases'][0]['gaps']
    case = workflow.parse_review(json.dumps(payload), 1, 'F')['cases'][0]
    assert case['overall'] == 5.0


def test_gaps_must_name_a_known_check():
    for bad in ({'executable': {'made_up': 'missing'}},
                {'executable': {'data_values': 'half'}},
                {'unknown_dimension': {'data_values': 'missing'}},
                {'executable': 'missing'},
                'missing'):
        with pytest.raises(ValueError):
            workflow.parse_review(json.dumps(review_payload(gaps=bad)), 1, 'F')


def test_high_score_without_a_quote_is_lowered_instead_of_trusted():
    """A 5 with no quoted evidence is still a judgement, not a finding."""
    case = workflow.parse_review(json.dumps(review_payload(evidence={})), 1, 'F')['cases'][0]
    assert set(case['clamped']) == {name for name, _ in DIMENSIONS}
    assert set(case['dimensions'].values()) == {3}
    assert case['verdict'] == 'revise'


def test_a_low_score_does_not_need_a_quote():
    gaps = {name: {key: 'missing' for key, _, _ in items} for name, items in case_eval.CHECKS}
    case = workflow.parse_review(json.dumps(review_payload(gaps=gaps, evidence={})), 1, 'F')['cases'][0]
    assert case['clamped'] == []
    assert case['overall'] == 0
    assert case['verdict'] == 'reject'


def test_a_blocker_defect_still_forces_reject():
    defects = [{'severity': 'blocker', 'where': '第 1 步', 'problem': '无法执行', 'fix': '补数据'}]
    case = workflow.parse_review(json.dumps(review_payload(defects=defects)), 1, 'F')['cases'][0]
    assert case['overall'] == 5.0
    assert case['verdict'] == 'reject'


def test_review_skips_out_of_range_index_instead_of_failing_outright():
    payload = review_payload()
    payload['cases'].append({**payload['cases'][0], 'index': 7})
    parsed = workflow.parse_review(json.dumps(payload), 1, 'F')
    assert len(parsed['cases']) == 1


def test_review_reports_which_indexes_are_missing():
    payload = {'cases': [], 'summary': {}}
    with pytest.raises(ValueError) as error:
        workflow.parse_review(json.dumps(payload), 2, 'F')
    assert '缺索引 0, 1' in str(error.value)


def test_defects_keep_their_structure_for_the_page():
    """The page renders each defect as a list item; a joined string loses where/fix."""
    defects = [{'severity': 'major', 'where': '第 2 步', 'problem': '没有断言库存',
                'fix': '补一条库存快照断言'}]
    parsed = workflow.parse_review(json.dumps(review_payload(defects=defects), ensure_ascii=False), 1, 'F')
    assert parsed['cases'][0]['defects'][0] == defects[0]


def test_evidence_label_key_is_accepted():
    """The model may echo the human label instead of the bare dimension name."""
    labeled = {f'{name} 的举证': '引用原文：步骤 2 写入库存快照' for name, _ in DIMENSIONS}
    case = workflow.parse_review(json.dumps(review_payload(evidence=labeled)), 1, 'F')['cases'][0]
    assert case['clamped'] == []
    assert case['overall'] == 5.0
    assert case['evidence']['executable'].startswith('引用原文')


def ranked(rank, gaps=None):
    return review_payload(gaps=gaps, rank=rank, weakest=rank[-1], case_count=len(rank))


def test_rank_is_a_permutation_and_never_a_score():
    parsed = workflow.parse_review(json.dumps(ranked([2, 0, 1])), 3, 'P')
    assert parsed['rank'] == [2, 0, 1]
    assert [case['overall'] for case in parsed['cases']] == [5.0, 5.0, 5.0]


def test_incomplete_or_duplicated_rank_is_dropped_instead_of_trusted():
    for bad in ([0, 1], [0, 0, 1], [0, 1, 9], 'first', None):
        body = ranked([0, 1, 2])
        body['rank'] = bad
        assert workflow.parse_review(json.dumps(body), 3, 'P')['rank'] == []


def test_rank_accepts_string_indexes_from_the_model():
    assert workflow.parse_review(json.dumps(ranked(['2', '0', '1'])), 3, 'P')['rank'] == [2, 0, 1]


def test_weakest_index_points_at_the_ranked_last_place():
    assert workflow.parse_review(json.dumps(ranked([1, 2, 0])), 3, 'P')['weakest_index'] == 0


def test_review_records_the_rubric_version_for_later_comparison():
    parsed = workflow.parse_review(json.dumps(ranked([0])), 1, 'P')
    assert parsed['rubric'] == 'v4'
    # A record without this key is from the old 0-2 rubric; the page uses its
    # absence to show the record on its own scale.
    assert 'rubric' not in parsed['summary']


def test_a_batch_can_be_scored_apart_even_when_every_case_looks_similar():
    """Two cases differing only in the data check must not get the same number."""
    gaps = {'executable': {'data_values': 'missing'}}
    payload = review_payload(gaps={}, rank=[0, 1], weakest=1, case_count=2)
    payload['cases'][1]['gaps'] = gaps
    parsed = workflow.parse_review(json.dumps(payload), 2, 'P')
    assert parsed['cases'][0]['overall'] == 5.0
    assert parsed['cases'][1]['overall'] == 4.4
