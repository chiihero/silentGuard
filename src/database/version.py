#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
version.py - 数据库版本管理模块

功能:
- 数据库 schema 版本检测
- 完整初始化 (执行 sql/init.sql)
- 增量迁移 (执行 sql/migrations/*.sql)
- 智能判断并自动升级
"""

import logging
from pathlib import Path
from typing import Optional, Dict, Any, List

from sqlalchemy import text

from src.database.connection import DatabaseManager


# 当前代码期望的版本
TARGET_VERSION = "1.0.0"


class VersionManager:
    """数据库版本管理器"""

    def __init__(self, db: DatabaseManager):
        self.db = db

    def get_current_version(self, logger: logging.Logger) -> Optional[str]:
        """
        获取当前数据库 schema 版本号

        返回:
            版本号字符串 (如 '1.0.0')，如果版本表不存在或为空则返回 None
        """
        try:
            with self.db.get_session() as session:
                result = session.execute(
                    text("""
                        SELECT version FROM schema_version
                        ORDER BY id DESC
                        LIMIT 1
                    """)
                ).fetchone()

                if result:
                    version = result.version
                    logger.info(f"[DB] 当前数据库版本: {version}")
                    return version
                else:
                    logger.warning("[DB] 版本表存在但无记录")
                    return None
        except Exception as e:
            logger.debug(f"[DB] 查询版本失败: {e}")
            return None

    def check_schema_status(self, logger: logging.Logger) -> Dict[str, Any]:
        """
        检查数据库 schema 状态

        返回:
            {
                'initialized': bool,  # 数据库是否已初始化
                'current_version': str|None,  # 当前版本
                'target_version': str,  # 目标版本
                'needs_update': bool,  # 是否需要更新
                'missing_tables': List[str],  # 缺失的表
                'status': str  # 状态描述
            }
        """
        result = {
            'initialized': False,
            'current_version': None,
            'target_version': TARGET_VERSION,
            'needs_update': False,
            'missing_tables': [],
            'status': ''
        }

        try:
            with self.db.get_session() as session:
                # 检查核心表是否存在
                required_tables = ['file_integrity', 'integrity_audit_log', 'monitored_dirs', 'schema_version']
                existing_tables = session.execute(
                    text("""
                        SELECT TABLE_NAME
                        FROM INFORMATION_SCHEMA.TABLES
                        WHERE TABLE_SCHEMA = DATABASE()
                    """)
                ).fetchall()

                existing_table_names = [row.TABLE_NAME for row in existing_tables]
                missing_tables = [t for t in required_tables if t not in existing_table_names]

                result['missing_tables'] = missing_tables

                if missing_tables:
                    result['status'] = f"缺失表: {', '.join(missing_tables)}"
                    return result

                # 获取当前版本
                current_version = self.get_current_version(logger)
                result['current_version'] = current_version
                result['initialized'] = True

                if current_version is None:
                    result['status'] = "数据库已初始化但无版本记录"
                    result['needs_update'] = True
                elif current_version != TARGET_VERSION:
                    result['status'] = f"版本过旧: {current_version} -> {TARGET_VERSION}"
                    result['needs_update'] = True
                else:
                    result['status'] = "数据库 schema 已是最新"

                return result

        except Exception as e:
            result['status'] = f"检查失败: {e}"
            return result

    def _parse_sql_file(self, sql_script: str) -> List[str]:
        """
        解析 SQL 文件内容，分割成可执行的语句列表
        
        处理逻辑:
        - 跳过注释和空行
        - 正确处理 DELIMITER 语句 (用于存储过程)
        - 按分号分割，但尊重 DELIMITER 的自定义分隔符
        
        参数:
            sql_script: SQL 文件完整内容
        返回:
            可执行的 SQL 语句列表
        """
        statements = []
        current_stmt = []
        delimiter = ';'  # 默认分隔符
        
        for line in sql_script.split('\n'):
            line_stripped = line.strip()
            
            # 跳过注释和空行
            if not line_stripped or line_stripped.startswith('--'):
                continue
            
            # 处理 DELIMITER 语句
            if line_stripped.upper().startswith('DELIMITER '):
                # 如果当前有累积的语句，先执行
                if current_stmt:
                    full_stmt = ' '.join(current_stmt).strip()
                    if full_stmt:
                        statements.append(full_stmt)
                    current_stmt = []
                
                # 更新分隔符
                delimiter = line_stripped.split(None, 1)[1] if len(line_stripped.split()) > 1 else ';'
                continue
            
            # 累积语句
            current_stmt.append(line_stripped)
            
            # 检查是否到达分隔符
            if line_stripped.endswith(delimiter):
                # 移除分隔符并添加
                full_stmt = ' '.join(current_stmt)
                if delimiter != ';':
                    # 自定义分隔符（如 $$），保留完整语句
                    statements.append(full_stmt)
                else:
                    # 标准分号，移除末尾分号
                    statements.append(full_stmt.rstrip(';').strip())
                current_stmt = []
        
        # 添加最后一条语句（如果有）
        if current_stmt:
            full_stmt = ' '.join(current_stmt).strip()
            if full_stmt:
                statements.append(full_stmt)
        
        return statements

    def initialize_schema(self, logger: logging.Logger) -> bool:
        """
        完整初始化数据库架构 (执行 sql/init.sql)
        
        用途:
        - 首次部署时创建所有表和索引
        - 幂等设计，可重复执行
        
        返回:
            是否成功
        """
        schema_path = Path(__file__).parent.parent.parent / "sql" / "init.sql"
        
        if not schema_path.exists():
            logger.error(f"[DB] 初始化文件不存在: {schema_path}")
            return False
        
        logger.info(f"[DB] 开始完整初始化数据库架构...")
        
        try:
            with open(schema_path, 'r', encoding='utf-8') as f:
                sql_script = f.read()
            
            statements = self._parse_sql_file(sql_script)
            
            with self.db.engine.connect() as conn:
                for stmt in statements:
                    try:
                        conn.execute(text(stmt))
                    except Exception as e:
                        # 幂等性处理: 忽略已存在/不存在的错误
                        error_str = str(e).lower()
                        if 'exists' in error_str or 'doesn\'t exist' in error_str or 'duplicate' in error_str:
                            logger.debug(f"[DB] SQL 跳过 (预期): {e}")
                        else:
                            logger.warning(f"[DB] SQL 执行警告: {e}")
                
                conn.commit()
            
            logger.info(f"[DB] 数据库完整初始化成功")
            return True
            
        except Exception as e:
            logger.error(f"[DB] 数据库初始化失败: {e}")
            return False

    def update_schema(self, logger: logging.Logger, migration_file: str) -> bool:
        """
        增量更新数据库架构 (执行迁移脚本)
        
        用途:
        - 版本升级时执行
        - 幂等设计，可重复执行
        
        参数:
            migration_file: 迁移 SQL 文件路径
        返回:
            是否成功
        """
        if not Path(migration_file).exists():
            logger.error(f"[DB] 迁移文件不存在: {migration_file}")
            return False
        
        logger.info(f"[DB] 开始应用迁移: {migration_file}")
        
        try:
            with open(migration_file, 'r', encoding='utf-8') as f:
                sql_script = f.read()
            
            statements = self._parse_sql_file(sql_script)
            
            with self.db.engine.connect() as conn:
                for stmt in statements:
                    try:
                        conn.execute(text(stmt))
                    except Exception as e:
                        # 幂等性处理
                        error_str = str(e).lower()
                        if 'exists' in error_str or 'doesn\'t exist' in error_str or 'duplicate' in error_str:
                            logger.debug(f"[DB] SQL 跳过 (预期): {e}")
                        else:
                            logger.warning(f"[DB] SQL 执行警告: {e}")
                
                conn.commit()
            
            logger.info(f"[DB] 迁移应用成功")
            return True
            
        except Exception as e:
            logger.error(f"[DB] 迁移应用失败: {e}")
            return False

    def initialize_or_update_schema(self, logger: logging.Logger) -> Dict[str, Any]:
        """
        智能检测并自动初始化或更新数据库 schema
        
        流程:
        1. 检测当前 schema 状态
        2. 如果未初始化 -> 调用 initialize_schema()
        3. 如果版本过旧 -> 调用 update_schema()
        4. 如果已是最新 -> 跳过
        
        返回:
            {
                'success': bool,
                'action': str,  # 'initialized' | 'updated' | 'already_latest' | 'failed'
                'message': str,
                'old_version': str|None,
                'new_version': str|None
            }
        """
        result = {
            'success': False,
            'action': 'failed',
            'message': '',
            'old_version': None,
            'new_version': None
        }

        # 步骤 1: 检查当前状态
        status = self.check_schema_status(logger)
        result['old_version'] = status['current_version']

        if not status['initialized'] or status['missing_tables']:
            # 场景 A: 数据库未初始化或缺失表 -> 完整初始化
            logger.info("[DB] 检测到数据库未初始化，开始完整初始化...")
            
            if self.initialize_schema(logger):
                result['success'] = True
                result['action'] = 'initialized'
                result['new_version'] = TARGET_VERSION
                result['message'] = f"数据库完整初始化完成 (版本 {TARGET_VERSION})"
                logger.info(f"[DB] {result['message']}")
            else:
                result['message'] = "数据库初始化失败"
                logger.error(f"[DB] {result['message']}")

        elif status['needs_update']:
            # 场景 B: 数据库需要更新 -> 增量迁移
            logger.info(f"[DB] 检测到 schema 需要更新: {status['status']}")
            
            # 查找对应的迁移文件
            current_ver = status['current_version'] or '1.0.0'
            migration_file = Path(__file__).parent.parent.parent / "sql" / "migrations" / f"v{current_ver}_to_v{TARGET_VERSION}.sql"
            
            if migration_file.exists():
                if self.update_schema(logger, str(migration_file)):
                    result['success'] = True
                    result['action'] = 'updated'
                    result['new_version'] = TARGET_VERSION
                    result['message'] = f"数据库已更新到版本 {TARGET_VERSION}"
                    logger.info(f"[DB] {result['message']}")
                else:
                    result['message'] = "数据库更新失败"
                    logger.error(f"[DB] {result['message']}")
            else:
                result['message'] = f"未找到迁移文件: v{current_ver}_to_v{TARGET_VERSION}.sql"
                logger.error(f"[DB] {result['message']}")

        else:
            # 场景 C: 已是最新版本
            result['success'] = True
            result['action'] = 'already_latest'
            result['new_version'] = status['current_version']
            result['message'] = status['status']
            logger.info(f"[DB] {result['message']}")

        return result
