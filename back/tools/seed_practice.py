"""Explicit practice question seed for an already upgraded MySQL database.

Reads existing process MYSQL_* configuration through Store/MySQLConfig only.
Existing stable question IDs are preserved. No schema upgrade is performed.
"""
import argparse
import sqlite3

from back.app.db.repositories.store import Store
from back.app.learning.practice_seed import seed_questions


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.parse_args()
    try:
        count = seed_questions(Store())
    except (ValueError, RuntimeError, sqlite3.IntegrityError):
        parser.exit(1, 'Practice seed refused/failed; verify configuration and upgraded schema.' + chr(10))
    print(count)


if __name__ == '__main__':
    main()
