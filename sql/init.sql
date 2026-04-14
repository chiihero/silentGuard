-- ============================================
-- 文件完整性监测系统 - 数据库架构
-- Database: MariaDB 10.5+
-- ============================================

-- 创建数据库
CREATE DATABASE IF NOT EXISTS silent_guard 
    DEFAULT CHARACTER SET utf8mb4 
    DEFAULT COLLATE utf8mb4_unicode_ci;

USE silent_guard;

-- ============================================
-- 表 0: schema_version (数据库版本管理表)
-- 用途: 记录当前数据库 schema 版本号，用于自动检测更新和迁移
-- ============================================
CREATE TABLE IF NOT EXISTS schema_version (
    -- 主键
    id INT AUTO_INCREMENT PRIMARY KEY COMMENT '主键ID',

    -- 版本号 (语义化版本: major.minor.patch)
    version VARCHAR(20) NOT NULL COMMENT '当前schema版本号(语义化版本)',

    -- 版本描述
    description TEXT NOT NULL COMMENT '版本变更描述',

    -- 应用时间
    applied_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '版本应用时间',

    -- 唯一约束 (只允许一条记录)
    UNIQUE INDEX idx_version (version) COMMENT '版本号唯一约束'

) ENGINE=InnoDB
  DEFAULT CHARSET=utf8mb4
  COLLATE=utf8mb4_unicode_ci
  COMMENT='数据库Schema版本管理表';

-- 插入当前版本 (v1.0.0)
INSERT IGNORE INTO schema_version (version, description) 
VALUES ('1.0.0', '初始版本: 文件完整性监测 + 多电脑数据隔离支持');

-- ============================================
-- 表 1: file_integrity (文件完整性状态表)
-- 用途: 记录所有监控文件的当前状态、哈希值、错误信息及人工干预记录
-- ============================================
CREATE TABLE IF NOT EXISTS file_integrity (
    -- 主键: 自增 ID
    id BIGINT AUTO_INCREMENT PRIMARY KEY COMMENT '主键ID',
    
    -- 路径哈希: SHA256(绝对路径), 用于唯一标识文件
    path_hash VARCHAR(64) NOT NULL UNIQUE COMMENT '文件路径的SHA256哈希(唯一标识)',
    
    -- 原始路径: 文件完整绝对路径
    original_path TEXT NOT NULL COMMENT '文件完整绝对路径',
    
    -- 文件元数据
    file_size BIGINT UNSIGNED NOT NULL COMMENT '文件大小(字节)',
    mtime DOUBLE NOT NULL COMMENT '文件最后修改时间(Unix时间戳)',
    
    -- 内容哈希: BLAKE3 算法生成的文件内容哈希
    content_hash CHAR(128) NULL COMMENT 'BLAKE3内容哈希值(128位十六进制)',
    
    -- 状态: 0=待处理, 1=已验证, 2=损坏, 3=丢失, 4=错误, 5=已修改
    status TINYINT NOT NULL DEFAULT 0 COMMENT '文件状态: 0=Pending(待处理), 1=Verified(已验证), 2=Corrupted(损坏), 3=Missing(丢失), 4=Error(错误), 5=Modified(已修改)',
    
    -- 错误类型: 记录具体错误分类
    error_type VARCHAR(30) NULL COMMENT '错误类型: SILENT_CORRUPTION(静默损坏), IO_ERROR(IO错误), ACCESS_DENIED(拒绝访问), FILE_IN_USE(文件占用), USER_MODIFIED(用户修改), METADATA_TOUCH(元数据变更)',
    
    -- Windows 系统错误码
    windows_error_code INT NULL COMMENT 'Windows系统级错误码(OSError.winerror)',
    
    -- 错误详情: 详细描述信息
    error_detail TEXT NULL COMMENT '错误详细描述',
    
    -- 时间戳: 首次与最后一次错误记录
    first_error_at DATETIME NULL COMMENT '首次发现错误的时间',
    last_error_at DATETIME NULL COMMENT '最后一次错误发生的时间',
    
    -- 人工审核状态: 0=待处理, 1=已确认/已修复, 2=手动忽略
    review_status TINYINT NOT NULL DEFAULT 0 COMMENT '人工审核状态: 0=待处理, 1=已确认/已修复, 2=手动忽略',
    
    -- 审核时间
    reviewed_at DATETIME NULL COMMENT '人工审核操作时间',
    
    -- 最后验证时间
    last_verified_at DATETIME NULL COMMENT '最后一次成功验证的时间',

    -- 关联目录 ID (外键关联 monitored_dirs 表)
    dir_id BIGINT NULL COMMENT '关联monitored_dirs表的目录ID(用于精准过滤已停用目录)',

    -- 索引策略
    INDEX idx_status_review (status, review_status) COMMENT '加速异常看板查询(状态+审核状态联合索引)',
    INDEX idx_last_verified (last_verified_at) COMMENT '用于按验证时间排序',
    INDEX idx_error_type (error_type) COMMENT '按错误类型筛选',
    INDEX idx_reviewed_at (reviewed_at) COMMENT '按审核时间筛选',
    INDEX idx_dir_id (dir_id) COMMENT '按所属目录筛选'
    
) ENGINE=InnoDB 
  DEFAULT CHARSET=utf8mb4 
  COLLATE=utf8mb4_unicode_ci
  COMMENT='文件完整性监控状态表';


-- ============================================
-- 表 2: integrity_audit_log (审计日志表)
-- 用途: 记录所有文件状态变更的流水，用于追溯与分析
-- ============================================
CREATE TABLE IF NOT EXISTS integrity_audit_log (
    -- 主键: 自增 ID
    id BIGINT AUTO_INCREMENT PRIMARY KEY COMMENT '主键ID',
    
    -- 关联文件 ID
    file_id BIGINT NOT NULL COMMENT '关联file_integrity表的文件ID',
    
    -- 事件类型
    event_type VARCHAR(20) NOT NULL COMMENT '事件类型: CREATED(创建), MODIFIED(修改), SILENT_CORRUPTION(静默损坏), MISSING(丢失), RESTORED(恢复), VERIFY_ERROR(验证错误), REVIEWED(审核), IGNORED(忽略)',
    
    -- 哈希变更前后值
    old_hash CHAR(128) NULL COMMENT '变更前的内容哈希',
    new_hash CHAR(128) NULL COMMENT '变更后的内容哈希',
    
    -- 事件发生时间
    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '事件创建时间',
    
    -- 外键约束
    CONSTRAINT fk_audit_file 
        FOREIGN KEY (file_id) 
        REFERENCES file_integrity(id) 
        ON DELETE CASCADE,
    
    -- 索引策略
    INDEX idx_file_id (file_id) COMMENT '按文件ID查询历史',
    INDEX idx_event_type (event_type) COMMENT '按事件类型筛选',
    INDEX idx_created_at (created_at) COMMENT '按时间范围查询'
    
) ENGINE=InnoDB 
  DEFAULT CHARSET=utf8mb4 
  COLLATE=utf8mb4_unicode_ci
  COMMENT='文件完整性变更审计日志表';


-- ============================================
-- 辅助表: monitored_dirs (监控目录配置表)
-- 用途: 记录用户配置的监控目录路径、所属电脑及启用状态
-- ============================================
CREATE TABLE IF NOT EXISTS monitored_dirs (
    -- 主键: 自增 ID
    id BIGINT AUTO_INCREMENT PRIMARY KEY COMMENT '主键ID',

    -- 所属电脑主机名 (用于多电脑场景下的数据隔离)
    machine_hostname VARCHAR(255) NOT NULL DEFAULT '' COMMENT '所属电脑的Windows主机名(用于多电脑数据隔离)',

    -- 目录路径
    dir_path TEXT NOT NULL COMMENT '监控目录的完整路径',

    -- 启用状态
    is_active TINYINT NOT NULL DEFAULT 1 COMMENT '是否启用: 1=启用, 0=禁用',

    -- 时间戳
    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '添加时间',
    updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP COMMENT '最后更新时间',

    -- 唯一约束: 同一电脑下目录路径唯一
    UNIQUE INDEX idx_machine_dir (machine_hostname, dir_path(255)) COMMENT '电脑+目录路径联合唯一约束',

    -- 索引策略
    INDEX idx_machine_hostname (machine_hostname) COMMENT '按电脑主机名筛选目录'

) ENGINE=InnoDB
  DEFAULT CHARSET=utf8mb4
  COLLATE=utf8mb4_unicode_ci
  COMMENT='监控目录配置表(支持多电脑数据隔离)';


-- ============================================
-- 视图: v_abnormal_files (异常文件快捷视图)
-- 用途: 快速查询所有需要关注的异常文件
-- ============================================
CREATE OR REPLACE VIEW v_abnormal_files AS
SELECT 
    fi.id,
    fi.path_hash,
    fi.original_path,
    fi.file_size,
    fi.content_hash,
    fi.status,
    fi.error_type,
    fi.windows_error_code,
    fi.error_detail,
    fi.first_error_at,
    fi.last_error_at,
    fi.review_status,
    fi.reviewed_at,
    fi.last_verified_at,
    md.dir_path AS monitored_dir
FROM file_integrity fi
LEFT JOIN monitored_dirs md 
    ON fi.original_path LIKE CONCAT(md.dir_path, '%')
WHERE fi.status IN (2, 3, 4)  -- 损坏、丢失、错误
   OR (fi.status = 5 AND fi.review_status = 0)  -- 待审核的修改
ORDER BY fi.last_error_at DESC, fi.first_error_at DESC;


-- ============================================
-- 初始化数据: 添加默认测试目录 (可选)
-- ============================================
-- INSERT INTO monitored_dirs (dir_path, is_active) 
-- VALUES ('D:/project/PythonProjects/silent-guard/test', 1);


-- ============================================
-- 存储过程: cleanup_old_logs (日志清理)
-- 用途: 定期清理过久的审计日志，避免表膨胀
-- ============================================
DELIMITER $$

CREATE PROCEDURE IF NOT EXISTS cleanup_old_logs(
    IN retention_days INT
)
BEGIN
    -- 清理超过保留天数的审计日志
    DELETE FROM integrity_audit_log
    WHERE created_at < DATE_SUB(NOW(), INTERVAL retention_days DAY);

    -- 返回清理影响行数
    SELECT ROW_COUNT() AS deleted_rows;
END$$

DELIMITER ;


-- ============================================
-- 权限配置 (示例)
-- 请根据实际情况修改用户名和密码
-- ============================================
-- CREATE USER 'silent_guard_user'@'localhost' IDENTIFIED BY 'your_secure_password';
-- GRANT ALL PRIVILEGES ON silent_guard.* TO 'silent_guard_user'@'localhost';
-- FLUSH PRIVILEGES;
