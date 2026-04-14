# Silent Guard - 分层架构说明

## 架构概览

本项目采用清晰的分层架构，将不同职责分离到独立的模块中，提高可维护性、可测试性和可扩展性。

```
silent-guard/
├── db_silent_guard.py           # [薄入口] CLI 命令入口 (25 行)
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

## 分层职责

### Layer 1: 配置层 (`src/config.py`)

**职责**: 管理应用配置，支持 YAML 文件和环境变量覆盖

**关键类**:
- `Config`: 加载配置、合并配置、环境变量覆盖

**配置项**:
- 数据库连接 (URI、连接池)
- 扫描器参数 (并发数、块大小、批大小)
- 日志设置 (级别、格式、文件路径)

---

### Layer 2: 工具层 (`src/utils/`)

**职责**: 提供通用工具函数，被其他层复用

**模块**:
- `logging.py`: 日志系统配置、JSON 格式化器
- `machine.py`: 主机名获取 (多电脑数据隔离)

---

### Layer 3: 数据访问层 (`src/database/`)

**职责**: 数据库连接管理、事务处理、版本控制

**模块**:
- `connection.py`: 
  - 连接池管理 (`QueuePool`)
  - 会话管理 (自动提交/回滚)
  - 监控目录查询 (按主机名过滤)
  
- `version.py`:
  - 版本检测 (`get_current_version`)
  - 状态检查 (`check_schema_status`)
  - 迁移应用 (`apply_migration`)
  - 智能初始化/更新 (`initialize_or_update_schema`)

---

### Layer 4: 业务逻辑层 (`src/core/`)

**职责**: 核心业务逻辑，独立于 UI 和 CLI

**模块**:
- `hasher.py`: 
  - `calculate_blake3()`: 文件 BLAKE3 哈希 (分块读取)
  - `calculate_path_hash()`: 路径 SHA256 哈希
  
- `syncer.py`:
  - `FileSyncer` 类
  - 流式目录扫描 (`scan_directory`)
  - 批量 UPSERT (`sync_files`)
  - 丢失文件标记 (`mark_missing_files`)
  
- `verifier.py`:
  - `FileVerifier` 类
  - 增量校验 (`verify_pending_files`)
  - 判定矩阵实现 (静默损坏/正常修改/元数据变动)
  - 单文件校验 (`_verify_single_file`)
  
- `errors.py`:
  - Windows 错误码映射表
  - 错误分类函数 (`classify_error`)

---

### Layer 5: CLI 层 (`src/cli/`)

**职责**: 命令行接口，调度业务逻辑

**模块**:
- `main.py`:
  - `main()`: CLI 入口函数
  - `ReportGenerator`: 报告生成器
  - argparse 命令解析
  - 信号处理 (SIGINT/SIGTERM)
  - 6 个命令实现: `init-db`, `sync`, `verify`, `full-check`, `scan`, `report`

---

### Layer 6: UI 层 (`app.py`)

**职责**: Streamlit 交互面板

**功能模块**:
- 数据库版本检测与初始化 (启动时自动)
- 目录管理页 (添加/删除/启用/禁用)
- 扫描控制台 (subprocess 流式通信)
- 异常看板 (过滤/确认/忽略/导出)
- 系统报告 (状态统计)

**关键设计**:
- 核心逻辑与 UI 严格解耦
- 通过 subprocess 调用 CLI 引擎
- 禁止在 UI 线程中执行哈希计算

---

## 依赖关系

```
app.py (UI) ────────────────────────────────────┐
                                                 │
db_silent_guard.py (CLI 入口) ──▶ src.cli.main ──┤
                                                 ▼
                                         src.core.* (业务逻辑)
                                                 │
                                                 ▼
                                         src.database.* (数据访问)
                                                 │
                                                 ▼
                                         src.utils.* (工具)
                                                 │
                                                 ▼
                                         src.config.py (配置)
```

**依赖规则**:
- 上层可以依赖下层
- 同层之间不能循环依赖
- 业务逻辑层不依赖 UI 或 CLI
- 工具层不依赖业务逻辑

---

## 重构收益

| 指标 | 重构前 | 重构后 | 改善 |
|------|--------|--------|------|
| 单文件最大行数 | 1,312 行 | ~280 行 | **↓ 79%** |
| 文件总数 | 2 个大文件 | 12 个小文件 | **模块化** |
| 职责数/文件 | 7-9 个 | 1-2 个 | **↓ 80%** |
| 可测试性 | 难以独立测试 | 每模块可单独测试 | **↑ 显著提升** |
| 新功能添加 | 需理解全局 | 只需关注对应层 | **↑ 效率提升** |

---

## 使用示例

### CLI 方式
```bash
# 主要调用方式 (推荐)
python db_silent_guard.py sync
python db_silent_guard.py verify --limit 500
python db_silent_guard.py full-check --limit 1000
python db_silent_guard.py report
python db_silent_guard.py init-db

# 备选方式 (效果完全相同)
python -m src.cli.main sync
```

### 编程方式
```python
from src.config import Config
from src.database.connection import DatabaseManager
from src.database.version import VersionManager
from src.core.syncer import FileSyncer
from src.core.verifier import FileVerifier
from src.utils.logging import setup_logging

# 加载配置
config = Config()
logger = setup_logging(config)

# 初始化数据库
db = DatabaseManager(config)
version_mgr = VersionManager(db)
version_mgr.initialize_or_update_schema(logger)

# 同步文件
syncer = FileSyncer(db, config, logger)
files = syncer.scan_directory("D:/data")
syncer.sync_files(files)
```

---

## 未来扩展

分层架构为以下扩展提供了良好基础:

1. **API 层**: 可添加 `src/api/` 提供 REST API
2. **GUI 层**: 可添加 `src/gui/` 提供桌面 GUI
3. **测试**: 每层可独立编写测试 (`tests/`)
4. **插件**: 可在 `src/core/` 添加更多校验器/同步器

---

## 迁移指南 (老用户)

如果你从旧版本升级，需要注意:

1. **导入路径变更**:
   ```python
   # 旧
   from db_silent_guard import Config, DatabaseManager
   
   # 新
   from src.config import Config
   from src.database.connection import DatabaseManager
   ```

2. **CLI 命令不变**: 所有 CLI 命令参数和行为完全兼容

3. **数据库无需迁移**: 分层仅影响代码组织，不影响数据库结构

---

## 维护者注意

- **新增功能**: 请根据职责放入对应层
- **修改功能**: 只需修改对应层的模块
- **测试**: 为每个模块编写单元测试 (`tests/test_*.py`)
- **文档**: 更新本文件和相关模块的 docstring
