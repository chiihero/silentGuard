#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
src/ui/pages/system_report.py - 系统运行状态报告页面

功能:
1. 显示文件完整性监测系统整体状态
2. 调用 CLI 生成报告并可视化
3. 状态分解图表
"""

import subprocess
from pathlib import Path

import pandas as pd
import streamlit as st


def render_system_report():
    """渲染系统报告页面"""
    st.title("📊 系统运行状态报告")
    st.markdown("显示当前文件完整性监测系统的整体状态。")

    if st.button("🔄 刷新报告"):
        st.rerun()

    python_exe = "python"
    cli_script = Path(__file__).parent.parent.parent.parent / "db_silent_guard.py"

    try:
        result = subprocess.run(
            [python_exe, str(cli_script), "report"],
            capture_output=True,
            text=True,
            encoding='utf-8',
            errors='replace',
            timeout=30
        )

        if result.returncode == 0:
            import json

            stdout_lines = result.stdout.strip().split('\n')
            json_str = None

            for line in stdout_lines:
                line = line.strip()
                if line.startswith('{') and line.endswith('}'):
                    try:
                        json.loads(line)
                        json_str = line
                        break
                    except json.JSONDecodeError:
                        continue

            if not json_str:
                full_output = result.stdout.strip()
                start_idx = full_output.find('{')
                end_idx = full_output.rfind('}')
                if start_idx != -1 and end_idx != -1 and end_idx > start_idx:
                    json_candidate = full_output[start_idx:end_idx+1]
                    try:
                        json.loads(json_candidate)
                        json_str = json_candidate
                    except json.JSONDecodeError:
                        pass

            if not json_str:
                st.error(f"报告生成失败:未找到有效的 JSON 数据")
                st.code(result.stdout)
                return

            report = json.loads(json_str)

            col1, col2, col3, col4 = st.columns(4)

            with col1:
                st.metric("总文件数", report.get("total_files", 0))

            with col2:
                st.metric("已验证", report.get("status_breakdown", {}).get("verified", 0))

            with col3:
                st.metric("损坏/丢失",
                         report.get("status_breakdown", {}).get("corrupted", 0) +
                         report.get("status_breakdown", {}).get("missing", 0))

            with col4:
                st.metric("待审核", report.get("pending_review", 0))

            st.markdown("---")

            st.markdown("### 状态分解")
            status_data = {
                "状态": ["待处理", "已验证", "损坏", "丢失", "错误", "已修改"],
                "数量": [
                    report.get("status_breakdown", {}).get("pending", 0),
                    report.get("status_breakdown", {}).get("verified", 0),
                    report.get("status_breakdown", {}).get("corrupted", 0),
                    report.get("status_breakdown", {}).get("missing", 0),
                    report.get("status_breakdown", {}).get("error", 0),
                    report.get("status_breakdown", {}).get("modified", 0)
                ]
            }
            status_df = pd.DataFrame(status_data)
            st.bar_chart(status_df.set_index("状态"))

            st.markdown("---")

            with st.expander("查看原始 JSON 报告"):
                st.json(report)

            st.markdown("### 最近 24 小时")
            st.info(f"审计事件数: **{report.get('recent_events_24h', 0)}**")

        else:
            st.error(f"生成报告失败 (退出码: {result.returncode})")
            st.code(result.stderr)

    except subprocess.TimeoutExpired:
        st.error("报告生成超时")
    except Exception as e:
        st.error(f"报告生成异常: {e}")
