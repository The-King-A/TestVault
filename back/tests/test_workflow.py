"""Workflow checks use explicit temporary SQLite and deterministic fake transports only."""
import json

import pytest

from back.app.api.server import export_data
from back.app.services.assets import AssetService
from back.app.services.workbench import Workbench


@pytest.fixture
def app(tmp_path):
    return Workbench(tmp_path / 'workflow.db')


def execute(app, **changes):
    from back.app.services.workflow import ReviewWorkflow
    return ReviewWorkflow(app).run({'scenario_id': 'S01', 'mode': 'demo', 'generator': 'A', **changes})


@pytest.mark.parametrize('generator,reviewer', [('A', 'B'), ('B', 'A')])
def test_demo_persists_linked_evidence_and_human_review_export(app, generator, reviewer):
    result = execute(app, generator=generator)
    assert result['status'] == 'completed'
    generation, review = result['generation'], result['review']
    assert generation['model_slot'] == generator
    assert review['model_slot'] == reviewer
    assert review['target_run_id'] == generation['id']
    assert review['reviewed_cases'] == generation['cases']
    assert result['context_changed'] is False
    assert all(generation['snapshot'][key] == review['snapshot'][key] for key in ('scenario','clauses','knowledge'))
    assert len(app.records('run')) == 2
    app.review_run(generation['id'], {'decision': 'needs_revision', 'reason': '补充边界断言'})
    exported = export_data(app)
    assert len(exported['tables']['ai_runs']) == 2
    assert len(exported['tables']['run_snapshots']) == 2
    assert len(exported['tables']['human_reviews']) == 1
    assert '准确率' not in result['notice']


@pytest.mark.parametrize('payload', [None, [], {}, {'scenario_id':'S01','mode':'demo','generator':'A','prompt':'inject'},
    {'scenario_id':'S01','mode':'demo','generator':'A','target_run_id':'fake'},
    {'scenario_id':[],'mode':'demo','generator':'A'}, {'scenario_id':'missing','mode':'demo','generator':'A'},
    {'scenario_id':'S01','mode':[],'generator':'A'}, {'scenario_id':'S01','mode':'demo','generator':'C'}])
def test_strict_input_rejected_without_records(app, payload):
    from back.app.services.workflow import ReviewWorkflow
    with pytest.raises(ValueError):
        ReviewWorkflow(app).run(payload)
    assert app.records('run') == []


def live(app, monkeypatch):
    calls = []
    monkeypatch.setattr(app, 'config', lambda slot: {'BASE_URL':'https://example.invalid/v1','MODEL':'fake-'+slot,'API_KEY':'fake'})
    def completion(config, prompt):
        calls.append((config['MODEL'], prompt))
        return '审查建议' if len(calls) == 2 else json.dumps([{'title':'输入','steps':'提交','expected':'拒绝','risk':'边界'}])
    monkeypatch.setattr(app, 'completion', completion)
    return calls


def test_dual_preflight_before_generation_and_safe_config_error(app, monkeypatch):
    calls = []
    def config(slot):
        calls.append(slot)
        if slot == 'B':
            raise ValueError('Authorization SECRET_CONFIG https://user:pass@host/?key=secret')
        return {'MODEL':'fake-A','BASE_URL':'https://example.invalid','API_KEY':'fake'}
    monkeypatch.setattr(app, 'config', config)
    monkeypatch.setattr(app, 'completion', lambda *args: pytest.fail('must not call transport'))
    with pytest.raises(ValueError) as failure:
        execute(app, mode='live')
    assert 'SECRET_CONFIG' not in str(failure.value)
    assert calls == ['A', 'B']
    assert app.records('run') == []


@pytest.mark.parametrize('stage', ['generation', 'review'])
@pytest.mark.parametrize('error_type', [ValueError, TypeError, RuntimeError])
def test_operational_transport_secret_never_saved_or_exported(app, monkeypatch, stage, error_type):
    calls = live(app, monkeypatch)
    original = app.completion
    def completion(config, prompt):
        if stage == 'generation' or calls:
            raise error_type('Authorization SENTINEL_TRANSPORT https://user:pass@host/?key=secret')
        return original(config, prompt)
    monkeypatch.setattr(app, 'completion', completion)
    result = execute(app, mode='live')
    assert result['status'] == ('generation_failed' if stage == 'generation' else 'review_failed')
    assert len(app.records('run')) == (1 if stage == 'generation' else 2)
    assert 'SENTINEL_TRANSPORT' not in json.dumps([result, app.records('run'), export_data(app)])
    if stage == 'generation':
        assert result['review'] is None
        assert result['context_changed'] is None
    else:
        assert result['review']['target_run_id'] == result['generation']['id']


def test_generation_empty_stops_review(app):
    with app.connect() as db:
        db.execute('DELETE FROM scenario_samples WHERE scenario_id=?', ('S01',))
    result = execute(app)
    assert result['status'] == 'generation_empty'
    assert result['review'] is None
    assert result['context_changed'] is None
    assert len(app.records('run')) == 1


@pytest.mark.parametrize('action', ['edit', 'archive', 'config'])
def test_between_stage_change_keeps_generation_and_independent_snapshots(app, monkeypatch, action):
    live(app, monkeypatch)
    run = app.run
    def changed(data, review=False):
        result = run(data, review)
        if not review:
            if action == 'config':
                monkeypatch.setattr(app, 'config', lambda slot: (_ for _ in ()).throw(ValueError('SENTINEL_CONFIG')))
            else:
                assets = AssetService(app.store)
                old = assets.get('scenarios', 'S01')
                delta = {'requirement': old['requirement']+' 新增要求'} if action == 'edit' else {'status':'archived'}
                assets.update('scenarios', 'S01', {'expected_version':old['version'], **delta})
        return result
    monkeypatch.setattr(app, 'run', changed)
    result = execute(app, mode='live')
    assert result['generation']['status'] == 'completed'
    if action == 'edit':
        assert result['status'] == 'completed'
        assert result['context_changed'] is True
        assert result['generation']['snapshot']['scenario']['requirement'] != result['review']['snapshot']['scenario']['requirement']
        assert len(app.records('run')) == 2
    else:
        assert result['status'] == 'review_failed'
        assert result['review'] is None
        assert result['context_changed'] is None
        assert len(app.records('run')) == 1
    assert 'SENTINEL_CONFIG' not in json.dumps([result, export_data(app)])


@pytest.mark.parametrize('stage', [1, 2])
@pytest.mark.parametrize('error_type', [ValueError, RuntimeError])
def test_save_failure_is_typed_and_never_partial_review_result(app, monkeypatch, stage, error_type):
    from back.app.services.workbench import PersistenceError
    save = app.store.save
    calls = []
    def failure(kind, data):
        calls.append(kind)
        if len(calls) == stage:
            raise error_type('SECRET_STORE')
        return save(kind, data)
    monkeypatch.setattr(app.store, 'save', failure)
    with pytest.raises(PersistenceError) as failure_info:
        execute(app)
    assert isinstance(failure_info.value.__cause__, error_type)
    assert 'SECRET_STORE' not in str(failure_info.value)
    assert len(app.records('run')) == stage - 1


def test_old_run_config_exception_is_sanitized(app, monkeypatch):
    monkeypatch.setattr(app, 'config', lambda slot: (_ for _ in ()).throw(ValueError('SENTINEL_CONFIG')))
    with pytest.raises(ValueError) as failure:
        app.run({'scenario_id':'S01','mode':'live','model':'A'})
    assert 'SENTINEL_CONFIG' not in str(failure.value)
    assert app.records('run') == []
