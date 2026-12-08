# 源码导览

在 VS Code 中打开整个仓库根目录，不要只打开单个文件。当前是原生前端 + Python 标准库 HTTP 服务 + MySQL；默认连接本机 `ai_test_revelution`。显式数据库路径保留 SQLite 回归/旧库工具，不代表默认服务仍使用 SQLite。尚未迁移 FastAPI。

## 目录职责

```text
ai_test/
├─ front/
│  ├─ pages/                   HTML 页面
│  └─ assets/
│     ├─ js/                   浏览器交互与 API 请求
│     └─ css/                  页面样式
├─ back/
│  ├─ app/
│  │  ├─ api/                  HTTP 路由、静态资源白名单、响应
│  │  ├─ services/             资产与实验业务流程
│  │  ├─ db/
│  │  │  ├─ repositories/      实体访问与事务（MySQL/显式SQLite）
│  │  │  ├─ migrations/        数据结构与升级
│  │  │  └─ seeds/             首次初始化的内置学习数据
│  │  ├─ llm/
│  │  │  ├─ clients/           模型配置及兼容接口调用
│  │  │  └─ prompts/           任务提示词构造
│  │  └─ config.py             项目根目录、前端与默认数据库路径
│  ├─ tools/                   离线备份、恢复 CLI
│  ├─ tests/                   后端回归测试
│  └─ requirements-dev.txt     开发工具依赖
├─ tests/e2e/                  隔离浏览器验证与临时服务
├─ data/                       个人数据库及备份，不随代码移动
├─ artifacts/                  验证截图
├─ docs/                       设计、实施计划与验证说明
└─ server.py                   兼容旧启动命令的薄入口
```

## 保留的项目教学路径

项目教学现由 /learning.html 访问，以项目任务和每日可调整清单串联知识、练习、自查与历史。页面在 [项目教学页](<../front/pages/learning.html>)，交互在 [教学脚本](<../front/assets/js/learning.js>)，样式在 [教学样式](<../front/assets/css/learning.css>)。原工作台使用 /workbench.html 访问。

课程内容在 [课程目录](<../back/app/learning/catalog.json>)，由 [课程加载器](<../back/app/learning/catalog.py>) 校验；学习进度业务在 [学习服务](<../back/app/services/learning.py>)，独立扩展结构及显式升级由 [学习结构](<../back/app/db/learning_schema.py>) 和 [升级工具](<../back/tools/upgrade_learning.py>) 管理。正常启动不自动建学习表。正式上线状态以 [教学验证记录](<learning-verification.md>) 为准，用户流程见 [教学教程](<learning-tutorial.md>)。

## 已上线的统一学习路径

根入口 / 已切换到知识学习，/practice.html 为每日练习；/learning.html 与 /workbench.html 保留。正式 MySQL 已显式升级至37表，初始化六份教学补充、六题、14条知识关联和四份带来源知识及初始修订，原27表既有行与结构保留。实际备份恢复、有限标记写入及进程重启后的完整核对见 [统一学习验证记录](<unified-study-verification.md>)。

| 职责 | 本轮源码入口 |
| --- | --- |
| 学习首页（聚合入口） | [home.html](<../front/pages/home.html>)、[home.js](<../front/assets/js/home.js>)、[home.css](<../front/assets/css/home.css>) |
| 知识与练习页面 | [study.html](<../front/pages/study.html>)、[practice.html](<../front/pages/practice.html>) |
| 页面交互与样式 | [study.js](<../front/assets/js/study.js>)、[practice.js](<../front/assets/js/practice.js>)、[study.css](<../front/assets/css/study.css>) |
| 薄 HTTP 分派 | [study_routes.py](<../back/app/api/study_routes.py>) |
| 教学补充、个人记录、显式当天学习 | [StudyService](<../back/app/services/study.py>) |
| 题目、手动清单、草稿、提交与历史快照、练习过程记录 | [PracticeService](<../back/app/services/practice.py>)（`practice_journals` 表随学习扩展 v2 建立；`GET/POST /api/practice/questions/<id>/journal`，版本 CAS、4000 字上限） |
| 扩展结构、显式升级与初始内容 | [study_schema.py](<../back/app/db/study_schema.py>)、[upgrade_study.py](<../back/tools/upgrade_study.py>)、[study_mapping.py](<../back/app/learning/study_mapping.py>)、[practice_seed.py](<../back/app/learning/practice_seed.py>) |

学习首页 `/home.html` 只读聚合 `GET /api/learning`、`GET /api/study`、`GET /api/practice`，不新增后端接口；全站导航的“学习首页”都指向它，`/` 仍是原工作台首页。项目任务状态仍是未开始/练习中/已完成，已完成任务在任务页顶部提供“练习回顾”（`#review/<任务 ID>` 只读快照视图）与“重新练习”（二次确认后清空草稿与勾选、退回练习中，提交历史保留），见 [learning.js](<../front/assets/js/learning.js>)。知识正文仍由原资产服务维护，且编辑入口只保留在资产页：知识学习页只读展示基础正文/示例/易错与教学补充，为空时给出“尚未填写”提示和 `/assets.html#<知识 ID>` 链接；教学补充在资产页同一知识下方的独立区域保存，以 `teaching_version` 做乐观并发，不回写基础正文；个人学习记录分开处理；正常启动校验结构，正式升级是已单独执行的显式操作。使用流程见 [统一学习教程](<unified-study-tutorial.md>)；恢复比较修复、K01精确映射白名单、实际部署证据及仍未解释的早期 metadata 查询失败见 [统一学习验证记录](<unified-study-verification.md>)。

## 建议阅读顺序

1. 从 [知识学习页](<../front/pages/study.html>)、[每日练习页](<../front/pages/practice.html>) 及上表的交互脚本看当前主流程；原工作台对应 [页面](<../front/pages/index.html>) 和 [交互](<../front/assets/js/app.js>)，资产管理对应 [页面](<../front/pages/assets.html>) 和 [交互](<../front/assets/js/assets.js>)。
2. 看 [HTTP 服务](<../back/app/api/server.py>)：请求如何变成业务调用、哪些 URL 能访问静态文件。物理目录变化不改变 `/app.js`、`/assets.html` 等公开地址。
3. 看 [工作台服务](<../back/app/services/workbench.py>) 和 [资产服务](<../back/app/services/assets.py>)：场景、用例、生成审查、人工复核、版本冲突及收录逻辑。
4. 看 [数据库访问](<../back/app/db/repositories/store.py>)、[MySQL连接边界](<../back/app/db/mysql.py>)、[方言](<../back/app/db/dialects.py>)、[MySQL表结构](<../back/app/db/migrations/mysql_schema.sql>)，理解关联、事务、版本冲突与快照。
5. 看 [模型客户端](<../back/app/llm/clients/openai_compatible.py>) 与 [提示词](<../back/app/llm/prompts/test_cases.py>)。这是调用边界，不是已实现的完整测评引擎。
6. 最后看 [后端测试](<../back/tests/>) 和 [浏览器验证](<../tests/e2e/assets-browser.cjs>)。

内置知识和场景在 [初始化数据](<../back/app/db/seeds/builtin.py>)；日常编辑以 MySQL `ai_test_revelution` 为准；原 [SQLite数据库](<../data/workbench.db>) 仅保留旧数据，不应通过改 seed 覆盖已有内容。

## 从项目根目录运行

```powershell
.\.venv\Scripts\python.exe -m back.app.api.server
.\.venv\Scripts\python.exe -m pytest back/tests -q
.\.venv\Scripts\python.exe -m back.tools.backup --help
node tests/e2e/assets-browser.cjs
```

前端由后端在同一地址提供，不需要单独启动前端服务器。浏览器验证自行创建临时库和随机端口，不要用个人数据库做测试。备份恢复的停写条件及限制见 [README](<../README.md>)。

## 2026-12-03：A 阶段源码扩容与待复习入口

A 实现和内容、后端、映射/扩容、界面四项独立审查均 PASS。当前源码课程目录为16个知识点，题库为原6道题加10道新题。上文2026-12-02的37表、6份教学补充和6道题是已部署历史；本轮正式 MySQL 内容扩容未执行，正式库仍以前次基线加用户/验证新增内容为准。B 的统计/导出源码与隔离验证 gate 已通过，见 [B阶段验证记录](<unified-study-verification.md#2026-12-03b-阶段完成源码与隔离验证>)；C 源码、独立审查与隔离集成已完成，正式部署与真实模型验证仍待执行。

| 职责 | A 阶段入口与边界 |
| --- | --- |
| 课程内容 | [catalog.json](<../back/app/learning/catalog.json>) 保留 K01–K06 和 T01–T06，追加 K07–K16；课程 ID 与资产 ID 通过映射解析，不能直接等同。 |
| 新题库 | [practice_library.py](<../back/app/learning/practice_library.py>) 提供 `seed_library_questions(store) -> int`，插入 L01–L10，已存在即跳过；[practice_seed.py](<../back/app/learning/practice_seed.py>) 保留原6题。参考为教学用途、非唯一正确答案。 |
| 映射与保留校验 | [study_mapping.py](<../back/app/learning/study_mapping.py>) 维护16条课程映射与精确资产身份校验，保留原 K01 的已审批精确摘要例外；先完整检查冲突，再补缺失教学/链接，保留用户正文、修订和记录。 |
| 已升级库内容扩容 | [expand_study.py](<../back/tools/expand_study.py>) 提供 `expand_study(store) -> dict`，返回 `links/teaching/questions` 新增数；单事务，无 DDL，不改 ledger，重复为0/0/0；复用题库种子的同一连接，失败整体回滚。旧升级入口和正常启动均不承担本轮扩容。 |
| 待复习与状态 | [practice.py](<../back/app/services/practice.py>) 从最新提交快照派生未勾全的自查项，并纳入从未提交的草稿；bootstrap 提供 `knowledge_questions` 和 `my_status`。这是学习进度，不判断答案正确性。 |
| API 与界面 | [study_routes.py](<../back/app/api/study_routes.py>) 分派 `GET /api/practice/mistakes`；[practice.js](<../front/assets/js/practice.js>) 展示待复习及局部失败；[study.js](<../front/assets/js/study.js>) 在列表和详情展示关联题数与已提交题数，保留已有搜索/筛选与草稿保护。 |
| 针对回归 | [test_practice_library.py](<../back/tests/test_practice_library.py>)、[test_study_expansion.py](<../back/tests/test_study_expansion.py>)、[test_practice.py](<../back/tests/test_practice.py>)、[test_practice_http.py](<../back/tests/test_practice_http.py>) 覆盖内容、幂等保留、冲突回滚、快照计数与路由；[a-browser.cjs](<../tests/e2e/a-browser.cjs>) 与 [study-browser.cjs](<../tests/e2e/study-browser.cjs>) 使用临时 SQLite 与随机端口。 |

显式 `python -m back.tools.expand_study` 仅是待执行操作说明：执行前须停止所有写入、取得有效备份并完成恢复验证，本次没有运行。隔离 SQLite 的事务/保留证据不等同真实 MySQL 锁与回滚验证。lead 全套为484 passed、6 skipped（58.88s，exit 0），后续仅教学措辞修正后35项针对测试通过（0.61s）；独立浏览器 A/原学习回归均 PASS，`pageErrors=[]`、390px 无溢出。审查链接、测试顺序和证据边界见 [A阶段验证追加记录](<unified-study-verification.md#2026-12-03a-阶段完成源码与隔离验证>)。

## 2026-12-03：B 阶段学习统计与证据导出

B 源码提供 `/progress.html`、`GET /api/study/stats` 与 `GET /api/study/export`。两个 GET 接口均不接受查询参数，按已有学习表派生只读结果，不增加 DDL 或启动时初始化，也不写学习事件、个人状态或提交。B 源码与隔离验证 gate 已通过：lead 全套542 passed、6 skipped（55.11s，exit 0），服务独审53项与只读探针、页面独审8项 HTTP 及隔离浏览器均 PASS，证据见 [B阶段验证记录](<unified-study-verification.md#2026-12-03b-阶段完成源码与隔离验证>)。本轮正式 MySQL 扩容、服务重启均未执行，没有调用真实模型；真实 MySQL 读快照及内容扩容仍待验证。

| 职责 | B 阶段源码入口 |
| --- | --- |
| 学习记录页面 | [progress.html](<../front/pages/progress.html>) 提供知识/练习导航、加载与错误区域；[study.html](<../front/pages/study.html>)、[practice.html](<../front/pages/practice.html>) 增加“学习记录”导航。 |
| 统计呈现与下载 | [progress.js](<../front/assets/js/progress.js>) 请求统计，检查8项计数和连续14天日期后呈现口径与表格；支持统计失败重试、独立导出错误，先解析并检查 JSON 再创建 Blob，下载名 `study-records-YYYY-MM-DD.json`；复用 [study.css](<../front/assets/css/study.css>)。 |
| HTTP 与静态入口 | [study_routes.py](<../back/app/api/study_routes.py>) 分派两个 GET 并拒绝查询参数；[server.py](<../back/app/api/server.py>) 注册 `/progress.html` 和 `/progress.js` 静态白名单。 |
| 统计与导出 | [study_progress.py](<../back/app/services/study_progress.py>) 的 `StudyProgressService.stats(self) -> dict` 与 `StudyProgressService.export(self) -> dict` 共用固定表白名单和统计派生；严格解析日期与带时区时间，损坏记录报错，不静默跳过或修复。 |
| 同一事务快照 | [dialects.py](<../back/app/db/dialects.py>) 为 SQLite 开启读事务、MySQL 使用 `START TRANSACTION WITH CONSISTENT SNAPSHOT`；[mysql.py](<../back/app/db/mysql.py>) 连接设为 `REPEATABLE READ`。同一导出中的统计和记录来自一次读取，页面统计请求与随后导出请求仍各自独立。 |
| 回归源码索引 | [test_study_progress.py](<../back/tests/test_study_progress.py>)、[test_study_progress_http.py](<../back/tests/test_study_progress_http.py>) 与 [progress-browser.cjs](<../tests/e2e/progress-browser.cjs>) 为针对测试和隔离浏览器脚本；此处列出源码，不代表本次文档更新执行过它们。 |

统计口径分三类、不相加：知识学习（当前活跃知识、活跃知识中 `learned` 数、历史打卡次数、打卡天数）、答题练习（历史提交次数、曾提交题数、最新提交自查勾全题数、从未提交的草稿题数、写过练习记录的题数）、项目教学（已开始任务数、已完成自查任务数、提交练习次数、提交过的任务数）；另有跨类只按天统计的活跃天数与连续学习天数。项目教学表是可选扩展，未启用时 `learning.available` 为 false 且页面明确说明“显示为 0 而不是真实为 0”。14天窗口为上海今天及前13天，日期升序、空日补0，列为打卡/答题提交/项目提交/练习记录/合计；打卡按 `study_date`，其余按带时区时间换算上海日期，总量保留窗口外历史。`timeline` 把四类活动合成最多30条倒序时间线。`learned` 是个人设置的状态，自查勾全不证明答案正确或掌握。

学习专用导出保留知识/教学、个人记录、打卡、题目及知识关联、草稿、提交、每日清单、练习过程记录、课程映射与统计。外层 ID/版本保留，`body_json` 解析为 `body`，提交当时的题目/知识快照不改写，归档项不丢弃；`format_version=3`（v2 增加 `journals`，v3 增加 `project_progress`、`project_plans`）并标明 `Asia/Shanghai` 与导出时间。这是可阅读核对的 JSON 证据，不是数据库恢复格式。既有 `/api/export` 和离线恢复职责保持原边界，使用流程见 [B阶段教程](<unified-study-tutorial.md#学习记录统计与个人导出b-阶段>)。

## 2026-12-03：C 阶段固定生成与互审源码

C 已实现固定“场景 → A/B 生成 → 另一槽位审查该次生成 → 人工复核”，不扩展 DDL，不新增工作流台账，不做自由画布、自动循环或自动采纳。源码、服务/页面独立审查与隔离集成 gate 均完成；lead 最终全套 **593 passed、9 skipped / 66.80s / exit 0**，9项跳过包含新增3项 opt-in MySQL 和原6项，未计通过。服务独审59项、4项既有回归及14组探针 PASS，页面独审隔离浏览器及独立探针 PASS；不代表正式部署或真实模型验证。

| 职责 | C 阶段源码入口 |
| --- | --- |
| 页面与入口 | [workflow.html](<../front/pages/workflow.html>) 独立展示配置、实际阶段结果、双阶段证据与人工复核；[index.html](<../front/pages/index.html>) 仅增加原工作台导航链接，保留既有实验与历史入口。 |
| 浏览器交互 | [workflow.js](<../front/assets/js/workflow.js>) 复用 `/api/bootstrap`，同步请求期间锁定操作、不伪造阶段进度，保留中断前证据并标明旧结果；用 `textContent` 呈现模型/用户文字，保存有理由的三种人工决定并显示服务器实际历史。 |
| 固定流程编排 | [workflow.py](<../back/app/services/workflow.py>) 的 `ReviewWorkflow.run(self, data) -> dict` 严格接受 `scenario_id/mode/generator`，Live 预检双槽位；用生成 ID 作为另一槽位 `target_run_id`，返回 `completed/generation_failed/generation_empty/review_failed` 及实际记录。 |
| 证据与保存失败 | [workbench.py](<../back/app/services/workbench.py>) 复用既有生成/审查、快照与人工历史契约；保存异常转为独立 `PersistenceError(Exception)`，保留内部 cause，经 HTTP 通用500输出，不被编排捕获成普通 `review_failed`。配置/传输等操作性错误采用固定公开提示，不导出任意异常敏感文本。 |
| HTTP 分派 | [server.py](<../back/app/api/server.py>) 注册 `/workflow.html`、`/workflow.js` 与 `POST /api/workflow/run`，拒绝查询参数、沿用同源/JSON/体积限制；HTTP 200表示实际阶段响应，不表示每阶段都成功。 |
| 回归源码索引 | [test_workflow.py](<../back/tests/test_workflow.py>)、[test_workflow_http.py](<../back/tests/test_workflow_http.py>)、[workflow-browser.cjs](<../tests/e2e/workflow-browser.cjs>)、[workflow_browser_server.py](<../tests/e2e/workflow_browser_server.py>)；测试使用显式临时 SQLite、随机端口和确定性假 transport，不代表在线模型准确率。 |

生成错误/空用例停止审查；审查错误保留已保存生成，前置异常可返回 `review: null`，不会造审查记录。两阶段各自捕获不可变快照，`context_changed` 只比较 `scenario/clauses/knowledge`，为真时警告输入基线不同，无审查为 `null`。人工复核面向完成且非空的生成，必填理由并支持 `accepted/rejected/needs_revision`；模型意见和人工结论均不是事实裁判。

工作流整体状态仅在本次响应中，没有台账、幂等或恰好一次保证；500或中断后先查运行历史，再决定重跑，Live 重跑会再次调用。Demo 为固定样例，双槽位不保证模型独立，本轮无真实模型调用、正式 MySQL 扩容或正式服务重启。设计见 [C规格](<superpowers/specs/2026-12-03-ai-review-workflow-design.md>)，使用步骤见 [C教程](<unified-study-tutorial.md#固定生成与互审工作流c-阶段>)；服务/页面作者报告分别为 [服务报告](<../.superpowers/c/service-report.md>)、[页面报告](<../.superpowers/c/web-report.md>)，独审见 [服务独审](<../.superpowers/c/service-review.md>)、[页面独审](<../.superpowers/c/web-review.md>)，整体证据见 [验证记录](<unified-study-verification.md>)。

本次冻结包含 A 扩容入口的锁前快照修复：MySQL 在普通读取/结构校验前先取得迁移 ledger 的 `FOR UPDATE` 锁，避免等待期间提前建立旧快照。源码与离线独审28 passed、3 deselected，详见 [快照锁序独审](<../.superpowers/a/mysql-snapshot-review.md>)；新增 [opt-in MySQL测试](<../back/tests/test_study_expansion_mysql.py>) 仅提供待授权的真实隔离验证入口，实际 MySQL 未运行，不把离线次序探针当成真实 InnoDB 并发验证。正式停写、备份恢复验证、扩容及重启要求保持不变。

## 2026-12-04：知识正文内容源与共享操作提示

知识正文的可信来源是 [knowledge_assets.json](<../back/app/learning/knowledge_assets.json>)，由 [knowledge_assets.py](<../back/app/learning/knowledge_assets.py>) 校验（纯文本、长度区间、键必须是 K01 形式的课程 ID）。[study_mapping.py](<../back/app/learning/study_mapping.py>) 的 `initialize_catalog(db, catalog, bodies=None)` 在**新建**节点时直接写入正文，不再写 `Source: learning/catalog.json ...` 占位串；已有空正文的库由显式工具 [fill_knowledge_content.py](<../back/tools/fill_knowledge_content.py>) 补齐（默认 dry-run，`--apply` 才写，单事务、按版本 CAS、只填空值或占位串、写 `asset_revisions`，MySQL 下先锁 `knowledge_nodes` 再读，避免 REPEATABLE READ 旧快照）。

保存类操作的反馈由 [notice.js](<../front/assets/js/notice.js>) + [notice.css](<../front/assets/css/notice.css>) 提供：脚本用 `MutationObserver` 只镜像 `#message`、`#error`、`#asset-message`、`#asset-error`、`#learning-error`、`#workflow-status`、`#review-message`、`#review-error` 的新文案到右下角 `position:fixed` 区域，成功 4.5s、信息 3.5s、错误 10s 自动消失，最多 3 条，可手动关闭；「正在」「请稍候」一类进行中文案不成为常驻通知。它**不修改**被监视节点，所以页面横幅仍是权威文案来源，滚动后由通知保证可见性。新增静态资源必须同时登记 [server.py](<../back/app/api/server.py>) 的 `STATIC_FILES` 与 [test_layout.py](<../back/tests/test_layout.py>) 的 `STATIC`，否则白名单一致性测试失败。

验证：`back/tests` 614 passed / 9 skipped；[test_notice_assets.py](<../back/tests/test_notice_assets.py>) 覆盖七页引用、加载顺序、白名单与「不写被监视节点」；[notice-browser.cjs](<tests/e2e/notice-browser.cjs>) 覆盖滚动可见、自动消失、失败注入与 390px 布局。记录见 [验证记录](<unified-study-verification.md#2026-12-04保存类操作的可视反馈>)。

## 2026-12-05：导航与文案的统一入口

- 九页导航（`nav[aria-label="主导航"]`）由 [patch_nav.py](<../.superpowers/ux/patch_nav.py>) 一次性生成，样式在 `study.css` / `home.css` / `learning.css` / `assets.css` 末尾的 `unified navigation` 段落；工作台与工作流页用同一组链接 + 各自的面板按钮。
- 服务层异常的英文原文保留给单元测试，面向读者的一律经 [messages.py](<../back/app/api/messages.py>) 的 `explain()` 转换。
- 前端时间统一走各脚本里的 `when()`；中文枚举走 `STATE_LABEL` / `STATUS_LABEL`。

## 2026-12-06：AI 用例生成与互审

设计说明见 [ai-case-eval.md](<ai-case-eval.md>)。代码分布：

- 模型槽位与配置：[registry.py](<../back/app/llm/registry.py>) 读 `data/models.json`（`AI_MODELS_FILE` 可覆盖），只暴露 `public()`（不含密钥）；[client.py](<../back/app/llm/client.py>) 是唯一的出网口，禁重定向、限 2MB 响应、错误分支中文。
- 提示词与评分锚点：[case_eval.py](<../back/app/llm/prompts/case_eval.py>) 里 `DIMENSIONS` / `ANCHORS` / `GENERATION_SCHEMA` / `REVIEW_SCHEMA`，以及 `build_generation` / `build_review` / `build_refine`。
- 编排：[eval_workflow.py](<../back/app/services/eval_workflow.py>) 的 `scope_context()` 汇总范围资产，`EvalService` 依次 生成 → 逐个评审 → 聚合 → 只对「需要人工看」的前 5 条改写；`aggregate()` 的六条标记规则与「没有评委也要人工看」的判断都在这里。
- 存储：[eval_schema.py](<../back/app/db/eval_schema.py>) 三张表 + 账本，显式升级 [upgrade_eval.py](<../back/tools/upgrade_eval.py>)；采纳建议会补写一条 `ai_runs` + `run_snapshots` 再走 `AssetService.adopt()`，因此用例来源可回溯到具体运行。
- 接口：[eval_http.py](<../back/app/api/eval_http.py>) 的 `dispatch()`，由 [server.py](<../back/app/api/server.py>) 在静态文件之前调用；`/api/eval/*` 不接受 query 参数。
- 页面：[eval.html](<../front/pages/eval.html>) + [eval.js](<../front/assets/js/eval.js>) + [eval.css](<../front/assets/css/eval.css>)，十项导航里的「AI 评测」。

## 2026-12-07：手动执行记录

| 位置 | 职责 |
| --- | --- |
| `back/app/services/case_executions.py` | 执行记录的读写：结果白名单（通过/失败/阻塞）、日期不得晚于今天、实际结果必填、按日期倒序汇总 |
| `back/app/db/study_schema.py` | 学习扩展到 v3：`_TABLES_BY_VERSION` 与 `ADDITIONS` 决定每个版本该有什么表，v1/v2 库可增量补齐 |
| `back/app/api/server.py` | `GET/POST /api/cases/<id>/executions`，写入返回 201，缺扩展时 500 并提示升级 |
| `front/assets/js/assets.js` | 资产页用例编辑器下方的 `#case-executions` 面板，只记录、不评分 |

## 2026-12-07：客观题判分

| 关注点 | 位置 |
| --- | --- |
| 题目类型与判分 | [practice.py](../back/app/services/practice.py)：`QUESTION_KINDS`、`_objective()` 校验、`grade()` 按 `answer_key` 比对 |
| 路由 | [study_routes.py](../back/app/api/study_routes.py)：`POST /api/practice/questions/<id>/grade` |
| 题库与导入 | [question_bank.json](../back/app/learning/question_bank.json)、[seed_question_bank.py](../back/tools/seed_question_bank.py) |
| 客观题界面 | [practice.js](../front/assets/js/practice.js)：`objective()`、`#objective-form`、`#objective-feedback`、`#retry-answer` |
| 回归 | [test_practice_objective.py](../back/tests/test_practice_objective.py)、[test_practice_http.py](../back/tests/test_practice_http.py) |

判分字段只存在于题目快照里（`kind/options/answer_key/why`），不新增表；草稿与提交沿用原有结构，用 `correct` 记对错。开放题一旦带 `options/answer_key` 会被拒绝，避免出现「既能自查又声称判分」的题。
