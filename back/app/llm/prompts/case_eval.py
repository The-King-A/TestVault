"""Prompts for AI case generation, independent judging and rewrite suggestions.

Every prompt forbids claiming that anything was executed. Context is serialised
with explicit newline delimiters so the same input always hashes the same way.
"""
import json

DIMENSIONS = (
    ('executable', '可执行：前置条件、具体输入、操作步骤齐全，照着做就能跑'),
    ('verifiable', '可验证：预期是状态码、字段值、金额、条数这类客观断言，没有「正常」「合理」'),
    ('coverage', '覆盖：命中了给定需求或风险中的具体条目，含边界与异常路径'),
    ('independence', '独立：不依赖别的用例的结果或执行顺序'),
    ('clarity', '清晰：一条用例一个意图，术语与需求一致'),
    ('traceable', '可追溯：能回指需求、条款或风险的具体位置'),
)

# Scoring is checklist-driven, not impression-driven. The judge never hands
# out a number: it lists which required elements a case is missing, and the
# service computes the score from those gaps. A lenient judge can like every
# case and still cannot award 5/5 to one that has no concrete data, because
# "no concrete data" is a listed check it must answer.
SCORE_MAX = 5
HIGH_SCORE = 4          # 4 and 5 still need a quoted reason
EVIDENCE_CLAMP = 3      # an unsupported 4 or 5 is lowered to this
RUBRIC = 'v4'

# Each check is (key, weight, text). Weights sum to 1 within a dimension.
CHECKS = (
    ('executable', (
        ('precondition_data', 0.40, '前置条件写明了具体数据或环境（账号、库存、状态、版本）'),
        ('steps_doable', 0.35, '每一步都是可照做的动作，没有「验证是否正常」这类模糊动作'),
        ('data_values', 0.25, '测试数据给出了具体值，不是「某用户」「任意密码」'),
    )),
    ('verifiable', (
        ('expected_observable', 0.45, '预期是可采集的结果（状态码、字段值、金额、条数），不是「成功」「正常」'),
        ('expected_evidence', 0.35, '预期能对应到可收集的证据（响应体、日志、数据库字段）'),
        ('no_side_effect', 0.20, '对「不该发生的变化」也写了断言（没建单、没扣库存、没发消息）'),
    )),
    ('coverage', (
        ('rule_hit', 0.40, '命中了需求或条款里的一条明确规则、边界或取值'),
        ('exception_path', 0.35, '覆盖了至少一个失败或异常路径'),
        ('not_duplicate', 0.25, '与同批其它用例不重复（同一规则换一个取值不算重复）'),
    )),
    ('independence', (
        ('no_other_case', 0.50, '不依赖其它用例的执行结果或顺序'),
        ('own_data', 0.30, '自己准备并清理数据，不借用前面用例留下的状态'),
        ('standalone', 0.20, '单独执行一次也能判定通过或失败'),
    )),
    ('clarity', (
        ('single_intent', 0.50, '一条用例只验证一件事'),
        ('title_readable', 0.30, '标题能独立读懂，不用翻正文'),
        ('no_ambiguity', 0.20, '没有歧义代词，操作对象和判断对象都写得明确'),
    )),
    ('traceable', (
        ('trace_point', 0.60, 'trace 指向具体需求条目、条款编号或风险名'),
        ('risk_note', 0.40, '风险字段说明了不测会漏掉什么'),
    )),
)

# level -> how much of the check's weight the case keeps
# Half-done work is worth less than half: a missing test datum or an assertion
# you cannot collect is what makes a case unusable, not a rounding difference.
LEVELS = (('present', 1.0), ('partial', 0.3), ('missing', 0.0))
LEVEL_NAMES = tuple(name for name, _ in LEVELS)
LEVEL_VALUE = dict(LEVELS)

CHECKS_BY_DIMENSION = dict(CHECKS)
CHECK_TEXT = {key: text for _, items in CHECKS for key, _, text in items}
CHECK_KEY = {text: key for _, items in CHECKS for key, _, text in items}


def dimension_score(name, levels):
    """Turn per-check levels into a 0-5 score. Unknown keys are ignored."""
    items = CHECKS_BY_DIMENSION[name]
    total = sum(weight for _, weight, _ in items)
    kept = 0.0
    for key, weight, _ in items:
        level = levels.get(key, 'present')
        kept += weight * LEVEL_VALUE.get(level, 0.0)
    return round(SCORE_MAX * kept / total, 1)


def gap_text(name, levels):
    """The checks a case does not fully meet, in plain Chinese, for the UI."""
    out = []
    for key, _, text in CHECKS_BY_DIMENSION[name]:
        level = levels.get(key, 'present')
        if level == 'present':
            continue
        out.append(('部分：' if level == 'partial' else '') + text)
    return out


def checklist_text():
    lines = []
    for name, items in CHECKS:
        lines.append(f'- {name}（{dict(DIMENSIONS)[name].split("：")[0]}）：')
        for key, _, text in items:
            lines.append(f'    - {key}：{text}')
    return '\n'.join(lines)

CASE_FIELDS = ('title', 'type', 'priority', 'precondition', 'steps', 'expected', 'risk', 'trace', 'data')
PRIORITIES = ('P0', 'P1', 'P2', 'P3')
TYPES = ('normal', 'boundary', 'exception', 'permission', 'regression', 'performance')

GENERATION_SCHEMA = json.dumps({
    'cases': [{'title': '标题', 'type': 'normal|boundary|exception|permission|regression|performance',
               'priority': 'P0|P1|P2|P3', 'precondition': '前置条件', 'steps': ['第一步', '第二步'],
               'expected': '可观察的预期结果', 'risk': '命中的风险名（必须取自给定风险）',
               'trace': '需求或条款中的具体位置', 'data': '用到的具体测试数据'}],
    'open_questions': ['需要人确认的问题'],
    'assumptions': ['这次生成所依赖的假设'],
}, ensure_ascii=False, indent=1)

REVIEW_SCHEMA = json.dumps({
    'cases': [{'index': 0,
               # Only the checks the case does NOT fully meet. Keys must come
               # from 检查清单; a dimension with nothing listed is scored full
               # marks on that dimension, so leaving it empty is a claim.
               'gaps': {name: {'check_key': 'partial 或 missing'} for name, _ in DIMENSIONS},
               # The keys must be the dimension names themselves: the parser
               # looks evidence up by name, so a key like "executable 的举证"
               # would silently read as "no evidence" and clamp every score.
               'evidence': {name: '给 4 或 5 分的维度引用用例原文；3 分及以下写「缺什么」'
                            for name, _ in DIMENSIONS},
               'defects': [{'severity': 'blocker|major|minor', 'where': '标题或步骤位置',
                            'problem': '具体问题', 'fix': '怎么改'}],
               'rewrite': {'title': '改后的标题', 'precondition': '改后的前置条件',
                           'steps': ['改后的第一步'], 'expected': '改后的预期', 'risk': '风险名',
                           'priority': 'P1', 'data': '改后的数据'}}],
    'rank': ['按质量从好到差排列的 index，必须包含每一条，不许并列'],
    'weakest_index': '这批里最差的那条的 index',
    'summary': {'overall_comment': '整体判断', 'top_risks': ['最该先补的风险']},
}, ensure_ascii=False, indent=1)


def _block(title, body):
    return f'### {title}\n{body}'


def _json(value):
    return json.dumps(value, ensure_ascii=False, indent=1)


def _scope_blocks(scope):
    kind = scope.get('kind')
    blocks = [_block('生成范围', {'kind': kind, 'id': scope.get('id'), 'title': scope.get('title')})]
    if kind == 'scenario':
        blocks.append(_block('需求原文', scope.get('requirement') or '（未填写）'))
        blocks.append(_block('风险清单', _json(scope.get('risks') or [])))
    elif kind == 'module':
        document = scope.get('document') or {}
        blocks.append(_block('模块文档', f"{document.get('title') or '未命名'} · 版本 {document.get('document_version') or '未标注'}"))
        blocks.append(_block('模块正文', document.get('content') or '（未填写）'))
        blocks.append(_block('模块条款', _json(scope.get('clauses') or [])))
        blocks.append(_block('模块内的场景', _json([{'title': s.get('title'), 'requirement': s.get('requirement'),
                                              'risks': s.get('risks') or []} for s in scope.get('scenarios') or []])))
    else:
        blocks.append(_block('项目说明', scope.get('description') or '（未填写）'))
        blocks.append(_block('项目文档', _json([{'title': d.get('title'), 'document_version': d.get('document_version')}
                                          for d in scope.get('documents') or []])))
        blocks.append(_block('项目场景', _json([{'title': s.get('title'), 'requirement': s.get('requirement'),
                                           'risks': s.get('risks') or []} for s in scope.get('scenarios') or []])))
        blocks.append(_block('项目条款要点', _json(scope.get('clauses') or [])[:6000]))
    blocks.append(_block('可用知识', _json([{'title': k.get('title'), 'summary': k.get('summary')}
                                        for k in (scope.get('knowledge') or [])])[:6000]))
    if scope.get('existing_cases'):
        blocks.append(_block('已有用例（不要重复）',
                             _json([{'title': c.get('title'), 'expected': c.get('expected')}
                                    for c in scope['existing_cases']])[:6000]))
    return '\n\n'.join(blocks)


def build_generation(scope, count=10):
    rules = '\n'.join([
        '- 只依据上面给出的需求、条款、风险与知识；不要编造不存在的接口、字段或外部系统。',
        '- 每条用例必须有具体输入与可观察断言；禁止「正常显示」「符合预期」这类模糊表述。',
        '- 至少覆盖 1 条正常路径、1 条边界、1 条异常路径；风险字段必须取自给定风险名单。',
        '- 一条用例只验证一个意图；步骤要能照着执行，预期要能被别人判定通过或不通过。',
        '- 不要声称你已经执行过任何测试；你没有运行环境。',
        '- 无法从材料确认的地方写进 assumptions 或 open_questions，不要猜。',
        f'- 用中文输出，生成 {count} 条左右，至少 6 条。',
    ])
    user = '\n\n'.join([
        '你是资深测试工程师，正在为一个项目编写可执行的功能测试用例。',
        _scope_blocks(scope),
        _block('评分维度（自检用）', '\n'.join(f'- {name}：{desc}' for name, desc in DIMENSIONS)
               + '\n- 评审者会逐项核对：前置数据、可采集的预期、异常路径、trace 位置。'),
        _block('硬性规则', rules),
        _block('输出格式（严格 JSON，不要代码块围栏，不要额外解释）', GENERATION_SCHEMA),
    ])
    return [{'role': 'user', 'content': user}]


def build_review(scope, cases, judge_label='评审模型'):
    rubric = '\n'.join(f'- {name}：{desc}' for name, desc in DIMENSIONS)
    rules = '\n'.join([
        '- 你是独立评审者。你**不给分**：你只把这条用例**确实没有做到**的检查项列进 gaps。',
        '- gaps 的 key 必须原样取自「检查清单」里的英文 key；partial 表示只做到一半，missing 表示完全没有。',
        '- **只列真正的缺口**。完全做到的项不要出现，不要写 present，也不要用 partial 表示「基本做到」。'
        '一条用例一个缺口都没有时，这一条的 gaps 就是空对象 {}。',
        '- 平均每三条用例能列出 1–3 个缺口是正常的；如果你给每条用例都列出了大部分检查项，'
        '说明你在按「大致还行」打分，而不是按检查项核对，请重读用例后只保留确实没做到的。',
        '- 核对的顺序固定：先看 data 与 precondition 有没有具体值，再看 expected 能不能被采集，'
        '然后看是否覆盖异常路径，最后看 trace 与 risk。',
        '- 4 或 5 分的维度必须在 evidence 里引用用例原文片段作证；没有引用证据的高分会被自动降到'
        f' {EVIDENCE_CLAMP} 分，并记在你名下。',
        '- 不要因为篇幅长、步骤多而少列缺口；写得长不等于写得好。',
        '- 只指出用例文本本身能证明的问题；材料没写的地方算缺失，写进 defects 并说明要补什么。',
        '- 给出 rank：把这一批按质量从好到差排成一条不重复、不并列的序列，包含每一条。',
        '- weakest_index 必须等于 rank 的最后一项。',
        '- rewrite 只在某条需要改时给出，字段必须完整、可直接替换原用例。',
        '- 不要声称你执行过用例；也不要给出「准确率」「通过率」这类没有执行依据的数字。',
        '- 用中文输出。',
    ])
    user = '\n\n'.join([
        f'你是{judge_label}，负责按统一检查清单审查下面这批测试用例。',
        _scope_blocks(scope),
        _block('待评审用例（索引即 index 字段）', _json(cases)),
        _block('评分维度', rubric),
        _block('检查清单（gaps 只能用这里的 key）', checklist_text()),
        _block('硬性规则', rules),
        _block('输出格式（严格 JSON，不要代码块围栏，不要额外解释）', REVIEW_SCHEMA),
    ])
    return [{'role': 'user', 'content': user}]


def build_refine(scope, case, index, feedback):
    rules = '\n'.join([
        '- 你只改这一条用例：保留它原本要验证的意图，补上评审指出的缺口。',
        '- 输出必须是完整用例，字段齐全，可直接替换；不要输出与本次修改无关的说明。',
        '- 若评审意见互相冲突，选择更容易被判定通过或不通过的那个改法，并在 changes 里说明。',
        '- 不要声称执行过用例。',
    ])
    user = '\n\n'.join([
        '你要根据两位独立评审的意见，把一条测试用例改到可以执行。',
        _block('范围', json.dumps({'kind': scope.get('kind'), 'title': scope.get('title')}, ensure_ascii=False)),
        _block('原用例（第 %d 条）' % index, _json(case)),
        _block('评审意见', _json(feedback)),
        _block('硬性规则', rules),
        _block('输出格式（严格 JSON）', _json({'case': {k: '改后的值' for k in CASE_FIELDS}, 'changes': ['改了什么']})),
    ])
    return [{'role': 'user', 'content': user}]
