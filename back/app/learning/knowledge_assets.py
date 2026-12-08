"""Reviewable lesson body text (content/examples/pitfalls) for catalog lessons.

Kept separate from catalog.json: the catalog carries course structure and
teaching supplements, while this file carries the canonical asset body shown as
基础正文 / 基础示例 / 基础易错. Loader is read-only, validates plain text and
never touches a database.
"""
import copy
import json
from pathlib import Path
import re

ASSETS_PATH = Path(__file__).with_name("knowledge_assets.json")
_TAG = re.compile(r"<\s*(?:/?\s*[A-Za-z][^>]*|!--[\s\S]*?--|![A-Za-z][^>]*)>")
FIELDS = ("content", "examples", "pitfalls")
LIMITS = {"content": (200, 6000), "examples": (80, 3000)}
MAX_PITFALLS = 8
MAX_PITFALL_LENGTH = 400


def _text(value, location):
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"Invalid knowledge assets: {location}")
    if _TAG.search(value):
        raise ValueError(f"Invalid knowledge assets: plain text required at {location}")


def _check(item, location):
    if not isinstance(item, dict) or set(item) != set(FIELDS):
        raise ValueError(f"Invalid knowledge assets: fields at {location}")
    for field in ("content", "examples"):
        _text(item[field], f"{location}.{field}")
        low, high = LIMITS[field]
        if not low <= len(item[field]) <= high:
            raise ValueError(f"Invalid knowledge assets: length at {location}.{field}")
    pitfalls = item["pitfalls"]
    if not isinstance(pitfalls, list) or not 1 <= len(pitfalls) <= MAX_PITFALLS:
        raise ValueError(f"Invalid knowledge assets: pitfalls at {location}")
    for pitfall in pitfalls:
        _text(pitfall, f"{location}.pitfalls")
        if len(pitfall) > MAX_PITFALL_LENGTH:
            raise ValueError(f"Invalid knowledge assets: pitfall length at {location}")


def load_assets() -> dict:
    """Read and validate a fresh nested copy; never reads databases or env."""
    try:
        data = json.loads(ASSETS_PATH.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise ValueError("Invalid knowledge assets: cannot read JSON") from exc
    if not isinstance(data, dict) or not data:
        raise ValueError("Invalid knowledge assets: root object required")
    for lesson_id, item in data.items():
        if not isinstance(lesson_id, str) or not re.fullmatch(r"K\d{2}", lesson_id):
            raise ValueError("Invalid knowledge assets: lesson id")
        _check(item, lesson_id)
    return copy.deepcopy(data)


def lesson_body(catalog_id: str) -> dict:
    """Return the reviewed body for one catalog lesson id (e.g. K07)."""
    assets = load_assets()
    if catalog_id not in assets:
        raise ValueError(f"Invalid knowledge assets: missing {catalog_id}")
    return assets[catalog_id]
