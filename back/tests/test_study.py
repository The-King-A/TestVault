"""Study contracts against explicitly upgraded, disposable SQLite only."""
import importlib.util
import json
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from threading import Barrier

import pytest

from back.app.db.repositories.store import Store
from back.app.db.study_schema import upgrade
from back.app.learning.catalog import load_catalog
from back.app.services.assets import AssetService, ConflictError


def study_class():
    assert importlib.util.find_spec('back.app.services.study') is not None, 'study service implementation missing'
    from back.app.services.study import StudyService
    return StudyService


def test_study_service_exists():
    study_class()


@pytest.fixture
def service(tmp_path):
    store = Store(tmp_path / 'study-service.db')
    upgrade(store)
    return study_class()(store, clock=lambda: datetime(2026, 12, 1, 16, 30, tzinfo=timezone.utc))


def content(version=0, **changes):
    result = dict(expected_version=version, sections=[dict(title='补充', body='用户教学')], examples=['补充例'],
                  key_points=['关键规则'], mistakes=['纠正方法'], confusions=['概念对照'], checklist=['自查'])
    result.update(changes)
    return result


def record(version=0, **changes):
    result = dict(expected_version=version, state='in_progress', flags=['important', 'unclear', 'review'], note='私人笔记')
    result.update(changes)
    return result


def new_asset(service):
    return AssetService(service.store).create('knowledge', dict(title='用户新增知识', summary='非内置课程', content='资产正文', examples='资产示例', pitfalls='资产易错', related_ids=['K01']))


def item(service, kid):
    return next(x for x in service.bootstrap()['knowledge'] if x['id'] == kid)


def test_new_assets_visible_without_catalog_edit_and_personal_separation(service):
    asset = new_asset(service); kid = asset['id']
    result = service.bootstrap()
    assert result['today'] == '2026-12-02' and result['today_studied'] == []
    k = item(service, kid)
    assert k['version'] == 1 and k['teaching_version'] == 0
    assert k['asset_content'] == '资产正文' and k['asset_examples'] == '资产示例' and k['asset_pitfalls'] == '资产易错'
    assert k['related_ids'] == ['K01']
    assert all(k[f] == [] for f in ('sections','examples','key_points','mistakes','confusions','checklist'))
    assert 'note' not in k and 'flags' not in k
    assert result['records'][kid] == dict(knowledge_id=kid, version=0, state='not_started', flags=[], note='')


def test_supplement_cas_preserves_asset_authority_and_revisions(service):
    assets = AssetService(service.store); asset = new_asset(service); kid = asset['id']
    before = assets.revisions('knowledge', kid)
    saved = service.save_content(kid, content())
    assert saved['teaching_version'] == 1 and saved['version'] == 1
    assert saved['sections'] == content()['sections']
    assert assets.get('knowledge', kid) == asset and assets.revisions('knowledge', kid) == before
    with pytest.raises(ConflictError): service.save_content(kid, content())
    assets.update('knowledge', kid, dict(expected_version=1, content='新版资产正文', examples='新版示例', pitfalls='新版易错'))
    fresh = item(service, kid)
    assert fresh['version'] == 2 and fresh['teaching_version'] == 1
    assert fresh['asset_content'] == '新版资产正文' and fresh['asset_examples'] == '新版示例' and fresh['asset_pitfalls'] == '新版易错'
    assert fresh['sections'] == content()['sections']
    assert service.bootstrap()['today_studied'] == []


def test_empty_supplements_and_seed_details_retained(service):
    seeded = item(service, 'K01')
    assert seeded['sections'] and seeded['mistakes'] and seeded['checklist']
    kid = new_asset(service)['id']
    empty = content(**{f: [] for f in content() if f != 'expected_version'})
    assert service.save_content(kid, empty)['sections'] == []
    upgrade(service.store)
    assert item(service, 'K01') == seeded


@pytest.mark.parametrize('change', [dict(expected_version=True), dict(expected_version=-1), dict(expected_version=9223372036854775807), dict(extra='x'), dict(asset_content='x'), dict(sections=['bad']), dict(sections=[dict(title='',body='x')]), dict(sections=[dict(title='x',body=' ')]), dict(sections=[dict(title='x',body='y',extra='z')]), dict(examples=[' ']), dict(key_points=[{}]), dict(confusions='x'), dict(checklist=['x'*20001]), dict(mistakes=['x']*101), dict(sections=[dict(title='x',body='y')]*101)])
def test_invalid_supplements_write_nothing(service, change):
    kid = new_asset(service)['id']
    with pytest.raises(ValueError): service.save_content(kid, content(**change))
    assert item(service, kid)['teaching_version'] == 0


def test_content_and_record_require_exact_fields(service):
    kid = new_asset(service)['id']
    for payload, method in ((content(), service.save_content), (record(), service.save_record)):
        for field in payload:
            data = dict(payload); del data[field]
            with pytest.raises(ValueError): method(kid, data)


@pytest.mark.parametrize('change', [dict(expected_version=True), dict(expected_version=-1), dict(state='mastered'), dict(state=[]), dict(flags=['important','important']), dict(flags=['unknown']), dict(flags=[{}]), dict(flags='review'), dict(note=3), dict(note='x'*20001), dict(extra=1)])
def test_invalid_records_write_nothing(service, change):
    kid = new_asset(service)['id']
    with pytest.raises(ValueError): service.save_record(kid, record(**change))
    assert service.bootstrap()['records'][kid]['version'] == 0


def test_personal_flags_cas_and_plain_saves_never_mark(service):
    kid = new_asset(service)['id']
    first = service.save_record(kid, record())
    assert first['flags'] == ['important','unclear','review'] and first['version'] == 1
    with pytest.raises(ConflictError): service.save_record(kid, record())
    saved = service.save_record(kid, record(1, state='learned', flags=['unclear']))
    assert service.bootstrap()['records'][kid] == saved
    assert service.bootstrap()['today_studied'] == []


def test_mark_idempotent_immutable_versions_and_preserves_flags_note(service):
    kid = new_asset(service)['id']
    service.save_record(kid, record())
    first = service.mark_today(kid)
    assert first == dict(knowledge_id=kid, study_date='2026-12-02', asset_version=1, teaching_version=0, at='2026-12-02T00:30:00+08:00')
    learned = service.bootstrap()['records'][kid]
    assert learned == record_to_result(kid, 2)
    service.save_content(kid, content())
    AssetService(service.store).update('knowledge', kid, dict(expected_version=1, content='edited'))
    service.save_record(kid, record(2, state='not_started'))
    assert service.mark_today(kid) == first
    assert service.bootstrap()['records'][kid]['version'] == 3
    assert service.bootstrap()['records'][kid]['state'] == 'not_started'
    assert service.bootstrap()['today_studied'] == [first]
    service.clock = lambda: datetime(2026, 12, 2, 16, tzinfo=timezone.utc)
    second = service.mark_today(kid)
    assert second['study_date'] == '2026-12-03' and second['asset_version'] == 2 and second['teaching_version'] == 1
    assert service.bootstrap()['today_studied'] == [second]


def record_to_result(kid, version):
    return dict(knowledge_id=kid, version=version, state='learned', flags=['important','unclear','review'], note='私人笔记')


def test_archive_excluded_preserves_history_and_rejects_new_writes(service):
    kid = new_asset(service)['id']; event = service.mark_today(kid)
    AssetService(service.store).update('knowledge', kid, dict(expected_version=1, status='archived'))
    assert kid not in {k['id'] for k in service.bootstrap()['knowledge']}
    assert service.bootstrap()['today_studied'] == [event]
    for method, args in ((service.mark_today,()), (service.save_content,(content(),)), (service.save_record,(record(),))):
        with pytest.raises(KeyError): method(kid, *args)
        with pytest.raises(KeyError): method('unknown', *args)


@pytest.mark.parametrize('method', ['save_content','save_record','mark_today'])
def test_concurrent_same_key_is_cas_or_idempotent(service, method):
    kid = new_asset(service)['id']
    for version in (0,1):
        barrier = Barrier(2)
        def write(_):
            barrier.wait()
            try:
                if method == 'mark_today': return service.mark_today(kid)
                getattr(service, method)(kid, content(version) if method == 'save_content' else record(version))
                return 'saved'
            except ConflictError: return 'conflict'
        with ThreadPoolExecutor(max_workers=2) as pool: results = list(pool.map(write, range(2)))
        if method == 'mark_today': assert results[0] == results[1]
        else: assert sorted(results) == ['conflict','saved']


def test_clock_must_be_aware_and_absent_extension_is_explicit(tmp_path, service):
    service.clock = lambda: datetime(2026,12,2)
    with pytest.raises(ValueError, match='aware'): service.bootstrap()
    with pytest.raises(ValueError, match='aware'): service.mark_today('K01')
    unupgraded = study_class()(Store(tmp_path/'absent.db'))
    with pytest.raises(RuntimeError, match='upgrade_study'): unupgraded.bootstrap()


def test_learning_catalog_canonical_mapping_and_fresh_reads_preserve_history(service):
    from back.app.db.learning_schema import upgrade_sqlite
    from back.app.services.learning import LearningService
    upgrade_sqlite(service.store)
    learning = LearningService(service.store, clock=service.clock)
    initial = learning.bootstrap()
    assert learning.catalog == initial['catalog']
    expected = {'K01':'study-order-requirements','K02':'K01','K03':'K03','K04':'study-order-decision-tables','K05':'study-order-case-review','K06':'study-order-coverage'}
    for original, actual in zip(load_catalog()['tasks'], initial['catalog']['tasks']):
        assert actual['knowledge_ids'] == [expected[k] for k in original['knowledge_ids']]
    mapped = {k['id']:k for k in initial['catalog']['knowledge']}
    assert mapped['K01']['sections'] and any('教学补充' in s['title'] for s in mapped['K01']['sections'])
    AssetService(service.store).update('knowledge', 'K01', dict(expected_version=1, content='资产即时修改', examples='示例即时修改', pitfalls='易错即时修改'))
    fresh = {k['id']:k for k in learning.bootstrap()['catalog']['knowledge']}['K01']
    assert any(s == dict(title='资产正文',body='资产即时修改') for s in fresh['sections'])
    assert any(s == dict(title='资产示例',body='示例即时修改') for s in fresh['sections'])
    assert any(s == dict(title='资产易错',body='易错即时修改') for s in fresh['sections'])
    saved = learning.save_task('T01', dict(expected_version=0,draft={},checked_steps=[],status='in_progress',deferred_until=None,submit=True))
    history = saved['history']
    service.save_content('K01', content(1, examples=['补充第一行', '补充第二行']))
    projected = next(k for k in learning.bootstrap()['catalog']['knowledge'] if k['id'] == 'K01')
    assert dict(title='补充示例', body='补充第一行' + chr(10) + '补充第二行') in projected['sections']
    assert learning.bootstrap()['progress']['T01']['history'] == history
    assert learning.bootstrap()['catalog']['knowledge'] != initial['catalog']['knowledge']


def test_learning_catalog_without_study_extension_keeps_original(tmp_path):
    from back.app.db.learning_schema import upgrade_sqlite
    from back.app.services.learning import LearningService
    store = Store(tmp_path/'old-learning.db'); upgrade_sqlite(store)
    assert LearningService(store).bootstrap()['catalog'] == load_catalog()
