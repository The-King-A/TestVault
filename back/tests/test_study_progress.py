"""Progress evidence uses explicitly supplied disposable SQLite only."""
import importlib.util
import json
from contextlib import contextmanager
from datetime import datetime, timezone

import pytest

from back.app.db.repositories.store import Store
from back.app.db.study_schema import upgrade
from back.app.services.assets import AssetService
from back.app.services.practice import PracticeService
from back.app.services.study import StudyService, StudyUnavailableError


NOW = datetime(2026, 12, 2, 16, tzinfo=timezone.utc)


def implementation():
    assert importlib.util.find_spec('back.app.services.study_progress'), 'progress service implementation missing'
    from back.app.services.study_progress import StudyProgressService
    return StudyProgressService


def test_service_exists():
    implementation()


@pytest.fixture
def setup(tmp_path):
    store = Store(tmp_path / 'progress.db')
    upgrade(store)
    return store, implementation()(store, clock=lambda: NOW)


def question(practice, title='Boundary'):
    return practice.save_question(None, dict(expected_version=0, status='published', title=title,
        prompt='Explain boundaries', knowledge_ids=['K01'], reference_answer='Reference',
        explanation='Explanation', rubric=['First', 'Second'], hints=[], mistakes=[]))


def submit(practice, q, checks, version=0):
    return practice.submit(q['id'], dict(expected_version=version, question_version=q['version'],
        answer='Evidence', self_checks=checks))['submission']


def rows(store):
    """Every complete row, including unrelated tables and migration ledgers."""
    with store.connect() as db:
        names = [r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name")]
        return {name: [tuple(r) for r in db.execute('SELECT * FROM "'+name+'" ORDER BY rowid')] for name in names}


def test_empty_stats_zero_filled_shanghai_boundary(setup):
    store, service = setup
    with store.connect() as db:
        active = db.execute("SELECT COUNT(*) FROM knowledge_nodes WHERE status='active'").fetchone()[0]
    expected = dict(active_knowledge_count=active, learned_active_count=0, study_event_count=0,
        study_day_count=0, submission_count=0, submitted_question_count=0,
        latest_self_check_complete_count=0, never_submitted_draft_count=0, journal_count=0,
        project_started_count=0, project_completed_count=0, project_submission_count=0,
        project_task_submitted_count=0, active_day_count=0, streak_day_count=0)
    result = service.stats()
    assert set(result) == {'today', 'summary', 'days', 'learning', 'timeline'}
    assert result['today'] == '2026-12-03'
    assert result['summary'] == expected
    # Only the study extension is upgraded here: project counts must read 0 and say so.
    assert result['learning'] == dict(available=False)
    assert result['timeline'] == []
    assert len(result['days']) == 14
    assert result['days'][0] == dict(date='2026-11-20', study_event_count=0, submission_count=0,
        project_submission_count=0, journal_count=0, total=0)
    assert result['days'][-1] == dict(date='2026-12-03', study_event_count=0, submission_count=0,
        project_submission_count=0, journal_count=0, total=0)
    assert all(d['total'] == 0 for d in result['days'])
    service.clock = lambda: datetime(2026, 12, 2, 15, 59, 59, tzinfo=timezone.utc)
    assert service.stats()['today'] == '2026-12-02'


def history(store):
    study = StudyService(store, clock=lambda: NOW)
    practice = PracticeService(store, clock=lambda: NOW)
    study.save_record('K01', dict(expected_version=0, state='learned', flags=[], note='Private'))
    study.mark_today('K03')
    study.mark_today('K01')
    study.clock = lambda: datetime(2026, 11, 19, 12, tzinfo=timezone.utc)
    study.mark_today('K01')
    q = question(practice)
    first = submit(practice, q, [0, 1])
    practice.clock = lambda: datetime(2026, 12, 3, 1, tzinfo=timezone.utc)
    second = submit(practice, q, [], 1)
    draft = question(practice, 'Never submitted')
    practice.save_draft(draft['id'], dict(expected_version=0, answer='Draft', self_checks=[0]))
    practice.save_question(q['id'], dict(expected_version=1, status='archived', title='Changed',
        prompt='Changed', knowledge_ids=['K01'], reference_answer='New reference',
        explanation='New explanation', rubric=['New rubric'], hints=[], mistakes=[]))
    practice.save_question(draft['id'], dict(expected_version=1, status='archived', title='Archived draft',
        prompt='Draft', knowledge_ids=['K01'], reference_answer='Reference',
        explanation='Explanation', rubric=['Only'], hints=[], mistakes=[]))
    AssetService(store).update('knowledge', 'K01', dict(expected_version=1, status='archived', content='Edited after snapshot'))
    return first, second, q, draft


def test_historical_counts_state_separation_archives_and_window(setup):
    store, service = setup
    study = StudyService(store, clock=lambda: NOW)
    study.save_record('K03', dict(expected_version=0, state='learned', flags=[], note='No event'))
    assert service.stats()['summary']['learned_active_count'] == 1
    assert service.stats()['summary']['study_event_count'] == 0
    initial_active = service.stats()['summary']['active_knowledge_count']
    history(store)
    result = service.stats()
    assert result['summary'] == dict(active_knowledge_count=initial_active-1, learned_active_count=1,
        study_event_count=3, study_day_count=2, submission_count=2, submitted_question_count=1,
        latest_self_check_complete_count=0, never_submitted_draft_count=1, journal_count=0,
        project_started_count=0, project_completed_count=0, project_submission_count=0,
        project_task_submitted_count=0, active_day_count=2, streak_day_count=1)
    assert result['days'][-1] == dict(date='2026-12-03', study_event_count=2, submission_count=2,
        project_submission_count=0, journal_count=0, total=4)
    assert sum(d['study_event_count'] for d in result['days']) == 2
    kinds = {event['kind'] for event in result['timeline']}
    assert kinds == {'knowledge', 'practice'}
    assert result['timeline'][0]['date'] == '2026-12-03'


def test_latest_uses_instant_then_id_and_strict_completed_bool(setup):
    store, service = setup
    practice = PracticeService(store, clock=lambda: NOW)
    q = question(practice)
    saved = submit(practice, q, [0, 1])
    with store.connect() as db:
        db.execute('DELETE FROM practice_submissions')
        # Lexical timestamp ordering is opposite chronological ordering here.
        for sid, at, complete in [('a', '2026-12-03T01:00:00+09:00', False),
                                  ('b', '2026-12-02T16:30:00Z', True),
                                  ('c', '2026-12-03T00:30:00+08:00', 1)]:
            body = {**saved, 'id': sid, 'at': at, 'completed': complete}
            db.execute('INSERT INTO practice_submissions VALUES (?,?,?)', (sid, q['id'], json.dumps(body)))
    assert service.stats()['summary']['latest_self_check_complete_count'] == 0
    with store.connect() as db:
        db.execute('DELETE FROM practice_submissions WHERE id=?', ('c',))
    result = service.stats()
    assert result['summary']['latest_self_check_complete_count'] == 1
    assert result['days'][-1]['submission_count'] == 2


def test_submission_days_convert_utc_and_window_includes_first_day(setup):
    store, service = setup
    practice = PracticeService(store, clock=lambda: NOW)
    q = question(practice)
    saved = submit(practice, q, [])
    with store.connect() as db:
        db.execute('DELETE FROM practice_submissions')
        for i, at in enumerate(['2026-11-19T15:59:59Z', '2026-11-19T16:00:00Z',
                                '2026-12-02T15:59:59Z', '2026-12-02T16:00:00Z']):
            body = {**saved, 'id': str(i), 'at': at}
            db.execute('INSERT INTO practice_submissions VALUES (?,?,?)', (str(i), q['id'], json.dumps(body)))
    result = service.stats()
    assert result['summary']['submission_count'] == 4
    assert result['days'][0]['submission_count'] == 1
    assert result['days'][-2]['submission_count'] == 1
    assert result['days'][-1]['submission_count'] == 1


def test_export_retains_versions_parsed_bodies_and_full_immutable_snapshots(setup):
    store, service = setup
    first, second, q, draft = history(store)
    practice = PracticeService(store, clock=lambda: NOW)
    practice.save_plan(dict(expected_version=0, question_ids=[]))
    before = rows(store)
    exported = service.export()
    assert rows(store) == before
    assert service.stats() == exported['stats']
    assert rows(store) == before
    assert set(exported) == {'format_version', 'exported_at', 'timezone', 'notice', 'stats',
        'knowledge', 'learning_records', 'study_events', 'questions', 'drafts', 'submissions', 'daily_plans',
        'journals', 'catalog_links', 'project_progress', 'project_plans'}
    assert exported['journals'] == []
    assert exported['project_progress'] == [] and exported['project_plans'] == []
    assert exported['format_version'] == 3 and exported['timezone'] == 'Asia/Shanghai'
    assert exported['exported_at'] == '2026-12-03T00:00:00+08:00'
    assert exported['notice'] and '正确' in exported['notice']
    submissions = {r['id']: r for r in exported['submissions']}
    assert submissions[first['id']] == dict(id=first['id'], question_id=q['id'], body=first)
    assert submissions[second['id']]['body'] == second
    assert first['question']['version'] == 1 and first['knowledge'][0]['status'] == 'active'
    current = next(r for r in exported['questions'] if r['id'] == q['id'])
    assert current['version'] == 2 and current['status'] == 'archived'
    assert current['body']['reference_answer'] == 'New reference'
    assert current['knowledge_ids'] == ['K01']
    knowledge = next(r for r in exported['knowledge'] if r['id'] == 'K01')
    assert knowledge['status'] == 'archived' and knowledge['version'] == 2
    assert knowledge['teaching']['knowledge_id'] == 'K01'
    assert knowledge['teaching']['version'] == 1 and isinstance(knowledge['teaching']['body'], dict)
    assert exported['daily_plans'] == [dict(date='2026-12-03', version=1,
        body=dict(date='2026-12-03', version=1, question_ids=[]))]
    assert next(r for r in exported['learning_records'] if r['knowledge_id'] == 'K01')['version'] == 1
    assert next(r for r in exported['drafts'] if r['question_id'] == draft['id'])['version'] == 1
    assert exported['catalog_links']
    assert 'body_json' not in json.dumps(exported)
    assert 'API_KEY' not in json.dumps(exported)


@pytest.mark.parametrize('method', ['stats', 'export'])
def test_each_call_has_one_read_transaction_and_no_writes(setup, method):
    store, service = setup
    statements = []
    connects = []
    original = store.connect
    @contextmanager
    def traced():
        connects.append(True)
        with original() as db:
            db.set_trace_callback(statements.append)
            db.execute('PRAGMA query_only=ON')
            yield db
    store.connect = traced
    getattr(service, method)()
    assert len(connects) == 1
    assert [s for s in statements if s.startswith('BEGIN')] == ['BEGIN']
    assert not any(s.lstrip().split()[0].upper() in {'INSERT', 'UPDATE', 'DELETE', 'CREATE', 'ALTER', 'DROP'} for s in statements)


@pytest.mark.parametrize('method', ['stats', 'export'])
@pytest.mark.parametrize('bad', [datetime(2026, 12, 3), '2026-12-03', None])
def test_bad_clock_is_rejected(setup, method, bad):
    _, service = setup
    service.clock = lambda: bad
    with pytest.raises(ValueError, match='aware'):
        getattr(service, method)()


@pytest.mark.parametrize('method', ['stats', 'export'])
def test_missing_extension_is_unavailable_without_schema_changes(tmp_path, method):
    store = Store(tmp_path / 'unupgraded.db')
    before = rows(store)
    with pytest.raises(StudyUnavailableError):
        getattr(implementation()(store, clock=lambda: NOW), method)()
    assert rows(store) == before


@pytest.mark.parametrize('bad', ['2026-02-30', '20261203', '2026-12-3', '', 'not-a-date'])
@pytest.mark.parametrize('method', ['stats', 'export'])
def test_bad_event_dates_raise_even_outside_window(setup, bad, method):
    store, service = setup
    with store.connect() as db:
        db.execute('INSERT INTO knowledge_study_events VALUES (?,?,?)', ('K01', bad,
            json.dumps(dict(knowledge_id='K01', study_date=bad, at='2026-12-03T00:00:00+08:00'))))
    before = rows(store)
    with pytest.raises(ValueError, match='date'):
        getattr(service, method)()
    assert rows(store) == before


@pytest.mark.parametrize('bad', ['2026-12-03', '2026-12-03T00:00:00', '2026-02-30T00:00:00Z',
    '2026-12-03T00:00:00+24:00', '2026-12-03T00:00:00+08:60', '', None, 123])
@pytest.mark.parametrize('table', ['practice_submissions', 'practice_drafts', 'knowledge_study_events'])
def test_bad_aware_timestamps_fail_both_reads(setup, bad, table):
    store, service = setup
    practice = PracticeService(store, clock=lambda: NOW)
    q = question(practice)
    submit(practice, q, [])
    StudyService(store, clock=lambda: NOW).mark_today('K01')
    with store.connect() as db:
        row = db.execute('SELECT body_json FROM '+table).fetchone()
        body = {**json.loads(row[0]), 'at': bad}
        db.execute('UPDATE '+table+' SET body_json=?', (json.dumps(body),))
    before = rows(store)
    for method in (service.stats, service.export):
        with pytest.raises(ValueError, match='timestamp'):
            method()
    assert rows(store) == before


@pytest.mark.parametrize('at', ['2026-12-02T16:00:00.1Z', '2026-12-03T00:00:00.123456+08:00'])
def test_fractional_aware_timestamps_are_accepted_and_preserved(setup, at):
    store, service = setup
    practice = PracticeService(store, clock=lambda: NOW)
    q = question(practice)
    saved = submit(practice, q, [0, 1])
    with store.connect() as db:
        body = {**saved, 'at': at}
        db.execute('UPDATE practice_submissions SET body_json=?', (json.dumps(body),))
    assert service.stats()['days'][-1]['submission_count'] == 1
    assert service.export()['submissions'][0]['body']['at'] == at


def test_bad_daily_plan_date_is_not_silently_exported(setup):
    store, service = setup
    with store.connect() as db:
        db.execute('INSERT INTO practice_daily_plans VALUES (?,?,?)', ('2026-02-30', 1, '{}'))
    for method in (service.stats, service.export):
        with pytest.raises(ValueError, match='date'):
            method()


def test_timeline_folds_repeats_of_the_same_subject():
    from back.app.services.study_progress import _collapse
    events = [dict(at=f'2026-12-0{5 - index // 3}T10:00:0{index}Z', kind='project', date='2026-12-05',
                   title='项目需求', detail='提交项目练习', href='/learning.html#review/T01') for index in range(6)]
    kept = _collapse(events)
    assert len(kept) == 3
    assert all(item['at'].startswith('2026-12-05') for item in kept)
    assert '同一项共 6 次，这里只列最近 3 次' in kept[-1]['detail']
    assert '同一项共' not in kept[0]['detail']
    # Different subjects never share a fold counter.
    mixed = kept + [dict(kept[0], href='/learning.html#review/T02', title='等价类')]
    assert len(_collapse(mixed)) == 4
