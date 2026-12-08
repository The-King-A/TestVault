"""本地测试资产与模型运行记录；结构检查不等同于正确性验证。"""
import hashlib
import json
from urllib.parse import urlsplit
import time
from pathlib import Path
from back.app.config import DEFAULT_DATABASE
from back.app.llm.clients import openai_compatible
from back.app.llm.prompts.test_cases import build_prompt
from back.app.db.repositories.store import Store


class PersistenceError(Exception):
    """Run evidence could not be saved; the cause is for internal diagnosis only."""


def check_cases(cases, risks):
    titles = [str(c.get('title','')).strip() for c in cases]
    covered = sorted({c.get('risk') for c in cases if c.get('risk') in risks})
    return {'case_count':len(cases), 'missing_expected':[c.get('title','未命名') for c in cases if not str(c.get('expected','')).strip()],
            'duplicate_titles':sorted({t for t in titles if titles.count(t)>1}),
            'covered_risks':covered, 'uncovered_risks':[r for r in risks if r not in covered],
            'notice':'仅检查结构与自报风险标签。标签命中不代表用例有效，也不代表已经执行。'}


def required(data, key, limit=20000):
    value = data.get(key, '')
    if not isinstance(value, str) or not value.strip() or len(value)>limit:
        raise ValueError(f'{key}必须是非空文本，且不超过{limit}字符')
    return value.strip()


class Workbench:
    def __init__(self, path=None):
        self.path = Path(path) if path is not None else None
        self.store = Store(self.path)

    def connect(self):
        return self.store.connect()

    def records(self, kind):
        return self.store.records(kind)

    def save(self, kind, data):
        return self.store.save(kind, data)

    def scenario(self, sid):
        return self.store.scenario(sid)

    def bootstrap(self):
        return self.store.bootstrap()

    def add_case(self, data):
        self.scenario(data.get('scenario_id'))
        case = {k:required(data,k) for k in ('title','steps','expected')}
        case.update({k:str(data.get(k,''))[:20000] for k in ('precondition','risk')})
        case.update(scenario_id=data['scenario_id'], source='manual')
        return self.save('case',case)

    def add_note(self, data):
        return self.save('note', {**data,'content':required(data,'content')})

    def config(self, model):
        return openai_compatible.config(model)

    def completion(self, config, prompt):
        return openai_compatible.completion(config, prompt)

    def run(self, data, review=False):
        context = self.store.capture_context(data.get('scenario_id'))
        scenario = context['scenario']
        mode, model = data.get('mode','demo'), data.get('model','A')
        if mode not in ('demo','live') or model not in ('A','B'):
            raise ValueError('mode必须为demo/live，model必须为A/B')
        try:
            config = self.config(model) if mode == 'live' else None
        except Exception:
            raise ValueError('模型配置不可用，请检查服务端AI_A和AI_B配置') from None
        manual = [c for c in self.records('case') if c['scenario_id']==scenario['id']]
        target_id = data.get('target_run_id') if review else None
        if target_id:
            target = next((r for r in self.records('run') if r['id']==target_id), None)
            if not target or target['scenario_id']!=scenario['id'] or target['task']!='generate' or target['status']!='completed':
                raise ValueError('只能审查当前场景已完成的生成记录')
            if mode=='live' and target['mode']=='demo':
                raise ValueError('在线审查请使用真实生成结果或手工用例，演示样例仅用于离线体验')
            manual = target['cases']
        if review and not manual:
            raise ValueError('请先保存手工用例或选择有用例的生成记录，再进行审查')
        prompt = build_prompt(context, manual, review)
        started = time.perf_counter()
        record = {'scenario_id':scenario['id'],'mode':mode,'model_slot':model,'prompt_version':'v1','model':config['MODEL'] if config else f'demo-{model}',
                  'task':'review' if review else 'generate','status':'completed','cases':[], 'checks':None,'review':'',
                  'input':prompt,'input_hash':hashlib.sha256(prompt.encode()).hexdigest(), 'temperature':0.2 if config else None,
                  'notice':'离线固定样例，不构成模型能力证据' if mode=='demo' else '在线模型结果需人工核验，尚未执行用例'}
        if review:
            record['target_run_id'] = target_id
            record['reviewed_cases'] = manual
        if config:
            record['endpoint_host'] = urlsplit(config['BASE_URL']).hostname
        try:
            if mode == 'demo':
                if review:
                    record['review']='演示审查：请核对手工用例是否具有具体输入、可观察预期及异常路径；此文本没有调用任何模型。'
                else:
                    record['cases']=[dict(c) for c in scenario['sample_cases'][:2 if model=='A' else 3]]
            else:
                text = self.completion(config,prompt)
                record['raw_output']=text
                if review:
                    record['review']=text
                else:
                    clean=text.strip()
                    if clean.startswith('```'):
                        clean=chr(10).join(clean.splitlines()[1:-1])
                    parsed=json.loads(clean)
                    if not isinstance(parsed,list) or not 1 <= len(parsed) <= 100:
                        raise ValueError('模型必须返回1至100条用例的JSON数组')
                    for c in parsed:
                        if not isinstance(c,dict) or any(not isinstance(c.get(k,''),str) for k in ('title','precondition','steps','expected','risk')):
                            raise ValueError('用例字段必须是文本')
                        record['cases'].append({k:c.get(k,'') for k in ('title','precondition','steps','expected','risk')})
            record['checks']=check_cases(manual if review else record['cases'],scenario['risks'])
        except Exception as error:
            record['status']='error'
            record.pop('raw_output', None)
            record['cases']=[]
            record['error']=('模型返回内容不是有效JSON' if isinstance(error,json.JSONDecodeError) else
                             '模型请求失败或响应格式异常；请检查配置及网络（不保存服务端敏感响应）')
        record['duration_ms'] = round((time.perf_counter()-started)*1000)
        record['snapshot'] = context
        try:
            return self.save('run',record)
        except Exception as error:
            raise PersistenceError('运行证据保存失败') from error

    def review_run(self, rid, data):
        return self.store.append_review(rid, data)
