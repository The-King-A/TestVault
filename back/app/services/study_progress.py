"""Read-only learning facts and evidence export from one supplied Store snapshot.

The statistics cover the three learning surfaces the product actually offers:
knowledge study (打卡), answer practice (提交快照、练习记录) and project teaching
(项目练习提交). Counts from different surfaces are never summed into one
"learning count": a 打卡 and a 提交 are not the same act. Rhythm metrics
(active days, streak) are the only cross-surface aggregate and are days, not acts.
"""
import json
import re
from collections import Counter
from datetime import date, datetime, timedelta, timezone

from back.app.db.study_schema import extension_present
from back.app.db.learning_schema import extension_present as learning_extension_present
from back.app.services.study import SHANGHAI, StudyUnavailableError


# Identifiers and ordering are internal constants, never request input.
_TABLES = (
    ('knowledge', 'knowledge_nodes', 'id'),
    ('teaching', 'knowledge_teaching', 'knowledge_id'),
    ('learning_records', 'knowledge_learning_records', 'knowledge_id'),
    ('study_events', 'knowledge_study_events', 'study_date,knowledge_id'),
    ('questions', 'practice_questions', 'id'),
    ('question_links', 'practice_question_knowledge', 'question_id,knowledge_id'),
    ('drafts', 'practice_drafts', 'question_id'),
    ('submissions', 'practice_submissions', 'id'),
    ('daily_plans', 'practice_daily_plans', 'date'),
    ('journals', 'practice_journals', 'question_id'),
    ('catalog_links', 'study_catalog_links', 'catalog_id'),
)
# The learning extension is optional: study statistics stay readable without it.
_LEARNING_TABLES = (
    ('project_progress', 'learning_progress', 'task_id'),
    ('project_plans', 'learning_plans', 'date'),
)
_TIMELINE_LIMIT = 30
_TIMESTAMP = re.compile(r'[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(?:\.[0-9]{1,6})?(?:Z|[+-](?:[01][0-9]|2[0-3]):[0-5][0-9])')


def _date(value):
    try:
        if not isinstance(value, str):
            raise ValueError()
        parsed = date.fromisoformat(value)
        if parsed.isoformat() != value:
            raise ValueError()
        return parsed
    except (ValueError, TypeError):
        raise ValueError('Invalid study date: expected YYYY-MM-DD') from None


def _timestamp(value):
    try:
        if not isinstance(value, str) or not _TIMESTAMP.fullmatch(value):
            raise ValueError()
        parsed = datetime.fromisoformat(value.replace('Z', '+00:00'))
        if parsed.tzinfo is None or parsed.utcoffset() is None:
            raise ValueError()
        return parsed.astimezone(timezone.utc)
    except (ValueError, TypeError, OverflowError):
        raise ValueError('Invalid study timestamp: expected an aware ISO datetime') from None


def _task_titles():
    from back.app.learning.catalog import load_catalog
    return {task['id']: task.get('title') or task['id'] for task in load_catalog()['tasks']}


# One repeated act must not drown the whole timeline: keep the newest few per
# subject and say how many older ones were folded away.
_PER_SUBJECT = 3


def _collapse(events):
    total = Counter((event['kind'], event['href']) for event in events)
    seen = Counter()
    kept = []
    for event in events:
        key = (event['kind'], event['href'])
        if seen[key] < _PER_SUBJECT:
            seen[key] += 1
            kept.append(dict(event))
    # State the folded count once, on the oldest entry that stayed visible.
    for event in reversed(kept):
        key = (event['kind'], event['href'])
        if total[key] > seen[key]:
            event['detail'] = f"{event['detail']}（同一项共 {total[key]} 次，这里只列最近 {_PER_SUBJECT} 次）"
            total[key] = seen[key]
    return kept[:_TIMELINE_LIMIT]


class StudyProgressService:
    def __init__(self, store, clock=None):
        self.store = store
        self.clock = clock or (lambda: datetime.now(timezone.utc))

    def _now(self):
        now = self.clock()
        if not isinstance(now, datetime) or now.tzinfo is None or now.utcoffset() is None:
            raise ValueError('Study progress clock must return an aware datetime')
        return now.astimezone(SHANGHAI)

    def _learning_available(self, db):
        """Absent extension means zero project rows, never a fabricated count."""
        try:
            return learning_extension_present(db, self.store.dialect.name)
        except ValueError as error:
            # A partial extension is an operator problem, not a request problem.
            raise RuntimeError(str(error)) from None

    def _read(self, db):
        """Read a fixed allowlist; keep authoritative row fields outside body."""
        self.store.dialect.begin(db)
        if not extension_present(db, self.store.dialect.name):
            raise StudyUnavailableError()
        data = {}
        for name, table, order in _TABLES:
            records = []
            for row in db.execute(f'SELECT * FROM {table} ORDER BY {order}'):
                record = dict(row)
                if 'body_json' in record:
                    record['body'] = json.loads(record.pop('body_json'))
                    if not isinstance(record['body'], dict):
                        raise ValueError('Invalid study record body: expected an object')
                records.append(record)
            data[name] = records
        data['learning_available'] = self._learning_available(db)
        for name, table, order in _LEARNING_TABLES:
            records = []
            if data['learning_available']:
                for row in db.execute(f'SELECT * FROM {table} ORDER BY {order}'):
                    record = dict(row)
                    record['body'] = json.loads(record.pop('body_json'))
                    if not isinstance(record['body'], dict):
                        raise ValueError('Invalid project record body: expected an object')
                    records.append(record)
            data[name] = records
        # Validate even records outside the displayed window. Never repair or skip.
        for event in data['study_events']:
            _date(event['study_date'])
            _date(event['body']['study_date'])
            _timestamp(event['body'].get('at'))
        for plan in data['daily_plans']:
            _date(plan['date'])
            if 'date' in plan['body']:
                _date(plan['body']['date'])
        for record in data['submissions'] + data['drafts']:
            _timestamp(record['body'].get('at'))
        for record in data['journals']:
            if record['body'].get('updated_at') is not None:
                _timestamp(record['body']['updated_at'])
        for record in data['project_progress']:
            for entry in record['body'].get('history') or []:
                _timestamp(entry.get('at'))
            if record['body'].get('deferred_until') is not None:
                _date(record['body']['deferred_until'])
        for plan in data['project_plans']:
            _date(plan['date'])
            if 'date' in plan['body']:
                _date(plan['body']['date'])
        return data

    def _project_entries(self, data):
        """Flatten project history into (instant, task id, entry) in submit order."""
        titles = _task_titles()
        entries = []
        for record in data['project_progress']:
            for entry in record['body'].get('history') or []:
                entries.append((_timestamp(entry.get('at')), record['task_id'], entry, titles.get(record['task_id'])))
        entries.sort(key=lambda item: (item[0], item[1]))
        return entries

    def _timeline(self, data, titles):
        events = []
        knowledge_titles = {row['id']: row['title'] for row in data['knowledge']}
        question_titles = {row['id']: row['body'].get('title') or row['id'] for row in data['questions']}
        for row in data['study_events']:
            events.append(dict(at=row['body'].get('at'), kind='knowledge', date=row['study_date'],
                               title=knowledge_titles.get(row['knowledge_id'], row['knowledge_id']),
                               detail='打卡：当天学习过这条知识',
                               href='/study.html#knowledge/' + row['knowledge_id']))
        latest = {}
        for row in data['submissions']:
            at = _timestamp(row['body'].get('at'))
            key = (at, row['id'])
            if row['question_id'] not in latest or key > latest[row['question_id']][0]:
                latest[row['question_id']] = (key, row['body'])
        for row in data['submissions']:
            body = row['body']
            events.append(dict(at=body.get('at'), kind='practice', date=_timestamp(body.get('at')).astimezone(SHANGHAI).date().isoformat(),
                               title=question_titles.get(row['question_id'], row['question_id']),
                               detail='提交答案快照' + ('，自查全部勾选' if body.get('completed') is True else ''),
                               href='/practice.html#answer/' + row['question_id']))
        for row in data['journals']:
            body = row['body']
            if not (body.get('note') or '').strip():
                continue
            at = body.get('updated_at')
            events.append(dict(at=at, kind='journal', date=_timestamp(at).astimezone(SHANGHAI).date().isoformat(),
                               title=question_titles.get(row['question_id'], row['question_id']),
                               detail='记录练习思路',
                               href='/practice.html#answer/' + row['question_id']))
        for at, task_id, entry, title in self._project_entries(data):
            status = entry.get('status')
            detail = '提交项目练习' + ('，自查完成' if status == 'completed' else '')
            events.append(dict(at=entry.get('at'), kind='project', date=at.astimezone(SHANGHAI).date().isoformat(),
                               title=title or task_id, detail=detail,
                               href='/learning.html#review/' + task_id))
        # Newest first; ties keep the deterministic order built above.
        events.sort(key=lambda event: (_timestamp(event['at']), event['kind'], event['title']), reverse=True)
        return _collapse(events)

    def _stats(self, data, today):
        active = {row['id'] for row in data['knowledge'] if row['status'] == 'active'}
        study_days = Counter(row['study_date'] for row in data['study_events'])
        submission_days = Counter()
        journal_days = Counter()
        latest = {}
        for row in data['submissions']:
            at = _timestamp(row['body'].get('at'))
            submission_days[at.astimezone(SHANGHAI).date().isoformat()] += 1
            key = (at, row['id'])
            qid = row['question_id']
            if qid not in latest or key > latest[qid][0]:
                latest[qid] = (key, row['body'])
        for row in data['journals']:
            at = row['body'].get('updated_at')
            if at is None or not (row['body'].get('note') or '').strip():
                continue
            journal_days[_timestamp(at).astimezone(SHANGHAI).date().isoformat()] += 1
        project_days = Counter()
        project_tasks = set()
        project_entries = self._project_entries(data)
        for at, task_id, _entry, _title in project_entries:
            project_days[at.astimezone(SHANGHAI).date().isoformat()] += 1
            project_tasks.add(task_id)
        project_started = [row['task_id'] for row in data['project_progress']
                           if row['body'].get('status') in ('in_progress', 'completed')
                           or row['body'].get('history')]
        project_completed = [row['task_id'] for row in data['project_progress']
                             if row['body'].get('status') == 'completed']
        summary = dict(
            active_knowledge_count=len(active),
            learned_active_count=sum(row['knowledge_id'] in active and row['body'].get('state') == 'learned'
                                     for row in data['learning_records']),
            study_event_count=len(data['study_events']),
            study_day_count=len(study_days),
            submission_count=len(data['submissions']),
            submitted_question_count=len(latest),
            latest_self_check_complete_count=sum(body.get('completed') is True for _, body in latest.values()),
            never_submitted_draft_count=sum(row['question_id'] not in latest for row in data['drafts']),
            journal_count=sum(1 for row in data['journals'] if (row['body'].get('note') or '').strip()),
            project_started_count=len(project_started),
            project_completed_count=len(project_completed),
            project_submission_count=len(project_entries),
            project_task_submitted_count=len(project_tasks),
        )
        active_days = set(study_days) | set(submission_days) | set(project_days) | set(journal_days)
        summary['active_day_count'] = len(active_days)
        summary['streak_day_count'] = self._streak(active_days, today)
        days = []
        for offset in range(13, -1, -1):
            day = (today - timedelta(days=offset)).isoformat()
            days.append(dict(date=day, study_event_count=study_days[day], submission_count=submission_days[day],
                             project_submission_count=project_days[day], journal_count=journal_days[day],
                             total=study_days[day] + submission_days[day] + project_days[day] + journal_days[day]))
        titles = {row['id']: row['title'] for row in data['knowledge']}
        return dict(today=today.isoformat(), summary=summary, days=days,
                    learning=dict(available=data['learning_available']),
                    timeline=self._timeline(data, titles))

    @staticmethod
    def _streak(active_days, today):
        """Consecutive active days ending today, or yesterday when today is still empty."""
        cursor = today
        if cursor.isoformat() not in active_days:
            cursor = today - timedelta(days=1)
        streak = 0
        while cursor.isoformat() in active_days:
            streak += 1
            cursor -= timedelta(days=1)
        return streak

    def stats(self) -> dict:
        with self.store.connect() as db:
            data = self._read(db)
            return self._stats(data, self._now().date())

    def export(self) -> dict:
        with self.store.connect() as db:
            data = self._read(db)
            now = self._now()
            stats = self._stats(data, now.date())
            teaching = {row['knowledge_id']: row for row in data.pop('teaching')}
            for row in data['knowledge']:
                # Absence stays explicit; never synthesize versioned evidence.
                row['teaching'] = teaching.get(row['id'])
            links = {}
            for row in data.pop('question_links'):
                links.setdefault(row['question_id'], []).append(row['knowledge_id'])
            for row in data['questions']:
                row['knowledge_ids'] = links.get(row['id'], [])
            data.pop('learning_available')
            return dict(format_version=3, exported_at=now.isoformat(), timezone='Asia/Shanghai',
                        notice='学习事实证据导出，不保证可直接恢复数据库。已学是自己设置的状态；自查勾全不等于答案正确。三类学习分开计数，不相加。',
                        stats=stats, **data)
