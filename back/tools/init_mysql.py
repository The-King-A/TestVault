"""Initialize an empty MySQL target safely; never imports historical SQLite data.

Usage: python -m back.tools.init_mysql [--seed]
Configure MYSQL_HOST, MYSQL_PORT, MYSQL_USER, MYSQL_PASSWORD, MYSQL_DATABASE
in the process environment. Create database ai_test_revelution separately in
MySQL Workbench using utf8mb4 / utf8mb4_0900_bin. No password CLI flag exists.
"""
import argparse
from back.app.db.mysql import MySQLConfig, initialize, create_database


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--seed',action='store_true',help='import only built-in knowledge/scenarios once')
    parser.add_argument('--create-database',action='store_true',help='create authorized database if absent; never alter existing tables')
    args=parser.parse_args()
    try:
        config=MySQLConfig.from_env()
        if args.create_database: create_database(config)
        initialize(config,seed=args.seed)
    except (ValueError,RuntimeError) as exc:
        parser.exit(1,f'{exc}\n')
    print('MySQL schema initialized/verified; no historical data imported')


if __name__=='__main__': main()
