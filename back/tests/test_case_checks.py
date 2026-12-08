"""Deterministic checks: the part of the score that does not depend on a judge."""
from back.app.services import case_checks as checks
from back.app.services import eval_workflow as workflow

GOOD = {'title': '库存为 0 时下单被拒绝且不生成订单', 'type': 'boundary',
        'precondition': '商品ID=1001 的库存为 0，用户已登录账号=u1001',
        'steps': ['清理该用户的未支付订单', '打开商品 1001 的下单页', '提交购买 1 件'],
        'expected': '接口返回 409 且提示库存不足；订单表不产生新的订单记录，库存仍为 0',
        'risk': '库存为 0 仍能下单会导致超卖与资损', 'trace': '需求 3.2 库存扣减与校验',
        'data': '数量=1'}


def levels(case):
    return checks.check(dict(case))


def test_a_complete_case_has_no_machine_gaps():
    assert checks.notes(levels(GOOD)) == []


def test_an_empty_expected_value_is_a_missing_result():
    case = {**GOOD, 'expected': '正常'}
    flags = levels(case)['verifiable']['expected_observable']
    assert flags[0] == 'missing' and '可采集' in flags[1]


def test_missing_data_is_flagged_but_is_not_a_zero():
    flags = levels({**GOOD, 'data': ''})['executable']['data_values']
    assert flags[0] == 'partial' and '测试数据' in flags[1]


def test_a_vague_step_is_flagged_with_its_position():
    case = {**GOOD, 'steps': ['打开下单页', '验证是否正常']}
    flags = levels(case)['executable']['steps_doable']
    assert flags[0] == 'partial' and '第 2 步' in flags[1]


def test_a_normal_path_only_case_is_flagged_for_coverage():
    case = {**GOOD, 'title': '登录成功后进入首页', 'type': 'happy',
            'steps': ['输入账号密码', '点击登录'], 'expected': '返回 200，响应体含 token',
            'risk': '无法登录', 'trace': '需求 1.1', 'data': '账号=admin'}
    assert levels(case)['coverage']['exception_path'][0] == 'missing'


def test_a_case_chained_to_another_is_not_independent():
    case = {**GOOD, 'steps': ['用上一条用例创建的订单', '再次提交']}
    assert levels(case)['independence']['no_other_case'][0] == 'missing'


def test_a_missing_trace_and_risk_are_reported_separately():
    found = levels({**GOOD, 'trace': '', 'risk': '无'})
    assert found['traceable']['trace_point'][0] == 'missing'
    assert found['traceable']['risk_note'][0] == 'partial'
    assert found['coverage']['rule_hit'][0] == 'missing'


def test_near_duplicates_in_one_batch_are_flagged():
    twin = {**GOOD, 'title': GOOD['title'] + '（用例二）'}
    result = checks.batch([dict(GOOD), dict(twin)])
    assert result[1]['coverage']['not_duplicate'][0] == 'partial'


def test_machine_findings_beat_a_judge_that_lists_nothing():
    """The judge says "no gaps"; the code still sees the missing datum."""
    weak = {**GOOD, 'data': '', 'expected': '正常', 'trace': ''}
    body = {'cases': [{'index': 0, 'gaps': {}, 'evidence': {}, 'defects': []}],
            'rank': [0], 'weakest_index': 0, 'summary': {}}
    import json
    parsed = workflow.parse_review(json.dumps(body), 1, 'P', [weak])
    case = parsed['cases'][0]
    assert case['dimensions']['executable'] < 5
    assert case['dimensions']['verifiable'] <= 2
    assert case['overall'] < 4
    assert case['verdict'] in ('revise', 'reject')


def test_judge_gap_does_not_widen_a_present_check():
    body = {'cases': [{'index': 0, 'gaps': {'executable': {'data_values': 'missing'}},
                       'evidence': {name: '引用原文' for name in
                                    ('executable', 'verifiable', 'coverage', 'independence', 'clarity', 'traceable')},
                       'defects': []}],
            'rank': [0], 'weakest_index': 0, 'summary': {}}
    import json
    parsed = workflow.parse_review(json.dumps(body), 1, 'P', [dict(GOOD)])
    case = parsed['cases'][0]
    # The judge found something the code could not see, so it is counted.
    assert case['dimensions']['executable'] == 3.8


def test_a_boundary_case_that_only_asserts_success_is_not_full_coverage():
    """A boundary case whose expected never says what should be refused still
    leaves the failure path unverified, so it cannot get the full coverage
    weight."""
    case = {**GOOD, 'type': 'boundary',
            'expected': '接口返回 200 且订单创建成功，库存变为 0'}
    flags = levels(case)['coverage']['exception_path']
    assert flags[0] == 'partial' and '失败结果' in flags[1]


def test_a_risk_that_only_names_a_area_is_not_a_consequence():
    case = {**GOOD, 'risk': '库存超卖'}
    flags = levels(case)['traceable']['risk_note']
    assert flags[0] == 'partial' and '漏测之后' in flags[1]


def test_a_case_without_cleanup_loses_independence_weight():
    case = {**GOOD, 'steps': ['打开商品 1001 的下单页', '提交购买 1 件'],
            'precondition': '商品ID=1001 的库存为 0'}
    flags = levels(case)['independence']['own_data']
    assert flags[0] == 'partial' and '清理' in flags[1]
