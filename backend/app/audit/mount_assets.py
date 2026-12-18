"""坐骑资源闭包校验：模型目录 → .m2 → .skin → M2 元数据 → 贴图闭包。"""

from __future__ import annotations

from pathlib import Path

from app.audit.issues import SEVERITY_ERROR, SEVERITY_WARNING, AuditIssue
from app.audit.mount_dbc import DbcLookup, audit_dbc
from app.audit.mount_textures import TextureContext, audit_textures
from app.core.config import settings
from app.preview.asset_resolver import resolve_resource_dir
from app.preview.m2_reader import M2Metadata, read_m2_metadata, read_skin_texture_usage
from app.preview.model_paths import MPQ_CREATURE_ROOT
from app.preview.model_paths import build_file_index as _build_file_index
from app.preview.model_paths import resolve_model_file as _resolve_model_file
from app.schemas.resource import Mount


def _is_deployed(mount_id: int) -> bool:
    """判断坐骑是否已生成过 SQL（模块发布区或任务目录的调试 SQL）。

    发布 SQL 落在 AzerothCore 的 updates 目录（目录名以坐骑 ID 开头），调试 SQL
    落在 workspace/patch-jobs/mount_NNNN/sql/。两者任一存在即视为已构建：
    已构建却没有 DBC 行属于阻断性问题，尚未构建则只提示。
    """
    sql_mounts_dir = settings.sql_mounts_dir
    if sql_mounts_dir.is_dir() and any(sql_mounts_dir.glob(f"{mount_id:04d}_*")):
        return True
    return any((settings.patch_jobs_dir / f"mount_{mount_id:04d}" / "sql").glob("*.sql"))


def audit_assets(mount: Mount, lookup: DbcLookup, issues: list[AuditIssue]) -> None:
    """校验 DBC 行、资源文件与贴图闭包。"""
    variations = audit_dbc(mount, lookup, _is_deployed(mount.id), issues)
    located = _locate_model(mount, issues)
    if located is None:
        return
    model_file, mpq_dir = located

    if not list(model_file.parent.glob(f"{model_file.stem}*.skin")):
        issues.append(
            AuditIssue(
                SEVERITY_WARNING,
                "skin_missing",
                f"{model_file.name} 没有配套 .skin 文件 → 模型不会渲染出网格",
            )
        )

    metadata = _read_metadata(model_file, issues)
    if metadata is None:
        return

    audit_textures(
        metadata,
        variations,
        read_skin_texture_usage(model_file, metadata),
        TextureContext(
            mpq_dir=mpq_dir,
            file_index=_build_file_index(model_file.parent),
            issues=issues,
        ),
    )


def _locate_model(mount: Mount, issues: list[AuditIssue]) -> tuple[Path, str] | None:
    """定位模型文件并算出其 MPQ 目录；目录 / 声明 / 文件缺失时记问题并返回 None。"""
    model_dir = resolve_resource_dir("mount", mount.model_folder)
    if not model_dir.is_dir():
        issues.append(
            AuditIssue(SEVERITY_ERROR, "source_dir_missing", f"资源目录不存在：{model_dir}")
        )
        return None

    model_name = mount.dbc.creature_model_data.model_name or ""
    if not model_name:
        issues.append(
            AuditIssue(
                SEVERITY_ERROR, "model_name_missing", "YAML 未声明 creature_model_data.model_name"
            )
        )
        return None

    model_file, relative_dir = _resolve_model_file(model_dir, model_name)
    if model_file is None:
        issues.append(
            AuditIssue(SEVERITY_ERROR, "model_file_missing", f"模型目录内找不到 {model_name}")
        )
        return None

    # 目录比较统一小写：客户端解析 MPQ 路径大小写不敏感，
    # 否则 creature\TravelersYak 与 creature\travelersyak 会被当成不同目录。
    mpq_subdir = relative_dir.as_posix().replace("/", "\\")
    return model_file, f"{MPQ_CREATURE_ROOT}\\{mpq_subdir}".lower()


def _read_metadata(model_file: Path, issues: list[AuditIssue]) -> M2Metadata | None:
    """读取 M2 元数据；无法解析记 error、版本未验证记 warning，两者都终止贴图校验。"""
    try:
        metadata = read_m2_metadata(model_file)
    except (OSError, ValueError) as exc:
        issues.append(AuditIssue(SEVERITY_ERROR, "m2_unreadable", f"无法解析模型文件：{exc}"))
        return None
    if metadata.partial:
        issues.append(
            AuditIssue(
                SEVERITY_WARNING,
                "m2_version_unsupported",
                f"{model_file.name} 的 M2 版本 {metadata.version} 未经验证，贴图表未做校验",
            )
        )
        return None
    return metadata
