"""坐骑补丁构建服务。

负责读取 workspace/patch-jobs/ 下的任务，按 job.json 中的资源 ID 现场
读取 data/resources/ 真相源 YAML，在内存中构建 DBC/SQL 计划后批量编辑
源 DBC、生成 SQL、构建 MPQ、输出校验报告并更新任务状态。

该服务被 backend/app/cli/patch.py 的 `patch build` 命令调用。
底层依赖：
- wow-dbc-tool（Python API / CLI）用于 DBC 读写。
- tools/wow-mpq-cli/build/bin/mpqcli 用于 MPQ 打包。

公共接口（本 `__init__` 显式导出，全部为非下划线名）：
常量 CUSTOM_ITEM_MIN_ENTRY / LOOT_TABLES / MPQ_FILENAME / REQUIRED_DBC_FILES /
sql_link_dir / sql_mounts_dir / wow_dbc_dir；错误类型 DBCConflictError /
MountPatchBuilderError / ReleasePreflightError；数据类 JobContext /
JobValidation / SqlFileResult / SqlGenResult / ValidationResult；上下文与 IO
build_job_context / context_from_resource / ensure_sql_symlink / find_jobs /
load_yaml / sanitize_model_folder；DBC 操作 apply_dbc_operations /
check_conflicts / collect_dbc_operations / find_existing_dbc_records /
load_dbc_record_ids；SQL / MPQ / 报告 generate_sql / is_custom_item /
build_mpq / update_job_records / validate_job / write_validation_report /
record_by_id / dump_plans / clear_plans / job_item_entry /
build_delete_where_clause；构建入口 build_mount_patches。

包结构：
- `_paths`           路径常量（MPQ_FILENAME 等共用常量在 app.services.patch_paths）
- `_logging`         构建进度日志与回调注册
- `_context`         job 发现 / 通用 IO 助手（JobContext 在 app.services.patch_context）
- `_dbc`             DBC 计划汇总、冲突检查与源 DBC 编辑
- `_sql`             坐骑 SQL 文件生成
- `_mpq`             MPQ 打包与 manifest / readme
- `_checks`          校验结果数据类与 sql-plan 查询小助手
- `_feature_checks`  载具/挂件/特性标签一致性校验
- `_validation`      单任务一致性校验（validate_job）
- `_reports`         校验报告 / 计划落盘 / 任务状态回写 / 旧批次修剪
- `_prune`           发布修剪：非阵容 DBC 行删除 / 模块目录分流（compute 只算、apply 才动）
- `_builder`         build_mount_patches 构建入口
- `_release`         ``--release`` 发布流水线（阵容 → 发布区纯函数）
"""

from __future__ import annotations

from app.core.json_io import load_json, save_json
from app.services.dbc_reader import load_dbc_record_ids
from app.services.dbc_registry import REQUIRED_DBC_FILES
from app.services.patch_context import JobContext
from app.services.patch_errors import (
    DBCConflictError,
    MountPatchBuilderError,
    ReleasePreflightError,
)

from ._builder import build_mount_patches
from ._checks import JobValidation, ValidationResult
from ._context import (
    build_job_context,
    context_from_resource,
    ensure_sql_symlink,
    find_jobs,
    load_yaml,
    sanitize_model_folder,
)
from ._dbc import (
    apply_dbc_operations,
    check_conflicts,
    collect_dbc_operations,
    find_existing_dbc_records,
    record_by_id,
)
from ._mpq import build_mpq
from ._paths import sql_link_dir, sql_mounts_dir, wow_dbc_dir
from ._reports import clear_plans, dump_plans, update_job_records, write_validation_report
from ._sql import (
    CUSTOM_ITEM_MIN_ENTRY,
    LOOT_TABLES,
    SqlFileResult,
    SqlGenResult,
    build_delete_where_clause,
    generate_sql,
    is_custom_item,
    job_item_entry,
)
from ._validation import validate_job

__all__ = [
    # 常量
    "CUSTOM_ITEM_MIN_ENTRY",
    "LOOT_TABLES",
    "REQUIRED_DBC_FILES",
    "sql_link_dir",
    "sql_mounts_dir",
    "wow_dbc_dir",
    # 错误类型
    "DBCConflictError",
    "MountPatchBuilderError",
    "ReleasePreflightError",
    # 数据类
    "JobContext",
    "JobValidation",
    "SqlFileResult",
    "SqlGenResult",
    "ValidationResult",
    # 上下文与 IO
    "build_job_context",
    "context_from_resource",
    "ensure_sql_symlink",
    "find_jobs",
    "load_json",
    "load_yaml",
    "sanitize_model_folder",
    "save_json",
    # DBC 操作
    "apply_dbc_operations",
    "check_conflicts",
    "collect_dbc_operations",
    "find_existing_dbc_records",
    "load_dbc_record_ids",
    "record_by_id",
    # SQL / MPQ / 报告
    "build_delete_where_clause",
    "generate_sql",
    "is_custom_item",
    "job_item_entry",
    "build_mpq",
    "clear_plans",
    "dump_plans",
    "update_job_records",
    "validate_job",
    "write_validation_report",
    # 构建入口
    "build_mount_patches",
]
