"""The eval extension must not make the base or study validation refuse to start.

Both validators historically allowlisted only the learning and study tables, so
installing the eval extension made `study_schema.upgrade()` raise
"SQLite schema tables incompatible" on an otherwise healthy database.
"""
import pytest

from back.app.db import eval_schema
from back.app.db.repositories.store import Store
from back.app.db.study_schema import upgrade as upgrade_study, validate_schema


@pytest.fixture()
def store(tmp_path):
    created = Store(tmp_path / 'coexist.db')
    upgrade_study(created)
    return created


def _install_eval(store):
    with store.connect() as db:
        store.dialect.begin(db, write=True)
        return eval_schema.upgrade(db, store.dialect.name)


def test_eval_tables_do_not_break_study_validation(store):
    _install_eval(store)
    with store.connect() as db:
        validate_schema(db, 'sqlite')


def test_study_upgrade_is_idempotent_after_eval_upgrade(store):
    _install_eval(store)
    upgrade_study(store)
    with store.connect() as db:
        names = {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    assert set(eval_schema.TABLES) <= names
    assert 'practice_journals' in names


def test_eval_upgrade_is_idempotent(store):
    first = _install_eval(store)
    second = _install_eval(store)
    assert first['created'] == len(eval_schema.TABLES)
    assert second['created'] == 0
    assert second['version'] == eval_schema.VERSION
