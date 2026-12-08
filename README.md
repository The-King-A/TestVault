# TestVault

一个面向测试工程师的**本地个人练习台**：学测试知识 → 针对知识点/场景/项目设计用例 → 把**自己手动执行的用例**和**AI 生成的用例**放在一起对照 → 看清自己漏了什么。

不联网也能用（除了调用大模型评测），数据全部在你自己的 MySQL 里，没有账号系统、没有云端。

![学习首页](docs/screenshots/home.png)

## 为什么做这个

大多数「AI 测试工具」在替你写用例。但对个人成长来说，真正有用的是反过来：**你先写，再让 AI 写，然后逐条比对差距**。

所以这个项目的核心是一条闭环：

1. **学** —— 知识学习页维护知识正文、教学补充、易错点；答题练习用 62 道客观题（判断/单选/多选）即时判分，错了直接告诉你为什么。
2. **设计** —— 资产管理里写用例，写的时候场景需求原文就在旁边，不用猜「这条用例针对什么」。
3. **执行** —— 每条用例可以记录**手动执行**的结果：通过/失败/阻塞、执行日期、环境、实际结果、证据。这些记录只归你自己，不参与 AI 评分。
4. **对照** —— 「对照练习」页把你的用例和 AI 生成的用例按同一套检查表逐维对比：可执行、可验证、覆盖、独立、清晰、可追溯，并列出「只有你想到的」「只有 AI 想到的」「双方都漏的」。

## 功能

| 模块 | 做什么 |
| --- | --- |
| 学习首页 | 聚合入口：今天做什么、项目路线、最近活动 |
| 知识学习 | 16 个知识节点，正文/示例/易错点只读展示，编辑收敛到资产页 |
| 答题练习 | 客观题自动判分 + 讲解；题目挂到知识点/场景/项目；今日清单可手动调整并自动补位 |
| 项目教学 | 六个递进任务（同一家教学小店的规则 R1–R6），完成后转只读，可「练习回顾」或确认后「重新练习」 |
| 资产管理 | 知识、规范文档、条款、场景、用例五类资产，带修订历史与乐观并发；用例下方记录手动执行 |
| 对照练习 | 你写 vs AI 写，六维检查表 + 三栏缺口 |
| AI 评测 | 两个模型互相生成与评审，分数由检查项权重算出，模型只负责列缺口 |
| 学习记录 | 知识/练习/项目三类事件的时间线与统计，可导出 JSON |

![答题练习：客观题判分](docs/screenshots/practice.png)

![对照练习：六维对照](docs/screenshots/compare.png)

## 快速开始

需要 Windows 10/11、Python 3.11+、MySQL 8（或临时用 SQLite）。

```powershell
py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install pymysql

# 建库（字符集必须是 utf8mb4 / utf8mb4_0900_bin）
# CREATE DATABASE ai_test_revelution CHARACTER SET utf8mb4 COLLATE utf8mb4_0900_bin;

$env:MYSQL_HOST='127.0.0.1'; $env:MYSQL_PORT='3306'
$env:MYSQL_USER='root'; $env:MYSQL_PASSWORD='你的密码'
$env:MYSQL_DATABASE='ai_test_revelution'

.\.venv\Scripts\python.exe -m back.tools.init_mysql --seed
.\.venv\Scripts\python.exe -m back.tools.upgrade_study
.\.venv\Scripts\python.exe -m back.tools.upgrade_learning
.\.venv\Scripts\python.exe -m back.tools.upgrade_eval
.\.venv\Scripts\python.exe -m back.tools.seed_question_bank --update

.\.venv\Scripts\python.exe -m back.app.api.server
```

打开 http://127.0.0.1:8765 。完整步骤（含 AI 配置、备份、排错）见 **[DEPLOY.md](DEPLOY.md)**。

AI 评测需要 `data/models.json`（不在仓库里，示例见 DEPLOY.md）。两个模型槽位必须不同，`thinking` 建议设 `disabled`——开着推理模式会把 `max_tokens` 吃光，正文为空。

## 技术选择

- **后端**：Python 标准库 `http.server`，没有 Web 框架。路由是显式分发的，静态文件走白名单，未登记的文件不会外泄。
- **数据库**：MySQL 8（默认）或 SQLite，同一套仓储代码，靠 `back/app/db/dialects.py` 处理方言差异（锁、排序、JSON 校验）。
- **前端**：原生 HTML/CSS/JS，没有构建步骤，改完刷新即可。
- **并发**：所有编辑走 `expected_version` 乐观并发，冲突返回 409 并保留草稿，不静默覆盖。
- **AI 评分**：模型不直接给分。它只列出「这条用例缺什么」，分数由 17 个检查项的权重算出来，另有代码侧核对兜底（例如预期只有「成功」两个字就直接扣分）。这样宽容的评审也没法把缺数据的用例给满分。

## 目录

```
back/app/api/        HTTP 服务、路由、静态白名单
back/app/services/   业务逻辑（学习、练习、对照、评测）
back/app/db/         建表、迁移、方言
back/app/learning/   知识正文、题库、项目教学素材
back/tools/          建库、升级、导题库、备份
front/pages/         页面
front/assets/        JS / CSS
back/tests/          后端测试
tests/e2e/           浏览器端到端脚本（可选）
```

## 测试

```powershell
.\.venv\Scripts\python.exe -m pytest back/tests -q
```

当前 **855 passed, 9 skipped**。浏览器脚本需要 Node.js + Playwright + 本机 Chrome（Chrome 装在别处时设 `CHROME_PATH`）：

```powershell
node tests/e2e/study-browser.cjs
```

脚本自己复制临时数据库、随机端口起服务、跑完清理，不会碰你的正式库。

## 文档

- [本地部署](DEPLOY.md)
- [使用教程](docs/unified-study-tutorial.md)
- [代码地图](docs/code-map.md)
- [AI 用例评测设计](docs/ai-case-eval.md)
- [验证记录](docs/unified-study-verification.md)
- [开发日志](docs/development-log.md)（按时间倒序的迭代记录）

## 关于隐私

仓库里没有密钥。`data/`（含 `models.json`、数据库、备份）与 `.superpowers/`（本地脚本与笔记）都在 `.gitignore` 里。接口从不回显密钥，导出与备份也不含密钥。

## 已知边界

- 只在 Windows 上验证过；启动脚本是 PowerShell。
- 浏览器端到端脚本硬编码了 Chrome 路径，换机器需要改。
- 单用户、本地使用，没有账号与权限系统，不要直接暴露到公网。
- 「均分」只代表所用评审模型的判断，不是准确率；两个模型同族时独立性有限。
