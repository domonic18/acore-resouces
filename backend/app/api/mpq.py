"""MPQ 档案浏览与清理 REST API 路由。"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException, Query

from app.dbc import reader
from app.dbc.record_filter import DbcInvalidQueryError, RecordFilter
from app.patches import mpq_inspector, mpq_obfuscator
from app.schemas.dbc import DbcRecordDetail, DbcRecordPage
from app.schemas.mpq import (
    MpqArchiveDeleteOut,
    MpqArchiveList,
    MpqChangelogOut,
    MpqFilePreviewOut,
    MpqFilesOut,
    MpqObfuscateOut,
)

router = APIRouter(prefix="/api/mpq", tags=["mpq"])


@router.get("/archives", response_model=MpqArchiveList)
def list_mpq_archives_endpoint() -> MpqArchiveList:
    """列出 workspace/mpq 与 workspace/dist 下全部 MPQ 档案（含混淆等级）。"""
    return MpqArchiveList.model_validate(mpq_inspector.list_archives())


@router.delete("/archives/{archive:path}", response_model=MpqArchiveDeleteOut)
def delete_mpq_archive(archive: str) -> MpqArchiveDeleteOut:
    """删除一个 MPQ 档案及其批次元数据。

    只删 workspace/mpq|dist 下的批次目录，不触碰资源真相源与源 DBC。
    引用该批次的补丁任务会退回「待构建」，产物登记同步清空。
    """
    try:
        return MpqArchiveDeleteOut.model_validate(mpq_inspector.delete_archive(archive))
    except mpq_inspector.MpqArchiveNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.post("/archives/{archive:path}/obfuscate", response_model=MpqObfuscateOut)
def obfuscate_mpq_archive(archive: str) -> MpqObfuscateOut:
    """对 workspace/mpq 下的一个批次档案执行 basic 混淆（剥除内部清单）。

    dist 已上架档案拒绝混淆：发布后构建侧档案已移走，须重新构建
    （勾选混淆）并发布新补丁，再下架旧批次。
    """
    try:
        return MpqObfuscateOut.model_validate(mpq_obfuscator.obfuscate_archive(archive))
    except mpq_inspector.MpqArchiveNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except mpq_obfuscator.MpqObfuscationError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except mpq_inspector.MpqInspectionError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.get("/files", response_model=MpqFilesOut, response_model_exclude_unset=True)
def list_mpq_files_endpoint(
    archive: str = Query(..., max_length=300, description="档案工作区相对路径"),
    prefix: str = Query("", max_length=500, description="档案内目录前缀"),
    search: str | None = Query(None, max_length=200, description="路径搜索词"),
) -> MpqFilesOut:
    """列出档案内容：prefix 一级子项（懒加载层级树）或 search 扁平匹配。"""
    try:
        return MpqFilesOut.model_validate(
            mpq_inspector.list_files(archive, prefix=prefix, search=search)
        )
    except mpq_inspector.MpqArchiveNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except mpq_inspector.MpqInvalidPathError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except mpq_inspector.MpqInspectionError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.get("/changelog", response_model=MpqChangelogOut)
def read_mpq_changelog_endpoint(
    archive: str = Query(..., max_length=300, description="档案工作区相对路径"),
) -> MpqChangelogOut:
    """读取批次变更日志（changelog.md，AI 起草或模板回退生成）。"""
    try:
        return MpqChangelogOut.model_validate(mpq_inspector.read_changelog(archive))
    except mpq_inspector.MpqArchiveNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except mpq_inspector.MpqFileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.get("/file", response_model=MpqFilePreviewOut, response_model_exclude_unset=True)
def read_mpq_file_endpoint(
    archive: str = Query(..., max_length=300, description="档案工作区相对路径"),
    path: str = Query(..., max_length=500, description="档案内文件路径"),
) -> MpqFilePreviewOut:
    """提取单个文件并按扩展名分发内容预览（text/blp/dbc/binary）。"""
    try:
        result: dict[str, Any] = mpq_inspector.read_file_preview(archive, path)
    except mpq_inspector.MpqArchiveNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except mpq_inspector.MpqFileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except mpq_inspector.MpqInvalidPathError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except mpq_inspector.MpqInspectionError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    cache_path = result.get("cache_path")
    if cache_path:
        if result["kind"] == "blp":
            result["preview_url"] = f"/api/preview/blp/{cache_path}"
        elif result["kind"] == "binary":
            result["download_url"] = f"/api/preview/file/{cache_path}"
    return MpqFilePreviewOut.model_validate(result)


@router.get("/file/records", response_model=DbcRecordPage)
def query_mpq_dbc_records_endpoint(
    archive: str = Query(..., max_length=300, description="档案工作区相对路径"),
    path: str = Query(..., max_length=500, description="档案内 DBC 文件路径"),
    page: int = Query(1, ge=1, description="页码"),
    page_size: int = Query(20, ge=1, le=100, description="每页数量"),
    field: str | None = Query(None, max_length=100, description="过滤字段名"),
    op: str = Query("eq", description="过滤操作符：eq/contains/gt/lt"),
    value: str | None = Query(None, max_length=200, description="过滤值"),
) -> DbcRecordPage:
    """分页查询档案内 DBC 文件的记录（复用 dbc_reader，无来源标注）。"""
    try:
        target = mpq_inspector.extract_file(archive, path)
        return DbcRecordPage.model_validate(
            reader.query_records(
                target.name,
                page=page,
                page_size=page_size,
                record_filter=RecordFilter(field, value, op) if field is not None else None,
                base_dir=target.parent,
            )
        )
    except mpq_inspector.MpqArchiveNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except mpq_inspector.MpqFileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except mpq_inspector.MpqInvalidPathError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except mpq_inspector.MpqInspectionError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except reader.DbcFileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except reader.DbcUnreadableError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except DbcInvalidQueryError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/file/record", response_model=DbcRecordDetail)
def get_mpq_dbc_record_endpoint(
    archive: str = Query(..., max_length=300, description="档案工作区相对路径"),
    path: str = Query(..., max_length=500, description="档案内 DBC 文件路径"),
    record_id: int = Query(..., description="记录 ID（或行号）"),
) -> DbcRecordDetail:
    """查询单条 DBC 记录全字段详情（复用 dbc_reader，无来源标注）。"""
    try:
        target = mpq_inspector.extract_file(archive, path)
        result = reader.get_record(target.name, record_id, base_dir=target.parent)
    except mpq_inspector.MpqArchiveNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except mpq_inspector.MpqFileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except mpq_inspector.MpqInvalidPathError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except mpq_inspector.MpqInspectionError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except reader.DbcFileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except reader.DbcUnreadableError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    if result is None:
        raise HTTPException(status_code=404, detail=f"记录不存在：{path} #{record_id}")
    return DbcRecordDetail.model_validate(result)
