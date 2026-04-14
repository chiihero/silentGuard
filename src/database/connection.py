#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
connection.py - 数据库连接管理模块

功能:
- 数据库连接池管理
- 事务会话管理
- 监控目录查询 (按主机名过滤)
"""

import logging
from pathlib import Path
from typing import List, Optional, Dict, Any
from contextlib import contextmanager

from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker, Session
from sqlalchemy.pool import QueuePool

from src.config import Config
from src.utils.machine import get_machine_hostname


class DatabaseManager:
    """数据库连接管理器，支持连接池与事务隔离"""

    def __init__(self, config: Config):
        self.config = config
        self.engine = create_engine(
            config.db_uri,
            poolclass=QueuePool,
            pool_size=config.pool_size,
            max_overflow=config.max_overflow,
            pool_timeout=config.pool_timeout,
            pool_recycle=config.pool_recycle,
            echo=False,
            pool_pre_ping=True  # 连接前检测有效性
        )
        self.SessionFactory = sessionmaker(bind=self.engine)

    @contextmanager
    def get_session(self) -> Session:
        """获取数据库会话 (上下文管理器，自动提交/回滚)"""
        session = self.SessionFactory()
        try:
            yield session
            session.commit()
        except Exception:
            session.rollback()
            raise
        finally:
            session.close()

    def get_machine_hostname(self) -> str:
        """
        获取当前电脑的主机名 (用于多电脑数据隔离)
        
        返回:
            当前电脑的 Windows 主机名
        """
        return get_machine_hostname()

    def get_active_dirs(self, logger: logging.Logger) -> List[str]:
        """
        从数据库获取当前电脑已启用的监控目录 (自动按主机名过滤)

        返回:
            已启用的监控目录路径列表（仅限本机）
        """
        hostname = self.get_machine_hostname()
        try:
            with self.get_session() as session:
                result = session.execute(
                    text("""
                        SELECT dir_path FROM monitored_dirs
                        WHERE is_active = 1 AND machine_hostname = :hostname
                        ORDER BY id
                    """),
                    {"hostname": hostname}
                ).fetchall()
                dirs = [row.dir_path for row in result]

                if dirs:
                    logger.info(f"[DB] 从数据库加载 {len(dirs)} 个监控目录 (电脑: {hostname})")
                else:
                    logger.warning(f"[DB] 数据库中无已启用的监控目录 (电脑: {hostname})，请在 Web 界面添加")

                return dirs
        except Exception as e:
            logger.error(f"[DB] 获取监控目录失败: {e}")
            return []

    def get_active_dir_ids(self, logger: logging.Logger) -> List[int]:
        """
        从数据库获取当前电脑已启用的监控目录 ID 列表 (自动按主机名过滤)

        返回:
            已启用的监控目录 ID 列表（仅限本机）
        """
        hostname = self.get_machine_hostname()
        try:
            with self.get_session() as session:
                result = session.execute(
                    text("""
                        SELECT id FROM monitored_dirs
                        WHERE is_active = 1 AND machine_hostname = :hostname
                        ORDER BY id
                    """),
                    {"hostname": hostname}
                ).fetchall()
                dir_ids = [row.id for row in result]

                if dir_ids:
                    logger.info(f"[DB] 从数据库加载 {len(dir_ids)} 个已启用目录 ID (电脑: {hostname})")
                else:
                    logger.warning(f"[DB] 数据库中无已启用的监控目录 ID (电脑: {hostname})")

                return dir_ids
        except Exception as e:
            logger.error(f"[DB] 获取已启用目录 ID 失败: {e}")
            return []

    def get_dir_id_by_path(self, dir_path: str, hostname: str) -> Optional[int]:
        """
        根据目录路径和主机名查询目录 ID

        返回:
            目录 ID，如果不存在返回 None
        """
        try:
            with self.get_session() as session:
                result = session.execute(
                    text("""
                        SELECT id FROM monitored_dirs
                        WHERE dir_path = :path AND machine_hostname = :hostname
                        LIMIT 1
                    """),
                    {"path": dir_path, "hostname": hostname}
                ).fetchone()
                return result.id if result else None
        except Exception as e:
            logging.getLogger("silent_guard").error(f"[DB] 查询目录 ID 失败: {e}")
            return None
