#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
app.py - 文件完整性监测系统 Streamlit 交互面板 (薄入口)

职责:
1. Streamlit 页面配置
2. 数据库状态检测与引导页面路由
3. 侧边栏导航 (数据库就绪后显示)
4. 页面路由 (调用 src/ui/pages/*)

共享工具函数已迁移至:
- src/ui/helpers.py (配置加载、数据库连接、CLI 通信)

页面组件已迁移至:
- src/ui/pages/directory_management.py
- src/ui/pages/scan_console.py
- src/ui/pages/anomaly_dashboard.py
- src/ui/pages/system_report.py
- src/ui/pages/onboarding.py (数据库引导页面)
"""

import os
import sys
import time
import logging
from pathlib import Path
from datetime import datetime
from typing import Optional, List, Dict, Any

import pandas as pd
import streamlit as st
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import QueuePool

# ============================================
# 页面配置
# ============================================

st.set_page_config(
    page_title="Silent Guard - 文件完整性监测",
    page_icon="🛡️",
    layout="wide",
    initial_sidebar_state="expanded"
)

# ============================================
# 导入共享工具函数 (避免循环导入)
# ============================================

from src.ui.helpers import load_config, get_db_engine, get_db_session


# ============================================
# 数据库版本检测与初始化
# ============================================

def check_and_initialize_database():
    """
    启动时检测数据库版本并提示用户初始化/更新

    返回:
        bool: 数据库是否可用且已是最新版本
    """
    from src.config import Config
    from src.database.connection import DatabaseManager
    from src.database.version import VersionManager

    logger = logging.getLogger("silent_guard_ui")

    try:
        config = Config()
        db = DatabaseManager(config)
        version_mgr = VersionManager(db)

        status = version_mgr.check_schema_status(logger)

        if status['initialized'] and not status['needs_update']:
            return True

        # 折叠到侧边栏,不主动打断用户
        st.sidebar.markdown("---")

        if not status['initialized'] or status['missing_tables']:
            st.sidebar.warning("⚠️ 数据库需要初始化")
            if st.sidebar.button("🔧 一键初始化", type="primary", use_container_width=True):
                with st.spinner("⏳ 正在初始化数据库..."):
                    result = version_mgr.initialize_or_update_schema(logger)
                    if result['success']:
                        st.sidebar.success(f"✅ {result['message']}")
                        time.sleep(1)
                        st.rerun()
                    else:
                        st.sidebar.error(f"❌ {result['message']}")

        elif status['needs_update']:
            st.sidebar.warning("⚠️ 数据库需要更新")
            if st.sidebar.button("🚀 一键更新", type="primary", use_container_width=True):
                with st.spinner("⏳ 正在更新数据库..."):
                    result = version_mgr.initialize_or_update_schema(logger)
                    if result['success']:
                        st.sidebar.success(f"✅ {result['message']}")
                        time.sleep(1)
                        st.rerun()
                    else:
                        st.sidebar.error(f"❌ {result['message']}")

        return False

    except Exception as e:
        st.sidebar.error(f"❌ 数据库版本检测失败: {e}")
        return False


# ============================================
# 数据库就绪检测 (含引导页面路由)
# ============================================

def is_database_ready() -> bool:
    """
    检测数据库是否已就绪（已初始化且版本最新）

    返回:
        bool: 数据库是否就绪
    """
    logger = logging.getLogger("silent_guard_ui")

    try:
        # 1. 先测试连接
        engine = get_db_engine()
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))

        # 2. 检查版本状态
        from src.config import Config
        from src.database.connection import DatabaseManager
        from src.database.version import VersionManager

        config = Config()
        db = DatabaseManager(config)
        version_mgr = VersionManager(db)

        status = version_mgr.check_schema_status(logger)

        return status['initialized'] and not status['needs_update']

    except Exception as e:
        logger.error(f"数据库就绪检测失败: {e}")
        return False


# ============================================
# 主程序: 数据库引导与页面路由
# ============================================

from src.ui.pages import (
    render_directory_management,
    render_scan_console,
    render_anomaly_dashboard,
    render_system_report,
    render_onboarding
)

# ============================================
# 数据库就绪检测与引导页面路由
# ============================================

db_ready = False
show_onboarding = False

try:
    # 尝试获取数据库引擎并测试连接
    engine = get_db_engine()
    with engine.connect() as conn:
        conn.execute(text("SELECT 1"))

    # 检测数据库是否已初始化并版本最新
    db_ready = is_database_ready()

    # 检查是否正在执行引导流程（步骤 1-5）
    # 如果引导流程尚未完成，即使数据库已就绪也应显示引导页面
    if "onboarding_step" in st.session_state:
        show_onboarding = True
        db_ready = False  # 强制显示引导页面

except Exception as e:
    # 数据库连接失败或尚未初始化
    db_ready = False
    show_onboarding = True

# 如果数据库未就绪或正在执行引导流程，显示引导页面（隐藏所有其他功能）
if not db_ready or show_onboarding:
    # 清除可能导致冲突的 session_state（但保留引导状态）
    if "main_navigation" in st.session_state:
        del st.session_state["main_navigation"]

    # 渲染引导页面
    render_onboarding()
    st.stop()  # 停止后续渲染

# ============================================
# 数据库已就绪: 显示正常功能页面
# ============================================

# 侧边栏: 现代卡片式导航
st.sidebar.markdown("""
<style>
    /* 系统信息区域 */
    .info-item {
        display: flex;
        align-items: center;
        margin-bottom: 10px;
        font-size: 0.9rem;
    }
    .info-icon {
        margin-right: 8px;
        font-size: 1.1rem;
    }
    .status-badge {
        display: inline-block;
        padding: 4px 10px;
        border-radius: 15px;
        font-size: 0.8rem;
        font-weight: 600;
        margin-top: 4px;
    }
    .status-success {
        background: linear-gradient(135deg, #d4edda 0%, #c3e6cb 100%);
        color: #155724;
        border: 1px solid #b1dfbb;
    }
    .status-info {
        background: linear-gradient(135deg, #d1ecf1 0%, #bee5eb 100%);
        color: #0c5460;
        border: 1px solid #a6d9e8;
    }
    .status-warning {
        background: linear-gradient(135deg, #fff3cd 0%, #ffeaa7 100%);
        color: #856404;
        border: 1px solid #ffc107;
    }
</style>
""", unsafe_allow_html=True)

# 头部
st.sidebar.markdown("""
<div style="text-align: center; padding: 0.5rem 0 1rem 0; border-bottom: 2px solid #e8e8e8; margin-bottom: 1rem;">
    <p style="color: #2d3748; margin: 0; font-size: 1.4rem; font-weight: 700; letter-spacing: 1px;">文件完整性监测系统</p>
</div>
""", unsafe_allow_html=True)

# 导航菜单配置
nav_items = [
    {"icon": "📁", "title": "目录管理", "desc": "管理监控路径列表", "page": "📁 目录管理"},
    {"icon": "🎛️", "title": "扫描控制台", "desc": "执行文件扫描与校验", "page": "🎛️ 扫描控制台"},
    {"icon": "⚠️", "title": "异常看板", "desc": "查看和处理异常文件", "page": "⚠️ 异常看板"},
    {"icon": "📊", "title": "系统报告", "desc": "查看统计和趋势报告", "page": "📊 系统报告"}
]

# 获取当前选中的页面
current_page = st.session_state.get("main_navigation", "📁 目录管理")

# 渲染导航按钮
for item in nav_items:
    is_active = (item["page"] == current_page)
    
    # 按钮标签格式: 📁  目录管理  (换行) 管理监控路径列表
    button_label = f"{item['icon']}  {item['title']}\n\n{item['desc']}"
    
    if st.sidebar.button(
        button_label,
        key=f"nav_{item['page']}",
        use_container_width=True,
        type="primary" if is_active else "secondary"
    ):
        st.session_state.main_navigation = item["page"]
        st.rerun()

st.sidebar.markdown("---")

# 系统信息区域
st.sidebar.markdown("### 📊 系统状态")

# 显示数据库连接状态
st.sidebar.markdown('<div class="info-item"><span class="info-icon">✅</span><span>数据库</span></div>', unsafe_allow_html=True)
st.sidebar.markdown('<span class="status-badge status-success">已连接</span>', unsafe_allow_html=True)

# 显示配置文件路径
config_path = Path(__file__).parent / "config.yaml"
st.sidebar.markdown(f'<div class="info-item" style="margin-top: 12px;"><span class="info-icon">⚙️</span><span>配置文件</span></div>', unsafe_allow_html=True)
st.sidebar.markdown(f'<div style="font-size: 0.75rem; color: #718096; margin-left: 28px; margin-top: -6px; word-break: break-all;">{config_path}</div>', unsafe_allow_html=True)

# 保留侧边栏的快速初始化入口（用于后续版本更新）
from src.config import Config
from src.database.connection import DatabaseManager
from src.database.version import VersionManager

logger = logging.getLogger("silent_guard_ui")
try:
    config = Config()
    db = DatabaseManager(config)
    version_mgr = VersionManager(db)
    status = version_mgr.check_schema_status(logger)

    # 显示数据库版本信息
    st.sidebar.markdown(f'<div class="info-item" style="margin-top: 12px;"><span class="info-icon">📦</span><span>数据库版本</span></div>', unsafe_allow_html=True)
    st.sidebar.markdown(f'<div style="font-size: 0.8rem; color: #718096; margin-left: 28px; margin-top: -6px;">v{status.get("current_version", "1.0.0")}</div>', unsafe_allow_html=True)

    # 如果需要更新，显示警告
    if status['needs_update']:
        st.sidebar.markdown("---")
        st.sidebar.warning("⚠️ 数据库需要更新")
        if st.sidebar.button("🚀 一键更新", type="primary", use_container_width=True):
            with st.spinner("⏳ 正在更新数据库..."):
                result = version_mgr.initialize_or_update_schema(logger)
                if result['success']:
                    st.sidebar.success(f"✅ {result['message']}")
                    time.sleep(1)
                    st.rerun()
                else:
                    st.sidebar.error(f"❌ {result['message']}")
except Exception as e:
    st.sidebar.error(f"版本检测异常: {e}")

# ============================================
# 主程序: 渲染对应页面
# ============================================

# 从 session_state 获取当前选中的页面
current_page = st.session_state.get("main_navigation", "📁 目录管理")

if current_page == "📁 目录管理":
    render_directory_management()
elif current_page == "🎛️ 扫描控制台":
    render_scan_console()
elif current_page == "⚠️ 异常看板":
    render_anomaly_dashboard()
elif current_page == "📊 系统报告":
    render_system_report()
