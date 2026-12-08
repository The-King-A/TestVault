"""Offline SQLite backup/restore, with no default database or network activity.

Usage: python -m back.tools.backup {backup,restore} --source PATH --destination PATH
Stop the application and all writers first. To replace a current database, stop
it, back it up separately, then explicitly select a NEW restore destination.
The completion marker is always <destination>.manifest.json, published last.
No attachments are supported. Both files must be kept together.
"""
import argparse
from contextlib import closing
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import shutil
import sqlite3
import sys
import tempfile

from back.app.db.migrations.runner import SCHEMA_VERSION, _schema, _indexes

FORMAT_VERSION = 1


def _manifest_path(path):
    return Path(str(path) + '.manifest.json')


def _sqlite_sidecars(path):
    return [Path(str(path) + suffix) for suffix in ('-wal', '-shm', '-journal')]


def _refuse_sidecars(path):
    if any(os.path.lexists(sidecar) for sidecar in _sqlite_sidecars(path)):
        raise FileExistsError('Destination SQLite sidecar already exists')


def _readonly(path, *, immutable=False):
    # Only private, fully written stages are immutable. A live source must still
    # honor SQLite WAL and locking; it never receives immutable=1.
    uri = path.resolve().as_uri() + '?mode=ro' + ('&immutable=1' if immutable else '')
    db = sqlite3.connect(uri, uri=True, timeout=30)
    db.execute('PRAGMA foreign_keys=ON')
    db.execute('PRAGMA busy_timeout=30000')
    db.execute('PRAGMA query_only=ON')
    return db


def _objects(db):
    return {(kind, name): ' '.join(sql.split()) for kind, name, sql in db.execute(
        "SELECT type,name,sql FROM sqlite_master WHERE sql IS NOT NULL AND name NOT GLOB 'sqlite_*'")}


def _validate(db):
    """Recognize the actual schema, not merely a claimed migration version."""
    sql = (Path(__file__).resolve().parents[1] / 'app' / 'db' / 'migrations' / 'schema.sql').read_text(encoding='utf-8')
    with closing(sqlite3.connect(':memory:')) as reference:
        reference.row_factory = sqlite3.Row
        _schema(reference, sql)
        _indexes(reference)
        expected = _objects(reference)
    actual = _objects(db)
    if ('table', 'records') in actual:
        # Task 1 retains the original forensic table, with these readonly guards.
        columns = [(r[1], r[2].upper()) for r in db.execute('PRAGMA table_info(records)')]
        if columns != [('id', 'TEXT'), ('kind', 'TEXT'), ('body', 'TEXT')]:
            raise ValueError('Unrecognized legacy records schema')
        expected[('table', 'records')] = actual[('table', 'records')]
        for operation in ('INSERT', 'UPDATE', 'DELETE'):
            name = 'legacy_records_no_' + operation.lower()
            expected[('trigger', name)] = (
                f"CREATE TRIGGER {name} BEFORE {operation} ON records BEGIN SELECT RAISE(ABORT,'legacy records are read-only'); END")
    if actual != expected:
        raise ValueError('Unrecognized database schema')
    versions = db.execute('SELECT version,checksum FROM schema_migrations').fetchall()
    if versions != [(SCHEMA_VERSION, hashlib.sha256(sql.encode('utf-8')).hexdigest())]:
        raise ValueError('Unsupported database schema version or checksum')
    if db.execute('PRAGMA integrity_check').fetchall() != [('ok',)]:
        raise ValueError('Database integrity check failed')
    if db.execute('PRAGMA foreign_key_check').fetchall():
        raise ValueError('Database foreign key check failed')
    tables = sorted(name for kind, name in actual if kind == 'table')
    return {name: db.execute(f'SELECT count(*) FROM "{name}"').fetchone()[0] for name in tables}


def _hash(path):
    digest = hashlib.sha256()
    with path.open('rb') as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b''):
            digest.update(block)
    return digest.hexdigest()


def _read_manifest(path):
    try:
        value = json.loads(path.read_text(encoding='utf-8'))
    except (ValueError, UnicodeError) as exc:
        raise ValueError('Invalid backup manifest JSON') from exc
    if not isinstance(value, dict):
        raise ValueError('Invalid backup manifest')
    for key, version in [('format_version', FORMAT_VERSION), ('schema_version', SCHEMA_VERSION)]:
        if type(value.get(key)) is not int or value[key] != version:
            raise ValueError('Unsupported manifest ' + key)
    checksum = value.get('sha256')
    if not isinstance(checksum, str) or len(checksum) != 64 or any(c not in '0123456789abcdef' for c in checksum):
        raise ValueError('Invalid manifest checksum')
    counts = value.get('table_counts')
    if not isinstance(counts, dict) or not counts or any(type(n) is not int or n < 0 for n in counts.values()):
        raise ValueError('Invalid manifest table counts')
    try:
        at = datetime.fromisoformat(value['created_at'])
        if at.tzinfo is None or at.utcoffset().total_seconds() != 0:
            raise ValueError('UTC timestamp required')
    except (KeyError, TypeError, ValueError) as exc:
        raise ValueError('Invalid manifest creation time') from exc
    return value


def _new_temp(destination):
    fd, name = tempfile.mkstemp(prefix='.' + destination.name + '.', suffix='.tmp', dir=destination.parent)
    os.close(fd)
    return Path(name)


def _remove_owned(path, original):
    # Never remove a pathname that another process replaced after publication.
    try:
        if os.path.samefile(path, original):
            path.unlink()
    except FileNotFoundError:
        pass


def _publish(stage, manifest_stage, destination):
    marker = _manifest_path(destination)
    published = False
    manifest_published = False
    try:
        # Atomic create-if-absent: unlike replace/rename this cannot overwrite a
        # target that appeared after preflight. Same-directory staging guarantees
        # one filesystem. Unsupported hard links fail closed, without fallback.
        _refuse_sidecars(destination)
        os.link(stage, destination)
        published = True
        _refuse_sidecars(destination)
        os.link(manifest_stage, marker)
        manifest_published = True
        _refuse_sidecars(destination)
    except BaseException:
        if manifest_published:
            _remove_owned(marker, manifest_stage)
        if published:
            _remove_owned(destination, stage)
        raise


def _transfer(source: Path, destination: Path, restore: bool) -> dict:
    source, destination = Path(source), Path(destination)
    marker = _manifest_path(destination)
    if os.path.lexists(destination) or os.path.lexists(marker):
        raise FileExistsError('Destination database or manifest already exists')
    _refuse_sidecars(destination)
    if not source.is_file():
        raise FileNotFoundError('Source database does not exist')
    # Parent must already exist: never create directories on invalid input.
    if not destination.parent.is_dir():
        raise FileNotFoundError('Destination directory does not exist')
    manifest = _read_manifest(_manifest_path(source)) if restore else None
    stages = []
    try:
        stage = _new_temp(destination)
        stages.append(stage)
        if restore:
            # Copy the exact checksummed bytes into an owned file first, then
            # validate that staged file to avoid a source validation/copy race.
            with source.open('rb') as origin, stage.open('wb') as output:
                shutil.copyfileobj(origin, output)
                output.flush()
                os.fsync(output.fileno())
            if _hash(stage) != manifest['sha256']:
                raise ValueError('Backup checksum mismatch')
        else:
            with closing(_readonly(source)) as origin:
                origin.execute('BEGIN')
                _validate(origin)
                with closing(sqlite3.connect(stage, timeout=30)) as target:
                    origin.backup(target)
        with closing(_readonly(stage, immutable=True)) as staged:
            counts = _validate(staged)
        if restore and counts != manifest['table_counts']:
            raise ValueError('Backup table count mismatch')
        complete = dict(format_version=FORMAT_VERSION,
                        created_at=datetime.now(timezone.utc).isoformat(),
                        sha256=_hash(stage), schema_version=SCHEMA_VERSION,
                        table_counts=counts)
        with stage.open('r+b') as stream:
            os.fsync(stream.fileno())
        manifest_stage = _new_temp(marker)
        stages.append(manifest_stage)
        with manifest_stage.open('w', encoding='utf-8', newline='\n') as stream:
            json.dump(complete, stream, ensure_ascii=False, sort_keys=True, indent=2)
            stream.write('\n')
            stream.flush()
            os.fsync(stream.fileno())
        _publish(stage, manifest_stage, destination)
        return dict(destination=str(destination), manifest=str(marker), **complete)
    finally:
        for path in stages:
            path.unlink(missing_ok=True)


def backup_database(source: Path, destination: Path) -> dict:
    """Back up an existing recognized database; stop all application writers first."""
    return _transfer(source, destination, restore=False)


def restore_database(backup: Path, destination: Path) -> dict:
    """Restore a verified backup to a new file; stop the application first."""
    return _transfer(backup, destination, restore=True)


def main(argv=None):
    safety = ('Stop the application and all writers first. Restore only to a new path; '
              'back up the current database separately before maintenance. No attachments.')
    parser = argparse.ArgumentParser(description=__doc__, epilog=safety)
    commands = parser.add_subparsers(dest='operation', required=True)
    for operation in ('backup', 'restore'):
        command = commands.add_parser(operation, description=safety)
        command.add_argument('--source', required=True, type=Path)
        command.add_argument('--destination', required=True, type=Path)
    args = parser.parse_args(argv)
    try:
        function = backup_database if args.operation == 'backup' else restore_database
        result = function(args.source, args.destination)
    except (OSError, sqlite3.Error, ValueError):
        # Avoid leaking SQL, filesystem details, or data through exception text.
        print(json.dumps({'error': 'Backup/restore failed: check paths, manifest, schema, integrity and destination availability.'}), file=sys.stderr)
        return 1
    print(json.dumps(result, ensure_ascii=False))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
