"""Explicit, reviewable fill of lesson bodies into an already upgraded database.

Fills knowledge_nodes.content / examples / pitfalls field by field, and only
where that field is empty or still holds the historical placeholder string. Any
field a user already wrote is left untouched and reported. Every write bumps the
asset version and appends an asset_revisions row, so the change is auditable and
reversible from history. Default is a dry run; ``--apply`` writes in one
transaction and refuses on any version drift.

Usage:
  python -m back.tools.fill_knowledge_content --database PATH [--apply]
  python -m back.tools.fill_knowledge_content [--apply]        # MYSQL_* env

Stop writers (or use an isolated preview database) and keep a tested backup first.
"""
import argparse
import json
import sqlite3
import uuid
from datetime import datetime, timezone

from back.app.learning.catalog import load_catalog
from back.app.learning.knowledge_assets import load_assets
from back.app.learning.study_mapping import CATALOG_MAPPING

PLACEHOLDER = 'Source: learning/catalog.json '
BODY_FIELDS = ('content', 'examples', 'pitfalls')


def _desired(body):
    return dict(content=body['content'], examples=body['examples'],
                pitfalls='\n'.join(body['pitfalls']))


def _fillable(value, catalog_id):
    """True when this single field is empty or unchanged from the placeholder."""
    text = (value or '').strip()
    if not text:
        return True
    return text.startswith(PLACEHOLDER + catalog_id + ';')


def plan(db, catalog=None, bodies=None):
    """Return per-asset field decisions without writing anything."""
    catalog = catalog or load_catalog()
    bodies = bodies or load_assets()
    rows = {r['id']: dict(r) for r in db.execute(
        'SELECT id,title,summary,content,examples,pitfalls,version,status FROM knowledge_nodes')}
    decisions = []
    for item in catalog['knowledge']:
        cid = item['id']
        kid = CATALOG_MAPPING[cid]
        row = rows.get(kid)
        if row is None:
            decisions.append(dict(catalog_id=cid, id=kid, action='skip', reason='asset missing', fields={}))
            continue
        if row['status'] != 'active':
            decisions.append(dict(catalog_id=cid, id=kid, action='skip', reason='archived', fields={}))
            continue
        wanted = _desired(bodies[cid])
        changes = {field: value for field, value in wanted.items()
                   if _fillable(row[field], cid) and value != (row[field] or '')}
        kept = [field for field in BODY_FIELDS if field not in changes]
        if not changes:
            decisions.append(dict(catalog_id=cid, id=kid, action='skip', fields={},
                                  reason='body already reviewed' if kept else 'already filled'))
            continue
        decisions.append(dict(catalog_id=cid, id=kid, action='fill', fields=sorted(changes),
                              kept=kept, version=row['version']))
    return decisions


def _snapshot(db, kid, values, version, now):
    """Rebuild the full revision body so history stays self-describing."""
    row = dict(db.execute('SELECT * FROM knowledge_nodes WHERE id=?', (kid,)).fetchone())
    row.update(values or {}, version=version, updated_at=now)
    for field in ('related_ids', 'prerequisite_ids', 'contrast_ids', 'clause_ids'):
        row[field] = []
    relations = {}
    for link in db.execute('SELECT target_id,relation_type FROM knowledge_relations WHERE source_id=?', (kid,)):
        relations.setdefault(link['relation_type'], []).append(link['target_id'])
    for field, relation in (('related_ids', 'related'), ('prerequisite_ids', 'prerequisite'),
                            ('contrast_ids', 'contrast')):
        row[field] = sorted(relations.get(relation, []))
    row['clause_ids'] = sorted(r[0] for r in db.execute(
        'SELECT clause_id FROM knowledge_clause_links WHERE knowledge_id=?', (kid,)))
    return row


def fill(db, decisions, bodies=None):
    """Apply the resolved plan inside the caller's transaction; return a receipt."""
    bodies = bodies or load_assets()
    now = datetime.now(timezone.utc).isoformat()
    applied = []
    for decision in decisions:
        if decision['action'] != 'fill':
            continue
        wanted = _desired(bodies[decision['catalog_id']])
        values = {field: wanted[field] for field in decision['fields']}
        current = db.execute('SELECT version,status,content,examples,pitfalls FROM knowledge_nodes WHERE id=?',
                             (decision['id'],)).fetchone()
        if current is None:
            raise ValueError('asset disappeared during fill')
        if current['version'] != decision['version'] or current['status'] != 'active':
            raise ValueError('asset changed during fill; nothing was written')
        for field in decision['fields']:
            if not _fillable(current[field], decision['catalog_id']):
                raise ValueError('asset body changed during fill; nothing was written')
        version = current['version'] + 1
        assignments = ','.join(field + '=?' for field in values)
        db.execute(f'UPDATE knowledge_nodes SET {assignments},updated_at=?,version=? WHERE id=? AND version=?',
                   tuple(values[field] for field in values) + (now, version, decision['id'], current['version']))
        body = _snapshot(db, decision['id'], values, version, now)
        db.execute('INSERT INTO asset_revisions(id,asset_type,asset_id,version,body_json,created_at,change_reason) '
                   'VALUES (?,?,?,?,?,?,?)',
                   (uuid.uuid4().hex, 'knowledge', decision['id'], version,
                    json.dumps(body, ensure_ascii=False, allow_nan=False), now,
                    'Fill reviewed lesson body from learning/knowledge_assets.json (' + decision['catalog_id'] + ')'))
        applied.append(dict(id=decision['id'], catalog_id=decision['catalog_id'],
                            from_version=current['version'], to_version=version,
                            fields=decision['fields']))
    return dict(applied=applied, filled=len(applied))


def run(store, apply=False):
    from back.app.db.study_schema import extension_present
    with store.connect() as db:
        store.dialect.begin(db, write=apply)
        if not extension_present(db, store.dialect.name):
            raise ValueError('Study extension missing; run the explicit study upgrade first')
        if store.dialect.name == 'mysql':
            # Serialize writers before the planning read builds the snapshot.
            db.execute('SELECT id FROM knowledge_nodes ORDER BY id FOR UPDATE').fetchall()
        decisions = plan(db)
        if not apply:
            return dict(dry_run=True, decisions=decisions)
        receipt = fill(db, decisions)
        receipt['dry_run'] = False
        receipt['decisions'] = decisions
        return receipt


def _store(path):
    if path:
        from back.app.db.repositories.store import Store
        return Store(path)
    from types import SimpleNamespace
    from back.app.db.dialects import MySQLDialect
    from back.app.db.mysql import MySQLConfig, MySQLDatabase
    database = MySQLDatabase(MySQLConfig.from_env())
    return SimpleNamespace(dialect=MySQLDialect(), connect=database.connect)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--database', help='SQLite database path; omit to use MYSQL_* env')
    parser.add_argument('--apply', action='store_true', help='write changes (default: dry run)')
    args = parser.parse_args(argv)
    try:
        result = run(_store(args.database), apply=args.apply)
    except (ValueError, RuntimeError, sqlite3.DatabaseError) as error:
        parser.exit(1, 'Knowledge body fill refused/failed: %s\n' % error)
    if result['dry_run']:
        planned = [d for d in result['decisions'] if d['action'] == 'fill']
        print('Dry run: %d asset(s) would be filled; %d skipped.'
              % (len(planned), len(result['decisions']) - len(planned)))
        for decision in planned:
            print('  fill %s (%s) v%s fields=%s'
                  % (decision['id'], decision['catalog_id'], decision['version'],
                     ','.join(decision['fields'])))
        for decision in result['decisions']:
            if decision['action'] != 'fill':
                print('  skip %s (%s): %s'
                      % (decision['id'], decision['catalog_id'], decision['reason']))
        return 0
    print('Filled %d asset(s).' % result['filled'])
    for item in result['applied']:
        print('  %s (%s) v%s -> v%s fields=%s'
              % (item['id'], item['catalog_id'], item['from_version'], item['to_version'],
                 ','.join(item['fields'])))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
