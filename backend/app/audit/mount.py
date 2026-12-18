"""坐骑客户端资源闭包静态审计。

在启动游戏客户端之前，把「YAML → DBC → M2 贴图表 → 模型目录 .blp」这条链路上
会导致**模型发白**或**坐骑不出现**的问题静态查出来。

三层检查：

1. **DBC 闭包**（``mount_dbc``）：YAML 声明的 CreatureModelData / CreatureDisplayInfo
   行是否真实存在于 data/wow-dbc 的 DBC 文件中，且 ModelName / ModelID /
   TextureVariation 与 YAML 一致——DBC 是客户端实际读取的内容，YAML 只是真相源。
2. **资源闭包**（``mount_assets``）：模型目录、.m2 模型文件、.skin 文件是否就位。
3. **贴图闭包**（``mount_textures``）：M2 贴图表中两类引用的 .blp 是否都能解析到：
   - type 0：硬编码路径，文件名被清零或文件不在模型目录 → 必白模；
   - type 11/12/13：TextureVariation_1/2/3 替换槽，槽位为空或对应 .blp
     不在模型目录 → 替换槽失效，同样白模。

背景：坐骑验证此前完全依赖用户开 Windows 客户端，客户端才会把贴图解析失败
渲染成白色，仓库内没有任何环节能提前发现。本模块把该环节前移。
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any

from app.audit.issues import SEVERITY_ERROR, AuditIssue
from app.audit.mount_assets import audit_assets
from app.audit.mount_dbc import DbcLookup
from app.preview.texture_variations import TEXTURE_VARIATION_FIELDS
from app.schemas.resource import Mount


@dataclass
class MountAuditResult:
    """单个坐骑的审计结果。

    Attributes:
        resource_id: 坐骑 ID。
        model_folder: 资源目录名。
        model_name: YAML 声明的模型名。
        texture_variations: YAML 声明的替换贴图三元组（外观指纹）。
        issues: 审计发现的问题。
    """

    resource_id: int
    model_folder: str
    model_name: str
    texture_variations: tuple[str, ...] = ()
    issues: list[AuditIssue] = field(default_factory=list)

    @property
    def errors(self) -> list[AuditIssue]:
        """阻断性问题列表。"""
        return [issue for issue in self.issues if issue.is_error]

    @property
    def warnings(self) -> list[AuditIssue]:
        """提示性问题列表。"""
        return [issue for issue in self.issues if not issue.is_error]


@dataclass
class MountAuditReport:
    """全部坐骑的审计结果汇总。"""

    results: list[MountAuditResult] = field(default_factory=list)

    @property
    def error_count(self) -> int:
        """阻断性问题总数。"""
        return sum(len(result.errors) for result in self.results)

    @property
    def warning_count(self) -> int:
        """提示性问题总数。"""
        return sum(len(result.warnings) for result in self.results)

    @property
    def failed_mounts(self) -> list[MountAuditResult]:
        """存在阻断性问题的坐骑。"""
        return [result for result in self.results if result.errors]


def audit_mount(mount: Mount, lookup: DbcLookup) -> MountAuditResult:
    """审计单个坐骑资源。

    Args:
        mount: 坐骑资源。
        lookup: DBC 查询缓存。

    Returns:
        审计结果。
    """
    issues: list[AuditIssue] = []
    audit_assets(mount, lookup, issues)
    cdi = mount.dbc.creature_display_info
    variations = tuple(str(getattr(cdi, field, "") or "") for field in TEXTURE_VARIATION_FIELDS)
    return MountAuditResult(
        resource_id=mount.id,
        model_folder=mount.model_folder,
        model_name=mount.dbc.creature_model_data.model_name or "",
        texture_variations=variations,
        issues=issues,
    )


def audit_mounts(mounts: Sequence[Mount]) -> MountAuditReport:
    """批量审计坐骑资源。

    Args:
        mounts: 待审计的坐骑资源列表。

    Returns:
        审计报告。外观完全相同的坐骑（同一模型 + 同一套替换贴图）会以 error
        记在每个相关坐骑上。
    """
    lookup = DbcLookup()
    results = [audit_mount(mount, lookup) for mount in mounts]
    _flag_duplicate_looks(results)
    return MountAuditReport(results=results)


def _flag_duplicate_looks(results: list[MountAuditResult]) -> None:
    """外观指纹（模型 + 替换贴图）相同的坐骑互斥：每组都记 error。"""
    by_look: dict[tuple[str, tuple[str, ...]], list[MountAuditResult]] = {}
    for result in results:
        if not result.model_name:
            continue
        key = (result.model_name.lower(), result.texture_variations)
        by_look.setdefault(key, []).append(result)

    for (model_name, variations), group in by_look.items():
        if len(group) == 1:
            continue
        names = ", ".join(f"{item.resource_id:04d}-{item.model_folder}" for item in group)
        variation_text = "/".join(v for v in variations if v) or "（无替换贴图）"
        for item in group:
            item.issues.append(
                AuditIssue(
                    SEVERITY_ERROR,
                    "model_name_duplicate",
                    f"模型 {model_name} + 替换贴图 {variation_text} 被多个坐骑占用：{names}",
                )
            )


def audit_report_to_dict(report: MountAuditReport) -> dict[str, Any]:
    """把审计报告转为可序列化的字典。

    Args:
        report: 审计报告。

    Returns:
        含 summary 与 results 的字典，供 CLI / API 输出。
    """
    return {
        "summary": {
            "mounts": len(report.results),
            "errors": report.error_count,
            "warnings": report.warning_count,
            "failed_mounts": len(report.failed_mounts),
        },
        "results": [
            {
                "resource_id": result.resource_id,
                "model_folder": result.model_folder,
                "model_name": result.model_name,
                "texture_variations": list(result.texture_variations),
                "issues": [
                    {
                        "severity": issue.severity,
                        "code": issue.code,
                        "message": issue.message,
                    }
                    for issue in result.issues
                ],
            }
            for result in report.results
        ],
    }
