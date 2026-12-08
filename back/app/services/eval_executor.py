"""Execute a case against a real endpoint and record what happened.

The generated cases are prose, so nothing is executed unless a person attaches a
request spec to a case. A case without expectations is recorded as ``skipped`` —
never as a pass — because there is nothing to compare against.
"""
import json
import time
import urllib.error
import urllib.request
import uuid
from datetime import datetime, timezone

from back.app.db import eval_schema

TZ = timezone.utc
METHODS = ('GET', 'POST', 'PUT', 'PATCH', 'DELETE')
BODY_LIMIT = 200000
NOTICE = ('执行只覆盖你为用例填写的请求与断言；没有填写断言的用例记为「未执行」，不会被算作通过。'
          '请求会真的发到填写的地址，请只填自己可控的服务。')


class ExecutorUnavailableError(Exception):
    """The evaluation extension has not been installed on this database."""


def now():
    return datetime.now(TZ).isoformat(timespec='microseconds')


def _text(value, name, limit=40000, required=True):
    if not isinstance(value, str):
        raise ValueError(f'{name} 必须是文本')
    value = value.replace('\r\n', '\n').strip()
    if required and not value:
        raise ValueError(f'{name} 不能为空')
    if len(value) > limit:
        raise ValueError(f'{name} 超过 {limit} 字上限')
    return value


def _base_url(value):
    value = _text(value, '服务地址', 500).rstrip('/')
    if not value.startswith(('http://', 'https://')):
        raise ValueError('服务地址必须以 http:// 或 https:// 开头')
    if any(ch in value for ch in ' \t\n'):
        raise ValueError('服务地址不能包含空白字符')
    return value


def _spec(raw, case_count, seen):
    if not isinstance(raw, dict):
        raise ValueError('每条执行请求必须是对象')
    index = raw.get('case_index')
    if type(index) is not int or not 0 <= index < case_count:
        raise ValueError('case_index 必须是已有用例的下标')
    if index in seen:
        raise ValueError('同一条用例只能提交一次执行请求')
    seen.add(index)
    method = raw.get('method', 'GET')
    if method not in METHODS:
        raise ValueError('method 只支持 ' + '、'.join(METHODS))
    path = _text(raw.get('path', '/'), '路径', 2000)
    if not path.startswith('/'):
        raise ValueError('路径必须以 / 开头')
    body = raw.get('body')
    if body is not None and not isinstance(body, (dict, list)):
        raise ValueError('body 必须是 JSON 对象或数组')
    if body is not None and method in ('GET', 'DELETE'):
        raise ValueError(f'{method} 请求不能带 body')
    expect = raw.get('expect')
    if expect is None:
        expect = {}
    if not isinstance(expect, dict):
        raise ValueError('expect 必须是对象')
    unknown = set(expect) - {'status', 'json'}
    if unknown:
        raise ValueError('expect 只支持 status 与 json')
    status = expect.get('status')
    if status is not None and (type(status) is not int or not 100 <= status <= 599):
        raise ValueError('expect.status 必须是 100 到 599 的整数')
    wanted = expect.get('json')
    if wanted is not None:
        if not isinstance(wanted, dict) or not wanted:
            raise ValueError('expect.json 必须是非空对象')
        for key in wanted:
            if not isinstance(key, str) or not key.strip():
                raise ValueError('expect.json 的键必须是非空文本')
    return {'case_index': index, 'method': method, 'path': path, 'body': body,
            'expect': {'status': status, 'json': wanted}}


def lookup(payload, dotted):
    """Read ``a.b.0.c`` from parsed JSON; missing paths return a sentinel."""
    current = payload
    for part in dotted.split('.'):
        if isinstance(current, dict) and part in current:
            current = current[part]
        elif isinstance(current, list) and part.isdigit() and int(part) < len(current):
            current = current[int(part)]
        else:
            return _MISSING
    return current


class _Missing:
    def __repr__(self):
        return '<missing>'


_MISSING = _Missing()


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class ExecutorService:
    def __init__(self, store, opener=None):
        self.store = store
        self.opener = opener or urllib.request.build_opener(_NoRedirect)

    def _ensure(self):
        with self.store.connect() as db:
            if not eval_schema.extension_present(db, self.store.dialect.name):
                raise ExecutorUnavailableError('评测扩展未启用；请先运行 python -m back.tools.upgrade_eval 升级当前数据库')

    # ---- transport ----------------------------------------------------
    def _call(self, base_url, spec, timeout):
        url = base_url + spec['path']
        data = None
        headers = {'Accept': 'application/json'}
        if spec['body'] is not None:
            data = json.dumps(spec['body'], ensure_ascii=False).encode('utf-8')
            headers['Content-Type'] = 'application/json'
        request = urllib.request.Request(url, data=data, method=spec['method'], headers=headers)
        started = time.monotonic()
        try:
            with self.opener.open(request, timeout=timeout) as response:
                status = response.status
                raw = response.read(BODY_LIMIT + 1)
        except urllib.error.HTTPError as error:
            status = error.code
            raw = error.read(BODY_LIMIT + 1)
        elapsed = int((time.monotonic() - started) * 1000)
        text = raw[:BODY_LIMIT].decode('utf-8', 'replace')
        try:
            payload = json.loads(text)
        except json.JSONDecodeError:
            payload = None
        return {'http_status': status, 'duration_ms': elapsed, 'body': text[:1000], 'json': payload,
                'truncated': len(raw) > BODY_LIMIT}

    def _judge(self, spec, result):
        expect = spec['expect']
        if expect['status'] is None and expect['json'] is None:
            return 'skipped', [], [], '没有填写断言，因此只记录实际响应'
        matched, mismatched = [], []
        if expect['status'] is not None:
            (matched if result['http_status'] == expect['status'] else mismatched).append(
                {'field': 'status', 'expected': expect['status'], 'actual': result['http_status']})
        for key, wanted in (expect['json'] or {}).items():
            actual = lookup(result['json'], key) if result['json'] is not None else _MISSING
            entry = {'field': key, 'expected': wanted,
                     'actual': None if actual is _MISSING else actual}
            (matched if actual is not _MISSING and actual == wanted else mismatched).append(entry)
        return ('pass' if not mismatched else 'fail'), matched, mismatched, ''

    # ---- public -------------------------------------------------------
    def run(self, data):
        self._ensure()
        if not isinstance(data, dict):
            raise ValueError('执行请求必须是对象')
        unknown = set(data) - {'run_id', 'base_url', 'timeout', 'cases'}
        if unknown:
            raise ValueError('执行请求包含未知字段')
        run_id = _text(data.get('run_id'), 'run_id', 64)
        base_url = _base_url(data.get('base_url'))
        timeout = data.get('timeout', 8)
        if type(timeout) not in (int, float) or not 0.5 <= float(timeout) <= 30:
            raise ValueError('timeout 必须是 0.5 到 30 秒之间的数字')
        raw_cases = data.get('cases')
        if not isinstance(raw_cases, list) or not 1 <= len(raw_cases) <= 50:
            raise ValueError('cases 必须是 1 到 50 条执行请求')

        with self.store.connect() as db:
            self.store.dialect.begin(db)
            row = db.execute('SELECT id,status,cases_json FROM eval_runs WHERE id=?', (run_id,)).fetchone()
        if row is None:
            raise KeyError(run_id)
        if row['status'] != 'completed':
            raise ValueError('只有已完成的评测才能执行用例')
        stored = json.loads(row['cases_json'])
        cases = stored.get('cases') if isinstance(stored, dict) else []
        if not cases:
            raise ValueError('这条评测没有用例可执行')

        seen = set()
        specs = [_spec(item, len(cases), seen) for item in raw_cases]
        batch = uuid.uuid4().hex
        results = []
        for spec in specs:
            record = {'case_index': spec['case_index'],
                      'case_title': (cases[spec['case_index']] or {}).get('title', ''),
                      'method': spec['method'], 'path': spec['path'], 'expect': spec['expect'],
                      'status': 'error', 'http_status': None, 'duration_ms': 0,
                      'matched': [], 'mismatched': [], 'note': '', 'error': None,
                      'body': '', 'created_at': now()}
            try:
                outcome = self._call(base_url, spec, float(timeout))
                record.update(http_status=outcome['http_status'], duration_ms=outcome['duration_ms'],
                              body=outcome['body'])
                status, matched, mismatched, note = self._judge(spec, outcome)
                record.update(status=status, matched=matched, mismatched=mismatched, note=note)
            except Exception as error:  # transport failure is a recorded result, not a crash
                record['error'] = f'{type(error).__name__}: {error}'
            results.append(record)

        with self.store.connect() as db:
            self.store.dialect.begin(db, write=True)
            for item in results:
                db.execute('INSERT INTO eval_executions (id,batch_id,run_id,case_index,method,path,base_url,status,http_status,duration_ms,expect_json,actual_json,error,created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)',
                           (uuid.uuid4().hex, batch, run_id, item['case_index'], item['method'], item['path'],
                            base_url, item['status'], item['http_status'], item['duration_ms'],
                            json.dumps(item['expect'], ensure_ascii=False),
                            json.dumps({'matched': item['matched'], 'mismatched': item['mismatched'],
                                        'body': item['body'], 'note': item['note']}, ensure_ascii=False),
                            item['error'], item['created_at']))
        summary = {key: sum(1 for item in results if item['status'] == key)
                   for key in ('pass', 'fail', 'skipped', 'error')}
        return {'batch_id': batch, 'run_id': run_id, 'base_url': base_url, 'notice': NOTICE,
                'results': results, 'summary': summary}

    def history(self, run_id=None, limit=50):
        self._ensure()
        query = 'SELECT * FROM eval_executions'
        params = ()
        if run_id:
            query += ' WHERE run_id=?'
            params = (_text(run_id, 'run_id', 64),)
        query += ' ORDER BY created_at DESC, case_index ASC LIMIT ?'
        with self.store.connect() as db:
            self.store.dialect.begin(db)
            rows = [dict(r) for r in db.execute(query, params + (limit,))]
        batches = {}
        for row in rows:
            batch = batches.setdefault(row['batch_id'], {'batch_id': row['batch_id'], 'run_id': row['run_id'],
                                                         'base_url': row['base_url'], 'created_at': row['created_at'],
                                                         'summary': {'pass': 0, 'fail': 0, 'skipped': 0, 'error': 0},
                                                         'results': []})
            actual = json.loads(row['actual_json'])
            batch['summary'][row['status']] = batch['summary'].get(row['status'], 0) + 1
            batch['results'].append({'case_index': row['case_index'], 'method': row['method'], 'path': row['path'],
                                     'status': row['status'], 'http_status': row['http_status'],
                                     'duration_ms': row['duration_ms'], 'expect': json.loads(row['expect_json']),
                                     'matched': actual.get('matched', []), 'mismatched': actual.get('mismatched', []),
                                     'body': actual.get('body', ''), 'note': actual.get('note', ''),
                                     'error': row['error'], 'created_at': row['created_at']})
        for batch in batches.values():
            batch['results'].sort(key=lambda item: item['case_index'])
        return {'batches': list(batches.values())}
