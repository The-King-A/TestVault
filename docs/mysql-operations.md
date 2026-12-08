# MySQL 切换操作与验收

## 当前状态

已通过真实SQL确认 MySQL 8.0.37 / root@localhost，初始化 `ai_test_revelution` 并实际切换工作台；HTTP写入与直接SQL核对一致，停止并重新启动后同一ID可读取，原SQLite全部表结构/数据哈希不变。真实隔离MySQL测试11项通过。Windows超大HTTP请求响应竞态已修复，启用真实MySQL的完整回归197项全部通过、零跳过，最终服务已加载修复并再次核对持久化。详情见 [验证记录](<mysql-verification.md>)。

数据库固定 ai_test_revelution，使用用户指定的本地 root 账户，不迁移已有 SQLite 历史数据。原 data/workbench.db 保留。内置学习种子与历史个人数据分开：初始化可导入内置知识和场景，但不复制旧用例、笔记和运行。

## 密码配置

不把密码写进源码、SQL、命令参数或验证报告。工具安全策略拒绝读取 .env，不能换工具绕过。可由用户在启动服务的 PowerShell 会话输入密码：

```powershell
$secret = Read-Host "MySQL root password" -AsSecureString
$credential = [System.Net.NetworkCredential]::new("", $secret)
$env:MYSQL_PASSWORD = $credential.Password
$env:MYSQL_HOST = "127.0.0.1"
$env:MYSQL_PORT = "3306"
$env:MYSQL_USER = "root"
$env:MYSQL_DATABASE = "ai_test_revelution"
Remove-Variable secret, credential
```

仅当前进程环境不会自动传给已经启动的其他进程。若希望本机代理重新启动服务时取得密码，可以由用户设置 Windows 用户环境变量；这是本机持久明文配置，不是加密保险库：

```powershell
$secret = Read-Host "MySQL root password" -AsSecureString
$credential = [System.Net.NetworkCredential]::new("", $secret)
[Environment]::SetEnvironmentVariable("MYSQL_PASSWORD", $credential.Password, "User")
Remove-Variable secret, credential
```

代理检查时只报告变量是否存在，不输出值。不要把带有真实密码的环境变量列表复制到聊天或日志。个人使用 root 是本次明确要求，不代表适合生产部署。

## 初始化与启动命令

在配置好 MYSQL_* 的同一个终端执行：

```powershell
.\.venv\Scripts\python.exe -m back.tools.init_mysql --create-database --seed
.\.venv\Scripts\python.exe -m back.app.api.server
```

初始化命令只创建缺失的授权库并初始化空表，不删除旧库，不导入历史SQLite数据。`--seed` 只导入内置学习知识/场景一次；未知已有表或不兼容版本将被拒绝。已有8765服务运行时应先停止旧进程，再启动新服务，不能把端口占用当作切换成功。

Navicat 可执行脚本位于 `back/tools/mysql_navicat.sql`。脚本与后端校验记录配套，禁止自行只复制部分CREATE语句后省略校验记录。导入仅为初始化步骤，不代表工作台已经接入；尚须实际登录、读写、重启验证。

## 完成门槛

- 通过真实认证查询 VERSION()、DATABASE()、CURRENT_USER()。
- 只创建/初始化 ai_test_revelution，不覆盖未知已有表；Navicat SQL 与后端版本校验匹配。
- 在隔离的 MySQL 测试库完成事务回滚、CRUD、关联、并发版本冲突、复核序列、快照、Demo 与收录、导出测试。
- 重启工作台后，页面写入的新记录能通过直接 SQL 查到；再次重启后同一记录仍可读取。
- 核查原 SQLite 保持不变，独立代码审查的重要问题全部修复。

## 备份边界

旧 back.tools.backup 工具仅备份/恢复 SQLite，不能备份 MySQL。MySQL 请使用 Navicat 导出或匹配版本 mysqldump 工具并另行进行恢复演练；JSON 证据导出不等于 MySQL 可恢复备份。建表 SQL 不包含个人业务数据，也不替代数据备份。
