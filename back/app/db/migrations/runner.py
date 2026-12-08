"""Entity schema v1 and atomic migration of the original records database.

Call only while application writes are stopped. Never invoked at import time.
Missing historical timestamps use FALLBACK_TIMESTAMP (an explicit unknown-time
sentinel), not migration time. Seed timestamps use their actual import time.
"""
import hashlib
import json
import math
import sqlite3
import uuid
from datetime import datetime, timezone
from pathlib import Path

from back.app.db.seeds.builtin import KNOWLEDGE, SCENARIOS

SCHEMA_VERSION = 1
FALLBACK_TIMESTAMP = '1970-01-01T00:00:00+00:00'
SEED_KEY = 'builtin-v1'


def _connection(path, readonly=False):
    db = sqlite3.connect(path.resolve().as_uri() + '?mode=ro', uri=True, timeout=30) if readonly else sqlite3.connect(path, timeout=30)
    db.row_factory = sqlite3.Row
    db.execute('PRAGMA foreign_keys=ON')
    db.execute('PRAGMA busy_timeout=30000')
    return db


def _json(value):
    return json.dumps(value, ensure_ascii=False, allow_nan=False, sort_keys=True)


def _text(data, key, required=False, default=''):
    value = data.get(key, default)
    if not isinstance(value, str) or len(value) > 2_000_000 or (required and not value.strip()):
        raise ValueError(f'{key} must be {"non-empty " if required else ""}text')
    return value


def _time(data, key='created_at', fallback=FALLBACK_TIMESTAMP):
    value = data.get(key, fallback)
    if not isinstance(value, str):
        raise ValueError(f'{key} must be an ISO 8601 timestamp')
    try:
        parsed = datetime.fromisoformat(value.replace('Z', '+00:00'))
        if parsed.tzinfo is None or parsed.utcoffset().total_seconds() != 0:
            raise ValueError('timestamp must be UTC')
    except ValueError:
        raise ValueError(f'{key} must be a UTC ISO 8601 timestamp') from None
    return value


def _preflight(db):
    if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='records'").fetchone():
        return []
    records = []
    for row in db.execute('SELECT rowid AS legacy_rowid,id,kind,body FROM records ORDER BY rowid'):
        rid = row['id']
        try:
            if not isinstance(rid,str) or not rid.strip():
                raise ValueError('records.id must be non-empty text')
            body = json.loads(row['body'], parse_constant=lambda x: (_ for _ in ()).throw(ValueError('non-finite JSON number')))
            if not isinstance(body, dict) or not isinstance(body.get('id'),str) or not body['id'].strip() or body['id'] != rid:
                raise ValueError('body must be an object with matching id')
            if row['kind'] not in ('case','note','run'):
                raise ValueError(f'unknown kind {row["kind"]!r}')
            _time(body)
            if 'updated_at' in body:
                _time(body,'updated_at')
            if row['kind'] == 'note':
                _text(body,'content',True)
                if body.get('node_id') not in {k['id'] for k in KNOWLEDGE}:
                    raise ValueError('node_id references missing knowledge')
            else:
                if body.get('scenario_id') not in {s['id'] for s in SCENARIOS}:
                    raise ValueError('scenario_id references missing scenario')
                if row['kind'] == 'case':
                    for key in ('title','steps','expected'):
                        _text(body,key,True)
                    for key in ('precondition','risk'):
                        _text(body,key)
                else:
                    for key, allowed in [('task',('generate','review')),('mode',('demo','live')),('status',('completed','error'))]:
                        if body.get(key) not in allowed:
                            raise ValueError(f'invalid {key}')
                    for key in ('model_slot','model','prompt_version','input_hash'):
                        _text(body,key,True)
                    for key in ('input','review','notice'):
                        _text(body,key)
                    for key in ('raw_output','endpoint_host','error'):
                        if body.get(key) is not None:
                            _text(body,key)
                    duration = body.get('duration_ms',0)
                    if isinstance(duration,bool) or not isinstance(duration,int) or not 0 <= duration <= 2**63-1:
                        raise ValueError('duration_ms must be an integer between 0 and 9223372036854775807')
                    temp = body.get('temperature')
                    # sqlite3 binds Python ints as signed INTEGER even to REAL columns.
                    # Check integer bounds before math.isfinite can convert a huge int.
                    if temp is not None and (isinstance(temp,bool) or not isinstance(temp,(int,float))
                                             or (isinstance(temp,int) and not -2**63 <= temp <= 2**63-1)
                                             or not math.isfinite(temp)):
                        raise ValueError('temperature must be a finite SQLite number or null')
                    for key in ('cases','reviewed_cases','human_review_history'):
                        if key in body and not isinstance(body[key],list):
                            raise ValueError(f'{key} must be a list')
                    if body.get('checks') is not None and not isinstance(body['checks'],dict):
                        raise ValueError('checks must be an object or null')
                    for review in _reviews(body):
                        if not isinstance(review,dict) or review.get('decision') not in ('accepted','rejected','needs_revision'):
                            raise ValueError('invalid human review decision')
                        _text(review,'reason',True)
                        _time(review,'at')
            _json(body)  # Validate nested forensic payloads before changing the schema.
            records.append((rid,row['kind'],body))
        except (ValueError,TypeError,OverflowError) as exc:
            raise ValueError(f'Legacy record {rid!r} (rowid={row["legacy_rowid"]}): {exc}') from exc
    runs = {rid:body for rid,kind,body in records if kind=='run'}
    for rid,kind,body in records:
        if kind=='run' and body.get('target_run_id') is not None:
            target_id = body['target_run_id']
            if not isinstance(target_id,str):
                raise ValueError(f'Legacy record {rid}: target_run_id must be text or null')
            target = runs.get(target_id)
            if not target or target['scenario_id'] != body['scenario_id'] or target['task'] != 'generate' or target['status'] != 'completed' or body['task'] != 'review':
                raise ValueError(f'Legacy record {rid}: target_run_id must reference a completed generation in the same scenario')
    return records


def _reviews(body):
    history = list(body.get('human_review_history',[]))
    current = body.get('human_review')
    if current is not None and (not history or current != history[-1]):
        history.append(current)
    return history


def _backup(path):
    directory = path.parent/'backups'
    directory.mkdir(parents=True,exist_ok=True)
    backup = directory/f'{path.stem}.pre-v{SCHEMA_VERSION}.{uuid.uuid4().hex}.db'
    # Reserve the unique destination; never overwrite a previous backup.
    with backup.open('xb'):
        pass
    try:
        source = _connection(path,readonly=True)
        target = _connection(backup)
        try:
            source.backup(target)
            if target.execute('PRAGMA integrity_check').fetchone()[0] != 'ok':
                raise ValueError('Pre-migration backup failed integrity_check')
        finally:
            source.close()
            target.close()
    except BaseException:
        backup.unlink(missing_ok=True)
        raise


def _schema(db, sql):
    # executescript implicitly commits; complete_statement preserves our transaction.
    statement = ''
    for line in sql.splitlines(keepends=True):
        statement += line
        if sqlite3.complete_statement(statement):
            db.execute(statement)
            statement = ''
    if statement.strip() and not statement.lstrip().startswith('--'):
        raise ValueError('Incomplete schema statement')


def _indexes(db):
    tables = [r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")]
    for table in tables:
        for fk in db.execute(f'PRAGMA foreign_key_list("{table}")').fetchall():
            column = fk['from']
            db.execute(f'CREATE INDEX "fk_{table}_{column}" ON "{table}"("{column}")')


def _seed(db, now):
    for node in KNOWLEDGE:
        db.execute('INSERT INTO knowledge_nodes(id,title,summary,content,examples,pitfalls,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?)',
                   (node['id'],node['title'],node['summary'],node.get('content',''),node.get('examples',''),node.get('pitfalls',''),now,now))
    for node in KNOWLEDGE:
        for target in node['related']:
            db.execute('INSERT INTO knowledge_relations VALUES(?,?,?)',(node['id'],target,'related'))
    for scenario in SCENARIOS:
        sid = scenario['id']
        db.execute('INSERT INTO scenarios(id,title,domain,difficulty,requirement,created_at,updated_at) VALUES(?,?,?,?,?,?,?)',
                   (sid,scenario['title'],scenario['domain'],scenario['difficulty'],scenario['requirement'],now,now))
        for kid in scenario['knowledge_ids']:
            db.execute('INSERT INTO scenario_knowledge_links VALUES(?,?)',(sid,kid))
        for i,label in enumerate(scenario['risks']):
            db.execute('INSERT INTO scenario_risks(id,scenario_id,label,position) VALUES(?,?,?,?)',(str(uuid.uuid5(uuid.NAMESPACE_URL,f'local-assets/{sid}/risk/{i}')),sid,label,i))
        for i,sample in enumerate(scenario['sample_cases']):
            db.execute('INSERT INTO scenario_samples VALUES(?,?,?,?)',(str(uuid.uuid5(uuid.NAMESPACE_URL,f'local-assets/{sid}/sample/{i}')),sid,i,_json(sample)))
    checksum = hashlib.sha256(_json([KNOWLEDGE,SCENARIOS]).encode()).hexdigest()
    db.execute('INSERT INTO seed_imports VALUES(?,?,?)',(SEED_KEY,now,checksum))


def _import(db, records):
    for rid,kind,body in records:
        at = _time(body)
        if kind=='run':
            fields = ('scenario_id','task','mode','model_slot','model','status','prompt_version','input_hash')
            db.execute('INSERT INTO ai_runs(id,scenario_id,task,mode,model_slot,model,status,prompt_version,input_hash,temperature,endpoint_host,duration_ms,notice,error,created_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)',
                       (rid,*(body[k] for k in fields),body.get('temperature'),body.get('endpoint_host'),body.get('duration_ms',0),body.get('notice',''),body.get('error'),at))
            db.execute('INSERT INTO run_snapshots(run_id,snapshot_origin,input,raw_output,generated_cases_json,reviewed_cases_json,checks_json,review_text,legacy_source_json) VALUES(?,?,?,?,?,?,?,?,?)',
                       (rid,'legacy_partial',body.get('input',''),body.get('raw_output'),_json(body.get('cases',[])),_json(body.get('reviewed_cases',[])),_json(body['checks']) if body.get('checks') is not None else None,body.get('review',''),_json(body)))
            for i,review in enumerate(_reviews(body),1):
                db.execute('INSERT INTO human_reviews VALUES(?,?,?,?,?,?)',(str(uuid.uuid4()),rid,review['decision'],review['reason'],_time(review,'at'),i))
        elif kind=='case':
            db.execute('INSERT INTO test_cases(id,scenario_id,title,precondition,steps,expected,risk_note,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?,?)',
                       (rid,body['scenario_id'],body['title'],body.get('precondition',''),body['steps'],body['expected'],body.get('risk',''),at,body.get('updated_at',at)))
            risk = db.execute('SELECT id FROM scenario_risks WHERE scenario_id=? AND label=?',(body['scenario_id'],body.get('risk',''))).fetchone()
            if risk:
                db.execute('INSERT INTO case_risk_links VALUES(?,?)',(rid,risk[0]))
        else:
            db.execute('INSERT INTO notes(id,content,created_at,updated_at) VALUES(?,?,?,?)',(rid,body['content'],at,body.get('updated_at',at)))
            db.execute('INSERT INTO note_knowledge_links VALUES(?,?)',(rid,body['node_id']))
    for rid,kind,body in records:
        if kind=='run' and body.get('target_run_id') is not None:
            db.execute('UPDATE ai_runs SET target_run_id=? WHERE id=?',(body['target_run_id'],rid))


def migrate(path: Path) -> None:
    """Initialize or migrate one explicitly selected path; backup existing databases.

    Raises ValueError for incompatible schema/legacy input. Legacy records become
    read-only by database triggers. No integration with the old Workbench yet.
    """
    path = Path(path)
    path.parent.mkdir(parents=True,exist_ok=True)
    db = _connection(path)
    try:
        db.execute('BEGIN IMMEDIATE')
        tables = {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if 'schema_migrations' in tables:
            versions = [r[0] for r in db.execute('SELECT version FROM schema_migrations')]
            if versions == [SCHEMA_VERSION]:
                db.commit()
                return
            raise ValueError(f'Unsupported schema migration versions: {versions}')
        if tables - {'records'}:
            raise ValueError(f'Unexpected pre-migration tables: {sorted(tables)}')
        if tables:
            _backup(path)
        records = _preflight(db)
        sql = Path(__file__).with_name('schema.sql').read_text(encoding='utf-8')
        _schema(db,sql)
        _indexes(db)
        now = datetime.now(timezone.utc).isoformat()
        _seed(db,now)
        _import(db,records)
        for kind,table in [('case','test_cases'),('note','notes'),('run','ai_runs')]:
            if db.execute(f'SELECT count(*) FROM {table}').fetchone()[0] != sum(k==kind for _,k,_ in records):
                raise ValueError(f'Migration count mismatch for {kind}')
        if db.execute('PRAGMA foreign_key_check').fetchall() or db.execute('PRAGMA integrity_check').fetchone()[0] != 'ok':
            raise ValueError('Migration integrity or foreign key check failed')
        if 'records' in tables:
            for operation in ('INSERT','UPDATE','DELETE'):
                db.execute(f"CREATE TRIGGER legacy_records_no_{operation.lower()} BEFORE {operation} ON records BEGIN SELECT RAISE(ABORT,'legacy records are read-only'); END")
        db.execute('INSERT INTO schema_migrations VALUES(?,?,?,?)',(SCHEMA_VERSION,'entity-schema-and-legacy-import',now,hashlib.sha256(sql.encode()).hexdigest()))
        db.commit()
    except BaseException:
        db.rollback()
        raise
    finally:
        db.close()
