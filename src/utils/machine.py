#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
machine.py - 机器识别模块

功能:
- 获取当前电脑的主机名
- 用于多电脑场景下的数据隔离
"""

import socket


def get_machine_hostname() -> str:
    """
    获取当前电脑的主机名 (用于多电脑数据隔离)
    
    返回:
        当前电脑的 Windows 主机名
    """
    return socket.gethostname()
