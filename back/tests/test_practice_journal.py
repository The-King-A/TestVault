"""Personal practice journal: versioned notes that never influence scoring or hints.

Uses explicit disposable SQLite only; never reads environment settings.
"""
import json
from datetime import datetime, timezone

import pytest

from back.app.db.repositories.store import Store
from back.app.db.study_schema import JOURNAL, TABLES_V1, VERSION, upgrade, journal_present
from back.app.services.assets import ConflictError
from back.app.services.practice import PracticeService


@pytest.fixture
def setup(tmp_path):
    store = Store(tmp_path / 'journal.db')
    upgrade(store)
    service = PracticeService(store, clock=lambda: datetime(2026, 12, 2, 12, tzinfo=timezone.utc))
    return store, service


def question(**changes):
    base = dict(
        expected_version=0, status='published', title='Boundary', prompt='Design cases',
        knowledge_ids=['K01'], reference_answer='0,1,5,6 with stock 10; alternatives justified',
        explanation='Isolate bounds from stock', rubric=['Identify bounds', 'Explain source'],
        hints=['Consider adjacent values'], mistakes=['Mixing stock and quantity'])
    base.update(changes)
    return base


def make(setup):
    store, service = setup
    qid = service.save_question(None, question())['id']
    return store, service, qid


def test_journal_starts_empty_and_records_version_zero(setup):
    store, service, qid = make(setup)
    view = service.journal(qid)
    assert view == dict(question_id=qid, question_title='Boundary', version=0, note='', updated_at=None)


def test_save_journal_increments_version_and_survives_reload(setup):
    store, service, qid = make(setup)
    saved = service.save_journal(qid, dict(expected_version=0, note='  先拆规则再取值  \r\n第二行  '))
    assert saved['version'] == 1
    assert saved['note'] == '先拆规则再取值  \n第二行'
    assert service.journal(qid) == saved
    again = PracticeService(store, clock=lambda: datetime(2026, 12, 2, 13, tzinfo=timezone.utc))
    assert again.journal(qid)['note'] == '先拆规则再取值  \n第二行'


def test_journal_conflict_keeps_previous_note(setup):
    store, service, qid = make(setup)
    service.save_journal(qid, dict(expected_version=0, note='第一版'))
    with pytest.raises(ConflictError):
        service.save_journal(qid, dict(expected_version=0, note='过期客户端'))
    assert service.journal(qid)['note'] == '第一版'
    assert service.save_journal(qid, dict(expected_version=1, note='第二版'))['version'] == 2


@pytest.mark.parametrize('payload', [
    dict(expected_version=0, note='x' * 4001),
    dict(expected_version=-1, note='ok'),
    dict(expected_version=True, note='ok'),
    dict(expected_version=0, note=['not', 'text']),
    dict(expected_version=0),
    dict(expected_version=0, note='ok', extra='no'),
])
def test_journal_rejects_bad_payloads(setup, payload):
    store, service, qid = make(setup)
    with pytest.raises(ValueError):
        service.save_journal(qid, payload)
    assert service.journal(qid)['version'] == 0


def test_journal_accepts_4000_characters(setup):
    store, service, qid = make(setup)
    assert service.save_journal(qid, dict(expected_version=0, note='记' * 4000))['version'] == 1


def test_journal_does_not_touch_draft_submission_or_recommendations(setup):
    store, service, qid = make(setup)
    before = service.bootstrap()
    service.save_journal(qid, dict(expected_version=0, note='自己的思路'))
    after = service.bootstrap()
    assert [q['id'] for q in after['recommendations']] == [q['id'] for q in before['recommendations']]
    with store.connect() as db:
        assert db.execute('SELECT COUNT(*) FROM practice_drafts').fetchone()[0] == 0
        assert db.execute('SELECT COUNT(*) FROM practice_submissions').fetchone()[0] == 0


def test_unknown_question_is_missing_not_created(setup):
    store, service, qid = make(setup)
    with pytest.raises(KeyError):
        service.journal('missing-question')
    with pytest.raises(KeyError):
        service.save_journal('missing-question', dict(expected_version=0, note='x'))


def test_v1_extension_upgrades_additively(tmp_path):
    import sqlite3
    from back.app.db.study_schema import EXECUTIONS, SQLITE_DDL, _schema_hash
    from back.app.learning.study_mapping import preflight_mapping

    store = Store(tmp_path / 'legacy.db')
    upgrade(store)
    # Rebuild a genuine v1 study extension: drop the journal table and stamp the v1 ledger.
    with store.connect() as db:
        db.execute(f'DROP TABLE {EXECUTIONS}')
        db.execute(f'DROP TABLE {JOURNAL}')
        db.execute('UPDATE study_schema_migrations SET version=1,schema_hash=?', (_schema_hash(db, 'sqlite', TABLES_V1),))
        assert not journal_present(db, 'sqlite')
    upgrade(store)
    with store.connect() as db:
        assert journal_present(db, 'sqlite')
        assert db.execute('SELECT version FROM study_schema_migrations').fetchone()[0] == VERSION
        assert db.execute('SELECT COUNT(*) FROM knowledge_nodes').fetchone()[0] == 16
    service = PracticeService(store, clock=lambda: datetime(2026, 12, 2, 12, tzinfo=timezone.utc))
    qid = service.save_question(None, question())['id']
    assert service.save_journal(qid, dict(expected_version=0, note='升级后仍可写'))['version'] == 1
