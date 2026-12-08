"""Supplemental teaching, private records and explicit immutable daily events."""
import json
from datetime import datetime, timedelta, timezone

from back.app.db.study_schema import extension_present
from back.app.learning.unified_catalog import TEACHING_FIELDS, knowledge_view
from back.app.services.assets import ConflictError

SHANGHAI = timezone(timedelta(hours=8), 'Asia/Shanghai')


class StudyUnavailableError(RuntimeError):
    def __init__(self):
        super().__init__('Study unavailable: run explicit back.tools.upgrade_study first')


def _fields(data, fields):
    if not isinstance(data, dict) or set(data) != set(fields) | {'expected_version'}:
        raise ValueError('Study request fields do not match the contract')
    if type(data['expected_version']) is not int or not 0 <= data['expected_version'] < 9223372036854775807:
        raise ValueError('expected_version must be a nonnegative integer')


def _text(value, name, required=True):
    if not isinstance(value, str) or len(value) > 20000 or (required and not value.strip()):
        raise ValueError(name+' must be '+('nonempty ' if required else '')+'text of at most 20000 characters')
    return value


def _teaching(data):
    _fields(data, TEACHING_FIELDS)
    body = {}
    for field in TEACHING_FIELDS:
        value = data[field]
        if not isinstance(value, list) or len(value) > 100:
            raise ValueError(field+' must be a list of at most 100 entries')
        if field == 'sections':
            sections = []
            for section in value:
                if not isinstance(section, dict) or set(section) != {'title', 'body'}:
                    raise ValueError('sections must contain title/body objects')
                sections.append({k: _text(section[k], 'section.'+k) for k in ('title','body')})
            body[field] = sections
        else:
            body[field] = [_text(text, field) for text in value]
    return body


class StudyService:
    def __init__(self, store, clock=None):
        self.store = store
        self.clock = clock or (lambda: datetime.now(timezone.utc))

    def _now(self):
        now = self.clock()
        if not isinstance(now, datetime) or now.tzinfo is None or now.utcoffset() is None:
            raise ValueError('Study clock must return an aware datetime')
        return now.astimezone(SHANGHAI)

    def _begin(self, db, write=False):
        self.store.dialect.begin(db, write=write)
        if not extension_present(db, self.store.dialect.name):
            raise StudyUnavailableError()
        if write and self.store.dialect.name == 'mysql':
            # Same order as PracticeService; serialize missing-row CAS as well.
            db.execute('SELECT version FROM study_schema_migrations ORDER BY version DESC LIMIT 1 FOR UPDATE').fetchone()

    def _suffix(self):
        return ' FOR UPDATE' if self.store.dialect.name == 'mysql' else ''

    def _active(self, db, knowledge_id):
        if not isinstance(knowledge_id, str) or not knowledge_id.strip() or len(knowledge_id) > 300:
            raise KeyError('Unknown active knowledge')
        self.store.dialect.lock(db, 'knowledge_nodes', knowledge_id)
        row = db.execute('SELECT * FROM knowledge_nodes WHERE id=?'+self._suffix(), (knowledge_id,)).fetchone()
        if row is None or row['status'] != 'active':
            raise KeyError('Unknown active knowledge')
        return row

    def _record(self, db, knowledge_id, current=False):
        suffix = self._suffix() if current else ''
        row = db.execute('SELECT version,body_json FROM knowledge_learning_records WHERE knowledge_id=?'+suffix, (knowledge_id,)).fetchone()
        body = json.loads(row['body_json']) if row else dict(state='not_started', flags=[], note='')
        return dict(body, knowledge_id=knowledge_id, version=row['version'] if row else 0)

    def _save(self, db, table, knowledge_id, version, body):
        # table is supplied only by the two static service call sites.
        encoded = json.dumps(body, ensure_ascii=False, allow_nan=False)
        if version == 0:
            db.execute(f'INSERT INTO {table} (knowledge_id,version,body_json) VALUES (?,?,?)', (knowledge_id, 1, encoded))
        else:
            changed = db.execute(f'UPDATE {table} SET version=?,body_json=? WHERE knowledge_id=? AND version=?',
                                 (version+1, encoded, knowledge_id, version)).rowcount
            if changed != 1:
                raise ConflictError('学习数据版本冲突，请保留草稿后刷新')

    def bootstrap(self):
        today = self._now().date().isoformat()
        with self.store.connect() as db:
            self._begin(db)
            ids = [r[0] for r in db.execute("SELECT id FROM knowledge_nodes WHERE status='active' ORDER BY id")]
            knowledge = [knowledge_view(db, self.store, kid) for kid in ids]
            records = {kid: self._record(db, kid) for kid in ids}
            # Archive never erases an event that actually happened today.
            events = [json.loads(r['body_json']) for r in db.execute('SELECT body_json FROM knowledge_study_events WHERE study_date=? ORDER BY knowledge_id', (today,))]
            return dict(knowledge=knowledge, records=records, today=today, today_studied=events)

    def save_content(self, knowledge_id, data):
        body = _teaching(data)
        with self.store.connect() as db:
            self._begin(db, write=True)
            self._active(db, knowledge_id)
            row = db.execute('SELECT version FROM knowledge_teaching WHERE knowledge_id=?'+self._suffix(), (knowledge_id,)).fetchone()
            version = row['version'] if row else 0
            if version != data['expected_version']:
                raise ConflictError('教学补充版本冲突，请保留草稿后刷新')
            self._save(db, 'knowledge_teaching', knowledge_id, version, body)
            return knowledge_view(db, self.store, knowledge_id, current=True)

    def save_record(self, knowledge_id, data):
        _fields(data, ('state','flags','note'))
        if not isinstance(data['state'], str) or data['state'] not in ('not_started','in_progress','learned'):
            raise ValueError('invalid learning state')
        flags = data['flags']
        if not isinstance(flags, list) or len(flags) > 3 or any(not isinstance(f, str) or f not in ('important','unclear','review') for f in flags) or len(set(flags)) != len(flags):
            raise ValueError('flags must contain unique important/unclear/review values')
        body = dict(state=data['state'], flags=list(flags), note=_text(data['note'], 'note', required=False))
        with self.store.connect() as db:
            self._begin(db, write=True)
            self._active(db, knowledge_id)
            old = self._record(db, knowledge_id, current=True)
            if old['version'] != data['expected_version']:
                raise ConflictError('个人学习记录版本冲突，请保留草稿后刷新')
            self._save(db, 'knowledge_learning_records', knowledge_id, old['version'], body)
            return dict(body, knowledge_id=knowledge_id, version=old['version']+1)

    def mark_today(self, knowledge_id):
        with self.store.connect() as db:
            self._begin(db, write=True)
            asset = self._active(db, knowledge_id)
            # Sample after obtaining write locks; return the actual operation date.
            now = self._now()
            today = now.date().isoformat()
            existing = db.execute('SELECT body_json FROM knowledge_study_events WHERE knowledge_id=? AND study_date=?'+self._suffix(), (knowledge_id, today)).fetchone()
            if existing:
                return json.loads(existing['body_json'])
            teaching = db.execute('SELECT version FROM knowledge_teaching WHERE knowledge_id=?'+self._suffix(), (knowledge_id,)).fetchone()
            event = dict(knowledge_id=knowledge_id, study_date=today, asset_version=asset['version'], teaching_version=teaching['version'] if teaching else 0, at=now.isoformat())
            db.execute('INSERT INTO knowledge_study_events (knowledge_id,study_date,body_json) VALUES (?,?,?)', (knowledge_id,today,json.dumps(event,ensure_ascii=False)))
            old = self._record(db, knowledge_id, current=True)
            if old['state'] != 'learned':
                body = dict(state='learned', flags=old['flags'], note=old['note'])
                self._save(db, 'knowledge_learning_records', knowledge_id, old['version'], body)
            return event
