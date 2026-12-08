"""Practice tests use explicit disposable SQLite only, never environment settings."""
import importlib.util
import json
import sqlite3
from datetime import datetime, timezone

import pytest
from back.app.db.repositories.store import Store
from back.app.db.study_schema import upgrade
from back.app.services.assets import AssetService, ConflictError


def implementation():
    assert importlib.util.find_spec('back.app.services.practice'), 'practice implementation missing'
    from back.app.services.practice import PracticeService
    return PracticeService


@pytest.fixture
def setup(tmp_path):
    store = Store(tmp_path/'practice.db'); upgrade(store)
    service = implementation()(store, clock=lambda: datetime(2026,12,2,12,tzinfo=timezone.utc))
    return store, service


def question(**changes):
    return dict(expected_version=0,status='published',title='Boundary',prompt='Design cases',knowledge_ids=['K01'],reference_answer='0,1,5,6 with stock 10; alternatives justified',explanation='Isolate bounds from stock',rubric=['Identify bounds','Explain source'],hints=['Consider adjacent values'],mistakes=['Mixing stock and quantity'],**changes) if not changes else {**question(),**changes}


def event(store, kid='K01', day='2026-12-02'):
    with store.connect() as db:
        db.execute('INSERT INTO knowledge_study_events VALUES (?,?,?)',(kid,day,json.dumps(dict(knowledge_id=kid,study_date=day,asset_version=1,teaching_version=0,at=day+'T20:00:00+08:00'))))


def test_no_event_no_default_and_manual_review(setup):
    store,s=setup; q=s.save_question(None,question())
    assert s.bootstrap()['candidates']==[]
    review=s.bootstrap(['K01']); assert review['candidates'][0]['id']==q['id']
    assert review['candidates'][0]['recommendation_source']=='review'
    assert s.bootstrap()['candidates']==[]


@pytest.mark.parametrize('change',[{'reference_answer':''},{'explanation':' '},{'rubric':[]},{'knowledge_ids':[]},{'knowledge_ids':['missing']},{'knowledge_ids':['K01','K01']},{'hints':[False]},{'unexpected':'x'}])
def test_publish_and_types_strict(setup,change):
    _,s=setup
    with pytest.raises(ValueError): s.save_question(None,question(**change))


def test_unfinished_draft_and_question_cas(setup):
    _,s=setup; q=s.save_question(None,question(status='draft',reference_answer='',explanation='',rubric=[],knowledge_ids=[]))
    assert q['version']==1
    updated=s.save_question(q['id'],question(expected_version=1)); assert updated['version']==2
    with pytest.raises(ConflictError): s.save_question(q['id'],question(expected_version=1))


def test_candidates_dedup_unmatched_and_new_user_knowledge(setup):
    store,s=setup; kid=AssetService(store).create('knowledge',{'title':'New topic','summary':'My topic'})['id']
    q=s.save_question(None,question(knowledge_ids=['K01','K03']))
    event(store); event(store,'K03'); event(store,kid)
    b=s.bootstrap(); assert len(b['candidates'])==1
    assert b['candidates'][0]['matched_knowledge_ids']==['K01','K03']
    assert [k['id'] for k in b['unmatched_knowledge']]==[kid]
    assert b['unmatched_knowledge'][0]['practice_status']=='待配题'
    assert b['plan']['question_ids']==[q['id']]


def test_manual_empty_and_new_candidates_do_not_override(setup):
    store,s=setup; event(store); s.save_question(None,question())
    assert s.save_plan({'expected_version':0,'question_ids':[]})['version']==1
    s.save_question(None,question(title='Another'))
    assert s.bootstrap()['plan']['question_ids']==[]
    assert len(s.bootstrap()['available_question_ids'])==2
    with pytest.raises(ConflictError): s.save_plan({'expected_version':0,'question_ids':[]})


def test_snapshot_and_reopen_history(setup):
    store,s=setup; q=s.save_question(None,question()); event(store)
    d=s.save_draft(q['id'],{'expected_version':0,'answer':'My design','self_checks':[0]}); assert d['question_version']==1
    result=s.submit(q['id'],{'expected_version':1,'question_version':1,'answer':'My design','self_checks':[0,1]})
    sub=result['submission']; assert sub['completed'] is True
    assert result['reference_answer']==q['reference_answer']
    assert s.bootstrap()['plan']['question_ids']==[]
    s.save_draft(q['id'],{'expected_version':2,'answer':'Reopen same version','self_checks':[]})
    assert s.bootstrap()['plan']['question_ids']==[q['id']]
    assert sub['knowledge'][0]['content']==AssetService(store).get('knowledge','K01')['content']
    AssetService(store).update('knowledge','K01',{'expected_version':1,'content':'changed'})
    s.save_question(q['id'],question(expected_version=1,reference_answer='New reference'))
    assert s.bootstrap()['plan']['question_ids']==[q['id']]
    reopened=s.save_draft(q['id'],{'expected_version':3,'answer':'Reconsider','self_checks':[]}); assert reopened['completed'] is False
    again=s.submit(q['id'],{'expected_version':4,'question_version':2,'answer':'Revised','self_checks':[]})
    assert again['submission']['completed'] is False
    assert len(s.bootstrap()['submissions'])==2
    assert next(x for x in s.bootstrap()['submissions'] if x['id']==sub['id'])==sub
    s.save_question(q['id'],question(expected_version=2,status='archived'))
    assert s.bootstrap()['candidates']==[] and len(s.bootstrap()['submissions'])==2
    assert s.bootstrap()['drafts'][q['id']]['answer']=='Revised'
    s.save_question(q['id'],question(expected_version=3))
    assert len(s.bootstrap()['submissions'])==2


@pytest.mark.parametrize('checks',[[True],[-1],[2],[0,0],['0']])
def test_invalid_self_checks(setup,checks):
    _,s=setup; q=s.save_question(None,question())
    with pytest.raises(ValueError): s.save_draft(q['id'],{'expected_version':0,'answer':'x','self_checks':checks})


def test_submission_cas_and_empty_answer(setup):
    _,s=setup; q=s.save_question(None,question())
    for payload,error in [({'expected_version':1,'question_version':1,'answer':'x','self_checks':[]},ConflictError),({'expected_version':0,'question_version':2,'answer':'x','self_checks':[]},ConflictError),({'expected_version':0,'question_version':1,'answer':' ','self_checks':[]},ValueError)]:
        with pytest.raises(error): s.submit(q['id'],payload)
    assert s.bootstrap()['submissions']==[] and s.bootstrap()['drafts']=={}


def test_submission_insert_failure_rolls_back_draft(setup):
    store,s=setup; q=s.save_question(None,question())
    # Inject a real write failure after validation, without schema mutation.
    class FailingDB:
        def __init__(self,db): self.db=db
        def execute(self,sql,args=()):
            if sql.startswith('INSERT INTO practice_submissions'): raise sqlite3.OperationalError('injected submission failure')
            return self.db.execute(sql,args)
    from contextlib import contextmanager
    original=store.connect
    @contextmanager
    def fail_connect():
        with original() as db: yield FailingDB(db)
    store.connect=fail_connect
    with pytest.raises(sqlite3.OperationalError,match='injected'): s.submit(q['id'],{'expected_version':0,'question_version':1,'answer':'x','self_checks':[0,1]})
    store.connect=original
    assert s.bootstrap()['drafts']=={} and s.bootstrap()['submissions']==[]


def test_date_boundary_archived_knowledge_and_clock(setup):
    store,s=setup; s.save_question(None,question()); event(store)
    s.clock=lambda: datetime(2026,12,2,16,tzinfo=timezone.utc)
    assert s.bootstrap()['today']=='2026-12-03' and s.bootstrap()['candidates']==[]
    event(store,day='2026-12-03')
    assert len(s.bootstrap()['candidates'])==1
    AssetService(store).update('knowledge','K01',{'expected_version':1,'status':'archived'})
    assert s.bootstrap()['candidates']==[]
    with pytest.raises(ValueError): s.bootstrap(['K01'])
    s.clock=lambda: datetime(2026,12,2)
    with pytest.raises(ValueError): s.bootstrap()


def test_teaching_snapshot_and_archived_knowledge_remain_historical(setup):
    store,s=setup; q=s.save_question(None,question()); event(store)
    teaching={'sections':[{'title':'Extra','body':'Original pedagogy'}],'examples':['Extra example'],'key_points':[],'mistakes':[],'confusions':[],'checklist':[]}
    with store.connect() as db:
        db.execute('UPDATE knowledge_teaching SET version=1,body_json=? WHERE knowledge_id=?',(json.dumps(teaching),'K01'))
    result=s.submit(q['id'],{'expected_version':0,'question_version':1,'answer':'Snapshot','self_checks':[0,1]})
    saved=result['submission']; assert saved['knowledge'][0]['teaching']==teaching
    assert saved['knowledge'][0]['teaching_version']==1
    from back.app.services.study import StudyService
    updated={**teaching,'examples':['Changed'],'checklist':['New checklist'],'key_points':['New key point']}
    StudyService(store).save_content('K01',{'expected_version':1,**updated})
    later=s.submit(q['id'],{'expected_version':1,'question_version':1,'answer':'Updated pedagogy','self_checks':[]})['submission']
    assert later['knowledge'][0]['teaching_version']==2 and later['knowledge'][0]['teaching']==updated
    assert saved['knowledge'][0]['teaching']==teaching
    AssetService(store).update('knowledge','K01',{'expected_version':1,'status':'archived','content':'Archived edited content'})
    b=s.bootstrap(); assert b['candidates']==[] and b['plan']['question_ids']==[]
    assert {x['id']:x for x in b['submissions']}=={x['id']:x for x in (saved,later)}
    assert b['plan']['question_ids']==[]
    with pytest.raises(ValueError): s.save_plan({'expected_version':0,'question_ids':[q['id']]})
    with pytest.raises(ValueError): s.save_draft(q['id'],{'expected_version':1,'answer':'No new work','self_checks':[]})
    s.save_question(q['id'],question(expected_version=1,status='archived'))
    assert {x['id']:x for x in s.bootstrap()['submissions']}=={x['id']:x for x in (saved,later)}


def test_default_three_and_partial_selfcheck_stays_pending(setup):
    store,s=setup; event(store)
    questions=[s.save_question(None,question(title='Question '+str(i))) for i in range(5)]
    assert len(s.bootstrap()['plan']['question_ids'])==3
    q=questions[0]
    result=s.submit(q['id'],{'expected_version':0,'question_version':1,'answer':'Partial','self_checks':[0]})
    assert result['submission']['completed'] is False
    assert q['id'] in [c['id'] for c in s.bootstrap()['candidates']]
    assert len(s.bootstrap()['plan']['question_ids'])==3


def test_manual_review_plan_never_marks_study_and_retains_prior_day(setup):
    store,s=setup; q=s.save_question(None,question())
    s.save_plan({'expected_version':0,'question_ids':[q['id']]})
    s.submit(q['id'],{'expected_version':0,'question_version':1,'answer':'Review','self_checks':[0,1]})
    with store.connect() as db: assert db.execute('SELECT COUNT(*) FROM knowledge_study_events').fetchone()[0]==0
    s.clock=lambda: datetime(2026,12,2,16,tzinfo=timezone.utc)
    b=s.bootstrap(); assert b['plan']['question_ids']==[] and b['plan']['version']==0
    assert b['plans']==[{'date':'2026-12-02','version':1,'question_ids':[q['id']]}]
    assert len(b['submissions'])==1


def test_write_date_sampled_after_write_locks(setup):
    store,s=setup; q=s.save_question(None,question())
    current=[datetime(2026,12,2,15,59,tzinfo=timezone.utc)]
    s.clock=lambda: current[0]
    begin=s._begin
    def cross_midnight(db,write=False):
        begin(db,write)
        if write: current[0]=datetime(2026,12,2,16,1,tzinfo=timezone.utc)
    s._begin=cross_midnight
    assert s.save_plan({'expected_version':0,'question_ids':[]})['date']=='2026-12-03'
    current[0]=datetime(2026,12,2,15,59,tzinfo=timezone.utc)
    result=s.submit(q['id'],{'expected_version':0,'question_version':1,'answer':'After lock','self_checks':[0,1]})
    assert result['today']=='2026-12-03'
    assert result['draft']['at'].startswith('2026-12-03T')
    assert result['submission']['at']==result['draft']['at']


def test_unavailable_extension(tmp_path):
    s=implementation()(Store(tmp_path/'no-extension.db'))
    with pytest.raises(RuntimeError,match='unavailable'): s.bootstrap()


def test_explicit_seed_preserves_user_question_and_assets(setup):
    store,s=setup
    assert importlib.util.find_spec('back.app.learning.practice_seed'), 'practice seed missing'
    from back.app.learning.practice_seed import seed_questions
    from back.app.learning.catalog import load_catalog
    with store.connect() as db: before=[tuple(r) for r in db.execute('SELECT * FROM knowledge_nodes ORDER BY id')]
    assert seed_questions(store)==6
    b=s.bootstrap([k['id'] for k in s.bootstrap()['knowledge']]); assert len(b['questions'])==6
    q=next(x for x in b['questions'] if x['id']=='study-question-T02')
    assert 'E1' in q['prompt'] and 'E2' in q['prompt'] and '教学参考' in q['reference_answer']
    for field in ('prompt','reference_answer','explanation'):
        assert chr(10) in q[field] and chr(92)+'n' not in q[field]
    from back.app.learning.practice_scenarios import SCENARIOS
    assert q['reference_answer'] == SCENARIOS['T02']['reference_answer']
    assert '库存10件' in q['reference_answer'] and '299.99' in q['prompt']
    assert set(q['knowledge_ids'])=={'study-order-requirements','K01'}
    s.save_question(q['id'],{**question(expected_version=1), 'reference_answer':'User reference'})
    assert seed_questions(store)==0
    assert next(x for x in s.bootstrap()['questions'] if x['id']==q['id'])['reference_answer']=='User reference'
    with store.connect() as db: assert before==[tuple(r) for r in db.execute('SELECT * FROM knowledge_nodes ORDER BY id')]


def submit_at(service, qid, at, checks, expected_version=0, question_version=1, answer='answer'):
    service.clock=lambda: at
    return service.submit(qid,{'expected_version':expected_version,'question_version':question_version,'answer':answer,'self_checks':checks})


def test_mistakes_empty_without_draft_or_submission(setup):
    _,s=setup
    assert s.mistakes()=={'today':'2026-12-02','items':[]}


def test_mistakes_draft_only_never_submitted(setup):
    _,s=setup; q=s.save_question(None,question(rubric=['a','b','c']))
    s.save_draft(q['id'],{'expected_version':0,'answer':'partial','self_checks':[0]})
    assert s.mistakes()['items']==[dict(question_id=q['id'],title='Boundary',knowledge_ids=['K01'],checked_count=1,rubric_count=3,complete=False,submitted_at=None,state='draft_only')]


def test_mistakes_partial_submission_and_complete_clears(setup):
    _,s=setup
    partial=s.save_question(None,question(title='Partial',rubric=['a','b','c']))
    submit_at(s,partial['id'],datetime(2026,12,2,2,tzinfo=timezone.utc),[0])
    items=s.mistakes()['items']; assert len(items)==1
    item=items[0]; assert item['state']=='submitted' and item['complete'] is False
    assert item['checked_count']==1 and item['rubric_count']==3
    assert item['submitted_at'].startswith('2026-12-02T10:00')
    full=s.save_question(None,question(title='Full',rubric=['a','b','c']))
    submit_at(s,full['id'],datetime(2026,12,2,3,tzinfo=timezone.utc),[0,1,2])
    assert [i['question_id'] for i in s.mistakes()['items']]==[partial['id']]
    submit_at(s,partial['id'],datetime(2026,12,2,4,tzinfo=timezone.utc),[0,1,2],expected_version=1)
    assert s.mistakes()['items']==[]


def test_mistakes_latest_submission_wins_both_directions(setup):
    _,s=setup; q=s.save_question(None,question(rubric=['a','b','c']))
    submit_at(s,q['id'],datetime(2026,12,2,2,tzinfo=timezone.utc),[0,1,2])
    assert s.mistakes()['items']==[]
    submit_at(s,q['id'],datetime(2026,12,2,3,tzinfo=timezone.utc),[0],expected_version=1)
    items=s.mistakes()['items']; assert len(items)==1 and items[0]['checked_count']==1
    assert items[0]['submitted_at'].startswith('2026-12-02T11:00') and items[0]['complete'] is False
    submit_at(s,q['id'],datetime(2026,12,2,4,tzinfo=timezone.utc),[0,1,2],expected_version=2)
    assert s.mistakes()['items']==[]


def test_mistakes_counts_snapshot_rubric_after_question_version_change(setup):
    _,s=setup; q=s.save_question(None,question(rubric=['a','b']))
    submit_at(s,q['id'],datetime(2026,12,2,2,tzinfo=timezone.utc),[0])
    s.save_question(q['id'],question(rubric=['a','b','c'],expected_version=1))
    assert len(s.bootstrap()['questions'][0]['rubric'])==3
    items=s.mistakes()['items']
    assert len(items)==1 and items[0]['rubric_count']==2 and items[0]['checked_count']==1


def test_mistakes_orders_latest_desc_and_drafts_last_with_read_transaction(setup):
    store,s=setup
    a=s.save_question(None,question(title='A',rubric=['a','b','c']))
    b=s.save_question(None,question(title='B',rubric=['a','b','c']))
    c=s.save_question(None,question(title='C',rubric=['a','b','c']))
    submit_at(s,a['id'],datetime(2026,12,2,2,tzinfo=timezone.utc),[0])
    submit_at(s,b['id'],datetime(2026,12,2,3,tzinfo=timezone.utc),[0])
    s.save_draft(c['id'],{'expected_version':0,'answer':'draft','self_checks':[]})
    submit_at(s,a['id'],datetime(2026,12,2,4,tzinfo=timezone.utc),[0],expected_version=1)
    calls=[]; original=store.dialect.begin
    def begin(db,write=False): calls.append(write); return original(db,write)
    store.dialect.begin=begin
    try: items=s.mistakes()['items']
    finally: store.dialect.begin=original
    assert calls==[False]
    assert [i['question_id'] for i in items]==[a['id'],b['id'],c['id']]
    assert [i['state'] for i in items]==['submitted','submitted','draft_only']


def test_mistakes_excludes_archived_question_and_knowledge(setup):
    store,s=setup; q=s.save_question(None,question(rubric=['a','b','c']))
    submit_at(s,q['id'],datetime(2026,12,2,2,tzinfo=timezone.utc),[0])
    assert len(s.mistakes()['items'])==1
    s.save_question(q['id'],question(title='Boundary',rubric=['a','b','c'],expected_version=1,status='archived'))
    assert s.mistakes()['items']==[]
    other=s.save_question(None,question(title='Second',rubric=['a','b','c']))
    submit_at(s,other['id'],datetime(2026,12,2,3,tzinfo=timezone.utc),[0])
    assert len(s.mistakes()['items'])==1
    AssetService(store).update('knowledge','K01',{'expected_version':1,'status':'archived'})
    assert s.mistakes()['items']==[]


def test_bootstrap_knowledge_questions_and_my_status(setup):
    store,s=setup
    a=s.save_question(None,question(title='A'))
    b=s.save_question(None,question(title='B'))
    c=s.save_question(None,question(title='C'))
    d=s.save_question(None,question(title='D',status='draft',reference_answer='',explanation='',rubric=[],knowledge_ids=[]))
    e=s.save_question(None,question(title='E',knowledge_ids=['K03']))
    s.save_draft(b['id'],{'expected_version':0,'answer':'draft','self_checks':[0]})
    submit_at(s,c['id'],datetime(2026,12,2,2,tzinfo=timezone.utc),[0])
    b0=s.bootstrap()
    assert b0['knowledge_questions']['K01']==sorted([a['id'],b['id'],c['id']])
    assert b0['knowledge_questions']['K03']==[e['id']]
    assert b0['knowledge_questions']['K02']==[]
    assert all(d['id'] not in ids for ids in b0['knowledge_questions'].values())
    statuses={q['id']:q['my_status'] for q in b0['questions']}
    assert statuses=={a['id']:'untouched',b['id']:'draft',c['id']:'submitted',d['id']:'untouched',e['id']:'untouched'}
    AssetService(store).update('knowledge','K03',{'expected_version':1,'status':'archived'})
    b1=s.bootstrap()
    assert 'K03' not in b1['knowledge_questions']
    assert all(e['id'] not in ids for ids in b1['knowledge_questions'].values())
    s.save_question(a['id'],question(title='A',expected_version=1,status='archived'))
    assert a['id'] not in s.bootstrap()['knowledge_questions']['K01']
