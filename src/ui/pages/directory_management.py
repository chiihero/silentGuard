#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
src/ui/pages/directory_management.py - 监控目录管理页面

功能:
1. 批量添加监控目录
2. 显示监控目录列表及统计信息
3. 行内操作: 启用/禁用、删除
4. 批量操作: 批量启用/禁用、批量删除、导出
"""

import os
import io
import socket
from pathlib import Path
from datetime import datetime
from typing import List

import pandas as pd
import streamlit as st
from sqlalchemy import text


def render_directory_management():
    """渲染目录管理页面 - 优化版:支持行内操作和批量操作"""
    from src.ui.helpers import get_db_session

    st.title("📁 监控目录管理")
    st.markdown("管理需要监控的目录,支持添加、删除、启用禁用操作。")

    # 操作反馈通知区
    if "operation_message" in st.session_state and st.session_state.operation_message:
        msg_type = st.session_state.get("operation_message_type", "info")
        if msg_type == "success":
            st.success(st.session_state.operation_message)
        elif msg_type == "error":
            st.error(st.session_state.operation_message)
        elif msg_type == "warning":
            st.warning(st.session_state.operation_message)
        st.session_state.operation_message = None
        st.session_state.operation_message_type = None

    current_hostname = socket.gethostname()
    st.info(f"💻 当前电脑: `{current_hostname}`")

    # 批量添加目录区
    st.markdown("### ➕ 批量添加监控目录")
    
    col_input1, col_input2 = st.columns([3, 1])
    
    with col_input1:
        dirs_text = st.text_area(
            "输入目录路径 (每行一个)",
            placeholder="D:/data/videos\nE:/photos\nF:/documents",
            height=100,
            key="batch_dirs_input"
        )
    
    with col_input2:
        st.markdown("<br>", unsafe_allow_html=True)
        if st.button("✅ 批量添加", type="primary", use_container_width=True):
            if dirs_text.strip():
                dir_list = [d.strip() for d in dirs_text.strip().split('\n') if d.strip()]
                
                session = get_db_session()
                try:
                    added = 0
                    existed = 0
                    invalid = 0
                    
                    for dir_path in dir_list:
                        if not os.path.exists(dir_path) or not os.path.isdir(dir_path):
                            invalid += 1
                            continue
                        
                        dir_path = str(Path(dir_path).resolve())
                        
                        existing = session.execute(
                            text("""
                                SELECT id FROM monitored_dirs
                                WHERE dir_path = :path AND machine_hostname = :hostname
                            """),
                            {"path": dir_path, "hostname": current_hostname}
                        ).fetchone()
                        
                        if existing:
                            existed += 1
                        else:
                            session.execute(
                                text("""
                                    INSERT INTO monitored_dirs (machine_hostname, dir_path, is_active)
                                    VALUES (:hostname, :path, 1)
                                """),
                                {"hostname": current_hostname, "path": dir_path}
                            )
                            added += 1
                    
                    session.commit()
                    
                    msg_parts = []
                    if added > 0:
                        msg_parts.append(f"✅ 成功添加 {added} 个目录")
                    if existed > 0:
                        msg_parts.append(f"⚠️ {existed} 个已存在")
                    if invalid > 0:
                        msg_parts.append(f"❌ {invalid} 个路径无效")
                    
                    st.session_state.operation_message = " | ".join(msg_parts) if msg_parts else "没有有效目录"
                    st.session_state.operation_message_type = "success" if added > 0 else "warning"
                    st.rerun()
                    
                except Exception as e:
                    session.rollback()
                    st.session_state.operation_message = f"添加失败: {e}"
                    st.session_state.operation_message_type = "error"
                    st.rerun()
                finally:
                    session.close()
            else:
                st.warning("请输入至少一个目录路径")
        
        # 选择文件夹按钮
        if st.button("📁 选择文件夹", use_container_width=True):
            try:
                import tkinter as tk
                from tkinter import filedialog
                
                root = tk.Tk()
                root.withdraw()
                root.attributes('-topmost', True)
                selected = filedialog.askdirectory()
                root.destroy()
                
                if selected:
                    st.session_state.batch_dirs_input = selected
                    st.rerun()
            except Exception as e:
                st.error(f"选择文件夹失败: {e}")

    st.markdown("---")

    # 显示监控目录列表
    st.markdown("### 📋 当前监控目录列表")

    session = get_db_session()
    try:
        dirs = session.execute(
            text("""
                SELECT id, machine_hostname, dir_path, is_active, created_at, updated_at
                FROM monitored_dirs
                WHERE machine_hostname = :hostname
                ORDER BY created_at DESC
            """),
            {"hostname": current_hostname}
        ).fetchall()

        if not dirs:
            st.info("暂无监控目录,请先添加目录")
        else:
            # 统计信息
            dir_stats = []
            for d in dirs:
                file_count = session.execute(
                    text("SELECT COUNT(*) FROM file_integrity WHERE original_path LIKE :path_pattern"),
                    {"path_pattern": f"{d.dir_path}%"}
                ).scalar()

                error_count = session.execute(
                    text("""
                        SELECT COUNT(*) FROM file_integrity
                        WHERE original_path LIKE :path_pattern AND status IN (2, 3, 4)
                    """),
                    {"path_pattern": f"{d.dir_path}%"}
                ).scalar()

                last_scan = session.execute(
                    text("""
                        SELECT MAX(last_verified_at) FROM file_integrity
                        WHERE original_path LIKE :path_pattern
                    """),
                    {"path_pattern": f"{d.dir_path}%"}
                ).scalar()

                dir_stats.append({
                    "ID": d.id,
                    "选择": False,  # 复选框列
                    "目录路径": d.dir_path,
                    "状态": "✅ 启用" if d.is_active else "❌ 禁用",
                    "文件总数": file_count,
                    "异常数量": error_count,
                    "最后扫描": last_scan.strftime("%Y-%m-%d %H:%M") if last_scan else "未扫描",
                    "添加时间": d.created_at.strftime("%Y-%m-%d %H:%M"),
                    "is_active": d.is_active  # 用于操作判断
                })

            df = pd.DataFrame(dir_stats)
            
            # 行内操作表格
            
            for idx, row in df.iterrows():
                col_path, col_status, col_files, col_errors, col_actions = st.columns([4, 1, 1, 1, 2])
                
                with col_path:
                    st.text(f"ID:{row['ID']} - {str(row['目录路径'])[:80]}")
                
                with col_status:
                    st.text(row['状态'])
                
                with col_files:
                    st.text(str(row['文件总数']))
                
                with col_errors:
                    if row['异常数量'] > 0:
                        st.error(str(row['异常数量']))
                    else:
                        st.text("0")
                
                with col_actions:
                    btn_col1, btn_col2 = st.columns(2)
                    
                    with btn_col1:
                        toggle_text = "🔄 禁用" if row['is_active'] else "🔄 启用"
                        if st.button(toggle_text, key=f"toggle_{row['ID']}"):
                            try:
                                session.execute(
                                    text("""
                                        UPDATE monitored_dirs
                                        SET is_active = CASE WHEN is_active = 1 THEN 0 ELSE 1 END
                                        WHERE id = :id AND machine_hostname = :hostname
                                    """),
                                    {"id": row['ID'], "hostname": current_hostname}
                                )
                                session.commit()
                                action = "禁用" if row['is_active'] else "启用"
                                st.session_state.operation_message = f"✅ 已{action}目录 ID {row['ID']}"
                                st.session_state.operation_message_type = "success"
                                st.rerun()
                            except Exception as e:
                                session.rollback()
                                st.session_state.operation_message = f"操作失败: {e}"
                                st.session_state.operation_message_type = "error"
                                st.rerun()
                    
                    with btn_col2:
                        if st.button("🗑️ 删除", key=f"delete_{row['ID']}"):
                            try:
                                session.execute(
                                    text("""
                                        DELETE FROM monitored_dirs
                                        WHERE id = :id AND machine_hostname = :hostname
                                    """),
                                    {"id": row['ID'], "hostname": current_hostname}
                                )
                                session.commit()
                                st.session_state.operation_message = f"🗑️ 已删除目录 ID {row['ID']}"
                                st.session_state.operation_message_type = "success"
                                st.rerun()
                            except Exception as e:
                                session.rollback()
                                st.session_state.operation_message = f"删除失败: {e}"
                                st.session_state.operation_message_type = "error"
                                st.rerun()

    except Exception as e:
        st.error(f"查询失败: {e}")
    finally:
        session.close()
