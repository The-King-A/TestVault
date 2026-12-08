"""AI case generation with independent two-model scoring and rewrite suggestions.

The pipeline is: context snapshot → one generator call → two independent judge
calls → deterministic aggregation → optional rewrite pass. Model scores are
opinions of the configured judges, never accuracy or pass-rate evidence.
"""
import hashlib
import json
import threading
import time
import uuid
from datetime import datetime, timedelta, timezone

from back.app.db import eval_schema
from back.app.llm import client, registry
from back.app.llm.prompts import case_eval
from back.app.services import case_checks

TZ = timezone(timedelta(hours=8))
STATUSES = ('queued', 'generating', 'judging', 'refining', 'completed', 'error')
NOTICE = ('模型评分只代表所用评审模型的判断，不是准确率、通过率；评分本身不会执行用例；'
          '分数与缺陷需要人工复核后才可用于决策。')
ADOPT_NOTICE = '已按你确认的建议写入用例库，来源记录保留在运行历史中。'


class EvalUnavailableError(Exception):
    """The evaluation extension has not been installed on this database."""


def now():
    return datetime.now(TZ).isoformat(timespec='seconds')


def _text(value, name, limit=40000, required=True):
    if not isinstance(value, str):
        raise ValueError(f'{name} 必须是文本')
    value = value.replace('\r\n', '\n').strip()
    if required and not value:
        raise ValueError(f'{name} 不能为空')
    if len(value) > limit:
        raise ValueError(f'{name} 超过 {limit} 字上限')
    return value


def _int(value, name, low=0, high=None):
    high = case_eval.SCORE_MAX if high is None else high
    """Accept 2, "2" and 2.0 alike: models routinely quote numbers in JSON."""
    if isinstance(value, bool):
        raise ValueError(f'{name} 必须是 {low} 到 {high} 的整数')
    if isinstance(value, str):
        text = value.strip()
        if text.isdigit() and len(text) <= 3:
            value = int(text)
        else:
            raise ValueError(f'{name} 必须是 {low} 到 {high} 的整数')
    elif isinstance(value, float) and value.is_integer():
        value = int(value)
    if type(value) is not int or not low <= value <= high:
        raise ValueError(f'{name} 必须是 {low} 到 {high} 的整数')
    return value


def parse_json(text):
    cleaned = text.strip()
    if cleaned.startswith('```'):
        lines = cleaned.splitlines()
        cleaned = '\n'.join(lines[1:-1] if lines[-1].strip().startswith('```') else lines[1:])
    try:
        return json.loads(cleaned)
    except json.JSONDecodeError:
        raise ValueError('模型返回的内容不是合法 JSON；已保留原始输出供人工核对') from None


def normalize_case(raw, index):
    if not isinstance(raw, dict):
        raise ValueError(f'第 {index} 条用例不是对象')
    title = _text(raw.get('title'), f'第 {index} 条用例的标题', 300)
    steps = raw.get('steps')
    if isinstance(steps, str):
        steps = [line.strip() for line in steps.splitlines() if line.strip()]
    if not isinstance(steps, list) or not steps or len(steps) > 40:
        raise ValueError(f'第 {index} 条用例的步骤需要 1 到 40 行')
    steps = [_text(step, f'第 {index} 条用例的步骤', 2000) for step in steps]
    expected = _text(raw.get('expected'), f'第 {index} 条用例的预期', 4000)
    case_type = raw.get('type') or 'normal'
    if case_type not in case_eval.TYPES:
        case_type = 'normal'
    priority = raw.get('priority') or 'P2'
    if priority not in case_eval.PRIORITIES:
        priority = 'P2'
    return {'title': title, 'type': case_type, 'priority': priority,
            'precondition': _text(raw.get('precondition') or '（未填写）', f'第 {index} 条用例的前置条件', 4000),
            'steps': steps, 'expected': expected,
            'risk': _text(raw.get('risk') or '（未标注）', f'第 {index} 条用例的风险', 300),
            'trace': _text(raw.get('trace') or '（未标注）', f'第 {index} 条用例的追溯', 500),
            'data': _text(raw.get('data') or '（未标注）', f'第 {index} 条用例的数据', 1000)}


def parse_generation(text):
    parsed = parse_json(text)
    if not isinstance(parsed, dict) or not isinstance(parsed.get('cases'), list):
        raise ValueError('模型必须返回包含 cases 数组的 JSON 对象')
    if not 1 <= len(parsed['cases']) <= 60:
        raise ValueError('生成的用例数量必须在 1 到 60 条之间')
    cases = [normalize_case(raw, index) for index, raw in enumerate(parsed['cases'])]
    questions = [str(item)[:500] for item in parsed.get('open_questions') or [] if str(item).strip()][:20]
    assumptions = [str(item)[:500] for item in parsed.get('assumptions') or [] if str(item).strip()][:20]
    return {'cases': cases, 'open_questions': questions, 'assumptions': assumptions}


def _rank(value, case_count):
    """Keep only a complete, duplicate-free permutation of the case indexes."""
    if not isinstance(value, list):
        return []
    cleaned = []
    for item in value:
        if isinstance(item, str) and item.strip().isdigit():
            item = int(item.strip())
        if type(item) is not int or not 0 <= item < case_count or item in cleaned:
            return []
        cleaned.append(item)
    if len(cleaned) != case_count:
        return []
    return cleaned


def _verdict_for(overall, defects):
    """Score decides the verdict, not the model's self-report.

    A blocker defect still forces reject: a case that cannot run must not be
    waved through just because its prose reads well.
    """
    if any(item['severity'] == 'blocker' for item in defects):
        return 'reject'
    if overall >= 4:
        return 'accept'
    if overall >= 2.5:
        return 'revise'
    return 'reject'


def _evidence(raw, name):
    """Read one dimension's quote, tolerating the label the model was shown.

    Models sometimes echo the human label ("executable 的举证") instead of the
    bare key, and a miss here silently turns a quoted score into "no evidence".
    """
    evidence = raw.get('evidence')
    if not isinstance(evidence, dict):
        return ''
    for key in (name, f'{name} 的举证', f'{name}的举证', f'{name}_evidence'):
        value = evidence.get(key)
        if value:
            return str(value).strip()[:600]
    return ''


def _levels(raw, judge_label):
    """Read the per-check gap levels the judge reports.

    The judge never sends a number: it lists the checks a case does not fully
    meet. Anything it leaves out counts as met, which is why the parser only
    has to validate keys and levels, not grades.
    """
    known = {name: {key for key, _, _ in items} for name, items in case_eval.CHECKS}
    raw_gaps = raw.get('gaps')
    if raw_gaps is None:
        raw_gaps = {}
    if not isinstance(raw_gaps, dict):
        raise ValueError(f'{judge_label} 的 gaps 必须是对象，键为维度名')
    levels = {name: {} for name, _ in case_eval.DIMENSIONS}
    for name, value in raw_gaps.items():
        if name not in levels:
            raise ValueError(f'{judge_label} 的 gaps 里有未知维度 {name}')
        if not isinstance(value, dict):
            raise ValueError(f'{judge_label} 的 {name} 缺口必须是对象')
        for key, level in value.items():
            if key not in known[name]:
                raise ValueError(f'{judge_label} 的 {name} 缺口里有未知检查项 {key}')
            if level not in case_eval.LEVEL_VALUE:
                raise ValueError(f'{judge_label} 的 {name}.{key} 缺口等级只能是 '
                                 + '、'.join(case_eval.LEVEL_NAMES))
            levels[name][key] = level
    return levels


def _unique(items):
    seen = set()
    out = []
    for item in items:
        if item and item not in seen:
            seen.add(item)
            out.append(item)
    return out


def parse_review(text, case_count, judge_label, cases=None):
    parsed = parse_json(text)
    if not isinstance(parsed, dict) or not isinstance(parsed.get('cases'), list):
        raise ValueError(f'{judge_label} 必须返回包含 cases 数组的 JSON 对象')
    # Deterministic checks on the cases themselves; a judge can only make a
    # check stricter, never excuse a missing test datum.
    machine = case_checks.batch([dict(case) for case in cases]) if cases else [{} for _ in range(case_count)]
    seen = {}
    skipped = 0
    for raw in parsed['cases']:
        if not isinstance(raw, dict):
            skipped += 1
            continue
        index = raw.get('index')
        if isinstance(index, str) and index.strip().isdigit():
            index = int(index.strip())
        if type(index) is not int or not 0 <= index < case_count:
            skipped += 1
            continue
        if index in seen:
            skipped += 1
            continue
        levels = _levels(raw, judge_label)
        machine_case = machine[index] if index < len(machine) else {}
        merged = {}
        for name, _ in case_eval.DIMENSIONS:
            items = dict(levels[name])
            for key, (level, _note) in (machine_case.get(name) or {}).items():
                if case_checks.LEVEL_ORDER[level] > case_checks.LEVEL_ORDER[items.get(key, 'present')]:
                    items[key] = level
            merged[name] = items
        scores = {name: case_eval.dimension_score(name, merged[name])
                  for name, _ in case_eval.DIMENSIONS}
        # Only the gaps the judge itself named go here; the deterministic
        # findings above already carry their own "机器核对" label.
        gaps = {name: case_eval.gap_text(name, levels[name]) for name, _ in case_eval.DIMENSIONS}
        checked = case_checks.notes(machine_case)
        evidence = {name: _evidence(raw, name) for name, _ in case_eval.DIMENSIONS}
        # A full-mark dimension without a quote is a judgement, not a finding;
        # lower it instead of failing the whole review, and say so in the record.
        clamped = []
        for name, value in list(scores.items()):
            if value >= case_eval.HIGH_SCORE and not evidence[name]:
                scores[name] = case_eval.EVIDENCE_CLAMP
                clamped.append(name)
        defects = []
        for item in raw.get('defects') or []:
            if not isinstance(item, dict):
                continue
            defects.append({'severity': item.get('severity') if item.get('severity') in ('blocker', 'major', 'minor') else 'minor',
                            'where': str(item.get('where') or '')[:300],
                            'problem': str(item.get('problem') or '')[:2000],
                            'fix': str(item.get('fix') or '')[:2000]})
        # A weak dimension is what a tester would act on, so it weighs more than
        # the average: 60% mean + 40% worst dimension.
        mean = sum(scores.values()) / len(scores)
        overall = round(0.6 * mean + 0.4 * min(scores.values()), 2)
        verdict = _verdict_for(overall, defects)
        rewrite = None
        if isinstance(raw.get('rewrite'), dict) and verdict != 'accept':
            try:
                rewrite = normalize_case(raw['rewrite'], index)
            except ValueError:
                rewrite = None
        seen[index] = {'index': index, 'verdict': verdict, 'dimensions': scores,
                       'gaps': _unique(['机器核对：' + text for text in checked]
                                       + [text for name, _ in case_eval.DIMENSIONS
                                          for text in gaps[name]]),
                       'evidence': evidence, 'clamped': clamped,
                       'overall': overall,
                       'defects': defects[:12], 'rewrite': rewrite}
    missing = [index for index in range(case_count) if index not in seen]
    if missing:
        raise ValueError(
            f'{judge_label} 漏评了 {len(missing)} 条用例（缺索引 {", ".join(str(i) for i in missing[:10])}）；'
            '请重试，或把评审用例数调小')
    rank = _rank(parsed.get('rank'), case_count)
    weakest = parsed.get('weakest_index')
    if isinstance(weakest, str) and weakest.strip().isdigit():
        weakest = int(weakest.strip())
    if type(weakest) is not int or not 0 <= weakest < case_count:
        weakest = rank[-1] if rank else None
    if rank and weakest != rank[-1]:
        weakest = rank[-1]
    summary = parsed.get('summary') if isinstance(parsed.get('summary'), dict) else {}
    return {'cases': [seen[index] for index in range(case_count)],
            'rank': rank,
            'weakest_index': weakest,
            'rubric': case_eval.RUBRIC,
            'summary': {'overall_comment': str(summary.get('overall_comment') or '')[:4000],
                        'top_risks': [str(item)[:300] for item in summary.get('top_risks') or []][:10]}}


def aggregate(cases, judgements):
    """Mean dimension scores plus explicit disagreement flags."""
    completed = [item for item in judgements if item['status'] == 'completed' and item.get('verdict')]
    # A judge that hands every case the same total is not ranking anything; say
    # so instead of presenting its number as if it separated good from bad.
    flat_judges = []
    if len(cases) > 1:
        for item in completed:
            totals = {item['verdict']['cases'][index]['overall'] for index in range(len(cases))}
            if len(totals) == 1:
                flat_judges.append(item.get('judge_slot') or item.get('slot'))
    rows = []
    for index, case in enumerate(cases):
        per_judge = [{'slot': item.get('judge_slot') or item.get('slot'), 'verdict': item['verdict']['cases'][index]['verdict'],
                      'overall': item['verdict']['cases'][index]['overall'],
                      'dimensions': item['verdict']['cases'][index]['dimensions'],
                      'clamped': item['verdict']['cases'][index].get('clamped') or [],
                      'gaps': item['verdict']['cases'][index].get('gaps') or [],
                      'evidence': item['verdict']['cases'][index].get('evidence') or {},
                      'defects': item['verdict']['cases'][index]['defects']}
                     for item in completed if item['verdict']['cases'][index]]
        dims = {name: [entry['dimensions'][name] for entry in per_judge] for name, _ in case_eval.DIMENSIONS}
        means = {name: round(sum(values) / len(values), 2) for name, values in dims.items() if values}
        spreads = {name: max(values) - min(values) for name, values in dims.items() if values}
        overalls = [entry['overall'] for entry in per_judge]
        overall = round(sum(overalls) / len(overalls), 2) if overalls else None
        verdicts = sorted({entry['verdict'] for entry in per_judge})
        reasons = []
        if not per_judge:
            reasons.append('没有可用的评审结论，请人工判断')
        if len(verdicts) > 1:
            reasons.append('评审结论不一致：' + ' / '.join(verdicts))
        worst = max(spreads.values()) if spreads else 0
        # On a 0-5 scale a one-point gap is ordinary judging noise; two points
        # means the two judges are reading the same case differently.
        if worst >= 2:
            reasons.append(f'维度分分歧达到 {worst} 分：' + '、'.join(name for name, value in spreads.items() if value >= 2))
        if len(overalls) > 1 and max(overalls) - min(overalls) >= 1:
            reasons.append(f'总分相差 {round(max(overalls) - min(overalls), 2)} 分')
        rejected = [entry['slot'] for entry in per_judge if entry['verdict'] == 'reject']
        if rejected and not reasons:
            reasons.append('评审给出 reject：' + '、'.join(rejected))
        defects = [defect for entry in per_judge for defect in entry['defects']]
        if defects and not reasons:
            reasons.append('评审指出了 ' + str(len(defects)) + ' 个可改进点')
        positions = []
        for item in completed:
            order = item['verdict'].get('rank') or []
            if index in order:
                positions.append(order.index(index) + 1)
        clamped = sorted({name for entry in per_judge for name in entry.get('clamped') or []})
        gaps = []
        for entry in per_judge:
            for text in entry.get('gaps') or []:
                if text not in gaps:
                    gaps.append(text)
        rows.append({'index': index, 'title': case['title'], 'mean_dimensions': means,
                     'spread': spreads, 'overall': overall, 'verdicts': verdicts,
                     'judges': per_judge, 'disagreement': bool(reasons), 'disagreement_reasons': reasons,
                     'clamped': clamped, 'positions': positions, 'gaps': gaps,
                     # Below 3.5 means at least one dimension is still "needs
                     # a rewrite before use" on the 0-5 scale.
                     'needs_rewrite': bool(reasons) or (overall is not None and overall < 3.5)})
    weakest = [item.get('verdict', {}).get('weakest_index') for item in completed]
    weakest = [index for index in weakest if isinstance(index, int)]
    tally = {}
    for index in weakest:
        tally[index] = tally.get(index, 0) + 1
    agreed_weakest = max(tally, key=lambda key: (tally[key], -key)) if tally else None
    # One judge cannot "agree" with anyone; take its own last place instead of
    # reporting nothing.
    if agreed_weakest is not None and tally[agreed_weakest] < min(2, len(completed)):
        agreed_weakest = None
    # A record keeps the scale it was judged on: the old 0-2 rubric, the
    # blended 0-5 one, or the current checklist scale. Mixing them silently
    # would make an old "2 of 2" look like a failing "2 of 5".
    rubrics = {(item.get('verdict') or {}).get('rubric') for item in completed}
    legacy = bool(completed) and rubrics == {None}
    scored = [row['overall'] for row in rows if row['overall'] is not None]
    mean = round(sum(scored) / len(scored), 2) if scored else None
    spread = round(max(scored) - min(scored), 2) if len(scored) > 1 else None
    score_note = None
    if spread is not None and spread < 0.3:
        score_note = (f'本批 {len(scored)} 条落在 {min(scored)}–{max(scored)}，'
                      '说明评审没找到明显差别：分数接近只代表「同样没挑出大问题」，不要据此排名。')
    elif mean is not None and mean >= 4.8:
        score_note = ('本批接近满分。请先看每条的扣分点，确认那些「没列出的检查项」'
                      '真的是用例里做到了，而不是评审没核对。')
    return {'cases': rows,
            'flat_judges': flat_judges,
            'rubric': 'legacy' if legacy else case_eval.RUBRIC,
            'score_max': 2 if legacy else case_eval.SCORE_MAX,
            'weakest_index': agreed_weakest,
            'judge_count': len(completed),
            'disagreement_count': sum(1 for row in rows if row['disagreement']),
            'mean_overall': mean,
            'spread': spread,
            'score_note': score_note}


def scope_context(store, kind, scope_id):
    """Assemble a bounded, deterministic prompt context for scenario/module/project."""
    if kind not in ('scenario', 'module', 'project'):
        raise ValueError('范围类型只能是 scenario、module 或 project')
    with store.connect() as db:
        store.dialect.begin(db)
        if kind == 'scenario':
            row = db.execute("SELECT * FROM scenarios WHERE id=? AND status='active'", (scope_id,)).fetchone()
            if row is None:
                raise ValueError('场景不存在或已归档')
            scenario = dict(row)
            risks = [r[0] for r in db.execute("SELECT label FROM scenario_risks WHERE scenario_id=? AND status='active' ORDER BY position", (scope_id,))]
            knowledge = [dict(r) for r in db.execute("SELECT k.id,k.title,k.summary FROM knowledge_nodes k JOIN scenario_knowledge_links l ON l.knowledge_id=k.id WHERE l.scenario_id=? AND k.status='active' ORDER BY k.id", (scope_id,))]
            clauses = [dict(r) for r in db.execute("SELECT c.clause_number,c.title,c.content FROM clauses c JOIN documents d ON d.id=c.document_id WHERE c.id IN (SELECT clause_id FROM scenario_clause_links WHERE scenario_id=?) AND c.status='active' ORDER BY c.id", (scope_id,))]
            existing = [dict(r) for r in db.execute("SELECT title,expected FROM test_cases WHERE scenario_id=? AND status='active' ORDER BY created_at", (scope_id,))]
            return {'kind': 'scenario', 'id': scope_id, 'title': scenario['title'],
                    'requirement': scenario['requirement'], 'risks': risks,
                    'knowledge': [{'title': k['title'], 'summary': k['summary']} for k in knowledge[:30]],
                    'clauses': [{'clause_number': c['clause_number'], 'title': c['title'], 'content': c['content'][:1500]} for c in clauses[:20]],
                    'existing_cases': existing[:20]}
        if kind == 'module':
            row = db.execute("SELECT * FROM documents WHERE id=? AND status='active'", (scope_id,)).fetchone()
            if row is None:
                raise ValueError('模块文档不存在或已归档')
            document = dict(row)
            clauses = [dict(r) for r in db.execute("SELECT clause_number,title,content FROM clauses WHERE document_id=? AND status='active' ORDER BY clause_number", (scope_id,))]
            scenarios = [dict(r) for r in db.execute("SELECT s.title,s.requirement FROM scenarios s WHERE s.status='active' AND s.id IN (SELECT scenario_id FROM scenario_clause_links l JOIN clauses c ON c.id=l.clause_id WHERE c.document_id=?) ORDER BY s.id", (scope_id,))]
            risks = {}
            for item in scenarios:
                risks[item['title']] = [r[0] for r in db.execute("SELECT r.label FROM scenario_risks r JOIN scenarios s ON s.id=r.scenario_id WHERE s.title=? AND r.status='active' ORDER BY r.position", (item['title'],))]
            for item in scenarios:
                item['risks'] = risks.get(item['title'], [])
            knowledge = [dict(r) for r in db.execute("SELECT DISTINCT k.title,k.summary FROM knowledge_nodes k JOIN scenario_knowledge_links l ON l.knowledge_id=k.id JOIN scenario_clause_links s ON s.scenario_id=l.scenario_id JOIN clauses c ON c.id=s.clause_id WHERE c.document_id=? AND k.status='active' ORDER BY k.title", (scope_id,))]
            return {'kind': 'module', 'id': scope_id, 'title': document['title'],
                    'document': {'title': document['title'], 'document_version': document['document_version'],
                                 'content': document['content'][:8000]},
                    'clauses': [{'clause_number': c['clause_number'], 'title': c['title'], 'content': c['content'][:1200]} for c in clauses[:40]],
                    'scenarios': scenarios[:20],
                    'knowledge': [{'title': k['title'], 'summary': k['summary']} for k in knowledge[:30]],
                    'existing_cases': []}
        documents = [dict(r) for r in db.execute("SELECT title,document_version,content FROM documents WHERE status='active' ORDER BY id")]
        scenarios = [dict(r) for r in db.execute("SELECT id,title,requirement FROM scenarios WHERE status='active' ORDER BY id")]
        for item in scenarios:
            item['risks'] = [r[0] for r in db.execute("SELECT label FROM scenario_risks WHERE scenario_id=? AND status='active' ORDER BY position", (item['id'],))]
            item.pop('id', None)
        clauses = [dict(r) for r in db.execute("SELECT clause_number,title FROM clauses WHERE status='active' ORDER BY document_id,clause_number")]
        knowledge = [dict(r) for r in db.execute("SELECT title,summary FROM knowledge_nodes WHERE status='active' ORDER BY id")]
        title = db.execute("SELECT title FROM scenarios WHERE status='active' ORDER BY id LIMIT 1").fetchone()
        return {'kind': 'project', 'id': scope_id or 'project',
                'title': '当前项目的全部已发布范围' if not scope_id else scope_id,
                'description': f'共 {len(documents)} 份文档、{len(scenarios)} 个场景、{len(clauses)} 条条款。',
                'documents': [{'title': d['title'], 'document_version': d['document_version'], 'content': d['content'][:2000]} for d in documents[:10]],
                'scenarios': scenarios[:20], 'clauses': clauses[:60],
                'knowledge': [{'title': k['title'], 'summary': k['summary']} for k in knowledge[:40]],
                'existing_cases': []}


def _changes(value):
    """A model may answer `changes` as a string, a list, or forget it entirely."""
    if isinstance(value, str):
        lines = [line.strip(' -·\t') for line in value.splitlines() if line.strip()]
    elif isinstance(value, (list, tuple)):
        lines = [str(item).strip() for item in value if str(item).strip()]
    else:
        lines = []
    return [line[:500] for line in lines][:10]


COMPARE_NOTICE = ('两个方向由不同的评审模型打分，分数不能直接当作模型排名：它只说明在同一个范围下，'
                 '一个方向写出的用例在另一个模型眼里得多少分。0–5 分制下差异超过 1 分时更值得人工翻看具体缺陷。')


def _direction(record):
    """Flatten one finished run into the numbers a two-way comparison needs."""
    rows = (record.get('aggregate') or {}).get('cases') or []
    dims = {}
    for name, _ in case_eval.DIMENSIONS:
        values = [row['mean_dimensions'][name] for row in rows if row.get('mean_dimensions', {}).get(name) is not None]
        dims[name] = round(sum(values) / len(values), 2) if values else None
    verdicts = {name: 0 for name in ('accept', 'reject', 'revise')}
    for row in rows:
        for judge in row.get('judges') or []:
            if judge.get('verdict') in verdicts:
                verdicts[judge['verdict']] += 1
    return {'run_id': record['id'], 'status': record['status'], 'error': record.get('error'),
            'generator': record['generator_slot'], 'generator_model': record.get('generator_model'),
            'judges': [item['slot'] for item in record.get('judgements') or []],
            'judge_models': [item.get('model') for item in record.get('judgements') or []],
            'case_count': len(rows),
            'overall': round(sum(row['overall'] for row in rows) / len(rows), 2) if rows else None,
            'dimensions': dims, 'verdicts': verdicts,
            'needs_rewrite': sum(1 for row in rows if row.get('needs_rewrite'))}


def compare(record_a, record_b):
    """Two-way review: each model generates, the other one judges."""
    if not isinstance(record_a, dict) or not isinstance(record_b, dict):
        raise ValueError('需要两次已完成的评测记录才能对比')
    if record_a.get('id') == record_b.get('id'):
        raise ValueError('两次评测不能是同一条记录')
    first, second = _direction(record_a), _direction(record_b)
    delta = {}
    for name, _ in case_eval.DIMENSIONS:
        left, right = first['dimensions'][name], second['dimensions'][name]
        delta[name] = round(left - right, 2) if left is not None and right is not None else None
    overall_delta = (round(first['overall'] - second['overall'], 2)
                     if first['overall'] is not None and second['overall'] is not None else None)
    return {'a': first, 'b': second, 'delta': delta, 'overall_delta': overall_delta,
            'notice': COMPARE_NOTICE}


class EvalService:
    def __init__(self, store, completer=None, synchronous=False):
        self.store = store
        self.completer = completer or client.complete
        self.synchronous = synchronous

    # ---- schema guard -------------------------------------------------
    def _ensure(self):
        with self.store.connect() as db:
            if not eval_schema.extension_present(db, self.store.dialect.name):
                raise EvalUnavailableError('评测扩展未启用；请先运行 python -m back.tools.upgrade_eval 升级当前数据库')

    def slots(self):
        return registry.public()

    # ---- read ---------------------------------------------------------
    def get(self, run_id):
        self._ensure()
        with self.store.connect() as db:
            self.store.dialect.begin(db)
            run = db.execute('SELECT * FROM eval_runs WHERE id=?', (run_id,)).fetchone()
            if run is None:
                raise KeyError(run_id)
            judgements = [dict(r) for r in db.execute('SELECT * FROM eval_judgements WHERE run_id=? ORDER BY created_at, judge_slot', (run_id,))]
            suggestions = [dict(r) for r in db.execute('SELECT * FROM eval_suggestions WHERE run_id=? ORDER BY case_index', (run_id,))]
        record = dict(run)
        record['context'] = json.loads(record.pop('context_json'))
        stored = json.loads(record['cases_json'])
        record['cases'] = stored if isinstance(stored, dict) else {'cases': [], 'open_questions': [], 'assumptions': []}
        record['judgements'] = [{'id': item['id'], 'slot': item['judge_slot'], 'model': item['judge_model'],
                                 'status': item['status'], 'error': item['error'],
                                 'duration_ms': item['duration_ms'], 'created_at': item['created_at'],
                                 'verdict': json.loads(item['verdict_json']) if item['verdict_json'] else None}
                                for item in judgements]
        record['suggestions'] = [{'id': item['id'], 'case_index': item['case_index'], 'status': item['status'],
                                  'created_at': item['created_at'], 'decided_at': item['decided_at'],
                                  'decision_note': item['decision_note'],
                                  'body': json.loads(item['body_json']),
                                  'adopted_case_id': (json.loads(item['body_json']) or {}).get('adopted_case_id')}
                                 for item in suggestions]
        record['aggregate'] = aggregate(record['cases']['cases'], record['judgements']) if record['cases']['cases'] else None
        return record

    def listing(self, limit=20):
        self._ensure()
        with self.store.connect() as db:
            self.store.dialect.begin(db)
            rows = [dict(r) for r in db.execute('SELECT id,scope_kind,scope_id,scope_title,mode,generator_slot,generator_model,status,error,duration_ms,created_at FROM eval_runs ORDER BY created_at DESC, id DESC LIMIT ?', (limit,))]
        return rows

    # ---- write --------------------------------------------------------
    def start(self, data):
        self._ensure()
        if not isinstance(data, dict) or set(data) - {'scope_kind', 'scope_id', 'generator', 'judges', 'count'}:
            raise ValueError('只接受 scope_kind、scope_id、generator、judges、count 五个字段')
        kind = data.get('scope_kind')
        if kind not in ('scenario', 'module', 'project'):
            raise ValueError('scope_kind 只能是 scenario、module 或 project')
        scope_id = _text(data.get('scope_id') or ('project' if kind == 'project' else ''), 'scope_id', 300)
        generator = _text(data.get('generator'), 'generator', 40)
        judges = data.get('judges')
        if not isinstance(judges, list) or not judges or len(judges) > 3:
            raise ValueError('judges 需要 1 到 3 个评审模型槽位')
        judges = [_text(str(item), 'judge slot', 40) for item in judges]
        if len(set(judges)) != len(judges):
            raise ValueError('评审槽位不能重复')
        if generator in judges:
            raise ValueError('生成模型不能同时作为评审模型，否则等于自己给自己打分')
        count = data.get('count', 10)
        if type(count) is not int or not 6 <= count <= 20:
            raise ValueError('count 必须是 6 到 20 的整数')
        table = registry.slots()
        for slot in [generator, *judges]:
            if slot not in table:
                raise ValueError(f'模型槽位 {slot} 不存在')
        scope = scope_context(self.store, kind, scope_id)
        prompt = case_eval.build_generation(scope, count)
        run_id = uuid.uuid4().hex[:16]
        stamp = now()
        with self.store.connect() as db:
            self.store.dialect.begin(db, write=True)
            db.execute('INSERT INTO eval_runs (id,scope_kind,scope_id,scope_title,mode,generator_slot,generator_model,status,context_json,prompt_text,prompt_hash,cases_json,error,notice,duration_ms,created_at,updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,NULL,?,0,?,?)',
                       (run_id, kind, scope_id, scope['title'], 'live', generator, table[generator]['model'], 'queued',
                        json.dumps(scope, ensure_ascii=False), prompt[0]['content'],
                        hashlib.sha256(prompt[0]['content'].encode()).hexdigest(), '[]', NOTICE, stamp, stamp))
        plan = {'run_id': run_id, 'judges': judges, 'generator': generator, 'count': count}
        if self.synchronous:
            self._execute(plan)
        else:
            threading.Thread(target=self._execute, args=(plan,), daemon=True).start()
        return self.get(run_id)
    def _update(self, run_id, **fields):
        fields['updated_at'] = now()
        columns = ', '.join(f'{name}=?' for name in fields)
        with self.store.connect() as db:
            self.store.dialect.begin(db, write=True)
            db.execute(f'UPDATE eval_runs SET {columns} WHERE id=?', (*fields.values(), run_id))

    def _call(self, slot_id):
        slot = registry.require(slot_id)
        return slot, self.completer

    def _ask(self, slot, messages, parse, attempts=2):
        """Call a model, and retry once when the reply cannot be parsed.

        Thinking models sometimes burn the whole budget on reasoning, and JSON
        replies occasionally miss a case; one retry turns most of those into a
        usable result instead of an empty run.
        """
        last = None
        for attempt in range(1, attempts + 1):
            try:
                result = self.completer(slot, messages, json_mode=True)
                return parse(result['text']), result, attempt
            except ValueError as error:
                last = error
        raise ValueError(str(last)) from None

    def _execute(self, plan):
        run_id = plan['run_id']
        started = time.perf_counter()
        try:
            self._update(run_id, status='generating')
            generator = registry.require(plan['generator'])
            prompt = case_eval.build_generation(self.get(run_id)['context'], plan['count'])
            generated, result, _ = self._ask(generator, prompt, parse_generation)
            self._update(run_id, status='judging',
                         cases_json=json.dumps(generated, ensure_ascii=False),
                         duration_ms=round((time.perf_counter() - started) * 1000))
            failures = []
            for slot_id in plan['judges']:
                slot = registry.require(slot_id)
                judge_started = time.perf_counter()
                judge_id = uuid.uuid4().hex[:16]
                prompt_hash = hashlib.sha256(json.dumps(generated['cases'], ensure_ascii=False).encode() +
                                             slot_id.encode()).hexdigest()
                try:
                    review_prompt = case_eval.build_review(self.get(run_id)['context'], generated['cases'], slot['label'])
                    verdict, review, _ = self._ask(
                        slot, review_prompt,
                        lambda text, label=slot['label']: parse_review(
                            text, len(generated['cases']), label, generated['cases']))
                    with self.store.connect() as db:
                        self.store.dialect.begin(db, write=True)
                        db.execute('INSERT INTO eval_judgements (id,run_id,judge_slot,judge_model,status,prompt_hash,verdict_json,error,duration_ms,created_at) VALUES (?,?,?,?,?,?,?,?,?,?)',
                                   (judge_id, run_id, slot_id, slot['model'], 'completed', prompt_hash,
                                    json.dumps(verdict, ensure_ascii=False), None,
                                    round((time.perf_counter() - judge_started) * 1000), now()))
                except ValueError as error:
                    failures.append(f'{slot["label"]}：{error}')
                    with self.store.connect() as db:
                        self.store.dialect.begin(db, write=True)
                        db.execute('INSERT INTO eval_judgements (id,run_id,judge_slot,judge_model,status,prompt_hash,verdict_json,error,duration_ms,created_at) VALUES (?,?,?,?,?,?,?,?,?,?)',
                                   (judge_id, run_id, slot_id, slot['model'], 'error', prompt_hash, None, str(error),
                                    round((time.perf_counter() - judge_started) * 1000), now()))
            record = self.get(run_id)
            if record['aggregate'] and record['aggregate']['judge_count'] == 0:
                raise ValueError('所有评审模型都失败了：' + '；'.join(failures))
            if record['aggregate'] and any(row['needs_rewrite'] for row in record['aggregate']['cases']):
                self._update(run_id, status='refining')
                self._suggest(record)
            notice = NOTICE
            if failures:
                notice += ' 有评审模型调用失败：' + '；'.join(failures)
            self._update(run_id, status='completed', notice=notice,
                         duration_ms=round((time.perf_counter() - started) * 1000))
        except Exception as error:  # keep the failure visible instead of losing the run
            self._update(run_id, status='error', error=str(error)[:4000],
                         duration_ms=round((time.perf_counter() - started) * 1000))

    def _suggest(self, record):
        cases = record['cases']['cases']
        candidates = [row for row in record['aggregate']['cases'] if row['needs_rewrite']][:5]
        slot = registry.require(record['generator_slot'])
        for row in candidates:
            index = row['index']
            feedback = {'verdicts': [{'slot': item['slot'], 'verdict': item['verdict'], 'defects': item['defects']}
                                     for item in row['judges']]}
            body = None
            try:
                result = self.completer(slot, case_eval.build_refine(record['context'], cases[index], index, feedback), json_mode=True)
                parsed = parse_json(result['text'])
                candidate = parsed.get('case') if isinstance(parsed, dict) else None
                if candidate:
                    body = {'case': normalize_case(candidate, index),
                            'changes': _changes(parsed.get('changes')),
                            'basis': {'index': index, 'title': cases[index]['title'],
                                      'judges': feedback['verdicts'], 'reasons': row['disagreement_reasons'],
                                      'source': 'refiner', 'slot': slot['id']}}
            except ValueError:
                body = None
            if body is None:
                fallback = next((item['rewrite'] for item in row['judges'] if item.get('rewrite')), None)
                if fallback:
                    body = {'case': fallback, 'changes': ['评审模型给出的改写稿，未经二次整理'],
                            'basis': {'index': index, 'title': cases[index]['title'],
                                      'judges': feedback['verdicts'], 'reasons': row['disagreement_reasons'],
                                      'source': 'judge_rewrite', 'slot': row['judges'][0]['slot']}}
            if body is None:
                continue
            with self.store.connect() as db:
                self.store.dialect.begin(db, write=True)
                db.execute('INSERT INTO eval_suggestions (id,run_id,case_index,status,body_json,created_at,decided_at,decision_note) VALUES (?,?,?,?,?,?,NULL,?)',
                           (uuid.uuid4().hex[:16], record['id'], index, 'pending',
                            json.dumps(body, ensure_ascii=False), now(), ''))

    # ---- suggestion decisions ----------------------------------------
    def accept(self, suggestion_id, data):
        self._ensure()
        if not isinstance(data, dict) or set(data) - {'scenario_id', 'note'}:
            raise ValueError('采纳只接受 scenario_id 和 note 两个字段')
        with self.store.connect() as db:
            self.store.dialect.begin(db)
            suggestion = db.execute('SELECT * FROM eval_suggestions WHERE id=?', (suggestion_id,)).fetchone()
            if suggestion is None:
                raise KeyError(suggestion_id)
            run = db.execute('SELECT * FROM eval_runs WHERE id=?', (suggestion['run_id'],)).fetchone()
        if suggestion['status'] != 'pending':
            raise ValueError('这条建议已经处理过，不能重复采纳')
        body = json.loads(suggestion['body_json'])
        case = body['case']
        scenario_id = data.get('scenario_id') or (run['scope_id'] if run['scope_kind'] == 'scenario' else '')
        scenario_id = _text(scenario_id, 'scenario_id', 300)
        snapshot = self.store.capture_context(scenario_id)
        steps = '\n'.join(f'{index + 1}. {step}' for index, step in enumerate(case['steps']))
        candidate = {'title': case['title'], 'precondition': case['precondition'], 'steps': steps,
                     'expected': case['expected'], 'risk': case['risk'], 'priority': case['priority']}
        run_id = uuid.uuid4().hex[:16]
        stamp = now()
        with self.store.connect() as db:
            self.store.dialect.begin(db, write=True)
            db.execute('INSERT INTO ai_runs (id,scenario_id,task,mode,model_slot,model,status,target_run_id,prompt_version,input_hash,temperature,endpoint_host,duration_ms,notice,error,created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)',
                       (run_id, scenario_id, 'generate', run['mode'], run['generator_slot'], run['generator_model'], 'completed',
                        None, 'eval-v2', run['prompt_hash'], None, None, 0,
                        '由 AI 评测建议采纳而来；生成内容已由人工确认，尚未执行。', None, stamp))
            db.execute('INSERT INTO run_snapshots (run_id,snapshot_origin,scenario_json,clauses_json,knowledge_json,input,raw_output,generated_cases_json,reviewed_cases_json,checks_json,review_text,legacy_source_json) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)',
                       (run_id, snapshot['snapshot_origin'], json.dumps(snapshot['scenario'], ensure_ascii=False),
                        json.dumps(snapshot['clauses'], ensure_ascii=False), json.dumps(snapshot['knowledge'], ensure_ascii=False),
                        run['prompt_text'], json.dumps([candidate], ensure_ascii=False), json.dumps([candidate], ensure_ascii=False),
                        json.dumps([], ensure_ascii=False), None,
                        f"来自评测建议 {suggestion_id}（{run['id']}，第 {suggestion['case_index']} 条）", None))
        from back.app.services.assets import AssetService
        adopted = AssetService(self.store).adopt(run_id, 0)
        with self.store.connect() as db:
            self.store.dialect.begin(db, write=True)
            stored = json.loads(suggestion['body_json'])
            stored['adopted_case_id'] = adopted['id']
            db.execute("UPDATE eval_suggestions SET status='accepted', decided_at=?, decision_note=?, body_json=? WHERE id=?",
                       (now(), str(data.get('note') or '')[:1000], json.dumps(stored, ensure_ascii=False), suggestion_id))
        return {'suggestion_id': suggestion_id, 'status': 'accepted', 'case': adopted,
                'run_id': run_id, 'notice': ADOPT_NOTICE}

    def reject(self, suggestion_id, data):
        self._ensure()
        if not isinstance(data, dict) or set(data) - {'note'}:
            raise ValueError('拒绝只接受 note 一个字段')
        with self.store.connect() as db:
            self.store.dialect.begin(db, write=True)
            row = db.execute('SELECT status FROM eval_suggestions WHERE id=?', (suggestion_id,)).fetchone()
            if row is None:
                raise KeyError(suggestion_id)
            if row[0] != 'pending':
                raise ValueError('这条建议已经处理过，不能重复处理')
            db.execute("UPDATE eval_suggestions SET status='rejected', decided_at=?, decision_note=? WHERE id=?",
                       (now(), str(data.get('note') or '')[:1000], suggestion_id))
        return {'suggestion_id': suggestion_id, 'status': 'rejected'}

def report(records, generated_at=None):
    """Aggregate finished runs into a Markdown report a person can paste into a doc."""
    if not isinstance(records, list) or not records:
        raise ValueError('报告需要至少一条评测记录')
    rows, case_total, needs_total, suggestion_total = [], 0, 0, 0
    overalls = []
    for record in records:
        if record['status'] != 'completed':
            raise ValueError('只有已完成的评测才能进入报告')
        cases = (record.get('aggregate') or {}).get('cases') or []
        overall = [item.get('overall') for item in cases if isinstance(item.get('overall'), (int, float))]
        mean = round(sum(overall) / len(overall), 2) if overall else None
        if mean is not None:
            overalls.append(mean)
        case_total += len(cases)
        needs_total += sum(1 for item in cases if item.get('needs_rewrite'))
        suggestion_total += len(record.get('suggestions') or [])
        rows.append({'id': record['id'], 'scope_kind': record['scope_kind'], 'scope_title': record['scope_title'],
                     'generator': record['generator_slot'],
                     'judges': '/'.join(item['slot'] for item in record.get('judgements') or []),
                     'case_count': len(cases), 'needs_rewrite': sum(1 for item in cases if item.get('needs_rewrite')),
                     'suggestions': len(record.get('suggestions') or []), 'mean': mean,
                     'created_at': record['created_at']})
    stamp = generated_at or now()
    shown = str(stamp).replace('T', ' ')[:19]
    flat = sorted({slot for record in records for slot in (record.get('aggregate') or {}).get('flat_judges') or []})
    lines = ['# AI 用例评测报告', '', f'- 生成时间：{shown}（UTC）', f'- 记录数：{len(rows)}',
             f'- 用例总数：{case_total}', f'- 需要人工看的用例：{needs_total}',
             f'- 待确认的改写建议：{suggestion_total}',
             f'- 评分细则：{case_eval.RUBRIC}（每维 0–{case_eval.SCORE_MAX} 分；'
             f'{case_eval.HIGH_SCORE} 分及以上必须引用用例原文，未举证自动降到 {case_eval.EVIDENCE_CLAMP} 分）。',
             '- 分数怎么来的：评审只列出缺口，检查清单里没列出的项按满分计，'
             '列了 partial 或 missing 就按权重扣。分低说明缺的东西多，不代表被判错；分高也不代表执行过。', '',
             '> 均分只代表所用评审模型的判断，不是准确率、通过率，也没有执行任何用例；'
             '结论需要人工复核后使用。执行器的结果只覆盖你填写的请求，执行通过不代表用例覆盖完整。', '']
    if flat:
        lines.append(f"> 注意：{'、'.join(flat)} 在这批里给每条用例打了相同的总分，"
                     '这次评分没有区分度，均分高低不能说明用例之间谁更好。')
        lines.append('')
    lines += ['| 记录 | 范围 | 生成 | 评审 | 用例 | 需人工看 | 建议 | 均分 |',
              '| --- | --- | --- | --- | --- | --- | --- | --- |']
    for row in rows:
        lines.append(f"| {row['id']} | {row['scope_title']}（{row['scope_kind']}） | {row['generator']} | "
                     f"{row['judges']} | {row['case_count']} | {row['needs_rewrite']} | {row['suggestions']} | "
                     f"{'—' if row['mean'] is None else row['mean']} |")
    lines.append('')
    if len(overalls) > 1:
        lines.append(f"跨场景均分范围：{min(overalls)} – {max(overalls)}。场景不同，分数不能横向排名。")
        lines.append('')
    return {'generated_at': stamp, 'runs': rows, 'flat_judges': flat,
            'rubric': case_eval.RUBRIC, 'score_max': case_eval.SCORE_MAX,
            'aggregate': {'run_count': len(rows), 'case_count': case_total, 'needs_rewrite': needs_total,
                          'suggestions': suggestion_total,
                          'mean_low': min(overalls) if overalls else None,
                          'mean_high': max(overalls) if overalls else None},
            'markdown': '\n'.join(lines) + '\n'}

