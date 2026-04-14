#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
errors.py - 错误码映射与分类模块

功能:
- Windows 系统错误码映射
- 错误类型分类
- 错误详情生成
"""

from typing import Optional, Tuple


# Windows 系统错误码映射表
WINDOWS_ERROR_MAP = {
    2: "FILE_NOT_FOUND",
    3: "PATH_NOT_FOUND",
    5: "ACCESS_DENIED",
    32: "FILE_IN_USE",  # ERROR_SHARING_VIOLATION
    33: "FILE_IN_USE",  # ERROR_LOCK_VIOLATION
    38: "FILE_IN_USE",  # ERROR_HANDLE_DISK_FULL
    39: "DISK_FULL",
    87: "INVALID_PARAMETER",
    123: "INVALID_PATH",
    183: "FILE_EXISTS",
    1922: "FILE_CORRUPT",  # ERROR_FILE_CORRUPT
    1392: "FILE_CORRUPT",  # ERROR_FILE_CORRUPT (NTFS)
    1117: "IO_DEVICE_ERROR",  # ERROR_IO_DEVICE
    23: "CRC_ERROR",  # ERROR_CRC (常见于 HDD 静默错误)
    1112: "MEDIA_CHANGED",
    1005: "VOLUME_DISMOUNTED",
    1006: "FILE_CORRUPT"
}


def classify_error(winerror: Optional[int], os_error: OSError) -> Tuple[str, str]:
    """
    分类错误类型并映射为可读名称
    
    参数:
        winerror: Windows 系统错误码 (可能为 None)
        os_error: 原始 OSError 对象
    
    返回:
        (error_type, error_detail) 元组
    """
    if winerror is None:
        return ("UNKNOWN_ERROR", str(os_error))
    
    error_type = WINDOWS_ERROR_MAP.get(winerror, f"WINERROR_{winerror}")
    error_detail = f"Windows Error {winerror}: {os_error.strerror if os_error.strerror else str(os_error)}"
    
    # 特殊判定: CRC 错误通常意味着 HDD 静默损坏
    if winerror == 23:
        error_type = "SILENT_CORRUPTION"
    
    return (error_type, error_detail)
