#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
syncer.py - 文件系统同步器 (Syncer)

功能:
- 流式遍历目录 (os.scandir)，避免全量加载
- 分批 UPSERT 文件元数据至数据库
- 判定逻辑: 新增→Pending, Size/Mtime变化→重置状态, 磁盘消失→Missing

作者: Silent Guard Team
版本: 1.0.0
"""

import os
import logging
from pathlib import Path
from typing import List, Dict, Any, Optional

from sqlalchemy import text

from src.config import Config
from src.database.connection import DatabaseManager
from src.core.hasher import calculate_path_hash


# ============================================
# 文件系统同步器 (Syncer)
# ============================================

class FileSyncer:
    """
    文件系统同步器: 流式遍历目录，分批 UPSERT 至数据库

    判定逻辑:
    - 新增文件 → status=0 (Pending)
    - Size/Mtime 变化 → 重置状态并清空旧 Hash
    - 磁盘消失 → status=3 (Missing)
    """

    def __init__(self, db: DatabaseManager, config: Config, logger: logging.Logger):
        self.db = db
        self.config = config
        self.logger = logger
        self.running = True

    def scan_directory(self, dir_path: str, dir_id: Optional[int] = None) -> List[Dict[str, Any]]:
        """
        流式扫描目录 (使用 os.scandir 避免全量加载)

        参数:
            dir_path: 目录路径
            dir_id: 关联的监控目录 ID

        返回: 文件元数据列表
        """
        files = []
        dir_path = str(Path(dir_path).resolve())

        if not os.path.exists(dir_path):
            self.logger.warning(f"[SYNC] 目录不存在: {dir_path}")
            return files

        try:
            for entry in os.scandir(dir_path):
                if not self.running:
                    self.logger.info("[SYNC] 扫描被中断")
                    break

                if entry.is_file(follow_symlinks=False):
                    try:
                        stat = entry.stat(follow_symlinks=False)
                        files.append({
                            "path": str(Path(entry.path).resolve()),
                            "size": stat.st_size,
                            "mtime": stat.st_mtime,
                            "dir_id": dir_id  # ✅ 新增：记录目录 ID
                        })
                    except (OSError, PermissionError) as e:
                        self.logger.error(f"[SYNC] 无法访问文件: {entry.path}, 错误: {e}")

                elif entry.is_dir(follow_symlinks=False):
                    # 递归扫描子目录
                    files.extend(self.scan_directory(entry.path, dir_id))

        except PermissionError as e:
            self.logger.error(f"[SYNC] 目录权限不足: {dir_path}, 错误: {e}")

        return files

    def sync_files(self, files: List[Dict[str, Any]]) -> int:
        """
        批量同步文件元数据到数据库 (UPSERT 逻辑)

        返回: 同步文件数量
        """
        total_synced = 0

        for i in range(0, len(files), self.config.batch_size):
            if not self.running:
                break

            batch = files[i:i + self.config.batch_size]

            with self.db.get_session() as session:
                for file_meta in batch:
                    path_hash = calculate_path_hash(file_meta["path"])

                    # 查询现有记录
                    existing = session.execute(
                        text("SELECT id, file_size, mtime, content_hash, status FROM file_integrity WHERE path_hash = :path_hash"),
                        {"path_hash": path_hash}
                    ).fetchone()

                    if existing:
                        # 文件已存在，检查 Size/Mtime 是否变化
                        size_changed = existing.file_size != file_meta["size"]
                        mtime_changed = abs(existing.mtime - file_meta["mtime"]) > self.config.mtime_tolerance

                        if size_changed or mtime_changed:
                            # 元数据变化，重置状态
                            session.execute(
                                text("""
                                    UPDATE file_integrity
                                    SET file_size = :size,
                                        mtime = :mtime,
                                        content_hash = NULL,
                                        status = 0,
                                        error_type = NULL,
                                        windows_error_code = NULL,
                                        error_detail = NULL,
                                        dir_id = COALESCE(:dir_id, dir_id)
                                    WHERE path_hash = :path_hash
                                """),
                                {
                                    "size": file_meta["size"],
                                    "mtime": file_meta["mtime"],
                                    "path_hash": path_hash,
                                    "dir_id": file_meta.get("dir_id")
                                }
                            )

                            # 写入审计日志
                            session.execute(
                                text("""
                                    INSERT INTO integrity_audit_log (file_id, event_type, old_hash, new_hash)
                                    VALUES (:file_id, 'MODIFIED', :old_hash, NULL)
                                """),
                                {
                                    "file_id": existing.id,
                                    "old_hash": existing.content_hash
                                }
                            )

                            self.logger.info(f"[SYNC] 文件变更，重置状态: {file_meta['path']}")
                        else:
                            # 无变化，跳过
                            continue
                    else:
                        # 新文件，插入记录
                        session.execute(
                            text("""
                                INSERT INTO file_integrity
                                (path_hash, original_path, file_size, mtime, status, dir_id)
                                VALUES (:path_hash, :path, :size, :mtime, 0, :dir_id)
                            """),
                            {
                                "path_hash": path_hash,
                                "path": file_meta["path"],
                                "size": file_meta["size"],
                                "mtime": file_meta["mtime"],
                                "dir_id": file_meta.get("dir_id")
                            }
                        )

                        self.logger.debug(f"[SYNC] 新增文件: {file_meta['path']}")

                    total_synced += 1

            self.logger.info(f"[SYNC] 批次同步完成: {i + len(batch)}/{len(files)}")

        return total_synced

    def mark_missing_files(self, current_files: List[str], active_dir_ids: List[int]) -> int:
        """
        标记数据库中已不存在于磁盘的文件为 Missing

        参数:
            current_files: 当前磁盘上存在的文件路径列表
            active_dir_ids: 已启用的监控目录 ID 列表

        返回: 标记为丢失的文件数量

        注意:
            只标记已启用目录下的文件，已停用目录的文件不会被误标为丢失
        """
        current_path_hashes = set(calculate_path_hash(p) for p in current_files)
        missing_count = 0

        if not active_dir_ids:
            self.logger.warning("[SYNC] 无已启用目录，跳过标记丢失")
            return 0

        with self.db.get_session() as session:
            # ✅ 关键改动：只查询已启用目录的文件，避免误标已停用目录
            all_records = session.execute(
                text("""
                    SELECT id, path_hash, original_path 
                    FROM file_integrity 
                    WHERE status != 3 
                      AND dir_id IN :active_dir_ids
                """),
                {"active_dir_ids": tuple(active_dir_ids)}
            ).fetchall()

            for record in all_records:
                if record.path_hash not in current_path_hashes:
                    session.execute(
                        text("""
                            UPDATE file_integrity
                            SET status = 3,
                                error_type = 'MISSING',
                                last_error_at = NOW()
                            WHERE id = :id
                        """),
                        {"id": record.id}
                    )

                    # 写入审计日志
                    session.execute(
                        text("""
                            INSERT INTO integrity_audit_log (file_id, event_type, old_hash, new_hash)
                            VALUES (:file_id, 'MISSING', NULL, NULL)
                        """),
                        {"file_id": record.id}
                    )

                    missing_count += 1
                    self.logger.warning(f"[SYNC] 文件丢失: {record.original_path}")

        return missing_count

    def stop(self):
        """停止扫描 (用于优雅退出)"""
        self.running = False
