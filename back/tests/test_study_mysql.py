"""Opt-in, UUID-owned study integration; collecting never reads MYSQL config.

Run only after lead authorization with MYSQL_TEST_ENABLE=1. No default Store().
"""
import json
import os
import re
import uuid
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from dataclasses import replace
from datetime import datetime, timezone
from threading import Event

import pytest

from back.app.db.dialects import MySQLDialect
from back.app.db.mysql import MySQLConfig, MySQLDatabase, base_tables, initialize, validate_schema
from back.app.db.repositories.store import Store
from back.app.db.learning_schema import upgrade_mysql as upgrade_learning
from back.app.db.study_schema import upgrade_mysql as upgrade_study
from back.app.learning.practice_seed import seed_questions
from back.app.services.assets import AssetService, ConflictError
from back.app.services.practice import PracticeService
from back.app.services.study import StudyService


LOCK_SQL = 'SELECT id FROM knowledge_nodes ORDER BY id FOR UPDATE'
LIVE = pytest.mark.skipif(os.getenv('MYSQL_TEST_ENABLE') != '1', reason='explicit isolated MySQL opt-in required')


def owned_schema(name, created):
    if name != created or re.fullmatch(r'ai_test_mysql_test_[0-9a-f]{32}', name) is None:
        raise ValueError('Refusing cleanup of an unowned test schema')


class ExplicitMySQLStore(Store):
    """Use repository methods without invoking Store's environment/default path."""
    def __init__(self, config, hook=None):
        owned_schema(config.database, config.database)
        self.path = None
        self.dialect = MySQLDialect()
        self.database = MySQLDatabase(config)
        self.hook = hook

    @contextmanager
    def connect(self):
        with self.database.connect() as db:
            db.execute('SET SESSION innodb_lock_wait_timeout=8')
            if self.hook is None:
                yield db
            else:
                hook = self.hook
                class Proxy:
                    def execute(self, sql, args=()):
                        hook('before', sql)
                        result = db.execute(sql, args)
                        hook('after', sql)
                        return result
                yield Proxy()


def original_rows(db):
    """Complete ordered-independent row receipts for original24 plus learning3."""
    tables = base_tables() | {'learning_progress','learning_plans','learning_schema_migrations'}
    return {table: sorted(json.dumps(dict(row), sort_keys=True, ensure_ascii=False) for row in db.execute(f'SELECT * FROM `{table}`')) for table in tables}


@pytest.fixture
def isolated():
    # This branch must precede from_env/connector invocation, even if fixture is called directly.
    if os.getenv('MYSQL_TEST_ENABLE') != '1':
        pytest.skip('explicit isolated MySQL opt-in required')
    base = MySQLConfig.from_env()
    name = 'ai_test_mysql_test_' + uuid.uuid4().hex
    config = replace(base, database=name)
    admin = MySQLDatabase(base, select_database=False)
    created = False
    try:
        owned_schema(name, name)
        with admin.connect() as db:
            db.execute(f'CREATE DATABASE `{name}` CHARACTER SET utf8mb4 COLLATE utf8mb4_0900_bin')
        created = True
        initialize(config, seed=True)
        upgrade_learning(config)
        store = ExplicitMySQLStore(config)
        with store.connect() as db:
            before = original_rows(db)
        upgrade_study(config)
        yield config, store, before
    finally:
        if created:
            owned_schema(config.database, name)
            with admin.connect() as db:
                db.execute(f'DROP DATABASE `{name}`')


def services(store):
    clock = lambda: datetime(2026, 12, 2, 8, tzinfo=timezone.utc)
    return AssetService(store), StudyService(store, clock), PracticeService(store, clock)


def question(**changes):
    body = dict(expected_version=0, status='published', title='Integration-only boundary reference',
                prompt='Explain adjacent values for a documented 1..5 range.', knowledge_ids=['K01','K03'],
                reference_answer='Teaching reference: 0, 1, 5, 6; justify the documented boundary.',
                explanation='Integration fixture, not a correctness oracle.', rubric=['Explain boundary'], hints=[], mistakes=[])
    body.update(changes)
    return body


def test_owned_cleanup_guard_offline():
    name = 'ai_test_mysql_test_' + 'a'*32
    owned_schema(name, name)
    for bad in ('ai_test_revelution', name+'x', name.upper(), 'ai_test_mysql_test_'+'b'*32):
        with pytest.raises(ValueError):
            owned_schema(bad, name)


@LIVE
def test_upgrade_preserves_originals_and_user_edits(isolated):
    config, store, before = isolated
    assets, study, practice = services(store)
    with store.connect() as db:
        validate_schema(db)
        after = original_rows(db)
        for table, rows in before.items():
            if table in ('knowledge_nodes','asset_revisions'):
                assert set(rows) <= set(after[table])
                assert len(after[table]) == len(rows) + 4
            else:
                assert after[table] == rows
        assert db.execute('SELECT COUNT(*) FROM study_catalog_links').fetchone()[0] == 16
        assert db.execute('SELECT COUNT(*) FROM knowledge_teaching').fetchone()[0] == 16
        assert db.execute('SELECT COUNT(*) FROM practice_questions').fetchone()[0] == 0
    saved = study.save_content('K01', dict(expected_version=1, sections=[], examples=['user example'], key_points=[], mistakes=[], confusions=[], checklist=[]))
    assets.update('knowledge', 'K03', dict(expected_version=1, title='User state teaching title', content='User canonical content'))
    assert seed_questions(store) == 6
    first = practice.bootstrap()['questions'][0]
    edited = practice.save_question(first['id'], question(expected_version=first['version'], title='User question', knowledge_ids=['K01']))
    upgrade_study(config)
    upgrade_study(config)
    assert seed_questions(store) == 0
    assert next(x for x in study.bootstrap()['knowledge'] if x['id']=='K01') == saved
    assert next(x for x in practice.bootstrap()['questions'] if x['id']==first['id']) == edited
    assert assets.get('knowledge', 'K03')['content'] == 'User canonical content'


@LIVE
def test_canonical_events_cas_plans_and_immutable_snapshots(isolated):
    _, store, _ = isolated
    assets, study, practice = services(store)
    asset = assets.create('knowledge', dict(title='Isolated integration knowledge', summary='Isolated test fixture', content='Original canonical body', examples='Original example', pitfalls='Original pitfall'))
    kid = asset['id']
    assert study.bootstrap()['today_studied'] == []
    assert next(x for x in study.bootstrap()['knowledge'] if x['id']==kid)['asset_content'] == asset['content']
    event = study.mark_today(kid)
    assert study.mark_today(kid) == event
    assert practice.bootstrap()['unmatched_knowledge'][0]['id'] == kid
    with pytest.raises(ValueError): practice.save_question(None, question(reference_answer=''))
    q = practice.save_question(None, question(knowledge_ids=[kid,'K01']))
    study.mark_today('K01')
    candidates = practice.bootstrap()['candidates']
    assert [c['id'] for c in candidates].count(q['id']) == 1
    assert set(next(c for c in candidates if c['id']==q['id'])['matched_knowledge_ids']) == {kid,'K01'}
    assert practice.save_plan(dict(expected_version=0,question_ids=[]))['question_ids'] == []
    assert practice.bootstrap()['plan']['question_ids'] == []
    draft = practice.save_draft(q['id'], dict(expected_version=0, answer='My justified answer', self_checks=[0]))
    with pytest.raises(ConflictError): practice.save_draft(q['id'], dict(expected_version=0, answer='stale', self_checks=[]))
    result = practice.submit(q['id'], dict(expected_version=draft['version'], question_version=q['version'], answer='My justified answer', self_checks=[0]))
    snap = result['submission']
    assert snap['question']['reference_answer'] == q['reference_answer']
    old = next(x for x in snap['knowledge'] if x['id']==kid)
    assert old['content'] == asset['content'] and old['examples'] == asset['examples'] and old['pitfalls'] == asset['pitfalls']
    assert old['asset_version'] == 1 and old['teaching_version'] == 0
    assets.update('knowledge', kid, dict(expected_version=1, content='Changed canonical body', status='archived'))
    assert study.mark_today('K01')['knowledge_id'] == 'K01'
    with pytest.raises(KeyError): study.mark_today(kid)
    assert next(s for s in practice.bootstrap()['submissions'] if s['id']==snap['id']) == snap


@LIVE
@pytest.mark.parametrize('winner', ['asset','practice'])
def test_relation_update_submission_serializes_without_lock_cycle(isolated, winner):
    """Event-controlled lock-order contract, not a timing-based deadlock claim.

    Winner holds the full sorted canonical lock, loser reaches that SQL before
    winner commits. Old owner-first AssetService fails the required milestone.
    """
    config, setup_store, _ = isolated
    assets, _, practice = services(setup_store)
    q = practice.save_question(None, question(knowledge_ids=['K03']))
    held, release, attempted = Event(), Event(), Event()

    def hook(role):
        def observe(stage, sql):
            if sql != LOCK_SQL: return
            if role == winner and stage == 'after':
                held.set()
                assert release.wait(12), 'winner was not released'
            elif role != winner and stage == 'before':
                attempted.set()
        return observe

    asset_store = ExplicitMySQLStore(config, hook('asset'))
    practice_store = ExplicitMySQLStore(config, hook('practice'))
    def edit():
        return AssetService(asset_store).update('knowledge', 'K03', dict(expected_version=1, content='Serialized relation edit', related_ids=['K01']))
    def submit():
        return services(practice_store)[2].submit(q['id'], dict(expected_version=0, question_version=q['version'], answer='Concurrency fixture answer', self_checks=[0]))
    actions = {'asset':edit, 'practice':submit}
    with ThreadPoolExecutor(max_workers=2) as pool:
        first = pool.submit(actions[winner])
        try:
            assert held.wait(12), 'winner did not acquire sorted canonical prelock'
            second = pool.submit(actions['practice' if winner=='asset' else 'asset'])
            assert attempted.wait(12), 'loser did not attempt sorted canonical prelock before source lock'
        finally:
            release.set()
        first_result = first.result(timeout=20)
        second_result = second.result(timeout=20)
    submission = (first_result if winner=='practice' else second_result)['submission']
    snapshot = next(k for k in submission['knowledge'] if k['id']=='K03')
    assert snapshot['asset_version'] == (2 if winner=='asset' else 1)
    assert (snapshot['content']=='Serialized relation edit') == (winner=='asset')
    current = assets.get('knowledge', 'K03')
    assert current['version'] == 2 and current['related_ids'] == ['K01']
