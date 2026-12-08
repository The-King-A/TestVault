"""Explicit, isolated learning extension. No startup DDL or base-ledger rewrite."""
import hashlib
import re

TABLES = ('learning_progress', 'learning_plans', 'learning_schema_migrations')
MYSQL_DDL = (
    "CREATE TABLE learning_progress (task_id VARCHAR(300) NOT NULL PRIMARY KEY, version BIGINT NOT NULL, body_json LONGTEXT NOT NULL, CONSTRAINT learning_progress_version CHECK (version > 0)) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_bin",
    "CREATE TABLE learning_plans (date VARCHAR(10) NOT NULL PRIMARY KEY, version BIGINT NOT NULL, body_json LONGTEXT NOT NULL, CONSTRAINT learning_plans_version CHECK (version > 0)) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_bin",
    "CREATE TABLE learning_schema_migrations (version BIGINT NOT NULL PRIMARY KEY, checksum VARCHAR(64) NOT NULL) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_bin",
)
SQLITE_DDL = (
    'CREATE TABLE learning_progress (task_id VARCHAR(300) NOT NULL PRIMARY KEY, version BIGINT NOT NULL CHECK (version > 0), body_json LONGTEXT NOT NULL)',
    'CREATE TABLE learning_plans (date VARCHAR(10) NOT NULL PRIMARY KEY, version BIGINT NOT NULL CHECK (version > 0), body_json LONGTEXT NOT NULL)',
    'CREATE TABLE learning_schema_migrations (version BIGINT NOT NULL PRIMARY KEY, checksum VARCHAR(64) NOT NULL)',
)


def _checksum(dialect):
    return hashlib.sha256('\n'.join(MYSQL_DDL if dialect == 'mysql' else SQLITE_DDL).encode()).hexdigest()


def extension_present(db, dialect):
    query = ('SELECT table_name FROM information_schema.tables WHERE table_schema=DATABASE()' if dialect == 'mysql'
             else "SELECT name FROM sqlite_master WHERE type='table'")
    names = {r[0] for r in db.execute(query)}
    found = names.intersection(TABLES)
    if found and found != set(TABLES):
        raise ValueError('Learning extension partial/incompatible; manual recovery required')
    if not found:
        return False
    validate_extension(db, dialect)
    return True


def validate_extension(db, dialect):
    if dialect == 'sqlite':
        for table, ddl in zip(TABLES, SQLITE_DDL):
            row = db.execute("SELECT sql FROM sqlite_master WHERE type='table' AND name=?", (table,)).fetchone()
            if not row or ' '.join(row[0].split()) != ' '.join(ddl.split()):
                raise ValueError('Learning extension schema incompatible')
        extras = db.execute("SELECT name FROM sqlite_master WHERE type='trigger' AND tbl_name IN (?,?,?)", TABLES).fetchall()
        if extras: raise ValueError('Learning extension triggers incompatible')
    else:
        for table, key, keytype in ((TABLES[0], 'task_id', 'varchar(300)'), (TABLES[1], 'date', 'varchar(10)'), (TABLES[2], 'version', 'bigint')):
            rows = db.execute('SELECT column_name,column_type,is_nullable,column_default,extra,collation_name,generation_expression FROM information_schema.columns WHERE table_schema=DATABASE() AND table_name=? ORDER BY ordinal_position', (table,)).fetchall()
            expected = [(key, keytype, 'NO', None, '', None if keytype == 'bigint' else 'utf8mb4_0900_bin', '')]
            if table == TABLES[2]: expected += [('checksum', 'varchar(64)', 'NO', None, '', 'utf8mb4_0900_bin', '')]
            else: expected += [('version', 'bigint', 'NO', None, '', None, ''), ('body_json', 'longtext', 'NO', None, '', 'utf8mb4_0900_bin', '')]
            if [tuple(r.values()) for r in rows] != expected: raise ValueError('Learning extension columns/types incompatible')
            meta = db.execute('SELECT engine,table_collation FROM information_schema.tables WHERE table_schema=DATABASE() AND table_name=?', (table,)).fetchone()
            if not meta or tuple(meta.values()) != ('InnoDB', 'utf8mb4_0900_bin'): raise ValueError('Learning extension engine/collation incompatible')
            indexes = db.execute('SELECT index_name,seq_in_index,column_name,non_unique,sub_part FROM information_schema.statistics WHERE table_schema=DATABASE() AND table_name=? ORDER BY index_name,seq_in_index', (table,)).fetchall()
            if [tuple(r.values()) for r in indexes] != [('PRIMARY', 1, key, 0, None)]: raise ValueError('Learning extension indexes incompatible')
            constraints = db.execute('SELECT constraint_name,constraint_type,enforced FROM information_schema.table_constraints WHERE constraint_schema=DATABASE() AND table_name=? ORDER BY constraint_name', (table,)).fetchall()
            expected_constraints = [('PRIMARY', 'PRIMARY KEY', 'YES')]
            if table != TABLES[2]: expected_constraints.append((table+'_version', 'CHECK', 'YES'))
            if sorted(tuple(r.values()) for r in constraints) != sorted(expected_constraints): raise ValueError('Learning extension constraints incompatible')
            if table != TABLES[2]:
                checks = db.execute('SELECT check_clause FROM information_schema.check_constraints WHERE constraint_schema=DATABASE() AND constraint_name=?', (table+'_version',)).fetchall()
                if len(checks) != 1 or re.sub(r'[`()\s]', '', checks[0][0]).lower() != 'version>0': raise ValueError('Learning extension version check incompatible')
        if db.execute('SELECT trigger_name FROM information_schema.triggers WHERE trigger_schema=DATABASE() AND event_object_table IN (?,?,?)', TABLES).fetchall():
            raise ValueError('Learning extension triggers incompatible')
    ledger = db.execute('SELECT version,checksum FROM learning_schema_migrations').fetchall()
    if len(ledger) != 1 or ledger[0][0] != 1 or ledger[0][1] != _checksum(dialect):
        raise ValueError('Learning extension version/checksum incompatible')


def upgrade_sqlite(store):
    """Only call explicitly for disposable teaching/test SQLite, never formal data."""
    if store.dialect.name != 'sqlite': raise ValueError('SQLite test store required')
    with store.connect() as db:
        store.dialect.begin(db, write=True)
        if extension_present(db, 'sqlite'): return
        for ddl in SQLITE_DDL: db.execute(ddl)
        db.execute('INSERT INTO learning_schema_migrations VALUES (?,?)', (1, _checksum('sqlite')))
        validate_extension(db, 'sqlite')


def upgrade_mysql(config):
    """DDL implicitly commits: a partial failure needs manual operator recovery."""
    from back.app.db.mysql import MySQLDatabase, validate_schema
    with MySQLDatabase(config).connect() as db:
        acquired = db.execute("SELECT GET_LOCK('ai_test_revelution_learning_upgrade',30)").fetchone()[0]
        if acquired != 1: raise RuntimeError('Learning upgrade lock unavailable')
        try:
            validate_schema(db)
            if extension_present(db, 'mysql'): return
            for ddl in MYSQL_DDL: db.execute(ddl)
            db.execute('INSERT INTO learning_schema_migrations VALUES (?,?)', (1, _checksum('mysql')))
            validate_extension(db, 'mysql')
            db.raw.commit()
        finally:
            db.execute("SELECT RELEASE_LOCK('ai_test_revelution_learning_upgrade')")
