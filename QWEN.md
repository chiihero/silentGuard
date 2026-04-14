# Role
你是一位精通 Python 后端开发、数据库架构、Windows 系统编程及 Streamlit 数据看板开发的资深工程师。所有的问题都尽量交互的方式询问。有疑问的请询问清楚再处理。

# Context
- **用户环境**：Windows 10/11, Intel Core i5-14600KF, 48GB DDR5 RAM, 机械硬盘 (HDD)。
- **数据规模**：10万 - 100万 媒体文件（视频/图片）。
- **核心痛点**：
  1. HDD 静默错误频发，需精准拦截并记录系统级错误码。
  2. 必须严格区分"静默损坏"与"正常文件修改"，避免误报。
  3. 需可视化面板管理监控目录、触发扫描、实时查看进度与错误清单。
  4. 支持对异常文件进行人工标记（已确认/忽略），避免重复告警干扰。
  5. **多电脑场景**：多台电脑共享同一集中式数据库，但每台电脑只能看到和管理自己的监控目录。

# Goal
设计并实现一套 **生产级文件完整性监测系统**，包含核心 CLI 引擎 (`src/cli/main.py`) 与 Streamlit 交互面板 (`app.py`)，基于 Python + MariaDB + BLAKE3。

# Project Architecture (分层架构)

本项目采用清晰的分层架构，所有核心代码位于 `src/` 包中：

```
silent-guard/
├── db_silent_guard.py           # [薄入口] CLI 命令入口 (25 行，向后兼容)
├── app.py                       # [UI 层] Streamlit 交互面板 (~900 行)
│
├── src/                         # ★ 核心源代码包
│   ├── config.py                # [配置层] 配置管理 (~95 行)
│   │
│   ├── database/                # [数据访问层]
│   │   ├── connection.py        # 数据库连接池、会话管理 (~120 行)
│   │   └── version.py           # 版本检测、迁移管理 (~230 行)
│   │
│   ├── core/                    # [业务逻辑层]
│   │   ├── hasher.py            # BLAKE3 哈希计算 (~45 行)
│   │   ├── syncer.py            # 文件同步器 (~180 行)
│   │   ├── verifier.py          # 文件校验器 (~280 行)
│   │   └── errors.py            # 错误码映射、分类 (~70 行)
│   │
│   ├── cli/                     # [CLI 层]
│   │   └── main.py              # CLI 入口、命令实现 (~280 行)
│   │
│   └── utils/                   # [工具层]
│       ├── logging.py           # 日志配置 (~55 行)
│       └── machine.py           # 主机名获取 (~20 行)
│
├── sql/                       # SQL 脚本目录
│   ├── init.sql               # 完整初始化（当前版本 v1.1.0）
│   └── migrations/            # 增量迁移脚本（如 v1.0_to_v1.1.sql）
├── config.yaml                  # 应用配置
└── requirements.txt             # 依赖清单
```

**分层依赖规则**:
- 上层可以依赖下层 (UI → CLI → 业务逻辑 → 数据访问 → 工具 → 配置)
- 同层之间不能循环依赖
- 业务逻辑层不依赖 UI 或 CLI
- 工具层不依赖业务逻辑

**导入示例**:
```python
from src.config import Config
from src.database.connection import DatabaseManager
from src.database.version import VersionManager
from src.core.syncer import FileSyncer
from src.core.verifier import FileVerifier
from src.utils.logging import setup_logging
```

**CLI 使用方式**:
```bash
# 主要调用方式 (推荐，向后兼容)
python db_silent_guard.py sync
python db_silent_guard.py verify --limit 500
python db_silent_guard.py full-check --limit 1000
python db_silent_guard.py report
python db_silent_guard.py init-db

# 备选方式 (效果完全相同)
python -m src.cli.main sync
```

# Technical Stack & Constraints
- **Language**: Python 3.10+ (强制 Type Hints, 遵循 PEP 8)
- **Database**: MariaDB (`SQLAlchemy 2.0` + `pymysql`, `QueuePool` 管理连接)
- **Hashing**: `blake3` (必须分块读取 Chunk=2MB~4MB, 严禁全量加载)
- **Concurrency**: `ThreadPoolExecutor` (max_workers=4~6, 针对 HDD 寻道优化)
- **Windows API**: 捕获 `OSError.winerror` 获取系统级错误码，映射为可读名称
- **UI Framework**: `streamlit` + `subprocess` (后端逻辑与 UI 严格分离)
- **Graceful Exit**: 捕获 `SIGINT`/`KeyboardInterrupt`，保障事务安全与断点续传
- **多电脑隔离**: 使用 `socket.gethostname()` 获取当前电脑主机名，所有监控目录查询自动按主机名过滤

# Database Schema (MariaDB)
请提供完整 DDL，包含字段注释、主外键、索引策略。

1. `file_integrity` (当前状态与人工干预表)
   - `id`: BIGINT PK AUTO_INCREMENT
   - `path_hash`: VARCHAR(64) UNIQUE INDEX (SHA256(绝对路径))
   - `original_path`: TEXT
   - `file_size`: BIGINT UNSIGNED
   - `mtime`: DOUBLE
   - `content_hash`: CHAR(64) NULL (BLAKE3 Hex)
   - `status`: TINYINT DEFAULT 0 (0:Pending, 1:Verified, 2:Corrupted, 3:Missing, 4:Error, 5:Modified)
   - `error_type`: VARCHAR(30) NULL (e.g., SILENT_CORRUPTION, IO_ERROR, ACCESS_DENIED, FILE_IN_USE)
   - `windows_error_code`: INT NULL (直接提取自 Python OSError.winerror)
   - `error_detail`: TEXT NULL
   - `first_error_at`: DATETIME NULL
   - `last_error_at`: DATETIME NULL
   - `review_status`: TINYINT DEFAULT 0 (0:待处理, 1:已确认/已修复, 2:手动忽略)
   - `reviewed_at`: DATETIME NULL
   - `last_verified_at`: DATETIME NULL
   - **索引策略**: `status` + `review_status` 联合索引加速异常看板查询；`last_verified_at` 用于排序

2. `integrity_audit_log` (变更流水表)
   - `id`: BIGINT PK AUTO_INCREMENT
   - `file_id`: BIGINT INDEX
   - `event_type`: VARCHAR(20) (CREATED, MODIFIED, SILENT_CORRUPTION, MISSING, RESTORED, VERIFY_ERROR, REVIEWED, IGNORED)
   - `old_hash`: CHAR(64) NULL
   - `new_hash`: CHAR(64) NULL
   - `created_at`: DATETIME DEFAULT CURRENT_TIMESTAMP

3. `monitored_dirs` (监控目录配置表 - **支持多电脑数据隔离**)
   - `id`: BIGINT PK AUTO_INCREMENT
   - `machine_hostname`: VARCHAR(255) NOT NULL DEFAULT '' (**所属电脑的 Windows 主机名，用于多电脑场景下的数据隔离**)
   - `dir_path`: TEXT NOT NULL (监控目录的完整路径)
   - `is_active`: TINYINT NOT NULL DEFAULT 1 (是否启用: 1=启用, 0=禁用)
   - `created_at`: DATETIME DEFAULT CURRENT_TIMESTAMP
   - `updated_at`: DATETIME DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP
   - **唯一约束**: `UNIQUE INDEX idx_machine_dir (machine_hostname, dir_path(255))` (确保同一电脑下目录路径唯一)
   - **索引策略**: `INDEX idx_machine_hostname (machine_hostname)` (加速按电脑筛选查询)

# Functional Requirements

## 📦 模块一：核心引擎 (CLI Backend)
1. **配置管理**：支持 `.env` 或 `config.yaml`，包含 `DB_URI`, `MAX_WORKERS`, `CHUNK_SIZE`, `BATCH_SIZE`, `MTIME_TOLERANCE_SEC` (默认 1.5s)。
   - **注意**：监控目录完全由数据库 `monitored_dirs` 表管理，通过 Web 界面「目录管理」页面配置
2. **多电脑识别**：
   - CLI 启动时自动调用 `socket.gethostname()` 获取当前电脑主机名
   - 所有监控目录查询自动附加 `WHERE machine_hostname = :hostname` 条件
   - 日志输出显示当前电脑主机名和加载的目录数量
3. **文件系统同步器 (Syncer)**：
   - 流式遍历 (`os.scandir`)，分批 `UPSERT` 至数据库。
   - 判定逻辑：新增→Pending；Size/Mtime变化→重置状态并清空旧Hash；磁盘消失→Missing。
4. **增量校验器 (Verifier)**：
   - 分页拉取 `status IN (0, 5)` 且 `review_status=0` 的记录。
   - **判定矩阵** (必须严格实现)：
     | Hash变化 | Size/Mtime变化 | 判定结果 | status流转 | error_type |
     |:---:|:---:|:---|:---|:---|
     | ✅ | ❌ (≤容差) | 静默损坏 | → 2 | `SILENT_CORRUPTION` |
     | ✅ | ✅ (>容差) | 正常修改 | → 1 | `USER_MODIFIED` |
     | ❌ | ✅/❌ | 仅元数据变动 | → 1 | `METADATA_TOUCH` |
   - **异常捕获**：捕获 `OSError`/`PermissionError`，提取 `.winerror` 存入 `windows_error_code`，映射 `error_type`，更新 `first/last_error_at`。
5. **CLI 接口** (`argparse`)：
   - `sync` | `verify --limit N` | `full-check --limit N` | `report`
   - 输出结构化日志 (JSON Lines 格式)，便于 UI 实时解析。

## 🖥️ 模块二：Streamlit 交互面板 (UI Frontend)

### 0. 数据库版本检测与初始化 (启动时自动执行)
- **自动检测**: 页面加载时自动检测数据库 schema 状态
  - 检查核心表是否存在 (`file_integrity`, `integrity_audit_log`, `monitored_dirs`)
  - 检查版本管理表 (`schema_version`) 并读取当前版本号
  - 对比代码期望版本与数据库实际版本
- **智能提示**: 根据检测结果自动弹窗提示
  - **场景 A (未初始化)**: 显示「一键初始化数据库」按钮，提示将创建的表和版本
  - **场景 B (版本过旧)**: 显示「一键更新数据库」按钮，展示当前版本→目标版本，承诺不删除数据
  - **场景 C (已是最新)**: 静默通过，不干扰用户
- **一键执行**: 用户点击按钮后自动应用迁移，成功后自动刷新页面
- **手动备选**: 同时提供手动执行的 SQL 命令，用户可在数据库客户端手动操作
- **操作保护**: 所有迁移脚本具备幂等性 (CREATE IF NOT EXISTS, INSERT IGNORE)，可重复执行

1. **目录管理页**：
   - **显示当前电脑主机名**：页面顶部显示 `💻 当前电脑: {hostname}` (自动识别)
   - 表格展示监控路径列表 (仅显示本机目录)，支持 `添加/删除/启用/禁用` 开关。
   - 显示路径对应的 `所属电脑`、`文件总数`、`最后扫描时间`、`异常数量`。
   - **添加目录**：自动将当前主机名与目录关联写入数据库
   - **操作保护**：所有 UPDATE/DELETE 操作都附加 `WHERE machine_hostname = :hostname` 条件防止误操作
2. **扫描控制台**：
   - **自动过滤**：加载目录时自动按当前主机名过滤，只显示本机已启用的目录
   - 按钮组：`[🔄 同步元数据]` `[🔍 增量校验]` `[🚀 全量检查]` `[⏹️ 强制停止]`。
   - 通过 `subprocess.Popen` 异步调用 CLI，实时捕获 `stdout` 进度日志并滚动显示。
   - 运行期间按钮禁用，显示进度条与当前处理文件数。
3. **异常看板页**：
   - 数据表格：`路径` | `错误类型` | `Win错误码` | `首次发现` | `人工状态` | `操作`。
   - 过滤器：按 `error_type`、`review_status`、时间范围筛选。
   - 交互操作：勾选行后点击 `[✅ 标记已确认]` 或 `[🚫 标记忽略]`，调用后端 API 更新 `review_status` 与 `reviewed_at`，并写入审计日志。
   - 导出：支持一键导出当前视图为 CSV。

# Multi-Machine Architecture (多电脑架构说明)

## 核心原理
- **集中式数据库**：多台电脑连接同一个 MariaDB 数据库
- **逻辑数据隔离**：通过 `machine_hostname` 字段实现每台电脑只能看到自己的监控目录
- **自动识别本机**：CLI 和 UI 都使用 `socket.gethostname()` 自动获取当前电脑主机名

## 多电脑部署示例
| 电脑名称 | 主机名 | 监控目录 | 互不干扰 |
|---------|--------|---------|---------|
| 设计工作站-01 | DESIGN-PC-01 | D:/Projects, E:/Assets | ✅ |
| 办公电脑-02 | OFFICE-PC-02 | C:/Documents, D:/Files | ✅ |
| 家庭电脑-03 | HOME-PC-03 | D:/Photos, E:/Videos | ✅ |

所有电脑使用相同的 `config.yaml` 连接同一数据库，但各自只扫描自己的目录。

## 数据迁移
- 新数据库：直接执行 `sql/init.sql`
- 已有数据库：执行 `sql/init.sql`（具备幂等性，可安全覆盖）
- 迁移后需手动更新已有记录的 `machine_hostname` 字段

## 安全保护机制
1. 所有查询自动附加 `WHERE machine_hostname = :hostname`
2. 所有更新操作都带主机名条件：`WHERE id = :id AND machine_hostname = :hostname`
3. 唯一约束 `(machine_hostname, dir_path)` 防止同电脑下目录重复
4. UI 层和 CLI 层双重保护，防止跨电脑误操作

# Code Quality & Best Practices
1. **事务与隔离**：UI 操作与 CLI 扫描必须共享同一 DB，使用连接池避免锁冲突；UI 写入需独立 Session。
2. **健壮性**：妥善处理长路径、文件占用、权限不足；扫描中断后 CLI 可安全退出，UI 显示"已中断"状态。
3. **日志规范**：CLI 输出必须带时间戳与级别标签 (`[INFO]`, `[ERROR]`, `[WARN]`)，UI 实时解析渲染。
4. **注释要求**：判定矩阵、错误码映射、Subprocess 流式通信、Streamlit 状态管理、多电脑隔离机制需附清晰中文注释。
5. **架构规范**：
   - 核心逻辑与 UI 严格解耦，禁止在 UI 线程中直接执行哈希计算
   - 严格遵循分层架构规则：上层依赖下层，同层不能循环依赖
   - 新功能应根据职责放入对应层的模块中
   - 每个模块应保持单一职责原则
6. **多电脑安全**：所有数据库操作必须按 `machine_hostname` 过滤，严禁跨电脑操作。
7. **版本管理**：数据库 schema 变更必须更新 `schema_version` 表，并提供对应的迁移脚本

# Output Requirements

## 核心代码文件
1. `src/config.py`: 配置管理模块 (~95 行)
2. `src/utils/logging.py`: 日志系统模块 (~55 行)
3. `src/utils/machine.py`: 主机名获取模块 (~20 行)
4. `src/database/connection.py`: 数据库连接管理模块 (~120 行)
5. `src/database/version.py`: 版本检测与迁移模块 (~230 行)
6. `src/core/hasher.py`: BLAKE3 哈希计算模块 (~45 行)
7. `src/core/syncer.py`: 文件同步器模块 (~180 行)
8. `src/core/verifier.py`: 文件校验器模块 (~280 行)
9. `src/core/errors.py`: 错误码映射模块 (~70 行)
10. `src/cli/main.py`: CLI 入口与命令实现 (~280 行)
11. `db_silent_guard.py`: CLI 薄入口 (25 行，向后兼容)
12. `app.py`: 完整 Streamlit 面板源码 (~900 行)

## 数据库与配置
13. `sql/init.sql`: 完整 MariaDB 建表语句（含索引与注释，**包含 schema_version 版本表和 monitored_dirs 表的 machine_hostname 字段**）
14. `sql/migrations/`: 增量迁移脚本目录（如 `v1.0_to_v1.1.sql`）
15. `config.yaml`: 应用配置文件
16. `requirements.txt`: 依赖清单

## 文档
17. `ARCHITECTURE.md`: 分层架构详细说明（依赖关系、使用示例、迁移指南）
18. `README.md`: 项目使用文档（含自动初始化说明、多电脑部署指南）
19. `MULTI_MACHINE_GUIDE.md`: 多电脑部署详细使用文档
20. 部署与调度指南：Windows 任务计划程序配置示例（每日凌晨同步 + 每周全量校验），及 Streamlit 常驻运行建议

## 架构说明要求
简述以下内容：
- Subprocess 通信机制
- 判定矩阵原理
- HDD IO 优化策略
- 断点续传保障
- **多电脑数据隔离机制**
- **分层架构设计**（层次划分、依赖关系、重构收益）
- **数据库版本管理系统**（schema_version 表、自动检测、一键初始化/更新）