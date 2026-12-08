"""Backup contract. Every database and CLI destination uses pytest tmp_path."""
import hashlib
import importlib
import json
import os
import sqlite3
import subprocess
import sys
from pathlib import Path

import pytest
from back.app.db.migrations.runner import migrate, SCHEMA_VERSION


def api():
    assert importlib.util.find_spec('back.tools.backup') is not None, 'backup implementation is missing'
    return importlib.import_module('back.tools.backup')


def sidecar(path):
    return Path(str(path) + '.manifest.json')


def contents(path):
    with sqlite3.connect(path) as db:
        tables = [r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name")]
        return {t: sorted(db.execute(f'SELECT * FROM "{t}"').fetchall(), key=repr) for t in tables}


@pytest.fixture
def source(tmp_path):
    path = tmp_path / 'source with spaces.db'
    migrate(path)
    at = '2026-12-02T00:00:00+00:00'
    with sqlite3.connect(path) as db:
        db.execute('PRAGMA foreign_keys=ON')
        db.execute("INSERT INTO documents(id,title,source_type,content,created_at,updated_at) VALUES('d','spec','manual','text',?,?)", (at, at))
        db.execute("INSERT INTO clauses(id,document_id,clause_number,title,content,created_at,updated_at) VALUES('cl','d','1','clause','rule',?,?)", (at, at))
        db.execute("INSERT INTO knowledge_clause_links VALUES('K01','cl')")
        db.execute("INSERT INTO scenario_clause_links VALUES('S01','cl')")
        db.execute("INSERT INTO ai_runs(id,scenario_id,task,mode,model_slot,model,status,prompt_version,input_hash,duration_ms,created_at) VALUES('r','S01','generate','demo','A','demo','completed','v1','hash',10,?)", (at,))
        db.execute("INSERT INTO run_snapshots(run_id,snapshot_origin,scenario_json,clauses_json,knowledge_json,input,raw_output,generated_cases_json,reviewed_cases_json,checks_json,review_text) VALUES('r','captured','{\"id\":\"S01\",\"version\":1}','[]','[]','prompt','raw','[{\"title\":\"candidate\"}]','[]','{}','review')")
        db.execute("INSERT INTO human_reviews VALUES('h','r','accepted','checked',?,1)", (at,))
        db.execute("INSERT INTO test_cases(id,scenario_id,title,steps,expected,source,source_run_id,created_at,updated_at) VALUES('c','S01','case','act','result','ai_adopted','r',?,?)", (at, at))
        db.execute("INSERT INTO case_knowledge_links VALUES('c','K01')")
        db.execute("INSERT INTO case_clause_links VALUES('c','cl')")
        risk = db.execute("SELECT id FROM scenario_risks WHERE scenario_id='S01' LIMIT 1").fetchone()[0]
        db.execute("INSERT INTO case_risk_links VALUES('c',?)", (risk,))
        db.execute("INSERT INTO notes VALUES('n','note',?,?,1)", (at, at))
        db.execute("INSERT INTO note_knowledge_links VALUES('n','K01')")
        db.execute("INSERT INTO note_scenario_links VALUES('n','S01')")
        db.execute("INSERT INTO note_case_links VALUES('n','c')")
        db.execute("INSERT INTO asset_revisions VALUES('rev','case','c',1,'{\"title\":\"case\"}',?,'created')", (at,))
    return path


def test_backup_restore_all_tables_manifest_and_source_unchanged(source, tmp_path):
    module = api()
    before = source.read_bytes()
    target = tmp_path / 'backup with spaces.db'
    result = module.backup_database(source, target)
    manifest = json.loads(sidecar(target).read_text(encoding='utf-8'))
    assert result['destination'] == str(target)
    assert result['manifest'] == str(sidecar(target))
    assert manifest['format_version'] == 1
    assert manifest['schema_version'] == SCHEMA_VERSION
    assert manifest['created_at'].endswith('+00:00')
    assert manifest['sha256'] == hashlib.sha256(target.read_bytes()).hexdigest()
    assert manifest['table_counts'] == {t: len(rows) for t, rows in contents(source).items()}
    restored = tmp_path / 'restored with spaces.db'
    assert module.restore_database(target, restored)['destination'] == str(restored)
    assert contents(restored) == contents(source) == contents(target)
    assert source.read_bytes() == before
    with sqlite3.connect(restored) as db:
        assert db.execute('PRAGMA integrity_check').fetchall() == [('ok',)]
        assert db.execute('PRAGMA foreign_key_check').fetchall() == []


def test_migrated_legacy_records_are_preserved_and_remain_readonly(tmp_path):
    module = api()
    source = tmp_path / 'legacy.db'
    with sqlite3.connect(source) as db:
        db.execute('CREATE TABLE records(id TEXT PRIMARY KEY,kind TEXT NOT NULL,body TEXT NOT NULL)')
        db.execute('INSERT INTO records VALUES(?,?,?)', ('old-note', 'note', json.dumps({'id': 'old-note', 'content': 'history', 'node_id': 'K01'})))
    migrate(source)
    before = source.read_bytes()
    saved, restored = tmp_path / 'saved.db', tmp_path / 'restored.db'
    module.backup_database(source, saved)
    module.restore_database(saved, restored)
    assert contents(restored) == contents(source)
    assert source.read_bytes() == before
    with sqlite3.connect(restored) as db:
        with pytest.raises(sqlite3.IntegrityError, match='read-only'):
            db.execute("DELETE FROM records")


@pytest.mark.parametrize('operation', ['backup_database', 'restore_database'])
@pytest.mark.parametrize('obstacle', ['database', 'manifest'])
def test_existing_target_or_sidecar_never_overwritten(source, tmp_path, operation, obstacle):
    module = api()
    backup = tmp_path / 'valid.db'
    module.backup_database(source, backup)
    target = tmp_path / 'occupied.db'
    occupied = target if obstacle == 'database' else sidecar(target)
    occupied.write_bytes(b'keep me')
    with pytest.raises((ValueError, OSError)):
        getattr(module, operation)(source if operation == 'backup_database' else backup, target)
    assert occupied.read_bytes() == b'keep me'
    assert not (sidecar(target) if obstacle == 'database' else target).exists()


def test_missing_source_is_not_created(tmp_path):
    module = api()
    missing = tmp_path / 'missing.db'
    with pytest.raises((ValueError, OSError, sqlite3.Error)):
        module.backup_database(missing, tmp_path / 'out.db')
    assert list(tmp_path.iterdir()) == []


@pytest.mark.parametrize('mutation', ['unknown', 'sqlite_prefix', 'version', 'table', 'trigger', 'foreign_key', 'corrupt'])
def test_invalid_source_rejected_without_outputs(source, tmp_path, mutation):
    module = api()
    if mutation == 'corrupt':
        source.write_bytes(b'not sqlite')
    else:
        with sqlite3.connect(source) as db:
            if mutation == 'unknown':
                db.execute('CREATE TABLE surprise(id)')
            elif mutation == 'sqlite_prefix':
                db.execute('CREATE TABLE sqlitex_extra(id)')
            elif mutation == 'version':
                db.execute('UPDATE schema_migrations SET version=99')
            elif mutation == 'table':
                db.execute('ALTER TABLE notes ADD COLUMN unknown TEXT')
            elif mutation == 'trigger':
                db.execute('DROP TRIGGER case_risk_same_scenario_insert')
            else:
                db.execute("INSERT INTO note_case_links VALUES('n','missing')")
    target = tmp_path / 'invalid.db'
    with pytest.raises((ValueError, OSError, sqlite3.Error)):
        module.backup_database(source, target)
    assert not target.exists() and not sidecar(target).exists()
    assert not list(tmp_path.glob('.*.tmp*'))


@pytest.mark.parametrize('mutation', ['checksum', 'counts', 'format', 'schema', 'missing', 'malformed', 'foreign_key'])
def test_restore_rejects_tampered_backup_or_manifest(source, tmp_path, mutation):
    module = api()
    saved = tmp_path / 'saved.db'
    module.backup_database(source, saved)
    path = sidecar(saved)
    manifest = json.loads(path.read_text(encoding='utf-8'))
    if mutation == 'checksum':
        with sqlite3.connect(saved) as db:
            db.execute("UPDATE notes SET content='tampered'")
    elif mutation == 'counts':
        manifest['table_counts']['notes'] += 1
    elif mutation in ('format', 'schema'):
        manifest[mutation + '_version'] = 999
    elif mutation == 'missing':
        path.unlink()
    elif mutation == 'malformed':
        path.write_text('{bad json', encoding='utf-8')
    else:
        with sqlite3.connect(saved) as db:
            db.execute("INSERT INTO note_case_links VALUES('n','absent')")
        manifest['sha256'] = hashlib.sha256(saved.read_bytes()).hexdigest()
        manifest['table_counts']['note_case_links'] += 1
    if mutation not in ('missing', 'malformed'):
        path.write_text(json.dumps(manifest), encoding='utf-8')
    target = tmp_path / 'rejected.db'
    with pytest.raises((ValueError, OSError, sqlite3.Error)):
        module.restore_database(saved, target)
    assert not target.exists() and not sidecar(target).exists()
    assert not list(tmp_path.glob('.*.tmp*'))


@pytest.mark.parametrize('operation', ['backup_database', 'restore_database'])
@pytest.mark.parametrize('race_at', ['database', 'manifest'])
def test_publication_race_preserves_competing_file_and_cleans_own_files(source, tmp_path, monkeypatch, operation, race_at):
    module = api()
    saved = tmp_path / 'saved.db'
    module.backup_database(source, saved)
    target = tmp_path / 'racing.db'
    competing = target if race_at == 'database' else sidecar(target)
    link = os.link

    def race(src, dst, *args, **kwargs):
        if Path(dst) == competing:
            competing.write_bytes(b'competitor')
        return link(src, dst, *args, **kwargs)

    monkeypatch.setattr(module.os, 'link', race)
    with pytest.raises(OSError):
        getattr(module, operation)(source if operation == 'backup_database' else saved, target)
    assert competing.read_bytes() == b'competitor'
    assert not (sidecar(target) if race_at == 'database' else target).exists()
    assert not list(tmp_path.glob('.*.tmp*'))


def test_failed_publication_cleans_owned_files_only(source, tmp_path, monkeypatch):
    module = api()
    target = tmp_path / 'failed.db'
    unrelated = tmp_path / '.someone-else.tmp'
    unrelated.write_bytes(b'keep')
    link = os.link

    def fail_manifest(src, dst, *args, **kwargs):
        if Path(dst) == sidecar(target):
            raise OSError('injected publication failure')
        return link(src, dst, *args, **kwargs)

    monkeypatch.setattr(module.os, 'link', fail_manifest)
    with pytest.raises(OSError):
        module.backup_database(source, target)
    assert not target.exists() and not sidecar(target).exists()
    assert sorted(p.name for p in tmp_path.iterdir()) == sorted([source.name, unrelated.name])


@pytest.mark.parametrize('operation', ['backup_database', 'restore_database'])
@pytest.mark.parametrize('suffix', ['-wal', '-shm', '-journal'])
def test_destination_sqlite_sidecars_are_refused_and_preserved(source, tmp_path, operation, suffix):
    module = api()
    saved = tmp_path / 'saved.db'
    module.backup_database(source, saved)
    target = tmp_path / 'occupied.db'
    foreign = Path(str(target) + suffix)
    foreign.write_bytes(b'foreign sqlite state')
    with pytest.raises(FileExistsError):
        getattr(module, operation)(source if operation == 'backup_database' else saved, target)
    assert foreign.read_bytes() == b'foreign sqlite state'
    assert not target.exists() and not sidecar(target).exists()
    assert not list(tmp_path.glob('.*.tmp*'))


def test_restore_refuses_real_stale_wal_without_applying_later_rows(source, tmp_path):
    module = api()
    writer = sqlite3.connect(source)
    try:
        writer.execute('PRAGMA journal_mode=WAL')
        saved = tmp_path / 'saved.db'
        module.backup_database(source, saved)
        writer.execute("UPDATE knowledge_nodes SET title='STALE WAL OVERRIDE' WHERE id='K01'")
        writer.commit()
        target = tmp_path / 'restore.db'
        foreign = Path(str(target) + '-wal')
        stale = Path(str(source) + '-wal').read_bytes()
        foreign.write_bytes(stale)
        with pytest.raises(FileExistsError):
            module.restore_database(saved, target)
        assert foreign.read_bytes() == stale
        assert not target.exists() and not sidecar(target).exists()
    finally:
        writer.close()


@pytest.mark.parametrize('operation', ['backup_database', 'restore_database'])
@pytest.mark.parametrize('suffix', ['-wal', '-shm', '-journal'])
@pytest.mark.parametrize('phase', ['database', 'manifest'])
def test_sidecar_appearing_during_publication_rolls_back_owned_db(source, tmp_path, monkeypatch, operation, suffix, phase):
    module = api()
    saved = tmp_path / 'saved.db'
    module.backup_database(source, saved)
    target = tmp_path / 'racing.db'
    foreign = Path(str(target) + suffix)
    link = os.link
    def race(src, dst, *args, **kwargs):
        result = link(src, dst, *args, **kwargs)
        if Path(dst) == (target if phase == 'database' else sidecar(target)):
            foreign.write_bytes(b'foreign sidecar')
        return result
    monkeypatch.setattr(module.os, 'link', race)
    with pytest.raises(FileExistsError):
        getattr(module, operation)(source if operation == 'backup_database' else saved, target)
    assert foreign.read_bytes() == b'foreign sidecar'
    assert not target.exists() and not sidecar(target).exists()
    assert not list(tmp_path.glob('.*.tmp*'))


@pytest.mark.parametrize('operation', ['backup_database', 'restore_database'])
@pytest.mark.parametrize('fail', [False, True])
def test_wal_image_leaves_no_owned_staging_sidecars(source, tmp_path, monkeypatch, operation, fail):
    module = api()
    # Closed, checkpointed WAL-mode main image: the header retains WAL mode.
    with sqlite3.connect(source) as db:
        db.execute('PRAGMA journal_mode=WAL')
    db.close()
    saved = tmp_path / 'saved.db'
    if operation == 'restore_database':
        saved.write_bytes(source.read_bytes())
        manifest = dict(format_version=1, created_at='2026-12-02T00:00:00+00:00',
                        sha256=hashlib.sha256(saved.read_bytes()).hexdigest(),
                        schema_version=SCHEMA_VERSION,
                        table_counts={t: len(rows) for t, rows in contents(source).items()})
        sidecar(saved).write_text(json.dumps(manifest), encoding='utf-8')
    target = tmp_path / 'wal output.db'
    if fail:
        def reject_publication(*args):
            raise OSError('injected')
        monkeypatch.setattr(module, '_publish', reject_publication)
        with pytest.raises(OSError):
            getattr(module, operation)(source if operation == 'backup_database' else saved, target)
        assert not target.exists() and not sidecar(target).exists()
    else:
        getattr(module, operation)(source if operation == 'backup_database' else saved, target)
        assert contents(target) == contents(source)
    assert not list(tmp_path.glob('.*.tmp*'))


def test_cli_json_explicit_paths_safe_errors_and_stop_help(source, tmp_path):
    module = api()
    command = [sys.executable, '-m', 'back.tools.backup']
    root = Path(module.__file__).resolve().parents[2]
    target = tmp_path / 'cli backup.db'
    restored = tmp_path / 'cli restored.db'
    for operation, origin, destination in [('backup', source, target), ('restore', target, restored)]:
        result = subprocess.run([*command, operation, '--source', str(origin), '--destination', str(destination)], cwd=root, capture_output=True, text=True)
        assert result.returncode == 0, result.stderr
        assert json.loads(result.stdout)['destination'] == str(destination)
    assert contents(restored) == contents(source)
    error = subprocess.run([*command, 'backup', '--source', str(tmp_path / 'missing'), '--destination', str(tmp_path / 'none')], cwd=root, capture_output=True, text=True)
    assert error.returncode != 0
    assert 'Traceback' not in error.stderr
    assert json.loads(error.stderr)['error']
    for args in [[], ['restore'], ['restore', '--help'], ['--help']]:
        result = subprocess.run([*command, *args], cwd=root, capture_output=True, text=True)
        if '--help' in args:
            assert 'stop' in result.stdout.lower()
        else:
            assert result.returncode != 0
