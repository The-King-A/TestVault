"""Study DDL tests: every Store has an explicit disposable SQLite path."""
import importlib.util
import json
import sqlite3

import pytest

from back.app.db.repositories.store import Store


def schema():
    assert importlib.util.find_spec('back.app.db.study_schema') is not None, 'study schema implementation missing'
    from back.app.db import study_schema
    return study_schema


@pytest.fixture
def store(tmp_path):
    return Store(tmp_path / 'study.db')


def test_explicit_upgrade_contract_and_idempotence(store):
    s = schema()
    with store.connect() as db:
        assert not s.extension_present(db, 'sqlite')
        original = [tuple(r) for r in db.execute('SELECT * FROM knowledge_nodes ORDER BY id')]
    s.upgrade(store)
    with store.connect() as db:
        assert s.extension_present(db, 'sqlite')
        db.execute("UPDATE knowledge_teaching SET body_json='{\"sections\":[\"user\"]}' WHERE knowledge_id='K01'")
        db.execute("INSERT INTO knowledge_learning_records VALUES ('K01',1,'{\"note\":\"mine\"}')")
        db.execute("INSERT INTO practice_questions VALUES ('q',1,'draft','{}')")
        db.execute("INSERT INTO practice_daily_plans VALUES ('2026-12-02',1,'{\"question_ids\":[] }')")
    s.upgrade(store)
    with store.connect() as db:
        assert [tuple(r) for r in db.execute("SELECT * FROM knowledge_nodes WHERE id LIKE 'K%' ORDER BY id")] == original
        assert json.loads(db.execute("SELECT body_json FROM knowledge_teaching WHERE knowledge_id='K01'").fetchone()[0]) == {'sections':['user']}
        assert db.execute("SELECT version FROM knowledge_teaching WHERE knowledge_id='K01'").fetchone()[0] == 1
        assert db.execute('SELECT COUNT(*) FROM knowledge_learning_records').fetchone()[0] == 1
        assert db.execute('SELECT COUNT(*) FROM practice_questions').fetchone()[0] == 1
        assert db.execute('SELECT COUNT(*) FROM study_catalog_links').fetchone()[0] == 16
        assert db.execute('PRAGMA foreign_key_check').fetchall() == []


def test_event_unique_and_real_foreign_keys(store):
    s = schema(); s.upgrade(store)
    with store.connect() as db:
        db.execute("INSERT INTO knowledge_study_events VALUES ('K01','2026-12-02','{}')")
        with pytest.raises(sqlite3.IntegrityError):
            db.execute("INSERT INTO knowledge_study_events VALUES ('K01','2026-12-02','{}')")
        db.execute("INSERT INTO knowledge_study_events VALUES ('K01','2026-12-03','{}')")
        for statement in ["INSERT INTO knowledge_teaching VALUES ('unknown',1,'{}')", "INSERT INTO knowledge_learning_records VALUES ('unknown',1,'{}')", "INSERT INTO knowledge_study_events VALUES ('unknown','2026-12-02','{}')", "INSERT INTO practice_question_knowledge VALUES ('unknown','K01')", "INSERT INTO practice_drafts VALUES ('unknown',1,'{}')", "INSERT INTO practice_submissions VALUES ('s','unknown','{}')", "INSERT INTO study_catalog_links VALUES ('unknown','unknown')"]:
            with pytest.raises(sqlite3.IntegrityError): db.execute(statement)
        assert db.execute('SELECT COUNT(*) FROM knowledge_study_events').fetchone()[0] == 2


@pytest.mark.parametrize('table', ['knowledge_teaching','knowledge_learning_records','knowledge_study_events','practice_questions','practice_question_knowledge','practice_drafts','practice_submissions','practice_daily_plans','study_catalog_links','study_schema_migrations'])
def test_every_partial_extension_refused(store, table):
    s = schema()
    with store.connect() as db: db.execute(next(ddl for ddl in s.SQLITE_DDL if ddl.startswith('CREATE TABLE '+table+' ')))
    with pytest.raises(ValueError, match='partial|incompatible'): s.upgrade(store)


@pytest.mark.parametrize('tamper', ["ALTER TABLE knowledge_teaching ADD COLUMN surprise TEXT", "UPDATE study_schema_migrations SET schema_hash='bad'", "CREATE INDEX surprise ON knowledge_teaching(version)", "CREATE TRIGGER surprise AFTER INSERT ON knowledge_teaching BEGIN SELECT 1; END"])
def test_tampered_extension_refused(store, tamper):
    s = schema(); s.upgrade(store)
    with store.connect() as db: db.execute(tamper)
    with pytest.raises(ValueError, match='incompatible'): s.upgrade(store)


@pytest.mark.parametrize('learning', ['absent','complete','partial'])
def test_independent_learning_states(store, learning):
    from back.app.db.learning_schema import upgrade_sqlite, SQLITE_DDL
    s = schema()
    if learning == 'complete': upgrade_sqlite(store)
    if learning == 'partial':
        with store.connect() as db: db.execute(SQLITE_DDL[0])
        with pytest.raises(ValueError, match='partial|incompatible'): s.upgrade(store)
        return
    s.upgrade(store)
    with store.connect() as db: s.validate_schema(db, 'sqlite')


@pytest.mark.parametrize('tamper', ['DROP TABLE notes', 'ALTER TABLE knowledge_nodes ADD COLUMN surprise TEXT', 'CREATE TABLE mystery(id TEXT)', "UPDATE schema_migrations SET checksum='bad'"])
def test_base_incompatibility_preflight_changes_nothing(store, tamper):
    s = schema()
    with store.connect() as db: db.execute(tamper)
    with pytest.raises(ValueError, match='incompatible'): s.upgrade(store)
    with store.connect() as db: assert not s.extension_present(db, 'sqlite')


def test_completed_upgrade_allows_legitimate_user_asset_edits(store):
    s = schema(); s.upgrade(store)
    with store.connect() as db: db.execute("UPDATE knowledge_nodes SET title='my edited title' WHERE id='K03'")
    s.upgrade(store)
    with store.connect() as db:
        assert db.execute("SELECT title FROM knowledge_nodes WHERE id='K03'").fetchone()[0] == 'my edited title'


def test_new_sourced_assets_have_initial_full_revisions(store):
    from back.app.services.assets import AssetService
    s = schema(); s.upgrade(store)
    assets = AssetService(store)
    with store.connect() as db:
        rows = db.execute("SELECT asset_id,version,body_json FROM asset_revisions WHERE asset_id LIKE 'study-order-%'").fetchall()
    assert len(rows) == 4
    for row in rows:
        assert row['version'] == 1
        assert json.loads(row['body_json']) == assets.get('knowledge', row['asset_id'])


def test_semantic_mapping_never_assumes_equal_catalog_and_asset_ids(store):
    s = schema(); s.upgrade(store)
    with store.connect() as db:
        mapping = dict(db.execute('SELECT catalog_id,knowledge_id FROM study_catalog_links'))
        assert mapping['K02'] == 'K01'
        assert mapping['K03'] == 'K03'
        for cid in ('K01','K04','K05','K06'): assert mapping[cid].startswith('study-order-')
        assert db.execute('SELECT COUNT(*) FROM knowledge_teaching').fetchone()[0] == 16
        assert db.execute('SELECT COUNT(*) FROM practice_questions').fetchone()[0] == 0


def test_changed_seed_semantics_are_not_silently_reused(store):
    s = schema()
    with store.connect() as db: db.execute("UPDATE knowledge_nodes SET title='unrelated user topic' WHERE id='K03'")
    with pytest.raises(ValueError, match='semantic|mapping'): s.upgrade(store)
    with store.connect() as db: assert not s.extension_present(db, 'sqlite')


# Exact user-edited K01 identity reviewed from the pre-upgrade canonical export.
_REVIEWED_K01_SUMMARY = '识别有效与无效边界，覆盖边界本身及相邻值，并写明预期，以尽量少的测试用例覆盖全面的测试场景'


def test_reviewed_k01_edit_is_reused_without_overwriting_user_content(store):
    s = schema()
    with store.connect() as db:
        db.execute("UPDATE knowledge_nodes SET summary=?,content='user content',version=2,updated_at='user timestamp' WHERE id='K01'",
                   (_REVIEWED_K01_SUMMARY,))
        original = tuple(db.execute("SELECT * FROM knowledge_nodes WHERE id='K01'").fetchone())
        revisions = [tuple(row) for row in db.execute("SELECT * FROM asset_revisions WHERE asset_id='K01' ORDER BY version")]
    s.upgrade(store)
    s.upgrade(store)
    with store.connect() as db:
        assert tuple(db.execute("SELECT * FROM knowledge_nodes WHERE id='K01'").fetchone()) == original
        assert [tuple(row) for row in db.execute("SELECT * FROM asset_revisions WHERE asset_id='K01' ORDER BY version")] == revisions
        assert db.execute("SELECT knowledge_id FROM study_catalog_links WHERE catalog_id='K02'").fetchone()[0] == 'K01'


@pytest.mark.parametrize('kid,title,summary,status', [
    ('K01', 'unrelated user topic', _REVIEWED_K01_SUMMARY, 'active'),
    ('K01', '边界值分析', 'unrelated user summary', 'active'),
    ('K01', '边界值分析', '识别有效与无效边界，覆盖边界本身及相邻值，并写明预期，unreviewed topic', 'active'),
    ('K01', '边界值分析', _REVIEWED_K01_SUMMARY + '，unreviewed addition', 'active'),
    ('K01', '边界值分析', _REVIEWED_K01_SUMMARY + '。', 'active'),
    ('K01', '边界值分析', _REVIEWED_K01_SUMMARY, 'archived'),
    ('K03', '边界值分析', _REVIEWED_K01_SUMMARY, 'active'),
])
def test_unreviewed_mapping_edits_still_fail_before_ddl(store, kid, title, summary, status):
    s = schema()
    with store.connect() as db:
        db.execute('UPDATE knowledge_nodes SET title=?,summary=?,status=? WHERE id=?', (title, summary, status, kid))
        original = tuple(db.execute('SELECT * FROM knowledge_nodes WHERE id=?', (kid,)).fetchone())
    with pytest.raises(ValueError, match='semantic asset conflict|archived'):
        s.upgrade(store)
    with store.connect() as db:
        assert not s.extension_present(db, 'sqlite')
        assert tuple(db.execute('SELECT * FROM knowledge_nodes WHERE id=?', (kid,)).fetchone()) == original


def test_export_order_covers_all_study_keys():
    from back.app.db.dialects import MySQLDialect
    expected = {'knowledge_teaching':'knowledge_id', 'knowledge_learning_records':'knowledge_id', 'knowledge_study_events':'knowledge_id,study_date', 'practice_questions':'id', 'practice_question_knowledge':'question_id,knowledge_id', 'practice_drafts':'question_id', 'practice_submissions':'id', 'practice_daily_plans':'date', 'study_catalog_links':'catalog_id', 'study_schema_migrations':'version'}
    for table, key in expected.items(): assert MySQLDialect().export_order(table) == key


def test_seeded_teaching_contract_is_structured(store):
    s = schema(); s.upgrade(store)
    with store.connect() as db:
        for row in db.execute('SELECT body_json FROM knowledge_teaching'):
            body = json.loads(row[0])
            assert set(body) == {'sections','examples','key_points','mistakes','confusions','checklist'}
            assert body['sections'] and body['mistakes'] and body['checklist']
            assert all(isinstance(value, list) for value in body.values())


@pytest.mark.parametrize('learning', ['absent','complete','partial'])
@pytest.mark.parametrize('study', ['absent','complete','partial'])
def test_mysql_extension_state_matrix_without_connections(monkeypatch, learning, study):
    from back.app.db import mysql, learning_schema, study_schema
    names = set(mysql.base_tables())
    for state, tables in ((learning, learning_schema.TABLES), (study, study_schema.TABLES)):
        if state == 'complete': names.update(tables)
        if state == 'partial': names.add(tables[0])
    monkeypatch.setattr(learning_schema, 'validate_extension', lambda *_: None)
    monkeypatch.setattr(study_schema, 'validate_extension', lambda *_: None)
    class ReachedBase(Exception): pass
    class Result(list):
        def fetchall(self): return list(self)
    class DB:
        def execute(self, sql, args=()):
            if sql == 'SELECT version,schema_hash FROM study_schema_migrations':
                return Result([(study_schema.VERSION, 'x')])
            if sql == 'SELECT version,checksum FROM schema_migrations': raise ReachedBase()
            return Result([[name] for name in names])
    expected = ValueError if 'partial' in (learning, study) else ReachedBase
    with pytest.raises(expected): mysql.validate_schema(DB())


def test_every_nonempty_incomplete_study_subset_refused(store):
    # All 1022 partial states, with no DDL and no live connection: set completeness
    # is checked before any per-table metadata can be trusted.
    s = schema()
    class Result(list):
        def fetchall(self): return list(self)
    class DB:
        def __init__(self, names): self.names = names
        def execute(self, sql, args=()):
            if sql == 'SELECT version,schema_hash FROM study_schema_migrations': return Result()
            assert sql == "SELECT name FROM sqlite_master WHERE type='table'"
            return Result([[name] for name in self.names])
    for mask in range(1, (1 << len(s.TABLES))-1):
        names = [name for index,name in enumerate(s.TABLES) if mask & (1 << index)]
        with pytest.raises(ValueError, match='partial'): s.extension_present(DB(names), 'sqlite')


def test_mysql_validation_rejects_ledger_without_real_columns():
    from back.app.db.mysql import Row
    s = schema()
    class Result(list):
        def fetchall(self): return list(self)
        def fetchone(self): return self[0] if self else Row(version=2, schema_hash='forged')
    class EmptyShape:
        def execute(self, sql, args=()):
            if sql == 'SELECT version,schema_hash FROM study_schema_migrations':
                return Result([Row(version=2, schema_hash='forged')])
            return Result()
    with pytest.raises(ValueError, match='columns'):
        s.validate_extension(EmptyShape(), 'mysql')


@pytest.mark.parametrize('clause,expected', [
    ('(`version` > 0)', 'version'),
    ('(( VERSION > 0 ))', 'version'),
    ('json_valid(`body_json`)', 'json'),
    ("(`status` in (_utf8mb4\\'draft\\',_utf8mb4\\'published\\',_utf8mb4\\'archived\\'))", 'status'),
    ("status IN ('draft','published','archived')", 'status'),
    ("(`result` in (_utf8mb4\\'passed\\',_utf8mb4\\'failed\\',_utf8mb4\\'blocked\\'))", 'result'),
    ("result IN ('passed','failed','blocked')", 'result'),
    ("result IN ('passed','failed','blocked','skipped')", None),
    ('version >= 0', None), ('version > 1', None), ('version > 0 OR 1', None),
    ('json_valid(other_json)', None), ('NOT json_valid(body_json)', None),
    ("status IN ('DRAFT','published','archived')", None),
    ("status IN ('dr aft','published','archived')", None),
    ("status IN ('dr(a)ft','published','archived')", None),
    ("status IN ('_utf8mb4draft','published','archived')", None),
    ("status IN ('draft','published','archived') OR 1", None),
    ("status IN ('draft','published','archived') AND 1", None),
    ("status IN ('draft','published','archived'))", None),
    ("(status IN ('draft','published','archived')", None),
    (r"status IN (\'draft','published','archived')", None),
    ("status IN ('draft','published','archived', 'extra')", None),
])
def test_mysql_check_metadata_preserves_literal_semantics(clause, expected):
    assert schema()._mysql_check_kind(clause) == expected


def test_mysql_check_validation_requires_exact_enforced_set():
    s = schema()
    valid = [('(`version` > 0)', 'YES'), ('json_valid(`body_json`)', 'YES')]
    s._validate_mysql_checks(valid, ['version','json'])
    for rows in (valid[:1], valid+valid[:1], [(valid[0][0],'NO'),valid[1]], [('version > 1','YES'),valid[1]]):
        with pytest.raises(ValueError, match='enforced checks'):
            s._validate_mysql_checks(rows, ['version','json'])


def test_published_status_and_positive_version_constraints(store):
    s = schema(); s.upgrade(store)
    with store.connect() as db:
        for sql in ["INSERT INTO practice_questions VALUES ('q',0,'draft','{}')", "INSERT INTO practice_questions VALUES ('q',1,'invalid','{}')", "INSERT INTO knowledge_teaching VALUES ('K01',0,'{}')", "INSERT INTO knowledge_teaching VALUES ('K01',1,'not JSON')"]:
            with pytest.raises(sqlite3.IntegrityError): db.execute(sql)
