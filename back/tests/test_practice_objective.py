"""Objective practice questions: scored by a stored answer key, never by self-assessment."""
import pytest

from back.app.db.repositories.store import Store
from back.app.db.study_schema import upgrade
from back.app.services.assets import ConflictError
from back.app.services.practice import PracticeService


@pytest.fixture
def setup(tmp_path):
    store = Store(tmp_path / 'objective.db')
    upgrade(store)
    return store, PracticeService(store)


def question(**changes):
    base = dict(
        expected_version=0, status='published', title='库存为 0 时下单被拒绝',
        prompt='下面哪一句预期才是可验证的？', knowledge_ids=['K01'],
        reference_answer='返回 400，订单表无新行', explanation='失败也要有可观察结果',
        rubric=[], hints=[], mistakes=[],
        kind='choice',
        options=['下单成功', '返回 400 且订单表无新行', '没有任何反应'],
        answer_key=[1], why='要点是「可观察的结果 + 不产生副作用」。')
    base.update(changes)
    return base


def make(setup, **changes):
    _, service = setup
    return service.save_question(None, question(**changes))['id']


def test_objective_question_round_trips_all_fields(setup):
    store, service = setup
    qid = make(setup)
    stored = service.bootstrap(['K01'])['candidates'][0]
    assert stored['kind'] == 'choice'
    assert stored['options'] == question()['options']
    assert stored['answer_key'] == [1]
    assert stored['why'].startswith('要点是')


def test_open_question_keeps_the_old_shape(setup):
    store, service = setup
    old = question(kind='open', options=[], answer_key=[], why='', rubric=['要点一'])
    qid = service.save_question(None, old)['id']
    stored = service.bootstrap(['K01'])['candidates'][0]
    assert stored['kind'] == 'open' and stored['options'] == [] and stored['rubric'] == ['要点一']
    with pytest.raises(ValueError):
        service.grade(qid, {'expected_version': 0, 'selection': [0]})


def test_correct_selection_is_scored_by_the_key(setup):
    _, service = setup
    qid = make(setup)
    result = service.grade(qid, {'expected_version': 0, 'selection': [1]})
    assert result['correct'] is True
    assert result['answer_key'] == [1]
    assert result['submission']['correct'] is True
    assert result['draft']['completed'] is True
    assert result['today']


def test_wrong_selection_reports_the_key_and_reason(setup):
    store, service = setup, setup[1]
    qid = make(setup)
    result = service.grade(qid, {'expected_version': 0, 'selection': [2]})
    assert result['correct'] is False
    assert result['answer_key'] == [1]
    assert '可观察' in result['why']


def test_pick_question_requires_every_correct_option(setup):
    _, service = setup
    qid = make(setup, kind='pick', options=['缺请求体', '缺响应断言', '缺落库断言', '没问题'],
               answer_key=[0, 1, 2], why='三项都缺', title='这条接口用例缺什么')
    assert service.grade(qid, {'expected_version': 0, 'selection': [0, 1]})['correct'] is False
    assert service.grade(qid, {'expected_version': 1, 'selection': [0, 1, 2]})['correct'] is True


def test_repeated_grades_bump_the_draft_version(setup):
    _, service = setup
    qid = make(setup)
    first = service.grade(qid, {'expected_version': 0, 'selection': [1]})
    second = service.grade(qid, {'expected_version': first['draft']['version'], 'selection': [1]})
    assert second['draft']['version'] == first['draft']['version'] + 1
    with pytest.raises(ConflictError):
        service.grade(qid, {'expected_version': 0, 'selection': [1]})


@pytest.mark.parametrize('changes', [
    {'kind': 'essay'},
    {'kind': 'choice', 'options': ['only one']},
    {'kind': 'choice', 'options': ['a', 'b', 'c'], 'answer_key': [3]},
    {'kind': 'judge', 'options': ['a', 'b'], 'answer_key': [0, 1]},
    {'kind': 'open', 'options': ['a', 'b'], 'answer_key': []},
    {'kind': 'open', 'options': [], 'answer_key': [0]},
    {'kind': 'choice', 'options': ['a', 'b'], 'answer_key': []},
    {'kind': 'choice', 'options': ['a', ''], 'answer_key': [0]},
    {'kind': 'choice', 'options': ['a', 'b', 'c'], 'answer_key': [0, 0]},
    {'unknown': 1},
])
def test_bad_objective_payloads_are_refused(setup, changes):
    with pytest.raises(ValueError):
        make(setup, **changes)


@pytest.mark.parametrize('selection', [[], [9], [1, 1], 'x', [True]])
def test_bad_selections_are_refused(setup, selection):
    _, service = setup
    qid = make(setup)
    with pytest.raises(ValueError):
        service.grade(qid, {'expected_version': 0, 'selection': selection})


def test_grading_requires_exactly_two_fields(setup):
    _, service = setup
    qid = make(setup)
    with pytest.raises(ValueError):
        service.grade(qid, {'expected_version': 0})
    with pytest.raises(ValueError):
        service.grade(qid, {'expected_version': 0, 'selection': [1], 'extra': 1})


def test_archived_question_cannot_be_graded(setup):
    store, service = setup
    qid = make(setup)
    version = service.bootstrap(['K01'])['candidates'][0]['version']
    archived = question(status='archived', expected_version=version)
    service.save_question(qid, archived)
    with pytest.raises(ValueError):
        service.grade(qid, {'expected_version': 0, 'selection': [1]})


def test_question_carries_scenario_and_task_tags(setup):
    store, service = setup
    qid = make(setup, scenario_ids=['S01'], task_ids=['T01'])
    view = next(q for q in service.bootstrap(scope_all=True)['questions'] if q['id'] == qid)
    assert view['scenario_ids'] == ['S01']
    assert view['scenario_titles'] == [{'id': 'S01', 'title': '登录密码边界'}]
    assert view['task_titles'] == [{'id': 'T01', 'title': '需求阅读与澄清'}]


def test_unknown_scenario_tag_is_rejected(setup):
    _, service = setup
    with pytest.raises(ValueError) as failure:
        service.save_question(None, question(scenario_ids=['S99']))
    assert 'unknown scenario' in str(failure.value)


def test_unknown_task_tag_is_rejected(setup):
    _, service = setup
    with pytest.raises(ValueError) as failure:
        service.save_question(None, question(task_ids=['T99']))
    assert 'unknown learning task' in str(failure.value)


def test_duplicate_tags_are_rejected(setup):
    _, service = setup
    with pytest.raises(ValueError):
        service.save_question(None, question(scenario_ids=['S01', 'S01']))


def test_editing_an_objective_question_keeps_its_answer_key(setup):
    _, service = setup
    qid = make(setup)
    stored = next(q for q in service.bootstrap(scope_all=True)['questions'] if q['id'] == qid)
    payload = question(expected_version=stored['version'], title='库存为 0 时下单被拒绝（改）')
    saved = service.save_question(qid, payload)
    assert saved['kind'] == 'choice'
    assert saved['answer_key'] == [1]
    assert saved['options'] == question()['options']
