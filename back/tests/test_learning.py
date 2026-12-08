"""Learning tests use explicitly upgraded disposable SQLite only."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from threading import Barrier

import pytest

from back.app.db.repositories.store import Store
from back.app.learning.catalog import load_catalog
from back.app.services.assets import ConflictError


@pytest.fixture
def service(tmp_path):
    from back.app.db.learning_schema import upgrade_sqlite
    from back.app.services.learning import LearningService
    store = Store(tmp_path / 'learning.db')
    upgrade_sqlite(store)
    return LearningService(store, clock=lambda: datetime(2026, 12, 1, 16, 30, tzinfo=timezone.utc))


def payload(service, tid='T01', version=0, complete=False, **changes):
    task = next(t for t in service.catalog['tasks'] if t['id'] == tid)
    data = dict(expected_version=version, draft={e['id']: 'my analysis' for e in task['exercises']},
                checked_steps=[s['id'] for s in task['steps']] if complete else [],
                status='completed' if complete else 'in_progress', deferred_until=None, submit=complete)
    data.update(changes)
    return data


def test_bootstrap_defaults_and_shanghai_day(service):
    result = service.bootstrap()
    assert result['today'] == '2026-12-02'
    assert result['plan'] == dict(date='2026-12-02', version=0, task_ids=['T01'])
    assert set(result['progress']) == {t['id'] for t in load_catalog()['tasks']}
    assert result['progress']['T01'] == dict(task_id='T01', version=0, draft={}, checked_steps=[], status='not_started', deferred_until=None, history=[])


def test_draft_submit_history_and_reopen_persist(service):
    saved = service.save_task('T01', payload(service, submit=True))
    assert saved['version'] == 1 and len(saved['history']) == 1
    snapshot = saved['history'][0]
    assert set(snapshot) == {'at', 'draft', 'checked_steps', 'content_version', 'status'}
    assert snapshot['status'] == 'in_progress'
    edited = service.save_task('T01', payload(service, version=1, draft={}))
    assert edited['history'] == [snapshot] and edited['draft'] == {}
    assert service.bootstrap()['progress']['T01'] == edited


def test_completion_and_recursive_dependency_after_reopen(service):
    with pytest.raises(ValueError):
        service.save_task('T02', payload(service, 'T02', complete=True))
    service.save_task('T01', payload(service, complete=True))
    service.save_task('T02', payload(service, 'T02', complete=True))
    service.save_task('T01', payload(service, version=1))
    # Preserve T02 evidence, but it cannot certify T03 while its ancestor is open.
    assert service.bootstrap()['progress']['T02']['status'] == 'completed'
    with pytest.raises(ValueError):
        service.save_task('T03', payload(service, 'T03', complete=True))
    assert service.bootstrap()['plan']['task_ids'] == ['T01']


@pytest.mark.parametrize('change', [dict(expected_version=True), dict(expected_version=-1), dict(status=True), dict(status=[]), dict(draft=[]), dict(draft={'unknown':'x'}), dict(draft={'bad':1}), dict(checked_steps=['unknown']), dict(checked_steps=[{}]), dict(submit=1), dict(deferred_until='2026-02-29'), dict(deferred_until='2026-12-01'), dict(deferred_until='2026-1-02'), dict(extra='x')])
def test_invalid_writes_leave_no_progress(service, change):
    with pytest.raises(ValueError):
        service.save_task('T01', payload(service, **change))
    assert service.bootstrap()['progress']['T01']['version'] == 0


def test_missing_fields_and_incomplete_completion_rejected(service):
    for field in payload(service):
        data = payload(service)
        del data[field]
        with pytest.raises(ValueError): service.save_task('T01', data)
    for changes in (dict(submit=False), dict(draft={}), dict(checked_steps=[])):
        with pytest.raises(ValueError): service.save_task('T01', payload(service, complete=True, **changes))


def test_limits_types_and_unknown_task(service):
    exercise = service.catalog['tasks'][0]['exercises'][0]['id']
    for draft in ({exercise:1}, {exercise:'x'*20001}):
        with pytest.raises(ValueError): service.save_task('T01', payload(service, draft=draft))
    with pytest.raises(KeyError): service.save_task('missing', payload(service))


def test_daily_plan_empty_manual_defer_and_next_day(service):
    service.save_task('T01', payload(service, deferred_until='2026-12-03'))
    assert service.bootstrap()['plan']['task_ids'] == []
    plan = service.save_plan({'expected_version':0, 'task_ids':['T06','T01']})
    assert plan['version'] == 1
    assert service.save_plan({'expected_version':1, 'task_ids':[]})['task_ids'] == []
    service.save_task('T01', payload(service, version=1, deferred_until=None))
    assert service.bootstrap()['plan']['task_ids'] == []
    service.clock = lambda: datetime(2026, 12, 2, 16, tzinfo=timezone.utc)
    assert service.bootstrap()['plan'] == dict(date='2026-12-03', version=0, task_ids=['T01'])


@pytest.mark.parametrize('data', [{'expected_version':True,'task_ids':[]}, {'expected_version':0,'task_ids':['T01','T01']}, {'expected_version':0,'task_ids':['unknown']}, {'expected_version':0,'task_ids':[{}]}, {'expected_version':0,'task_ids':'T01'}, {'expected_version':0,'task_ids':[],'date':'2026-12-01'}])
def test_plan_invalid(service, data):
    with pytest.raises(ValueError): service.save_plan(data)


@pytest.mark.parametrize('plan', [False, True])
def test_concurrent_cas_insert_and_update(service, plan):
    for version in (0, 1):
        barrier = Barrier(2)
        def write(_):
            barrier.wait()
            try:
                if plan: service.save_plan({'expected_version':version, 'task_ids':[]})
                else: service.save_task('T01', payload(service, version=version))
                return 'saved'
            except ConflictError: return 'conflict'
        with ThreadPoolExecutor(max_workers=2) as pool:
            assert sorted(pool.map(write, range(2))) == ['conflict','saved']


def test_recommendations_max_three_and_no_future_deferral(service):
    from back.app.services.learning import LearningService
    catalog = load_catalog()
    for task in catalog['tasks']: task['prerequisites'] = []
    independent = LearningService(service.store, catalog=catalog, clock=service.clock)
    assert independent.bootstrap()['plan']['task_ids'] == ['T01','T02','T03']
    independent.save_task('T01', payload(independent, deferred_until='2026-12-02'))
    assert independent.bootstrap()['plan']['task_ids'][0] == 'T01'
    with pytest.raises(ValueError): independent.save_plan({'expected_version':0,'task_ids':['T01']*7})


def test_sqlite_extension_shape_and_ledger_tampering_refused(tmp_path):
    from back.app.db.learning_schema import upgrade_sqlite
    for change in ('ALTER TABLE learning_progress ADD COLUMN surprise TEXT', "UPDATE learning_schema_migrations SET checksum='invalid'"):
        store = Store(tmp_path/('shape.db' if change.startswith('ALTER') else 'ledger.db'))
        upgrade_sqlite(store)
        with store.connect() as db: db.execute(change)
        with pytest.raises(ValueError, match='incompatible'): upgrade_sqlite(store)


def test_extension_is_explicit_idempotent_and_partial_refused(tmp_path):
    from back.app.db.learning_schema import upgrade_sqlite, extension_present
    store = Store(tmp_path/'base.db')
    with store.connect() as db: assert not extension_present(db, 'sqlite')
    upgrade_sqlite(store)
    upgrade_sqlite(store)
    with store.connect() as db:
        assert extension_present(db, 'sqlite')
        db.execute('DROP TABLE learning_plans')
    with pytest.raises(ValueError, match='partial|incompatible'): upgrade_sqlite(store)
