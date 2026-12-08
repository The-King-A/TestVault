"""Explicit content expansion against disposable SQLite only; no default Store."""
import json
from contextlib import contextmanager

import pytest

from back.app.db import study_schema
from back.app.db.repositories.store import Store
from back.app.learning.catalog import load_catalog
from back.app.learning.study_mapping import initialize_catalog


@pytest.fixture
def legacy_store(tmp_path):
    store = Store(tmp_path / 'expansion.db')
    catalog = load_catalog()
    legacy = dict(catalog, knowledge=catalog['knowledge'][:6])
    with store.connect() as db:
        for ddl in study_schema.SQLITE_DDL:
            db.execute(ddl)
        db.execute('INSERT INTO study_schema_migrations VALUES (?,?)',
                   (study_schema.VERSION, study_schema._schema_hash(db, 'sqlite')))
        initialize_catalog(db, legacy)
        db.execute("UPDATE knowledge_teaching SET version=7,body_json=? WHERE knowledge_id='K01'",
                   (json.dumps({'sections': ['user teaching']}),))
        db.execute("INSERT INTO practice_questions VALUES ('study-question-T01',8,'draft','{\"title\":\"user question\"}')")
        db.execute("INSERT INTO practice_drafts VALUES ('study-question-T01',2,'{\"answer\":\"mine\"}')")
        db.execute("INSERT INTO practice_submissions VALUES ('receipt','study-question-T01','{\"snapshot\":\"mine\"}')")
        db.execute("INSERT INTO knowledge_learning_records VALUES ('K01',3,'{\"note\":\"mine\"}')")
    return store


def receipt(store):
    tables = ('knowledge_nodes', 'asset_revisions', *study_schema.TABLES)
    with store.connect() as db:
        return {table: sorted(tuple(row) for row in db.execute('SELECT * FROM '+table)) for table in tables}


def expand(store):
    from back.tools.expand_study import expand_study
    return expand_study(store)


def test_initialize_links_are_idempotent(legacy_store):
    catalog = load_catalog()
    legacy = dict(catalog, knowledge=catalog['knowledge'][:6])
    before = receipt(legacy_store)
    with legacy_store.connect() as db:
        initialize_catalog(db, legacy)
    assert receipt(legacy_store) == before


def test_expansion_adds_ten_and_preserves_all_user_rows_without_ddl(legacy_store):
    before = receipt(legacy_store)
    statements = []
    original_connect = legacy_store.connect
    @contextmanager
    def traced_connect():
        with original_connect() as db:
            db.set_trace_callback(statements.append)
            yield db
    legacy_store.connect = traced_connect
    assert expand(legacy_store) == {'links': 10, 'teaching': 10, 'questions': 10}
    after = receipt(legacy_store)
    assert len(after['study_catalog_links']) == 16
    assert len(after['knowledge_teaching']) == 16
    assert len(after['practice_questions']) == 11
    for table in before:
        assert set(before[table]) <= set(after[table]), table
    for table in ('knowledge_nodes', 'asset_revisions', 'knowledge_learning_records',
                  'practice_drafts', 'practice_submissions', 'study_schema_migrations'):
        assert after[table] == before[table], table
    assert not any(sql.lstrip().upper().startswith(('CREATE ', 'ALTER ', 'DROP ')) for sql in statements)
    assert sum(sql.upper().startswith('BEGIN') for sql in statements) == 1
    assert expand(legacy_store) == {'links': 0, 'teaching': 0, 'questions': 0}
    assert receipt(legacy_store) == after


@pytest.mark.parametrize('tamper', [
    "UPDATE study_catalog_links SET knowledge_id='K03' WHERE catalog_id='K02'",
    "INSERT INTO study_catalog_links VALUES ('K16','K01')",
    "UPDATE knowledge_nodes SET summary='conflicting summary' WHERE id='K12'",
    "UPDATE knowledge_nodes SET status='archived' WHERE id='K02'",
])
def test_conflicts_are_rejected_without_partial_writes(legacy_store, tamper):
    with legacy_store.connect() as db:
        db.execute(tamper)
    before = receipt(legacy_store)
    with pytest.raises(ValueError, match='conflict|archived'):
        expand(legacy_store)
    assert receipt(legacy_store) == before


def test_initialize_validates_all_links_before_any_insert(legacy_store):
    with legacy_store.connect() as db:
        db.execute("INSERT INTO study_catalog_links VALUES ('K16','K01')")
        before = db.total_changes
        with pytest.raises(ValueError, match='mapping.*conflict'):
            initialize_catalog(db, load_catalog())
        assert db.total_changes == before


def test_missing_extension_refused_without_creation(tmp_path):
    store = Store(tmp_path / 'missing.db')
    with pytest.raises(ValueError, match='extension.*required'):
        expand(store)
    with store.connect() as db:
        assert not study_schema.extension_present(db, 'sqlite')


def test_late_question_failure_rolls_back_teaching_and_links(legacy_store, monkeypatch):
    from back.app.learning import practice_library
    original = practice_library.PracticeService._write_question
    def fail_on_last(self, db, qid, data, old=None):
        if qid == 'study-question-L10':
            raise ValueError('injected final question failure')
        return original(self, db, qid, data, old)
    monkeypatch.setattr(practice_library.PracticeService, '_write_question', fail_on_last)
    before = receipt(legacy_store)
    with pytest.raises(ValueError, match='injected final'):
        expand(legacy_store)
    assert receipt(legacy_store) == before


@pytest.mark.parametrize('kid', ['K02', 'K04', 'K05', 'K06', 'K07', 'K08', 'K09', 'K10', 'K11', 'K12'])
def test_new_reused_identity_conflicts_fail_before_any_write(legacy_store, kid):
    with legacy_store.connect() as db:
        db.execute('UPDATE knowledge_nodes SET title=? WHERE id=?', ('unreviewed title', kid))
    before = receipt(legacy_store)
    with pytest.raises(ValueError, match='semantic asset conflict'):
        expand(legacy_store)
    assert receipt(legacy_store) == before


def test_reviewed_exact_k01_summary_survives_expansion(legacy_store):
    from back.app.learning.study_mapping import _REVIEWED_REUSED_ALTERNATIVES
    title, summary = next(iter(_REVIEWED_REUSED_ALTERNATIVES['K01']))
    with legacy_store.connect() as db:
        db.execute("UPDATE knowledge_nodes SET title=?,summary=?,content='my content',version=4 WHERE id='K01'", (title, summary))
    before = receipt(legacy_store)
    assert expand(legacy_store)['questions'] == 10
    after = receipt(legacy_store)
    assert after['knowledge_nodes'] == before['knowledge_nodes']
    assert after['asset_revisions'] == before['asset_revisions']


def test_cli_help_does_not_read_mysql_config(monkeypatch, capsys):
    from back.app.db.mysql import MySQLConfig
    from back.tools import expand_study
    def unexpected_config(*args):
        raise AssertionError('help must not read config')
    monkeypatch.setattr(MySQLConfig, 'from_env', unexpected_config)
    monkeypatch.setattr('sys.argv', ['expand_study', '--help'])
    with pytest.raises(SystemExit) as exc:
        expand_study.main()
    assert exc.value.code == 0
    assert 'content-only' in capsys.readouterr().out


def test_cli_failure_never_prints_connection_details(monkeypatch, capsys):
    from back.app.db.mysql import MySQLConfig
    from back.tools import expand_study
    def rejected_config(*args):
        raise ValueError('sensitive diagnostic sentinel')
    monkeypatch.setattr(MySQLConfig, 'from_env', rejected_config)
    monkeypatch.setattr('sys.argv', ['expand_study'])
    with pytest.raises(SystemExit) as exc:
        expand_study.main()
    assert exc.value.code == 1
    output = capsys.readouterr()
    assert 'sensitive diagnostic sentinel' not in output.out + output.err
    assert 'refused/failed' in output.err


def test_mysql_serializes_before_any_snapshot_read(monkeypatch):
    """A locking read must precede extension validation's ordinary ledger read."""
    from types import SimpleNamespace
    from back.tools import expand_study
    calls = []
    lock = 'SELECT version FROM study_schema_migrations WHERE version=1 FOR UPDATE'
    class Result:
        def fetchone(self):
            return (1,)
    class Database:
        def execute(self, sql, args=()):
            calls.append(sql)
            return Result()
    @contextmanager
    def connect():
        yield Database()
    class Dialect:
        name = 'mysql'
        def begin(self, db, write=False):
            assert write
            calls.append('BEGIN')
    def validate(db, dialect):
        assert dialect == 'mysql'
        calls.append('ordinary extension snapshot read')
        assert calls[:2] == ['BEGIN', lock]
        raise ValueError('deterministic stop after ordering assertion')
    monkeypatch.setattr(expand_study, 'extension_present', validate)
    with pytest.raises(ValueError, match='deterministic stop'):
        expand_study.expand_study(SimpleNamespace(connect=connect, dialect=Dialect()))
    assert calls == ['BEGIN', lock, 'ordinary extension snapshot read']


def test_mysql_missing_ledger_storage_error_is_not_swallowed(monkeypatch):
    from types import SimpleNamespace
    from back.tools import expand_study
    calls = []
    failure = RuntimeError('sanitized storage failure')
    class Database:
        def execute(self, sql):
            calls.append(sql)
            raise failure
    @contextmanager
    def connect():
        try:
            yield Database()
        except RuntimeError:
            calls.append('rollback boundary')
            raise
    class Dialect:
        name = 'mysql'
        def begin(self, db, write=False):
            calls.append('BEGIN')
    def forbidden(*args):
        raise AssertionError('must stop at failed serialization lock')
    monkeypatch.setattr(expand_study, 'extension_present', forbidden)
    with pytest.raises(RuntimeError) as exc:
        expand_study.expand_study(SimpleNamespace(connect=connect, dialect=Dialect()))
    assert exc.value is failure
    assert calls == ['BEGIN',
                     'SELECT version FROM study_schema_migrations WHERE version=1 FOR UPDATE',
                     'rollback boundary']


def test_every_reused_identity_is_frozen(legacy_store):
    from back.app.learning.study_mapping import CATALOG_MAPPING, _REUSED
    from back.app.db.seeds.builtin import KNOWLEDGE
    builtins = {item['id']: (item['title'], item['summary']) for item in KNOWLEDGE}
    assert len(CATALOG_MAPPING) == 16
    assert set(_REUSED) == set(builtins)
    assert _REUSED == builtins
