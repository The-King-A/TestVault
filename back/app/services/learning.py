"""Draft/self-check persistence; submissions are evidence, never AI correctness grades.

Reopening a prerequisite preserves later completion/history verbatim. Eligibility
and completion use recursive *current* prerequisites, so stale later completions
cannot unlock further tasks until the prerequisite is completed again.
"""
import copy
import json
import re
import sqlite3
from datetime import date, datetime, timedelta, timezone

from back.app.db.learning_schema import extension_present
from back.app.learning.catalog import load_catalog
from back.app.learning.unified_catalog import adapt_catalog
from back.app.services.assets import ConflictError

SHANGHAI = timezone(timedelta(hours=8), 'Asia/Shanghai')
TASK_FIELDS = {'expected_version', 'draft', 'checked_steps', 'status', 'deferred_until', 'submit'}


class LearningUnavailableError(RuntimeError):
    def __init__(self):
        super().__init__('Learning unavailable: run explicit back.tools.upgrade_learning first')


def _fields(data, fields):
    if not isinstance(data, dict) or set(data) != fields:
        raise ValueError('Learning request fields do not match the contract')
    version = data['expected_version']
    if type(version) is not int or not 0 <= version < 9223372036854775807:
        raise ValueError('expected_version must be a nonnegative integer')


def _ids(value, allowed, name, limit):
    if not isinstance(value, list) or len(value) > limit or any(not isinstance(v, str) or v not in allowed for v in value):
        raise ValueError(name+' must contain known IDs only')
    if len(set(value)) != len(value): raise ValueError(name+' must contain unique IDs')
    return list(value)


class LearningService:
    def __init__(self, store, catalog=None, clock=None):
        self.store = store
        self._source_catalog = copy.deepcopy(catalog) if catalog is not None else load_catalog()
        with self.store.connect() as db:
            self.store.dialect.begin(db)
            self.catalog = adapt_catalog(db, self.store, self._source_catalog)
        self.tasks = {t['id']: t for t in self.catalog['tasks']}
        self.clock = clock or (lambda: datetime.now(timezone.utc))

    def _now(self):
        now = self.clock()
        if not isinstance(now, datetime) or now.tzinfo is None or now.utcoffset() is None:
            raise ValueError('Learning clock must return an aware datetime')
        return now.astimezone(SHANGHAI)

    def _begin(self, db, write=False):
        self.store.dialect.begin(db, write=write)
        if not extension_present(db, self.store.dialect.name):
            raise LearningUnavailableError()
        if write and self.store.dialect.name == 'mysql':
            # Serialize the small single-user learning aggregate: prerequisite
            # reopening, completion and plan CAS all see a current locked state.
            db.execute('SELECT version FROM learning_schema_migrations WHERE version=1 FOR UPDATE').fetchone()

    def _progress(self, db, current=False):
        suffix = ' FOR UPDATE' if current and self.store.dialect.name == 'mysql' else ''
        rows = db.execute('SELECT task_id,version,body_json FROM learning_progress'+suffix).fetchall()
        result = {tid: dict(task_id=tid, version=0, draft={}, checked_steps=[], status='not_started', deferred_until=None, history=[]) for tid in self.tasks}
        for row in rows:
            if row['task_id'] in result:
                body = json.loads(row['body_json'])
                body.update(task_id=row['task_id'], version=row['version'])
                result[row['task_id']] = body
        return result

    def _completed(self, tid, progress):
        return progress[tid]['status'] == 'completed' and all(self._completed(p, progress) for p in self.tasks[tid]['prerequisites'])

    def bootstrap(self) -> dict:
        today = self._now().date().isoformat()
        with self.store.connect() as db:
            self._begin(db)
            catalog = adapt_catalog(db, self.store, self._source_catalog)
            self.catalog = copy.deepcopy(catalog)
            self.tasks = {t['id']: t for t in self.catalog['tasks']}
            progress = self._progress(db)
            row = db.execute('SELECT version,body_json FROM learning_plans WHERE date=?', (today,)).fetchone()
            if row:
                plan = dict(date=today, version=row['version'], task_ids=json.loads(row['body_json'])['task_ids'])
            else:
                ids = [tid for tid, task in self.tasks.items() if progress[tid]['status'] != 'completed'
                       and all(self._completed(p, progress) for p in task['prerequisites'])
                       and (progress[tid]['deferred_until'] is None or progress[tid]['deferred_until'] <= today)]
                plan = dict(date=today, version=0, task_ids=ids[:3])
        return dict(catalog=catalog, progress=progress, plan=plan, today=today)

    def save_task(self, task_id, data) -> dict:
        if not isinstance(task_id, str) or task_id not in self.tasks: raise KeyError('Unknown learning task')
        _fields(data, TASK_FIELDS)
        task = self.tasks[task_id]
        now = self._now()
        draft = data['draft']
        exercises = {e['id'] for e in task['exercises']}
        if not isinstance(draft, dict) or not set(draft) <= exercises or any(not isinstance(v, str) or len(v) > 20000 for v in draft.values()):
            raise ValueError('draft must map known exercise IDs to text of at most 20000 characters')
        steps = {s['id'] for s in task['steps']}
        checked = _ids(data['checked_steps'], steps, 'checked_steps', len(steps))
        status = data['status']
        if not isinstance(status, str) or status not in ('not_started', 'in_progress', 'completed'):
            raise ValueError('status must be not_started, in_progress or completed')
        if type(data['submit']) is not bool: raise ValueError('submit must be boolean')
        deferred = data['deferred_until']
        if deferred is not None:
            if not isinstance(deferred, str) or not re.fullmatch(r'\d{4}-\d{2}-\d{2}', deferred): raise ValueError('deferred_until must be YYYY-MM-DD or null')
            try: parsed = date.fromisoformat(deferred)
            except ValueError: raise ValueError('deferred_until must be a valid calendar date') from None
            if parsed < now.date(): raise ValueError('deferred_until must not be before today')
        if status == 'completed' and (not data['submit'] or set(checked) != steps or any(not draft.get(e['id'], '').strip() for e in task['exercises'] if e['required'])):
            raise ValueError('Completion requires current required exercises, all steps and submit=true')
        with self.store.connect() as db:
            self._begin(db, write=True)
            progress = self._progress(db, current=True)
            previous = progress[task_id]
            if previous['version'] != data['expected_version']: raise ConflictError('学习进度版本冲突，请保留草稿后刷新')
            if status == 'completed' and not all(self._completed(p, progress) for p in task['prerequisites']):
                raise ValueError('Complete current prerequisites first')
            result = dict(task_id=task_id, version=previous['version']+1, draft=copy.deepcopy(draft), checked_steps=checked,
                          status=status, deferred_until=deferred, history=copy.deepcopy(previous['history']))
            if data['submit']:
                # `status` records the state at submit time so progress statistics can
                # tell a mid-way submit from the completing one; older entries have none.
                result['history'].append(dict(at=now.isoformat(), draft=copy.deepcopy(draft), checked_steps=list(checked),
                                              content_version=self.catalog['version'], status=status))
            self._save(db, 'learning_progress', 'task_id', task_id, previous['version'], result)
            return result

    def _save(self, db, table, key, value, version, body):
        encoded = json.dumps(body, ensure_ascii=False, allow_nan=False)
        try:
            if version == 0:
                db.execute(f'INSERT INTO {table} ({key},version,body_json) VALUES (?,?,?)', (value, 1, encoded))
            else:
                changed = db.execute(f'UPDATE {table} SET version=?,body_json=? WHERE {key}=? AND version=?', (version+1, encoded, value, version)).rowcount
                if changed != 1: raise ConflictError('学习数据版本冲突，请保留草稿后刷新')
        except sqlite3.IntegrityError:
            raise ConflictError('学习数据版本冲突，请保留草稿后刷新') from None

    def save_plan(self, data) -> dict:
        _fields(data, {'expected_version', 'task_ids'})
        ids = _ids(data['task_ids'], self.tasks, 'task_ids', 6)
        today = self._now().date().isoformat()
        with self.store.connect() as db:
            self._begin(db, write=True)
            suffix = ' FOR UPDATE' if self.store.dialect.name == 'mysql' else ''
            row = db.execute('SELECT version FROM learning_plans WHERE date=?'+suffix, (today,)).fetchone()
            version = row[0] if row else 0
            if version != data['expected_version']: raise ConflictError('今日清单版本冲突，请刷新后重试')
            result = dict(date=today, version=version+1, task_ids=ids)
            self._save(db, 'learning_plans', 'date', today, version, result)
            return result
