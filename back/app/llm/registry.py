"""Named model slots. Keys stay local: never exported, never returned by the API."""
import json
import os
import re
from copy import deepcopy
from pathlib import Path

from back.app.config import PROJECT_ROOT

DEFAULT_CONFIG = PROJECT_ROOT / 'data' / 'models.json'
SLOT_ID = re.compile(r'^[a-z0-9][a-z0-9_-]{0,39}$')
LIMITS = {'temperature': (0.0, 2.0), 'max_tokens': (256, 32000), 'timeout': (5, 600)}


def _text(value, name, limit=2000):
    if not isinstance(value, str) or not value.strip() or len(value) > limit:
        raise ValueError(f'{name} must be non-empty text up to {limit} characters')
    return value.strip()


def _number(value, name):
    if type(value) not in (int, float):
        raise ValueError(f'{name} must be a number')
    low, high = LIMITS[name]
    if not low <= value <= high:
        raise ValueError(f'{name} must be between {low} and {high}')
    return value


def _slot(raw, index):
    if not isinstance(raw, dict):
        raise ValueError(f'model slot #{index} must be an object')
    unknown = set(raw) - {'id', 'label', 'base_url', 'model', 'api_key', 'api_key_env',
                          'temperature', 'max_tokens', 'timeout', 'json_mode',
                          'thinking', 'reasoning_effort'}
    if unknown:
        raise ValueError(f'model slot #{index} has unknown fields: {sorted(unknown)}')
    slot_id = _text(raw.get('id'), 'slot id', 40)
    if not SLOT_ID.match(slot_id):
        raise ValueError('slot id must be lower-case letters, digits, dash or underscore')
    base = _text(raw.get('base_url'), 'base_url')
    if not base.startswith(('https://', 'http://localhost:', 'http://127.0.0.1:')):
        raise ValueError('base_url must be HTTPS or a loopback HTTP endpoint')
    key = raw.get('api_key')
    env = raw.get('api_key_env')
    if env is not None:
        env = _text(env, 'api_key_env', 100)
        key = os.getenv(env, '').strip()
    key = _text(key, 'api_key (or api_key_env)', 300)
    json_mode = raw.get('json_mode', False)
    if not isinstance(json_mode, bool):
        raise ValueError('json_mode must be a boolean')
    thinking = raw.get('thinking', 'enabled')
    if thinking not in ('enabled', 'disabled'):
        raise ValueError('thinking must be enabled or disabled')
    effort = raw.get('reasoning_effort')
    if effort is not None and effort not in ('low', 'high', 'max'):
        raise ValueError('reasoning_effort must be low, high or max')
    return {'id': slot_id, 'label': _text(raw.get('label', slot_id), 'label', 80),
            'base_url': base.rstrip('/'), 'model': _text(raw.get('model'), 'model', 200),
            'api_key': key, 'temperature': _number(raw.get('temperature', 0.2), 'temperature'),
            'max_tokens': int(_number(raw.get('max_tokens', 4000), 'max_tokens')),
            'timeout': int(_number(raw.get('timeout', 120), 'timeout')), 'json_mode': json_mode,
            'thinking': thinking, 'reasoning_effort': effort}


def config_path(path=None):
    return Path(path or os.getenv('AI_MODELS_FILE') or DEFAULT_CONFIG)


def load(path=None):
    """Return {slot_id: slot} from the local config file; secrets stay in memory."""
    target = config_path(path)
    try:
        payload = json.loads(target.read_text(encoding='utf-8'))
    except FileNotFoundError:
        raise ValueError(f'没有找到模型配置文件 {target.name}；请先按文档创建 data/models.json') from None
    except json.JSONDecodeError:
        raise ValueError('模型配置文件不是合法 JSON；请检查 data/models.json') from None
    if not isinstance(payload, dict) or not isinstance(payload.get('slots'), list) or not payload['slots']:
        raise ValueError('模型配置文件需要包含非空的 slots 数组')
    result = {}
    for index, raw in enumerate(payload['slots']):
        slot = _slot(raw, index)
        if slot['id'] in result:
            raise ValueError(f'slot id 重复：{slot["id"]}')
        result[slot['id']] = slot
    return result


def slots(path=None):
    return load(path)


def require(slot_id, path=None):
    if not isinstance(slot_id, str) or not slot_id.strip():
        raise ValueError('model slot must be a non-empty text')
    table = load(path)
    slot = table.get(slot_id.strip())
    if slot is None:
        raise ValueError(f'模型槽位 {slot_id} 不存在；可用：{", ".join(sorted(table))}')
    return slot


def public(path=None):
    """Descriptions without credentials, for the UI and for run evidence."""
    table = load(path)
    return [{'id': slot['id'], 'label': slot['label'], 'model': slot['model'],
             'host': slot['base_url'].split('/')[2] if '://' in slot['base_url'] else slot['base_url'],
             'max_tokens': slot['max_tokens'], 'thinking': slot['thinking'],
             'reasoning_effort': slot['reasoning_effort']}
            for slot in (table[key] for key in sorted(table))]


def mask(slot):
    return deepcopy({key: slot[key] for key in ('id', 'label', 'model', 'base_url')})
