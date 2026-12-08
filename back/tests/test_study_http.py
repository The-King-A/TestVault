"""Task4 adapter integration: migrated disposable SQLite, loopback port zero."""
import json
import threading
import urllib.request
import urllib.error
from unittest.mock import patch
import pytest
from back.app.api.server import create_server, STATIC_FILES
from back.app.db.repositories.store import Store
from back.tests.test_practice import question

@pytest.fixture
def http(tmp_path):
    from back.app.db.learning_schema import upgrade_sqlite
    from back.app.db.study_schema import upgrade
    store=Store(tmp_path/'http.db'); upgrade_sqlite(store); upgrade(store)
    server=create_server(0,store.path)
    thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
    def request(path,data=None):
        req=urllib.request.Request(f'http://127.0.0.1:{server.server_port}'+path,data=None if data is None else json.dumps(data).encode(),headers={'Content-Type':'application/json'})
        try: response=urllib.request.urlopen(req)
        except urllib.error.HTTPError as e: response=e
        with response: return response.code,json.loads(response.read())
    yield request
    server.shutdown();thread.join();server.server_close()

def test_study_practice_flow(http):
    code,b=http('/api/study'); assert code==200
    assert not b['today_studied']
    assert http('/api/study/knowledge/K01/record',dict(expected_version=0,state='learned',flags=['important'],note='draft'))[0]==200
    assert not http('/api/study')[1]['today_studied']
    code,event=http('/api/study/knowledge/K01/learned',{});assert code==200
    assert http('/api/study/knowledge/K01/learned',{})[1]==event
    code,q=http('/api/practice/questions',question());assert code==201
    b=http('/api/practice')[1];assert b['candidates'][0]['id']==q['id']
    assert http('/api/practice/plan',dict(expected_version=0,question_ids=[]))[0]==200
    assert http('/api/practice')[1]['plan']['question_ids']==[]
    data=dict(expected_version=0,answer='my answer',self_checks=[0,1])
    assert not http('/api/practice/questions/'+q['id']+'/draft',data)[1]['completed']
    code,saved=http('/api/practice/questions/'+q['id']+'/submit',dict(data,expected_version=1,question_version=1))
    assert code==200 and saved['draft']['completed']
    assert saved['submission']['question']['reference_answer']==q['reference_answer']
    exported=http('/api/export')[1]['tables'];assert 'practice_submissions' in exported

def test_query_and_error_boundaries(http):
    assert http('/api/practice?knowledge_id=')[1]['recommendation_source']=='review'
    for query in ('x=1','knowledge_id=&knowledge_id=K01','knowledge_id=K01&knowledge_id=K01'):
        assert http('/api/practice?'+query)[0]==400
    assert http('/api/practice?knowledge_id=missing')[0]==400  # invalid review selection
    assert http('/api/study/knowledge/missing/learned',{})[0]==404
    assert http('/api/study/knowledge/K01/learned',{'date':'fake'})[0]==400
    data=dict(expected_version=0,state='in_progress',flags=[],note='mine')
    assert http('/api/study/knowledge/K01/record',data)[0]==200
    assert http('/api/study/knowledge/K01/record',data)[0]==409
    assert http('/api/practice/questions',{'unexpected':True})[0]==400
    from back.app.services.study import StudyService
    with patch.object(StudyService,'bootstrap',side_effect=RuntimeError('private-canary')):
        code,error=http('/api/study')
    assert code==500 and 'canary' not in str(error)

def test_static_map():
    assert STATIC_FILES['/']==STATIC_FILES['/study.html']=='pages/study.html'
    assert STATIC_FILES['/learning.html']=='pages/learning.html'
    assert STATIC_FILES['/practice.html']=='pages/practice.html'
    assert '/workbench.html' not in STATIC_FILES
