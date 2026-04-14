#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
src/cli/main.py - CLI 入口模块

功能:
1. 解析命令行参数 (argparse)
2. 初始化配置、日志、数据库连接
3. 分发命令至对应模块 (sync, verify, full-check, scan, report, init-db)
4. 处理信号中断，保障优雅退出

作者: Silent Guard Team
版本: 1.0.0
"""

import os
import sys
import json
import signal
import argparse
import logging
from typing import Dict, Any, Optional, List

# 导入分层架构模块
from src.config import Config
from src.database.connection import DatabaseManager
from src.database.version import VersionManager
from src.core.syncer import FileSyncer
from src.core.verifier import FileVerifier
from src.utils.logging import setup_logging
from sqlalchemy import text


# ============================================
# 报告生成器
# ============================================

class ReportGenerator:
    """生成系统运行状态报告"""

    def __init__(self, db: DatabaseManager, logger: logging.Logger):
        self.db = db
        self.logger = logger

    def generate_report(self) -> Dict[str, Any]:
        """生成综合报告"""
        from sqlalchemy import text

        with self.db.get_session() as session:
            # 统计各状态文件数
            status_stats = session.execute(
                text("""
                    SELECT
                        SUM(CASE WHEN status = 0 THEN 1 ELSE 0 END) AS pending,
                        SUM(CASE WHEN status = 1 THEN 1 ELSE 0 END) AS verified,
                        SUM(CASE WHEN status = 2 THEN 1 ELSE 0 END) AS corrupted,
                        SUM(CASE WHEN status = 3 THEN 1 ELSE 0 END) AS missing,
                        SUM(CASE WHEN status = 4 THEN 1 ELSE 0 END) AS error,
                        SUM(CASE WHEN status = 5 THEN 1 ELSE 0 END) AS modified
                    FROM file_integrity
                """)
            ).fetchone()

            # 统计待审核异常数
            pending_review = session.execute(
                text("SELECT COUNT(*) FROM file_integrity WHERE review_status = 0 AND status IN (2, 3, 4)")
            ).scalar()

            # 最近 24 小时审计事件数
            recent_events = session.execute(
                text("SELECT COUNT(*) FROM integrity_audit_log WHERE created_at >= DATE_SUB(NOW(), INTERVAL 24 HOUR)")
            ).scalar()

            from datetime import datetime

            report = {
                "timestamp": datetime.now().isoformat(),
                "total_files": int(sum([
                    status_stats.pending or 0,
                    status_stats.verified or 0,
                    status_stats.corrupted or 0,
                    status_stats.missing or 0,
                    status_stats.error or 0,
                    status_stats.modified or 0
                ])),
                "status_breakdown": {
                    "pending": int(status_stats.pending or 0),
                    "verified": int(status_stats.verified or 0),
                    "corrupted": int(status_stats.corrupted or 0),
                    "missing": int(status_stats.missing or 0),
                    "error": int(status_stats.error or 0),
                    "modified": int(status_stats.modified or 0)
                },
                "pending_review": int(pending_review),
                "recent_events_24h": int(recent_events)
            }

            return report


# ============================================
# CLI 主程序
# ============================================

def main():
    """CLI 入口函数"""
    parser = argparse.ArgumentParser(
        description="Silent Guard - 文件完整性监测系统 CLI 引擎",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
示例用法:
  %(prog)s sync                          # 同步文件元数据
  %(prog)s verify --limit 500            # 增量校验前 500 个文件
  %(prog)s full-check --limit 1000       # 全量检查
  %(prog)s report                        # 生成状态报告
  %(prog)s init-db                       # 初始化数据库架构
  %(prog)s dev-drop                      # ⚠️ 开发专用: 一键删除所有表
        """
    )

    parser.add_argument(
        'command',
        choices=['sync', 'verify', 'full-check', 'scan', 'report', 'init-db', 'dev-drop'],
        help='执行命令'
    )
    parser.add_argument(
        '--limit',
        type=int,
        default=None,
        help='限制处理文件数 (用于 verify/scan)'
    )
    parser.add_argument(
        '--sync-only',
        action='store_true',
        default=False,
        help='仅执行同步 (用于 scan 命令)'
    )
    parser.add_argument(
        '--verify-only',
        action='store_true',
        default=False,
        help='仅执行校验 (用于 scan 命令)'
    )
    parser.add_argument(
        '--config',
        type=str,
        default='config.yaml',
        help='配置文件路径'
    )
    parser.add_argument(
        '--dir',
        type=str,
        action='append',
        default=[],
        help='额外扫描目录 (可多次指定)'
    )

    args = parser.parse_args()

    # 加载配置
    config = Config(args.config)

    # 初始化日志
    logger = setup_logging(config)

    # 初始化数据库
    db = DatabaseManager(config)

    # 从数据库加载监控目录
    # 注意：init-db、report 和 dev-drop 命令跳过此步骤
    if args.command not in ('init-db', 'report', 'dev-drop'):
        db_dirs = db.get_active_dirs(logger)
        if not db_dirs:
            logger.error("[FATAL] 数据库中无已启用的监控目录，请在 Web 界面「目录管理」页面添加监控目录")
            sys.exit(1)

    # 合并命令行额外指定的目录（作为补充）
    if args.dir:
        db_dirs.extend(args.dir)
        logger.info(f"[CLI] 从命令行追加 {len(args.dir)} 个额外目录")

    # 优雅退出信号处理
    syncer = FileSyncer(db, config, logger)
    verifier = FileVerifier(db, config, logger)

    def signal_handler(sig, frame):
        logger.info("[EXIT] 接收到中断信号，正在安全退出...")
        syncer.stop()
        verifier.stop()
        sys.exit(0)

    signal.signal(signal.SIGINT, signal_handler)
    signal.signal(signal.SIGTERM, signal_handler)

    # report 命令特殊处理：提前禁用控制台日志，避免污染 stdout 的 JSON 输出
    if args.command == 'report':
        for handler in logger.handlers[:]:
            if isinstance(handler, logging.StreamHandler) and not isinstance(handler, logging.FileHandler):
                logger.removeHandler(handler)

    # 执行命令
    try:
        if args.command == 'init-db':
            logger.info("[INIT] 初始化数据库架构...")
            vm = VersionManager(db)
            result = vm.initialize_or_update_schema(logger)

            if result['success']:
                logger.info(f"[INIT] {result['message']}")
            else:
                logger.error(f"[INIT] {result['message']}")
                sys.exit(1)

        elif args.command == 'dev-drop':
            # ⚠️ 开发专用: 一键删除所有表（直接执行 SQL，不依赖存储过程）
            logger.warning("[DEV-DROP] ⚠️ 警告: 即将删除所有表，此操作不可逆!")
            logger.warning("[DEV-DROP] 仅用于开发环境，上线前必须删除此命令!")
            
            confirm = input("⚠️  确认删除所有表? 输入 YES 继续: ")
            if confirm != 'YES':
                logger.info("[DEV-DROP] 操作已取消")
                sys.exit(0)
            
            try:
                with db.get_session() as session:
                    # 禁用外键检查
                    session.execute(text("SET FOREIGN_KEY_CHECKS = 0"))
                    
                    # 删除视图
                    session.execute(text("DROP VIEW IF EXISTS v_abnormal_files"))
                    
                    # 删除所有表
                    session.execute(text("DROP TABLE IF EXISTS integrity_audit_log"))
                    session.execute(text("DROP TABLE IF EXISTS file_integrity"))
                    session.execute(text("DROP TABLE IF EXISTS monitored_dirs"))
                    session.execute(text("DROP TABLE IF EXISTS schema_version"))
                    
                    # 恢复外键检查
                    session.execute(text("SET FOREIGN_KEY_CHECKS = 1"))
                    
                    logger.info("[DEV-DROP] ✅ 所有表和视图已删除，数据库已清空")
                    logger.info("[DEV-DROP] 请重新执行 init-db 命令初始化数据库")
            except Exception as e:
                logger.error(f"[DEV-DROP] 删除表失败: {e}")
                sys.exit(1)

        elif args.command == 'sync':
            logger.info("[SYNC] 开始同步文件...")

            # 获取已启用目录 ID 列表（用于标记丢失）
            active_dir_ids = db.get_active_dir_ids(logger)

            all_files = []
            for dir_path in db_dirs:
                # 查询当前目录的 ID
                dir_id = db.get_dir_id_by_path(dir_path, db.get_machine_hostname())
                logger.info(f"[SYNC] 扫描目录: {dir_path} (dir_id={dir_id})")
                files = syncer.scan_directory(dir_path, dir_id)
                all_files.extend(files)

            logger.info(f"[SYNC] 扫描完成，发现 {len(all_files)} 个文件")

            synced = syncer.sync_files(all_files)
            logger.info(f"[SYNC] 同步完成: {synced} 个文件")

            # 标记丢失的文件（仅针对已启用目录）
            current_paths = [f["path"] for f in all_files]
            missing = syncer.mark_missing_files(current_paths, active_dir_ids)
            if missing > 0:
                logger.warning(f"[SYNC] 标记 {missing} 个文件为丢失")

        elif args.command == 'verify':
            logger.info(f"[VERIFY] 开始增量校验 (limit={args.limit})...")
            verifier.verify_pending_files(limit=args.limit, full_check=False)

        elif args.command == 'full-check':
            logger.info(f"[FULL-CHECK] 开始全量检查 (limit={args.limit})...")
            verifier.verify_pending_files(limit=args.limit, full_check=True)

        elif args.command == 'scan':
            # 智能合并命令: 默认 sync + verify
            
            # 获取已启用目录 ID 列表（用于标记丢失）
            active_dir_ids = db.get_active_dir_ids(logger)

            if args.sync_only:
                # 仅同步
                logger.info("[SCAN] 仅执行同步模式...")
                all_files = []
                for dir_path in db_dirs:
                    dir_id = db.get_dir_id_by_path(dir_path, db.get_machine_hostname())
                    logger.info(f"[SCAN] 扫描目录: {dir_path} (dir_id={dir_id})")
                    files = syncer.scan_directory(dir_path, dir_id)
                    all_files.extend(files)

                logger.info(f"[SCAN] 扫描完成，发现 {len(all_files)} 个文件")
                synced = syncer.sync_files(all_files)
                logger.info(f"[SCAN] 同步完成: {synced} 个文件")

                current_paths = [f["path"] for f in all_files]
                missing = syncer.mark_missing_files(current_paths, active_dir_ids)
                if missing > 0:
                    logger.warning(f"[SCAN] 标记 {missing} 个文件为丢失")

            elif args.verify_only:
                # 仅校验
                logger.info(f"[SCAN] 仅执行校验模式 (limit={args.limit})...")
                verifier.verify_pending_files(limit=args.limit, full_check=False)

            else:
                # 默认: 先 sync 再 verify
                logger.info("[SCAN] 开始智能扫描 (同步 + 校验)...")

                # 阶段 1: 同步
                logger.info("[SCAN] 阶段 1/2 - 同步文件元数据...")
                all_files = []
                for dir_path in db_dirs:
                    dir_id = db.get_dir_id_by_path(dir_path, db.get_machine_hostname())
                    logger.info(f"[SCAN] 扫描目录: {dir_path} (dir_id={dir_id})")
                    files = syncer.scan_directory(dir_path, dir_id)
                    all_files.extend(files)

                logger.info(f"[SCAN] 扫描完成，发现 {len(all_files)} 个文件")
                synced = syncer.sync_files(all_files)
                logger.info(f"[SCAN] 同步完成: {synced} 个文件")

                current_paths = [f["path"] for f in all_files]
                missing = syncer.mark_missing_files(current_paths, active_dir_ids)
                if missing > 0:
                    logger.warning(f"[SCAN] 标记 {missing} 个文件为丢失")

                # 阶段 2: 校验
                logger.info("[SCAN] 阶段 2/2 - 校验变更文件...")
                verifier.verify_pending_files(limit=args.limit, full_check=False)

                # 输出汇总报告
                logger.info("[SCAN] ===== 扫描汇总 =====")
                logger.info(f"[SCAN] 磁盘文件总数: {len(all_files)}")
                logger.info(f"[SCAN] 同步更新: {synced}")
                logger.info(f"[SCAN] 标记丢失: {missing}")
                logger.info(f"[SCAN] 校验处理: {verifier.processed_count}")
                logger.info(f"[SCAN] 校验错误: {verifier.error_count}")

        elif args.command == 'report':
            # 临时重定向 stdout 避免意外输出
            import io
            old_stdout = sys.stdout
            sys.stdout = io.StringIO()

            try:
                reporter = ReportGenerator(db, logger)
                report = reporter.generate_report()

                # 恢复 stdout 并输出 JSON
                sys.stdout = old_stdout
                # 只输出 JSON，确保无额外内容
                print(json.dumps(report, indent=2, ensure_ascii=False))
            except Exception as e:
                sys.stdout = old_stdout
                logger.error(f"[REPORT] 报告生成失败: {e}")
                sys.exit(2)

    except KeyboardInterrupt:
        logger.info("[EXIT] 用户中断退出")
        sys.exit(130)
    except Exception as e:
        logger.error(f"[FATAL] 未捕获异常: {e}", exc_info=True)
        sys.exit(1)


if __name__ == '__main__':
    main()
