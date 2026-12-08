"""Manual execution log for a test case.

This is the only place the project stores "I ran this case by hand, and here is
what actually happened". It never scores anything: a case that passed by hand
still keeps its AI review, and the two are shown side by side.
"""
import json
import sqlite3
import uuid
from datetime import date, datetime, timezone

from back.app.db import study_schema

RESULTS = ('passed', 'failed', 'blocked')
LABELS = {'passed': '通过', 'failed': '失败', 'blocked': '阻塞'}
FIELDS = {'result', 'executed_on', 'environment', 'actual', 'evidence'}
LIMITS = {'environment': 120, 'actual': 4000, 'evidence': 4000}
UNKNOWN = '学习数据扩展不存在；请先执行 back.tools.upgrade_study'


class CaseExecutionUnavailableError(RuntimeError):
    """The manual-execution log cannot be read or written in this database."""


def _text(value, name, limit, required=False):
    if not isinstance(value, str):
        raise ValueError(f'{name} must be a string')
    value = value.replace('\r\n', '\n').strip()
    if required and not value:
        raise ValueError(f'{name} is required')
    if len(value) > limit:
        raise ValueError(f'{name} is too long')
    return value


def _day(value):
    if not isinstance(value, str):
        raise ValueError('executed_on must be a date string like 2026-12-07')
    try:
        day = date.fromisoformat(value.strip())
    except ValueError:
        raise ValueError('executed_on must be a date string like 2026-12-07') from None
    if day > date.today():
        raise ValueError('executed_on cannot be in the future')
    return day.isoformat()


def _now():
    # Microsecond precision: two runs recorded in the same second must still keep
    # the order they were entered in.
    return datetime.now(timezone.utc).isoformat()


class CaseExecutionService:
    """Reads and appends hand-run results for one test case."""

    def __init__(self, store, clock=None):
        self.store = store
        self.clock = clock or _now

    # -- plumbing ---------------------------------------------------------
    def _ensure(self, db):
        if not study_schema.executions_present(db, self.store.dialect.name):
            raise CaseExecutionUnavailableError(UNKNOWN)

    def _case(self, db, case_id):
        if not isinstance(case_id, str) or not case_id.strip() or len(case_id) > 300:
            raise KeyError('case not found')
        row = db.execute('SELECT id, title, scenario_id FROM test_cases WHERE id=?', (case_id,)).fetchone()
        if not row:
            raise KeyError('case not found')
        return {'id': row[0], 'title': row[1], 'scenario_id': row[2]}

    def _entry(self, row):
        body = json.loads(row[2])
        return {'id': row[0], 'case_id': row[1], 'result': row[3], 'result_label': LABELS.get(row[3], row[3]),
                'executed_on': row[4], 'created_at': row[5], 'environment': body.get('environment', ''),
                'actual': body.get('actual', ''), 'evidence': body.get('evidence', '')}

    # -- read -------------------------------------------------------------
    def list(self, case_id):
        with self.store.connect() as db:
            self._ensure(db)
            case = self._case(db, case_id)
            rows = db.execute('SELECT id, case_id, body_json, result, executed_on, created_at'
                              ' FROM case_executions WHERE case_id=? ORDER BY executed_on DESC, created_at DESC',
                              (case_id,)).fetchall()
        entries = [self._entry(row) for row in rows]
        counts = {name: 0 for name in RESULTS}
        for entry in entries:
            counts[entry['result']] = counts.get(entry['result'], 0) + 1
        last = entries[0] if entries else None
        return {'case_id': case['id'], 'case_title': case['title'], 'entries': entries,
                'summary': {'total': len(entries), **counts,
                            'last_result': last['result'] if last else '',
                            'last_executed_on': last['executed_on'] if last else ''}}

    # -- write ------------------------------------------------------------
    def create(self, case_id, data):
        if not isinstance(data, dict) or set(data) != FIELDS:
            raise ValueError('execution needs exactly result, executed_on, environment, actual and evidence')
        result = data['result']
        if result not in RESULTS:
            raise ValueError('result must be passed, failed or blocked')
        executed_on = _day(data['executed_on'])
        body = {'result': result,
                'environment': _text(data['environment'], 'environment', LIMITS['environment']),
                'actual': _text(data['actual'], 'actual', LIMITS['actual'], required=True),
                'evidence': _text(data['evidence'], 'evidence', LIMITS['evidence'])}
        stamp = self.clock()
        record = {'id': uuid.uuid4().hex, 'case_id': case_id, 'created_at': stamp}
        try:
            with self.store.connect() as db:
                self.store.dialect.begin(db, write=True)
                self._ensure(db)
                case = self._case(db, case_id)
                if self.store.dialect.name == 'mysql':
                    self.store.dialect.lock('test_cases', case_id)
                db.execute('INSERT INTO case_executions (id, case_id, result, executed_on, created_at, body_json)'
                           ' VALUES (?,?,?,?,?,?)',
                           (record['id'], case_id, result, executed_on, stamp,
                            json.dumps(body, ensure_ascii=False)))
        except sqlite3.IntegrityError:
            raise ValueError('execution was refused by the database') from None
        return {**record, 'result': result, 'result_label': LABELS[result], 'executed_on': executed_on,
                'environment': body['environment'], 'actual': body['actual'], 'evidence': body['evidence'],
                'case_title': case['title']}
