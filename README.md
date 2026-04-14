# 🛡️ Silent Guard - 文件完整性监测系统

生产级文件完整性监测系统，基于 Python + MariaDB + BLAKE3，专为 HDD 环境下的大规模媒体文件监控设计。

**🆕 v1.1.0 新功能**: 支持多电脑数据隔离！多台电脑共享同一数据库，但每台电脑只能看到和管理自己的监控目录。详见 [多电脑部署](#多电脑部署指南) 章节。

## 📋 目录

- [功能特性](#功能特性)
- [系统架构](#系统架构)
- [快速开始](#快速开始)
- [数据库初始化](#数据库初始化)
- [CLI 引擎使用](#cli-引擎使用)
- [Streamlit 面板](#streamlit-面板)
- [故障排查](#故障排查)
- [相关文档](#相关文档)

---

## 功能特性

### 核心能力

- ✅ **文件系统同步**: 流式扫描目录，分批 UPSERT 至数据库
- ✅ **增量校验**: 检测静默损坏、正常修改、元数据变更
- ✅ **判定矩阵**: 严格区分「静默损坏」与「正常修改」，避免误报
- ✅ **Windows 错误码**: 捕获系统级错误码 (OSError.winerror)，映射为可读名称
- ✅ **人工干预**: 支持确认/忽略异常文件，避免重复告警
- ✅ **审计日志**: 所有状态变更写入流水表，支持追溯分析
- ✅ **多电脑隔离**: 集中式数据库 + 按主机名逻辑隔离，支持多电脑共享数据库但各自管理自己的目录

### 技术亮点

- 🚀 **HDD 优化**: ThreadPoolExecutor 限制并发 (4-6 线程)，减少磁盘寻道开销
- 🔒 **分块哈希**: BLAKE3 算法分块读取 (4MB)，严禁全量加载大文件
- 🔄 **断点续传**: 捕获 SIGINT/SIGTERM，保障事务安全与进度持久化
- 📊 **实时看板**: Streamlit 面板支持目录管理、进度监控、异常过滤、CSV 导出
- 🖥️ **多电脑架构**: 自动识别本机主机名，所有查询自动按电脑过滤，数据完全隔离

---

## 系统架构

### 单电脑架构

```
┌─────────────────────────────────────────────────────────────┐
│                     Streamlit UI (app.py)                    │
│  ┌──────────────┐  ┌──────────────┐  ┌──────────────────┐   │
│  │  目录管理页  │  │  扫描控制台  │  │   异常看板页     │   │
│  └──────────────┘  └──────────────┘  └──────────────────┘   │
└────────────────────────┬────────────────────────────────────┘
                         │ subprocess.Popen (异步调用)
                         ▼
┌─────────────────────────────────────────────────────────────┐
│                  CLI 引擎 (db_silent_guard.py)               │
│  ┌──────────────┐  ┌──────────────┐  ┌──────────────────┐   │
│  │   Syncer     │  │   Verifier   │  │  ReportGenerator │   │
│  │ (文件同步器) │  │ (增量校验器) │  │  (报告生成器)    │   │
│  └──────────────┘  └──────────────┘  └──────────────────┘   │
└────────────────────────┬────────────────────────────────────┘
                         │ SQLAlchemy 2.0 + QueuePool
                         ▼
┌─────────────────────────────────────────────────────────────┐
│                    MariaDB 数据库                             │
│  ┌──────────────────┐  ┌──────────────────┐                 │
│  │  file_integrity  │  │ integrity_audit  │                 │
│  │  (文件状态表)    │  │   (审计日志表)   │                 │
│  └──────────────────┘  └──────────────────┘                 │
└─────────────────────────────────────────────────────────────┘
```

### 多电脑架构 (v1.1.0+)

```
┌─────────────┐    ┌─────────────┐    ┌─────────────┐
│  电脑 A     │    │  电脑 B     │    │  电脑 C     │
│ DESIGN-PC   │    │ OFFICE-PC   │    │ HOME-PC     │
└──────┬──────┘    └──────┬──────┘    └──────┬──────┘
       │                  │                  │
       └──────────────────┼──────────────────┘
                          │
                          ▼
          ┌───────────────────────────────┐
          │   集中式 MariaDB 数据库       │
          │  monitored_dirs 表:           │
          │  - machine_hostname 字段      │
          │  - 按主机名逻辑隔离数据       │
          └───────────────────────────────┘
```

**核心原理:**
- 所有电脑连接同一个数据库
- `monitored_dirs` 表通过 `machine_hostname` 字段区分不同电脑的目录
- CLI 和 UI 自动识别本机主机名，所有查询自动过滤

---

## 快速开始

### 1. 环境要求

- Python 3.10+
- MariaDB 10.5+ 或 MySQL 8.0+
- Windows 10/11 (支持其他平台，但错误码映射针对 Windows 优化)

### 2. 安装依赖

```bash
# 进入项目目录
cd D:\project\PythonProjects\silent-guard

# 创建虚拟环境 (推荐)
python -m venv venv
venv\Scripts\activate

# 安装依赖
pip install -r requirements.txt
```

### 3. 配置数据库

编辑 `config.yaml`，修改数据库连接信息：

```yaml
database:
  uri: "mysql+pymysql://用户名:密码@主机:端口/数据库名"
```

### 4. 启动 Streamlit 面板 (自动初始化)

```bash
streamlit run app.py
```

**🎉 智能初始化**: 
- 页面加载时会自动检测数据库 schema 状态
- 如果数据库未初始化或版本过旧，会自动弹窗提示
- 点击「一键初始化数据库」或「一键更新数据库」按钮即可自动完成
- 也可以手动执行初始化 (见下方「数据库初始化」章节)

---

## 数据库初始化

### 🆕 自动初始化 (推荐)

系统已集成智能版本检测和自动初始化功能：

1. **启动 Streamlit 面板**
   ```bash
   streamlit run app.py
   ```

2. **自动检测**: 页面加载时会自动检测：
   - 核心表是否存在 (`file_integrity`, `integrity_audit_log`, `monitored_dirs`)
   - 当前数据库 schema 版本号
   - 是否需要初始化或更新

3. **一键操作**: 根据检测结果，页面会显示对应按钮：
   - 🔧 **一键初始化数据库** (数据库未初始化时)
   - 🚀 **一键更新数据库** (版本过旧时)
   - ✅ **已是最新版本** (静默通过)

4. **执行迁移**: 点击按钮后自动完成，成功后页面自动刷新

### 手动执行 SQL (可选)

如果自动初始化失败，或您更喜欢手动操作：

```bash
# 使用 MariaDB 客户端
mariadb -u root -p < sql/init.sql

# 或使用 MySQL 客户端
mysql -u root -p < sql/init.sql
```

### 数据库版本管理系统

系统使用 `schema_version` 表管理数据库 schema 版本：

| 字段 | 类型 | 说明 |
|------|------|------|
| version | VARCHAR(20) | 语义化版本号 (如 1.1.0) |
| description | TEXT | 版本变更描述 |
| applied_at | DATETIME | 版本应用时间 |

**版本检测流程:**
```
启动 Streamlit
    ↓
连接数据库
    ↓
查询 schema_version 表
    ↓
对比当前版本与目标版本 (1.1.0)
    ↓
┌──────────────┬──────────────┬─────────────┐
│ 未初始化     │ 版本过旧     │ 已是最新    │
│ 显示初始化按钮│ 显示更新按钮 │ 静默通过    │
└──────────────┴──────────────┴─────────────┘
```

**迁移脚本管理:**
- 完整初始化: `sql/init.sql`
- 增量迁移: `sql/migrations/v{旧版本}_to_v{新版本}.sql`（未来需要时创建）
- 所有 SQL 脚本具备幂等性，可安全重复执行

### 数据表说明

| 表名 | 用途 | 核心字段 |
|------|------|----------|
| `file_integrity` | 记录文件完整性状态 | path_hash, content_hash, status, review_status |
| `integrity_audit_log` | 审计日志流水表 | file_id, event_type, old_hash, new_hash |
| `monitored_dirs` | 监控目录配置 (**支持多电脑隔离**) | **machine_hostname**, dir_path, is_active |
| `v_abnormal_files` | 异常文件视图 | 联合查询，快速定位问题文件 |

**monitored_dirs 表多电脑字段说明:**
- `machine_hostname`: 所属电脑的 Windows 主机名 (例如: `DESKTOP-ABC123`)
- 唯一约束: `(machine_hostname, dir_path)` 确保同一电脑下目录不重复
- 所有查询自动按当前电脑主机名过滤

---

## CLI 引擎使用

### 基本命令

```bash
# 同步文件元数据 (从数据库加载已启用的监控目录，自动识别本机)
python db_silent_guard.py sync

# 增量校验 (仅检查 Pending/Modified 状态的文件)
python db_silent_guard.py verify --limit 500

# 全量检查 (忽略审核状态，检查所有文件)
python db_silent_guard.py full-check --limit 1000

# 生成状态报告 (JSON 格式)
python db_silent_guard.py report

# 初始化数据库架构
python db_silent_guard.py init-db

# 指定额外扫描目录 (可选，会添加到数据库目录列表)
python db_silent_guard.py sync --dir "D:/data/videos" --dir "E:/photos"
```

**说明**: CLI 引擎启动时自动识别当前电脑主机名 (`socket.gethostname()`)，只扫描数据库中属于本电脑且已启用的监控目录。

**底层实现**: `db_silent_guard.py` 是薄封装入口，实际逻辑在 `src/` 包中。您也可以使用 `python -m src.cli.main sync`，效果完全相同。

### 日志输出

CLI 输出带时间戳与级别标签，便于 UI 解析：

```
2024-01-15 10:30:00,123 [INFO] [SYNC] 开始同步文件...
2024-01-15 10:30:01,456 [INFO] [SYNC] 扫描目录: D:/project/PythonProjects/silent-guard/test
2024-01-15 10:30:02,789 [INFO] [SYNC] 扫描完成，发现 1234 个文件
2024-01-15 10:30:05,012 [INFO] [SYNC] 同步完成: 1234 个文件
```

### 优雅退出

CLI 引擎捕获 `SIGINT`/`SIGTERM` 信号，确保：

- 当前数据库事务安全提交或回滚
- 线程池优雅关闭，正在处理的任务完成
- 下次启动时可从断点继续 (通过 status=0 的 Pending 状态)

```bash
# 按 Ctrl+C 触发优雅退出
python db_silent_guard.py sync
^C
[INFO] [EXIT] 接收到中断信号，正在安全退出...
```

---

## Streamlit 面板

### 启动面板

```bash
python -m streamlit run app.py
```

默认访问地址: http://localhost:8501

### 功能模块

#### 1. 📁 目录管理

- **显示当前电脑主机名**: 页面顶部显示 `💻 当前电脑: {hostname}` (自动识别)
- 添加/删除监控目录 (自动关联当前电脑主机名)
- 启用/禁用目录 (不删除记录)
- 显示每个目录的 `所属电脑`、文件总数、异常数量、最后扫描时间
- **数据隔离**: 只能看到和操作当前电脑的监控目录

#### 2. 🎛️ 扫描控制台

- **自动过滤**: 只显示本机已启用的监控目录
- 触发同步/增量校验/全量检查
- 实时显示进度日志 (通过 subprocess 流式读取)
- 运行期间按钮禁用，防止重复触发
- 支持限制处理文件数 (避免长时间阻塞)

#### 3. ⚠️ 异常看板

- 查看所有异常文件 (损坏/丢失/错误)
- 按错误类型、人工状态、时间范围过滤
- 批量操作: 标记已确认 / 标记忽略
- 导出当前视图为 CSV

#### 4. 📊 系统报告

- 总文件数、各状态文件数统计
- 待审核异常数
- 最近 24 小时审计事件数
- 柱状图可视化状态分布

---

## 多电脑部署指南

多电脑部署的完整说明已移至独立文档。

📖 **详见**：[docs/部署指南.md](./docs/部署指南.md#多电脑部署)

---

## 部署与调度

详细的部署和调度说明已移至独立文档。

📖 **详见**：[docs/部署指南.md](./docs/部署指南.md#windows-任务计划调度)

---

## 架构说明

详细的架构设计和技术原理已移至独立文档。

📖 **详见**：[docs/架构设计.md](./docs/架构设计.md)

---

## 故障排查

### 常见问题

#### 1. 数据库连接失败

```
Error: Can't connect to MySQL server
```

**解决方案:**
- 检查 `config.yaml` 中的 `uri` 是否正确
- 确认 MariaDB 服务已启动
- 测试连接: `mariadb -u root -p`

#### 2. BLAKE3 哈希计算慢

**原因:** HDD 读取速度慢或并发线程数过高

**解决方案:**
- 降低 `max_workers` 到 4
- 增加 `chunk_size` 到 8MB (平衡内存与性能)

#### 3. Streamlit 面板无法启动

```
Port 8501 is already in use
```

**解决方案:**
- 更换端口: `streamlit run app.py --server.port 8502`
- 检查是否有其他 Streamlit 进程运行

#### 4. 文件权限错误

```
[ERROR] 文件访问错误: ID=123, 类型=ACCESS_DENIED
```

**解决方案:**
- 以管理员身份运行 CLI
- 检查文件是否被其他程序占用
- 查看 `windows_error_code` 字段确定具体原因

### 日志分析

日志文件位置: `silent_guard.log` (JSON Lines 格式)

```bash
# 查看最近的错误日志
python -c "
import json
with open('silent_guard.log', 'r', encoding='utf-8') as f:
    for line in f:
        entry = json.loads(line)
        if entry['level'] == 'ERROR':
            print(f\"{entry['timestamp']} - {entry['message']}\")
"
```

### 数据库诊断查询

```sql
-- 查看各状态文件数
SELECT 
    CASE status
        WHEN 0 THEN 'Pending'
        WHEN 1 THEN 'Verified'
        WHEN 2 THEN 'Corrupted'
        WHEN 3 THEN 'Missing'
        WHEN 4 THEN 'Error'
        WHEN 5 THEN 'Modified'
    END AS status_name,
    COUNT(*) AS count
FROM file_integrity
GROUP BY status;

-- 查看最近 24 小时的审计事件
SELECT event_type, COUNT(*) AS count
FROM integrity_audit_log
WHERE created_at >= DATE_SUB(NOW(), INTERVAL 24 HOUR)
GROUP BY event_type
ORDER BY count DESC;

-- 查看未审核的异常文件
SELECT original_path, error_type, first_error_at, windows_error_code
FROM file_integrity
WHERE status IN (2, 3, 4) AND review_status = 0
ORDER BY first_error_at DESC;
```

---

## 相关文档

| 文档 | 说明 |
|------|------|
| [docs/架构设计.md](./docs/架构设计.md) | 分层架构、模块职责、技术原理 |
| [docs/部署指南.md](./docs/部署指南.md) | 单机/多机部署、Windows 任务计划、Streamlit 常驻运行 |
| [docs/验证指南.md](./docs/验证指南.md) | 数据库初始化、功能验证步骤 |
| [QWEN.md](./QWEN.md) | 开发需求文档（Role/Context/技术规范） |
| [ARCHITECTURE.md](./ARCHITECTURE.md) | 架构说明（保留根目录，快速访问） |

---

## 许可证

本项目仅供学习与内部使用。

## 联系方式

如有问题，请查阅本文档或提交 Issue。
