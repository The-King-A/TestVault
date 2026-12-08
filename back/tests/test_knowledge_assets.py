"""Reviewed lesson bodies: loader contract, initialization, and explicit fill tool."""
import json

import pytest

from back.app.db import study_schema
from back.app.db.repositories.store import Store
from back.app.learning.catalog import load_catalog
from back.app.learning.knowledge_assets import LIMITS, load_assets, lesson_body
from back.app.learning.study_mapping import CATALOG_MAPPING, initialize_catalog


def test_assets_cover_every_catalog_lesson_with_plain_text():
    assets = load_assets()
    catalog = load_catalog()
    assert sorted(assets) == sorted(item['id'] for item in catalog['knowledge'])
    for lesson_id, body in assets.items():
        assert set(body) == {'content', 'examples', 'pitfalls'}
        low, high = LIMITS['content']
        assert low <= len(body['content']) <= high
        low, high = LIMITS['examples']
        assert low <= len(body['examples']) <= high
        assert 3 <= len(body['pitfalls']) <= 5
        for text in (body['content'], body['examples'], *body['pitfalls']):
            assert '<' not in text and '>' not in text
            assert text.strip() == text


def test_assets_loader_rejects_bad_shapes(tmp_path, monkeypatch):
    import back.app.learning.knowledge_assets as module
    good = {'K01': dict(content='正' * 400, examples='例' * 200, pitfalls=['错' * 60] * 3)}
    path = tmp_path / 'assets.json'
    path.write_text(json.dumps(good, ensure_ascii=False), encoding='utf-8')
    monkeypatch.setattr(module, 'ASSETS_PATH', path)
    assert module.load_assets()['K01']['content'] == '正' * 400
    for broken in (dict(good, K01=dict(good['K01'], content='<b>x</b>')),
                   dict(good, K01=dict(good['K01'], pitfalls=['错'] * 9)),
                   dict(good, K01=dict(good['K01'], content='太短')),
                   dict(good, k1=good['K01']),
                   [good]):
        path.write_text(json.dumps(broken, ensure_ascii=False), encoding='utf-8')
        with pytest.raises(ValueError):
            module.load_assets()
    with pytest.raises(ValueError):
        module.lesson_body('K99')


def test_initialization_writes_reviewed_body_not_placeholder(tmp_path):
    store = Store(tmp_path / 'init.db')
    catalog = load_catalog()
    with store.connect() as db:
        for ddl in study_schema.SQLITE_DDL:
            db.execute(ddl)
        db.execute('INSERT INTO study_schema_migrations VALUES (?,?)',
                   (study_schema.VERSION, study_schema._schema_hash(db, 'sqlite')))
        initialize_catalog(db, catalog)
        rows = {r['id']: dict(r) for r in db.execute('SELECT * FROM knowledge_nodes')}
        assets = load_assets()
        created = [item for item in catalog['knowledge'] if CATALOG_MAPPING[item['id']].startswith('study-order-')]
        assert len(created) == 4
        for item in created:
            kid = CATALOG_MAPPING[item['id']]
            body = assets[item['id']]
            assert rows[kid]['content'] == body['content']
            assert rows[kid]['examples'] == body['examples']
            assert rows[kid]['pitfalls'] == '\n'.join(body['pitfalls'])
        # Pre-existing seed rows are never overwritten by initialization; the
        # explicit fill tool is what completes them.
        assert rows['K02']['content'] == ''
        revisions = db.execute("SELECT asset_id,change_reason FROM asset_revisions WHERE asset_type='knowledge'").fetchall()
        assert {r['asset_id'] for r in revisions} == {CATALOG_MAPPING[i['id']] for i in created}
        first = db.execute('SELECT body_json FROM asset_revisions LIMIT 1').fetchone()
        assert 'content' in json.loads(first['body_json'])


def legacy_store(tmp_path):
    """A pre-fix database: placeholder content, empty examples/pitfalls."""
    store = Store(tmp_path / 'legacy.db')
    catalog = load_catalog()
    with store.connect() as db:
        for ddl in study_schema.SQLITE_DDL:
            db.execute(ddl)
        db.execute('INSERT INTO study_schema_migrations VALUES (?,?)',
                   (study_schema.VERSION, study_schema._schema_hash(db, 'sqlite')))
        initialize_catalog(db, catalog, bodies={item['id']: dict(
            content='Source: learning/catalog.json ' + item['id'] + '; ' + item['summary'],
            examples='', pitfalls=[]) for item in catalog['knowledge']})
    return store


def test_fill_dry_run_changes_nothing_and_apply_fills_all(tmp_path):
    from back.tools import fill_knowledge_content as tool
    store = legacy_store(tmp_path)
    before = snapshot(store)
    dry = tool.run(store)
    assert dry['dry_run'] is True
    assert len([d for d in dry['decisions'] if d['action'] == 'fill']) == 16
    assert snapshot(store) == before
    receipt = tool.run(store, apply=True)
    assert receipt['filled'] == 16
    with store.connect() as db:
        rows = {r['id']: dict(r) for r in db.execute('SELECT * FROM knowledge_nodes')}
    assets = load_assets()
    for item in load_catalog()['knowledge']:
        kid = CATALOG_MAPPING[item['id']]
        assert rows[kid]['content'] == assets[item['id']]['content']
        assert rows[kid]['pitfalls'] == '\n'.join(assets[item['id']]['pitfalls'])
        assert rows[kid]['version'] == 2
    assert tool.run(store, apply=True)['filled'] == 0


def test_fill_preserves_user_written_body_and_missing_links(tmp_path):
    from back.tools import fill_knowledge_content as tool
    store = legacy_store(tmp_path)
    mine, archived, linked = CATALOG_MAPPING['K03'], CATALOG_MAPPING['K05'], CATALOG_MAPPING['K09']
    with store.connect() as db:
        db.execute("UPDATE knowledge_nodes SET content='我自己写的正文',version=4,status='active' WHERE id=?", (mine,))
        db.execute("UPDATE knowledge_nodes SET status='archived' WHERE id=?", (archived,))
        db.execute("INSERT INTO knowledge_relations (source_id,target_id,relation_type) VALUES (?,?,?)",
                   (linked, CATALOG_MAPPING['K02'], 'related'))
        db.execute("INSERT INTO knowledge_learning_records VALUES (?,2,'{\"note\":\"mine\"}')", (CATALOG_MAPPING['K01'],))
    decisions = {d['catalog_id']: d for d in tool.run(store)['decisions']}
    assert decisions['K03']['action'] == 'fill'
    assert decisions['K03']['fields'] == ['examples', 'pitfalls']
    assert decisions['K03']['kept'] == ['content']
    assert decisions['K05']['action'] == 'skip' and decisions['K05']['reason'] == 'archived'
    tool.run(store, apply=True)
    with store.connect() as db:
        row = dict(db.execute("SELECT * FROM knowledge_nodes WHERE id=?", (mine,)).fetchone())
        assert row['content'] == '我自己写的正文'
        assert row['version'] == 5
        assert row['examples'] == load_assets()['K03']['examples']
        record = db.execute("SELECT body_json FROM knowledge_learning_records WHERE knowledge_id=?",
                            (CATALOG_MAPPING['K01'],)).fetchone()
        assert json.loads(record['body_json']) == {'note': 'mine'}
        revision = db.execute("SELECT body_json FROM asset_revisions WHERE asset_type='knowledge' AND asset_id=? ORDER BY version DESC", (mine,)).fetchone()
        filled = json.loads(revision['body_json'])
        assert filled['content'] == '我自己写的正文'
        seeded = {r[1] for r in db.execute('SELECT source_id,relation_type FROM knowledge_relations WHERE source_id=?', (mine,))}
        assert set(filled['related_ids']) == {r[0] for r in db.execute("SELECT target_id FROM knowledge_relations WHERE source_id=? AND relation_type='related'", (mine,))}
        assert seeded == {'related'}
        linked_revision = db.execute("SELECT body_json FROM asset_revisions WHERE asset_type='knowledge' AND asset_id=? ORDER BY version DESC", (linked,)).fetchone()
        linked_body = json.loads(linked_revision['body_json'])
        assert CATALOG_MAPPING['K02'] in linked_body['related_ids']
        assert set(linked_body['related_ids']) == {
            r[0] for r in db.execute(
                "SELECT target_id FROM knowledge_relations WHERE source_id=? AND relation_type='related'", (linked,))}
    assert decisions['K01']['action'] == 'fill'


def test_fill_refuses_when_asset_changes_after_planning(tmp_path):
    from back.tools import fill_knowledge_content as tool
    store = legacy_store(tmp_path)
    with store.connect() as db:
        store.dialect.begin(db, write=True)
        decisions = tool.plan(db)
        db.execute("UPDATE knowledge_nodes SET content='并发写入',version=3 WHERE id='K02'")
        with pytest.raises(ValueError):
            tool.fill(db, decisions)


def test_fill_requires_extension(tmp_path):
    from back.tools import fill_knowledge_content as tool
    from back.app.db.learning_schema import upgrade_sqlite
    store = Store(tmp_path / 'base.db')
    upgrade_sqlite(store)
    with pytest.raises((KeyError, ValueError, RuntimeError)):
        tool.run(store)


def snapshot(store):
    tables = ('knowledge_nodes', 'asset_revisions', *study_schema.TABLES)
    with store.connect() as db:
        return {table: sorted(tuple(row) for row in db.execute('SELECT * FROM ' + table)) for table in tables}
