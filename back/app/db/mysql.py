"""MySQL 8 connection boundary. Never reads .env or falls back to SQLite."""
import hashlib
import os
import sqlite3
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path


@dataclass(frozen=True)
class MySQLConfig:
    host: str
    user: str
    password: str = field(repr=False)
    database: str = 'ai_test_revelution'
    port: int = 3306

    @classmethod
    def from_env(cls, env=None):
        env=os.environ if env is None else env
        missing=[key for key in ('MYSQL_HOST','MYSQL_USER','MYSQL_PASSWORD','MYSQL_DATABASE') if not env.get(key)]
        if missing: raise ValueError('Missing MySQL configuration: '+', '.join(missing))
        try: port=int(env.get('MYSQL_PORT','3306'))
        except ValueError: raise ValueError('MYSQL_PORT must be an integer') from None
        if not 1<=port<=65535: raise ValueError('MYSQL_PORT out of range')
        if env['MYSQL_DATABASE']!='ai_test_revelution':
            raise ValueError('MYSQL_DATABASE must be ai_test_revelution')
        return cls(env['MYSQL_HOST'],env['MYSQL_USER'],env['MYSQL_PASSWORD'],env['MYSQL_DATABASE'],port)


def parameters(sql):
    """Compile qmark parameters only outside SQL literals, identifiers and comments.

    This is placeholder compilation, never a dialect SQL rewrite. PyMySQL's
    percent formatter also requires escaping every literal percent character.
    """
    out=[]; i=0; quote=None; comment=None
    while i<len(sql):
        ch=sql[i]; pair=sql[i:i+2]
        if comment:
            out.append('%%' if ch=='%' else ch)
            if comment=='line' and ch=='\n': comment=None
            elif comment=='block' and pair=='*/': out.append('/'); i+=1; comment=None
        elif quote:
            out.append('%%' if ch=='%' else ch)
            if ch=='\\' and i+1<len(sql):
                i+=1; out.append('%%' if sql[i]=='%' else sql[i])
            elif ch==quote:
                if i+1<len(sql) and sql[i+1]==quote: out.append(quote); i+=1
                else: quote=None
        elif pair in ('--','/*'):
            out.extend(pair); i+=1; comment='line' if pair=='--' else 'block'
        elif ch=='#': out.append(ch); comment='line'
        elif ch in ("'",'"','`'): quote=ch; out.append(ch)
        elif ch=='?': out.append('%s')
        else: out.append('%%' if ch=='%' else ch)
        i+=1
    return ''.join(out)


class Row(dict):
    def __getitem__(self, key):
        if isinstance(key,int): return tuple(self.values())[key]
        return super().__getitem__(key)


class Result:
    def __init__(self, cursor):
        self.rowcount=cursor.rowcount
        names=[c[0] for c in cursor.description] if cursor.description else []
        self.rows=[Row(zip(names,row)) for row in cursor.fetchall()] if names else []
        self.offset=0
    def fetchone(self):
        if self.offset>=len(self.rows): return None
        row=self.rows[self.offset]; self.offset+=1; return row
    def fetchall(self):
        rows=self.rows[self.offset:]; self.offset=len(self.rows); return rows
    def __iter__(self): return iter(self.fetchall())


class Connection:
    def __init__(self, raw): self.raw=raw
    def execute(self, sql, args=()):
        import pymysql
        try:
            with self.raw.cursor() as cursor:
                cursor.execute(parameters(sql),args)
                return Result(cursor)
        except pymysql.MySQLError as exc:
            # Keep driver details/connection identity away from HTTP ValueErrors.
            if exc.args[0] in (1048,1062,1264,1406,1451,1452,1644,3819,4025):
                raise sqlite3.IntegrityError('MySQL constraint violation') from None
            raise RuntimeError('MySQL database operation failed') from None


class MySQLDatabase:
    def __init__(self, config, connector=None, select_database=True): self.config=config; self.connector=connector; self.select_database=select_database
    @contextmanager
    def connect(self):
        import pymysql
        connector=self.connector or pymysql.connect
        try:
            raw=connector(host=self.config.host,user=self.config.user,password=self.config.password,
                          database=self.config.database if self.select_database else None,port=self.config.port,charset='utf8mb4',
                          autocommit=False,connect_timeout=10,read_timeout=30,write_timeout=30,
                          sql_mode='STRICT_TRANS_TABLES,ERROR_FOR_DIVISION_BY_ZERO,NO_ENGINE_SUBSTITUTION',
                          init_command="SET SESSION TRANSACTION ISOLATION LEVEL REPEATABLE READ")
        except pymysql.MySQLError:
            raise RuntimeError('MySQL connection failed; check MYSQL configuration') from None
        failed=False
        try:
            yield Connection(raw)
            try: raw.commit()
            except pymysql.MySQLError:
                raise RuntimeError('MySQL transaction commit failed') from None
        except BaseException:
            failed=True
            try: raw.rollback()
            except pymysql.MySQLError: pass
            raise
        finally:
            try: raw.close()
            except pymysql.MySQLError:
                if not failed: raise RuntimeError('MySQL connection close failed') from None


def schema_statements():
    # Explicit delimiter allows complete trigger bodies; no generic SQL splitting.
    sql=Path(__file__).with_name('migrations').joinpath('mysql_schema.sql').read_text(encoding='utf-8')
    return sql, [s.strip() for s in sql.split('\n-- statement\n') if s.strip()]


FINGERPRINT_SQL = "SELECT SHA2(GROUP_CONCAT(definition ORDER BY definition SEPARATOR '\\n'),256) FROM (\n SELECT CONCAT('T|',table_name,'|',engine,'|',table_collation) AS definition FROM information_schema.tables WHERE table_schema=DATABASE()\n UNION ALL SELECT CONCAT('C|',table_name,'|',ordinal_position,'|',column_name,'|',column_type,'|',is_nullable,'|',COALESCE(column_default,'<NULL>'),'|',extra,'|',COALESCE(collation_name,''),'|',COALESCE(generation_expression,'')) FROM information_schema.columns WHERE table_schema=DATABASE()\n UNION ALL SELECT CONCAT('I|',table_name,'|',index_name,'|',seq_in_index,'|',column_name,'|',non_unique,'|',COALESCE(sub_part,0)) FROM information_schema.statistics WHERE table_schema=DATABASE()\n UNION ALL SELECT CONCAT('F|',table_name,'|',constraint_name,'|',column_name,'|',COALESCE(referenced_table_name,''),'|',COALESCE(referenced_column_name,'')) FROM information_schema.key_column_usage WHERE table_schema=DATABASE()\n UNION ALL SELECT CONCAT('E|',table_name,'|',constraint_name,'|',constraint_type,'|',enforced) FROM information_schema.table_constraints WHERE constraint_schema=DATABASE()\n UNION ALL SELECT CONCAT('Q|',constraint_name,'|',check_clause) FROM information_schema.check_constraints WHERE constraint_schema=DATABASE()\n UNION ALL SELECT CONCAT('R|',constraint_name,'|',update_rule,'|',delete_rule) FROM information_schema.referential_constraints WHERE constraint_schema=DATABASE()\n UNION ALL SELECT CONCAT('G|',trigger_name,'|',event_manipulation,'|',event_object_table,'|',action_timing,'|',action_statement) FROM information_schema.triggers WHERE trigger_schema=DATABASE()\n) AS schema_definitions"


def base_tables():
    """Canonical original 24 tables; never infer trust from existing table names."""
    return {s.split()[2] for s in schema_statements()[1] if s.startswith('CREATE TABLE ')}


def schema_fingerprint(db, tables=None):
    """Metadata hash scoped to explicit names; default base bytes stay immutable."""
    names=','.join("'"+name+"'" for name in sorted(base_tables() if tables is None else tables))
    query=FINGERPRINT_SQL.replace('WHERE table_schema=DATABASE()', 'WHERE table_schema=DATABASE() AND table_name IN ('+names+')')
    query=query.replace('FROM information_schema.table_constraints WHERE constraint_schema=DATABASE()',
                        'FROM information_schema.table_constraints WHERE constraint_schema=DATABASE() AND table_name IN ('+names+')')
    query=query.replace('FROM information_schema.check_constraints WHERE constraint_schema=DATABASE()',
                        'FROM information_schema.check_constraints WHERE constraint_schema=DATABASE() AND constraint_name IN (SELECT constraint_name FROM information_schema.table_constraints WHERE constraint_schema=DATABASE() AND table_name IN ('+names+'))')
    query=query.replace('FROM information_schema.referential_constraints WHERE constraint_schema=DATABASE()',
                        'FROM information_schema.referential_constraints WHERE constraint_schema=DATABASE() AND table_name IN ('+names+')')
    query=query.replace('WHERE trigger_schema=DATABASE()', 'WHERE trigger_schema=DATABASE() AND event_object_table IN ('+names+')')
    db.execute("SET SESSION group_concat_max_len=1048576")
    return db.execute(query).fetchone()[0]


def validate_schema(db):
    sql,statements=schema_statements()
    expected={s.split('CREATE TABLE ',1)[1].split(' ',1)[0] for s in statements if 'CREATE TABLE ' in s}
    actual={r[0] for r in db.execute('SELECT table_name FROM information_schema.tables WHERE table_schema=DATABASE()')}
    from back.app.db.learning_schema import TABLES as learning_tables, extension_present as learning_present
    from back.app.db.study_schema import TABLES as study_tables, extension_present as study_present
    from back.app.db.eval_schema import TABLES as eval_tables
    if not expected <= actual or actual - expected - set(learning_tables) - set(study_tables) - set(eval_tables):
        raise ValueError('MySQL schema tables are incompatible; initialization refused')
    learning_present(db, 'mysql')
    study_present(db, 'mysql')
    row=db.execute('SELECT version,checksum FROM schema_migrations').fetchall()
    expected_checksum=hashlib.sha256(sql.encode()).hexdigest()+':'+schema_fingerprint(db)
    if len(row)!=1 or row[0]['version']!=1 or row[0]['checksum']!=expected_checksum:
        raise ValueError('MySQL schema version/checksum incompatible; initialization refused')
    # Validate actual shape and engines as well as the version ledger. A ledger
    # alone cannot certify a schema manually altered through a SQL client.
    for statement in statements:
        if not statement.startswith('CREATE TABLE '): continue
        table=statement.split()[2]
        columns=db.execute('SELECT column_name FROM information_schema.columns WHERE table_schema=DATABASE() AND table_name=? ORDER BY ordinal_position',(table,)).fetchall()
        expected_columns=[]
        import re
        for line in statement.splitlines()[1:]:
            match=re.match(r' ([a-z_]+) ',line)
            if match: expected_columns.append(match[1])
        if [r[0] for r in columns]!=expected_columns: raise ValueError('MySQL schema columns incompatible; initialization refused')
        engine=db.execute('SELECT engine FROM information_schema.tables WHERE table_schema=DATABASE() AND table_name=?',(table,)).fetchone()[0]
        if engine!='InnoDB': raise ValueError('MySQL schema requires InnoDB')


def create_database(config):
    """Create only the authorized target, without opening or altering its tables."""
    if config.database!='ai_test_revelution': raise ValueError('Database creation target is not authorized')
    with MySQLDatabase(config,select_database=False).connect() as db:
        db.execute('CREATE DATABASE IF NOT EXISTS ai_test_revelution CHARACTER SET utf8mb4 COLLATE utf8mb4_0900_bin')


def initialize(config, seed=False):
    """Initialize an empty, already-created target; never alters existing tables.

    MySQL DDL commits implicitly. An interrupted partial initialization is refused
    on the next attempt and requires operator inspection, never automatic repair.
    """
    from datetime import datetime, timezone
    from back.app.db.migrations.runner import _seed
    database=MySQLDatabase(config)
    with database.connect() as db:
        acquired=db.execute("SELECT GET_LOCK('ai_test_revelution_schema_init',30)").fetchone()[0]
        if acquired!=1: raise RuntimeError('MySQL initialization lock unavailable')
        try:
            tables=db.execute('SELECT table_name FROM information_schema.tables WHERE table_schema=DATABASE()').fetchall()
            sql,statements=schema_statements()
            if tables:
                validate_schema(db)
            else:
                for statement in statements: db.execute(statement)
                db.execute('INSERT INTO schema_migrations VALUES(?,?,?,?)',(1,'mysql-entity-schema',datetime.now(timezone.utc).isoformat(),hashlib.sha256(sql.encode()).hexdigest()+':'+schema_fingerprint(db)))
            if seed and not db.execute('SELECT 1 FROM seed_imports WHERE seed_key=?',('builtin-v1',)).fetchone():
                if db.execute('SELECT 1 FROM knowledge_nodes LIMIT 1').fetchone() or db.execute('SELECT 1 FROM scenarios LIMIT 1').fetchone():
                    raise ValueError('Refusing built-in seed import into nonempty asset tables')
                _seed(db,datetime.now(timezone.utc).isoformat())
            import pymysql
            try: db.raw.commit()
            except pymysql.MySQLError:
                raise RuntimeError('MySQL initialization commit failed') from None
        finally:
            db.execute("SELECT RELEASE_LOCK('ai_test_revelution_schema_init')")
