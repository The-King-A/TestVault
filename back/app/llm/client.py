"""Bounded OpenAI-compatible chat transport used by generation and judging."""
import http.client
import json
import time
import urllib.error
import urllib.request
from urllib.parse import urlsplit

MAX_RESPONSE = 2_000_000
GENERIC = '模型请求失败或返回格式异常；请检查模型配置与网络（服务端不保存敏感响应）'


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def payload(slot, messages, max_tokens=None, temperature=None, json_mode=None):
    """DeepSeek chat body: thinking mode and JSON output are independent switches."""
    thinking = slot.get('thinking', 'enabled')
    body = {'model': slot['model'], 'messages': messages,
            'max_tokens': slot['max_tokens'] if max_tokens is None else max_tokens}
    if thinking == 'disabled':
        # Thinking mode ignores temperature, so only send it when thinking is off.
        body['thinking'] = {'type': 'disabled'}
        body['temperature'] = slot['temperature'] if temperature is None else temperature
    elif slot.get('reasoning_effort'):
        body['thinking'] = {'type': 'enabled'}
        body['reasoning_effort'] = slot['reasoning_effort']
    want_json = slot.get('json_mode') if json_mode is None else json_mode
    if want_json:
        body['response_format'] = {'type': 'json_object'}
    return body


def complete(slot, messages, max_tokens=None, temperature=None, json_mode=None):
    """Return {text, model, usage, duration_ms, host}; raise ValueError with Chinese text."""
    if not isinstance(messages, list) or not messages:
        raise ValueError('messages 不能为空')
    body = payload(slot, messages, max_tokens, temperature, json_mode)
    request = urllib.request.Request(
        slot['base_url'] + '/chat/completions', data=json.dumps(body).encode(),
        headers={'Authorization': 'Bearer ' + slot['api_key'], 'Content-Type': 'application/json'})
    started = time.perf_counter()
    try:
        with urllib.request.build_opener(_NoRedirect()).open(request, timeout=slot['timeout']) as response:
            raw = response.read(MAX_RESPONSE + 1)
    except urllib.error.HTTPError as error:
        detail = ''
        try:
            detail = error.read(400).decode('utf-8', 'replace')
        except Exception:
            detail = ''
        raise ValueError(_http_message(error.code, detail)) from None
    except (OSError, http.client.HTTPException):
        raise ValueError(GENERIC) from None
    elapsed = round((time.perf_counter() - started) * 1000)
    if len(raw) > MAX_RESPONSE:
        raise ValueError('模型响应过大，已拒绝保存')
    try:
        parsed = json.loads(raw)
        message = parsed['choices'][0]['message']
    except (json.JSONDecodeError, KeyError, IndexError, TypeError):
        raise ValueError(GENERIC) from None
    text = message.get('content') if isinstance(message, dict) else None
    if not isinstance(text, str):
        raise ValueError(GENERIC)
    if not text.strip():
        reasoning = message.get('reasoning_content') or ''
        reason = parsed['choices'][0].get('finish_reason')
        if reasoning:
            raise ValueError(
                f'模型把 {len(reasoning)} 字推理过程用光了 max_tokens（finish_reason={reason}），'
                '没有留下正文；请在该槽位把 thinking 设为 disabled，或调大 max_tokens 后重试')
        raise ValueError(f'模型返回空文本（finish_reason={reason}）；请检查槽位配置后重试')
    return {'text': text, 'model': parsed.get('model') or slot['model'],
            'usage': parsed.get('usage') if isinstance(parsed.get('usage'), dict) else {},
            'duration_ms': elapsed, 'host': urlsplit(slot['base_url']).hostname or slot['base_url']}


def _http_message(status, detail):
    if status in (401, 403):
        return '模型端点拒绝认证；请检查该槽位的 api_key 是否有效、是否与 base_url 匹配'
    if status == 404:
        return '模型端点不存在；请检查 base_url 是否包含正确的版本路径'
    if status == 429:
        return '模型端点触发限流；请稍后重试或降低并发'
    if status >= 500:
        return '模型端点暂时不可用；请稍后重试'
    excerpt = ' '.join(detail.split())[:180]
    return f'模型端点拒绝了这次请求（HTTP {status}）' + (f'：{excerpt}' if excerpt else '')


def ping(slot):
    return complete(slot, [{'role': 'user', 'content': '只回复两个字：可用'}], max_tokens=2048)
