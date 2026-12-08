"""Thin AI-evaluation HTTP dispatch; EvalService owns validation and transactions."""
from urllib.parse import parse_qs

from back.app.llm import client, registry
from back.app.services import case_compare
from back.app.services.eval_executor import ExecutorService
from back.app.services.eval_workflow import NOTICE, EvalService, compare, report


def ping(slot_id):
    """Prove one slot answers before spending a full generation on it."""
    slot = registry.require(slot_id)
    result = client.ping(slot)
    return {'slot': slot['id'], 'label': slot['label'], 'model': result['model'],
            'duration_ms': result['duration_ms'], 'usage': result['usage'],
            'thinking': slot['thinking'], 'text': result['text'][:60],
            'notice': '只验证这个槽位能返回正文；它不代表生成或评审质量。'}


def dispatch(store, method, parsed, data=None):
    try:
        return _dispatch(store, method, parsed, data)
    except KeyError:
        from back.app.api.server import NotFoundError
        raise NotFoundError() from None


def _dispatch(store, method, parsed, data=None):
    path = parsed.path
    if path == '/api/compare':
        if method != 'POST':
            raise ValueError('对比只支持 POST')
        if data is None or set(data) != {'mine', 'ai'}:
            raise ValueError('对比需要且只需要 mine 与 ai 两个用例数组')
        return 200, case_compare.compare(data['mine'], data['ai'])
    if not (path == '/api/eval' or path.startswith('/api/eval/')):
        return None
    parts = [item for item in path.split('/') if item]
    if path == '/api/eval/executions':
        query = parse_qs(parsed.query, keep_blank_values=True)
        unknown = set(query) - {'run_id'}
        if unknown:
            raise ValueError('执行记录只支持 run_id 参数')
        executor = ExecutorService(store)
        if method == 'GET':
            values = query.get('run_id') or [None]
            return 200, executor.history(values[0], limit=20)
        if method == 'POST':
            if query:
                raise ValueError('提交执行不接受 query 参数')
            return 200, executor.run(data)
        return None
    if parsed.query:
        raise ValueError('评测接口不接受 query 参数')
    service = EvalService(store)
    if method == 'GET':
        if path == '/api/eval/models':
            return 200, {'slots': registry.public(), 'notice': NOTICE}
        if path == '/api/eval/runs':
            return 200, {'runs': service.listing()}
        if len(parts) == 4 and parts[:3] == ['api', 'eval', 'runs'] and parts[3]:
            return 200, service.get(parts[3])
        if len(parts) == 5 and parts[:3] == ['api', 'eval', 'models'] and parts[4] == 'ping':
            return 200, ping(parts[3])
        if len(parts) == 5 and parts[:3] == ['api', 'eval', 'runs'] and parts[4] == 'report':
            if parse_qs(parsed.query, keep_blank_values=True):
                raise ValueError('单条报告不接受查询参数')
            return 200, report([service.get(parts[3])])
        return None
    if method == 'POST':
        if path == '/api/eval/runs':
            return 202, service.start(data)
        if path == '/api/eval/compare':
            if not isinstance(data, dict) or set(data) != {'run_a', 'run_b'}:
                raise ValueError('对比需要且只需要 run_a 与 run_b')
            first, second = service.get(data['run_a']), service.get(data['run_b'])
            for record in (first, second):
                if record['status'] != 'completed':
                    raise ValueError('两次评测都完成后才能对比')
            return 200, compare(first, second)
        if len(parts) == 5 and parts[:3] == ['api', 'eval', 'suggestions'] and parts[3]:
            action = parts[4]
            if action == 'accept':
                return 200, service.accept(parts[3], data)
            if action == 'reject':
                return 200, service.reject(parts[3], data)
            raise ValueError('只支持 accept 或 reject')
        return None
    return None
