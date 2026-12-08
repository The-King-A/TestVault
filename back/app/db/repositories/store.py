"""Typed SQLite compatibility adapter; run evidence is immutable after insertion."""
import hashlib
import json
import os
import sqlite3
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

from back.app.db.migrations.runner import migrate, SCHEMA_VERSION
from back.app.db.dialects import SQLiteDialect, MySQLDialect


def _json(value):
    return json.dumps(value, ensure_ascii=False, allow_nan=False)


def _text(data, key, required=False, limit=20000):
    value = data.get(key, '')
    if not isinstance(value, str) or len(value) > limit or (required and not value.strip()):
        raise ValueError(f'{key} must be {"non-empty " if required else ""}text, at most {limit} characters')
    return value.strip() if required else value


def _now():
    return datetime.now(timezone.utc).isoformat()


class Store:
    def __init__(self, path: Path = None):
        self.path = Path(path) if path is not None else None
        self.dialect = SQLiteDialect() if path is not None else MySQLDialect()
        self.database = None
        if path is not None:
            migrate(self.path)
        else:
            from back.app.db.mysql import MySQLConfig, MySQLDatabase, validate_schema
            self.database = MySQLDatabase(MySQLConfig.from_env())
            with self.database.connect() as db:
                validate_schema(db)

    @contextmanager
    def connect(self):
        if self.database is not None:
            with self.database.connect() as db:
                yield db
            return
        db = sqlite3.connect(self.path, timeout=30)
        db.row_factory = sqlite3.Row
        db.execute('PRAGMA foreign_keys=ON')
        db.execute('PRAGMA busy_timeout=30000')
        try:
            with db:
                yield db
        finally:
            db.close()

    def _links(self, db, table, owner, rid, target):
        return [r[0] for r in db.execute(f'SELECT {target} FROM {table} WHERE {owner}=? ORDER BY {target}', (rid,))]

    def _knowledge(self, db, row):
        result = dict(row)
        # Related/contrast edges display bidirectionally; prerequisites stay directed.
        result['related'] = [r[0] for r in db.execute("SELECT target_id FROM knowledge_relations WHERE source_id=? UNION SELECT source_id FROM knowledge_relations WHERE target_id=? AND relation_type IN ('related','contrast') ORDER BY 1", (row['id'],row['id']))]
        return result

    def _scenario(self, db, row):
        result = dict(row)
        sid = row['id']
        result['knowledge_ids'] = self._links(db,'scenario_knowledge_links','scenario_id',sid,'knowledge_id')
        result['clause_ids'] = self._links(db,'scenario_clause_links','scenario_id',sid,'clause_id')
        result['risks'] = [r[0] for r in db.execute("SELECT label FROM scenario_risks WHERE scenario_id=? AND status='active' ORDER BY position,id", (sid,))]
        result['sample_cases'] = [json.loads(r[0]) for r in db.execute('SELECT body_json FROM scenario_samples WHERE scenario_id=? ORDER BY position,id', (sid,))]
        return result

    def scenario(self, sid: str) -> dict:
        with self.connect() as db:
            row = db.execute('SELECT * FROM scenarios WHERE id=?', (sid,)).fetchone()
            if row is None:
                raise ValueError('场景不存在')
            return self._scenario(db,row)

    def capture_context(self, sid: str) -> dict:
        """Read all prompt context in one consistent read transaction."""
        with self.connect() as db:
            self.dialect.begin(db)
            row = db.execute("SELECT * FROM scenarios WHERE id=? AND status='active'", (sid,)).fetchone()
            if row is None:
                raise ValueError('场景不存在或已归档')
            scenario = self._scenario(db,row)
            knowledge = [self._knowledge(db,r) for r in db.execute('SELECT k.* FROM knowledge_nodes k JOIN scenario_knowledge_links l ON l.knowledge_id=k.id WHERE l.scenario_id=? ORDER BY k.id', (sid,))]
            clauses = [dict(r) for r in db.execute('SELECT DISTINCT c.*,d.title AS document_title,d.document_version,d.version AS document_revision FROM clauses c JOIN documents d ON d.id=c.document_id WHERE c.id IN (SELECT clause_id FROM scenario_clause_links WHERE scenario_id=? UNION SELECT l.clause_id FROM knowledge_clause_links l JOIN scenario_knowledge_links s ON s.knowledge_id=l.knowledge_id WHERE s.scenario_id=?) ORDER BY c.id', (sid,sid))]
            return {'snapshot_origin':'captured','scenario':scenario,'knowledge':knowledge,'clauses':clauses}

    def _run(self, db, row):
        snap = dict(db.execute('SELECT * FROM run_snapshots WHERE run_id=?', (row['id'],)).fetchone())
        # Preserve unknown migrated fields, then overlay the authoritative typed values.
        result = json.loads(snap['legacy_source_json']) if snap['legacy_source_json'] else {}
        result.update(dict(row))
        snapshot = {'snapshot_origin':snap['snapshot_origin'], 'input':snap['input'], 'raw_output':snap['raw_output'], 'review_text':snap['review_text']}
        for public, column in [('scenario','scenario_json'),('clauses','clauses_json'),('knowledge','knowledge_json'),('generated_cases','generated_cases_json'),('reviewed_cases','reviewed_cases_json'),('checks','checks_json')]:
            snapshot[public] = json.loads(snap[column]) if snap[column] is not None else None
        result.update(input=snapshot['input'],raw_output=snapshot['raw_output'],cases=snapshot['generated_cases'],reviewed_cases=snapshot['reviewed_cases'],checks=snapshot['checks'],review=snapshot['review_text'],snapshot=snapshot,snapshot_origin=snapshot['snapshot_origin'])
        history = [{'decision':r['decision'],'reason':r['reason'],'at':r['created_at']} for r in db.execute('SELECT * FROM human_reviews WHERE run_id=? ORDER BY sequence', (row['id'],))]
        result.pop('human_review',None)
        result['human_review_history'] = history
        if history:
            result['human_review'] = history[-1]
        return result

    def _records(self, db, kind):
        if kind == 'run':
            return [self._run(db,r) for r in db.execute('SELECT * FROM ai_runs ORDER BY '+self.dialect.record_order())]
        if kind not in ('case','note'):
            raise ValueError('unknown record kind')
        table = 'test_cases' if kind == 'case' else 'notes'
        rows = db.execute(f'SELECT * FROM {table}'+(" WHERE status='active'" if kind=='case' else '')+' ORDER BY '+self.dialect.record_order())
        results=[]
        for row in rows:
            result=dict(row)
            rid=row['id']
            if kind=='case':
                result['risk']=result.pop('risk_note')
                for name,target in [('knowledge','knowledge_id'),('clause','clause_id'),('risk','risk_id')]:
                    result[name+'_ids']=self._links(db,f'case_{name}_links','case_id',rid,target)
            else:
                for name,target in [('knowledge','knowledge_id'),('scenario','scenario_id'),('case','case_id')]:
                    result[name+'_ids']=self._links(db,f'note_{name}_links','note_id',rid,target)
                result['node_id']=next(iter(result['knowledge_ids']),None)
            results.append(result)
        return results

    def records(self, kind: str) -> list[dict]:
        with self.connect() as db:
            self.dialect.begin(db)
            return self._records(db,kind)

    def bootstrap(self) -> dict:
        with self.connect() as db:
            self.dialect.begin(db)
            cases,runs,notes=(self._records(db,k) for k in ('case','run','note'))
            return {'schema_version':SCHEMA_VERSION,'knowledge':[self._knowledge(db,r) for r in db.execute("SELECT * FROM knowledge_nodes WHERE status='active' ORDER BY id")], 'scenarios':[self._scenario(db,r) for r in db.execute("SELECT * FROM scenarios WHERE status='active' ORDER BY id")], 'cases':cases,'runs':runs,'notes':notes, 'models':[{'id':m,'configured':all(os.getenv(f'AI_{m}_{k}') for k in ('BASE_URL','MODEL','API_KEY'))} for m in ('A','B')], 'summary':{'manual_cases':len(cases),'runs':len(runs),'notes':len(notes)}}

    def _active(self, db, table, rid):
        if not isinstance(rid,str) or not rid.strip() or db.execute(f"SELECT 1 FROM {table} WHERE id=? AND status='active'", (rid,)).fetchone() is None:
            raise ValueError(f'invalid or archived reference: {table}')

    def _add_links(self, db, kind, rid, data):
        targets = [('knowledge','knowledge_nodes'),('clause','clauses'),('risk','scenario_risks')] if kind=='case' else [('knowledge','knowledge_nodes'),('scenario','scenarios'),('case','test_cases')]
        for name,table in targets:
            ids=data.get(name+'_ids',[])
            if kind=='note' and name=='knowledge' and data.get('node_id'):
                if not isinstance(ids,list): raise ValueError('knowledge_ids must be a list')
                ids=ids+[data['node_id']]
            if not isinstance(ids,list) or any(not isinstance(target,str) or not target.strip() for target in ids):
                raise ValueError(f'{name}_ids must be a list of non-empty text IDs')
            for target in dict.fromkeys(ids):
                self._active(db,table,target)
                db.execute(f'INSERT INTO {kind}_{name}_links VALUES (?,?)', (rid,target))

    def _valid_generation(self, db, rid, sid):
        if not isinstance(rid,str): raise ValueError('invalid source run')
        row=db.execute("SELECT * FROM ai_runs WHERE id=? AND scenario_id=? AND task='generate' AND status='completed'", (rid,sid)).fetchone()
        if row is None: raise ValueError('source/target must be a completed generation for this scenario')
        return row

    def save(self, kind: str, data: dict) -> dict:
        data=dict(data)
        rid=data.setdefault('id',uuid.uuid4().hex)
        _text(data,'id',True)
        stamp=data.setdefault('created_at',_now())
        if not isinstance(stamp,str): raise ValueError('created_at must be UTC timestamp')
        try:
            parsed=datetime.fromisoformat(stamp.replace('Z','+00:00'))
            if parsed.tzinfo is None or parsed.utcoffset().total_seconds()!=0: raise ValueError()
        except ValueError:
            raise ValueError('created_at must be UTC timestamp') from None
        try:
            with self.connect() as db:
                self.dialect.begin(db, write=True)
                if kind=='run':
                    if db.execute('SELECT 1 FROM ai_runs WHERE id=?',(rid,)).fetchone():
                        raise ValueError('run evidence is immutable; use append_review')
                    self._save_run(db,data)
                    return self._run(db,db.execute('SELECT * FROM ai_runs WHERE id=?',(rid,)).fetchone())
                if kind not in ('case','note'): raise ValueError('unknown record kind')
                if kind=='case':
                    self._active(db,'scenarios',data.get('scenario_id'))
                    for key in ('title','steps','expected'): data[key]=_text(data,key,True)
                    source=data.get('source','manual')
                    if source=='ai_adopted': self._valid_generation(db,data.get('source_run_id'),data['scenario_id'])
                    elif data.get('source_run_id') is not None: raise ValueError('only ai_adopted cases have source_run_id')
                    db.execute('INSERT INTO test_cases(id,scenario_id,title,precondition,steps,expected,risk_note,priority,source,source_run_id,created_at,updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)', (rid,data['scenario_id'],data['title'],_text(data,'precondition'),data['steps'],data['expected'],_text(data,'risk'),data.get('priority','P2'),source,data.get('source_run_id'),stamp,stamp))
                else:
                    db.execute('INSERT INTO notes(id,content,created_at,updated_at) VALUES (?,?,?,?)',(rid,_text(data,'content',True),stamp,stamp))
                self._add_links(db,kind,rid,data)
                if kind=='note' and not any(db.execute(f'SELECT 1 FROM note_{name}_links WHERE note_id=?',(rid,)).fetchone() for name in ('knowledge','scenario','case')):
                    raise ValueError('note must link to at least one asset')
                result=next(r for r in self._records(db,kind) if r['id']==rid)
                if kind=='case':
                    db.execute('INSERT INTO asset_revisions VALUES (?,?,?,?,?,?,?)',(uuid.uuid4().hex,'case',rid,1,_json(result),stamp,'created'))
                return result
        except sqlite3.IntegrityError:
            raise ValueError('invalid record or reference; nothing was saved') from None

    def _save_run(self, db, data):
        # Context capture required an active scenario before the model call.
        # Archiving during that call must not discard completed/error evidence.
        sid=data.get('scenario_id')
        if not isinstance(sid,str) or not db.execute('SELECT 1 FROM scenarios WHERE id=?',(sid,)).fetchone():
            raise ValueError('invalid scenario reference')
        target=data.get('target_run_id')
        if target is not None:
            previous=self._valid_generation(db,target,data['scenario_id'])
            if data.get('task')!='review' or (data.get('mode')=='live' and previous['mode']=='demo'):
                raise ValueError('invalid review target')
        snap=data.get('snapshot')
        if not isinstance(snap,dict) or snap.get('snapshot_origin')!='captured' or not isinstance(snap.get('scenario'),dict) or snap['scenario'].get('id')!=data['scenario_id']:
            raise ValueError('new runs require captured context')
        for key in ('model_slot','model','prompt_version','input_hash'): _text(data,key,True)
        prompt=_text(data,'input',limit=2_000_000)
        if data['input_hash'] != hashlib.sha256(prompt.encode()).hexdigest():
            raise ValueError('input_hash must match the exact input')
        columns=('id','scenario_id','task','mode','model_slot','model','status','target_run_id','prompt_version','input_hash','temperature','endpoint_host','duration_ms','notice','error','created_at')
        values={**data,'target_run_id':target,'temperature':data.get('temperature'),'endpoint_host':data.get('endpoint_host'),'duration_ms':data.get('duration_ms',0),'notice':data.get('notice',''),'error':data.get('error')}
        db.execute('INSERT INTO ai_runs('+','.join(columns)+') VALUES ('+','.join('?' for _ in columns)+')',tuple(values[k] for k in columns))
        db.execute('INSERT INTO run_snapshots VALUES (?,?,?,?,?,?,?,?,?,?,?,?)',(data['id'],'captured',_json(snap['scenario']),_json(snap['clauses']),_json(snap['knowledge']),data['input'],data.get('raw_output'),_json(data.get('cases',[])),_json(data.get('reviewed_cases',[])),_json(data['checks']) if data.get('checks') is not None else None,data.get('review',''),None))

    def append_review(self, run_id: str, data: dict) -> dict:
        decision=_text(data,'decision',True)
        if decision not in ('accepted','rejected','needs_revision'): raise ValueError('复核结论无效')
        reason=_text(data,'reason',True)
        with self.connect() as db:
            self.dialect.begin(db, write=True)
            self.dialect.lock(db, 'ai_runs', run_id)
            row=db.execute('SELECT * FROM ai_runs WHERE id=?',(run_id,)).fetchone()
            if row is None: raise ValueError('运行记录不存在')
            sequence=self.dialect.review_sequence(db, run_id)
            db.execute('INSERT INTO human_reviews VALUES (?,?,?,?,?,?)',(uuid.uuid4().hex,run_id,decision,reason,_now(),sequence))
            return self._run(db,row)
