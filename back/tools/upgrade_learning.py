"""Explicit MySQL learning extension upgrade (no normal-startup DDL).

Before running: stop writers and take a tested full MySQL SQL logical backup.
Use the existing process MYSQL_* environment; never reads .env or accepts a
password argument. MySQL DDL implicitly commits. Partial failure is refused on
retry and requires manual inspection/recovery from backup, not auto-rollback.
"""
import argparse
from back.app.db.mysql import MySQLConfig
from back.app.db.learning_schema import upgrade_mysql


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.parse_args()
    try:
        upgrade_mysql(MySQLConfig.from_env())
    except (ValueError, RuntimeError):
        parser.exit(1, 'Learning upgrade refused/failed; inspect schema and backup; partial DDL requires manual recovery\n')
    print('Learning extension v1 created/verified; original schema ledger unchanged')


if __name__ == '__main__': main()
