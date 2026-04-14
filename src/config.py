#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
config.py - 配置管理模块

功能:
- 从 YAML 配置文件加载配置
- 支持环境变量覆盖关键配置
- 提供类型化的配置访问
"""

import os
from typing import Any


class Config:
    """配置管理类，支持 YAML 配置文件与环境变量覆盖"""

    def __init__(self, config_path: str = "config.yaml"):
        self.config_path = config_path
        self._load_config()
        self._apply_env_overrides()

    def _load_config(self):
        """从 YAML 文件加载配置"""
        import yaml
        
        default_config = {
            "database": {
                "uri": "mysql+pymysql://root:password@localhost:3306/silent_guard",
                "pool_size": 10,
                "max_overflow": 20,
                "pool_timeout": 30,
                "pool_recycle": 3600
            },
            "scanner": {
                "max_workers": 4,
                "chunk_size": 4 * 1024 * 1024,  # 4MB
                "batch_size": 500,
                "mtime_tolerance_sec": 1.5,
                "verify_limit": 1000
            },
            "logging": {
                "level": "INFO",
                "format": "%(asctime)s [%(levelname)s] %(message)s",
                "file": "silent_guard.log"
            }
        }

        if os.path.exists(self.config_path):
            with open(self.config_path, 'r', encoding='utf-8') as f:
                user_config = yaml.safe_load(f)
                if user_config:
                    # 递归合并配置
                    self._merge_config(default_config, user_config)

        # 数据库配置
        self.db_uri = default_config["database"]["uri"]
        self.pool_size = default_config["database"]["pool_size"]
        self.max_overflow = default_config["database"]["max_overflow"]
        self.pool_timeout = default_config["database"]["pool_timeout"]
        self.pool_recycle = default_config["database"]["pool_recycle"]

        # 扫描器配置
        self.max_workers = default_config["scanner"]["max_workers"]
        self.chunk_size = default_config["scanner"]["chunk_size"]
        self.batch_size = default_config["scanner"]["batch_size"]
        self.mtime_tolerance = default_config["scanner"]["mtime_tolerance_sec"]
        self.verify_limit = default_config["scanner"]["verify_limit"]

        # 日志配置
        self.log_level = default_config["logging"]["level"]
        self.log_format = default_config["logging"]["format"]
        self.log_file = default_config["logging"]["file"]

    def _merge_config(self, base: dict, override: dict):
        """递归合并配置字典"""
        for key, value in override.items():
            if key in base and isinstance(base[key], dict) and isinstance(value, dict):
                self._merge_config(base[key], value)
            else:
                base[key] = value

    def _apply_env_overrides(self):
        """从环境变量覆盖关键配置"""
        if os.getenv("DB_URI"):
            self.db_uri = os.getenv("DB_URI")
        if os.getenv("MAX_WORKERS"):
            self.max_workers = int(os.getenv("MAX_WORKERS"))
        if os.getenv("LOG_LEVEL"):
            self.log_level = os.getenv("LOG_LEVEL")
