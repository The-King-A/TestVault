"""Explicit study v1 extension. Import/validation never performs DDL or seeding.

Stop writers and verify a full backup before MySQL upgrade: DDL commits implicitly;
partial states are rejected, never automatically repaired or claimed rolled back.
"""
import hashlib
import re
import sqlite3
from pathlib import Path

TABLES_V1 = ('knowledge_teaching', 'knowledge_learning_records', 'knowledge_study_events',
             'practice_questions', 'practice_question_knowledge', 'practice_drafts',
             'practice_submissions', 'practice_daily_plans', 'study_catalog_links',
             'study_schema_migrations')
JOURNAL = 'practice_journals'
EXECUTIONS = 'case_executions'
TABLES = TABLES_V1 + (JOURNAL, EXECUTIONS)
VERSION = 3
_TABLES_BY_VERSION = {1: TABLES_V1, 2: TABLES_V1 + (JOURNAL,), 3: TABLES}
ADDITIONS = ((JOURNAL, 2), (EXECUTIONS, 3))
_BODY = 'body_json LONGTEXT NOT NULL CHECK (JSON_VALID(body_json))'
_VERSION = 'version BIGINT NOT NULL CHECK (version > 0)'
_KFK = 'FOREIGN KEY (knowledge_id) REFERENCES knowledge_nodes(id)'
_QFK = 'FOREIGN KEY (question_id) REFERENCES practice_questions(id)'
SQLITE_DDL = (
    f'CREATE TABLE knowledge_teaching (knowledge_id VARCHAR(300) NOT NULL PRIMARY KEY, {_VERSION}, {_BODY}, {_KFK})',
    f'CREATE TABLE knowledge_learning_records (knowledge_id VARCHAR(300) NOT NULL PRIMARY KEY, {_VERSION}, {_BODY}, {_KFK})',
    f'CREATE TABLE knowledge_study_events (knowledge_id VARCHAR(300) NOT NULL, study_date VARCHAR(10) NOT NULL, {_BODY}, PRIMARY KEY (knowledge_id, study_date), {_KFK})',
    f"CREATE TABLE practice_questions (id VARCHAR(300) NOT NULL PRIMARY KEY, {_VERSION}, status VARCHAR(32) NOT NULL CHECK (status IN ('draft','published','archived')), {_BODY})",
    f'CREATE TABLE practice_question_knowledge (question_id VARCHAR(300) NOT NULL, knowledge_id VARCHAR(300) NOT NULL, PRIMARY KEY (question_id, knowledge_id), {_QFK}, {_KFK})',
    f'CREATE TABLE practice_drafts (question_id VARCHAR(300) NOT NULL PRIMARY KEY, {_VERSION}, {_BODY}, {_QFK})',
    f'CREATE TABLE practice_submissions (id VARCHAR(300) NOT NULL PRIMARY KEY, question_id VARCHAR(300) NOT NULL, {_BODY}, {_QFK})',
    f'CREATE TABLE practice_daily_plans (date VARCHAR(10) NOT NULL PRIMARY KEY, {_VERSION}, {_BODY})',
    f'CREATE TABLE study_catalog_links (catalog_id VARCHAR(300) NOT NULL PRIMARY KEY, knowledge_id VARCHAR(300) NOT NULL, {_KFK})',
    'CREATE TABLE study_schema_migrations (version BIGINT NOT NULL PRIMARY KEY, schema_hash VARCHAR(64) NOT NULL)',
    f'CREATE TABLE practice_journals (question_id VARCHAR(300) NOT NULL PRIMARY KEY, {_VERSION}, {_BODY}, {_QFK})',
    "CREATE TABLE case_executions (id VARCHAR(300) NOT NULL PRIMARY KEY, case_id VARCHAR(300) NOT NULL,"
    " result VARCHAR(16) NOT NULL CHECK (result IN ('passed','failed','blocked')),"
    " executed_on VARCHAR(10) NOT NULL, created_at VARCHAR(32) NOT NULL,"
    f" {_BODY}, FOREIGN KEY (case_id) REFERENCES test_cases(id))",
)
MYSQL_DDL = tuple(ddl + ' ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_bin' for ddl in SQLITE_DDL)


def _dialect(dialect):
    if dialect not in ('sqlite', 'mysql'): raise ValueError('Unsupported study schema dialect')


def _names(db, dialect):
    _dialect(dialect)
    return {r[0] for r in db.execute('SELECT table_name FROM information_schema.tables WHERE table_schema=DATABASE()' if dialect == 'mysql' else "SELECT name FROM sqlite_master WHERE type='table'")}


def _ddl_for(dialect, tables):
    source = dict(zip(TABLES, MYSQL_DDL if dialect == 'mysql' else SQLITE_DDL))
    return [source[name] for name in tables]


def _ledger(db):
    try: rows = db.execute('SELECT version,schema_hash FROM study_schema_migrations').fetchall()
    except (sqlite3.DatabaseError, RuntimeError): return None
    return None if len(rows) != 1 else (rows[0][0], rows[0][1])


def _schema_hash(db, dialect, tables=TABLES):
    metadata = ''
    if dialect == 'mysql':
        from back.app.db.mysql import schema_fingerprint
        metadata = ':' + schema_fingerprint(db, tables)
    return hashlib.sha256(('\n'.join(_ddl_for(dialect, tables)) + metadata).encode()).hexdigest()


def journal_present(db, dialect):
    """True only when the v2 practice_journals table exists."""
    _dialect(dialect)
    return JOURNAL in _names(db, dialect)


def executions_present(db, dialect):
    _dialect(dialect)
    return EXECUTIONS in _names(db, dialect)


def extension_present(db, dialect):
    """Return False only when wholly absent; reject every partial or altered state."""
    found = _names(db, dialect).intersection(TABLES)
    if not found: return False
    ledger = _ledger(db)
    expected = _TABLES_BY_VERSION.get(ledger[0], TABLES) if ledger is not None else TABLES
    if found != set(expected): raise ValueError('Study extension partial/incompatible; manual recovery required')
    validate_extension(db, dialect)
    return True


def validate_extension(db, dialect):
    """Validate actual DDL plus the v1 ledger; read only, no automatic repairs."""
    _dialect(dialect)
    ledger = _ledger(db)
    if ledger is None or ledger[0] not in _TABLES_BY_VERSION:
        raise ValueError('Study extension ledger incompatible')
    version = ledger[0]
    tables = _TABLES_BY_VERSION[version]
    ddl_map = dict(zip(tables, _ddl_for(dialect, tables)))
    if dialect == 'sqlite':
        for table in tables:
            ddl = ddl_map[table]
            row = db.execute("SELECT sql FROM sqlite_master WHERE type='table' AND name=?", (table,)).fetchone()
            if not row or ' '.join(row[0].split()) != ' '.join(ddl.split()):
                raise ValueError('Study extension schema incompatible')
        placeholders = ','.join('?' for _ in tables)
        if db.execute(f"SELECT name FROM sqlite_master WHERE tbl_name IN ({placeholders}) AND (type='trigger' OR (type='index' AND sql IS NOT NULL))", tables).fetchall():
            raise ValueError('Study extension indexes/triggers incompatible')
    else:
        _validate_mysql_shape(db, tables)
    # MySQL hash includes columns, types, defaults, engines, collation, keys,
    # enforced checks, FK rules, generated expressions and triggers, all scoped
    # to extension tables. Base and learning ledgers are not rewritten.
    try: ledger = _ledger(db)
    except (sqlite3.DatabaseError, RuntimeError) as exc: raise ValueError('Study extension ledger incompatible') from exc
    if ledger is None or ledger[0] != version or ledger[1] != _schema_hash(db, dialect, tables):
        raise ValueError('Study extension version/schema_hash incompatible')


def _mysql_check_kind(value):
    """Recognize only canonical predicates and MySQL's quote serialization.

    SQL identifiers/keywords are case-insensitive; binary status literals are not.
    Match quote delimiters (plain or metadata-escaped) without rewriting content.
    """
    cores = {
        'version': r'(?i:`?version`?)\s*>\s*0',
        'json': r'(?i:json_valid)\s*\(\s*(?i:`?body_json`?)\s*\)',
        'status': r"(?i:`?status`?\s+in)\s*\(\s*(?i:_utf8mb4)?(?P<quote>\\?')draft(?P=quote)\s*,\s*(?i:_utf8mb4)?(?P=quote)published(?P=quote)\s*,\s*(?i:_utf8mb4)?(?P=quote)archived(?P=quote)\s*\)",
        'result': r"(?i:`?result`?\s+in)\s*\(\s*(?i:_utf8mb4)?(?P<quote>\\?')passed(?P=quote)\s*,\s*(?i:_utf8mb4)?(?P=quote)failed(?P=quote)\s*,\s*(?i:_utf8mb4)?(?P=quote)blocked(?P=quote)\s*\)",
    }
    for kind, core in cores.items():
        match = re.fullmatch(r'\s*(?P<outer>(?:\(\s*)*)' + core + r'(?P<end>(?:\s*\))*)\s*', value)
        if match and match['outer'].count('(') == match['end'].count(')'):
            return kind
    return None


def _validate_mysql_checks(rows, expected):
    actual = [(_mysql_check_kind(row[0]), row[1]) for row in rows]
    if any(kind is None or enforced != 'YES' for kind, enforced in actual) or sorted(kind for kind, _ in actual) != sorted(expected):
        raise ValueError('Study extension enforced checks incompatible')


def _validate_mysql_shape(db, tables=TABLES):
    """Check canonical shape independently of stored ledger metadata."""
    for table, ddl in zip(tables, _ddl_for('mysql', tables)):
        definitions = re.findall(r'(?:\(|, )([a-z_]+) (VARCHAR\(\d+\)|BIGINT|LONGTEXT) NOT NULL', ddl)
        expected = [(name, kind.lower(), 'NO', None, '', None if kind == 'BIGINT' else 'utf8mb4_0900_bin', '') for name, kind in definitions]
        rows = db.execute('SELECT column_name,column_type,is_nullable,column_default,extra,collation_name,generation_expression FROM information_schema.columns WHERE table_schema=DATABASE() AND table_name=? ORDER BY ordinal_position', (table,)).fetchall()
        if [tuple(r.values()) for r in rows] != expected:
            raise ValueError('Study extension columns/types incompatible')
        meta = db.execute('SELECT engine,table_collation FROM information_schema.tables WHERE table_schema=DATABASE() AND table_name=?', (table,)).fetchone()
        if not meta or tuple(meta.values()) != ('InnoDB', 'utf8mb4_0900_bin'):
            raise ValueError('Study extension engine/collation incompatible')
        composite = re.search(r'PRIMARY KEY \(([^)]+)\)', ddl)
        primary = composite[1].split(', ') if composite else [definitions[0][0]]
        keys = db.execute("SELECT column_name FROM information_schema.key_column_usage WHERE table_schema=DATABASE() AND table_name=? AND constraint_name='PRIMARY' ORDER BY ordinal_position", (table,)).fetchall()
        if [row[0] for row in keys] != primary:
            raise ValueError('Study extension primary key incompatible')
        expected_fks = sorted(re.findall(r'FOREIGN KEY \((\w+)\) REFERENCES (\w+)\((\w+)\)', ddl))
        fks = db.execute('SELECT column_name,referenced_table_name,referenced_column_name FROM information_schema.key_column_usage WHERE table_schema=DATABASE() AND table_name=? AND referenced_table_name IS NOT NULL', (table,)).fetchall()
        if sorted(tuple(r.values()) for r in fks) != expected_fks:
            raise ValueError('Study extension foreign keys incompatible')
        indexes = db.execute('SELECT index_name,seq_in_index,column_name,non_unique,sub_part FROM information_schema.statistics WHERE table_schema=DATABASE() AND table_name=? ORDER BY index_name,seq_in_index', (table,)).fetchall()
        secondary = [tuple(r.values()) for r in indexes if r[0] != 'PRIMARY']
        needed = {column for column,_,_ in expected_fks if column != primary[0]}
        if len(secondary) != len(needed) or {r[2] for r in secondary} != needed or any(r[1] != 1 or r[3] != 1 or r[4] is not None for r in secondary):
            raise ValueError('Study extension secondary indexes incompatible')
        checks = db.execute("SELECT c.check_clause,t.enforced FROM information_schema.check_constraints c JOIN information_schema.table_constraints t ON c.constraint_schema=t.constraint_schema AND c.constraint_name=t.constraint_name WHERE t.constraint_schema=DATABASE() AND t.table_name=? AND t.constraint_type='CHECK'", (table,)).fetchall()
        clauses = []
        if 'version > 0' in ddl: clauses.append('version')
        if 'JSON_VALID' in ddl: clauses.append('json')
        if table == 'practice_questions': clauses.append('status')
        if table == 'case_executions': clauses.append('result')
        _validate_mysql_checks(checks, clauses)
        rules = db.execute('SELECT update_rule,delete_rule FROM information_schema.referential_constraints WHERE constraint_schema=DATABASE() AND table_name=?', (table,)).fetchall()
        if len(rules) != len(expected_fks) or any(r[0] not in ('NO ACTION','RESTRICT') or r[1] not in ('NO ACTION','RESTRICT') for r in rules):
            raise ValueError('Study extension FK rules incompatible')
    placeholders = ','.join('?' for _ in tables)
    if db.execute(f'SELECT trigger_name FROM information_schema.triggers WHERE trigger_schema=DATABASE() AND event_object_table IN ({placeholders})', tables).fetchall():
        raise ValueError('Study extension triggers incompatible')


def _validate_sqlite_base(db):
    from back.app.db.migrations.runner import _schema, _indexes
    sql = Path(__file__).with_name('migrations').joinpath('schema.sql').read_text(encoding='utf-8')
    # Build canonical metadata only in memory; never open another persistent DB.
    reference = sqlite3.connect(':memory:'); reference.row_factory = sqlite3.Row
    try:
        _schema(reference, sql); _indexes(reference)
        expected = {r['name']: tuple(r) for r in reference.execute("SELECT type,name,tbl_name,sql FROM sqlite_master WHERE name NOT LIKE 'sqlite_%'")}
        names = {r[0] for r in reference.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        actual = {r['name']: tuple(r) for r in db.execute("SELECT type,name,tbl_name,sql FROM sqlite_master WHERE name NOT LIKE 'sqlite_%'") if r['tbl_name'] in names}
        if actual != expected: raise ValueError('Base SQLite schema incompatible')
    finally: reference.close()
    ledger = db.execute('SELECT version,checksum FROM schema_migrations').fetchall()
    if len(ledger) != 1 or ledger[0][0] != 1 or ledger[0][1] != hashlib.sha256(sql.encode()).hexdigest():
        raise ValueError('Base SQLite version/checksum incompatible')
    return names


def validate_schema(db, dialect):
    """Read-only complete base + independently optional learning/study validation."""
    _dialect(dialect)
    if dialect == 'mysql':
        from back.app.db.mysql import validate_schema as validate_mysql
        validate_mysql(db)
        return
    from back.app.db.learning_schema import TABLES as learning_tables, extension_present as learning_present
    from back.app.db.eval_schema import TABLES as eval_tables
    base = _validate_sqlite_base(db)
    names = _names(db, dialect)
    if names - base - set(learning_tables) - set(eval_tables) - set(TABLES) - {'records'}:
        raise ValueError('SQLite schema tables incompatible')
    learning_present(db, dialect)
    extension_present(db, dialect)


def _apply(db, dialect):
    validate_schema(db, dialect)
    if extension_present(db, dialect):
        _upgrade_ledger(db, dialect)
        return
    from back.app.learning.study_mapping import preflight_mapping, initialize_catalog
    catalog = preflight_mapping(db)
    for ddl in _ddl_for(dialect, TABLES): db.execute(ddl)
    initialize_catalog(db, catalog)
    db.execute('INSERT INTO study_schema_migrations VALUES (?,?)', (VERSION, _schema_hash(db, dialect)))
    validate_extension(db, dialect)


def _upgrade_ledger(db, dialect):
    """Additive upgrade: create the tables introduced after the ledger version.

    Existing rows are never rewritten; a v1 or v2 database keeps every record and
    only gains the new tables before the ledger is bumped to the current version.
    """
    ledger = _ledger(db)
    if ledger is None: raise ValueError('Study extension ledger incompatible')
    if ledger[0] == VERSION: return
    if ledger[0] not in _TABLES_BY_VERSION: raise ValueError('Study extension version incompatible')
    seen = _names(db, dialect)
    for table, added in ADDITIONS:
        if added <= ledger[0] or table in seen: continue
        for ddl in _ddl_for(dialect, (table,)): db.execute(ddl)
    changed = db.execute('UPDATE study_schema_migrations SET version=?,schema_hash=? WHERE version=?',
                         (VERSION, _schema_hash(db, dialect), ledger[0])).rowcount
    if changed != 1: raise ValueError('Study extension ledger incompatible')
    validate_extension(db, dialect)


def upgrade(store):
    """Explicit upgrade of a supplied Store; never constructs a default Store."""
    if store.dialect.name == 'sqlite': return upgrade_sqlite(store)
    if store.dialect.name != 'mysql': raise ValueError('Unsupported study schema dialect')
    with store.connect() as db: _upgrade_mysql_connection(db)


def upgrade_sqlite(store):
    """Explicit transactional upgrade for disposable SQLite test/teaching paths."""
    if store.dialect.name != 'sqlite': raise ValueError('SQLite test store required')
    with store.connect() as db:
        store.dialect.begin(db, write=True)
        _apply(db, 'sqlite')


def _upgrade_mysql_connection(db):
    # Same lock as base initialization: extension upgrades cannot race base init.
    lock = 'ai_test_revelution_schema_init'
    if db.execute('SELECT GET_LOCK(?,30)', (lock,)).fetchone()[0] != 1:
        raise RuntimeError('Study upgrade lock unavailable')
    try:
        _apply(db, 'mysql')
        db.raw.commit()
    finally: db.execute('SELECT RELEASE_LOCK(?)', (lock,))


def upgrade_mysql(config):
    """Explicit MySQL upgrade; caller must stop writers and retain tested backup."""
    from back.app.db.mysql import MySQLDatabase
    with MySQLDatabase(config).connect() as db: _upgrade_mysql_connection(db)
