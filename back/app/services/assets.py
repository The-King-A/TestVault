"""Editable local assets; every mutation and complete revision share one transaction."""
import json
import sqlite3
import uuid
from datetime import datetime, timezone


class ConflictError(ValueError):
    """The submitted expected_version no longer matches the stored asset."""


# SQL identifiers come exclusively from these static mappings, never request text.
ASSETS = {
    'knowledge': ('knowledge_nodes', 'knowledge', ('title','summary','content','examples','pitfalls'), ('title','summary')),
    'documents': ('documents', 'document', ('title','source_type','source_ref','document_version','content'), ('title','content')),
    'clauses': ('clauses', 'clause', ('document_id','clause_number','title','content'), ('document_id','clause_number','title','content')),
    'scenarios': ('scenarios', 'scenario', ('title','domain','difficulty','requirement'), ('title','domain','difficulty','requirement')),
    'cases': ('test_cases', 'case', ('scenario_id','title','precondition','steps','expected','risk_note','priority','source','source_run_id'), ('scenario_id','title','steps','expected')),
}
# field, link table, owner column, target column, target table, relation type
LINKS = {
    'knowledge': (
        ('related_ids','knowledge_relations','source_id','target_id','knowledge_nodes','related'),
        ('prerequisite_ids','knowledge_relations','source_id','target_id','knowledge_nodes','prerequisite'),
        ('contrast_ids','knowledge_relations','source_id','target_id','knowledge_nodes','contrast'),
        ('clause_ids','knowledge_clause_links','knowledge_id','clause_id','clauses',None)),
    'scenarios': (
        ('knowledge_ids','scenario_knowledge_links','scenario_id','knowledge_id','knowledge_nodes',None),
        ('clause_ids','scenario_clause_links','scenario_id','clause_id','clauses',None)),
    'cases': (
        ('knowledge_ids','case_knowledge_links','case_id','knowledge_id','knowledge_nodes',None),
        ('clause_ids','case_clause_links','case_id','clause_id','clauses',None),
        ('risk_ids','case_risk_links','case_id','risk_id','scenario_risks',None)),
}


def _text(value, name, required=False, limit=20000):
    if not isinstance(value,str) or len(value)>limit or (required and not value.strip()):
        raise ValueError(f'{name} must be {"non-empty " if required else ""}text, at most {limit} characters')
    return value.strip() if required else value


def _ids(value, name):
    if not isinstance(value,list):
        raise ValueError(f'{name} must be a list')
    return sorted(set(_text(v,name,True,300) for v in value))


def _now():
    return datetime.now(timezone.utc).isoformat()


class AssetService:
    def __init__(self, store):
        self.store = store

    def _spec(self, kind):
        if not isinstance(kind,str) or kind not in ASSETS:
            raise ValueError('unknown asset kind')
        return ASSETS[kind]

    def _read(self, db, kind, aid):
        table=self._spec(kind)[0]
        _text(aid,'id',True,300)
        row=db.execute(f'SELECT * FROM {table} WHERE id=?',(aid,)).fetchone()
        if row is None:
            raise ValueError('asset does not exist')
        result=dict(row)
        for field,link,owner,target,_,relation in LINKS.get(kind,()):
            query=f'SELECT {target} FROM {link} WHERE {owner}=?'
            args=(aid,)
            if relation:
                query+=' AND relation_type=?'
                args+=(relation,)
            result[field]=[r[0] for r in db.execute(query+f' ORDER BY {target}',args)]
        if kind=='scenarios':
            result['risk_items']=[dict(r) for r in db.execute('SELECT * FROM scenario_risks WHERE scenario_id=? ORDER BY position,id',(aid,))]
            result['risks']=[r['label'] for r in result['risk_items'] if r['status']=='active']
        if kind=='cases':
            result['risk']=result['risk_note']
            result['provenance']=None
            if result['source_run_id']:
                run=db.execute('SELECT id,mode,model,model_slot,notice FROM ai_runs WHERE id=?',(result['source_run_id'],)).fetchone()
                result['provenance']={'source_run_id':run['id'], **{k:run[k] for k in ('mode','model','model_slot','notice')}}
        return result

    def list(self, kind, include_archived=False):
        table=self._spec(kind)[0]
        if type(include_archived) is not bool:
            raise ValueError('include_archived must be boolean')
        with self.store.connect() as db:
            self.store.dialect.begin(db)
            query=f'SELECT id FROM {table}'+('' if include_archived else " WHERE status='active'")+' ORDER BY updated_at DESC,id'
            return [self._read(db,kind,r[0]) for r in db.execute(query)]

    def get(self, kind, aid):
        with self.store.connect() as db:
            self.store.dialect.begin(db)
            return self._read(db,kind,aid)

    def revisions(self, kind, aid):
        canonical=self._spec(kind)[1]
        with self.store.connect() as db:
            self.store.dialect.begin(db)
            self._read(db,kind,aid)
            results=[]
            for row in db.execute('SELECT * FROM asset_revisions WHERE asset_type=? AND asset_id=? ORDER BY version',(canonical,aid)):
                item=dict(row)
                item['body']=json.loads(item.pop('body_json'))
                results.append(item)
            return results

    def _reference(self, db, table, aid, previous=None):
        _text(aid,'reference',True,300)
        row=db.execute(f'SELECT status FROM {table} WHERE id=?',(aid,)).fetchone()
        if row is None or (row['status']!='active' and aid!=previous):
            raise ValueError('invalid or archived reference')

    def _payload(self, kind, data, old):
        _,_,fields,required=self._spec(kind)
        if not isinstance(data,dict):
            raise ValueError('asset payload must be an object')
        allowed=set(fields)|{'status','change_reason'}|{r[0] for r in LINKS.get(kind,())}
        if old is not None: allowed.add('expected_version')
        if kind=='scenarios': allowed.add('risks')
        if kind=='cases': allowed.add('risk')
        if set(data)-allowed:
            raise ValueError('unknown or read-only asset field')
        data=dict(data)
        if kind=='cases' and 'risk' in data:
            if 'risk_note' in data and data['risk_note']!=data['risk']:
                raise ValueError('risk and risk_note disagree')
            data['risk_note']=data.pop('risk')
        defaults={'source_type':'manual','priority':'P2','source':'manual','source_run_id':None,'status':'active'}
        values={}
        for field in (*fields,'status'):
            value=data.get(field,old[field] if old else defaults.get(field,''))
            if field=='source_run_id' and value is None:
                values[field]=None
            else:
                values[field]=_text(value,field,field in required,300 if field in ('title','document_id','scenario_id','source_run_id','clause_number') else 20000)
        for field,choices in [('status',('active','archived')),('source_type',('manual','imported','reference')),('priority',('P0','P1','P2','P3')),('source',('manual','seed','ai_adopted'))]:
            if field in values and values[field] not in choices:
                raise ValueError(f'invalid {field}')
        reason=_text(data.get('change_reason','updated' if old else 'created'),'change_reason')
        return values,data,reason

    def _save(self, db, kind, data, old=None):
        table,canonical,fields,_=self._spec(kind)
        values,data,reason=self._payload(kind,data,old)
        aid=old['id'] if old else uuid.uuid4().hex
        if kind=='clauses':
            self._reference(db,'documents',values['document_id'],old['document_id'] if old else None)
        if kind=='cases':
            self._reference(db,'scenarios',values['scenario_id'],old['scenario_id'] if old else None)
            if values['source']=='ai_adopted':
                run=db.execute("SELECT 1 FROM ai_runs WHERE id=? AND scenario_id=? AND task='generate' AND status='completed'",(values['source_run_id'],values['scenario_id'])).fetchone()
                if run is None: raise ValueError('source must be a completed generation for this scenario')
            elif values['source_run_id'] is not None:
                raise ValueError('only ai_adopted cases have source_run_id')
        stamp=_now()
        version=old['version']+1 if old else 1
        if old:
            assignments=','.join(f'{f}=?' for f in (*fields,'status'))
            db.execute(f'UPDATE {table} SET {assignments},updated_at=?,version=? WHERE id=? AND version=?',tuple(values[f] for f in (*fields,'status'))+(stamp,version,aid,old['version']))
        else:
            columns=(*fields,'status','id','created_at','updated_at','version')
            db.execute(f'INSERT INTO {table} ({",".join(columns)}) VALUES ({",".join("?" for _ in columns)})',tuple(values[f] for f in (*fields,'status'))+(aid,stamp,stamp,version))
        for field,link,owner,target,target_table,relation in LINKS.get(kind,()):
            if old and field not in data: continue
            ids=_ids(data.get(field,[]),field)
            previous=set(old[field]) if old else set()
            for tid in ids:
                if target_table=='knowledge_nodes' and kind=='knowledge' and tid==aid:
                    raise ValueError('knowledge cannot reference itself')
                self._reference(db,target_table,tid,tid if tid in previous else None)
            query=f'DELETE FROM {link} WHERE {owner}=?'
            args=(aid,)
            if relation:
                query+=' AND relation_type=?'
                args+=(relation,)
            db.execute(query,args)
            for tid in ids:
                if relation: db.execute(f'INSERT INTO {link} ({owner},{target},relation_type) VALUES (?,?,?)',(aid,tid,relation))
                else: db.execute(f'INSERT INTO {link} ({owner},{target}) VALUES (?,?)',(aid,tid))
        if kind=='scenarios' and ('risks' in data or old is None):
            labels=data.get('risks',[])
            if not isinstance(labels,list): raise ValueError('risks must be a list of text')
            labels=list(dict.fromkeys(_text(v,'risk',True) for v in labels))
            db.execute("UPDATE scenario_risks SET status='archived' WHERE scenario_id=?",(aid,))
            for pos,label in enumerate(labels):
                self.store.dialect.upsert_risk(db,uuid.uuid4().hex,aid,label,pos)
        result=self._read(db,kind,aid)
        db.execute('INSERT INTO asset_revisions(id,asset_type,asset_id,version,body_json,created_at,change_reason) VALUES (?,?,?,?,?,?,?)',(uuid.uuid4().hex,canonical,aid,version,json.dumps(result,ensure_ascii=False,allow_nan=False),stamp,reason))
        return result

    def _lock_knowledge_write(self, db, kind):
        if kind == 'knowledge' and self.store.dialect.name == 'mysql':
            # Match PracticeService's canonical order before taking an owner
            # lock or inserting FK links. Locking only the source first can
            # deadlock with a practice snapshot holding an earlier target ID.
            # Base assets must work without the study extension/ledger.
            db.execute('SELECT id FROM knowledge_nodes ORDER BY id FOR UPDATE').fetchall()

    def create(self, kind, data):
        self._spec(kind)
        try:
            with self.store.connect() as db:
                self.store.dialect.begin(db, write=True)
                self._lock_knowledge_write(db, kind)
                return self._save(db,kind,data)
        except sqlite3.IntegrityError:
            raise ValueError('invalid asset or reference; nothing was saved') from None

    def update(self, kind, aid, data):
        self._spec(kind)
        if not isinstance(data,dict) or type(data.get('expected_version')) is not int or data['expected_version']<=0:
            raise ValueError('expected_version must be a positive integer')
        try:
            with self.store.connect() as db:
                self.store.dialect.begin(db, write=True)
                self._lock_knowledge_write(db, kind)
                self.store.dialect.lock(db, self._spec(kind)[0], aid)
                old=self._read(db,kind,aid)
                if old['version']!=data['expected_version']:
                    raise ConflictError('asset version conflict; reload before saving')
                return self._save(db,kind,data,old)
        except sqlite3.IntegrityError:
            raise ValueError('invalid asset or reference; nothing was saved') from None

    def adopt(self, run_id, index):
        _text(run_id,'run_id',True,300)
        if type(index) is not int or index<0: raise ValueError('index must be a nonnegative integer')
        try:
            with self.store.connect() as db:
                self.store.dialect.begin(db, write=True)
                run=db.execute("SELECT * FROM ai_runs WHERE id=? AND task='generate' AND status='completed'",(run_id,)).fetchone()
                if run is None: raise ValueError('completed generation does not exist')
                snap=db.execute('SELECT * FROM run_snapshots WHERE run_id=?',(run_id,)).fetchone()
                candidates=json.loads(snap['generated_cases_json'])
                if not isinstance(candidates,list) or index>=len(candidates) or not isinstance(candidates[index],dict):
                    raise ValueError('invalid candidate index or body')
                candidate=candidates[index]
                data={k:candidate[k] for k in ('title','precondition','steps','expected','risk','priority') if k in candidate}
                data.update(scenario_id=run['scenario_id'],source='ai_adopted',source_run_id=run_id,change_reason='adopted AI candidate')
                # Preserve available current references from the captured context, never invent historical ones.
                captured=json.loads(snap['scenario_json']) if snap['scenario_json'] else {}
                if not isinstance(captured,dict):
                    raise ValueError('invalid candidate captured scenario')
                for field,target in [('knowledge_ids','knowledge_nodes'),('clause_ids','clauses')]:
                    ids=_ids(captured.get(field,[]),field)
                    data[field]=[tid for tid in ids if db.execute(f"SELECT 1 FROM {target} WHERE id=? AND status='active'",(tid,)).fetchone()]
                risk=candidate.get('risk','')
                _text(risk,'risk')
                data['risk_ids']=[r[0] for r in db.execute("SELECT id FROM scenario_risks WHERE scenario_id=? AND label=? AND status='active'",(run['scenario_id'],risk))]
                return self._save(db,'cases',data)
        except sqlite3.IntegrityError:
            raise ValueError('invalid candidate or reference; nothing was saved') from None
