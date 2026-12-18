"""坐骑 DBC 闭包校验：YAML 声明的 CreatureModelData / CreatureDisplayInfo 行。"""

from __future__ import annotations

import logging
from typing import Any

from app.audit.issues import SEVERITY_ERROR, SEVERITY_WARNING, AuditIssue
from app.dbc.reader import DbcFileNotFoundError, DbcUnreadableError, query_records
from app.preview.texture_variations import TEXTURE_VARIATION_DBC_FIELDS, TEXTURE_VARIATION_FIELDS
from app.schemas.dbc import CreatureDisplayInfo, CreatureModelData
from app.schemas.resource import Mount

logger = logging.getLogger(__name__)

CMD_DBC = "CreatureModelData.dbc"
CDI_DBC = "CreatureDisplayInfo.dbc"
_INDEX_PAGE_SIZE = 1000


class DbcLookup:
    """DBC 记录查询缓存。

    CreatureModelData / CreatureDisplayInfo 体积不大，整表载入后按 ID 建索引，
    避免批量审计时反复解析同一文件。
    """

    def __init__(self) -> None:
        self._indexes: dict[str, dict[int, dict[str, Any]]] = {}
        self._unavailable: set[str] = set()

    def get(self, dbc_file: str, record_id: int | None) -> dict[str, Any] | None:
        """按 ID 取记录；DBC 缺失或记录不存在时返回 None。"""
        if not record_id or record_id <= 0:
            return None
        index = self._indexes.get(dbc_file)
        if index is None:
            if dbc_file in self._unavailable:
                return None
            index = self._build_index(dbc_file)
            if index is None:
                self._unavailable.add(dbc_file)
                return None
            self._indexes[dbc_file] = index
        return index.get(record_id)

    def _build_index(self, dbc_file: str) -> dict[int, dict[str, Any]] | None:
        """载入整表并按 ID 建索引；文件缺失时返回 None。"""
        try:
            result = query_records(dbc_file, page_size=1)
        except (DbcFileNotFoundError, DbcUnreadableError) as exc:
            logger.warning("DBC 不可用，跳过相关校验：%s（%s）", dbc_file, exc)
            return None

        index: dict[int, dict[str, Any]] = {}
        page = 1
        total = result["total"]
        while True:
            page_result = query_records(dbc_file, page=page, page_size=_INDEX_PAGE_SIZE)
            for item in page_result["items"]:
                record_id = item.get("ID")
                if isinstance(record_id, int):
                    index[record_id] = item
            if page * page_result["page_size"] >= total:
                break
            page += 1
        return index


def audit_dbc(
    mount: Mount,
    lookup: DbcLookup,
    deployed: bool,
    issues: list[AuditIssue],
) -> dict[int, str]:
    """校验 YAML 声明的 DBC 行，返回各替换槽实际生效的 TextureVariation 值。

    Args:
        mount: 坐骑资源。
        lookup: DBC 查询缓存。
        deployed: 该坐骑是否已生成过上线 SQL——已上线却没有 DBC 行是阻断性
            问题，尚未上线则只是提示。
        issues: 问题收集列表。

    Returns:
        {槽位序号: CreatureDisplayInfo 里的 TextureVariation 值}；DBC 行缺失时
        取 YAML 声明值。
    """
    cmd = mount.dbc.creature_model_data
    cdi = mount.dbc.creature_display_info
    _audit_cmd_row(cmd, lookup.get(CMD_DBC, cmd.id), deployed, issues)
    cdi_row = lookup.get(CDI_DBC, cdi.id)
    _audit_cdi_row(cdi, cmd.id, cdi_row, deployed, issues)
    return _effective_variations(cdi, cdi_row)


def _missing_severity(deployed: bool) -> str:
    """已上线却缺 DBC 行是阻断性问题，尚未上线只是提示。"""
    return SEVERITY_ERROR if deployed else SEVERITY_WARNING


def _missing_hint(deployed: bool, effect: str) -> str:
    """缺行问题的上下文说明：已上线说明后果，未上线说明尚未上线。"""
    if deployed:
        return f"（已上线却没有 DBC 行 → {effect}）"
    return "（尚未上线）"


def _audit_cmd_row(
    cmd: CreatureModelData,
    cmd_row: dict[str, Any] | None,
    deployed: bool,
    issues: list[AuditIssue],
) -> None:
    """CreatureModelData 行存在性与 ModelName 一致性。"""
    if not cmd.id:
        return
    if cmd_row is None:
        issues.append(
            AuditIssue(
                _missing_severity(deployed),
                "dbc_cmd_missing",
                f"CreatureModelData.dbc 中不存在 ID={cmd.id}"
                + _missing_hint(deployed, "客户端加载不到该模型"),
            )
        )
        return
    dbc_model_name = str(cmd_row.get("ModelName") or "")
    if cmd.model_name and dbc_model_name.lower() != cmd.model_name.lower():
        issues.append(
            AuditIssue(
                SEVERITY_ERROR,
                "dbc_cmd_model_name_mismatch",
                f"CreatureModelData#{cmd.id}.ModelName 与 YAML 不一致："
                f"DBC={dbc_model_name!r} YAML={cmd.model_name!r}",
            )
        )


def _audit_cdi_row(
    cdi: CreatureDisplayInfo,
    cmd_id: int | None,
    cdi_row: dict[str, Any] | None,
    deployed: bool,
    issues: list[AuditIssue],
) -> None:
    """CreatureDisplayInfo 行存在性、ModelID 与替换贴图一致性。"""
    if cdi.id and cdi_row is None:
        issues.append(
            AuditIssue(
                _missing_severity(deployed),
                "dbc_cdi_missing",
                f"CreatureDisplayInfo.dbc 中不存在 ID={cdi.id}"
                + _missing_hint(deployed, "客户端加载不到该外观"),
            )
        )
    if cdi_row is None:
        return

    dbc_model_id = cdi_row.get("ModelID")
    if isinstance(dbc_model_id, int) and cmd_id and dbc_model_id != cmd_id:
        issues.append(
            AuditIssue(
                SEVERITY_ERROR,
                "dbc_cdi_model_id_mismatch",
                f"CreatureDisplayInfo#{cdi.id}.ModelID={dbc_model_id} "
                f"与 CreatureModelData.ID={cmd_id} 不一致",
            )
        )
    for dbc_field, yaml_field in zip(
        TEXTURE_VARIATION_DBC_FIELDS, TEXTURE_VARIATION_FIELDS, strict=True
    ):
        dbc_value = str(cdi_row.get(dbc_field) or "")
        yaml_value = str(getattr(cdi, yaml_field, "") or "")
        if yaml_value and dbc_value.lower() != yaml_value.lower():
            issues.append(
                AuditIssue(
                    SEVERITY_ERROR,
                    "dbc_cdi_texture_mismatch",
                    f"CreatureDisplayInfo#{cdi.id}.{dbc_field} 与 YAML 不一致："
                    f"DBC={dbc_value!r} YAML={yaml_value!r}",
                )
            )


def _effective_variations(
    cdi: CreatureDisplayInfo,
    cdi_row: dict[str, Any] | None,
) -> dict[int, str]:
    """各替换槽实际生效的 TextureVariation 值：DBC 行优先，缺行时取 YAML。"""
    variations: dict[int, str] = {}
    for slot, (dbc_field, yaml_field) in enumerate(
        zip(TEXTURE_VARIATION_DBC_FIELDS, TEXTURE_VARIATION_FIELDS, strict=True), start=1
    ):
        if cdi_row is not None:
            value = str(cdi_row.get(dbc_field) or "")
        else:
            value = str(getattr(cdi, yaml_field, "") or "")
        if value:
            variations[slot] = value
    return variations
