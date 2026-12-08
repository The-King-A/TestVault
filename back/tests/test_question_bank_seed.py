"""The bank seeder inserts new questions and refreshes changed ones without touching versions."""
import json

import pytest

from back.app.db.repositories.store import Store
from back.app.db.study_schema import upgrade
from back.app.services.practice import PracticeService
from back.tools.seed_question_bank import seed


@pytest.fixture
def store(tmp_path):
    made = Store(tmp_path / 'seed.db')
    upgrade(made)
    return made


def item(qid='bank-1', why='因为要看副作用', scenario='S01', knowledge=('K01',)):
    return {
        'id': qid, 'title': '密码 7 位时应被拒绝', 'prompt': '哪条预期可验证？',
        'kind': 'choice', 'options': ['成功', '返回 400 且无会话', '没有反应'],
        'answer_key': [1], 'why': why, 'explanation': '失败也要可观察',
        'reference_answer': '返回 400 且无会话', 'rubric': [], 'hints': [], 'mistakes': [],
        'knowledge_ids': list(knowledge), 'scenario_ids': [scenario] if scenario else [],
        'task_ids': [], 'status': 'published',
    }


def write(tmp_path, rows, name='bank.json'):
    path = tmp_path / name
    path.write_text(json.dumps(rows, ensure_ascii=False), encoding='utf-8')
    return path


def test_new_questions_are_inserted_once(store, tmp_path):
    path = write(tmp_path, [item()])
    first = seed(store, path)
    assert first['inserted'] == ['bank-1']
    again = seed(store, path, update=True)
    assert again['inserted'] == [] and again['unchanged'] == ['bank-1']


def test_changed_question_is_refreshed_in_place(store, tmp_path):
    path = write(tmp_path, [item()])
    seed(store, path)
    before = PracticeService(store).bootstrap(scope_all=True)['questions'][0]['version']
    changed = write(tmp_path, [item(why='因为失败必须留下证据')], 'bank2.json')
    result = seed(store, changed, update=True)
    assert result['updated'] == ['bank-1']
    stored = PracticeService(store).bootstrap(scope_all=True)['questions'][0]
    assert stored['why'] == '因为失败必须留下证据'
    assert stored['version'] == before + 1


def test_update_off_leaves_existing_rows_alone(store, tmp_path):
    seed(store, write(tmp_path, [item()]))
    changed = write(tmp_path, [item(why='改过了但没加 --update')], 'bank2.json')
    result = seed(store, changed)
    assert result['skipped'] == ['bank-1']
    assert PracticeService(store).bootstrap(scope_all=True)['questions'][0]['why'] == '因为要看副作用'


def test_tag_order_is_not_a_change(store, tmp_path):
    seed(store, write(tmp_path, [item(knowledge=('K01', 'K02'))]))
    reordered = write(tmp_path, [item(knowledge=('K02', 'K01'))], 'bank2.json')
    assert seed(store, reordered, update=True)['unchanged'] == ['bank-1']


def test_unknown_scenario_is_refused(store, tmp_path):
    with pytest.raises(ValueError) as failure:
        seed(store, write(tmp_path, [item(scenario='S99')]))
    assert 'unknown scenario' in str(failure.value)
