# 学习事实统计与个人记录导出 Implementation Plan

> **For agentic workers:** Use subagent-driven-development to implement these tasks in order, with independent review. Steps use checkbox syntax.

**Goal:** 提供同一快照的学习事实统计、最近14天活动和可下载个人记录。

**Architecture:** 一个只读服务在单事务内读固定学习表并生成统计/导出；薄路由接入；独立网页复用已有样式。无DDL，不修改已有写服务。

**Tech Stack:** Python标准库HTTP、现有Store与SQLite/MySQL方言、原生JS、pytest、现有Playwright隔离测试。

## Global Constraints

- 规格：docs/superpowers/specs/2026-12-03-study-statistics-design.md。
- A集成通过后实施B；测试只用显式临时SQLite和随机端口。
- 不读密钥、不启动默认Store、不访问正式8765、不更新DDL/账本。
- 上海日期，aware clock，行为统计不能叫正确率/掌握度。
- 无Git仓库，用文件报告+独立审查；不能伪造commit。

### Task 1: 只读统计与导出服务

**Files:** 新建 back/app/services/study_progress.py 与 back/tests/test_study_progress.py。

**Interfaces:** `StudyProgressService(store, clock=None).stats() -> dict` 与 `.export() -> dict`。内部 `_read(db)` 返回固定表行；`_stats(data,today)` 统一派生，export复用同次读取。不要调用其他service.bootstrap产生第二事务。

- [ ] 写空状态、14天零填充和注入UTC时间跨上海午夜测试。用现有study fixture显式升级临时Store，断言summary各计数为0（active_knowledge_count按fixture已有数量），days14项且最后日期等于today。
- [ ] 运行 `./.venv/Scripts/python.exe -m pytest back/tests/test_study_progress.py -q` 验证新服务不存在而失败。
- [ ] 实现服务；按规格精确字段输出，timezone使用现有SHANGHAI。导出外层id/version和解析body，保留submission历史question/knowledge快照。
- [ ] 增加同题多次提交、归档历史、学习状态与打卡分离、窗口外总量、跨时区at及损坏日期拒绝的测试；使用existing PracticeService/StudyService在临时库造有效记录。
- [ ] 测试export前后固定表完整行相等；摘要与导出stats等值；历史submission快照原样，模型密钥不在输出。
- [ ] 运行针对测试至全绿，记录真实RED/GREEN。

### Task 2: HTTP与页面

**Files:** 修改 back/app/api/study_routes.py、back/app/api/server.py静态映射、front/pages/study.html与practice.html导航；新建front/pages/progress.html、front/assets/js/progress.js、back/tests/test_study_progress_http.py、tests/e2e/progress-browser.cjs。不得改study.js/practice.js。

**Consumes:** Task1两个方法。**Produces:** GET /api/study/stats、GET /api/study/export；/progress.html、/progress.js。

- [ ] 先写HTTP契约测试：stats/export200、任意query400、POST404、缺学习扩展500，与已有统一错误一致。
- [ ] 运行 `./.venv/Scripts/python.exe -m pytest back/tests/test_study_progress_http.py -q` 确认新增路由失败。
- [ ] dispatch增加两个GET，注册独立静态页。静态页有状态说明、总量和14天表格、重试/下载按钮；DOM文字用textContent，不拼接不可信HTML。
- [ ] 下载请求成功后创建application/json Blob；解析失败或HTTP失败显示错误，不创建伪记录；URL对象及时revoke。
- [ ] 隔离浏览器测试：从显式临时server造学习/提交记录，显示数字、下载JSON与服务一致、500后重试恢复、导航链接可用。测试关闭临时server/浏览器并清理。
- [ ] 针对HTTP和浏览器全绿；记录实际命令结果。

### Task 3: 集成、审查与说明

**Files:** 更新 docs/unified-study-tutorial.md、docs/unified-study-verification.md、docs/code-map.md 与 README.md相关入口，添加.superpowers/b/报告。

- [ ] 运行 `./.venv/Scripts/python.exe -m pytest back/tests -q`；运行已有study-browser、a-browser与新增progress-browser，不重复无理由全量。
- [ ] 独立审查只读事务、时区、历史归档口径、下载与空/错态；修复Important后重跑相关覆盖。
- [ ] 在文档写清已有全量原始导出与新摘要区别，统计不推断答题正确；区分临时验证与正式部署。
- [ ] A/B证据齐全才推进C，不以离线模拟冒充真实模型调用。
