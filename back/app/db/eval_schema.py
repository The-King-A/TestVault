"""Isolated, explicit schema for AI generation/judging evidence.

No startup DDL: run ``python -m back.tools.upgrade_eval`` once per database.
Version 2 adds ``eval_executions`` (case execution evidence); an existing
version-1 database is upgraded in place without touching stored rows.
"""
import hashlib

TABLES_V1 = ('eval_runs', 'eval_judgements', 'eval_suggestions', 'eval_schema_migrations')
EXECUTIONS = 'eval_executions'
TABLES = TABLES_V1 + (EXECUTIONS,)
VERSION = 2

_MYSQL_RUNS = "CREATE TABLE eval_runs (id VARCHAR(64) NOT NULL PRIMARY KEY, scope_kind VARCHAR(20) NOT NULL, scope_id VARCHAR(300) NOT NULL, scope_title VARCHAR(300) NOT NULL, mode VARCHAR(10) NOT NULL, generator_slot VARCHAR(40) NOT NULL, generator_model VARCHAR(200) NOT NULL, status VARCHAR(20) NOT NULL, context_json LONGTEXT NOT NULL, prompt_text LONGTEXT NOT NULL, prompt_hash VARCHAR(64) NOT NULL, cases_json LONGTEXT NOT NULL, error LONGTEXT NULL, notice LONGTEXT NOT NULL, duration_ms BIGINT NOT NULL DEFAULT 0, created_at VARCHAR(40) NOT NULL, updated_at VARCHAR(40) NOT NULL) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_bin"
_MYSQL_JUDGEMENTS = "CREATE TABLE eval_judgements (id VARCHAR(64) NOT NULL PRIMARY KEY, run_id VARCHAR(64) NOT NULL, judge_slot VARCHAR(40) NOT NULL, judge_model VARCHAR(200) NOT NULL, status VARCHAR(20) NOT NULL, prompt_hash VARCHAR(64) NOT NULL, verdict_json LONGTEXT NULL, error LONGTEXT NULL, duration_ms BIGINT NOT NULL DEFAULT 0, created_at VARCHAR(40) NOT NULL, CONSTRAINT eval_judgements_run FOREIGN KEY (run_id) REFERENCES eval_runs(id)) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_bin"
_MYSQL_SUGGESTIONS = "CREATE TABLE eval_suggestions (id VARCHAR(64) NOT NULL PRIMARY KEY, run_id VARCHAR(64) NOT NULL, case_index INT NOT NULL, status VARCHAR(20) NOT NULL, body_json LONGTEXT NOT NULL, created_at VARCHAR(40) NOT NULL, decided_at VARCHAR(40) NULL, decision_note LONGTEXT NOT NULL, CONSTRAINT eval_suggestions_run FOREIGN KEY (run_id) REFERENCES eval_runs(id)) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_bin"
_MYSQL_LEDGER = "CREATE TABLE eval_schema_migrations (version BIGINT NOT NULL PRIMARY KEY, checksum VARCHAR(64) NOT NULL) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_bin"
_MYSQL_EXECUTIONS = "CREATE TABLE eval_executions (id VARCHAR(64) NOT NULL PRIMARY KEY, batch_id VARCHAR(64) NOT NULL, run_id VARCHAR(64) NOT NULL, case_index INT NOT NULL, method VARCHAR(10) NOT NULL, path VARCHAR(2000) NOT NULL, base_url VARCHAR(500) NOT NULL, status VARCHAR(20) NOT NULL, http_status INT NULL, duration_ms BIGINT NOT NULL DEFAULT 0, expect_json LONGTEXT NOT NULL, actual_json LONGTEXT NOT NULL, error LONGTEXT NULL, created_at VARCHAR(40) NOT NULL, CONSTRAINT eval_executions_run FOREIGN KEY (run_id) REFERENCES eval_runs(id)) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_bin"

_SQLITE_RUNS = 'CREATE TABLE eval_runs (id TEXT NOT NULL PRIMARY KEY, scope_kind TEXT NOT NULL, scope_id TEXT NOT NULL, scope_title TEXT NOT NULL, mode TEXT NOT NULL, generator_slot TEXT NOT NULL, generator_model TEXT NOT NULL, status TEXT NOT NULL, context_json TEXT NOT NULL, prompt_text TEXT NOT NULL, prompt_hash TEXT NOT NULL, cases_json TEXT NOT NULL, error TEXT, notice TEXT NOT NULL, duration_ms INTEGER NOT NULL DEFAULT 0, created_at TEXT NOT NULL, updated_at TEXT NOT NULL)'
_SQLITE_JUDGEMENTS = 'CREATE TABLE eval_judgements (id TEXT NOT NULL PRIMARY KEY, run_id TEXT NOT NULL REFERENCES eval_runs(id), judge_slot TEXT NOT NULL, judge_model TEXT NOT NULL, status TEXT NOT NULL, prompt_hash TEXT NOT NULL, verdict_json TEXT, error TEXT, duration_ms INTEGER NOT NULL DEFAULT 0, created_at TEXT NOT NULL)'
_SQLITE_SUGGESTIONS = 'CREATE TABLE eval_suggestions (id TEXT NOT NULL PRIMARY KEY, run_id TEXT NOT NULL REFERENCES eval_runs(id), case_index INTEGER NOT NULL, status TEXT NOT NULL, body_json TEXT NOT NULL, created_at TEXT NOT NULL, decided_at TEXT, decision_note TEXT NOT NULL)'
_SQLITE_LEDGER = 'CREATE TABLE eval_schema_migrations (version INTEGER NOT NULL PRIMARY KEY, checksum TEXT NOT NULL)'
_SQLITE_EXECUTIONS = 'CREATE TABLE eval_executions (id TEXT NOT NULL PRIMARY KEY, batch_id TEXT NOT NULL, run_id TEXT NOT NULL REFERENCES eval_runs(id), case_index INTEGER NOT NULL, method TEXT NOT NULL, path TEXT NOT NULL, base_url TEXT NOT NULL, status TEXT NOT NULL, http_status INTEGER, duration_ms INTEGER NOT NULL DEFAULT 0, expect_json TEXT NOT NULL, actual_json TEXT NOT NULL, error TEXT, created_at TEXT NOT NULL)'

MYSQL_DDL = (_MYSQL_RUNS, _MYSQL_JUDGEMENTS, _MYSQL_SUGGESTIONS, _MYSQL_LEDGER, _MYSQL_EXECUTIONS)
SQLITE_DDL = (_SQLITE_RUNS, _SQLITE_JUDGEMENTS, _SQLITE_SUGGESTIONS, _SQLITE_LEDGER, _SQLITE_EXECUTIONS)
INDEXES = (
    'CREATE INDEX eval_judgements_run ON eval_judgements(run_id)',
    'CREATE INDEX eval_runs_status ON eval_runs(status, created_at)',
    'CREATE UNIQUE INDEX eval_suggestions_pending ON eval_suggestions(run_id, case_index, status)',
    'CREATE INDEX eval_executions_batch ON eval_executions(batch_id, case_index)',
)


def _ddl(dialect):
    return MYSQL_DDL if dialect == 'mysql' else SQLITE_DDL


def checksum(dialect):
    return hashlib.sha256('\n'.join(_ddl(dialect)).encode()).hexdigest()


def _table_names(db, dialect):
    query = ('SELECT table_name FROM information_schema.tables WHERE table_schema=DATABASE()' if dialect == 'mysql'
             else "SELECT name FROM sqlite_master WHERE type='table'")
    return {row[0].lower() for row in db.execute(query)}


def _ledger(db, dialect):
    """Highest recorded version, or None when the ledger table is absent."""
    if 'eval_schema_migrations' not in _table_names(db, dialect):
        return None
    try:
        row = db.execute('SELECT version FROM eval_schema_migrations ORDER BY version DESC LIMIT 1').fetchone()
    except Exception:
        return None
    return int(row[0]) if row else None


def _expected_tables(db, dialect):
    return TABLES_V1 if (_ledger(db, dialect) or 1) < 2 else TABLES


def extension_present(db, dialect):
    found = _table_names(db, dialect).intersection(TABLES)
    if not found:
        return False
    expected = set(_expected_tables(db, dialect))
    if found != expected:
        raise ValueError('评测扩展表不完整；请先用备份恢复，再重新执行升级')
    validate_extension(db, dialect)
    return True


def validate_extension(db, dialect):
    if dialect == 'sqlite':
        for table, ddl in zip(_expected_tables(db, dialect), _ddl(dialect)):
            row = db.execute("SELECT sql FROM sqlite_master WHERE type='table' AND name=?", (table,)).fetchone()
            if not row or ' '.join(row[0].split()) != ' '.join(ddl.split()):
                raise ValueError('评测扩展表结构与预期不一致；请用备份恢复后重新升级')
        return
    for table in _expected_tables(db, dialect):
        if not db.execute('SELECT 1 FROM information_schema.tables WHERE table_schema=DATABASE() AND table_name=?', (table,)).fetchone():
            raise ValueError('评测扩展表不完整；请用备份恢复后重新升级')


def _upgrade_ledger(db, dialect):
    """Incremental v1 -> v2: add the executions table, then record the new version."""
    names = _table_names(db, dialect)
    created = 0
    for table, ddl in zip(TABLES, _ddl(dialect)):
        if table.lower() in names:
            continue
        db.execute(ddl)
        created += 1
    for statement in INDEXES:
        try:
            db.execute(statement)
        except Exception as error:  # index already exists on a re-run
            if 'exist' not in str(error).lower():
                raise
    db.execute('DELETE FROM eval_schema_migrations WHERE version=?', (VERSION,))
    db.execute('INSERT INTO eval_schema_migrations(version, checksum) VALUES (?,?)', (VERSION, checksum(dialect)))
    validate_extension(db, dialect)
    return {'created': created, 'version': VERSION, 'checksum': checksum(dialect)}


def upgrade(db, dialect):
    """Create missing tables and record the ledger row. Safe to re-run."""
    if extension_present(db, dialect):
        if (_ledger(db, dialect) or 1) >= VERSION:
            return {'created': 0, 'version': VERSION, 'checksum': checksum(dialect)}
        return _upgrade_ledger(db, dialect)
    names = _table_names(db, dialect)
    created = 0
    for table, ddl in zip(TABLES, _ddl(dialect)):
        if table.lower() in names:
            continue
        db.execute(ddl)
        created += 1
    for statement in INDEXES:
        try:
            db.execute(statement)
        except Exception as error:  # index already exists on a re-run
            if 'exist' not in str(error).lower():
                raise
    db.execute('DELETE FROM eval_schema_migrations WHERE version=?', (VERSION,))
    db.execute('INSERT INTO eval_schema_migrations(version, checksum) VALUES (?,?)', (VERSION, checksum(dialect)))
    validate_extension(db, dialect)
    return {'created': created, 'version': VERSION, 'checksum': checksum(dialect)}
