# 项目驱动教学工作台设计（已获用户批准）

## 目标与范围
以一个电商订单测试教学项目串起基础知识、需求分析和测试设计。每日任务由项目进度建议，可手动增减、延期；不是定时推送，也不创建系统定时任务。内容必须详细，包括方法推导、示范、可接受的多种答案、易错点与复盘。先不开放真实执行、缺陷管理或能力诊断/错题推荐。保留原有用例、资产与AI实验。

## 用户流程
首页显示继续任务、今日清单、项目阶段、知识入口。项目六个任务：需求阅读与澄清、等价类与边界、订单状态迁移、条件组合与测试点、用例设计与评审、测试设计总结。每任务含目标、前置、需求、知识讲解、步骤清单、结构化文本练习、三层提示、参考分析、易错点、自查标准与下一步。参考内容默认折叠，用户先写再按需展开；提交不被称为答案正确。完成依据为已提交必要练习并自查确认，标记为“已完成自查”，不声称掌握或执行通过。

## 内容与持久化
课程作为版本化原创JSON内容随源码发布；学习草稿、提交历史、自查状态、延期和每日选择持久化到实际MySQL，不只存浏览器。单人本地应用，无用户/登录扩展。学习数据与已有业务资产不混用，不篡改旧AI证据。客户端冲突409保留草稿，失败不伪装保存；后端严格校验、乐观版本。每日日期Asia/Shanghai，截止按当天日历；延期仅影响推荐不跳过项目先修；每日最多推荐3个未完成且满足前置任务，手动加入/移除只影响当天，不每天重复积压。清单步骤完成与练习自查状态分开。

## 接口约定
GET /api/learning 返回 {catalog,progress,plan,today}，catalog来自 back/app/learning/catalog.json。progress按task_id映射，值含task_id,version,draft(练习id到文本),checked_steps(步骤id数组),status:not_started|in_progress|completed,deferred_until:null|YYYY-MM-DD,history(提交快照数组)。plan含date,task_ids,version。今日清单有显式存储则尊重人工选择；否则按依赖和延期推荐。
POST /api/learning/tasks/{id} {expected_version,draft,checked_steps,status,deferred_until,submit}：expected_version从0开始，submit为true追加历史；完成必须有当前全部必填练习非空、全部自查步骤确认和提交，依赖任务已完成。保存草稿不要求全部答完。推荐不会自动完成任何步骤。
POST /api/learning/plan {expected_version,task_ids}：任务唯一且来自catalog，允许空数组；version从0开始，按当天存储，过期不积压。
GET /learning.html 与静态learning.js/css；GET /tutorial.html 提供对应的使用教程。现有 / 首页改为教学首页，旧工作台通过 /workbench.html 访问（仍允许 /index.html 兼容）；旧HTTP/API合同不变。启动器现有识别必须适配新首页与旧工作台，不能破坏已有服务识别。

## 数据库与升级
MySQL生产库固定ai_test_revelution，旧表名不改、旧数据不迁移不删除。新增learning_progress、learning_plans独立扩展表，有显式升级命令、扩展版本/校验；正常启动不做DDL。基础schema校验不得因新增表而任意放宽，扩展需独立验证。SQLite仅隔离自动化测试兼容，勿把浏览器SQLite测试称MySQL测试。升级前保存生产SQL逻辑备份，显式运行扩展升级再重启；旧服务在验证阶段保留。不能读取.env，不记录MYSQL_PASSWORD，使用已设置Windows User环境桥接。

## 质量门槛
内容结构测试和人工审阅；服务任务状态、日期、依赖、提交历史、CAS冲突、非法输入、草稿失败测试；浏览器隔离验证新手路径、进度恢复、参考折叠、每日调整、移动端无横溢、无pageerrors。全回归与独立代码审查后才上线。真实MySQL完成草稿读写与重启持久化检查，留下明确验证标记数据并披露。无真实AI调用不报准确率。教程区分功能操作说明与课程参考答案。
