#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
src/ui/pages/__init__.py - 页面组件包

导出所有页面渲染函数,供 app.py 调用
"""

from .directory_management import render_directory_management
from .scan_console import render_scan_console
from .anomaly_dashboard import render_anomaly_dashboard
from .system_report import render_system_report
from .onboarding import render_onboarding

__all__ = [
    "render_directory_management",
    "render_scan_console",
    "render_anomaly_dashboard",
    "render_system_report",
    "render_onboarding"
]
