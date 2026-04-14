#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
src/ui/helpers.py - UI 辅助函数

提供页面组件需要共享的工具函数,避免循环导入
"""

import os
import sys
import logging
import subprocess
from pathlib import Path
from typing import List

import streamlit as st
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import QueuePool


# ============================================
# 配置与数据库连接
# ============================================

@st.cache_resource
def load_config():
    """加载配置文件 (缓存)"""
    config_path = Path(__file__).parent.parent.parent / "config.yaml"
    if not config_path.exists():
        st.error("配置文件 config.yaml 不存在,请先创建配置文件")
        st.stop()

    import yaml
    with open(config_path, 'r', encoding='utf-8') as f:
        return yaml.safe_load(f)


@st.cache_resource
def get_db_engine():
    """获取数据库连接引擎 (缓存,避免重复创建)"""
    config = load_config()
    db_uri = config.get("database", {}).get("uri", "mysql+pymysql://root:password@localhost:3306/silent_guard")

    return create_engine(
        db_uri,
        poolclass=QueuePool,
        pool_size=5,
        max_overflow=10,
        pool_timeout=30,
        pool_recycle=3600,
        echo=False
    )


def get_db_session():
    """获取独立的数据库会话 (每次调用创建新 Session)"""
    engine = get_db_engine()
    SessionFactory = sessionmaker(bind=engine)
    return SessionFactory()


# ============================================
# CLI 通信
# ============================================

def run_cli_command(command: List[str]):
    """
    异步执行 CLI 命令,实时捕获并显示日志流

    改进:
    - 日志存储在 session_state 中,切换页面不丢失
    - 执行完毕后显示统计摘要
    - 完整日志可折叠查看

    参数:
        command: 命令与参数列表
    """
    python_exe = sys.executable
    cli_script = Path(__file__).parent.parent.parent / "db_silent_guard.py"
    full_command = [python_exe, str(cli_script)] + command

    st.info(f"执行命令: `{' '.join(full_command)}`")

    try:
        env = os.environ.copy()
        env['PYTHONIOENCODING'] = 'utf-8'

        process = subprocess.Popen(
            full_command,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding='utf-8',
            errors='replace',
            bufsize=1,
            env=env
        )

        log_lines = []
        error_count = 0
        warning_count = 0
        info_count = 0

        with st.spinner('⏳ 命令执行中...'):
            while True:
                line = process.stdout.readline()
                if not line and process.poll() is not None:
                    break

                if line:
                    line = line.strip()
                    log_lines.append(line)

                    # 统计日志级别
                    if "[ERROR]" in line or "[FATAL]" in line:
                        error_count += 1
                    elif "[WARN]" in line or "[CORRUPT]" in line or "[MISSING]" in line:
                        warning_count += 1
                    elif "[INFO]" in line or "[SYNC]" in line or "[VERIFY]" in line:
                        info_count += 1

                    # 更新 session_state (保留最近 200 条)
                    st.session_state.current_logs = log_lines[-200:]

        return_code = process.wait()

        # 显示执行结果摘要
        st.markdown("---")
        col1, col2, col3, col4 = st.columns(4)
        col1.metric("📄 总日志条数", len(log_lines))
        col2.metric("ℹ️ 信息", info_count)
        col3.metric("⚠️ 警告", warning_count)
        col4.metric("❌ 错误", error_count)

        if return_code == 0:
            st.success("✅ 命令执行成功")
        elif return_code == 1:
            st.warning("⚠️ 命令被用户中断")
        else:
            st.error(f"❌ 命令执行失败 (退出码: {return_code})")

        # 完整日志折叠面板
        if log_lines:
            with st.expander("📜 查看完整日志 (点击展开)", expanded=False):
                st.download_button(
                    label="💾 下载完整日志",
                    data="\n".join(log_lines),
                    file_name=f"silent_guard_log_{command[0]}.txt",
                    mime="text/plain",
                    use_container_width=True
                )
                st.code("\n".join(log_lines), language="log")

        return return_code

    except Exception as e:
        st.error(f"❌ 执行异常: {e}")
        return -1
