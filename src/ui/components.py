#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
src/ui/components.py - UI 组件库

包含优化后的 UI 组件:
1. 行内操作表格
2. 批量操作区
3. 操作反馈通知
4. 确认对话框
"""

import logging
from typing import List, Optional, Callable
from datetime import datetime

import pandas as pd
import streamlit as st
from sqlalchemy import text

logger = logging.getLogger("silent_guard_ui_components")


def show_operation_message(message: str, msg_type: str = "info"):
    """
    显示操作通知消息
    
    参数:
        message: 消息内容
        msg_type: 消息类型 (success, error, warning, info)
    """
    if message:
        if msg_type == "success":
            st.success(message)
        elif msg_type == "error":
            st.error(message)
        elif msg_type == "warning":
            st.warning(message)
        else:
            st.info(message)


def confirm_dialog(title: str, message: str, confirm_text: str = "确认", cancel_text: str = "取消") -> bool:
    """
    显示确认对话框
    
    参数:
        title: 对话框标题
        message: 确认消息
        confirm_text: 确认按钮文字
        cancel_text: 取消按钮文字
    
    返回:
        bool: 用户是否点击确认
    """
    with st.form(f"dialog_{title.replace(' ', '_')}"):
        st.warning(message)
        col1, col2 = st.columns(2)
        with col1:
            confirmed = st.form_submit_button(f"✅ {confirm_text}", type="primary")
        with col2:
            cancelled = st.form_submit_button(f"❌ {cancel_text}")
        
        if confirmed:
            return True
        return False


def batch_operation_zone(
    selected_count: int,
    on_confirm: Optional[Callable] = None,
    on_ignore: Optional[Callable] = None,
    on_export: Optional[Callable] = None,
    confirm_label: str = "批量确认",
    ignore_label: str = "批量忽略",
    export_label: str = "导出CSV"
):
    """
    渲染批量操作区
    
    参数:
        selected_count: 已选择的项目数量
        on_confirm: 确认操作回调函数
        on_ignore: 忽略操作回调函数
        on_export: 导出操作回调函数
        confirm_label: 确认按钮文字
        ignore_label: 忽略按钮文字
        export_label: 导出按钮文字
    """
    st.markdown("---")
    st.markdown("### ⚙️ 批量操作")
    
    if selected_count > 0:
        st.info(f"已选择 **{selected_count}** 项")
        
        col_btn1, col_btn2, col_btn3 = st.columns(3)
        
        with col_btn1:
            if st.button(f"✅ {confirm_label} ({selected_count})", use_container_width=True, type="primary"):
                if confirm_dialog(
                    "确认操作",
                    f"确认将 {selected_count} 个项目标记为已确认?",
                    "确认",
                    "取消"
                ):
                    if on_confirm:
                        on_confirm()
        
        with col_btn2:
            if st.button(f"🚫 {ignore_label} ({selected_count})", use_container_width=True):
                if confirm_dialog(
                    "忽略操作",
                    f"确认将 {selected_count} 个项目标记为忽略?",
                    "确认",
                    "取消"
                ):
                    if on_ignore:
                        on_ignore()
        
        with col_btn3:
            if st.button(f"📤 {export_label}", use_container_width=True):
                if on_export:
                    on_export()
    else:
        st.info("☝️ 请勾选要批量操作的项目")
        
        if st.button(f"📤 {export_label}", use_container_width=True):
            if on_export:
                on_export()


def update_file_review_status(
    session,
    file_ids: List[int],
    review_status: int,
    event_type: str
) -> tuple[bool, str]:
    """
    更新文件审核状态并写入审计日志
    
    参数:
        session: 数据库会话
        file_ids: 文件 ID 列表
        review_status: 审核状态 (1=已确认, 2=已忽略)
        event_type: 审计事件类型 (REVIEWED, IGNORED)
    
    返回:
        (success: bool, message: str)
    """
    try:
        if not file_ids:
            return False, "未选择文件"
        
        # 批量更新
        session.execute(
            text("""
                UPDATE file_integrity
                SET review_status = :status, reviewed_at = NOW()
                WHERE id IN :ids
            """),
            {"status": review_status, "ids": tuple(file_ids)}
        )
        
        # 写入审计日志
        for fid in file_ids:
            session.execute(
                text("""
                    INSERT INTO integrity_audit_log (file_id, event_type, old_hash, new_hash)
                    VALUES (:file_id, :event, NULL, NULL)
                """),
                {"file_id": fid, "event": event_type}
            )
        
        session.commit()
        
        action_text = "已确认" if review_status == 1 else "已忽略"
        return True, f"✅ {action_text} {len(file_ids)} 个文件"
        
    except Exception as e:
        session.rollback()
        logger.error(f"更新审核状态失败: {e}")
        return False, f"操作失败: {str(e)}"
