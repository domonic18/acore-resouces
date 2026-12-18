"""玩家补丁下载与管理路由（分发站能力并入本系统）。

玩家端点仅需登录（viewer 即玩家）；批次管理端点仅 admin。
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from app.core.security import AuthUser, require_admin
from app.schemas.dist import (
    DistAdminBatchesOut,
    DistBatchDeleteOut,
    DistBatchMeta,
    DistChangelogOut,
    DistTreeNode,
)
from app.services import patch_paths
from app.services.dist_site import (
    BatchNotFoundError,
    DistSiteError,
    build_dist_tree,
    delete_batch,
    get_batch,
    list_admin_batches,
    list_debug_batches,
    read_changelog,
    resolve_debug_download,
    resolve_download,
    update_batch_meta,
)

router = APIRouter(prefix="/api/dist", tags=["dist"])


@router.get("/tree", response_model=DistTreeNode)
def dist_tree() -> dict[str, Any]:
    """玩家下载树：批次目录 + MPQ 文件节点。"""
    return build_dist_tree()


@router.get("/changelog/{batch}", response_model=DistChangelogOut)
def dist_changelog(batch: str) -> DistChangelogOut:
    """批次玩家公告（Markdown）。"""
    try:
        content = read_changelog(batch)
    except BatchNotFoundError as e:
        raise HTTPException(404, str(e)) from e
    return DistChangelogOut(batch=batch, changelog=content)


@router.get("/download/{path:path}")
def dist_download(path: str) -> FileResponse:
    """下载 dist 下的 MPQ 补丁（attachment）。

    路径穿越、目录与非 .mpq 一律拒绝；前端经 fetch + Authorization 头
    以 blob 方式触发下载，token 不再进入 URL。
    """
    try:
        target = resolve_download(path)
    except DistSiteError as e:
        raise HTTPException(403, str(e)) from e
    return FileResponse(target, media_type="application/octet-stream", filename=target.name)


@router.get("/debug/batches")
def dist_debug_batches() -> dict[str, Any]:
    """调试补丁批次清单（workspace/mpq 构建产物，测试下载用）。"""
    return {"batches": list_debug_batches()}


@router.get("/debug/download/{batch}")
def dist_debug_download(batch: str, filename: str | None = None) -> FileResponse:
    """下载调试补丁（构建产物，未发布）。

    ``filename`` 参数可选保存名（``patch-zhCN-[1-9].mpq``），测试者可用
    客户端会加载的编号名直接保存，省去手动改名。
    """
    try:
        target, save_name = resolve_debug_download(batch, filename)
    except BatchNotFoundError as e:
        raise HTTPException(404, str(e)) from e
    except DistSiteError as e:
        raise HTTPException(403, str(e)) from e
    return FileResponse(target, media_type="application/octet-stream", filename=save_name)


@router.get("/batches", response_model=DistAdminBatchesOut)
def dist_admin_batches(_admin: AuthUser = Depends(require_admin)) -> DistAdminBatchesOut:
    """全部批次（含未上架/损坏），admin 视角。"""
    data = list_admin_batches()
    return DistAdminBatchesOut(
        batches=[DistBatchMeta.model_validate(b) for b in data["batches"]],
        orphans=list(data["orphans"]),
    )


def _require_valid_batch(batch: str) -> None:
    if not patch_paths.is_batch_name(batch):
        raise HTTPException(404, f"非法批次名：{batch}")


class DistMetaUpdateRequest(BaseModel):
    """更新批次元数据请求。"""

    changelog: str | None = None
    mount_count: int | None = Field(None, ge=0)
    file_count: int | None = Field(None, ge=0)
    generated_at: str | None = None


@router.patch("/batches/{batch}", response_model=DistBatchMeta)
def dist_update_batch_meta(
    batch: str,
    body: DistMetaUpdateRequest,
    _admin: AuthUser = Depends(require_admin),
) -> DistBatchMeta:
    """改批次元数据（changelog 等），不动 MPQ。"""
    _require_valid_batch(batch)
    updates = {k: v for k, v in body.model_dump().items() if v is not None}
    if not updates:
        raise HTTPException(400, "没有要更新的字段")
    try:
        return DistBatchMeta.model_validate(update_batch_meta(batch, updates))
    except BatchNotFoundError as e:
        raise HTTPException(404, str(e)) from e
    except DistSiteError as e:
        raise HTTPException(409, str(e)) from e


@router.delete("/batches/{batch}", response_model=DistBatchDeleteOut)
def dist_delete_batch(batch: str, _admin: AuthUser = Depends(require_admin)) -> DistBatchDeleteOut:
    """下线批次：删除 dist 下整个批次目录，玩家立即不可见。"""
    _require_valid_batch(batch)
    try:
        get_batch(batch)
    except BatchNotFoundError as e:
        raise HTTPException(404, str(e)) from e
    return DistBatchDeleteOut.model_validate(delete_batch(batch))
