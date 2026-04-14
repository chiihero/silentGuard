#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
logging.py - 日志系统模块

功能:
- 配置结构化日志输出 (JSON Lines + 控制台)
- 提供 JSON 格式格式化器
"""

import sys
import json
import logging
from datetime import datetime
from typing import Optional


def setup_logging(config) -> logging.Logger:
    """
    配置结构化日志输出 (JSON Lines + 控制台)
    
    参数:
        config: Config 对象，包含日志配置
    
    返回:
        配置好的 Logger 实例
    """
    logger = logging.getLogger("silent_guard")
    logger.setLevel(getattr(logging, config.log_level.upper(), logging.INFO))

    # 控制台处理器 (人类可读格式)
    console_handler = logging.StreamHandler(sys.stdout)
    console_handler.setFormatter(logging.Formatter(config.log_format))
    logger.addHandler(console_handler)

    # 文件处理器 (JSON Lines 格式，便于 UI 解析)
    file_handler = logging.FileHandler(config.log_file, encoding='utf-8')
    file_handler.setFormatter(JsonFormatter())
    logger.addHandler(file_handler)

    return logger


class JsonFormatter(logging.Formatter):
    """JSON 格式日志格式化器"""
    def format(self, record: logging.LogRecord) -> str:
        log_entry = {
            "timestamp": datetime.fromtimestamp(record.created).isoformat(),
            "level": record.levelname,
            "message": record.getMessage(),
            "module": record.module,
            "function": record.funcName,
            "line": record.lineno
        }
        if record.exc_info:
            log_entry["exception"] = self.formatException(record.exc_info)
        return json.dumps(log_entry, ensure_ascii=False)
