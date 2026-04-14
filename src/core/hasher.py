#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
hasher.py - 哈希计算模块

功能:
- 计算文件 BLAKE3 哈希 (分块读取)
- 计算路径 SHA256 哈希 (用于唯一标识)
"""

import hashlib
from typing import Optional

import blake3


def calculate_blake3(filepath: str, chunk_size: int = 4 * 1024 * 1024) -> Optional[str]:
    """
    计算文件 BLAKE3 哈希值 (分块读取，严禁全量加载)
    
    参数:
        filepath: 文件绝对路径
        chunk_size: 分块大小 (默认 4MB)
    
    返回:
        BLAKE3 哈希十六进制字符串，失败返回 None
    """
    try:
        hasher = blake3.blake3()
        with open(filepath, 'rb') as f:
            while True:
                chunk = f.read(chunk_size)
                if not chunk:
                    break
                hasher.update(chunk)
        return hasher.hexdigest()
    except (OSError, PermissionError):
        return None


def calculate_path_hash(filepath: str) -> str:
    """
    计算文件路径的 SHA256 哈希 (用于唯一标识)
    
    参数:
        filepath: 文件绝对路径
    
    返回:
        SHA256 哈希十六进制字符串
    """
    return hashlib.sha256(filepath.encode('utf-8')).hexdigest()
