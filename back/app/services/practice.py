"""Versioned practice evidence. Submission/self-check never claims correctness.

No startup DDL or seed calls. Writes serialize the study aggregate, then lock
canonical knowledge in ID order before questions; AssetService locks knowledge
only. All mutable MySQL write reads are current reads, not stale snapshots.
"""
import json
from functools import lru_cache
import sqlite3
import uuid
from datetime import datetime, timedelta, timezone

from back.app.db.study_schema import extension_present, journal_present
from back.app.services.assets import ConflictError, _text

SHANGHAI = timezone(timedelta(hours=8), 'Asia/Shanghai')
QUESTION_FIELDS = {'expected_version','status','title','prompt','knowledge_ids','reference_answer','explanation','rubric','hints','mistakes'}
OPTIONAL_QUESTION_FIELDS = {'kind','options','answer_key','why','scenario_ids','task_ids'}
QUESTION_KINDS = ('open','judge','choice','pick')


class PracticeUnavailableError(RuntimeError):
    def __init__(self):
        super().__init__('Practice unavailable: run explicit back.tools.upgrade_study first')


def _fields(data, fields):
    if not isinstance(data, dict) or set(data) != fields:
        raise ValueError('Practice request fields do not match the contract')
    if type(data['expected_version']) is not int or not 0 <= data['expected_version'] < 9223372036854775807:
        raise ValueError('expected_version must be a nonnegative integer')


@lru_cache(maxsize=1)
def _task_titles():
    from back.app.learning.catalog import load_catalog
    return {task['id']: task['title'] for task in load_catalog()['tasks']}


def _ids(values, name):
    if not isinstance(values, list) or len(values)>300:
        raise ValueError(name+' must be a list of at most 300 unique IDs')
    result=[_text(v,name,True,300) for v in values]
    if len(set(result)) != len(result): raise ValueError(name+' must contain unique IDs')
    return result


def _strings(values, name):
    if not isinstance(values,list) or len(values)>100: raise ValueError(name+' must be a list of at most 100 strings')
    return [_text(v,name,True) for v in values]


def _json(body):
    return json.dumps(body,ensure_ascii=False,allow_nan=False)


class PracticeService:
    def __init__(self, store, clock=None):
        self.store=store
        self.clock=clock or (lambda: datetime.now(timezone.utc))

    def _now(self):
        now=self.clock()
        if not isinstance(now,datetime) or now.tzinfo is None or now.utcoffset() is None:
            raise ValueError('Practice clock must return an aware datetime')
        return now.astimezone(SHANGHAI)

    def _suffix(self, current=False):
        return ' FOR UPDATE' if current and self.store.dialect.name=='mysql' else ''

    def _begin(self, db, write=False):
        self.store.dialect.begin(db,write=write)
        if not extension_present(db,self.store.dialect.name): raise PracticeUnavailableError()
        if write and self.store.dialect.name=='mysql':
            db.execute('SELECT version FROM study_schema_migrations ORDER BY version DESC LIMIT 1 FOR UPDATE').fetchone()
            db.execute('SELECT id FROM knowledge_nodes ORDER BY id FOR UPDATE').fetchall()

    def _knowledge(self, db, current=False):
        result={}
        for row in db.execute('SELECT * FROM knowledge_nodes ORDER BY id'+self._suffix(current)):
            item=dict(row)
            teaching=db.execute('SELECT version,body_json FROM knowledge_teaching WHERE knowledge_id=?'+self._suffix(current),(row['id'],)).fetchone()
            item['asset_version']=row['version']; item['teaching_version']=teaching['version'] if teaching else 0
            item['teaching']=json.loads(teaching['body_json']) if teaching else {}
            item['asset_content']=item['content']; item['asset_examples']=item['examples']; item['asset_pitfalls']=item['pitfalls']
            result[row['id']]=item
        return result

    def _questions(self, db, current=False):
        result={}
        scenarios={row[0]:row[1] for row in db.execute('SELECT id, title FROM scenarios')}
        tasks=_task_titles()
        for row in db.execute('SELECT * FROM practice_questions ORDER BY id'+self._suffix(current)):
            item=json.loads(row['body_json'])
            item.update(id=row['id'],version=row['version'],status=row['status'])
            item['knowledge_ids']=[r[0] for r in db.execute('SELECT knowledge_id FROM practice_question_knowledge WHERE question_id=? ORDER BY knowledge_id'+self._suffix(current),(row['id'],))]
            item['scenario_titles']=[{'id':sid,'title':scenarios.get(sid,sid)} for sid in item.get('scenario_ids') or []]
            item['task_titles']=[{'id':tid,'title':tasks.get(tid,tid)} for tid in item.get('task_ids') or []]
            result[row['id']]=item
        return result

    def _available(self, question, knowledge):
        return question['status']=='published' and any(knowledge.get(k,{}).get('status')=='active' for k in question['knowledge_ids'])

    def _question(self, db, qid, current=False):
        _text(qid,'question_id',True,300)
        questions=self._questions(db,current)
        if qid not in questions: raise KeyError('Unknown practice question')
        return questions[qid]

    def bootstrap(self, knowledge_ids=None, scope_all=False) -> dict:
        today=self._now().date().isoformat()
        with self.store.connect() as db:
            self._begin(db)
            knowledge=self._knowledge(db); active={k:v for k,v in knowledge.items() if v['status']=='active'}
            questions=self._questions(db)
            if scope_all:
                selected=sorted(active); source='all'
            elif knowledge_ids is None:
                selected=[r[0] for r in db.execute('SELECT knowledge_id FROM knowledge_study_events WHERE study_date=? ORDER BY knowledge_id',(today,)) if r[0] in active]
                source='today'
            else:
                selected=_ids(knowledge_ids,'knowledge_ids'); source='review'
                if any(k not in active for k in selected): raise ValueError('invalid or archived knowledge')
            candidates=[]; matched=set()
            for q in questions.values():
                hits=sorted(set(q['knowledge_ids']) & set(selected))
                if self._available(q,active) and hits:
                    matched.update(hits)
                    candidates.append({**q,'matched_knowledge_ids':hits,'recommendation_source':source,
                                       'recommendation_reasons':[{'knowledge_id':k,'title':active[k]['title'],'source':source} for k in hits]})
            drafts={r['question_id']:{**json.loads(r['body_json']),'question_id':r['question_id'],'version':r['version']} for r in db.execute('SELECT * FROM practice_drafts ORDER BY question_id')}
            submissions=[{**json.loads(r['body_json']),'id':r['id'],'question_id':r['question_id']} for r in db.execute('SELECT * FROM practice_submissions ORDER BY id')]
            submissions.sort(key=lambda s:(s.get('at',''),s['id']))
            # Published questions grouped by active knowledge for the study page.
            knowledge_questions={k:[] for k in active}
            for qid in sorted(questions):
                q=questions[qid]
                if q['status']!='published': continue
                for k in q['knowledge_ids']:
                    if k in active: knowledge_questions[k].append(qid)
            submitted_ids={s['question_id'] for s in submissions if s['question_id'] in questions}
            questions=[{**q,'my_status':'submitted' if q['id'] in submitted_ids else ('draft' if q['id'] in drafts else 'untouched')}
                       for q in questions.values()]
            by_id={q['id']:q for q in questions}
            # The latest mutable draft is the current reopen/self-check state;
            # immutable earlier completions remain history, not current completion.
            completed={(qid,d['question_version']) for qid,d in drafts.items() if d.get('completed') is True}
            row=db.execute('SELECT version,body_json FROM practice_daily_plans WHERE date=?',(today,)).fetchone()
            ids=json.loads(row['body_json'])['question_ids'] if row else [q['id'] for q in candidates if (q['id'],q['version']) not in completed][:3]
            plan=dict(date=today,version=row['version'] if row else 0,question_ids=ids)
            plans=[dict(date=r['date'],version=r['version'],question_ids=json.loads(r['body_json'])['question_ids']) for r in db.execute('SELECT * FROM practice_daily_plans ORDER BY date')]
            plan_questions=[{**by_id[qid],'plan_status':self._plan_status(qid,drafts,submissions)} for qid in ids if qid in by_id]
            recommendations=self._recommended(active,by_id,plan_questions,candidates,drafts,submissions,completed)
            return dict(today=today,knowledge=list(active.values()),questions=questions,knowledge_questions=knowledge_questions,candidates=candidates,
                        unmatched_knowledge=[{**active[k],'practice_status':'待配题'} for k in selected if k not in matched],
                        plan=plan,plans=plans,drafts=drafts,submissions=submissions,
                        scope=dict(mode=source,knowledge_ids=[] if scope_all else selected),
                        plan_questions=plan_questions,recommendations=recommendations,
                        available_question_ids=[q['id'] for q in candidates if q['id'] not in ids],recommendation_source=source)

    @staticmethod
    def _plan_status(question_id, drafts, submissions):
        draft=drafts.get(question_id)
        if draft and draft.get('completed') is True: return 'completed'
        if draft and draft.get('submitted'): return 'submitted'
        if draft: return 'draft'
        if any(s['question_id']==question_id for s in submissions): return 'submitted'
        return 'untouched'

    def _recommended(self, active, questions, plan_questions, candidates, drafts, submissions, completed):
        result=[]; index={}
        def push(question, origin, matched):
            entry=index.get(question['id'])
            if entry is None:
                entry={**question,'sources':[origin],'matched_knowledge_ids':sorted(set(matched)),'recommendation_reasons':[]}
                index[question['id']]=entry; result.append(entry)
            else:
                if origin not in entry['sources']: entry['sources'].append(origin)
                entry['matched_knowledge_ids']=sorted(set(entry['matched_knowledge_ids'])|set(matched))
            return entry
        for item in plan_questions:
            push(item,'plan',[k for k in item['knowledge_ids'] if k in active])
        for item in candidates:
            push(item,item['recommendation_source'],item['matched_knowledge_ids'])
        for qid in sorted(drafts):
            draft=drafts[qid]
            if qid in index or qid not in questions: continue
            question=questions[qid]
            if not self._available(question,active): continue
            if draft.get('submitted') and not draft.get('completed'):
                push(question,'pending',[k for k in question['knowledge_ids'] if k in active])
        if not result:
            counts={}
            for s in submissions: counts[s['question_id']]=counts.get(s['question_id'],0)+1
            pool=[q for qid,q in sorted(questions.items()) if self._available(q,active) and (qid,q['version']) not in completed]
            pool.sort(key=lambda q:(counts.get(q['id'],0),q['id']))
            for question in pool[:3]:
                push(question,'fallback',[k for k in question['knowledge_ids'] if k in active])
        for item in result:
            if not item['recommendation_reasons']:
                item['recommendation_reasons']=[{'knowledge_id':k,'title':active[k]['title'],'source':item['sources'][0]}
                                                for k in item['matched_knowledge_ids'] if k in active]
        return result

    def _refill_plan(self, db, completed_id):
        today=self._now().date().isoformat()
        row=db.execute('SELECT version,body_json FROM practice_daily_plans WHERE date=?'+self._suffix(True),(today,)).fetchone()
        if not row: return None
        ids=json.loads(row['body_json'])['question_ids']
        if completed_id not in ids: return None
        knowledge=self._knowledge(db,True); questions=self._questions(db,True)
        done={r['question_id'] for r in db.execute('SELECT question_id,body_json FROM practice_drafts') if json.loads(r['body_json']).get('completed') is True}
        target=questions.get(completed_id,{})
        related=set(target.get('knowledge_ids',[]))
        pool=[q for qid,q in sorted(questions.items()) if qid not in ids and qid not in done and self._available(q,knowledge)]
        pool.sort(key=lambda q:(0 if related & set(q['knowledge_ids']) else 1,q['id']))
        if not pool: return None
        new_ids=[pool[0]['id'] if i==completed_id else i for i in ids]
        result=dict(date=today,version=row['version']+1,question_ids=new_ids)
        self._save(db,'practice_daily_plans','date',today,row['version'],result)
        return result

    def mistakes(self) -> dict:
        """Latest submission per question that still has unchecked rubric rows.

        Drafts never submitted are appended as ``draft_only``. Rubric totals and
        completion come from the immutable submission snapshot, never from the
        current question version, so a rewrite cannot retroactively re-score.
        """
        today=self._now().date().isoformat()
        with self.store.connect() as db:
            self._begin(db)
            knowledge=self._knowledge(db); questions=self._questions(db)
            drafts={r['question_id']:json.loads(r['body_json']) for r in db.execute('SELECT * FROM practice_drafts ORDER BY question_id')}
            submissions=[{**json.loads(r['body_json']),'id':r['id'],'question_id':r['question_id']} for r in db.execute('SELECT * FROM practice_submissions ORDER BY id')]
            submissions.sort(key=lambda s:(s.get('at',''),s['id']))
            latest={s['question_id']:s for s in submissions}
            submitted=[]
            for qid,submission in latest.items():
                question=questions.get(qid)
                if question is None or not self._available(question,knowledge): continue
                if submission.get('completed') is True: continue
                snapshot=submission.get('question') if isinstance(submission.get('question'),dict) else {}
                rubric=snapshot.get('rubric')
                submitted.append(dict(question_id=qid,title=question['title'],knowledge_ids=list(question['knowledge_ids']),
                                      checked_count=len(submission.get('self_checks') or []),
                                      rubric_count=len(rubric) if isinstance(rubric,list) else len(question['rubric']),
                                      complete=submission.get('completed') is True,
                                      submitted_at=submission.get('at'),state='submitted'))
            submitted.sort(key=lambda i:(i['submitted_at'],i['question_id']),reverse=True)
            drafts_only=[]
            for qid,draft in drafts.items():
                if qid in latest: continue
                question=questions.get(qid)
                if question is None or not self._available(question,knowledge): continue
                drafts_only.append(dict(question_id=qid,title=question['title'],knowledge_ids=list(question['knowledge_ids']),
                                        checked_count=len(draft.get('self_checks') or []),rubric_count=len(question['rubric']),
                                        complete=False,submitted_at=None,state='draft_only'))
            drafts_only.sort(key=lambda i:i['question_id'])
            return dict(today=today,items=submitted+drafts_only)

    def _question_fields(self, data):
        unknown = set(data) - QUESTION_FIELDS - OPTIONAL_QUESTION_FIELDS
        missing = QUESTION_FIELDS - set(data)
        if unknown or missing:
            raise ValueError('practice question fields do not match: missing %s, unknown %s'
                             % (', '.join(sorted(missing)) or '-', ', '.join(sorted(unknown)) or '-'))

    def _objective(self, data, status):
        kind = data.get('kind', 'open')
        if kind not in QUESTION_KINDS:
            raise ValueError('question kind must be open, judge, choice or pick')
        options = data.get('options') or []
        if not isinstance(options, list) or any(not isinstance(o, str) or not o.strip() for o in options):
            raise ValueError('options must be a list of non-empty strings')
        if kind == 'open':
            if options:
                raise ValueError('an open question does not take options')
        elif not 2 <= len(options) <= 6:
            raise ValueError('an objective question needs 2 to 6 options')
        key = data.get('answer_key') or []
        if not isinstance(key, list) or any(type(i) is not int for i in key) or len(set(key)) != len(key):
            raise ValueError('answer_key must be a list of unique option indexes')
        if any(not 0 <= i < len(options) for i in key):
            raise ValueError('answer_key indexes must point at options')
        if kind != 'open' and not key:
            raise ValueError('an objective question needs an answer key')
        if kind == 'open' and key:
            raise ValueError('an open question does not take an answer key')
        if kind in ('judge', 'choice') and len(key) != 1:
            raise ValueError('judge and choice questions have exactly one answer')
        why = _text(data.get('why', ''), 'why', False, 2000)
        return kind, options, key, why

    def _question_payload(self, data, knowledge):
        self._question_fields(data)
        status=data['status']
        if not isinstance(status,str) or status not in ('draft','published','archived'): raise ValueError('invalid question status')
        body={name:_text(data[name],name,status=='published',300 if name=='title' else 20000) for name in ('title','prompt','reference_answer','explanation')}
        for name in ('rubric','hints','mistakes'): body[name]=_strings(data[name],name)
        body['kind'],body['options'],body['answer_key'],body['why']=self._objective(data,status)
        body['scenario_ids']=_ids(data.get('scenario_ids') or [],'scenario_ids')
        body['task_ids']=_ids(data.get('task_ids') or [],'task_ids')
        ids=_ids(data['knowledge_ids'],'knowledge_ids')
        # Archiving retains existing links even if a knowledge asset was archived.
        if any(k not in knowledge or (status!='archived' and knowledge[k]['status']!='active') for k in ids):
            raise ValueError('invalid or archived knowledge')
        if status=='published' and not ids: raise ValueError('published question requires active knowledge')
        if status=='published' and body['kind']=='open' and not body['rubric']: raise ValueError('published open question requires a rubric')
        return body,ids

    def _validate_tags(self, db, body):
        """Scenario and task tags must point at seeded rows, so a typo cannot silently orphan a question."""
        if body['scenario_ids']:
            known={row[0] for row in db.execute('SELECT id FROM scenarios')}
            missing=[sid for sid in body['scenario_ids'] if sid not in known]
            if missing: raise ValueError('unknown scenario: '+', '.join(missing))
        if body['task_ids']:
            known=_task_titles()
            missing=[tid for tid in body['task_ids'] if tid not in known]
            if missing: raise ValueError('unknown learning task: '+', '.join(missing))

    def _write_question(self, db, qid, data, old=None):
        body,ids=self._question_payload(data,self._knowledge(db,True))
        self._validate_tags(db, body)
        version=old['version'] if old else 0
        if version!=data['expected_version']: raise ConflictError('practice question version conflict')
        if old:
            changed=db.execute('UPDATE practice_questions SET version=?,status=?,body_json=? WHERE id=? AND version=?',(version+1,data['status'],_json(body),qid,version)).rowcount
            if changed!=1: raise ConflictError('practice question version conflict')
            db.execute('DELETE FROM practice_question_knowledge WHERE question_id=?',(qid,))
        else:
            db.execute('INSERT INTO practice_questions VALUES (?,?,?,?)',(qid,1,data['status'],_json(body)))
        for kid in sorted(ids): db.execute('INSERT INTO practice_question_knowledge VALUES (?,?)',(qid,kid))
        return dict(body,id=qid,version=version+1,status=data['status'],knowledge_ids=sorted(ids))

    def grade(self, question_id, data) -> dict:
        """Objective questions are scored by the stored answer key, not by self-assessment."""
        _fields(data, {'expected_version', 'selection'})
        with self.store.connect() as db:
            self._begin(db, True)
            knowledge = self._knowledge(db, True); question = self._question(db, question_id, True)
            if not self._available(question, knowledge): raise ValueError('question unavailable or archived')
            if question.get('kind', 'open') == 'open': raise ValueError('this question has no objective answer')
            selection = data['selection']
            if (not isinstance(selection, list) or not selection
                    or any(type(i) is not int or not 0 <= i < len(question['options']) for i in selection)
                    or len(set(selection)) != len(selection)):
                raise ValueError('selection must be unique option indexes within range')
            now = self._now()
            row = db.execute('SELECT version FROM practice_drafts WHERE question_id=?' + self._suffix(True), (question_id,)).fetchone()
            version = row[0] if row else 0
            if version != data['expected_version']: raise ConflictError('practice draft version conflict')
            correct = set(selection) == set(question['answer_key'])
            answer = '；'.join(question['options'][i] for i in sorted(selection))
            draft = dict(question_id=question_id, version=version + 1, question_version=question['version'],
                         answer=answer, selection=list(selection), self_checks=[], completed=correct,
                         submitted=True, correct=correct, at=now.isoformat())
            self._save(db, 'practice_drafts', 'question_id', question_id, version, draft)
            snapshot = [{name: knowledge[k][name] for name in ('id', 'asset_version', 'teaching_version', 'title', 'summary', 'content', 'examples', 'pitfalls', 'teaching', 'status')} for k in question['knowledge_ids']]
            submission = dict(id=uuid.uuid4().hex, question_id=question_id, at=now.isoformat(), answer=answer,
                              selection=list(selection), correct=correct, completed=correct, self_checks=[],
                              question=question, knowledge=snapshot)
            db.execute('INSERT INTO practice_submissions VALUES (?,?,?)', (submission['id'], question_id, _json(submission)))
            if correct: self._refill_plan(db, question_id)
            return dict(today=now.date().isoformat(), correct=correct, answer_key=list(question['answer_key']),
                        why=question.get('why', ''), explanation=question['explanation'],
                        draft=draft, submission=submission)

    def save_question(self, question_id, data) -> dict:
        self._question_fields(data)
        with self.store.connect() as db:
            self._begin(db,True)
            existing=self._questions(db,True)
            old=existing[question_id] if question_id is not None and question_id in existing else None
            return self._write_question(db,question_id or uuid.uuid4().hex,data,old)

    def _save(self, db, table, key, value, version, body):
        # Identifiers are internal fixed call-site constants only.
        try:
            if version==0: db.execute(f'INSERT INTO {table} ({key},version,body_json) VALUES (?,?,?)',(value,1,_json(body)))
            else:
                changed=db.execute(f'UPDATE {table} SET version=?,body_json=? WHERE {key}=? AND version=?',(version+1,_json(body),value,version)).rowcount
                if changed!=1: raise ConflictError('practice version conflict')
        except sqlite3.IntegrityError:
            raise ConflictError('practice version conflict') from None

    def journal(self, question_id) -> dict:
        """Personal practice notes; never read by scoring, hints or recommendations."""
        with self.store.connect() as db:
            self._begin(db)
            if not journal_present(db, self.store.dialect.name): raise PracticeUnavailableError()
            question = self._question(db, question_id)
            row = db.execute('SELECT version,body_json FROM practice_journals WHERE question_id=?', (question_id,)).fetchone()
            body = json.loads(row['body_json']) if row else {}
            return dict(question_id=question_id, question_title=question['title'],
                        version=row['version'] if row else 0,
                        note=body.get('note', ''), updated_at=body.get('updated_at'))

    def save_journal(self, question_id, data) -> dict:
        _fields(data, {'expected_version', 'note'})
        if type(data['expected_version']) is not int or not 0 <= data['expected_version'] < 9223372036854775807:
            raise ValueError('expected_version must be a non-negative integer')
        note = data['note']
        if not isinstance(note, str): raise ValueError('note must be text')
        note = note.replace('\r\n', '\n').strip()
        if len(note) > 4000: raise ValueError('note must be at most 4000 characters')
        with self.store.connect() as db:
            self._begin(db, True)
            if not journal_present(db, self.store.dialect.name): raise PracticeUnavailableError()
            question = self._question(db, question_id, True)
            row = db.execute('SELECT version FROM practice_journals WHERE question_id=?'+self._suffix(True), (question_id,)).fetchone()
            version = row[0] if row else 0
            if version != data['expected_version']: raise ConflictError('practice journal version conflict')
            body = dict(note=note, updated_at=self._now().isoformat())
            self._save(db, 'practice_journals', 'question_id', question_id, version, body)
            return dict(question_id=question_id, question_title=question['title'], version=version + 1, note=note, updated_at=body['updated_at'])

    def save_plan(self, data) -> dict:
        _fields(data,{'expected_version','question_ids'}); ids=_ids(data['question_ids'],'question_ids')
        with self.store.connect() as db:
            self._begin(db,True)
            questions=self._questions(db,True); knowledge=self._knowledge(db,True)
            today=self._now().date().isoformat()
            if any(k not in questions or not self._available(questions[k],knowledge) for k in ids): raise ValueError('invalid or unavailable question')
            row=db.execute('SELECT version FROM practice_daily_plans WHERE date=?'+self._suffix(True),(today,)).fetchone()
            version=row[0] if row else 0
            if version!=data['expected_version']: raise ConflictError('practice plan version conflict')
            result=dict(date=today,version=version+1,question_ids=ids)
            self._save(db,'practice_daily_plans','date',today,version,result)
            return result

    def _answer(self, data, question, submit):
        _fields(data,{'expected_version','answer','self_checks'} | ({'question_version'} if submit else set()))
        answer=_text(data['answer'],'answer',submit)
        checks=data['self_checks']
        if not isinstance(checks,list) or any(type(i) is not int or not 0<=i<len(question['rubric']) for i in checks) or len(set(checks))!=len(checks):
            raise ValueError('self_checks must contain unique current rubric integer indexes')
        if submit and (type(data['question_version']) is not int or data['question_version']!=question['version']):
            raise ConflictError('practice question version conflict')
        return answer,checks

    def _save_answer(self, question_id, data, submit):
        with self.store.connect() as db:
            self._begin(db,True)
            knowledge=self._knowledge(db,True); question=self._question(db,question_id,True)
            now=self._now()
            if not self._available(question,knowledge): raise ValueError('question unavailable or archived')
            answer,checks=self._answer(data,question,submit)
            row=db.execute('SELECT version FROM practice_drafts WHERE question_id=?'+self._suffix(True),(question_id,)).fetchone()
            version=row[0] if row else 0
            if version!=data['expected_version']: raise ConflictError('practice draft version conflict')
            completed=submit and set(checks)==set(range(len(question['rubric'])))
            draft=dict(question_id=question_id,version=version+1,question_version=question['version'],answer=answer,self_checks=checks,completed=completed,submitted=submit,at=now.isoformat())
            self._save(db,'practice_drafts','question_id',question_id,version,draft)
            if not submit: return draft
            snapshot=[{name:knowledge[k][name] for name in ('id','asset_version','teaching_version','title','summary','content','examples','pitfalls','teaching','status')} for k in question['knowledge_ids']]
            submission=dict(id=uuid.uuid4().hex,question_id=question_id,at=now.isoformat(),answer=answer,self_checks=checks,completed=completed,question=question,knowledge=snapshot)
            db.execute('INSERT INTO practice_submissions VALUES (?,?,?)',(submission['id'],question_id,_json(submission)))
            if completed: self._refill_plan(db,question_id)
            return dict(today=now.date().isoformat(),draft=draft,submission=submission,reference_answer=question['reference_answer'],explanation=question['explanation'],rubric=question['rubric'])

    def save_draft(self, question_id, data) -> dict:
        return self._save_answer(question_id,data,False)

    def submit(self, question_id, data) -> dict:
        return self._save_answer(question_id,data,True)
