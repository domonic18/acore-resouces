"""坐骑补丁构建服务。

负责读取 workspace/patch-jobs/ 下的任务，按 job.json 中的资源 ID 现场
读取 data/resources/ 真相源 YAML，在内存中构建 DBC/SQL 计划后批量编辑
源 DBC、生成 SQL、构建 MPQ、输出校验报告并更新任务状态。

该服务被 backend/app/cli/patch/ 的 `patch build` 命令调用。
底层依赖：
- wow-dbc-tool（Python API / CLI）用于 DBC 读写。
- tools/wow-mpq-cli/build/bin/mpqcli 用于 MPQ 打包。

进度日志在 ``app.patches.build_log``，job 发现 / 通用 IO 助手与 JobContext
在 ``app.patches.context``。

公共接口（本 `__init__` 显式导出，全部为非下划线名）：
常量 CUSTOM_ITEM_MIN_ENTRY / LOOT_TABLES / REQUIRED_DBC_FILES；错误类型
DbcConflictError / MountPatchBuilderError / ReleasePreflightError；数据类
BatchArtifacts / BuildOptions / JobContext / JobValidation / MpqBuildRequest /
SqlFileResult / SqlGenResult / ValidationResult；
路径函数 sql_link_dir / sql_mounts_dir / wow_dbc_dir；上下文与 IO
build_job_context / context_from_resource / ensure_sql_symlink / find_jobs /
load_json / load_yaml / sanitize_model_folder / save_json；DBC 操作
apply_dbc_operations / check_conflicts / collect_dbc_operations /
find_existing_dbc_records / load_dbc_record_ids / record_by_id；SQL / MPQ /
报告 build_delete_where_clause / build_mpq / clear_plans / dump_plans /
generate_sql / is_custom_item / job_item_entry / update_job_records /
validate_job / write_validation_report；构建入口 build_mount_patches（接
BuildOptions）。

包结构：
- `_dbc`             DBC 计划汇总、冲突检查与源 DBC 编辑
- `_sql`             坐骑 SQL 文件生成
- `_sql_delete`      DELETE 定位：按表推断 WHERE 子句、自定义物品边界、SQL 字面量
- `_mpq`             MPQ 打包与 manifest / readme（`MpqBuildRequest` 参数对象）
- `_mpq_assets`      各任务资产闭包复制进 staging 与闭包完整性校验
- `_checks`          校验结果数据类与 sql-plan 查询小助手
- `_feature_checks`  载具/挂件/特性标签一致性校验
- `_validation`      单任务一致性校验（validate_job）
- `_reports`         校验报告 / 计划落盘 / 任务状态回写 / 旧批次修剪
- `_prune`           发布修剪：非阵容 DBC 行删除 / 模块目录分流（compute 只算、apply 才动）
- `_builder`         build_mount_patches 构建入口（`BuildOptions` 选项对象）
- `_release`         ``--release`` 发布流水线（阵容 → 发布区纯函数）
"""

from __future__ import annotations

from app.core.json_io import load_json, save_json
from app.core.paths import sql_link_dir, sql_mounts_dir, wow_dbc_dir
from app.dbc.constants import CUSTOM_ITEM_MIN_ENTRY
from app.dbc.reader import load_dbc_record_ids
from app.dbc.registry import REQUIRED_DBC_FILES
from app.patches.constants import LOOT_TABLES
from app.patches.context import (
    JobContext,
    build_job_context,
    context_from_resource,
    ensure_sql_symlink,
    find_jobs,
    load_yaml,
    sanitize_model_folder,
)
from app.patches.errors import (
    DbcConflictError,
    MountPatchBuilderError,
    ReleasePreflightError,
)

from ._builder import BuildOptions, build_mount_patches
from ._checks import JobValidation, ValidationResult
from ._dbc import (
    apply_dbc_operations,
    check_conflicts,
    collect_dbc_operations,
    find_existing_dbc_records,
    record_by_id,
)
from ._mpq import MpqBuildRequest, build_mpq
from ._reports import (
    BatchArtifacts,
    clear_plans,
    dump_plans,
    update_job_records,
    write_validation_report,
)
from ._sql import (
    SqlFileResult,
    SqlGenResult,
    generate_sql,
    job_item_entry,
)
from ._sql_delete import build_delete_where_clause, is_custom_item
from ._validation import validate_job

__all__ = [
    # 常量
    "CUSTOM_ITEM_MIN_ENTRY",
    "LOOT_TABLES",
    "REQUIRED_DBC_FILES",
    # 错误类型与数据类
    "BatchArtifacts",
    "BuildOptions",
    "DbcConflictError",
    "JobContext",
    "JobValidation",
    "MountPatchBuilderError",
    "MpqBuildRequest",
    "ReleasePreflightError",
    "SqlFileResult",
    "SqlGenResult",
    "ValidationResult",
    # 函数（上下文与 IO / DBC / SQL / MPQ / 报告 / 路径）
    "apply_dbc_operations",
    "build_delete_where_clause",
    "build_job_context",
    "build_mount_patches",
    "build_mpq",
    "check_conflicts",
    "clear_plans",
    "collect_dbc_operations",
    "context_from_resource",
    "dump_plans",
    "ensure_sql_symlink",
    "find_existing_dbc_records",
    "find_jobs",
    "generate_sql",
    "is_custom_item",
    "job_item_entry",
    "load_dbc_record_ids",
    "load_json",
    "load_yaml",
    "record_by_id",
    "sanitize_model_folder",
    "save_json",
    "sql_link_dir",
    "sql_mounts_dir",
    "update_job_records",
    "validate_job",
    "wow_dbc_dir",
    "write_validation_report",
]
