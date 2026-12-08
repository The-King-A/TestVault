# 本地部署说明

这份文档说明怎样把 TestVault 装在一台自己的电脑上跑起来。全部依赖都在本机，不需要云服务；除 AI 评测功能外，不联网也能用。

- 运行环境：Windows 10/11（启动脚本是 PowerShell），Python 3.11 及以上
- 数据库：MySQL 8（默认），或显式传入路径使用 SQLite
- 端口：默认 `8765`，只监听 `127.0.0.1`

---

## 1. 准备 Python 环境

在项目根目录执行：

```powershell
py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install pymysql
```

只有 MySQL 驱动是必需的第三方包，其余全部是 Python 标准库。想跑浏览器端到端脚本，再额外准备 Node.js 与 Playwright（见第 7 节）。

## 2. 准备 MySQL

1. 安装 MySQL 8，记住 root 密码。
2. 建库（字符集必须是 `utf8mb4`，排序规则 `utf8mb4_0900_bin`）：

   ```sql
   CREATE DATABASE ai_test_revelution
     CHARACTER SET utf8mb4 COLLATE utf8mb4_0900_bin;
   ```

   库名固定为 `ai_test_revelution`：程序会校验它，避免误连到别的库。想换名字需要改代码，不建议。

3. 把连接信息放进当前终端的环境变量（**不要写进任何文件**）：

   ```powershell
   $env:MYSQL_HOST = '127.0.0.1'
   $env:MYSQL_PORT = '3306'
   $env:MYSQL_USER = 'root'
   $env:MYSQL_PASSWORD = '你的密码'
   $env:MYSQL_DATABASE = 'ai_test_revelution'
   ```

   想以后每次启动都自动带上密码，可以只把密码写进 Windows 用户环境变量（启动脚本会读它）：

   ```powershell
   [Environment]::SetEnvironmentVariable('MYSQL_PASSWORD', '你的密码', 'User')
   ```

4. 建表并导入内置知识、场景：

   ```powershell
   .\.venv\Scripts\python.exe -m back.tools.init_mysql --seed
   ```

   重复执行是安全的：已存在的表只做校验，不会覆盖你的数据。

5. 升级学习扩展（知识学习、练习、执行记录用到的附加表）：

   ```powershell
   .\.venv\Scripts\python.exe -m back.tools.upgrade_study
   .\.venv\Scripts\python.exe -m back.tools.upgrade_learning
   .\.venv\Scripts\python.exe -m back.tools.upgrade_eval
   ```

6. 导入题库（62 道知识点/场景/项目题）：

   ```powershell
   .\.venv\Scripts\python.exe -m back.tools.seed_question_bank --update
   ```

   `--update` 会按题目 ID 更新内容有变化的题；不带它则只补新题、已存在的跳过。

## 3. 启动

```powershell
.\.venv\Scripts\python.exe -m back.app.api.server
```

看到 `工作台已启动：http://127.0.0.1:8765` 后用浏览器打开该地址。前端由同一个进程提供，不需要另起前端服务。

也可以用根目录的 `start.bat` 双击启动：它会检查虚拟环境、读用户环境变量里的密码、确认后端就绪后再打开浏览器；端口被别的程序占用时会提示，不会去结束别人的进程。

## 4. 不用 MySQL 的临时试用

只想看看界面，可以传一个 SQLite 路径：

```powershell
.\.venv\Scripts\python.exe -c "from back.app.api.server import create_server; s=create_server(8765, 'data/local.db'); print('http://127.0.0.1:%d' % s.server_port, flush=True); s.serve_forever()"
```

`data/` 已在 `.gitignore` 里，本地数据不会被提交。

## 5. 配置 AI 评测（可选）

「对照练习」「AI 评测」需要调用大模型。把配置写到 `data/models.json`（**这个文件不会进仓库**）：

```json
{
  "slots": [
    {
      "id": "flash",
      "label": "生成模型",
      "base_url": "https://api.deepseek.com/v1",
      "model": "deepseek-flash",
      "api_key": "你的密钥",
      "temperature": 0.2,
      "max_tokens": 8000,
      "timeout": 120,
      "thinking": "disabled"
    },
    {
      "id": "pro",
      "label": "评审模型",
      "base_url": "https://api.deepseek.com/v1",
      "model": "deepseek-v4-pro",
      "api_key": "你的密钥",
      "temperature": 0.1,
      "max_tokens": 16000,
      "timeout": 240,
      "thinking": "disabled"
    }
  ]
}
```

要点：

- 至少两个槽位，生成与评审不能是同一个槽位，否则交叉审查没有意义。
- `thinking` 建议 `disabled`：开着时推理过程会吃光 `max_tokens`，正文为空，页面只会报「模型只返回了推理过程」。
- 接口要兼容 OpenAI 的 `/chat/completions`；`base_url` 换成别家也行。
- 密钥只保存在本机、只存在内存与这个文件里，不会被接口返回，也不进导出与备份。

配置好以后可以在「AI 评测」页点「测试连通性」，两个槽位都通过再开始跑，避免白花调用费。

## 6. 目录说明

| 路径 | 作用 |
| --- | --- |
| `back/app/api/` | HTTP 服务、路由、静态文件白名单 |
| `back/app/services/` | 业务逻辑（学习、练习、用例对照、评测） |
| `back/app/db/` | 建表、迁移、两种数据库方言 |
| `back/app/learning/` | 知识正文、题库、项目教学素材 |
| `back/tools/` | 建库、升级、导入题库、备份等命令行工具 |
| `front/pages/` `front/assets/` | 页面与原生 JS/CSS，无构建步骤 |
| `back/tests/` | 后端测试（`pytest back/tests`） |
| `tests/e2e/` | 浏览器端到端脚本（可选） |

## 7. 跑测试（可选）

后端：

```powershell
.\.venv\Scripts\python.exe -m pytest back/tests -q
```

浏览器脚本需要 Node.js 与 Playwright，并且本机装有 Chrome：

```powershell
npm install playwright
node tests/e2e/study-browser.cjs
```

脚本默认用 `C:/Program Files/Google/Chrome/Application/chrome.exe`；Chrome 装在别处时先设置 `CHROME_PATH`：

```powershell
$env:CHROME_PATH = 'D:\Chrome\Application\chrome.exe'
```

脚本自己会复制临时数据库、用随机端口起服务、跑完清理，不会动你的正式库。

## 8. 备份与恢复

```powershell
.\.venv\Scripts\python.exe -m back.tools.backup --help
```

或者直接用 mysqldump：

```powershell
& "C:\Program Files\MySQL\MySQL Server 8.0\bin\mysqldump.exe" `
  --single-transaction --routines --events `
  -h 127.0.0.1 -u root -p ai_test_revelution > backup.sql
```

恢复前先停服务，避免写入竞争。

## 9. 常见问题

**启动报 `Missing MySQL configuration`**：环境变量没设全，四个都必须有（`MYSQL_HOST`、`MYSQL_USER`、`MYSQL_PASSWORD`、`MYSQL_DATABASE`）。

**启动报 `MYSQL_DATABASE must be ai_test_revelution`**：连到别的库了，改回来。

**页面能开但提示「学习数据扩展不存在」**：没跑第 2 节的 `upgrade_study`。

**AI 评测一直失败、说「只返回了推理过程」**：把该槽位的 `thinking` 改成 `disabled`，或调大 `max_tokens`。

**端口 8765 被占用**：换端口 `--port 8770`，或先关掉占用的程序；启动脚本不会替你结束别的进程。

---

更细的设计说明见 [README](README.md)、[代码地图](docs/code-map.md)、[AI 用例评测](docs/ai-case-eval.md)。
