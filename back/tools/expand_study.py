"""Explicit content-only expansion of an already upgraded study database.

Stop writers and retain a tested backup before operator-authorized execution.
Uses only existing process MYSQL_* configuration; never reads .env, executes
DDL, upgrades schema, or runs during normal application startup.
"""
import argparse
import sqlite3
from contextlib import contextmanager
from types import SimpleNamespace

from back.app.db.study_schema import extension_present
from back.app.learning.study_mapping import (
    initialize_catalog, preflight_mapping, validate_catalog_links,
)
from back.app.learning.practice_library import seed_library_questions


class _TransactionDialect:
    """Let existing seed helpers join the caller's already open transaction."""
    def __init__(self, dialect):
        self.name = dialect.name

    def begin(self, db, write=False):
        # expand_study owns BEGIN and the outer connection owns commit/rollback.
        pass


class _TransactionStore:
    def __init__(self, db, dialect):
        self.db = db
        self.dialect = _TransactionDialect(dialect)

    @contextmanager
    def connect(self):
        yield self.db


def expand_study(store) -> dict:
    """Validate identities/links, then fill absent teaching, links and L01..L10.

    Exactly one caller-owned connection/transaction; existing content and ledger
    rows remain untouched. All validation precedes writes. Any seed failure
    propagates through the connection boundary and rolls the whole expansion back.
    """
    dialect = store.dialect.name
    if dialect not in ('sqlite', 'mysql'):
        raise ValueError('Unsupported study expansion dialect')
    with store.connect() as db:
        store.dialect.begin(db, write=True)
        if dialect == 'mysql':
            # Serialize BEFORE validation's ordinary ledger read establishes a
            # REPEATABLE READ snapshot. Locking reads use current committed data.
            # Missing/partial ledger fails closed; do not hide storage failures.
            db.execute('SELECT version FROM study_schema_migrations WHERE version=1 FOR UPDATE').fetchone()
        if not extension_present(db, dialect):
            raise ValueError('Study extension upgrade required before content expansion')
        if dialect == 'mysql':
            # Match PracticeService lock order; serialize seeds and asset writers.
            db.execute('SELECT id FROM knowledge_nodes ORDER BY id FOR UPDATE').fetchall()
            db.execute('SELECT catalog_id FROM study_catalog_links ORDER BY catalog_id FOR UPDATE').fetchall()
        catalog = preflight_mapping(db)
        validate_catalog_links(db)
        before = {table: db.execute('SELECT COUNT(*) FROM '+table).fetchone()[0]
                  for table in ('study_catalog_links', 'knowledge_teaching')}
        initialize_catalog(db, catalog)
        questions = seed_library_questions(_TransactionStore(db, store.dialect))
        return {
            'links': db.execute('SELECT COUNT(*) FROM study_catalog_links').fetchone()[0] - before['study_catalog_links'],
            'teaching': db.execute('SELECT COUNT(*) FROM knowledge_teaching').fetchone()[0] - before['knowledge_teaching'],
            'questions': questions,
        }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.parse_args()
    try:
        from back.app.db.dialects import MySQLDialect
        from back.app.db.mysql import MySQLConfig, MySQLDatabase
        database = MySQLDatabase(MySQLConfig.from_env())
        result = expand_study(SimpleNamespace(dialect=MySQLDialect(), connect=database.connect))
    except (ValueError, RuntimeError, sqlite3.DatabaseError):
        parser.exit(1, 'Study content expansion refused/failed; inspect schema, mappings and tested backup before retry\n')
    print('Study content expansion completed: links={links}, teaching={teaching}, questions={questions}'.format(**result))


if __name__ == '__main__':
    main()
