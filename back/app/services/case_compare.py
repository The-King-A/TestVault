"""Compare the cases you wrote with the model's, item by item.

Both sides run through the same deterministic checks, so the answer is not
"the model liked its own writing". Every line names the checklist item, which
side covered it, and what to add. Nothing here calls a model or writes to the
database: the caller supplies both sets of cases.
"""
from back.app.llm.prompts import case_eval
from back.app.services import case_checks

LIMIT = 20
DIMENSION_LABEL = {
    'executable': '可执行',
    'verifiable': '可验证',
    'coverage': '覆盖',
    'independence': '独立',
    'clarity': '清晰',
    'traceable': '可追溯',
}


def _prepare(cases, label):
    if not isinstance(cases, list):
        raise ValueError(f'{label}必须是用例数组')
    if len(cases) > LIMIT:
        raise ValueError(f'{label}一次最多 {LIMIT} 条')
    prepared = []
    for index, case in enumerate(cases):
        if not isinstance(case, dict):
            raise ValueError(f'{label}第 {index + 1} 条不是对象')
        title = str(case.get('title') or '').strip()
        if not title:
            raise ValueError(f'{label}第 {index + 1} 条缺少标题')
        steps = case.get('steps')
        if isinstance(steps, str):
            steps = [line.strip() for line in steps.splitlines() if line.strip()]
        if not isinstance(steps, list) or not steps:
            raise ValueError(f'{label}第 {index + 1} 条缺少步骤')
        prepared.append({
            'title': title[:300],
            'precondition': str(case.get('precondition') or '')[:4000],
            'steps': [str(step)[:2000] for step in steps][:40],
            'expected': str(case.get('expected') or '')[:4000],
            'risk_note': str(case.get('risk_note') or '')[:4000],
        })
    if not prepared:
        raise ValueError(f'{label}至少要有一条用例')
    return prepared


def _coverage(cases):
    """Best level per checklist item across one side's cases."""
    best = {}
    for index, case in enumerate(cases):
        for dimension, checks in case_checks.check(case).items():
            for key, (level, note) in checks.items():
                order = case_checks.LEVEL_ORDER[level]
                seen = best.get((dimension, key))
                if seen is None or order < seen[0]:
                    best[(dimension, key)] = (order, level, note, index, case['title'])
    return best


def _score(dimension, best):
    levels = {key: level for (dim, key), (_, level, *_) in best.items() if dim == dimension}
    return case_eval.dimension_score(dimension, levels)


def _row(dimension, key, best, source):
    seen = best.get((dimension, key))
    if seen is None:
        return {'level': 'missing', 'note': '', 'case_index': None, 'case_title': ''}
    order, level, note, index, title = seen
    return {'level': level, 'note': note, 'case_index': index, 'case_title': title}


def compare(mine, ai):
    """Return per-dimension scores plus who covered what."""
    mine_cases = _prepare(mine, '你的用例')
    ai_cases = _prepare(ai, 'AI 用例')
    mine_best = _coverage(mine_cases)
    ai_best = _coverage(ai_cases)

    dimensions = []
    only_mine = []
    only_ai = []
    both_missing = []
    for dimension, items in case_eval.CHECKS:
        label = DIMENSION_LABEL[dimension]
        dimensions.append({'key': dimension, 'label': label,
                           'mine': _score(dimension, mine_best),
                           'ai': _score(dimension, ai_best)})
        for key, _, text in items:
            left = _row(dimension, key, mine_best, 'mine')
            right = _row(dimension, key, ai_best, 'ai')
            entry = {'dimension': dimension, 'dimension_label': label,
                     'check': key, 'text': text}
            mine_has = left['level'] in ('present', 'partial')
            ai_has = right['level'] in ('present', 'partial')
            if mine_has and not ai_has:
                only_mine.append(dict(entry, level=left['level'], note=left['note'],
                                      case_index=left['case_index'], case_title=left['case_title']))
            elif ai_has and not mine_has:
                only_ai.append(dict(entry, level=right['level'], note=right['note'],
                                    case_index=right['case_index'], case_title=right['case_title']))
            elif not mine_has and not ai_has:
                both_missing.append(entry)

    mine_overall = round(sum(row['mine'] for row in dimensions) / len(dimensions), 1)
    ai_overall = round(sum(row['ai'] for row in dimensions) / len(dimensions), 1)
    summary = {'mine_cases': len(mine_cases), 'ai_cases': len(ai_cases),
               'mine_overall': mine_overall, 'ai_overall': ai_overall,
               'only_mine': len(only_mine), 'only_ai': len(only_ai),
               'both_missing': len(both_missing)}
    summary['verdict'] = (
        f'AI 多覆盖 {len(only_ai)} 项检查；你多覆盖 {len(only_mine)} 项；'
        f'双方都缺 {len(both_missing)} 项。分数只是检查表算出来的，不代表谁更对。')
    return {'dimensions': dimensions, 'only_mine': only_mine, 'only_ai': only_ai,
            'both_missing': both_missing, 'summary': summary,
            'notice': '这里比较的是"检查项有没有做到"，不是谁写得更好。读 AI 多出来的那几项，比分数有用。'}
