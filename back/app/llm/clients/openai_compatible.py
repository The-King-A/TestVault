"""Existing environment configuration and bounded OpenAI-compatible transport."""
import http.client
import json
import os
import urllib.request
import urllib.error

def config(model):
    if model not in ('A','B'):
        raise ValueError('model必须是A或B')
    result = {k:os.getenv(f'AI_{model}_{k}','').strip() for k in ('BASE_URL','MODEL','API_KEY')}
    if not all(result.values()):
        raise ValueError(f'模型{model}未配置，请设置服务端AI_{model}_BASE_URL、MODEL、API_KEY')
    if not result['BASE_URL'].startswith(('https://','http://localhost:','http://127.0.0.1:')):
        raise ValueError('模型地址必须为HTTPS或本地HTTP')
    return result

def completion(config, prompt):
    class NoRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, req, fp, code, msg, headers, newurl):
            return None
    req = urllib.request.Request(config['BASE_URL'].rstrip('/')+'/chat/completions',
          data=json.dumps({'model':config['MODEL'],'messages':[{'role':'user','content':prompt}], 'temperature':0.2}).encode(),
          headers={'Authorization':'Bearer '+config['API_KEY'],'Content-Type':'application/json'})
    try:
        with urllib.request.build_opener(NoRedirect()).open(req, timeout=45) as response:
            raw = response.read(2_000_001)
            if len(raw)>2_000_000:
                raise ValueError('模型响应过大')
            body = json.loads(raw)
        text = body['choices'][0]['message']['content']
        if not isinstance(text,str) or not text.strip():
            raise ValueError('模型返回空文本')
        return text
    except (OSError, http.client.HTTPException, KeyError, IndexError, TypeError, json.JSONDecodeError):
        raise ValueError('模型请求失败或响应格式异常；请检查配置及网络（不保存服务端敏感响应）') from None

