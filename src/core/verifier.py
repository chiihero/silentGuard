#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
verifier.py - 增量校验器模块

功能:
1. 重新计算文件哈希，判定状态变更
2. 应用判定矩阵区分静默损坏、正常修改、元数据变更
3. 处理文件访问错误，记录 Windows 系统级错误码

判定矩阵:
| Hash变化 | Size/Mtime变化 | 判定结果       | status流转 | error_type          |
|:--------:|:--------------:|:---------------|:-----------|:--------------------|
|    ✅     |       ❌        | 静默损坏        | → 2        | SILENT_CORRUPTION   |
|    ✅     |       ✅        | 正常修改        | → 1        | USER_MODIFIED       |
|    ❌     |     ✅/❌       | 仅元数据变动    | → 1        | METADATA_TOUCH      |

作者: Silent Guard Team
版本: 1.0.0
"""

import os
import json
import logging
from typing import Optional
from concurrent.futures import ThreadPoolExecutor, as_completed

from sqlalchemy import text

from src.config import Config
from src.database.connection import DatabaseManager
from src.core.hasher import calculate_blake3, calculate_path_hash
from src.core.errors import classify_error


# ============================================
# 增量校验器 (Verifier)
# ============================================

class FileVerifier:
    """
    增量校验器: 重新计算文件哈希，判定状态变更

    判定矩阵:
    | Hash变化 | Size/Mtime变化 | 判定结果       | status流转 | error_type          |
    |:--------:|:--------------:|:---------------|:-----------|:--------------------|
    |    ✅     |       ❌        | 静默损坏        | → 2        | SILENT_CORRUPTION   |
    |    ✅     |       ✅        | 正常修改        | → 1        | USER_MODIFIED       |
    |    ❌     |     ✅/❌       | 仅元数据变动    | → 1        | METADATA_TOUCH      |
    """

    def __init__(self, db: DatabaseManager, config: Config, logger: logging.Logger):
        self.db = db
        self.config = config
        self.logger = logger
        self.running = True
        self.processed_count = 0
        self.error_count = 0

    def verify_pending_files(self, limit: Optional[int] = None, full_check: bool = False):
        """
        校验待处理或已修改的文件

        参数:
            limit: 限制处理数量 (None 或 0=无限制)
            full_check: 是否全量检查 (忽略 review_status)
        """
        # 构建 SQL 查询
        if full_check:
            query = """
                SELECT id, path_hash, original_path, file_size, mtime, content_hash
                FROM file_integrity
                WHERE status IN (0, 5)
                AND review_status = 0
                ORDER BY last_verified_at ASC
            """
        else:
            query = """
                SELECT id, path_hash, original_path, file_size, mtime, content_hash
                FROM file_integrity
                WHERE status IN (0, 5)
                AND review_status = 0
                ORDER BY last_verified_at ASC
            """
        
        # 只有当 limit > 0 时才添加 LIMIT 子句
        params = {}
        if limit and limit > 0:
            query += " LIMIT :limit"
            params["limit"] = limit

        with self.db.get_session() as session:
            records = session.execute(text(query), params).fetchall()

        total_files = len(records)
        self.logger.info(f"[VERIFY] 待校验文件数: {total_files}")

        # 使用线程池并发校验 (HDD 寻道优化: 限制并发数)
        with ThreadPoolExecutor(max_workers=self.config.max_workers) as executor:
            futures = {
                executor.submit(self._verify_single_file, record): record
                for record in records
            }

            for future in as_completed(futures):
                if not self.running:
                    self.logger.info("[VERIFY] 校验被中断")
                    break

                record = futures[future]
                try:
                    future.result()
                    self.processed_count += 1

                    # 输出进度日志 (JSON Lines 格式，便于 UI 解析)
                    progress_msg = {
                        "event": "progress",
                        "processed": self.processed_count,
                        "total": total_files,
                        "errors": self.error_count,
                        "file": record.original_path
                    }
                    self.logger.info(json.dumps(progress_msg, ensure_ascii=False))

                except Exception as e:
                    self.error_count += 1
                    self.logger.error(f"[VERIFY] 校验异常: {record.original_path}, 错误: {e}")

        self.logger.info(f"[VERIFY] 校验完成: 处理={self.processed_count}, 错误={self.error_count}")

    def _verify_single_file(self, record):
        """
        校验单个文件，应用判定矩阵

        判定逻辑:
        1. 读取当前文件元数据 (size, mtime)
        2. 计算当前 BLAKE3 哈希
        3. 对比历史哈希与元数据
        4. 根据判定矩阵更新状态
        """
        file_id = record.id
        filepath = record.original_path
        old_hash = record.content_hash
        old_size = record.file_size
        old_mtime = record.mtime

        # 检查文件是否存在
        if not os.path.exists(filepath):
            self._update_file_status(
                file_id,
                status=3,
                error_type="MISSING",
                error_detail="文件不存在"
            )
            return

        # 获取当前文件元数据
        try:
            stat = os.stat(filepath)
            current_size = stat.st_size
            current_mtime = stat.st_mtime
        except OSError as e:
            winerror = getattr(e, 'winerror', None)
            error_type, error_detail = classify_error(winerror, e)
            self._handle_file_error(file_id, error_type, error_detail, winerror)
            return

        # 计算当前哈希值
        current_hash = calculate_blake3(filepath, self.config.chunk_size)

        if current_hash is None:
            # 哈希计算失败 (通常是 IO 错误或权限问题)
            try:
                with open(filepath, 'rb') as f:
                    f.read(1)
            except OSError as e:
                winerror = getattr(e, 'winerror', None)
                error_type, error_detail = classify_error(winerror, e)
                self._handle_file_error(file_id, error_type, error_detail, winerror)
            return

        # 判定矩阵核心逻辑
        hash_changed = (old_hash is not None and current_hash != old_hash)
        size_changed = (current_size != old_size)
        mtime_changed = (abs(current_mtime - old_mtime) > self.config.mtime_tolerance)
        metadata_changed = size_changed or mtime_changed

        if hash_changed and not metadata_changed:
            # ✅ Hash变化 + ❌ Size/Mtime未变 → 静默损坏
            self._update_file_status(
                file_id,
                status=2,
                error_type="SILENT_CORRUPTION",
                error_detail=f"内容哈希变更但元数据未变: {old_hash[:16]}... → {current_hash[:16]}...",
                new_hash=current_hash
            )
            self.logger.warning(f"[CORRUPT] 检测到静默损坏: {filepath}")

        elif hash_changed and metadata_changed:
            # ✅ Hash变化 + ✅ Size/Mtime变化 → 正常修改
            self._update_file_status(
                file_id,
                status=1,
                error_type="USER_MODIFIED",
                error_detail=f"文件被正常修改: size={old_size}→{current_size}, mtime={old_mtime:.2f}→{current_mtime:.2f}",
                new_hash=current_hash
            )
            self.logger.info(f"[MODIFIED] 文件正常修改: {filepath}")

        elif not hash_changed:
            # ❌ Hash未变 → 仅元数据变动或无变化
            if metadata_changed:
                self._update_file_status(
                    file_id,
                    status=1,
                    error_type="METADATA_TOUCH",
                    error_detail=f"仅元数据变更 (哈希未变): size={current_size}, mtime={current_mtime:.2f}",
                    new_hash=current_hash
                )
            else:
                # 完全无变化，标记为已验证
                self._update_file_status(
                    file_id,
                    status=1,
                    new_hash=current_hash
                )

    def _update_file_status(
        self,
        file_id: int,
        status: int,
        error_type: Optional[str] = None,
        error_detail: Optional[str] = None,
        new_hash: Optional[str] = None,
        winerror: Optional[int] = None
    ):
        """更新文件状态并写入审计日志"""
        with self.db.get_session() as session:
            # 查询旧哈希
            old_record = session.execute(
                text("SELECT content_hash FROM file_integrity WHERE id = :id"),
                {"id": file_id}
            ).fetchone()
            old_hash = old_record.content_hash if old_record else None

            # 更新状态
            update_sql = """
                UPDATE file_integrity
                SET status = :status,
                    content_hash = COALESCE(:new_hash, content_hash),
                    error_type = :error_type,
                    windows_error_code = :winerror,
                    error_detail = :error_detail,
                    last_verified_at = NOW(),
                    first_error_at = CASE
                        WHEN :error_type IS NOT NULL AND first_error_at IS NULL THEN NOW()
                        ELSE first_error_at
                    END,
                    last_error_at = CASE
                        WHEN :error_type IS NOT NULL THEN NOW()
                        ELSE last_error_at
                    END
                WHERE id = :id
            """
            session.execute(
                text(update_sql),
                {
                    "id": file_id,
                    "status": status,
                    "new_hash": new_hash,
                    "error_type": error_type,
                    "winerror": winerror,
                    "error_detail": error_detail
                }
            )

            # 写入审计日志
            if old_hash != new_hash or error_type:
                event_type = error_type if error_type else "VERIFIED"
                session.execute(
                    text("""
                        INSERT INTO integrity_audit_log (file_id, event_type, old_hash, new_hash)
                        VALUES (:file_id, :event_type, :old_hash, :new_hash)
                    """),
                    {
                        "file_id": file_id,
                        "event_type": event_type,
                        "old_hash": old_hash,
                        "new_hash": new_hash
                    }
                )

    def _handle_file_error(self, file_id: int, error_type: str, error_detail: str, winerror: Optional[int] = None):
        """处理文件访问错误"""
        self._update_file_status(
            file_id,
            status=4,
            error_type=error_type,
            error_detail=error_detail,
            winerror=winerror
        )
        self.logger.error(f"[ERROR] 文件访问错误: ID={file_id}, 类型={error_type}, 详情={error_detail}")

    def stop(self):
        """停止校验"""
        self.running = False
