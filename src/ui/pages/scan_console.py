#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
src/ui/pages/scan_console.py - 扫描控制台页面

功能:
1. 触发文件同步、增量校验或全量检查
2. 实时显示进度日志
3. 简化按钮布局 (3+2 布局)
"""

import socket
import streamlit as st
from sqlalchemy import text


def render_scan_console():
    """渲染扫描控制台页面 - 优化版:简化按钮布局"""
    from src.ui.helpers import get_db_session, run_cli_command

    st.title("🎛️ 扫描控制台")
    st.markdown("触发文件同步、增量校验或全量检查,实时查看进度日志。")

    current_hostname = socket.gethostname()

    session = get_db_session()
    try:
        active_dirs = session.execute(
            text("""
                SELECT dir_path FROM monitored_dirs
                WHERE is_active = 1 AND machine_hostname = :hostname
            """),
            {"hostname": current_hostname}
        ).fetchall()
        active_dir_paths = [d.dir_path for d in active_dirs]
    finally:
        session.close()

    if not active_dir_paths:
        st.warning("⚠️ 没有已启用的监控目录,请先在「目录管理」页面添加并启用目录")
        return

    st.info(f"当前已启用 {len(active_dir_paths)} 个监控目录")

    # 初始化 session_state
    if "scanning" not in st.session_state:
        st.session_state.scanning = False
    if "current_logs" not in st.session_state:
        st.session_state.current_logs = []

    # 主操作区 - 3个互斥按钮
    st.markdown("### 🚀 主操作")
    
    col1, col2, col3 = st.columns(3)

    with col1:
        sync_clicked = st.button("🔄 同步文件", use_container_width=True,
                                disabled=st.session_state.get("scanning", False),
                                type="primary",
                                help="扫描文件系统,更新数据库元数据")

    with col2:
        verify_clicked = st.button("🔍 校验完整性", use_container_width=True,
                                  disabled=st.session_state.get("scanning", False),
                                  type="primary",
                                  help="仅校验 Pending/Modified 状态的文件")

    with col3:
        fullcheck_clicked = st.button("🚀 全量检查", use_container_width=True,
                                     disabled=st.session_state.get("scanning", False),
                                     type="primary",
                                     help="校验所有文件,忽略审核状态")

    # 高级选项
    st.markdown("### ⚙️ 高级选项")
    col_adv1, col_adv2 = st.columns(2)
    
    with col_adv1:
        smart_scan_clicked = st.button("⚡ 智能扫描 (同步+校验)", use_container_width=True,
                                      disabled=st.session_state.get("scanning", False),
                                      help="先同步元数据,再校验完整性")
    
    with col_adv2:
        stop_clicked = st.button("⏹️ 停止当前任务", use_container_width=True,
                                disabled=not st.session_state.get("scanning", False),
                                type="secondary")

    # 限制参数
    limit = st.number_input("限制处理文件数 (0=无限制)", min_value=0, value=0, step=100)

    # 处理按钮点击 (日志显示已集成到 run_cli_command 中)
    if sync_clicked and not st.session_state.scanning:
        st.session_state.scanning = True
        command = ["sync"]
        for dir_path in active_dir_paths:
            command.extend(["--dir", dir_path])
        run_cli_command(command)
        st.session_state.scanning = False
        st.rerun()

    elif verify_clicked and not st.session_state.scanning:
        st.session_state.scanning = True
        command = ["verify"]
        # 修复: 始终传递 --limit 参数，0 表示无限制
        command.extend(["--limit", str(limit)])
        for dir_path in active_dir_paths:
            command.extend(["--dir", dir_path])
        run_cli_command(command)
        st.session_state.scanning = False
        st.rerun()

    elif fullcheck_clicked and not st.session_state.scanning:
        st.session_state.scanning = True
        command = ["full-check"]
        # 修复: 始终传递 --limit 参数，0 表示无限制
        command.extend(["--limit", str(limit)])
        for dir_path in active_dir_paths:
            command.extend(["--dir", dir_path])
        run_cli_command(command)
        st.session_state.scanning = False
        st.rerun()

    elif smart_scan_clicked and not st.session_state.scanning:
        st.session_state.scanning = True
        command = ["scan"]
        # 修复: 始终传递 --limit 参数，0 表示无限制
        command.extend(["--limit", str(limit)])
        for dir_path in active_dir_paths:
            command.extend(["--dir", dir_path])
        run_cli_command(command)
        st.session_state.scanning = False
        st.rerun()

    elif stop_clicked:
        st.warning("⚠️ 强制停止功能需要在 CLI 引擎中实现进程管理")
        st.info("提示: CLI 引擎已实现 SIGINT/SIGTERM 信号处理,可通过中断子进程实现停止")

    # 显示最近日志 (切换页面不丢失)
    if st.session_state.current_logs:
        st.markdown("---")
        st.markdown("### 📋 最近日志")
        
        # 固定高度容器,显示最近 30 条
        recent_logs = st.session_state.current_logs[-30:]
        log_text = "\n".join(recent_logs)
        st.code(log_text, language="log")
        
        # 完整日志折叠面板
        if len(st.session_state.current_logs) > 30:
            with st.expander("📜 查看完整日志", expanded=False):
                st.code("\n".join(st.session_state.current_logs), language="log")
