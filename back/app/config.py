"""Repository-relative static paths. Runtime database uses MYSQL_* environment.

DEFAULT_DATABASE is retained for explicit SQLite tooling only; startup never
selects it implicitly and never falls back to it after a MySQL error.
"""
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_DATABASE = PROJECT_ROOT / "data" / "workbench.db"
FRONT_ROOT = PROJECT_ROOT / "front"
