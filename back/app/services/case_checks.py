"""Deterministic checks on a generated case, so the score has a floor of fact.

A model asked to grade its peer's prose will keep saying "looks complete": the
real double run sat at 5.0 for six cases in a row. These checks look at what
the case actually contains — a number, a collectable expectation, an exception
path, a trace — and the service lets them override the judge, never the other
way round. A judge may still find a semantic gap the code cannot see; it may
not wave away a missing test datum.
"""
import difflib
import re

LEVEL_ORDER = {'present': 0, 'partial': 1, 'missing': 2}

_SEVERITY = {'present': '毛', 'partial': '部分', 'missing': '缺'}

# Words that describe an intention rather than a result. A case whose expected
# value is only one of these has nothing to compare against after execution.
VAGUE_EXPECT = re.compile(r'^(成功|正常|正确|无误|可用|可行|合理|符合预期)[。！!]?$')
VAGUE_STEP = re.compile(r'验证是否(正常|正确|成功)|确认(无误|正常)|检查是否(正常|正确)')
NEGATION = re.compile(r'不|未|没有|禁止|拒绝')
EVIDENCE_HINT = re.compile(r'日志|数据库|响应|返回码|状态码|接口|HTTP|报错|快照|表')
SIDE_EFFECT = re.compile(r'库存|订单|余额|邮件|短信|消息|记录|流水|缓存')
RULES = re.compile(r'条款|规则|需求|验收|SOP|§|\d')
SETUP = re.compile(r'创建|准备|初始化|置为|插入|清理|删除|重置|构造')
CHAIN = re.compile(r'上一条|前一条|上一(个)?用例|复用上一步|继续前面|依赖上一')
EXCEPTION_WORDS = re.compile(r'失败|异常|超时|不足|非法|越界|为空|重复|并发|拒绝|错误|溢出|过期|篡改|降级')
VAGUE_RISK = re.compile(r'^(无|暂无|没有|/|—|-)$')
# A rejection is an outcome the case asserts, not a word in the title.
REJECTION = re.compile(r'失败|拒绝|报错|错误|不被允许|不允许|拦截|提示|无权限|超时|不足|越界|为空|重复')
SUCCESS = re.compile(r'成功|正常|200|已创建|已登录|新增')
# A datum you can actually pick up: an id, an amount, a named field.
CONCRETE = re.compile(r'[A-Za-z_]+\s*[:=]\s*\S|ID|id|编号|账号为|库存为|余额为|数量为|条数|金额')
# A risk that says what leaks if the case is skipped.
CONSEQUENCE = re.compile(r'漏|导致|影响|无法|误判|放行|资损|越权|数据错|不一致|回滚')


def _join(case, *fields):
    parts = []
    for field in fields:
        value = case.get(field)
        if isinstance(value, (list, tuple)):
            parts.extend(str(item) for item in value)
        elif value:
            parts.append(str(value))
    return ' '.join(parts)


def _has_value(text):
    """A concrete value is a number, an assignment, or a quoted literal."""
    return bool(re.search(r'\d', text) or '=' in text or '：' in text)


def _steps(case):
    return [str(item) for item in case.get('steps') or [] if str(item).strip()]


def check(case, batch_endings=None):
    """Return {dimension: {check_key: (level, note)}} for one case."""
    title = str(case.get('title') or '')
    precondition = str(case.get('precondition') or '')
    data = str(case.get('data') or '')
    expected = str(case.get('expected') or '')
    risk = str(case.get('risk') or '')
    trace = str(case.get('trace') or '')
    kind = str(case.get('type') or '')
    steps = _steps(case)
    body = _join(case, 'steps', 'expected', 'precondition')
    everything = _join(case, 'title', 'precondition', 'steps', 'expected', 'risk', 'data', 'trace')
    out = {}

    def put(dimension, key, level, note):
        out.setdefault(dimension, {})[key] = (level, note)

    # executable -------------------------------------------------------
    if not precondition.strip():
        put('executable', 'precondition_data', 'missing', '没有写前置条件（账号、库存、状态）')
    elif CONCRETE.search(precondition):
        put('executable', 'precondition_data', 'present', '')
    elif SETUP.search(precondition) or _has_value(precondition):
        put('executable', 'precondition_data', 'partial',
            '前置条件只说「已准备好」，没有给出可直接使用的账号、库存或编号')
    else:
        put('executable', 'precondition_data', 'partial', '前置条件里没有具体数据值，只有描述')

    vague = [index + 1 for index, step in enumerate(steps) if VAGUE_STEP.search(step)]
    if not steps:
        put('executable', 'steps_doable', 'missing', '没有可照做的步骤')
    elif vague:
        put('executable', 'steps_doable', 'partial',
            f'第 {vague[0]} 步是「验证是否正常」这类无法照做的动作，没写判断依据')
    else:
        put('executable', 'steps_doable', 'present', '')

    if not data.strip():
        put('executable', 'data_values', 'partial', 'data 字段为空，没有给出具体测试数据')
    elif not _has_value(data):
        put('executable', 'data_values', 'partial', 'data 里只有文字描述，没有具体取值')
    else:
        put('executable', 'data_values', 'present', '')

    # verifiable -------------------------------------------------------
    if not expected.strip():
        put('verifiable', 'expected_observable', 'missing', '没有写预期结果')
    elif VAGUE_EXPECT.match(expected.strip()):
        put('verifiable', 'expected_observable', 'missing',
            '预期只有「成功/正常」，没有可采集的结果（状态码、字段值、金额、条数）')
    else:
        put('verifiable', 'expected_observable', 'present', '')

    if EVIDENCE_HINT.search(expected):
        put('verifiable', 'expected_evidence', 'present', '')
    elif EVIDENCE_HINT.search(body):
        put('verifiable', 'expected_evidence', 'partial',
            '步骤提到了证据渠道，但预期结果没说要采集哪一项')
    else:
        put('verifiable', 'expected_evidence', 'partial',
            '没有说明用哪里的证据判断（响应体、日志、数据库字段）')

    if NEGATION.search(expected) or SIDE_EFFECT.search(expected):
        put('verifiable', 'no_side_effect', 'present', '')
    else:
        put('verifiable', 'no_side_effect', 'partial', '预期只写了成功，没有写「不该发生的变化」')

    # coverage ---------------------------------------------------------
    if not trace.strip():
        put('coverage', 'rule_hit', 'missing', 'trace 为空，没有指向任何需求或条款')
    elif not RULES.search(trace):
        put('coverage', 'rule_hit', 'partial', 'trace 里没有条款编号或规则名，无法回到依据')
    else:
        put('coverage', 'rule_hit', 'present', '')

    if REJECTION.search(expected):
        put('coverage', 'exception_path', 'present', '')
    elif kind in ('exception', 'boundary') or EXCEPTION_WORDS.search(everything):
        put('coverage', 'exception_path', 'partial',
            '标了边界或异常类型，但预期里没有写拒绝、报错或 4xx 这类失败结果')
    else:
        put('coverage', 'exception_path', 'missing', '只测了正常路径，没有失败或边界场景')

    if batch_endings and case.get('__duplicate__'):
        put('coverage', 'not_duplicate', 'partial', '与同批另一条用例几乎相同，只换了措辞')
    else:
        put('coverage', 'not_duplicate', 'present', '')

    # independence -----------------------------------------------------
    if CHAIN.search(body):
        put('independence', 'no_other_case', 'missing', '步骤依赖了别的用例（上一条、复用上一步）')
    else:
        put('independence', 'no_other_case', 'present', '')

    if CONCRETE.search(body) and SETUP.search(body):
        put('independence', 'own_data', 'present', '')
    elif SETUP.search(body) or CONCRETE.search(body):
        put('independence', 'own_data', 'partial',
            '写了准备或数据，但没有说明跑完怎么清理，可能影响后面的用例')
    else:
        put('independence', 'own_data', 'partial', '没有写自己准备或清理数据，可能借用环境残留')

    if steps:
        put('independence', 'standalone', 'present', '')
    else:
        put('independence', 'standalone', 'missing', '没有步骤，无法单独执行')

    # clarity ----------------------------------------------------------
    if len(steps) > 8:
        put('clarity', 'single_intent', 'partial', f'{len(steps)} 个步骤，像是把几件事合在一条里')
    elif REJECTION.search(expected) and SUCCESS.search(expected):
        put('clarity', 'single_intent', 'partial', '一条用例里同时要求成功与拒绝两种结果')
    else:
        put('clarity', 'single_intent', 'present', '')

    if len(title.strip()) < 8:
        put('clarity', 'title_readable', 'partial', '标题太短，离开正文读不出在测什么')
    else:
        put('clarity', 'title_readable', 'present', '')

    put('clarity', 'no_ambiguity', 'present', '')

    # traceable --------------------------------------------------------
    if not trace.strip():
        put('traceable', 'trace_point', 'missing', '没有 trace，缺陷回不到需求')
    else:
        put('traceable', 'trace_point', 'present', '')

    if not risk.strip():
        put('traceable', 'risk_note', 'missing', '没有写风险，不知道不测会漏什么')
    elif VAGUE_RISK.match(risk.strip()):
        put('traceable', 'risk_note', 'partial', '风险只写了「无」，没有说明漏测后果')
    elif CONSEQUENCE.search(risk):
        put('traceable', 'risk_note', 'present', '')
    else:
        put('traceable', 'risk_note', 'partial',
            f'风险写的是「{risk.strip()[:12]}」，没有说明漏测之后会发生什么')
    return out


def _fingerprint(case):
    return re.sub(r'[\s，。、；：,.;:0-9]+', '', str(case.get('title') or '') + _join(case, 'expected'))


def _alike(left, right):
    if not left or not right:
        return False
    return difflib.SequenceMatcher(None, left, right).ratio() >= 0.85


def batch(cases):
    """Check every case, flagging pairs that are the same test in two words."""
    seen = {}
    for index, case in enumerate(cases):
        fingerprint = _fingerprint(case)
        case['__duplicate__'] = any(_alike(fingerprint, other) for other in seen.values())
        seen[index] = fingerprint
    result = [check(case, batch_endings=True) for case in cases]
    for case in cases:
        case.pop('__duplicate__', None)
    return result


def notes(levels_by_dimension):
    """Human-readable reasons, in dimension order, for the page."""
    out = []
    for dimension, items in levels_by_dimension.items():
        for key, (level, note) in items.items():
            if level != 'present' and note:
                out.append(note)
    return out


def merge(model_levels, machine_levels):
    """Machine findings win; a judge may only make a check stricter."""
    merged = {}
    for dimension, machine in machine_levels.items():
        model = model_levels.get(dimension) or {}
        for key, (level, note) in machine.items():
            chosen = level
            if key in model and LEVEL_ORDER[model[key]] > LEVEL_ORDER[level]:
                chosen = model[key]
            merged.setdefault(dimension, {})[key] = chosen
    return merged


def severity(level):
    return _SEVERITY.get(level, level)
