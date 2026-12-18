"""DBC 计划除零雷区字段扫描。"""

from __future__ import annotations

from dataclasses import dataclass

from app.schemas.patch import DBCPlan

# 客户端除零雷区字段：写入 0 会让客户端在图标/模型解析路径触发
# #132 INT_DIVIDE_BY_ZERO（2026-11-23 测试服崩溃复盘：YAML 缺 icon_id /
# display_id 时导出静默取 0，SpellIcon.dbc / ItemDisplayInfo.dbc 引用悬空）。
# 两个 scale 字段为防御项（0 缩放必异常）。导出层不拦截（保持数据不全
# 仍可建任务的工作流），由预检 issue 与构建校验统一亮红灯；
# wow-dbc-tool 侧写入时另有 warnings 提示，不设门禁。
DBC_ZERO_REF_FIELDS: dict[str, str] = {
    "SpellIconID": "dbc.spell.icon_id",
    "DisplayInfoID": "dbc.item.display_id",
    "CreatureModelScale": "dbc.creature_display_info.scale",
    "ModelScale": "dbc.creature_model_data.model_scale",
}


@dataclass(frozen=True)
class ZeroRefFinding:
    """DBC 计划中将写入 0 的雷区字段。"""

    dbc_file: str
    record_id: int
    field: str
    message: str


def scan_zero_ref_warnings(dbc_plan: DBCPlan) -> list[ZeroRefFinding]:
    """扫描 DBC 计划中写入 0 的除零雷区字段。

    预检（app.audit.mount_view）与构建校验（app.patches.mount_builder）共用本扫描，
    保证两处判定一致。
    """
    findings: list[ZeroRefFinding] = []
    for plan_file in dbc_plan.plans:
        for op in plan_file.operations:
            findings.extend(
                ZeroRefFinding(
                    dbc_file=plan_file.dbc_file,
                    record_id=op.record_id,
                    field=field,
                    message=(
                        f"{plan_file.dbc_file} #{op.record_id} 的 {field} 将写入 0"
                        f"（YAML 缺少 {yaml_path}），"
                        "客户端解析时有除零崩溃风险，请补全数据后再构建"
                    ),
                )
                for field, yaml_path in DBC_ZERO_REF_FIELDS.items()
                if op.fields.get(field) == 0
            )
    return findings
