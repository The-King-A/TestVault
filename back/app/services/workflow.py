"""Fixed generation → opposite-slot review, reusing immutable Workbench evidence."""
from back.app.services.workbench import required


NOTICES = {
    'completed': '生成与模型审查已完成，请人工核验。不同槽位不保证模型独立，模型审查仅供参考。',
    'generation_failed': '生成失败，未执行模型审查。请从运行历史查看证据后决定是否重跑。',
    'generation_empty': '生成没有可审查的用例，未执行模型审查。请人工核验生成记录。',
    'review_failed': '生成已保留，模型审查未完成。请从运行历史查看证据后决定是否重跑。',
}


class ReviewWorkflow:
    def __init__(self, workbench):
        self.workbench = workbench

    def run(self, data) -> dict:
        if not isinstance(data, dict) or set(data) != {'scenario_id', 'mode', 'generator'}:
            raise ValueError('工作流只接受scenario_id、mode、generator三个字段')
        scenario_id = required(data, 'scenario_id', 300)
        mode, generator = data['mode'], data['generator']
        if mode not in ('demo', 'live') or generator not in ('A', 'B'):
            raise ValueError('mode必须为demo/live，generator必须为A/B')
        self.workbench.scenario(scenario_id)
        reviewer = 'B' if generator == 'A' else 'A'
        if mode == 'live':
            try:
                for slot in (generator, reviewer):
                    self.workbench.config(slot)
            except Exception:
                raise ValueError('双槽位模型配置不可用，请检查服务端AI_A和AI_B配置') from None
        generation = self.workbench.run({'scenario_id':scenario_id, 'mode':mode, 'model':generator})
        review = None
        if generation['status'] != 'completed':
            status = 'generation_failed'
        elif not generation['cases']:
            status = 'generation_empty'
        else:
            try:
                review = self.workbench.run({'scenario_id':scenario_id, 'mode':mode, 'model':reviewer,
                                             'target_run_id':generation['id']}, review=True)
            except (ValueError, TypeError):
                # Expected changed-context/configuration preconditions have no review record.
                # PersistenceError deliberately propagates to the generic HTTP 500 boundary.
                status = 'review_failed'
            else:
                status = 'completed' if review['status'] == 'completed' else 'review_failed'
        changed = None if review is None else any(
            generation['snapshot'][key] != review['snapshot'][key]
            for key in ('scenario', 'clauses', 'knowledge'))
        notice = NOTICES[status]
        if changed:
            notice += ' 审查使用了更新的需求上下文，两阶段输入基线不同，请分别核对快照。'
        return {'status':status, 'generation':generation, 'review':review,
                'context_changed':changed, 'notice':notice}
