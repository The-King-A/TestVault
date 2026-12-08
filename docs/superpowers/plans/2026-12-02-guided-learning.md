# Guided Learning Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use subagent-driven-development. Execute task-by-task with review gates.

**Goal:** 项目驱动的中文测试教学、详细课程与每日可调整任务，真实MySQL持久化。
**Architecture:** 独立版本化课程、学习服务与扩展表，原工作台保留，原生HTML/JS新增教学入口。
**Tech Stack:** Python stdlib HTTP、MySQL8.0.37/PyMySQL、原生前端、pytest、Playwright。

## Global Constraints
- 以 docs/superpowers/specs/2026-12-02-guided-learning.md 的用户流程和接口字段为合同。
- 不读.env、不输出密码；生产ai_test_revelution旧表/资产不改名不删除；正常启动不DDL。
- 无Git，source-only baseline+diff替代提交；开发/浏览器测试隔离数据库，正式写入限最后升级验证。
- 不把保存、自查、Demo或结构检查说成正确率/掌握/真实执行。

## Task 1：课程内容与合同
Files: create back/app/learning/__init__.py,catalog.json,catalog.py; back/tests/test_learning_catalog.py。
Interfaces: load_catalog()->dict返回深拷贝；catalog{version,project:{id,title,summary,phases},knowledge:[],tasks:[]}。
knowledge{id,title,summary,sections:[{title,body}],mistakes:[str],checklist:[str]}；task{id,title,phase,summary,objective,prerequisites:[task_id],knowledge_ids:[id],requirement,steps:[{id,title,description}],exercises:[{id,prompt,required:bool,placeholder}],hints:[str],reference:[{title,body}],mistakes:[str],rubric:[str],estimated_minutes:int,next_task_id:null|id}。所有内容纯文本不含HTML，前端用textContent渲染。
- [ ] 先写结构/引用/内容深度测试，运行 `.venv/Scripts/python.exe -m pytest back/tests/test_learning_catalog.py -q` 确认缺模块RED。
- [ ] 编写6个递进任务、至少6详细知识点，采用同一自洽订单教学需求，显式说明尚未指定规则的疑问，不编造外部事实。
- [ ] load_catalog读取JSON/校验引用并深拷贝；测试所有任务/知识非空、先修无环、3层提示和详细参考/易错点。
- [ ] GREEN及独立内容/代码审查，报告 .superpowers/learning/task-1-report.md，无Git不提交。

## Task 2：持久化、升级和HTTP
Files: create back/app/services/learning.py, back/app/db/learning_schema.py, back/tools/upgrade_learning.py, back/tests/test_learning.py,test_learning_http.py；modify back/app/db/mysql.py,back/app/api/server.py,back/app/db/dialects.py if required。
Interfaces: LearningService(store,catalog=None,clock=None).bootstrap()->dict; save_task(task_id,data)->dict; save_plan(data)->dict。HTTP字段精确遵守spec；任务版本从0按CAS递增，提交快照含at/draft/checked_steps/content_version，自查完成不是自动判分。
- [ ] RED覆盖空状态、草稿、提交历史、依赖、自查完成、非法日期/布尔version/未知字段、同version竞争、空计划与跨日推荐。
- [ ] 独立扩展表learning_progress(task_id,version,body_json)、learning_plans(date,version,body_json)。扩展schema版本使用独立元数据方式，不改变原schema_migrations内容；MySQL验证基础表只允许已知且形状通过校验的扩展，基础fingerprint应仅计算基础表防止误报。明确升级命令可重跑且拒绝partial/incompatible，保留用户数据。SQLite仅隔离测试支持。
- [ ] HTTP添加learning API，错误400/404/409/500沿用safe_error；export扩展数据一致事务纳入。
- [ ] 测试API与脱敏；新增MySQL opt-in临时库集成，不能触碰正式库。
- [ ] 报告完整RED/GREEN和升级/回退限制，独立审查后交给Task3。

## Task 3：教学体验与浏览器
Files: create front/pages/learning.html,tutorial.html,front/assets/js/learning.js,front/assets/css/learning.css,tests/e2e/learning-browser.cjs；modify API STATIC_FILES, front/pages/index.html, scripts/start-workbench.ps1及启动器测试（必要时）。
- [ ] 先写隔离临时服务浏览器断言：主页继续入口、项目路线、今日增减/延期、任务提示分层/参考默认折叠、草稿刷新恢复、提交历史、自查依赖、409失败草稿保留、知识共用进度、390px无溢出。
- [ ] 实现首页主清单与阶段导航、任务讲解/练习/参考、知识学习清单和教程；不innerHTML插入用户数据，不依赖外部CDN/框架，错误/loading/空状态/键盘focus齐备。所有信息来自catalog而非重复硬编码。
- [ ] 首页 / 返回learning.html，旧 /workbench.html与/index.html保持功能，入口互通；启动器保留识别当前真实服务与新服务，不误认任意占用。
- [ ] node语法检查、隔离Playwright和启动器回归，独立审查。

## Task 4：集成验证与正式升级
Files: README.md, docs/code-map.md, docs/learning-tutorial.md, docs/learning-verification.md；.superpowers/learning/验证脚本与报告。
- [ ] 全套pytest与新旧浏览器、独立全diff审查；Critical/Important修复复核。
- [ ] 使用已批准User env密码桥接做临时MySQL集成；正式升级前逻辑备份（含旧表全行）、停止旧job、显式upgrade_learning、启动现有8765。
- [ ] HTTP存专用验证草稿、SQL核实、重启再读deep equality，旧资产行hash核对不变；不重复测试写入。
- [ ] 完成教程/操作指南（目标、起点、步骤、常见错误、功能边界），确认服务和所有job状态，记录已知限制。
