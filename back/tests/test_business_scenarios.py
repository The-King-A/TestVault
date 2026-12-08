"""Business scenarios use disposable explicitly addressed SQLite databases only."""
import importlib.util
import json
from copy import deepcopy

import pytest

from back.app.db.repositories.store import Store
from back.app.db.study_schema import upgrade
from back.app.learning.catalog import load_catalog
from back.app.learning.practice_seed import seed_questions
from back.app.learning.study_mapping import CATALOG_MAPPING
from back.app.services.practice import PracticeService


@pytest.fixture
def store(tmp_path):
    value = Store(tmp_path / 'business-scenarios.db')
    upgrade(value)
    return value


def rows(store, table):
    with store.connect() as db:
        return [tuple(row) for row in db.execute(f'SELECT * FROM {table} ORDER BY 1')]


def definitions():
    assert importlib.util.find_spec('back.app.learning.practice_scenarios'), 'business scenario content module missing'
    from back.app.learning.practice_scenarios import SCENARIOS
    return SCENARIOS


def test_seed_consumes_business_content_instead_of_catalog_prose(store, monkeypatch):
    scenarios = definitions()
    assert set(scenarios) == {task['id'] for task in load_catalog()['tasks']}
    # Alter the supplied content, then exercise the real database write path.
    # This proves dependency wiring without copying the reviewed text into tests.
    fields = ('title', 'prompt', 'reference_answer', 'explanation', 'rubric', 'hints', 'mistakes')
    sentinels = {}
    for number, (task_id, content) in enumerate(scenarios.items()):
        replacement = deepcopy(content)
        for field in fields:
            marker = f'operator-supplied {task_id} {field} {number}'
            replacement[field] = [marker] if isinstance(content[field], list) else marker
        monkeypatch.setitem(scenarios, task_id, replacement)
        sentinels[task_id] = replacement
    assert seed_questions(store) == 6
    with store.connect() as db:
        saved = {row['id']: json.loads(row['body_json']) for row in db.execute('SELECT * FROM practice_questions')}
    for task_id, content in sentinels.items():
        for field in fields:
            assert saved['study-question-' + task_id][field] == content[field]


def test_seed_preserves_stable_ids_status_and_reviewed_knowledge_links(store):
    assert seed_questions(store) == 6
    with store.connect() as db:
        saved = {row['id']: dict(row) for row in db.execute('SELECT * FROM practice_questions')}
        links = [tuple(row) for row in db.execute('SELECT question_id,knowledge_id FROM practice_question_knowledge')]
    assert set(saved) == {f'study-question-T{number:02d}' for number in range(1, 7)}
    for task in load_catalog()['tasks']:
        qid = 'study-question-' + task['id']
        assert saved[qid]['status'] == 'published'
        assert saved[qid]['version'] == 1
        assert {kid for owner, kid in links if owner == qid} == {CATALOG_MAPPING[kid] for kid in task['knowledge_ids']}


def test_partial_seed_leaves_user_question_and_learning_evidence_byte_identical(store):
    service = PracticeService(store)
    with store.connect() as db:
        service._begin(db, True)
        service._write_question(db, 'study-question-T01', dict(
            expected_version=0, status='published', title='User edited order exercise',
            prompt='My own case', knowledge_ids=['K01'], reference_answer='My reference',
            explanation='My reasoning', rubric=['My check'], hints=['My hint'], mistakes=['My caution']))
    service.save_draft('study-question-T01', dict(expected_version=0, answer='My analysis', self_checks=[0]))
    service.submit('study-question-T01', dict(expected_version=1, question_version=1, answer='My analysis', self_checks=[0]))
    protected = ('practice_drafts', 'practice_submissions', 'knowledge_nodes', 'knowledge_teaching', 'knowledge_study_events', 'practice_daily_plans')
    before = {table: rows(store, table) for table in protected}
    original = rows(store, 'practice_questions')
    assert seed_questions(store) == 5
    assert next(row for row in rows(store, 'practice_questions') if row[0] == 'study-question-T01') == original[0]
    assert {table: rows(store, table) for table in protected} == before
    questions = rows(store, 'practice_questions')
    links = rows(store, 'practice_question_knowledge')
    assert seed_questions(store) == 0
    assert rows(store, 'practice_questions') == questions
    assert rows(store, 'practice_question_knowledge') == links
    assert {table: rows(store, table) for table in protected} == before


def test_missing_mapping_rolls_back_all_new_questions(store):
    with store.connect() as db:
        db.execute("DELETE FROM study_catalog_links WHERE catalog_id='K06'")
    with pytest.raises(ValueError, match='Missing canonical study catalog mapping'):
        seed_questions(store)
    assert rows(store, 'practice_questions') == []
    assert rows(store, 'practice_question_knowledge') == []
