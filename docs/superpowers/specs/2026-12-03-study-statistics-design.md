# B阶段：学习事实统计与个人记录导出

用户已批准 A→B→C 顺序。本规格细化已批准的 B 范围；只有 A 集成检查通过后才实施 B。采用已有学习表派生统计，不引入数据库扩展。

## 目标与边界

用户能了解最近学习和答题活动，并下载可阅读、可核对的个人记录。所有指标描述已发生的行为，不推断掌握度、正确率或模型能力。既有 `/api/export` 已含学习表的完整行，本阶段保留该接口，另提供学习专用的易读 JSON 摘要。

## 方案选择

采用读事务内派生摘要：数据量适合本地个人应用，新增结果可由已有证据重算。预聚合表会增加升级和一致性成本，目前没有必要；仅在浏览器拼接多个接口难以获得同一事务快照，因此后端聚合。

## 接口

- `GET /api/study/stats`：不接受查询参数。返回 `today`（Asia/Shanghai）、`summary` 与 `days`。
- `summary` 固定字段：`active_knowledge_count`、`learned_active_count`（个人状态为learned的当前活跃知识）、`study_event_count`（所有历史打卡，含后来归档知识）、`study_day_count`、`submission_count`（所有历史提交次数，含后来归档题）、`submitted_question_count`（曾提交的不同题数）、`latest_self_check_complete_count`（每题最新提交中completed=true的题数，含历史归档题）、`never_submitted_draft_count`（草稿题目从未存在提交，含历史归档题）。每个口径须在页面说明。
- `days` 是从 today 往前共14天的连续日期升序数组；每项 `date, study_event_count, submission_count`，无记录为0。打卡按表的study_date，提交按带时区at换算至Asia/Shanghai。禁止按UTC前缀截断；历史窗口外记录仍计总量。
- `GET /api/study/export`：不接受查询参数。返回 `format_version:1, exported_at, timezone:'Asia/Shanghai', notice, stats, knowledge, learning_records, study_events, questions, drafts, submissions, daily_plans, catalog_links`。stats与记录同一读事务内读取；knowledge/questions包含当前归档项；所有有version/body_json的记录保留外层ID/version与解析后的body；submission的当时question/knowledge快照保持不变。只选择固定学习相关表，不导出环境变量或模型密钥。该JSON为证据导出，不声称可直接恢复数据库。
- 未升级库沿用学习服务错误语义，由HTTP层输出既有通用500。坏查询参数400，未知路由404。

## 页面

独立 `/progress.html` 与 `/progress.js`，复用 `/study.css`。页面提供返回知识/练习链接、事实口径说明、总量数字、最近14天表格、下载个人学习记录JSON按钮。知识/练习页导航增加“学习记录”，不修改原页JS和编辑交互。

先显示loading；统计失败显示明确错误和重试按钮；不显示伪造0值。导出按钮点击时请求专用接口，只有成功且取得对象才创建Blob下载，文件名 `study-records-YYYY-MM-DD.json`；失败保留页面并显示错误。页面文案明确“自查勾全不等于答案正确；已学是自己设置的状态”。

## 实现边界

新增小型服务 `back/app/services/study_progress.py`，统一在单事务内读取所需表并派生统计，支持注入aware clock。路由在 `study_routes.py` 中接入，静态路由在 `server.py` 注册。无DDL、无启动时初始化、无任何POST。服务对已有有效记录执行严格时间解析；损坏记录明确报错，不静默跳过或伪造日期。

## 验收

临时SQLite测试覆盖：空状态、学习状态与打卡分离、同日多知识、同题多次提交取最新、勾全与未勾全、归档历史保留、UTC跨上海午夜、14天零填充、总量包含窗口外记录、导出版本和快照原样保留、只读前后完整行一致、非法查询、缺扩展。隔离浏览器覆盖数据呈现、下载解析、错误/重试、返回链接。然后运行后端全套和已有学习/练习浏览器回归，独立审查。禁止为了测试读写正式MySQL或默认Store。
