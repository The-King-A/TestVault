"""Opt-in expansion tests; no config/connector access on import or default skip.

MYSQL_TEST_ENABLE=1 authorizes UUID-owned disposable schemas only. Never run this
module live without separate operator authorization. No default Store() is used.
"""
import json
import os
import uuid
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from threading import Event

import pytest

from back.app.db import study_schema
from back.app.db.learning_schema import upgrade_mysql as upgrade_learning
from back.app.db.mysql import MySQLConfig, MySQLDatabase, base_tables, initialize
from back.app.learning.catalog import load_catalog
from back.app.learning.study_mapping import initialize_catalog
from back.tests.test_study_mysql import ExplicitMySQLStore, owned_schema
from back.tools.expand_study import expand_study

LIVE = pytest.mark.skipif(os.getenv('MYSQL_TEST_ENABLE') != '1',
                          reason='explicit isolated MySQL opt-in required')
CHANGED = {'knowledge_teaching', 'study_catalog_links', 'practice_questions',
           'practice_question_knowledge'}
TABLES = base_tables() | {'learning_progress', 'learning_plans',
                         'learning_schema_migrations'} | set(study_schema.TABLES)


def quote(name):
    return '`' + name.replace('`', '``') + '`'


def snapshot(store):
    """Read all 37 tables on a fresh connection, including invisible columns."""
    with store.connect() as db:
        db.execute('START TRANSACTION WITH CONSISTENT SNAPSHOT, READ ONLY')
        names = {r[0] for r in db.execute(
            'SELECT table_name FROM information_schema.tables WHERE table_schema=DATABASE()')}
        assert names == TABLES and len(names) == 37
        result = {}
        for name in sorted(names):
            columns = [r[0] for r in db.execute('SHOW COLUMNS FROM ' + quote(name))]
            rows = db.execute('SELECT ' + ','.join(map(quote, columns)) + ' FROM ' + quote(name))
            result[name] = dict(
                rows=Counter(repr(tuple(row)) if not isinstance(row, dict)
                             else repr(tuple(row[c] for c in columns)) for row in rows),
                ddl=db.execute('SHOW CREATE TABLE ' + quote(name)).fetchone()[1],
                columns=[tuple(r.values()) for r in db.execute(
                    'SELECT * FROM information_schema.columns WHERE table_schema=DATABASE() '
                    'AND table_name=? ORDER BY ordinal_position', (name,))],
                triggers=[tuple(r.values()) for r in db.execute(
                    'SELECT * FROM information_schema.triggers WHERE trigger_schema=DATABASE() '
                    'AND event_object_table=? ORDER BY trigger_name', (name,))])
        return result


def assert_expansion_preserved(before, after):
    assert set(before) == set(after) == TABLES
    assert len(TABLES - CHANGED) == 35
    for name in TABLES:
        for field in ('ddl', 'columns', 'triggers'):
            assert after[name][field] == before[name][field], (name, field)
        assert not (before[name]['rows'] - after[name]['rows']), name
        if name not in CHANGED:
            assert after[name]['rows'] == before[name]['rows'], name
    for name, delta in {'knowledge_teaching': 10, 'study_catalog_links': 10,
                        'practice_questions': 10, 'practice_question_knowledge': 16}.items():
        assert sum((after[name]['rows'] - before[name]['rows']).values()) == delta, name


@pytest.fixture
def legacy_mysql():
    # Guard BEFORE from_env, database construction, or any connector invocation.
    if os.getenv('MYSQL_TEST_ENABLE') != '1':
        pytest.skip('explicit isolated MySQL opt-in required')
    base = MySQLConfig.from_env()
    name = 'ai_test_mysql_test_' + uuid.uuid4().hex
    config = replace(base, database=name)
    owned_schema(config.database, name)
    admin = MySQLDatabase(base, select_database=False)
    attempted = False
    try:
        with admin.connect() as db:
            assert not db.execute('SELECT 1 FROM information_schema.schemata WHERE schema_name=?',
                                  (name,)).fetchone(), 'UUID schema collision'
            # After absence is established, cleanup is safe even if CREATE loses its response.
            attempted = True
            db.execute('CREATE DATABASE ' + quote(name) +
                       ' CHARACTER SET utf8mb4 COLLATE utf8mb4_0900_bin')
        initialize(config, seed=True)
        upgrade_learning(config)
        store = ExplicitMySQLStore(config)
        with store.connect() as db:
            # Build a genuine old-six fixture; current upgrade would seed all16.
            for ddl in study_schema.MYSQL_DDL:
                db.execute(ddl)
            db.execute('INSERT INTO study_schema_migrations VALUES (?,?)',
                       (study_schema.VERSION, study_schema._schema_hash(db, 'mysql')))
            catalog = load_catalog()
            initialize_catalog(db, dict(catalog, knowledge=catalog['knowledge'][:6]))
            db.execute("UPDATE knowledge_teaching SET version=7,body_json=? WHERE knowledge_id='K01'",
                       (json.dumps({'sections': ['user teaching']}),))
            db.execute("INSERT INTO practice_questions VALUES ('study-question-T01',8,'draft',?)",
                       (json.dumps({'title': 'user question'}),))
            db.execute("INSERT INTO practice_question_knowledge VALUES ('study-question-T01','K01')")
            db.execute("INSERT INTO practice_drafts VALUES ('study-question-T01',2,?)",
                       (json.dumps({'answer': 'mine'}),))
            db.execute("INSERT INTO practice_submissions VALUES ('receipt','study-question-T01',?)",
                       (json.dumps({'snapshot': 'immutable mine'}),))
            db.execute("INSERT INTO knowledge_learning_records VALUES ('K01',3,?)",
                       (json.dumps({'note': 'mine'}),))
            db.execute("INSERT INTO knowledge_study_events VALUES ('K01','2026-12-03',?)",
                       (json.dumps({'knowledge_id': 'K01'}),))
            db.execute("INSERT INTO practice_daily_plans VALUES ('2026-12-03',2,?)",
                       (json.dumps({'question_ids': ['study-question-T01']}),))
        yield config, store
    finally:
        if attempted:
            owned_schema(config.database, name)
            with admin.connect() as db:
                db.execute('DROP DATABASE IF EXISTS ' + quote(name))


def test_offline_fixture_guard_precedes_config(monkeypatch):
    monkeypatch.setattr(os, 'getenv', lambda *args: None)
    def forbidden(*args, **kwargs):
        raise AssertionError('disabled fixture read config/connected')
    monkeypatch.setattr(MySQLConfig, 'from_env', forbidden)
    monkeypatch.setattr(MySQLDatabase, 'connect', forbidden)
    fixture = legacy_mysql.__wrapped__()
    with pytest.raises(pytest.skip.Exception):
        next(fixture)


def test_offline_owned_guard_never_accepts_formal_database():
    owned = 'ai_test_mysql_test_' + 'a' * 32
    owned_schema(owned, owned)
    for target in ('ai_test_revelution', owned + 'x', 'ai_test_mysql_test_' + 'b' * 32):
        with pytest.raises(ValueError):
            owned_schema(target, owned)


def test_offline_preservation_comparator_detects_changes():
    from copy import deepcopy
    before = {name: dict(rows=Counter({'original': 1}), ddl='unchanged',
                         columns=[('id',)], triggers=[]) for name in TABLES}
    after = deepcopy(before)
    for name, delta in {'knowledge_teaching': 10, 'study_catalog_links': 10,
                        'practice_questions': 10, 'practice_question_knowledge': 16}.items():
        after[name]['rows']['new'] = delta
    assert_expansion_preserved(before, after)
    for table, field, value in [
        ('knowledge_nodes', 'rows', Counter({'changed user body': 1})),
        ('asset_revisions', 'rows', Counter()),
        ('practice_submissions', 'rows', Counter({'original': 1, 'unexpected': 1})),
        ('knowledge_teaching', 'rows', Counter({'new': 11})),
        ('study_catalog_links', 'ddl', 'changed DDL'),
        ('practice_questions', 'columns', [('changed',)]),
        ('knowledge_nodes', 'triggers', ['changed trigger']),
    ]:
        damaged = deepcopy(after)
        damaged[table][field] = value
        with pytest.raises(AssertionError):
            assert_expansion_preserved(before, damaged)


@LIVE
def test_mysql_expansion_preserves_33_tables_and_commits_repeat_zero(legacy_mysql):
    config, store = legacy_mysql
    before = snapshot(store)
    assert sum(before['study_catalog_links']['rows'].values()) == 6
    assert sum(before['knowledge_teaching']['rows'].values()) == 6
    assert expand_study(store) == {'links': 10, 'teaching': 10, 'questions': 10}
    # Fresh independently constructed store proves committed visibility, not a
    # read through the transaction that just performed inserts.
    reader = ExplicitMySQLStore(config)
    after = snapshot(reader)
    assert_expansion_preserved(before, after)
    assert sum(after['study_catalog_links']['rows'].values()) == 16
    assert sum(after['knowledge_teaching']['rows'].values()) == 16
    with reader.connect() as db:
        questions = {r[0] for r in db.execute("SELECT id FROM practice_questions WHERE id LIKE 'study-question-L%'")}
        assert questions == {f'study-question-L{i:02}' for i in range(1, 11)}
    assert expand_study(reader) == {'links': 0, 'teaching': 0, 'questions': 0}
    assert snapshot(ExplicitMySQLStore(config)) == after


@LIVE
def test_mysql_late_l10_failure_rolls_back_all_content(legacy_mysql, monkeypatch):
    from back.app.learning.practice_library import PracticeService
    config, store = legacy_mysql
    before = snapshot(store)
    original = PracticeService._write_question
    completed = []
    def fail_last(self, db, qid, data, old=None):
        if qid == 'study-question-L10':
            raise ValueError('injected final question failure')
        result = original(self, db, qid, data, old)
        completed.append(qid)
        return result
    monkeypatch.setattr(PracticeService, '_write_question', fail_last)
    with pytest.raises(ValueError, match='injected final'):
        expand_study(store)
    assert completed == [f'study-question-L{i:02}' for i in range(1, 10)]
    assert snapshot(ExplicitMySQLStore(config)) == before


@LIVE
def test_mysql_two_expansions_serialize_and_second_adds_zero(legacy_mysql):
    config, setup = legacy_mysql
    before = snapshot(setup)
    held, release, attempted = Event(), Event(), Event()
    ledger_lock = 'SELECT version FROM study_schema_migrations WHERE version=1 FOR UPDATE'
    first_sql, second_sql = [], []
    def hook(role):
        def observe(stage, sql):
            if stage == 'before':
                (first_sql if role == 'first' else second_sql).append(sql)
            if sql != ledger_lock:
                return
            if role == 'first' and stage == 'after':
                held.set()
                assert release.wait(12), 'first expansion was not released'
            elif role == 'second' and stage == 'before':
                attempted.set()
        return observe
    first_store = ExplicitMySQLStore(config, hook('first'))
    second_store = ExplicitMySQLStore(config, hook('second'))
    with ThreadPoolExecutor(max_workers=2) as pool:
        first = pool.submit(expand_study, first_store)
        try:
            assert held.wait(12), 'first expansion did not acquire ledger lock'
            second = pool.submit(expand_study, second_store)
            assert attempted.wait(12), 'second expansion did not attempt ledger lock'
            assert not second.done(), 'second expansion completed while first held ledger lock'
        finally:
            release.set()
        assert first.result(timeout=20) == {'links': 10, 'teaching': 10, 'questions': 10}
        assert second.result(timeout=20) == {'links': 0, 'teaching': 0, 'questions': 0}
    for statements in (first_sql, second_sql):
        knowledge = 'SELECT id FROM knowledge_nodes ORDER BY id FOR UPDATE'
        links = 'SELECT catalog_id FROM study_catalog_links ORDER BY catalog_id FOR UPDATE'
        assert statements.index(ledger_lock) < statements.index(knowledge) < statements.index(links)
        assert sum(sql.upper().startswith('START TRANSACTION') for sql in statements) == 1
        assert not any(sql.lstrip().upper().startswith(('CREATE ', 'ALTER ', 'DROP ')) for sql in statements)
    assert_expansion_preserved(before, snapshot(ExplicitMySQLStore(config)))
