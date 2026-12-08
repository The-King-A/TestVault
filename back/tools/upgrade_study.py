"""Explicit study v1 MySQL upgrade; never called at normal startup.

Stop all writers and retain a tested full SQL logical backup first. Reads only
existing process MYSQL_* environment (never .env, never password arguments).
MySQL DDL commits implicitly: partial failures require manual inspection and
backup recovery, never retry/repair or claimed transactional rollback.
"""
import argparse
from back.app.db.mysql import MySQLConfig
from back.app.db.study_schema import VERSION, upgrade_mysql


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.parse_args()
    try:
        upgrade_mysql(MySQLConfig.from_env())
    except (ValueError, RuntimeError):
        parser.exit(1, 'Study upgrade refused/failed; inspect schema and tested backup; partial DDL requires manual recovery\n')
    print(f'Study extension v{VERSION} created/verified; original and learning ledgers unchanged')


if __name__ == '__main__': main()
