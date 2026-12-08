"""Recommendation pool (plan + scope + pending + fallback) and plan auto-refill.

Uses explicit disposable SQLite only; never reads environment settings.
"""
import json
from datetime import datetime, timezone

import pytest
from back.app.db.repositories.store import Store
from back.app.db.study_schema import upgrade
from back.app.services.practice import PracticeService


@pytest.fixture
def setup(tmp_path):
    store = Store(tmp_path / 'recommend.db')
    upgrade(store)
    service = PracticeService(store, clock=lambda: datetime(2026, 12, 2, 12, tzinfo=timezone.utc))
    return store, service


def question(**changes):
    base = dict(
        expected_version=0, status='published', title='Boundary', prompt='Design cases',
        knowledge_ids=['K01'], reference_answer='0,1,5,6 with stock 10; alternatives justified',
        explanation='Isolate bounds from stock', rubric=['Identify bounds', 'Explain source'],
        hints=['Consider adjacent values'], mistakes=['Mixing stock and quantity'])
    base.update(changes)
    return base


def event(store, kid='K01', day='2026-12-02'):
    with store.connect() as db:
        db.execute('INSERT INTO knowledge_study_events VALUES (?,?,?)',
                   (kid, day, json.dumps(dict(knowledge_id=kid, study_date=day, asset_version=1,
                                              teaching_version=0, at=day + 'T20:00:00+08:00'))))


def test_plan_questions_carry_status_and_join_recommendations(setup):
    store, s = setup
    first = s.save_question(None, question(title='First'))
    second = s.save_question(None, question(title='Second'))
    s.save_plan({'expected_version': 0, 'question_ids': [first['id'], second['id']]})
    s.save_draft(first['id'], {'expected_version': 0, 'answer': 'draft only', 'self_checks': []})

    b = s.bootstrap()
    assert b['candidates'] == []
    assert [q['id'] for q in b['plan_questions']] == [first['id'], second['id']]
    assert [q['plan_status'] for q in b['plan_questions']] == ['draft', 'untouched']
    assert [q['id'] for q in b['recommendations']] == [first['id'], second['id']]
    assert b['recommendations'][0]['sources'] == ['plan']
    assert b['recommendations'][0]['matched_knowledge_ids'] == ['K01']
    assert b['recommendations'][0]['recommendation_reasons'][0]['title']


def test_auto_refill_replaces_completed_plan_item(setup):
    store, s = setup
    first = s.save_question(None, question(title='First'))
    second = s.save_question(None, question(title='Second'))
    spare = s.save_question(None, question(title='Spare'))
    s.save_plan({'expected_version': 0, 'question_ids': [first['id'], second['id']]})

    s.submit(first['id'], {'expected_version': 0, 'question_version': 1, 'answer': 'done', 'self_checks': [0, 1]})

    b = s.bootstrap()
    assert b['plan']['question_ids'] == [spare['id'], second['id']]
    assert b['plan']['version'] == 2
    assert b['plans'][0]['question_ids'] == [spare['id'], second['id']]
    plan_ids = {r['id'] for r in b['recommendations'] if 'plan' in r['sources']}
    assert plan_ids == {spare['id'], second['id']}

    # The refilled item is a real, answerable plan entry.
    statuses = {q['id']: q['plan_status'] for q in b['plan_questions']}
    assert statuses == {spare['id']: 'untouched', second['id']: 'untouched'}


def test_refill_keeps_plan_when_no_replacement_exists(setup):
    store, s = setup
    only = s.save_question(None, question())
    s.save_plan({'expected_version': 0, 'question_ids': [only['id']]})

    s.submit(only['id'], {'expected_version': 0, 'question_version': 1, 'answer': 'done', 'self_checks': [0, 1]})

    b = s.bootstrap()
    assert b['plan']['question_ids'] == [only['id']]
    assert b['plan']['version'] == 1
    assert b['plan_questions'][0]['plan_status'] == 'completed'


def test_partial_self_check_does_not_refill(setup):
    store, s = setup
    first = s.save_question(None, question(title='First'))
    second = s.save_question(None, question(title='Second'))
    spare = s.save_question(None, question(title='Spare'))
    s.save_plan({'expected_version': 0, 'question_ids': [first['id'], second['id']]})

    result = s.submit(first['id'], {'expected_version': 0, 'question_version': 1, 'answer': 'partial', 'self_checks': [0]})

    assert result['submission']['completed'] is False
    assert s.bootstrap()['plan']['question_ids'] == [first['id'], second['id']]
    assert s.bootstrap()['plan']['version'] == 1
    assert spare['id'] not in s.bootstrap()['plan']['question_ids']


def test_default_plan_stays_dynamic_after_completion(setup):
    store, s = setup
    event(store)
    first = s.save_question(None, question(title='First'))
    second = s.save_question(None, question(title='Second'))
    third = s.save_question(None, question(title='Third'))
    assert len(s.bootstrap()['plan']['question_ids']) == 3

    s.submit(first['id'], {'expected_version': 0, 'question_version': 1, 'answer': 'done', 'self_checks': [0, 1]})

    b = s.bootstrap()
    assert b['plan']['version'] == 0, 'no explicit plan row is invented by completion'
    assert first['id'] not in b['plan']['question_ids']
    assert len(b['plan']['question_ids']) == 2


def test_scope_all_selects_every_active_knowledge(setup):
    store, s = setup
    k01 = s.save_question(None, question(title='K01 question', knowledge_ids=['K01']))
    k03 = s.save_question(None, question(title='K03 question', knowledge_ids=['K03']))

    b = s.bootstrap(scope_all=True)
    assert b['scope'] == {'mode': 'all', 'knowledge_ids': []}
    assert b['recommendation_source'] == 'all'
    assert {q['id'] for q in b['candidates']} == {k01['id'], k03['id']}
    assert b['candidates'][0]['recommendation_source'] == 'all'


def test_pending_submission_appears_in_recommendations(setup):
    store, s = setup
    q = s.save_question(None, question())
    s.submit(q['id'], {'expected_version': 0, 'question_version': 1, 'answer': 'partial', 'self_checks': [0]})

    b = s.bootstrap()
    assert b['candidates'] == []
    item = next(r for r in b['recommendations'] if r['id'] == q['id'])
    assert item['sources'] == ['pending']


def test_fallback_when_nothing_selected(setup):
    store, s = setup
    first = s.save_question(None, question(title='First'))
    second = s.save_question(None, question(title='Second'))

    b = s.bootstrap()
    assert b['candidates'] == []
    ids = [r['id'] for r in b['recommendations']]
    assert set(ids) == {first['id'], second['id']}
    assert [r['id'] for r in s.bootstrap()['recommendations']] == ids
    assert all(r['sources'] == ['fallback'] for r in b['recommendations'])
    assert b['plan']['question_ids'] == []


def test_fallback_skips_completed_and_counts_submissions(setup):
    store, s = setup
    done = s.save_question(None, question(title='Done'))
    fresh = s.save_question(None, question(title='Fresh'))
    s.submit(done['id'], {'expected_version': 0, 'question_version': 1, 'answer': 'done', 'self_checks': [0, 1]})

    b = s.bootstrap()
    ids = [r['id'] for r in b['recommendations']]
    assert done['id'] not in ids
    assert ids == [fresh['id']]
