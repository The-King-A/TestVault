"""Migration contract: all databases below are isolated pytest temporary files."""
import importlib
import json
import sqlite3
from concurrent.futures import ThreadPoolExecutor

import pytest
from back.app.db.seeds.builtin import KNOWLEDGE, SCENARIOS


def migrate(path):
    assert importlib.util.find_spec('back.app.db.migrations.runner') is not None, 'migrations implementation is missing'
    return importlib.import_module('back.app.db.migrations.runner').migrate(path)


def connect(path):
    db = sqlite3.connect(path)
    db.row_factory = sqlite3.Row
    db.execute('PRAGMA foreign_keys=ON')
    return db


def legacy(path, rows):
    with connect(path) as db:
        db.execute('CREATE TABLE records(id TEXT PRIMARY KEY,kind TEXT NOT NULL,body TEXT NOT NULL)')
        for rid, kind, body in rows:
            db.execute('INSERT INTO records VALUES(?,?,?)', (rid, kind, body if isinstance(body,str) else json.dumps(dict(id=rid, **body))))


def run(**extra):
    return dict(scenario_id='S01', task='generate', mode='demo', model_slot='A', model='demo-A', status='completed', prompt_version='v1', input_hash='hash', input='prompt', cases=[{'title':'model output'}], checks={'case_count':1}, review='', duration_ms=10, **extra)


def test_fresh_seed_and_idempotence(tmp_path):
    path = tmp_path/'fresh.db'
    migrate(path)
    with connect(path) as db:
        assert db.execute('SELECT count(*) FROM knowledge_nodes').fetchone()[0] == 12
        assert db.execute('SELECT count(*) FROM scenarios').fetchone()[0] == 12
        assert db.execute('SELECT count(*) FROM scenario_samples').fetchone()[0] == sum(len(s['sample_cases']) for s in SCENARIOS)
        assert db.execute('SELECT count(*) FROM test_cases').fetchone()[0] == 0
        db.execute("UPDATE knowledge_nodes SET title='user edit',status='archived' WHERE id='K01'")
    migrate(path)
    with connect(path) as db:
        assert db.execute("SELECT title FROM knowledge_nodes WHERE id='K01'").fetchone()[0] == 'user edit'
        assert db.execute('SELECT count(*) FROM schema_migrations').fetchone()[0] == 1
        assert db.execute('PRAGMA foreign_key_check').fetchall() == []


def test_legacy_fields_snapshots_history_and_dependency_order(tmp_path):
    path = tmp_path/'old.db'
    at = '2020-01-01T00:00:00+00:00'
    review = dict(decision='accepted', reason='checked', at=at)
    legacy(path, [
        ('c1','case',dict(scenario_id='S01',title='case',precondition='before',steps='steps',expected='expected',risk='下边界',created_at=at)),
        ('n1','note',dict(node_id='K01',content='note',created_at=at)),
        ('r2','run',dict(run(target_run_id='r1', created_at=at),task='review',reviewed_cases=[{'title':'manual'}],review='findings')),
        ('r1','run',run(created_at=at, human_review_history=[review,review],human_review=review,extra_field={'preserve':True},raw_output='raw')),
        ('r3','run',run(human_review=review)),
    ])
    migrate(path)
    with connect(path) as db:
        case = dict(db.execute('SELECT * FROM test_cases').fetchone())
        assert (case['id'],case['created_at'],case['updated_at'],case['source'],case['risk_note']) == ('c1',at,at,'manual','下边界')
        assert case['precondition'] == 'before'
        assert db.execute('SELECT count(*) FROM case_risk_links').fetchone()[0] == 1
        assert tuple(db.execute('SELECT id,content,created_at FROM notes').fetchone()) == ('n1','note',at)
        assert tuple(db.execute('SELECT * FROM note_knowledge_links').fetchone()) == ('n1','K01')
        assert db.execute("SELECT target_run_id FROM ai_runs WHERE id='r2'").fetchone()[0] == 'r1'
        assert [r[0] for r in db.execute("SELECT sequence FROM human_reviews WHERE run_id='r1' ORDER BY sequence")] == [1,2]
        assert db.execute("SELECT count(*) FROM human_reviews WHERE run_id='r3'").fetchone()[0] == 1
        snap = dict(db.execute("SELECT * FROM run_snapshots WHERE run_id='r1'").fetchone())
        assert snap['snapshot_origin'] == 'legacy_partial'
        assert all(snap[k] is None for k in ('scenario_json','knowledge_json','clauses_json'))
        assert json.loads(snap['generated_cases_json']) == [{'title':'model output'}]
        assert snap['raw_output'] == 'raw'
        assert json.loads(snap['legacy_source_json'])['extra_field'] == {'preserve':True}
        assert db.execute('SELECT count(*) FROM records').fetchone()[0] == 5
        with pytest.raises(sqlite3.IntegrityError, match='read.only'):
            db.execute("UPDATE records SET body='{}'")
    backups = list((tmp_path/'backups').glob('*.db'))
    assert len(backups) == 1
    with connect(backups[0]) as backup:
        assert backup.execute('PRAGMA integrity_check').fetchone()[0] == 'ok'
        assert backup.execute('SELECT count(*) FROM records').fetchone()[0] == 5
        assert not backup.execute("SELECT name FROM sqlite_master WHERE name='ai_runs'").fetchall()
    migrate(path)
    assert len(list((tmp_path/'backups').glob('*.db'))) == 1


@pytest.mark.parametrize('kind,body', [
    ('case','{broken'), ('unknown',{}),
    ('case',dict(scenario_id='missing',title='case',steps='s',expected='e')),
    ('case',dict(scenario_id='S01',title='',steps='s',expected='e')),
    ('note',dict(node_id='missing',content='n')),
    ('run',run(target_run_id='missing')),
    ('run',dict(run(),mode='invalid')),
    ('run',run(human_review={'decision':'wrong','reason':'x'})),
    ('run',json.dumps(dict(id='bad-id',**run(),extra=1e308)).replace('1e+308','1e999')),
    ('case',dict(scenario_id='S01',title='case',steps='s',expected='e',created_at='yesterday')),
])
def test_invalid_record_rolls_back_with_record_id(tmp_path, kind, body):
    path = tmp_path/'bad.db'
    legacy(path, [('bad-id',kind,body)])
    with pytest.raises(ValueError, match='bad-id'):
        migrate(path)
    with connect(path) as db:
        assert db.execute('SELECT count(*) FROM records').fetchone()[0] == 1
        assert not db.execute("SELECT name FROM sqlite_master WHERE name='schema_migrations'").fetchall()


def test_foreign_keys_and_cross_scenario_risks(tmp_path):
    path = tmp_path/'fk.db'
    migrate(path)
    with connect(path) as db:
        with pytest.raises(sqlite3.IntegrityError):
            db.execute("INSERT INTO scenario_knowledge_links VALUES('S01','missing')")
        with pytest.raises(sqlite3.IntegrityError):
            db.execute("INSERT INTO knowledge_relations VALUES('K01','K01','related')")
        db.execute("INSERT INTO test_cases(id,scenario_id,title,steps,expected,created_at,updated_at) VALUES('c','S01','c','s','e','t','t')")
        risk = db.execute("SELECT id FROM scenario_risks WHERE scenario_id='S02' LIMIT 1").fetchone()[0]
        with pytest.raises(sqlite3.IntegrityError):
            db.execute('INSERT INTO case_risk_links VALUES(?,?)',('c',risk))


def test_transaction_failure_rolls_back_schema_and_keeps_unique_backups(tmp_path, monkeypatch):
    path = tmp_path/'rollback.db'
    legacy(path, [('n','note',dict(node_id='K01',content='note'))])
    import back.app.db.migrations.runner as migrations
    original = migrations._seed
    def interrupted(db, now):
        original(db, now)
        raise RuntimeError('injected interruption after seed')
    monkeypatch.setattr(migrations, '_seed', interrupted)
    for _ in range(2):
        with pytest.raises(RuntimeError, match='injected interruption'):
            migrate(path)
        with connect(path) as db:
            assert [r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")] == ['records']
    backups = list((tmp_path/'backups').glob('*.db'))
    assert len(backups) == 2
    for backup in backups:
        with connect(backup) as db:
            assert db.execute('PRAGMA integrity_check').fetchone()[0] == 'ok'
            assert db.execute('SELECT count(*) FROM records').fetchone()[0] == 1


def test_distinct_current_review_appended_and_unknown_risk_preserved(tmp_path):
    path = tmp_path/'reviews.db'
    first = dict(decision='rejected',reason='old')
    current = dict(decision='accepted',reason='new')
    legacy(path,[('r','run',run(human_review_history=[first],human_review=current)),
                 ('c','case',dict(scenario_id='S01',title='case',steps='s',expected='e',risk='unmatched'))])
    migrate(path)
    with connect(path) as db:
        assert [r[0] for r in db.execute('SELECT decision FROM human_reviews ORDER BY sequence')] == ['rejected','accepted']
        assert db.execute('SELECT risk_note FROM test_cases').fetchone()[0] == 'unmatched'
        assert db.execute('SELECT count(*) FROM case_risk_links').fetchone()[0] == 0
        assert db.execute('SELECT created_at FROM test_cases').fetchone()[0] == '1970-01-01T00:00:00+00:00'


@pytest.mark.parametrize('body', [run(target_run_id=[]), dict(run(),scenario_id=[]), run(human_review_history=[None])])
def test_malformed_references_have_actionable_id(tmp_path,body):
    path = tmp_path/'types.db'
    legacy(path,[('bad-type','run',body)])
    with pytest.raises(ValueError,match='bad-type'):
        migrate(path)


@pytest.mark.parametrize('rid,body_id', [(None,None),('',''),('   ','   '),(123,123),(b'blob-id','blob-id'),('text-id',False)])
def test_invalid_legacy_ids_rejected_before_schema_changes(tmp_path,rid,body_id):
    path = tmp_path/'invalid-id.db'
    body = dict(id=body_id,scenario_id='S01',title='case',steps='s',expected='e')
    legacy(path,[(rid,'case',json.dumps(body))])
    with pytest.raises(ValueError,match=r'Legacy record .*rowid=1.*id'):
        migrate(path)
    with connect(path) as db:
        assert [r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")] == ['records']


def test_all_text_primary_keys_explicitly_nonnull(tmp_path):
    path = tmp_path/'nonnull.db'
    migrate(path)
    with connect(path) as db:
        for table, in db.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall():
            for col in db.execute(f'PRAGMA table_info("{table}")'):
                if col['pk'] and col['type'] == 'TEXT':
                    assert col['notnull'] == 1, (table,col['name'])
        with pytest.raises(sqlite3.IntegrityError,match='NOT NULL'):
            db.execute("INSERT INTO test_cases(id,scenario_id,title,steps,expected,created_at,updated_at) VALUES(NULL,'S01','c','s','e','t','t')")


@pytest.mark.parametrize('field,value', [('duration_ms',2**63),('duration_ms',10**100),('duration_ms',True),('duration_ms',-1),('temperature',10**1000),('temperature',True),('temperature',2**63)])
def test_invalid_numeric_fields_report_record_id(tmp_path,field,value):
    path = tmp_path/'numeric.db'
    legacy(path,[('overflow-run','run',dict(run(),**{field:value}))])
    with pytest.raises(ValueError,match=f'overflow-run.*{field}'):
        migrate(path)
    with connect(path) as db:
        assert [r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")] == ['records']


def test_sqlite_integer_boundary_is_preserved(tmp_path):
    path = tmp_path/'boundary.db'
    legacy(path,[('max-run','run',dict(run(),duration_ms=2**63-1,temperature=2**63-1))])
    migrate(path)
    with connect(path) as db:
        assert db.execute('SELECT duration_ms FROM ai_runs').fetchone()[0] == 2**63-1


def test_concurrent_initialization(tmp_path):
    path = tmp_path/'concurrent.db'
    with ThreadPoolExecutor(max_workers=2) as pool:
        list(pool.map(migrate,[path,path]))
    with connect(path) as db:
        assert db.execute('SELECT count(*) FROM schema_migrations').fetchone()[0] == 1
        assert db.execute('SELECT count(*) FROM knowledge_nodes').fetchone()[0] == 12
