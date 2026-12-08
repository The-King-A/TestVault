"""Asset contracts exercise disposable migrated SQLite databases only."""
import importlib.util
from concurrent.futures import ThreadPoolExecutor

import pytest
from back.app.db.repositories.store import Store
from back.app.services.workbench import Workbench


@pytest.fixture
def service(tmp_path):
    assert importlib.util.find_spec('back.app.services.assets') is not None, 'AssetService implementation is missing'
    from back.app.services.assets import AssetService
    return AssetService(Store(tmp_path / 'assets.db'))


def knowledge(service, **extra):
    return service.create('knowledge', {'title':'Knowledge', 'summary':'Summary', **extra})


def scenario(service, **extra):
    return service.create('scenarios', {'title':'Scenario','domain':'API','difficulty':'basic','requirement':'Validate inputs', **extra})


def case(service, sid, **extra):
    return service.create('cases', {'scenario_id':sid,'title':'Case','steps':'Act','expected':'Result', **extra})


def test_create_reopen_all_types_and_full_revisions(service):
    from back.app.services.assets import AssetService
    doc=service.create('documents', {'title':'Spec','content':'Rules'})
    clause=service.create('clauses', {'document_id':doc['id'],'clause_number':'1','title':'Rule','content':'Must validate'})
    k=knowledge(service, clause_ids=[clause['id']], related_ids=['K01'], prerequisite_ids=['K02'], contrast_ids=['K03'])
    s=scenario(service, knowledge_ids=[k['id']], clause_ids=[clause['id']], risks=['boundary'])
    c=case(service,s['id'],knowledge_ids=[k['id']],clause_ids=[clause['id']],risk_ids=[s['risk_items'][0]['id']],risk='legacy note')
    reopened=AssetService(Store(service.store.path))
    for kind, asset in [('knowledge',k),('documents',doc),('clauses',clause),('scenarios',s),('cases',c)]:
        assert reopened.get(kind,asset['id']) == asset
        rev=reopened.revisions(kind,asset['id'])
        assert len(rev)==1 and rev[0]['version']==1 and rev[0]['body']==asset
    assert c['priority']=='P2' and c['source']=='manual' and c['risk_note']==c['risk']=='legacy note'
    assert doc['source_type']=='manual'


def test_edit_conflict_and_immutable_complete_history(service):
    from back.app.services.assets import ConflictError
    k=knowledge(service,related_ids=['K01'])
    edited=service.update('knowledge',k['id'],{'expected_version':1,'summary':'Changed','related_ids':['K02'],'change_reason':'Review'})
    assert edited['version']==2 and edited['related_ids']==['K02']
    with pytest.raises(ConflictError):
        service.update('knowledge',k['id'],{'expected_version':1,'title':'Lost','related_ids':[]})
    assert service.get('knowledge',k['id'])==edited
    revs=service.revisions('knowledge',k['id'])
    assert [r['version'] for r in revs]==[1,2]
    assert revs[0]['body']==k and revs[1]['body']==edited and revs[1]['change_reason']=='Review'


def test_concurrent_expected_version_one_winner(service):
    from back.app.services.assets import ConflictError
    k=knowledge(service)
    def edit(i):
        try: return service.update('knowledge',k['id'],{'expected_version':1,'title':str(i)})
        except ConflictError: return None
    with ThreadPoolExecutor(max_workers=4) as pool:
        results=list(pool.map(edit,range(4)))
    assert sum(r is not None for r in results)==1
    assert len(service.revisions('knowledge',k['id']))==2


def test_invalid_relation_rolls_back_body_links_and_revision(service):
    k=knowledge(service, related_ids=['K01'])
    with pytest.raises(ValueError):
        service.update('knowledge',k['id'],{'expected_version':1,'title':'Changed','related_ids':['K02'],'clause_ids':['missing']})
    assert service.get('knowledge',k['id'])==k
    assert len(service.revisions('knowledge',k['id']))==1
    before=len(service.list('knowledge'))
    with pytest.raises(ValueError): knowledge(service, related_ids=['missing'])
    assert len(service.list('knowledge'))==before


def test_archive_preserves_existing_links_rejects_new_and_restores(service):
    target=knowledge(service)
    owner=knowledge(service, related_ids=[target['id']])
    service.update('knowledge',target['id'],{'expected_version':1,'status':'archived'})
    edited=service.update('knowledge',owner['id'],{'expected_version':1,'summary':'Keep history','related_ids':[target['id']]})
    assert edited['related_ids']==[target['id']]
    assert target['id'] not in [r['id'] for r in service.list('knowledge')]
    assert target['id'] in [r['id'] for r in service.list('knowledge',include_archived=True)]
    with pytest.raises(ValueError): knowledge(service,related_ids=[target['id']])
    assert service.update('knowledge',target['id'],{'expected_version':2,'status':'active'})['version']==3


def test_parent_archive_preservation_and_unique_clause_number(service):
    doc=service.create('documents',{'title':'Doc','content':'Body'})
    payload={'document_id':doc['id'],'clause_number':'1','title':'Rule','content':'Body'}
    clause=service.create('clauses',payload)
    with pytest.raises(ValueError): service.create('clauses',payload)
    service.update('documents',doc['id'],{'expected_version':1,'status':'archived'})
    assert service.update('clauses',clause['id'],{'expected_version':1,'title':'Edit'})['document_id']==doc['id']
    with pytest.raises(ValueError): service.create('clauses',{**payload,'clause_number':'2'})


def test_self_relation_and_risk_scenario_guard(service):
    k=knowledge(service)
    with pytest.raises(ValueError): service.update('knowledge',k['id'],{'expected_version':1,'related_ids':[k['id']]})
    s=scenario(service,risks=['old','retained'])
    risk=s['risk_items'][0]
    c=case(service,s['id'],risk_ids=[risk['id']])
    other=scenario(service)
    with pytest.raises(ValueError): service.update('cases',c['id'],{'expected_version':1,'scenario_id':other['id']})
    with pytest.raises(ValueError): case(service,other['id'],risk_ids=[risk['id']])
    changed=service.update('scenarios',s['id'],{'expected_version':1,'risks':['retained','new']})
    assert changed['risks']==['retained','new']
    assert next(r for r in changed['risk_items'] if r['id']==risk['id'])['status']=='archived'
    assert service.update('cases',c['id'],{'expected_version':1,'title':'Historical'})['risk_ids']==[risk['id']]
    with pytest.raises(ValueError): case(service,s['id'],risk_ids=[risk['id']])
    restored=service.update('scenarios',s['id'],{'expected_version':2,'risks':['old']})
    assert next(r for r in restored['risk_items'] if r['label']=='old')['id']==risk['id']


@pytest.mark.parametrize('kind,payload',[
    ('knowledge',{'title':'x','summary':''}),('knowledge',{'title':{},'summary':'x'}),
    ('documents',{'title':'x','content':'x','source_type':'bad'}),('documents',{'title':'x','content':''}),
    ('scenarios',{'title':'x','domain':'','difficulty':'x','requirement':'x'}),
    ('knowledge',{'title':'x'*301,'summary':'x'}),('knowledge',{'title':'x','summary':'x'*20001}),
    ('knowledge',{'title':'x','summary':'x','related_ids':[[]]}),
    ('knowledge',{'title':'x','summary':'x','unknown':'ignore?'}),
    ('cases',{'scenario_id':'S01','title':'x','steps':'x','expected':'x','priority':'P9'}),
])
def test_invalid_payloads(service,kind,payload):
    with pytest.raises(ValueError): service.create(kind,payload)


@pytest.mark.parametrize('version',[True,False,0,-1,'1',None,1.0])
def test_expected_version_strict(service,version):
    k=knowledge(service)
    with pytest.raises(ValueError): service.update('knowledge',k['id'],{'expected_version':version,'title':'x'})


def test_adopt_demo_provenance_copy_and_malformed_requests(service):
    app=Workbench(service.store.path)
    run=app.run({'scenario_id':'S01'})
    original=app.records('run')[0]
    adopted=service.adopt(run['id'],0)
    assert adopted['source']=='ai_adopted' and adopted['source_run_id']==run['id']
    assert adopted['scenario_id']=='S01' and adopted['provenance']['mode']=='demo'
    assert adopted['provenance']['model']==run['model']
    service.update('cases',adopted['id'],{'expected_version':1,'title':'Edited copy'})
    assert app.records('run')[0]==original
    assert service.adopt(run['id'],0)['id']!=adopted['id']
    for index in (True,-1,999,'0',None):
        with pytest.raises(ValueError): service.adopt(run['id'],index)
    with pytest.raises(ValueError): service.adopt('missing',0)
    review=app.run({'scenario_id':'S01','target_run_id':run['id']},review=True)
    with pytest.raises(ValueError): service.adopt(review['id'],0)
    service.update('scenarios','S01',{'expected_version':1,'status':'archived'})
    with pytest.raises(ValueError): service.adopt(run['id'],0)


def test_revision_insert_failure_rolls_back_whole_edit(service):
    k=knowledge(service,related_ids=['K01'])
    with service.store.connect() as db:
        db.execute("CREATE TRIGGER reject_revision BEFORE INSERT ON asset_revisions BEGIN SELECT RAISE(ABORT,'forced revision failure'); END")
    with pytest.raises(ValueError):
        service.update('knowledge',k['id'],{'expected_version':1,'summary':'Lost','related_ids':['K02']})
    assert service.get('knowledge',k['id'])==k
    assert len(service.revisions('knowledge',k['id']))==1


def test_adoption_preserves_available_refs_and_rejects_bad_saved_candidates(service):
    import json
    app=Workbench(service.store.path)
    run=app.run({'scenario_id':'S01'})
    current=service.get('scenarios','S01')
    archived=current['knowledge_ids'][0]
    service.update('knowledge',archived,{'expected_version':1,'status':'archived'})
    adopted=service.adopt(run['id'],0)
    assert adopted['knowledge_ids']==sorted(set(current['knowledge_ids'])-{archived})
    with service.store.connect() as db:
        db.execute('UPDATE run_snapshots SET generated_cases_json=? WHERE run_id=?',(json.dumps([{'title':{},'steps':'x','expected':'x'}]),run['id']))
    before=len(service.list('cases'))
    with pytest.raises(ValueError): service.adopt(run['id'],0)
    assert len(service.list('cases'))==before
    with service.store.connect() as db:
        db.execute("UPDATE ai_runs SET status='error' WHERE id=?",(run['id'],))
    with pytest.raises(ValueError): service.adopt(run['id'],0)


@pytest.mark.parametrize('captured',[[],None,42,'text'])
def test_adoption_rejects_malformed_captured_scenario_without_writes(service,captured):
    import json
    app=Workbench(service.store.path)
    run=app.run({'scenario_id':'S01'})
    with service.store.connect() as db:
        db.execute('UPDATE run_snapshots SET scenario_json=? WHERE run_id=?',(json.dumps(captured),run['id']))
    before=service.list('cases')
    with pytest.raises(ValueError,match='invalid candidate'):
        service.adopt(run['id'],0)
    assert service.list('cases')==before


def test_notes_multi_target_integration(service):
    s=scenario(service)
    c=case(service,s['id'])
    note=service.store.save('note',{'content':'Remember','knowledge_ids':['K01'],'scenario_ids':[s['id']],'case_ids':[c['id']]})
    assert note['knowledge_ids']==['K01'] and note['scenario_ids']==[s['id']] and note['case_ids']==[c['id']]
