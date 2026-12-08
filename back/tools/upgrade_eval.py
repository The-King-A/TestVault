"""Explicit upgrade for the AI evaluation extension tables.

The evaluation extension is never created at request time. Run this once per
database after taking a tested backup; re-running is a no-op.

Usage:
  python -m back.tools.upgrade_eval --database PATH
  python -m back.tools.upgrade_eval                 # MYSQL_* environment
"""
import argparse
import json
import sqlite3
from pathlib import Path

from back.app.db import eval_schema
from back.app.db.repositories.store import Store


def _store(database):
    if database:
        path = Path(database)
        if not path.exists():
            raise ValueError(f'数据库不存在：{path}')
        return Store(path)
    return Store()


def run(store):
    with store.connect() as db:
        store.dialect.begin(db, write=True)
        result = eval_schema.upgrade(db, store.dialect.name)
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description='安装 AI 评测扩展表（幂等）')
    parser.add_argument('--database', help='SQLite 数据库路径；省略则使用 MYSQL_* 环境变量')
    args = parser.parse_args(argv)
    try:
        result = run(_store(args.database))
    except (ValueError, RuntimeError, sqlite3.DatabaseError) as error:
        parser.exit(1, 'AI 评测扩展升级失败：%s\n' % error)
    print(json.dumps({'ok': True, 'created_tables': result['created'],
                      'version': result['version'], 'checksum': result['checksum']}, ensure_ascii=False))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
