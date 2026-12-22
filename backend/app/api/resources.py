"""资源 REST API 路由。"""

from __future__ import annotations

from typing import Any, Literal

from fastapi import APIRouter, HTTPException, Query
from pydantic import TypeAdapter, ValidationError

from app.audit.mount_flow import get_mount_flow_state
from app.models.resource_registry import ResourceSpec, get_spec
from app.preview.asset_resolver import resolve_resource_assets
from app.resources import store as resource_store
from app.resources.update import (
    DuplicateResourceIdError,
    ResourceNotFoundError,
    update_resource_fields,
)
from app.resources.validation import (
    ID_CHECKED_RESOURCE_TYPES,
    build_duplicate_issue_map,
    check_duplicate_resource_ids,
    check_resource_relationships,
    compute_required_fields,
    duplicate_issues_to_out,
    relationship_checks_to_out,
    resource_key,
)
from app.schemas.flow import ResourceFlowStateOut, ResourceRelationshipReportOut
from app.schemas.patch import PreviewAssetFile
from app.schemas.resource import AddedStatus, DebugStatus, Resource
from app.schemas.resource_response import (
    ResourceAssetsOut,
    ResourceListOut,
    ResourceOut,
    ResourceOutUnion,
)
from app.schemas.resource_update import IconUpdateRequest, ResourceUpdateRequest

router = APIRouter(prefix="/api/resources", tags=["resources"])

_RESPONSE_ADAPTER: TypeAdapter[ResourceOutUnion] = TypeAdapter(ResourceOut)


def _require_spec(resource_type: str) -> ResourceSpec:
    """路由入口：未知 resource_type 直接 404，避免空类型穿透到存储层。"""
    spec = get_spec(resource_type)
    if spec is None:
        raise HTTPException(status_code=404, detail=f"未知资源类型：{resource_type}")
    return spec


def _resource_response(
    resource: Resource,
    duplicate_issues: list[dict[str, Any]] | None = None,
) -> ResourceOutUnion:
    data = resource.model_dump(by_alias=True)
    data["duplicate_issues"] = duplicate_issues or []
    return _RESPONSE_ADAPTER.validate_python(data)


@router.get("/{resource_type}", response_model=ResourceListOut)
def list_resources(
    resource_type: str,
    search: str | None = Query(None, description="关键词搜索"),
    added_status: AddedStatus | None = Query(None, description="补丁添加状态"),
    debug_status: DebugStatus | None = Query(None, description="客户端实测状态"),
    page: int = Query(1, ge=1, description="页码"),
    page_size: int = Query(20, ge=1, le=100, description="每页数量"),
    sort_by: str | None = Query(None, description="排序字段，如 updated_at"),
    sort_order: str = Query("desc", description="排序方向：asc 或 desc"),
) -> ResourceListOut:
    """分页列出资源。"""
    _require_spec(resource_type)
    resources = resource_store.list_resources(resource_type)

    duplicate_issue_map: dict[tuple[int, str], list[dict[str, Any]]] = {}
    if resource_type in ID_CHECKED_RESOURCE_TYPES:
        # 坐骑与变装共享 DBC / 物品 ID 空间，重复检查跨类型进行
        all_resources = resource_store.list_resources()
        duplicate_issue_map = build_duplicate_issue_map(
            all_resources,
            check_duplicate_resource_ids(all_resources),
        )

    if search:
        search_lower = search.lower()
        resources = [
            r
            for r in resources
            if (r.model_folder and search_lower in r.model_folder.lower())
            or (r.official_db.name and search_lower in r.official_db.name.lower())
            or (r.notes and search_lower in r.notes.lower())
        ]

    if added_status is not None:
        resources = [r for r in resources if r.added_status == added_status]
    if debug_status is not None:
        resources = [r for r in resources if r.debug_status == debug_status]

    if sort_by:
        reverse = sort_order.lower() == "desc"

        def _sort_key(r: Resource) -> tuple[bool, Any]:
            value = getattr(r, sort_by, None)
            return (value is None, value)

        resources.sort(key=_sort_key, reverse=reverse)

    total = len(resources)
    start = (page - 1) * page_size
    end = start + page_size
    items = resources[start:end]

    return ResourceListOut(
        total=total,
        page=page,
        page_size=page_size,
        items=[
            _resource_response(
                r,
                duplicate_issue_map.get(resource_key(r)),
            )
            for r in items
        ],
    )


@router.get("/{resource_type}/{resource_id}", response_model=ResourceOut)
def get_resource(
    resource_type: str,
    resource_id: int,
) -> ResourceOutUnion:
    """获取单个资源详情。"""
    _require_spec(resource_type)
    resource = resource_store.load_resource(resource_type, resource_id)
    if not resource:
        raise HTTPException(
            status_code=404,
            detail=f"未找到 {resource_type} ID={resource_id}",
        )
    return _resource_response(resource)


@router.get(
    "/{resource_type}/{resource_id}/relationships", response_model=ResourceRelationshipReportOut
)
def get_resource_relationships(
    resource_type: str,
    resource_id: int,
) -> ResourceRelationshipReportOut:
    """获取资源的跨数据源关联校验结果与全局唯一 ID 冲突。

    这是关联校验的唯一实现入口——CLI 与界面共用同一份判定口径。
    """
    _require_spec(resource_type)
    resource = resource_store.load_resource(resource_type, resource_id)
    if resource is None:
        raise HTTPException(404, f"未找到 {resource_type} ID={resource_id}")

    relationships = relationship_checks_to_out(check_resource_relationships(resource))
    all_resources = resource_store.list_resources(resource_type)
    if resource_type in ID_CHECKED_RESOURCE_TYPES:
        all_resources = resource_store.list_resources()
    duplicates = duplicate_issues_to_out(
        check_duplicate_resource_ids(all_resources, focus_resource=resource),
        all_resources,
    )
    required_fields = compute_required_fields(resource)

    overall: Literal["ok", "mismatch", "missing"]
    if relationships and all(check.status == "ok" for check in relationships):
        overall = "ok"
    elif any(check.status == "mismatch" for check in relationships):
        overall = "mismatch"
    else:
        overall = "missing"

    return ResourceRelationshipReportOut(
        resource_type=resource_type,
        resource_id=resource_id,
        overall_status=overall,
        relationships=relationships,
        duplicates=duplicates,
        required_fields=required_fields,
    )


@router.get("/{resource_type}/{resource_id}/flow", response_model=ResourceFlowStateOut)
def get_resource_flow(
    resource_type: str,
    resource_id: int,
) -> ResourceFlowStateOut:
    """获取资源在坐骑生产流程中的位置与各步状态。"""
    spec = _require_spec(resource_type)
    resource = resource_store.load_resource(resource_type, resource_id)
    if resource is None:
        raise HTTPException(404, f"未找到 {resource_type} ID={resource_id}")
    if not spec.supports_flow:
        raise HTTPException(400, f"流程状态不支持 {resource_type} 类型")
    return get_mount_flow_state(resource)


@router.put("/{resource_type}/{resource_id}", response_model=ResourceOut)
def update_resource(
    resource_type: str,
    resource_id: int,
    body: ResourceUpdateRequest,
) -> ResourceOutUnion:
    """更新资源基础字段。"""
    _require_spec(resource_type)
    try:
        resource = update_resource_fields(resource_type, resource_id, body)
    except ResourceNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except DuplicateResourceIdError as exc:
        raise HTTPException(
            status_code=400,
            detail={"error": "duplicate_id", "issues": exc.issues},
        ) from exc
    except ValidationError as exc:
        raise HTTPException(
            status_code=400,
            detail={"error": "validation_error", "message": str(exc)},
        ) from exc
    return _resource_response(resource)


@router.put("/{resource_type}/{resource_id}/icon", response_model=ResourceOut)
def update_resource_icon(
    resource_type: str,
    resource_id: int,
    body: IconUpdateRequest,
) -> ResourceOutUnion:
    """更新资源的图标字段。"""
    spec = _require_spec(resource_type)
    resource = resource_store.load_resource(resource_type, resource_id)
    if not resource:
        raise HTTPException(
            status_code=404,
            detail=f"未找到 {resource_type} ID={resource_id}",
        )
    resource.official_db.icon_name = body.icon_name
    if spec.writes_spell_icon:
        resource.official_db.spell_icon_name = body.icon_name
    resource_store.save_resource(resource)
    return _resource_response(resource)


@router.get("/{resource_type}/{resource_id}/assets", response_model=ResourceAssetsOut)
def get_resource_assets(
    resource_type: str,
    resource_id: int,
) -> ResourceAssetsOut:
    """获取指定资源的文件树、贴图关联与图标。"""
    _require_spec(resource_type)
    resource = resource_store.load_resource(resource_type, resource_id)
    if not resource:
        raise HTTPException(
            status_code=404,
            detail=f"未找到 {resource_type} ID={resource_id}",
        )

    assets = resolve_resource_assets(resource, include_native_preview=True)
    return ResourceAssetsOut(
        model_folder=assets.model_folder,
        resource_dir=str(assets.resource_dir),
        exists=assets.resource_dir.exists(),
        m2_files=[
            PreviewAssetFile(name=f.name, relative_path=f.relative_path, file_type=f.file_type)
            for f in assets.m2_files
        ],
        texture_files=[
            PreviewAssetFile(name=f.name, relative_path=f.relative_path, file_type=f.file_type)
            for f in assets.texture_files
        ],
        image_files=[
            PreviewAssetFile(name=f.name, relative_path=f.relative_path, file_type=f.file_type)
            for f in assets.image_files
        ],
        icon_files=[
            PreviewAssetFile(name=f.name, relative_path=f.relative_path, file_type=f.file_type)
            for f in assets.icon_files
        ],
        matched_textures=[
            PreviewAssetFile(name=f.name, relative_path=f.relative_path, file_type=f.file_type)
            for f in assets.matched_textures
        ],
        anim_files=[
            PreviewAssetFile(name=f.name, relative_path=f.relative_path, file_type=f.file_type)
            for f in assets.anim_files
        ],
    )
