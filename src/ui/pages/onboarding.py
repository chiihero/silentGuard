#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
onboarding.py - 数据库初始化引导页面

功能:
- 全屏引导界面，仅在数据库未初始化或需要更新时显示
- 检测配置文件 (config.yaml) 是否存在
- 测试数据库连接权限
- 执行完整的数据库初始化 (执行 sql/init.sql)
- 验证初始化结果
- 提供错误处理和回滚策略

设计原则:
- 交互式向导模式，逐步引导用户完成配置
- 清晰的进度提示和错误反馈
- 所有操作可重复执行（幂等性）
"""

import os
import logging
import time
from pathlib import Path
from typing import Optional, Dict, Any, List

import streamlit as st
from sqlalchemy import create_engine, text
from sqlalchemy.exc import OperationalError

from src.config import Config
from src.database.connection import DatabaseManager
from src.database.version import VersionManager

logger = logging.getLogger("silent_guard_onboarding")


# ============================================
# 引导流程状态管理
# ============================================

def initialize_onboarding_state():
    """初始化引导流程状态到 session_state"""
    if "onboarding_step" not in st.session_state:
        st.session_state.onboarding_step = "detect_config"  # 当前步骤
        st.session_state.onboarding_status = {
            "config_exists": False,
            "config_valid": False,
            "db_connectable": False,
            "db_initialized": False,
            "errors": []
        }
        st.session_state.onboarding_logs = []  # 引导日志


def add_log(message: str, level: str = "INFO"):
    """添加引导日志"""
    timestamp = time.strftime("%H:%M:%S")
    log_entry = f"[{timestamp}] [{level}] {message}"
    st.session_state.onboarding_logs.append(log_entry)
    # 保留最近 100 条日志
    if len(st.session_state.onboarding_logs) > 100:
        st.session_state.onboarding_logs = st.session_state.onboarding_logs[-100:]


# ============================================
# 步骤 1: 检测配置文件
# ============================================

def detect_config() -> bool:
    """
    检测 config.yaml 是否存在

    返回:
        bool: 配置文件是否存在
    """
    config_path = Path(__file__).parent.parent.parent.parent / "config.yaml"
    example_path = Path(__file__).parent.parent.parent.parent / "config.example.yaml"

    add_log(f"检测配置文件: {config_path}")

    if config_path.exists():
        add_log("✅ 配置文件已存在", "SUCCESS")
        st.session_state.onboarding_status["config_exists"] = True
        return True
    else:
        add_log("⚠️ 配置文件不存在", "WARN")
        st.session_state.onboarding_status["config_exists"] = False

        # 检查是否有示例文件
        if example_path.exists():
            add_log("✅ 找到示例配置文件: config.example.yaml", "SUCCESS")
            return False
        else:
            add_log("❌ 示例配置文件也不存在", "ERROR")
            return False


def create_config_from_example():
    """从示例配置文件创建 config.yaml"""
    config_path = Path(__file__).parent.parent.parent.parent / "config.yaml"
    example_path = Path(__file__).parent.parent.parent.parent / "config.example.yaml"

    add_log("正在从示例文件创建配置文件...")

    try:
        import shutil
        shutil.copy2(example_path, config_path)
        add_log(f"✅ 配置文件已创建: {config_path}", "SUCCESS")
        st.session_state.onboarding_status["config_exists"] = True
        return True
    except Exception as e:
        add_log(f"❌ 创建配置文件失败: {e}", "ERROR")
        return False


# ============================================
# 步骤 2: 验证配置文件
# ============================================

def validate_config() -> Dict[str, Any]:
    """
    验证配置文件的有效性和完整性

    返回:
        Dict: 验证结果 {valid: bool, errors: List[str], warnings: List[str], db_uri: str}
    """
    result = {"valid": False, "errors": [], "warnings": [], "db_uri": None}

    try:
        config = Config()
        result["db_uri"] = config.db_uri

        add_log("正在验证配置文件...")

        # 检查必填字段
        if not config.db_uri:
            result["errors"].append("数据库连接 URI (database.uri) 未配置")
            add_log("❌ 数据库连接 URI 未配置", "ERROR")
        else:
            add_log(f"✅ 数据库连接 URI: {config.db_uri}", "SUCCESS")

        add_log("ℹ️ 监控目录将通过 Web 界面「目录管理」页面配置（存储在数据库）", "INFO")

        result["valid"] = len(result["errors"]) == 0
        st.session_state.onboarding_status["config_valid"] = result["valid"]

    except Exception as e:
        result["errors"].append(f"配置文件解析失败: {str(e)}")
        add_log(f"❌ 配置文件解析失败: {e}", "ERROR")

    return result


# ============================================
# 步骤 3: 测试数据库连接
# ============================================

def test_db_connection(db_uri: str) -> bool:
    """
    测试数据库连接是否可用

    参数:
        db_uri: 数据库连接字符串
    返回:
        bool: 连接是否成功
    """
    add_log("正在测试数据库连接...")

    try:
        engine = create_engine(
            db_uri,
            pool_size=1,
            max_overflow=0,
            pool_timeout=10
        )

        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
            add_log("✅ 数据库连接成功", "SUCCESS")
            st.session_state.onboarding_status["db_connectable"] = True
            return True

    except OperationalError as e:
        add_log(f"❌ 数据库连接失败: {e.orig}", "ERROR")
        st.session_state.onboarding_status["db_connectable"] = False
        return False
    except Exception as e:
        add_log(f"❌ 数据库连接异常: {e}", "ERROR")
        st.session_state.onboarding_status["db_connectable"] = False
        return False


# ============================================
# 步骤 4: 执行数据库初始化
# ============================================

def execute_initialization() -> Dict[str, Any]:
    """
    执行完整的数据库初始化

    返回:
        Dict: 初始化结果
    """
    add_log("开始执行数据库初始化...")

    try:
        config = Config()
        db = DatabaseManager(config)
        version_mgr = VersionManager(db)

        # 执行完整初始化
        result = version_mgr.initialize_or_update_schema(logger)

        if result["success"]:
            add_log(f"✅ {result['message']}", "SUCCESS")
            st.session_state.onboarding_status["db_initialized"] = True
        else:
            add_log(f"❌ {result['message']}", "ERROR")

        return result

    except Exception as e:
        error_msg = f"数据库初始化异常: {e}"
        add_log(f"❌ {error_msg}", "ERROR")

        # 回滚策略: 尝试清理已创建的部分表
        add_log("尝试清理部分创建的表...", "WARN")
        try:
            rollback_partial_initialization(config.db_uri)
        except Exception as rollback_err:
            add_log(f"⚠️ 回滚失败: {rollback_err}", "WARN")

        return {
            "success": False,
            "action": "failed",
            "message": error_msg,
            "old_version": None,
            "new_version": None
        }


def rollback_partial_initialization(db_uri: str):
    """
    回滚部分初始化的表结构

    注意: 仅在初始化失败时调用
    """
    try:
        engine = create_engine(db_uri)
        with engine.connect() as conn:
            # 删除可能的部分表（按依赖关系逆序）
            tables_to_drop = [
                "integrity_audit_log",
                "file_integrity",
                "monitored_dirs",
                "schema_version"
            ]

            for table in tables_to_drop:
                try:
                    conn.execute(text(f"DROP TABLE IF EXISTS {table}"))
                    add_log(f"🗑️ 已删除表: {table}", "WARN")
                except Exception as e:
                    add_log(f"⚠️ 删除表 {table} 失败: {e}", "WARN")

            conn.commit()
            add_log("✅ 回滚完成", "WARN")

    except Exception as e:
        add_log(f"❌ 回滚异常: {e}", "ERROR")


# ============================================
# 步骤 5: 验证初始化结果
# ============================================

def verify_initialization() -> bool:
    """
    验证数据库初始化是否成功

    返回:
        bool: 验证是否通过
    """
    add_log("正在验证数据库初始化结果...")

    try:
        config = Config()
        db = DatabaseManager(config)
        version_mgr = VersionManager(db)

        status = version_mgr.check_schema_status(logger)

        if status["initialized"] and not status["needs_update"]:
            add_log("✅ 数据库初始化验证通过", "SUCCESS")
            return True
        else:
            add_log(f"❌ 验证失败: {status['status']}", "ERROR")
            return False

    except Exception as e:
        add_log(f"❌ 验证异常: {e}", "ERROR")
        return False


# ============================================
# UI 渲染函数
# ============================================

def render_step_indicator(current_step: int, total_steps: int):
    """渲染步骤指示器"""
    progress = current_step / total_steps
    st.progress(progress)

    col1, col2, col3, col4, col5 = st.columns(5)
    steps = [
        ("1️⃣", "检测配置"),
        ("2️⃣", "验证配置"),
        ("3️⃣", "测试连接"),
        ("4️⃣", "初始化DB"),
        ("5️⃣", "验证结果")
    ]

    for i, (icon, label) in enumerate(steps):
        with [col1, col2, col3, col4, col5][i]:
            if i + 1 < current_step:
                st.success(icon)
                st.caption(f"~~{label}~~")
            elif i + 1 == current_step:
                st.info(icon)
                st.caption(f"**{label}**")
            else:
                st.markdown(icon)
                st.caption(label)


def render_config_detection():
    """渲染步骤 1: 检测配置文件"""
    st.subheader("📄 步骤 1: 检测配置文件")
    st.markdown("系统将检测 `config.yaml` 配置文件是否存在。")

    status = st.session_state.onboarding_status

    if status["config_exists"]:
        st.success("✅ 配置文件已存在")
        return True
    else:
        st.warning("⚠️ 未找到配置文件")

        example_path = Path(__file__).parent.parent.parent.parent / "config.example.yaml"
        if example_path.exists():
            st.info("发现示例配置文件 `config.example.yaml`，可以从它创建。")

            if st.button("📋 从示例文件创建 config.yaml", type="primary", use_container_width=True):
                if create_config_from_example():
                    st.rerun()
                else:
                    st.error("创建失败，请手动创建配置文件")
        else:
            st.error("未找到示例配置文件，请手动创建 `config.yaml`")

        # 显示配置模板
        with st.expander("📝 查看配置模板", expanded=False):
            st.code("""
database:
  uri: "mysql+pymysql://root:password@localhost:3306/silent_guard"
  pool_size: 10
  max_overflow: 20

scanner:
  max_workers: 4
  chunk_size: 4194304  # 4MB

logging:
  level: "INFO"
            """, language="yaml")

        return False


def render_config_validation(config_result: Dict[str, Any]):
    """渲染步骤 2: 验证配置文件"""
    st.subheader("⚙️ 步骤 2: 验证配置文件")

    if config_result["valid"]:
        st.success("✅ 配置文件验证通过")
        
        # 显示警告信息（如果有）
        if config_result.get("warnings"):
            st.markdown("**提示信息:**")
            for warning in config_result["warnings"]:
                st.warning(f"• {warning}")
        
        return True
    else:
        st.error("❌ 配置文件存在问题")

        if config_result["errors"]:
            st.markdown("**错误列表:**")
            for error in config_result["errors"]:
                st.error(f"• {error}")

        if st.button("🔄 重新验证", use_container_width=True):
            st.rerun()

        return False


def render_connection_test(connectable: bool):
    """渲染步骤 3: 测试数据库连接"""
    st.subheader("🔌 步骤 3: 测试数据库连接")

    if connectable:
        st.success("✅ 数据库连接成功")
        return True
    else:
        st.error("❌ 数据库连接失败")
        st.markdown("请检查:")
        st.markdown("1. MariaDB 服务是否已启动")
        st.markdown("2. 数据库用户名和密码是否正确")
        st.markdown("3. 数据库 `silent_guard` 是否已创建")

        if st.button("🔄 重新测试连接", use_container_width=True):
            st.rerun()

        return False


def render_initialization():
    """渲染步骤 4: 执行数据库初始化"""
    st.subheader("🚀 步骤 4: 执行数据库初始化")

    st.markdown("这将执行以下操作:")
    st.markdown("• 创建 `schema_version` 表（版本管理）")
    st.markdown("• 创建 `file_integrity` 表（文件完整性状态）")
    st.markdown("• 创建 `integrity_audit_log` 表（审计日志）")
    st.markdown("• 创建 `monitored_dirs` 表（监控目录配置）")
    st.markdown("• 创建视图 `v_abnormal_files`（异常文件快捷视图）")

    st.warning("⚠️ 如果表已存在，将自动跳过（幂等设计）")

    if st.button("🚀 开始初始化数据库", type="primary", use_container_width=True):
        with st.spinner("⏳ 正在执行数据库初始化..."):
            result = execute_initialization()

            if result["success"]:
                st.success(f"✅ {result['message']}")
                st.rerun()
            else:
                st.error(f"❌ {result['message']}")
                st.info("已尝试回滚部分创建的表，您可以修复问题后重试")

        return False

    return False


def render_verification(verified: bool):
    """渲染步骤 5: 验证初始化结果"""
    st.subheader("✅ 步骤 5: 验证初始化结果")

    if verified:
        st.success("🎉 数据库初始化完成！")
        st.markdown("系统已准备就绪，可以开始使用。")

        if st.button("🚀 进入主界面", type="primary", use_container_width=True):
            # 清除引导状态，触发主界面渲染
            st.session_state.onboarding_complete = True
            if "onboarding_step" in st.session_state:
                del st.session_state.onboarding_step
            st.rerun()

        return True
    else:
        st.error("❌ 验证失败，请检查日志")
        return False


def render_logs():
    """渲染引导日志"""
    if st.session_state.onboarding_logs:
        with st.expander("📜 查看详细日志", expanded=False):
            log_text = "\n".join(st.session_state.onboarding_logs[-50:])
            st.code(log_text, language="log")


# ============================================
# 主渲染函数
# ============================================

def render_onboarding():
    """
    渲染完整的数据库引导页面

    这是全屏引导界面，仅在数据库未初始化时显示
    所有其他功能页面将被隐藏
    """
    # 初始化引导状态
    initialize_onboarding_state()

    # 隐藏侧边栏导航
    st.sidebar.markdown("## ⚠️ 系统初始化")
    st.sidebar.info("请先完成数据库初始化，然后再使用其他功能。")

    # 主标题
    st.title("🛡️ Silent Guard - 系统初始化向导")
    st.markdown("欢迎使用 Silent Guard 文件完整性监测系统。检测到数据库尚未初始化，请按照以下步骤完成设置。")
    st.markdown("---")

    # 步骤指示器
    current_step_map = {
        "detect_config": 1,
        "validate_config": 2,
        "test_connection": 3,
        "initialize_db": 4,
        "verify_result": 5
    }

    current_step = current_step_map.get(st.session_state.onboarding_step, 1)
    render_step_indicator(current_step, 5)

    # ============================================
    # 执行引导流程
    # ============================================

    step = st.session_state.onboarding_step

    if step == "detect_config":
        # 步骤 1: 检测配置文件
        config_exists = detect_config()
        render_config_detection()

        if config_exists:
            if st.button("下一步: 验证配置 ➡️", type="primary", use_container_width=True):
                st.session_state.onboarding_step = "validate_config"
                st.rerun()

    elif step == "validate_config":
        # 步骤 2: 验证配置文件
        config_result = validate_config()
        render_config_validation(config_result)

        if config_result["valid"]:
            if st.button("下一步: 测试连接 ➡️", type="primary", use_container_width=True):
                st.session_state.onboarding_step = "test_connection"
                st.rerun()
        else:
            st.info("请修复配置文件中的问题后再继续")

    elif step == "test_connection":
        # 步骤 3: 测试数据库连接
        config = Config()
        connectable = test_db_connection(config.db_uri)
        render_connection_test(connectable)

        if connectable:
            if st.button("下一步: 初始化数据库 ➡️", type="primary", use_container_width=True):
                st.session_state.onboarding_step = "initialize_db"
                st.rerun()
        else:
            st.info("请修复数据库连接问题后再继续")

    elif step == "initialize_db":
        # 步骤 4: 执行数据库初始化
        st.subheader("🚀 步骤 4: 执行数据库初始化")

        st.markdown("这将执行以下操作:")
        st.markdown("• 创建 `schema_version` 表（版本管理）")
        st.markdown("• 创建 `file_integrity` 表（文件完整性状态）")
        st.markdown("• 创建 `integrity_audit_log` 表（审计日志）")
        st.markdown("• 创建 `monitored_dirs` 表（监控目录配置）")
        st.markdown("• 创建视图 `v_abnormal_files`（异常文件快捷视图）")

        st.warning("⚠️ 如果表已存在，将自动跳过（幂等设计）")

        if st.button("🚀 开始初始化数据库", type="primary", use_container_width=True):
            with st.spinner("⏳ 正在执行数据库初始化..."):
                result = execute_initialization()

                if result["success"]:
                    st.success(f"✅ {result['message']}")
                    # 初始化成功后跳转到步骤 5 进行验证
                    st.session_state.onboarding_step = "verify_result"
                    st.rerun()
                else:
                    st.error(f"❌ {result['message']}")
                    st.info("已尝试回滚部分创建的表，您可以修复问题后重试")

    elif step == "verify_result":
        # 步骤 5: 验证初始化结果
        verified = verify_initialization()
        render_verification(verified)

        # 验证成功后保持在此页面，等待用户点击按钮
        # 不再自动跳转，让用户有机会查看验证结果

    # 始终显示日志
    st.markdown("---")
    render_logs()

    # 底部帮助信息
    st.markdown("---")
    st.markdown("""
    **需要帮助?**
    - 确保 MariaDB 服务已启动
    - 检查 `config.yaml` 中的数据库连接字符串
    - 确认数据库用户有足够的权限创建表
    - 查看上方日志了解详细信息
    """)
