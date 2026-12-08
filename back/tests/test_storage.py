"""Storage contracts use disposable SQLite databases only."""
import hashlib
import importlib.util
import json
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest
from back.app.services.workbench import PersistenceError, Workbench


def store_class():
    assert importlib.util.find_spec('back.app.db.repositories.store') is not None, 'Store implementation is missing'
    from back.app.db.repositories.store import Store
    return Store


@pytest.fixture
def store(tmp_path):
    return store_class()(tmp_path / 'test.db')


def test_relational_cases_notes_and_connection_settings(store):
    case = store.save('case', {'scenario_id':'S01','title':'boundary','steps':'input','expected':'reject','risk':'free text'})
    note = store.save('note', {'node_id':'K01','content':'remember'})
    with store.connect() as db:
        assert db.execute('PRAGMA foreign_keys').fetchone()[0] == 1
        assert db.execute('PRAGMA busy_timeout').fetchone()[0] == 30000
        assert db.execute('SELECT risk_note FROM test_cases').fetchone()[0] == 'free text'
        assert db.execute('SELECT knowledge_id FROM note_knowledge_links').fetchone()[0] == 'K01'
        assert not db.execute("SELECT 1 FROM sqlite_master WHERE name='records'").fetchone()
    restarted = store_class()(store.path)
    assert restarted.records('case')[0]['risk'] == 'free text'
    assert restarted.records('case')[0]['id'] == case['id']
    assert restarted.records('note')[0]['node_id'] == note['node_id']


def test_bootstrap_reads_database_and_reverse_created_order(store):
    with store.connect() as db:
        db.execute("UPDATE knowledge_nodes SET title='edited knowledge' WHERE id='K01'")
        db.execute("UPDATE scenarios SET requirement='edited requirement' WHERE id='S01'")
        db.execute("UPDATE scenario_samples SET body_json=? WHERE scenario_id='S01' AND position=0", (json.dumps({'title':'edited sample'}),))
    assert next(k for k in store.bootstrap()['knowledge'] if k['id']=='K01')['title'] == 'edited knowledge'
    assert store.scenario('S01')['requirement'] == 'edited requirement'
    assert store.scenario('S01')['sample_cases'][0]['title'] == 'edited sample'
    store.save('note', {'node_id':'K01','content':'newer','created_at':'2025-01-02T00:00:00+00:00'})
    store.save('note', {'node_id':'K01','content':'older','created_at':'2025-01-01T00:00:00+00:00'})
    assert [n['content'] for n in store.records('note')] == ['newer','older']


def test_snapshot_capture_restart_and_context_edits(tmp_path):
    app = Workbench(tmp_path/'run.db')
    assert hasattr(app, 'store'), 'Workbench must compose Store'
    with app.connect() as db:
        stamp='2025-01-01T00:00:00+00:00'
        db.execute('INSERT INTO documents(id,title,source_type,created_at,updated_at) VALUES (?,?,?,?,?)', ('D1','spec','manual',stamp,stamp))
        db.execute('INSERT INTO clauses(id,document_id,clause_number,title,content,created_at,updated_at) VALUES (?,?,?,?,?,?,?)', ('C1','D1','1','rule','actual clause',stamp,stamp))
        db.execute('INSERT INTO scenario_clause_links VALUES (?,?)', ('S01','C1'))
    first = app.run({'scenario_id':'S01'})
    snapshot = first['snapshot']
    assert snapshot['snapshot_origin'] == 'captured'
    assert snapshot['scenario']['version'] == 1
    assert snapshot['clauses'][0]['content'] == 'actual clause'
    assert snapshot['knowledge'] and snapshot['knowledge'][0]['version'] == 1
    assert 'actual clause' in first['input']
    assert first['input_hash'] == hashlib.sha256(first['input'].encode()).hexdigest()
    assert snapshot['input'] == first['input']
    assert snapshot['generated_cases'] == first['cases']
    with app.connect() as db:
        db.execute("UPDATE scenarios SET requirement='new requirement',version=2 WHERE id='S01'")
        db.execute("UPDATE clauses SET content='new clause',version=2 WHERE id='C1'")
    restarted = Workbench(app.path)
    assert restarted.records('run')[0]['snapshot'] == snapshot
    second = restarted.run({'scenario_id':'S01'})
    assert second['snapshot']['scenario']['requirement'] == 'new requirement'
    assert second['snapshot']['clauses'][0]['version'] == 2
    with pytest.raises(ValueError, match='immutable'):
        restarted.save('run', dict(first, cases=[{'title':'overwrite'}]))
    assert next(r for r in restarted.records('run') if r['id']==first['id'])['snapshot'] == snapshot


def test_legacy_partial_unknown_fields_and_reviews(tmp_path):
    path=tmp_path/'legacy.db'
    legacy={'id':'old','scenario_id':'S01','task':'generate','mode':'demo','model_slot':'A','model':'demo-A','status':'completed','prompt_version':'v1','input_hash':'oldhash','input':'old prompt','cases':[], 'review':'', 'created_at':'2025-01-01T00:00:00+00:00','custom':{'forensic':True},'human_review':{'decision':'accepted','reason':'old','at':'2025-01-01T00:00:00+00:00'}}
    with sqlite3.connect(path) as db:
        db.execute('CREATE TABLE records(id TEXT PRIMARY KEY,kind TEXT,body TEXT)')
        db.execute('INSERT INTO records VALUES (?,?,?)', ('old','run',json.dumps(legacy)))
    store=store_class()(path)
    result=store.records('run')[0]
    assert result['custom'] == {'forensic':True}
    assert result['snapshot']['snapshot_origin'] == 'legacy_partial'
    assert result['snapshot']['scenario'] is None
    assert result['snapshot']['knowledge'] is None
    store.append_review('old', {'decision':'rejected','reason':'new'})
    assert len(store.records('run')[0]['human_review_history']) == 2
    with pytest.raises(ValueError, match='immutable'):
        store.save('run', result)
    assert len(store.records('run')[0]['human_review_history']) == 2


def test_concurrent_append_review_keeps_every_entry(tmp_path):
    app=Workbench(tmp_path/'review.db')
    assert hasattr(app, 'store'), 'Workbench must compose Store'
    run=app.run({'scenario_id':'S01'})
    with ThreadPoolExecutor(max_workers=8) as pool:
        results=list(pool.map(lambda i: app.review_run(run['id'], {'decision':'accepted','reason':f'reason {i}'}), range(12)))
    result=app.records('run')[0]
    assert len(result['human_review_history']) == len(results) == 12
    assert {r['reason'] for r in result['human_review_history']} == {f'reason {i}' for i in range(12)}
    assert result['human_review'] == result['human_review_history'][-1]
    with app.connect() as db:
        assert [r[0] for r in db.execute('SELECT sequence FROM human_reviews ORDER BY sequence')] == list(range(1,13))


@pytest.mark.parametrize('kind,data', [
    ('case', {'scenario_id':'missing','title':'x','steps':'x','expected':'x'}),
    ('case', {'scenario_id':'S01','title':'x','steps':'x','expected':'x','knowledge_ids':['missing']}),
    ('note', {'content':'x','node_id':'missing'}),
    ('note', {'content':'x'}),
    ('case', {'scenario_id':'S01','title':'x','steps':'x','expected':'x','source':'ai_adopted','source_run_id':'missing'}),
    ('note', {'content':'x','knowledge_ids':[[]]}),
])
def test_invalid_references_rollback(store,kind,data):
    before=store.bootstrap()
    with pytest.raises(ValueError):
        store.save(kind,data)
    assert store.records('case') == before['cases']
    assert store.records('note') == before['notes']
    with store.connect() as db:
        assert db.execute('PRAGMA foreign_key_check').fetchall() == []


def test_run_and_snapshot_rollback_together(tmp_path):
    app=Workbench(tmp_path/'atomic.db')
    assert hasattr(app, 'store'), 'Workbench must compose Store'
    with app.connect() as db:
        db.execute("CREATE TRIGGER reject_snapshot BEFORE INSERT ON run_snapshots BEGIN SELECT RAISE(ABORT,'test rejection'); END")
    with pytest.raises(PersistenceError) as failure:
        app.run({'scenario_id':'S01'})
    assert isinstance(failure.value.__cause__, (ValueError, sqlite3.IntegrityError))
    with app.connect() as db:
        assert db.execute('SELECT count(*) FROM ai_runs').fetchone()[0] == 0
        assert db.execute('SELECT count(*) FROM run_snapshots').fetchone()[0] == 0


def test_source_and_review_target_validation(tmp_path):
    app=Workbench(tmp_path/'refs.db')
    assert hasattr(app, 'store'), 'Workbench must compose Store'
    run=app.run({'scenario_id':'S01'})
    adopted=app.store.save('case', {'scenario_id':'S01','title':'adopted','steps':'x','expected':'y','source':'ai_adopted','source_run_id':run['id']})
    assert adopted['source_run_id'] == run['id']
    for data in ({'scenario_id':'S02','title':'x','steps':'x','expected':'y','source':'ai_adopted','source_run_id':run['id']},):
        with pytest.raises(ValueError): app.store.save('case',data)
    with pytest.raises(ValueError): app.run({'scenario_id':'S02','target_run_id':run['id']},review=True)
    reviewed=app.run({'scenario_id':'S01','target_run_id':run['id']},review=True)
    assert reviewed['snapshot']['reviewed_cases'] == run['cases']


def test_default_path_is_application_relative(monkeypatch,tmp_path):
    import back.app.services.workbench as core
    paths=[]
    class FakeStore:
        def __init__(self,path): paths.append(path)
    monkeypatch.setattr(core,'Store',FakeStore,raising=False)
    monkeypatch.chdir(tmp_path)
    # FakeStore prevents touching the production default database.
    core.Workbench()
    assert paths == [None]  # runtime configuration selects MySQL


def test_failed_live_response_is_not_saved(tmp_path,monkeypatch):
    app=Workbench(tmp_path/'private.db')
    monkeypatch.setenv('AI_A_BASE_URL','https://example.invalid/v1')
    monkeypatch.setenv('AI_A_MODEL','test-model')
    monkeypatch.setenv('AI_A_API_KEY','secret')
    monkeypatch.setattr(app,'completion',lambda config,prompt:'private invalid response')
    result=app.run({'scenario_id':'S01','mode':'live'})
    assert result['status']=='error'
    assert 'private invalid response' not in json.dumps(result)
    assert 'private invalid response' not in json.dumps(Workbench(app.path).records('run'))


@pytest.mark.parametrize('output,status', [('[{"title":"valid","steps":"x","expected":"y"}]','completed'), ('invalid private output','error')])
def test_inflight_run_survives_scenario_archive(tmp_path,monkeypatch,output,status):
    app=Workbench(tmp_path/'archive.db')
    monkeypatch.setenv('AI_A_BASE_URL','https://example.invalid/v1')
    monkeypatch.setenv('AI_A_MODEL','test-model')
    monkeypatch.setenv('AI_A_API_KEY','secret')
    def complete(config,prompt):
        with app.connect() as db:
            db.execute("UPDATE scenarios SET status='archived' WHERE id='S01'")
        return output
    monkeypatch.setattr(app,'completion',complete)
    result=app.run({'scenario_id':'S01','mode':'live'})
    assert result['status']==status
    assert result['snapshot']['scenario']['status']=='active'
    assert Workbench(app.path).records('run')[0]==result


def test_multiline_fenced_live_json(tmp_path,monkeypatch):
    app=Workbench(tmp_path/'fenced.db')
    monkeypatch.setenv('AI_A_BASE_URL','https://example.invalid/v1')
    monkeypatch.setenv('AI_A_MODEL','test-model')
    monkeypatch.setenv('AI_A_API_KEY','secret')
    output='```json\n[\n'+json.dumps({'title':'one','steps':'x','expected':'y'})+',\n'+json.dumps({'title':'two','steps':'x','expected':'y'})+'\n]\n```'
    monkeypatch.setattr(app,'completion',lambda config,prompt:output)
    result=app.run({'scenario_id':'S01','mode':'live'})
    assert result['status']=='completed'
    assert len(result['cases'])==2
    assert result['raw_output']==output


def test_new_run_requires_matching_input_hash(tmp_path):
    app=Workbench(tmp_path/'hash.db')
    record=app.run({'scenario_id':'S01'})
    record.pop('id')
    record['input_hash']='incorrect'
    with pytest.raises(ValueError,match='input_hash'):
        app.save('run',record)
    assert len(app.records('run')) == 1
