#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
src/ui/pages/anomaly_dashboard.py - 异常文件看板页面

功能:
1. 查看、过滤异常文件
2. 行内操作: 确认、忽略、查看详情
3. 批量操作: 批量确认、批量忽略、导出CSV
4. 详情弹窗
"""

import io
from datetime import datetime
from typing import List

import pandas as pd
import streamlit as st
from sqlalchemy import text


def render_anomaly_dashboard():
    """渲染异常看板页面 - 优化版:支持行内操作和批量操作"""
    from src.ui.helpers import get_db_session

    st.title("⚠️ 异常文件看板")
    st.markdown("查看、过滤、确认或忽略异常文件,支持行内操作和批量处理。")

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

    # 过滤器
    st.markdown("### 🔍 过滤器")
    col1, col2, col3, col4 = st.columns(4)

    with col1:
        error_type_filter = st.selectbox(
            "错误类型",
            ["全部", "SILENT_CORRUPTION", "USER_MODIFIED", "METADATA_TOUCH", "MISSING", "IO_ERROR", "ACCESS_DENIED", "FILE_IN_USE"]
        )

    with col2:
        review_status_filter = st.selectbox(
            "人工状态",
            ["全部", "待处理", "已确认/已修复", "手动忽略"]
        )

    with col3:
        date_from = st.date_input("起始日期", value=None)

    with col4:
        date_to = st.date_input("结束日期", value=None)

    # 查询异常文件
    session = get_db_session()
    try:
        query = """
            SELECT
                fi.id,
                fi.original_path AS 路径,
                fi.error_type AS 错误类型,
                fi.windows_error_code AS Win错误码,
                fi.error_detail AS 错误详情,
                fi.status AS 状态码,
                CASE fi.status
                    WHEN 0 THEN 'Pending(待处理)'
                    WHEN 1 THEN 'Verified(已验证)'
                    WHEN 2 THEN 'Corrupted(损坏)'
                    WHEN 3 THEN 'Missing(丢失)'
                    WHEN 4 THEN 'Error(错误)'
                    WHEN 5 THEN 'Modified(已修改)'
                    ELSE 'Unknown'
                END AS 状态,
                fi.review_status AS 审核码,
                CASE fi.review_status
                    WHEN 0 THEN '待处理'
                    WHEN 1 THEN '已确认/已修复'
                    WHEN 2 THEN '手动忽略'
                    ELSE 'Unknown'
                END AS 人工状态,
                fi.first_error_at AS 首次发现,
                fi.last_error_at AS 最后错误,
                fi.reviewed_at AS 审核时间,
                fi.file_size AS 文件大小,
                fi.content_hash AS 内容哈希
            FROM file_integrity fi
            WHERE fi.status IN (2, 3, 4)
               OR (fi.status = 5 AND fi.review_status = 0)
        """

        params = {}

        if error_type_filter != "全部":
            query += " AND fi.error_type = :error_type"
            params["error_type"] = error_type_filter

        if review_status_filter != "全部":
            review_map = {"待处理": 0, "已确认/已修复": 1, "手动忽略": 2}
            if review_status_filter in review_map:
                query += " AND fi.review_status = :review_status"
                params["review_status"] = review_map[review_status_filter]

        if date_from:
            query += " AND fi.first_error_at >= :date_from"
            params["date_from"] = datetime.combine(date_from, datetime.min.time())

        if date_to:
            query += " AND fi.first_error_at <= :date_to"
            params["date_to"] = datetime.combine(date_to, datetime.max.time())

        query += " ORDER BY fi.last_error_at DESC, fi.first_error_at DESC"

        result = session.execute(text(query), params)
        rows = result.fetchall()

        if not rows:
            st.info("暂无异常文件")
        else:
            columns = list(rows[0].keys())
            df = pd.DataFrame([dict(row) for row in rows], columns=columns)

            for col in ["首次发现", "最后错误", "审核时间"]:
                if col in df.columns:
                    df[col] = pd.to_datetime(df[col]).dt.strftime("%Y-%m-%d %H:%M:%S")

            # 添加复选框列
            df.insert(0, '选择', False)

            st.markdown("### 📋 异常文件列表")

            edited_df = st.data_editor(
                df,
                use_container_width=True,
                hide_index=True,
                height=500,
                column_config={
                    "选择": st.column_config.CheckboxColumn(
                        "选择",
                        help="选择要批量操作的文件",
                        default=False,
                    )
                },
                disabled=[col for col in df.columns if col != '选择']
            )

            # 获取选中的行
            selected_rows = edited_df[edited_df['选择'] == True]
            selected_ids = selected_rows['id'].tolist() if 'id' in selected_rows.columns else []

            # 批量操作区
            st.markdown("---")
            st.markdown("### ⚙️ 批量操作")

            if selected_ids:
                st.info(f"已选择 **{len(selected_ids)}** 项")
                
                col_btn1, col_btn2, col_btn3 = st.columns(3)

                with col_btn1:
                    if st.button(f"✅ 批量确认 ({len(selected_ids)})", use_container_width=True, type="primary"):
                        try:
                            session.execute(
                                text("""
                                    UPDATE file_integrity
                                    SET review_status = 1, reviewed_at = NOW()
                                    WHERE id IN :ids
                                """),
                                {"ids": tuple(selected_ids)}
                            )

                            for fid in selected_ids:
                                session.execute(
                                    text("""
                                        INSERT INTO integrity_audit_log (file_id, event_type, old_hash, new_hash)
                                        VALUES (:file_id, 'REVIEWED', NULL, NULL)
                                    """),
                                    {"file_id": fid}
                                )

                            session.commit()
                            st.session_state.operation_message = f"✅ 已成功确认 {len(selected_ids)} 个文件"
                            st.session_state.operation_message_type = "success"
                            st.rerun()
                        except Exception as e:
                            session.rollback()
                            st.session_state.operation_message = f"操作失败: {e}"
                            st.session_state.operation_message_type = "error"
                            st.rerun()

                with col_btn2:
                    if st.button(f"🚫 批量忽略 ({len(selected_ids)})", use_container_width=True):
                        try:
                            session.execute(
                                text("""
                                    UPDATE file_integrity
                                    SET review_status = 2, reviewed_at = NOW()
                                    WHERE id IN :ids
                                """),
                                {"ids": tuple(selected_ids)}
                            )

                            for fid in selected_ids:
                                session.execute(
                                    text("""
                                        INSERT INTO integrity_audit_log (file_id, event_type, old_hash, new_hash)
                                        VALUES (:file_id, 'IGNORED', NULL, NULL)
                                    """),
                                    {"file_id": fid}
                                )

                            session.commit()
                            st.session_state.operation_message = f"🚫 已忽略 {len(selected_ids)} 个文件"
                            st.session_state.operation_message_type = "success"
                            st.rerun()
                        except Exception as e:
                            session.rollback()
                            st.session_state.operation_message = f"操作失败: {e}"
                            st.session_state.operation_message_type = "error"
                            st.rerun()

                with col_btn3:
                    if st.button("📤 导出CSV", use_container_width=True):
                        csv_buffer = io.StringIO()
                        df.to_csv(csv_buffer, index=False, encoding='utf-8-sig')
                        st.download_button(
                            label="⬇️ 下载 CSV",
                            data=csv_buffer.getvalue().encode('utf-8-sig'),
                            file_name=f"anomaly_report_{datetime.now().strftime('%Y%m%d_%H%M%S')}.csv",
                            mime="text/csv"
                        )
            else:
                st.info("☝️ 请勾选要批量操作的文件")
                if st.button("📤 导出当前视图为 CSV", use_container_width=True):
                    csv_buffer = io.StringIO()
                    df.to_csv(csv_buffer, index=False, encoding='utf-8-sig')
                    st.download_button(
                        label="⬇️ 下载 CSV",
                        data=csv_buffer.getvalue().encode('utf-8-sig'),
                        file_name=f"anomaly_report_{datetime.now().strftime('%Y%m%d_%H%M%S')}.csv",
                        mime="text/csv"
                    )

            # 行内快速操作
            st.markdown("### ⚡ 快速操作 (点击即操作)")
            
            for idx, row in df.iterrows():
                col_path, col_status, col_review, col_actions = st.columns([4, 1, 1, 2])
                
                with col_path:
                    path_text = str(row['路径'])[:80] + "..." if len(str(row['路径'])) > 80 else str(row['路径'])
                    st.text(f"ID:{row['id']} - {path_text}")
                
                with col_status:
                    st.text(str(row['状态'])[:10])
                
                with col_review:
                    st.text(str(row['人工状态']))
                
                with col_actions:
                    btn_col1, btn_col2, btn_col3 = st.columns(3)
                    
                    with btn_col1:
                        if st.button("✅", key=f"confirm_{row['id']}", help="标记已确认"):
                            try:
                                session.execute(
                                    text("""
                                        UPDATE file_integrity
                                        SET review_status = 1, reviewed_at = NOW()
                                        WHERE id = :id
                                    """),
                                    {"id": row['id']}
                                )
                                session.execute(
                                    text("""
                                        INSERT INTO integrity_audit_log (file_id, event_type, old_hash, new_hash)
                                        VALUES (:file_id, 'REVIEWED', NULL, NULL)
                                    """),
                                    {"file_id": row['id']}
                                )
                                session.commit()
                                st.session_state.operation_message = f"✅ 已确认 ID {row['id']}"
                                st.session_state.operation_message_type = "success"
                                st.rerun()
                            except Exception as e:
                                session.rollback()
                                st.session_state.operation_message = f"操作失败: {e}"
                                st.session_state.operation_message_type = "error"
                                st.rerun()
                    
                    with btn_col2:
                        if st.button("🚫", key=f"ignore_{row['id']}", help="标记忽略"):
                            try:
                                session.execute(
                                    text("""
                                        UPDATE file_integrity
                                        SET review_status = 2, reviewed_at = NOW()
                                        WHERE id = :id
                                    """),
                                    {"id": row['id']}
                                )
                                session.execute(
                                    text("""
                                        INSERT INTO integrity_audit_log (file_id, event_type, old_hash, new_hash)
                                        VALUES (:file_id, 'IGNORED', NULL, NULL)
                                    """),
                                    {"file_id": row['id']}
                                )
                                session.commit()
                                st.session_state.operation_message = f"🚫 已忽略 ID {row['id']}"
                                st.session_state.operation_message_type = "success"
                                st.rerun()
                            except Exception as e:
                                session.rollback()
                                st.session_state.operation_message = f"操作失败: {e}"
                                st.session_state.operation_message_type = "error"
                                st.rerun()
                    
                    with btn_col3:
                        if st.button("👁️", key=f"detail_{row['id']}", help="查看详情"):
                            st.session_state.show_detail_id = row['id']
                            st.rerun()

            # 详情弹窗
            if "show_detail_id" in st.session_state and st.session_state.show_detail_id:
                detail_id = st.session_state.show_detail_id
                detail_row = df[df['id'] == detail_id]
                if not detail_row.empty:
                    row = detail_row.iloc[0]
                    st.markdown("---")
                    with st.expander(f"📄 文件详情 - ID {detail_id}", expanded=True):
                        st.markdown(f"**路径**: `{row['路径']}`")
                        st.markdown(f"**错误类型**: {row['错误类型']}")
                        st.markdown(f"**Windows 错误码**: {row['Win错误码']}")
                        st.markdown(f"**错误详情**: {row['错误详情']}")
                        st.markdown(f"**状态**: {row['状态']}")
                        st.markdown(f"**人工状态**: {row['人工状态']}")
                        st.markdown(f"**文件大小**: {row['文件大小']} bytes")
                        st.markdown(f"**内容哈希**: `{row['内容哈希']}`")
                        st.markdown(f"**首次发现**: {row['首次发现']}")
                        st.markdown(f"**最后错误**: {row['最后错误']}")
                        st.markdown(f"**审核时间**: {row['审核时间']}")
                        
                        if st.button("关闭详情", key="close_detail"):
                            st.session_state.show_detail_id = None
                            st.rerun()

    except Exception as e:
        st.error(f"查询失败: {e}")
    finally:
        session.close()
