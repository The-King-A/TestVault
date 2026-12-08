"""Practice mistakes HTTP: real disposable SQLite, loopback port zero."""
import json
import threading
import urllib.request
import urllib.error

import pytest
from back.app.api.server import create_server
from back.app.db.repositories.store import Store
from back.tests.test_practice import question


@pytest.fixture
def http(tmp_path):
    from back.app.db.learning_schema import upgrade_sqlite
    from back.app.db.study_schema import upgrade
    store=Store(tmp_path/'practice-http.db'); upgrade_sqlite(store); upgrade(store)
    server=create_server(0,store.path)
    thread=threading.Thread(target=server.serve_forever,daemon=True); thread.start()
    def request(path,data=None):
        req=urllib.request.Request(f'http://127.0.0.1:{server.server_port}'+path,data=None if data is None else json.dumps(data).encode(),headers={'Content-Type':'application/json'})
        try: response=urllib.request.urlopen(req)
        except urllib.error.HTTPError as e: response=e
        with response: return response.code,json.loads(response.read())
    yield request
    server.shutdown(); thread.join(); server.server_close()


def test_mistakes_route_empty_and_bootstrap_fields(http):
    code,body=http('/api/practice/mistakes'); assert code==200
    assert body=={'today':body['today'],'items':[]}
    code,b=http('/api/practice'); assert code==200
    assert b['knowledge_questions'] and all(isinstance(v,list) for v in b['knowledge_questions'].values())
    assert all(q['my_status']=='untouched' for q in b['questions'])


def test_mistakes_route_reports_partial_submission(http):
    code,q=http('/api/practice/questions',question(rubric=['a','b','c'])); assert code==201
    code,saved=http('/api/practice/questions/'+q['id']+'/submit',dict(expected_version=0,question_version=1,answer='only one',self_checks=[0]))
    assert code==200 and saved['submission']['completed'] is False
    code,m=http('/api/practice/mistakes'); assert code==200
    assert m['items']==[dict(question_id=q['id'],title='Boundary',knowledge_ids=['K01'],checked_count=1,rubric_count=3,complete=False,submitted_at=saved['submission']['at'],state='submitted')]
    assert m['today']==http('/api/practice')[1]['today']
    b=http('/api/practice')[1]
    assert b['knowledge_questions']['K01']==[q['id']]
    assert next(x for x in b['questions'] if x['id']==q['id'])['my_status']=='submitted'


def test_mistakes_route_rejects_query_and_unknown_paths(http):
    assert http('/api/practice/mistakes?x=1')[0]==400
    assert http('/api/practice/mistakes/extra')[0]==404
    assert http('/api/practice/mistakes',question())[0]==404


def test_mistakes_unavailable_keeps_existing_500_semantics(tmp_path):
    store=Store(tmp_path/'base.db')
    server=create_server(0,store.path)
    thread=threading.Thread(target=server.serve_forever,daemon=True); thread.start()
    def request(path):
        try: response=urllib.request.urlopen(f'http://127.0.0.1:{server.server_port}'+path)
        except urllib.error.HTTPError as e: response=e
        with response: return response.code,json.loads(response.read())
    try:
        code,bootstrap=request('/api/practice')
        assert code==500 and 'upgrade_study' not in str(bootstrap['error'])
        code,mistakes=request('/api/practice/mistakes')
        assert code==500 and mistakes==bootstrap
    finally:
        server.shutdown(); thread.join(); server.server_close()


def test_journal_routes_round_trip_and_conflict(http):
    code,q=http('/api/practice/questions',question(rubric=['a','b'])); assert code==201
    code,view=http('/api/practice/questions/'+q['id']+'/journal'); assert code==200
    assert view==dict(question_id=q['id'],question_title='Boundary',version=0,note='',updated_at=None)
    code,saved=http('/api/practice/questions/'+q['id']+'/journal',dict(expected_version=0,note='先写条件再取值'))
    assert code==200 and saved['version']==1 and saved['note']=='先写条件再取值'
    code,fresh=http('/api/practice/questions/'+q['id']+'/journal'); assert fresh==saved
    code,conflict=http('/api/practice/questions/'+q['id']+'/journal',dict(expected_version=0,note='old client'))
    assert code==409 and '刷新' in conflict['error'] and '保留草稿' in conflict['error']
    code,after=http('/api/practice/questions/'+q['id']+'/journal'); assert after['note']=='先写条件再取值'
    code,missing=http('/api/practice/questions/missing/journal'); assert code==404
    code,bad=http('/api/practice/questions/'+q['id']+'/journal',dict(expected_version=0,note='x'*4001)); assert code==400


def test_scope_all_route_and_unknown_parameters(http):
    code,q=http('/api/practice/questions',question(rubric=['a','b'])); assert code==201
    code,b=http('/api/practice?scope=all'); assert code==200 and b['scope']['mode']=='all'
    assert [item['id'] for item in b['recommendations']]==[q['id']]
    assert 'all' in b['recommendations'][0]['sources']
    assert http('/api/practice?scope=every')[0]==400
    assert http('/api/practice?scope=all&knowledge_id=K01')[0]==400


def test_objective_question_is_scored_by_its_answer_key(http):
    payload = question(rubric=[], kind='choice', options=['下单成功', '返回 400 且订单表无新行', '没有反应'],
                       answer_key=[1], why='要写可观察的结果与不产生副作用')
    code, created = http('/api/practice/questions', payload)
    assert code == 201
    code, body = http('/api/practice/questions/' + created['id'] + '/grade',
                      {'expected_version': 0, 'selection': [1]})
    assert code == 200 and body['correct'] is True
    code, body = http('/api/practice/questions/' + created['id'] + '/grade',
                      {'expected_version': body['draft']['version'], 'selection': [0]})
    assert code == 200 and body['correct'] is False
