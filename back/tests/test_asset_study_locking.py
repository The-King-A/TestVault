"""Offline lock-order contract; real AssetService writes on disposable SQLite.

SQLite cannot reproduce InnoDB row locks. This adapter records the MySQL SQL
milestones and removes only transaction/locking syntax to exercise real writes.
Live concurrency belongs to the separate opt-in MySQL integration suite.
"""
from contextlib import contextmanager

import pytest

from back.app.db.dialects import MySQLDialect
from back.app.db.repositories.store import Store
from back.app.services.assets import AssetService, ConflictError

CANONICAL = 'SELECT id FROM knowledge_nodes ORDER BY id FOR UPDATE'


class LockResult:
    def __init__(self, result, events):
        self.result, self.events = result, events

    def fetchall(self):
        rows = self.result.fetchall()
        self.events.append(('canonical_consumed', tuple(row[0] for row in rows)))
        return rows


class RecordingConnection:
    def __init__(self, db, events):
        self.db, self.events = db, events

    def execute(self, sql, args=()):
        self.events.append(('sql', sql, args))
        translated = 'BEGIN IMMEDIATE' if sql == 'START TRANSACTION' else sql.removesuffix(' FOR UPDATE')
        result = self.db.execute(translated, args)
        return LockResult(result, self.events) if sql == CANONICAL else result


class LockStore:
    dialect = MySQLDialect()

    def __init__(self, sqlite_store):
        self.sqlite_store = sqlite_store
        self.events = []

    @contextmanager
    def connect(self):
        with self.sqlite_store.connect() as db:
            yield RecordingConnection(db, self.events)


@pytest.fixture
def locked(tmp_path):
    # Base schema only: this lock protocol must not require study extension.
    raw = Store(tmp_path / 'lock-contract.db')
    store = LockStore(raw)
    return AssetService(store), store, AssetService(raw)


def assert_prelock(events, owner=None):
    canonical = next((i for i, e in enumerate(events) if e[:2] == ('sql', CANONICAL)), None)
    assert canonical is not None, 'knowledge writer must acquire canonical ID order before any source lock/FK write'
    consumed = next(i for i, e in enumerate(events) if e[0] == 'canonical_consumed')
    assert canonical < consumed
    assert list(events[consumed][1]) == sorted(events[consumed][1])
    mutation = next(i for i, e in enumerate(events) if e[0] == 'sql' and e[1].startswith(('INSERT ', 'UPDATE ', 'DELETE ')))
    assert consumed < mutation, 'canonical lock result must be fully consumed before mutation'
    if owner:
        owner_lock = next(i for i, e in enumerate(events) if e[0] == 'sql' and e[1] == 'SELECT id FROM knowledge_nodes WHERE id=? FOR UPDATE' and e[2] == (owner,))
        assert consumed < owner_lock < mutation
    assert not any('study_schema_migrations' in e[1] for e in events if e[0] == 'sql')


def test_knowledge_update_locks_canonical_before_source_and_relation_fk(locked):
    service, store, raw = locked
    old = raw.get('knowledge', 'K03')
    edited = service.update('knowledge', 'K03', {'expected_version': old['version'], 'title': 'Changed', 'related_ids': ['K01']})
    assert edited['version'] == old['version'] + 1
    assert edited['related_ids'] == ['K01']
    assert_prelock(store.events, 'K03')


def test_knowledge_create_prelocks_before_insert_without_extension(locked):
    service, store, raw = locked
    document = raw.create('documents', {'title': 'Spec', 'content': 'Rules'})
    clause = raw.create('clauses', {'document_id': document['id'], 'clause_number': '1', 'title': 'Rule', 'content': 'Content'})
    created = service.create('knowledge', {'title': 'New', 'summary': 'Summary', 'related_ids': ['K01'], 'clause_ids': [clause['id']]})
    assert created['version'] == 1
    assert_prelock(store.events)


def test_stale_cas_still_rejects_without_mutation(locked):
    service, store, raw = locked
    old = raw.get('knowledge', 'K03')
    raw.update('knowledge', 'K03', {'expected_version': old['version'], 'title': 'Winner'})
    with pytest.raises(ConflictError):
        service.update('knowledge', 'K03', {'expected_version': old['version'], 'title': 'Loser'})
    assert any(e[0] == 'canonical_consumed' for e in store.events), 'stale writers must also obey canonical order'
    assert not any(e[0] == 'sql' and e[1].startswith(('UPDATE ', 'INSERT ', 'DELETE ')) for e in store.events)
    assert raw.get('knowledge', 'K03')['title'] == 'Winner'


def test_invalid_reference_rolls_back_after_prelock(locked):
    service, store, raw = locked
    old = raw.get('knowledge', 'K03')
    before = raw.revisions('knowledge', 'K03')
    with pytest.raises(ValueError):
        service.update('knowledge', 'K03', {'expected_version': old['version'], 'title': 'Discarded', 'related_ids': ['missing']})
    assert_prelock(store.events, 'K03')
    assert raw.get('knowledge', 'K03') == old
    assert raw.revisions('knowledge', 'K03') == before


def test_other_asset_writers_do_not_acquire_canonical_lock(locked):
    service, store, raw = locked
    doc = service.create('documents', {'title': 'Spec', 'content': 'Rules'})
    service.update('documents', doc['id'], {'expected_version': 1, 'title': 'Edited'})
    assert not any(e[:2] == ('sql', CANONICAL) for e in store.events)


def test_sqlite_writers_do_not_emit_mysql_lock_sql(tmp_path):
    store = Store(tmp_path / 'plain.db')
    statements = []
    original = store.connect

    @contextmanager
    def traced():
        with original() as db:
            db.set_trace_callback(statements.append)
            yield db

    store.connect = traced
    service = AssetService(store)
    created = service.create('knowledge', {'title': 'New', 'summary': 'Summary', 'related_ids': ['K01']})
    service.update('knowledge', created['id'], {'expected_version': 1, 'status': 'archived'})
    assert not any('FOR UPDATE' in sql or sql == CANONICAL for sql in statements)
