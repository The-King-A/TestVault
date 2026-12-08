# 本地资产验证记录

日期：2026-12-02。环境：Windows、Python 3.13.7、已安装的 Google Chrome。本文根据 lead 已完成的测试和演练结果整理；文档更新过程未访问正式数据库或调用网络。

## 目录整理最终验证（2026-12-02 15:17）

- 已按 [源码导览](<code-map.md>) 整理前后端及测试，未迁移 MySQL 或 FastAPI。
- author 最终全量测试：183 passed in 23.32s；lead 独立命令 `.venv/Scripts/python.exe -m pytest back/tests -q`：**183 passed in 25.07s**。
- 两个隔离浏览器脚本通过；lead 另行运行 `node tests/e2e/assets-browser.cjs`，覆盖原流程及资产编辑、关联、冲突草稿、快照收录等，页面异常为空、桌面/390px无横向溢出，临时服务退出0、临时库已清理。
- 拆分前后模型配置、调用与提示词 AST 一致；schema 与 seed 字节一致。新布局13项测试覆盖导入、默认数据路径、非根目录静态资源与白名单、启动/CLI及提示词。
- 独立审查 [报告](<../.superpowers/layout/final-review.md>)：Spec PASS / Quality PASS，无 Critical/Important。Minor：浏览器辅助服务若初始化即退出，清理逻辑可能等待已发生的exit事件；不影响应用运行，尚未修复。
- 原受管服务已停止并收集有意终止结果；新服务以 `python -m back.app.api.server` 在原8765端口启动，任务 `bash-9be4a4c47fa24c69`。
- 首页、资产页、4项JS/CSS资源、bootstrap及export共8项GET均HTTP200。
- 正式数据库25表的完整schema、逐表全行hash和数量与整理前一致；完整性 `ok`，外键检查为空。知识12、场景12、用例4、笔记3、运行6、人工复核3。仅执行只读验证，没有写入测试记录。
- 比对证据：[before](<../.superpowers/layout/runtime-before.json>)、[after](<../.superpowers/layout/runtime-after.json>)；实现报告：[Task1](<../.superpowers/layout/task-1-report.md>)。当前文档链接检查通过。

## 目录整理前的状态（历史）

- 稳定全量测试及隔离浏览器验证已通过。
- 正式数据库只读副本上的迁移、备份、恢复演练已通过。
- 正式数据库迁移已完成：schema v1，25 张表（包括只读历史 `records`），旧数据及运行取证信息核对通过。
- 最终独立审查 **PASS**，无 Critical 或 Important 问题，见 [最终审查报告](../.superpowers/sdd/final-review.md)。

## 目录整理前的历史验证

以下测试时间、端口和迁移任务 ID 属于目录整理前的历史记录。当前运行命令改为 `python -m back.app.api.server`、`python -m pytest back/tests -q`、`node tests/e2e/assets-browser.cjs`；当前离线工具入口为 `python -m back.tools.backup`。历史辅助脚本及旧命令只用于追溯，不应直接当作当前操作入口。

## 自动化测试（历史）

在项目目录运行：

```powershell
.\.venv\Scripts\python.exe -m pytest tests -q
```

lead 报告的稳定全量结果：**170 passed in 22.13s**。测试使用临时数据库，覆盖迁移、实体存储、资产与修订、版本冲突、不可变运行证据、人工复核、备份恢复、核心流程及 HTTP 接口。

此外，迁移演练辅助工具测试 **2 项通过**，正式迁移辅助工具测试 **3 项通过**。这些是工具行为的测试结果，不能替代实际正式迁移的执行记录。

运行证据包括：`captured` 快照不随资产后续修改而改变；`legacy_partial` 不补造缺失历史上下文；人工复核追加留存；未配置 Live 不回退 Demo；异常请求或解析失败保存脱敏 error 运行。分项 TDD、异常覆盖和修复证据见 [Task 2 报告](../.superpowers/sdd/task-2-report.md)、[Task 3 报告](../.superpowers/sdd/task-3-report.md)、[Task 4 报告](../.superpowers/sdd/task-4-report.md)。

## 隔离浏览器验证

入口为 [assets-browser.cjs](../tests/e2e/assets-browser.cjs)，辅助服务为 [asset_browser_server.py](../tests/e2e/asset_browser_server.py)。脚本自行启动临时数据库与独立回环服务，不需要启动个人工作台服务。本次隔离端口为 3680；辅助进程退出码为 0，临时目录已删除。

lead 已确认以下检查通过：

- 知识、文档、条款、场景与用例创建；知识和用例编辑；刷新后数据保留；知识、条款、场景与风险关联。
- 归档隐藏、显示归档、恢复；用例修订历史共 5 条。
- HTTP 409 冲突、网络失败与 HTTP 500 时显示错误并保留表单草稿。
- 原工作台手工用例、笔记、Demo 生成、选择生成结果进行审查和人工复核。
- 候选收录为独立用例，保留 Demo 来源；收录前后原运行快照一致。
- 390px 移动视口横向溢出为 0；未处理页面脚本异常为 `[]`。

页面截图输出目录为 `artifacts/`。旧验证记录中“当前助手模型不支持读取图片”的笼统能力说法已移除；本次记录没有据截图作出视觉审美或像素级判断，布局结论来自浏览器测量与交互断言。

旧浏览器脚本曾向既有服务写入带“浏览器验证”标记的记录；今后使用上述隔离脚本，不将旧脚本指向正式个人数据库。

## 正式库只读副本演练

结果文件：[result.json](../data/rehearsal-20261202-1426/result.json)。本次演练读取正式库并在副本上完成迁移、备份、恢复；未在此步骤迁移正式库。

lead 已确认：

- 保留旧数据：手工用例 4 条、笔记 3 条、运行 6 条、人工复核 3 条。
- 迁移副本与恢复结果的 25 张表逐表全行内容一致，schema 一致。
- 恢复结果完整性检查为 `ok`，外键检查无违规。
- 正式源数据库内容未变。

## 正式迁移与最终审查

lead 已完成正式迁移，结果见 [正式迁移 result.json](../data/formal-migration-20261202-1434/result.json)。旧服务已停止并收集退出结果，退出码 1 来自有意终止；停止后已确认 8765 端口关闭，再执行离线迁移。

- 迁移到 schema v1，共 25 张表，包括只读留存的 `records`。
- 旧手工用例 4 条、笔记 3 条、运行 6 条、人工复核 3 条均保留；原始记录、字段和取证信息核对一致。
- 数据库完整性检查为 `ok`，外键检查结果为 `[]`。
- 迁移后备份与恢复校验的所有表全行内容及 schema 一致。

迁移前保全副本为 [pre-migration.db](../data/formal-migration-20261202-1434/pre-migration.db)，它仍是旧 schema，**不是当前 CLI restore 可直接接受的备份**。可用于当前 CLI 恢复的是 [post-migration.db](../data/formal-migration-20261202-1434/post-migration.db) 及其配套 [manifest](../data/formal-migration-20261202-1434/post-migration.db.manifest.json)，须成对保管。

若需恢复，先停止应用及所有写入程序，再使用不存在的新目标路径。以下仅为操作示例，本文档更新时未执行：

```powershell
python backup.py restore --source D:/ai_test/data/formal-migration-20261202-1434/post-migration.db --destination D:/ai_test/data/restored-verified.db
```

恢复到新文件不会自动切换工作台主库；不能直接覆盖运行中的数据库。

迁移后新服务以受管任务 `bash-e0d6ee50dd694951` 启动，lead 已确认 http://127.0.0.1:8765 、`/assets.html`、bootstrap、5 类资产 API 与导出接口的 GET 请求均返回 HTTP 200。只读检查得到知识 12 条、场景 12 条、用例 4 条、笔记 3 条、运行 6 条、人工复核 3 条；6 条历史运行全部标记为 `legacy_partial`，导出包含 25 张表。本轮正式服务检查只读，未写入测试记录。受管任务 ID 是本次启动的操作记录，不保证未来会话仍处于运行状态。

最终独立审查结论为 **PASS**，无 Critical 或 Important 问题，见 [最终审查报告](../.superpowers/sdd/final-review.md)。

## 适用边界

没有真实模型凭据，在线供应商连通、输出质量和准确率均未验收；有效模型输出测试使用 mock。Demo 只验证交互流程，不是标准答案或模型准确率证据。

Live 会向配置的供应商发送所选场景、关联知识与条款正文及任务所需用例，使用前应确认资料可外发。尚未进行压力测试、公网安全评估或真实业务用例执行。更多使用与备份说明见 [README](../README.md)。
