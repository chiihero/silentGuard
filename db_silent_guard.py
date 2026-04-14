#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
db_silent_guard.py - 文件完整性监测系统 CLI 入口

这是一个薄封装文件，所有实际逻辑已迁移到 src/ 包中。
此文件仅用于保持向后兼容性，允许直接执行:
    python db_silent_guard.py <command>

新功能开发应直接使用:
    python -m src.cli.main <command>
"""

import sys
from pathlib import Path

# 确保项目根目录在 Python 路径中
project_root = Path(__file__).parent
if str(project_root) not in sys.path:
    sys.path.insert(0, str(project_root))

# 导入并调用实际的 main 函数
from src.cli.main import main

if __name__ == "__main__":
    main()
