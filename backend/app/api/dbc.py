"""DBC 只读查询 REST API 路由。"""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Query

from app.dbc import annotation, query, reader
from app.dbc.record_filter import DbcInvalidQueryError, RecordFilter
from app.resources.store import list_resources
from app.schemas.dbc import (
    DbcFileListOut,
    DbcNextFreeIdOut,
    DbcRecordDetailAnnotatedOut,
    DbcRecordPageAnnotatedOut,
    ItemDisplayInfoEntry,
    ItemDisplayInfoPage,
    SpellIconCandidate,
    SpellIconLookupOut,
)
from app.schemas.resource import Mount

router = APIRouter(prefix="/api/dbc", tags=["dbc"])


@router.get("/item-display-info")
def search_item_display_info(
    search: str = Query(
        "", max_length=100, description="搜索词：纯数字按 ID 匹配，否则按图标名匹配"
    ),
    limit: int = Query(60, ge=1, le=200, description="每页数量"),
    offset: int = Query(0, ge=0, description="偏移量"),
) -> ItemDisplayInfoPage:
    """分页搜索 ItemDisplayInfo.dbc 记录（供 Display ID 选择器使用）。"""
    items, total = query.search_item_display_info(search, limit=limit, offset=offset)
    return ItemDisplayInfoPage(items=items, total=total)


@router.get("/item-display-info/{record_id}")
def get_item_display_info(record_id: int) -> ItemDisplayInfoEntry:
    """按 ID 精确查询单条 ItemDisplayInfo 记录。"""
    entry = query.get_item_display_info(record_id)
    if entry is None:
        raise HTTPException(
            status_code=404,
            detail=f"ItemDisplayInfo 记录不存在：{record_id}",
        )
    return entry


@router.get("/files", response_model=DbcFileListOut)
def list_dbc_files() -> DbcFileListOut:
    """列出全部 DBC 文件（名称、大小、记录数、schema 注册状态、文件头信息）。"""
    try:
        return DbcFileListOut.model_validate(reader.list_dbc_files())
    except OSError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.get("/spell-icon/lookup", response_model=SpellIconLookupOut)
def lookup_spell_icon(
    name: str = Query(
        ..., min_length=1, max_length=100, description="图标名，如 inv_ardenwealdstagmount_blue"
    ),
    limit: int = Query(10, ge=1, le=50, description="模糊候选上限"),
) -> SpellIconLookupOut:
    """按图标名反查 SpellIcon.dbc 的记录 ID。

    精确命中用于直接填入 YAML 的 dbc.spell.icon_id；
    模糊候选用于图标名拼写有出入时给出备选。
    """
    try:
        exact_ids = query.lookup_spell_icon_ids(name)
        candidates = query.search_spell_icon_candidates(name, limit=limit)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    exact_set = set(exact_ids)
    return SpellIconLookupOut(
        icon_name=name,
        exact_ids=exact_ids,
        candidates=[
            SpellIconCandidate(id=record_id, name=candidate_name, exact=record_id in exact_set)
            for record_id, candidate_name in candidates
        ],
    )


@router.get("/{file}/next-free-id", response_model=DbcNextFreeIdOut)
def next_free_id(
    file: str,
    start: int = Query(90000, ge=1, description="起始 ID（含）"),
) -> DbcNextFreeIdOut:
    """探测指定 DBC 文件从 start 起的第一个空闲 ID。

    除 DBC 已占用 ID 外，还合并所有坐骑 YAML 已声明的自建 vehicle_id，
    避免并发选号时与尚未写回 DBC 的占用撞号。
    """
    reserved: set[int] = set()
    if file.removesuffix(".dbc") == "Vehicle":
        for mount in list_resources("mount"):
            if isinstance(mount, Mount) and mount.vehicle is not None:
                reserved.add(mount.vehicle.vehicle_id)
    try:
        free_id = query.next_free_id(file, start, reserved=reserved)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return DbcNextFreeIdOut(file=file, start=start, next_free_id=free_id)


@router.get("/{file}/records", response_model=DbcRecordPageAnnotatedOut)
def query_dbc_records(
    file: str,
    page: int = Query(1, ge=1, description="页码"),
    page_size: int = Query(20, ge=1, le=100, description="每页数量"),
    field: str | None = Query(None, max_length=100, description="过滤字段名"),
    op: str = Query("eq", description="过滤操作符：eq/contains/gt/lt"),
    value: str | None = Query(None, max_length=200, description="过滤值"),
) -> DbcRecordPageAnnotatedOut:
    """分页查询指定 DBC 文件的记录（可选单字段过滤），附字段元数据与来源资源标注。"""
    try:
        result = reader.query_records(
            file,
            page=page,
            page_size=page_size,
            record_filter=RecordFilter(field, value, op) if field is not None else None,
        )
    except reader.DbcFileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except reader.DbcUnreadableError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except DbcInvalidQueryError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    record_ids = [item["_record_id"] for item in result["items"]]
    result["annotations"] = annotation.get_annotations(file, record_ids)
    return DbcRecordPageAnnotatedOut.model_validate(result)


@router.get("/{file}/records/{record_id}", response_model=DbcRecordDetailAnnotatedOut)
def get_dbc_record(file: str, record_id: int) -> DbcRecordDetailAnnotatedOut:
    """查询单条 DBC 记录的全字段详情（名称/类型/值 + 来源资源标注）。"""
    try:
        result = reader.get_record(file, record_id)
    except reader.DbcFileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except reader.DbcUnreadableError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    if result is None:
        raise HTTPException(status_code=404, detail=f"记录不存在：{file} #{record_id}")

    result["resources"] = annotation.get_record_annotation(file, record_id)
    return DbcRecordDetailAnnotatedOut.model_validate(result)
