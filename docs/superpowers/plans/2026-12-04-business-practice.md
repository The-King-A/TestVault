# Business Practice Implementation Plan

> **For agentic workers:** Use subagent-driven-development to implement independent content tasks and review results.

**Goal:** 将16道现有练习改为业务场景，保留专业知识和旧学习证据。

**Architecture:** T系列独立内容定义供practice_seed读取，L系列沿用现有模块；种子保持insert-only。预览更新由lead在备份与精确比对后显式单事务执行。

**Tech Stack:** Python、SQLite、现有PracticeService、现有浏览器测试工具。

## Global Constraints

- 不改catalog知识正文，不连接默认Store/正式MySQL，不调用真实模型。
- 稳定T/L ID、主题、关联、status；更新预览题目时版本递增。
- 所有旧草稿/提交/快照/学习记录逐行保留，用户修改冲突拒绝。
- 不是Git仓库，不提交或创建worktree。

### Task 1: T01..T06订单场景

Files: create back/app/learning/practice_scenarios.py; modify back/app/learning/practice_seed.py; scoped tests back/tests/test_business_scenarios.py.

- [ ] 读取catalog的6个task和R1..R6，保留需求与关联主题。
- [ ] 先增加测试验证新业务题内容实际进入种子、重复seed不覆盖，运行确认RED。
- [ ] 定义T系列title/prompt/reference_answer/explanation/rubric/hints/mistakes，seed使用此内容，保持insert-only及原映射。
- [ ] 运行新测试和原practice_seed相关测试，解释需要调整的旧文案断言，冻结交接。

### Task 2: L01..L10业务场景

Files: modify back/app/learning/practice_library.py only; add back/tests/test_business_library.py if necessary.

- [ ] 逐题提供具体业务、给定规则和小步提问，正常语言回答即可；提供引用/评测练习所需完整样本而非要求自拟。
- [ ] 保留原主题与catalog_ids、稳定IDs和种子逻辑，参考答案、自查、提示、错误同步调整。
- [ ] 运行内容/种子相关测试，不增加镜像字符串匹配测试；人工逐题审查后冻结。

### Task 3: 保护性预览更新与验收

Lead owns .superpowers/preview/ related new explicit helper and tests, documentation.

- [ ] 独立审查全部16题，纠正业务规则与预期矛盾。
- [ ] 显式读取隔离预览库与当前服务元数据；保存SQLite备份并验证完整性。
- [ ] 在临时数据库验证旧内容预检、版本冲突回滚、16题更新和重复0更新、旧提交快照保留。
- [ ] 更新明确预览路径，在一事务预检全部旧题正文/版本后写入新正文并递增版本；前后逐行比较所有非题正文数据与知识内容。
- [ ] 全部后端相关回归及浏览器实际新题显示验证；记录预览URL、实测结果与未验证边界。
