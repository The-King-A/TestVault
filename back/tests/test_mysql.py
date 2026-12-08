"""Offline dialect contracts; real server tests require explicit opt-in."""
import os
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch


def validate_owned_test_schema(name, created_name):
    """Allow cleanup only for the exact UUID schema created by this invocation."""
    import re
    if name!=created_name or re.fullmatch(r'ai_test_mysql_test_[0-9a-f]{32}',name) is None:
        raise ValueError('Refusing cleanup of an unowned test schema')


class MySQLContracts(unittest.TestCase):
    def test_cleanup_guard_accepts_owned_uuid_and_rejects_other_names(self):
        import uuid
        guard=globals().get('validate_owned_test_schema')
        self.assertTrue(callable(guard), 'cleanup must validate exact test prefix and UUID')
        owned='ai_test_mysql_test_'+uuid.uuid4().hex
        guard(owned,owned)
        for unsafe in ('ai_test_revelution',owned+'x',owned.upper(),'ai_test_mysql_test_'+'f'*31,owned+'`'):
            with self.assertRaises(ValueError): guard(unsafe,owned)
        with self.assertRaises(ValueError): guard('ai_test_mysql_test_'+'0'*32,owned)

    def test_mysql_configuration_is_explicit_and_redacted(self):
        from back.app.db.mysql import MySQLConfig
        cfg = MySQLConfig.from_env({'MYSQL_HOST':'127.0.0.1','MYSQL_USER':'root','MYSQL_PASSWORD':'secret','MYSQL_DATABASE':'ai_test_revelution'})
        self.assertNotIn('secret', repr(cfg))
        self.assertEqual(cfg.database, 'ai_test_revelution')
        with self.assertRaises(ValueError):
            MySQLConfig.from_env({})

    def test_placeholder_compilation_preserves_literals_and_comments(self):
        from back.app.db.mysql import parameters
        sql = "SELECT '?', `?`, \"?\", value FROM t WHERE id=? AND label='100%' /* ? */ -- ?\n"
        self.assertEqual(parameters(sql), "SELECT '?', `?`, \"?\", value FROM t WHERE id=%s AND label='100%%' /* ? */ -- ?\n")

    def test_default_runtime_requires_configuration_without_sqlite_fallback(self):
        from back.app.services.workbench import Workbench
        with patch.dict(os.environ, {}, clear=True):
            with self.assertRaisesRegex(ValueError, 'MYSQL'):
                Workbench()

    def test_explicit_path_remains_sqlite(self):
        from back.app.services.workbench import Workbench
        with tempfile.TemporaryDirectory() as temp:
            app=Workbench(Path(temp)/'test.db')
            self.assertEqual(app.store.dialect.name, 'sqlite')
            self.assertTrue(app.bootstrap()['scenarios'])

    def test_mysql_transactions_rollback_without_exposing_credentials(self):
        from back.app.db.mysql import MySQLConfig, MySQLDatabase
        class Raw:
            def __init__(self): self.events=[]
            def commit(self): self.events.append('commit')
            def rollback(self): self.events.append('rollback')
            def close(self): self.events.append('close')
        raw=Raw()
        database=MySQLDatabase(MySQLConfig('127.0.0.1','root','secret','ai_test_revelution'), connector=lambda **kw:raw)
        with self.assertRaisesRegex(RuntimeError,'abort'):
            with database.connect(): raise RuntimeError('abort')
        self.assertEqual(raw.events,['rollback','close'])

    def test_commit_driver_errors_are_redacted_and_rollback_preserves_original(self):
        import pymysql
        from back.app.db.mysql import MySQLConfig, MySQLDatabase
        class Raw:
            def commit(self): raise pymysql.MySQLError(2006,'credential-canary')
            def rollback(self): raise pymysql.MySQLError(2006,'credential-canary')
            def close(self): pass
        database=MySQLDatabase(MySQLConfig('host','root','secret'),connector=lambda **kw:Raw())
        with self.assertRaises(RuntimeError) as caught:
            with database.connect(): pass
        self.assertNotIn('credential-canary',str(caught.exception))
        with self.assertRaisesRegex(ValueError,'original'):
            with database.connect(): raise ValueError('original')
        class CloseRaw:
            def commit(self): pass
            def rollback(self): pass
            def close(self): raise pymysql.MySQLError(2006,'credential-canary')
        database=MySQLDatabase(MySQLConfig('host','root','secret'),connector=lambda **kw:CloseRaw())
        with self.assertRaises(RuntimeError) as caught:
            with database.connect(): pass
        self.assertNotIn('credential-canary',str(caught.exception))

    def test_schema_fingerprint_detects_constraint_or_trigger_changes(self):
        from back.app.db import mysql
        self.assertTrue(callable(getattr(mysql, 'schema_fingerprint', None)), 'schema validation needs actual DDL fingerprint')
        class Cursor:
            def __init__(self, rows): self.rows=rows
            def fetchall(self): return self.rows
            def __iter__(self): return iter(self.rows)
            def fetchone(self): return self.rows[0] if self.rows else None
        class DB:
            ddl='CREATE TABLE test (id int PRIMARY KEY)'
            def execute(self, sql, args=()):
                if 'SHA2' in sql: return Cursor([[self.ddl]])
                return Cursor([])
        db=DB(); before=mysql.schema_fingerprint(db)
        db.ddl='CREATE TABLE test (id int)'
        self.assertNotEqual(before,mysql.schema_fingerprint(db))

    def test_base_fingerprint_scopes_every_metadata_arm_without_changing_navicat(self):
        from back.app.db.mysql import schema_fingerprint, FINGERPRINT_SQL
        class Result:
            def fetchone(self): return ['base-hash']
        class DB:
            queries=[]
            def execute(self, sql, args=()):
                self.queries.append(sql)
                return Result()
        db=DB()
        self.assertEqual(schema_fingerprint(db), 'base-hash')
        query=db.queries[-1]
        self.assertNotEqual(query,FINGERPRINT_SQL)
        self.assertNotIn('learning_progress',query)
        self.assertIn('event_object_table IN',query)
        self.assertIn('constraint_name IN',query)
        self.assertEqual(query.count('table_name IN'),7)

    def test_base_validator_refuses_unknown_or_partial_extension_tables(self):
        from back.app.db.mysql import validate_schema, schema_statements
        _, statements=schema_statements()
        base={s.split()[2] for s in statements if s.startswith('CREATE TABLE ')}
        self.assertEqual(len(base),24)
        class Result:
            def __init__(self,rows): self.rows=rows
            def __iter__(self): return iter(self.rows)
        class DB:
            def __init__(self, extra): self.extra=extra
            def execute(self, sql, args=()): return Result([[name] for name in base|self.extra])
        for extra in ({'surprise'}, {'learning_progress'}):
            with self.assertRaisesRegex(ValueError,'incompatible|partial'):
                validate_schema(DB(extra))

    def test_navicat_import_has_matching_ledger_and_delimiters(self):
        import hashlib
        from back.app.db.mysql import FINGERPRINT_SQL
        root=Path(__file__).parents[1]
        schema=(root/'app/db/migrations/mysql_schema.sql').read_text(encoding='utf-8')
        script=(root/'tools/mysql_navicat.sql').read_text(encoding='utf-8')
        self.assertIn(hashlib.sha256(schema.encode()).hexdigest(),script)
        self.assertIn(FINGERPRINT_SQL,script)
        self.assertIn('DELIMITER $$',script)
        self.assertGreater(script.index('INSERT INTO schema_migrations'),script.rindex('CREATE TRIGGER'))
        self.assertNotIn('DROP TABLE',script.upper())

    def test_schema_has_24_innodb_tables_and_database_guards(self):
        sql=(Path(__file__).parents[1]/'app/db/migrations/mysql_schema.sql').read_text(encoding='utf-8')
        self.assertEqual(sql.count('CREATE TABLE '),24)
        self.assertEqual(sql.count('ENGINE=InnoDB'),24)
        self.assertIn('FOREIGN KEY',sql)
        self.assertIn('SIGNAL SQLSTATE',sql)
        self.assertNotIn('DROP TABLE',sql.upper())
        self.assertIn('label LONGTEXT',sql)
        self.assertIn('label_hash BINARY(32)',sql)
        self.assertIn('document_version LONGTEXT',sql)
        self.assertIn('clause_number VARCHAR(300)',sql)


@unittest.skipUnless(os.getenv('MYSQL_TEST_ENABLE')=='1', 'requires MYSQL_TEST_ENABLE=1 and configured isolated MySQL schema')
class MySQLIntegration(unittest.TestCase):
    def test_learning_extension_upgrade_preserves_base_and_reopens(self):
        from dataclasses import replace
        import uuid
        from concurrent.futures import ThreadPoolExecutor
        from threading import Barrier
        from back.app.db.mysql import MySQLConfig, MySQLDatabase, initialize, schema_fingerprint, validate_schema
        from back.app.db.learning_schema import upgrade_mysql, extension_present
        from back.app.services.workbench import Workbench
        from back.app.services.learning import LearningService
        from back.app.services.assets import ConflictError
        from back.app.api.server import export_data
        from back.tests.test_learning import payload
        base=MySQLConfig.from_env()
        name='ai_test_mysql_test_'+uuid.uuid4().hex
        cfg=replace(base,database=name)
        with MySQLDatabase(base,select_database=False).connect() as db:
            db.execute(f'CREATE DATABASE `{name}` CHARACTER SET utf8mb4 COLLATE utf8mb4_0900_bin')
        def cleanup():
            validate_owned_test_schema(name,cfg.database)
            with MySQLDatabase(base,select_database=False).connect() as db: db.execute(f'DROP DATABASE `{name}`')
        self.addCleanup(cleanup)
        with patch.object(MySQLConfig,'from_env',return_value=cfg):
            initialize(cfg)
            with MySQLDatabase(cfg).connect() as db:
                before=schema_fingerprint(db)
                ledger=dict(db.execute('SELECT * FROM schema_migrations').fetchone())
                self.assertFalse(extension_present(db,'mysql'))
            upgrade_mysql(cfg)
            upgrade_mysql(cfg)
            initialize(cfg)
            with MySQLDatabase(cfg).connect() as db:
                self.assertEqual(before,schema_fingerprint(db))
                self.assertEqual(ledger,dict(db.execute('SELECT * FROM schema_migrations').fetchone()))
                validate_schema(db)
            app=Workbench()
            service=LearningService(app.store)
            saved=service.save_task('T01',payload(service,submit=True))
            self.assertEqual(LearningService(Workbench().store).bootstrap()['progress']['T01'],saved)
            self.assertEqual(len(export_data(app)['tables']),27)
            for plan in (False,True):
                barrier=Barrier(2)
                def once(_):
                    barrier.wait()
                    try:
                        if plan: service.save_plan({'expected_version':0,'task_ids':[]})
                        else: service.save_task('T01',payload(service,version=1))
                        return 'saved'
                    except ConflictError: return 'conflict'
                with ThreadPoolExecutor(max_workers=2) as pool:
                    self.assertEqual(sorted(pool.map(once,range(2))),['conflict','saved'])
            with MySQLDatabase(cfg).connect() as db: db.execute('ALTER TABLE learning_progress MODIFY body_json TEXT NOT NULL')
            with self.assertRaisesRegex(ValueError,'incompatible'): upgrade_mysql(cfg)

    def test_crud_demo_review_adopt_export_and_cas(self):
        from back.app.db.mysql import MySQLConfig, initialize
        from back.app.services.workbench import Workbench
        from back.app.services.assets import AssetService, ConflictError
        from back.app.api.server import export_data
        from back.app.db.mysql import MySQLDatabase
        from dataclasses import replace
        import uuid
        # Never run integration writes against the authorized production target.
        base=MySQLConfig.from_env()
        name='ai_test_mysql_test_'+uuid.uuid4().hex
        cfg=replace(base,database=name)
        with MySQLDatabase(base,select_database=False).connect() as db:
            db.execute(f'CREATE DATABASE `{name}` CHARACTER SET utf8mb4 COLLATE utf8mb4_0900_bin')
        def cleanup():
            # Name created by this invocation only; never accept an env database.
            validate_owned_test_schema(name,cfg.database)
            with MySQLDatabase(base,select_database=False).connect() as db:
                db.execute(f'DROP DATABASE `{name}`')
        self.addCleanup(cleanup)
        config_patch=patch.object(MySQLConfig,'from_env',return_value=cfg)
        config_patch.start(); self.addCleanup(config_patch.stop)
        initialize(cfg, seed=True)
        initialize(cfg, seed=True)
        app=Workbench(); assets=AssetService(app.store)
        scenario=assets.create('scenarios',{'title':'MySQL integration','domain':'test','difficulty':'test','requirement':'verify','risks':['risk','长'*20000]})
        self.assertIn('长'*20000,scenario['risks'])
        document=assets.create('documents',{'title':'doc','content':'body','document_version':'版'*20000})
        clause=assets.create('clauses',{'document_id':document['id'],'clause_number':'条'*300,'title':'clause','content':'body'})
        self.assertEqual(len(clause['clause_number']),300)
        before=len(assets.list('knowledge'))
        with self.assertRaises(ValueError):
            assets.create('knowledge',{'title':'rollback','summary':'summary','clause_ids':['missing']})
        self.assertEqual(len(assets.list('knowledge')),before)
        updated=assets.update('scenarios',scenario['id'],{'expected_version':1,'title':'updated'})
        self.assertEqual(updated['version'],2)
        with self.assertRaises(ConflictError): assets.update('scenarios',scenario['id'],{'expected_version':1,'title':'stale'})
        with self.assertRaises(ValueError): assets.create('cases',{'scenario_id':'missing','title':'x','steps':'x','expected':'x'})
        seeded=app.bootstrap()['scenarios'][0]
        run=app.run({'scenario_id':seeded['id'],'mode':'demo'})
        app.store.append_review(run['id'],{'decision':'accepted','reason':'integration'})
        adopted=assets.adopt(run['id'],0)
        self.assertEqual(adopted['source_run_id'],run['id'])
        captured=run['snapshot']
        current=assets.get('scenarios',seeded['id'])
        assets.update('scenarios',seeded['id'],{'expected_version':current['version'],'title':'changed after generation'})
        frozen=next(r for r in app.records('run') if r['id']==run['id'])
        self.assertEqual(frozen['snapshot'],captured)
        with self.assertRaises(ValueError):
            app.run({'scenario_id':scenario['id'],'target_run_id':run['id']},review=True)
        with self.assertRaises(ValueError): app.store.save('run',run)
        reviewed=app.run({'scenario_id':seeded['id'],'target_run_id':run['id']},review=True)
        self.assertEqual(reviewed['snapshot']['reviewed_cases'],run['cases'])
        # Force a driver-boundary failure after mutation/link/revision writes.
        from back.app.db.mysql import Connection
        original=Connection.execute
        def failing_execute(connection,sql,args=()):
            result=original(connection,sql,args)
            if sql.startswith('INSERT INTO asset_revisions'): raise RuntimeError('injected revision failure')
            return result
        unchanged=assets.get('scenarios',scenario['id'])
        revisions=assets.revisions('scenarios',scenario['id'])
        with patch.object(Connection,'execute',failing_execute):
            with self.assertRaisesRegex(RuntimeError,'injected'):
                assets.update('scenarios',scenario['id'],{'expected_version':unchanged['version'],'title':'must rollback','knowledge_ids':[app.bootstrap()['knowledge'][0]['id']]})
        self.assertEqual(assets.get('scenarios',scenario['id']),unchanged)
        self.assertEqual(assets.revisions('scenarios',scenario['id']),revisions)
        exported=export_data(app)
        self.assertEqual(len(exported['tables']),24)
        fresh=Workbench()
        self.assertTrue(any(r['id']==run['id'] for r in fresh.records('run')))
        # Separate connections synchronize before attempting the same version.
        from concurrent.futures import ThreadPoolExecutor
        from threading import Barrier
        barrier=Barrier(2)
        def update_once(title):
            barrier.wait()
            try:
                assets.update('scenarios',scenario['id'],{'expected_version':2,'title':title})
                return 'saved'
            except ConflictError: return 'conflict'
        with ThreadPoolExecutor(max_workers=2) as pool:
            self.assertEqual(sorted(pool.map(update_once,['a','b'])),['conflict','saved'])
        barrier=Barrier(2)
        def review_once(reason):
            barrier.wait()
            return app.store.append_review(run['id'],{'decision':'accepted','reason':reason})
        with ThreadPoolExecutor(max_workers=2) as pool:
            list(pool.map(review_once,['first','second']))
        with app.connect() as db:
            sequences=[r[0] for r in db.execute('SELECT sequence FROM human_reviews WHERE run_id=? ORDER BY sequence',(run['id'],))]
        self.assertEqual(sequences,[1,2,3])
