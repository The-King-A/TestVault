"""用户可见的错误文案：把服务层英文校验信息翻译成可执行的中文提示。

服务层内部的英文信息同时被单元测试用于定位，因此不改动它们；
只在 HTTP 边界（safe_error）把常见失败翻译成面向使用者的中文。
"""

PATTERNS = [
    ('fields do not match the contract', '提交的字段与当前页面版本不一致，请刷新页面后重试。'),
    ('must contain unique', '存在重复项，请去掉重复内容后重试。'),
    ('must be a list of at most', '列表条目过多或格式不对，请精简后重试。'),
    ('must be unique IDs', '存在重复或无效的 ID，请重新选择。'),
    ('nonnegative integer', '版本号不合法，请刷新页面后重试。'),
    ('non-negative integer', '版本号不合法，请刷新页面后重试。'),
    ('positive integer', '版本号不合法，请刷新页面后重试。'),
    ('answer must be non-empty', '答案不能为空，请写下你的作答后再提交。'),
    ('self_checks must contain', '自查勾选已过期，请刷新页面后重新勾选。'),
    ('published question requires', '发布题目需要至少一个启用中的知识点和自查要点。'),
    ('invalid question status', '题目状态不合法，请选择草稿、已发布或已归档。'),
    ('question unavailable or archived', '这道题已归档或暂时不可用，请返回列表选择其他题目。'),
    ('invalid or unavailable question', '所选题目不可用，请重新选择。'),
    ('invalid or archived knowledge', '所选知识点不存在或已归档，请重新选择。'),
    ('invalid or archived reference', '关联对象不存在或已归档，请重新选择。'),
    ('knowledge cannot reference itself', '知识不能关联自己。'),
    ('unknown or read-only asset field', '提交了页面不支持修改的字段，请刷新页面后重试。'),
    ('asset does not exist', '资产不存在或已被删除，请刷新列表。'),
    ('unknown asset kind', '资产类型不支持，请刷新页面后重试。'),
    ('asset payload must be an object', '提交的数据不是有效对象，请刷新页面后重试。'),
    ('invalid asset or reference', '资产内容或关联关系不合法，本次没有保存任何修改。'),
    ('invalid candidate', '候选内容不合法，本次没有保存任何修改。'),
    ('source must be a completed generation', '来源必须是已完成的生成记录。'),
    ('only ai_adopted cases have source_run_id', '只有 AI 收录的用例才能带来源运行。'),
    ('risk and risk_note disagree', '风险等级与风险说明不一致，请检查后再保存。'),
    ('include_archived must be boolean', '筛选参数不合法，请刷新页面后重试。'),
    ('expected_version', '版本号不合法，请刷新页面后重试。'),
    ('note must be at most 4000 characters', '练习记录过长（最多 4000 字），请精简后再保存。'),
    ('note must be text', '练习记录必须是文字。'),
    ('draft must map known exercise', '练习答案格式不对，请刷新页面后重新填写。'),
    ('status must be not_started', '任务状态值不合法，请刷新页面后重试。'),
    ('submit must be boolean', '提交标记不合法，请刷新页面后重试。'),
    ('deferred_until', '推迟日期不合法，请重新选择日期。'),
    ('Completion requires', '完成自查前需要填完必填练习、勾满步骤并提交。'),
    ('Complete current prerequisites', '请先完成前置任务，再继续这项任务。'),
    ('invalid learning state', '学习状态不合法，请刷新页面后重试。'),
    ('flags must contain unique', '标记值不合法，请刷新页面后重试。'),
    ('timestamp', '时间数据不合法，请刷新页面后重试。'),
    ('date', '日期数据不合法，请刷新页面后重试。'),
    ('section.', '教学补充的小节标题或正文不合法，请检查后再保存。'),
    ('sections must contain title/body', '教学补充的小节必须同时有标题和正文。'),
    ('must be nonempty text', '必填内容不能为空，请填写后再保存。'),
    ('must be non-empty text', '必填内容不能为空，请填写后再保存。'),
    ('non-empty text', '必填内容不能为空，请填写后再保存。'),
    ('at most 20000 characters', '文本过长（最多 20000 字），请精简后再保存。'),
    ('at most 300', '编号过长或过多，请精简后重试。'),
    ('version conflict', '内容已被更新，请保留草稿、刷新后再保存。'),
    ('clock must return an aware datetime', '时间来源不合法，请刷新页面后重试。'),
]

CONFLICT_FALLBACK = '内容已被更新或正在被写入，请保留草稿后刷新再试。'
VALUE_FALLBACK = '请求内容不符合要求，请检查输入后重试。'


def explain(error, kind):
    """Return a Chinese message for a service-layer error.

    Service messages that are already written in Chinese are shown as-is: they
    name the concrete field or rule, which the generic fallbacks cannot.
    """
    text = str(error).strip()
    if any('\u4e00' <= char <= '\u9fff' for char in text) and len(text) <= 300:
        return text
    lowered = text.lower()
    for needle, message in PATTERNS:
        if needle.lower() in lowered:
            return message
    return CONFLICT_FALLBACK if kind == 'conflict' else VALUE_FALLBACK
