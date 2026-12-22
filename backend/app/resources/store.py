"""资源存储门面：YAML 真相源的读写 + registry.json 重建 + SQLite 缓存同步。"""

from __future__ import annotations

import json
from collections.abc import Sequence
from pathlib import Path
from typing import Any, cast

import yaml
from sqlalchemy import inspect, text
from sqlalchemy.orm import Session

from app.core.config import settings
from app.db.session import Base, SessionLocal, engine
from app.models.resource_registry import (
    ALL_RESOURCE_TYPES,
    RESOURCE_SPEC_BY_TYPE,
    RESOURCE_SPECS,
    SQLITE_TYPE_EXTRA_COLUMNS,
    TYPE_TO_DIR,
    plural_dir,
)
from app.resources.repository import (
    file_timestamps,
    iter_entries,
    list_resources_cached,
    load_yaml,
    resource_slug,
)
from app.schemas.resource import Resource

_ALL_PLURAL_DIRS = tuple(TYPE_TO_DIR.values())


def _ensure_dirs() -> None:
    settings.resources_dir.mkdir(parents=True, exist_ok=True)
    for sub in _ALL_PLURAL_DIRS:
        (settings.resources_dir / sub).mkdir(parents=True, exist_ok=True)
    settings.schemas_dir.mkdir(parents=True, exist_ok=True)


# tags 为公共列但按逗号拼接串落库，与类型特有列一起走扩展列赋值
SQLITE_EXTRA_COLUMNS = ("tags", *SQLITE_TYPE_EXTRA_COLUMNS)


def _sqlite_extra_value(attr: str, value: Any) -> Any:
    """Tags 为列表，落 SQLite Text 列时序列化为逗号拼接串。"""
    if attr == "tags" and isinstance(value, list):
        return ",".join(value)
    return value


def _yaml_path(resource_type: str, resource_id: int, slug: str) -> Path:
    plural = plural_dir(resource_type)
    filename = f"{resource_id:04d}-{slug}.yaml"
    return settings.resources_dir / plural / filename


def _save_yaml(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as f:
        yaml.safe_dump(data, f, allow_unicode=True, sort_keys=False)


def load_resource(resource_type: str, resource_id: int) -> Resource | None:
    """按类型与 ID 读取单个资源 YAML；不存在或类型未知返回 None。"""
    _ensure_dirs()
    spec = RESOURCE_SPEC_BY_TYPE.get(resource_type)
    if spec is None:
        return None
    dir_path = settings.resources_dir / spec.plural
    for path in dir_path.glob(f"{resource_id:04d}-*.yaml"):
        data = load_yaml(path)
        data["created_at"], data["updated_at"] = file_timestamps(path)
        return cast(Resource, spec.schema_cls(**data))
    return None


def list_resources(resource_type: str | None = None) -> list[Resource]:
    """全部资源（进程内缓存，外部 YAML 修改自动感知）。"""
    _ensure_dirs()
    results: list[Resource] = []
    types = [resource_type] if resource_type else list(ALL_RESOURCE_TYPES)
    for t in types:
        results.extend(list_resources_cached(t))
    return results


def save_resource(
    resource: Resource,
    *,
    filename_suffix: str | None = None,
    retire: Sequence[Path] | None = None,
    data: dict[str, Any] | None = None,
) -> Path:
    """写回 YAML（文件名 {id:04d}-{slug}），随后重建 registry 并同步 SQLite。

    ``data`` 为预渲染的紧凑载荷（如物品建档 ``item_adoption.to_yaml_dict``），
    缺省按全字段、别名（``class``）口径导出并剔除运行时派生键。
    ``retire`` 是该资源改名前的旧 YAML 路径集合：slug 随 model_folder 变化时新文件名
    不同，写回成功后精确退役旧文件（不用 glob，避免误删同 id 的其他文件）。
    """
    _ensure_dirs()
    if data is None:
        data = resource.model_dump(by_alias=True, exclude_none=False, mode="json")
        data.pop("resource_type", None)
        data.pop("created_at", None)
        data.pop("updated_at", None)
    path = _yaml_path(resource.resource_type, resource.id, resource_slug(resource))
    if filename_suffix:
        path = path.with_name(f"{path.stem}-{filename_suffix}{path.suffix}")
    _save_yaml(path, data)
    if retire:
        for old in retire:
            if old.exists() and not old.samefile(path):
                old.unlink()
    _update_registry()
    _sync_to_sqlite(resource)
    return path


def delete_resource(resource_type: str, resource_id: int) -> bool:
    """删除资源 YAML 并同步 registry 与 SQLite；返回是否删到了文件。"""
    _ensure_dirs()
    plural = plural_dir(resource_type)
    dir_path = settings.resources_dir / plural
    for path in dir_path.glob(f"{resource_id:04d}-*.yaml"):
        path.unlink()
        _update_registry()
        _remove_from_sqlite(resource_type, resource_id)
        return True
    return False


def _update_registry() -> None:
    """重建 registry.json（经进程内缓存，仅重析被外部修改的文件）。"""
    registry: dict[str, Any] = {
        "version": "1.0",
        "counts": dict.fromkeys(_ALL_PLURAL_DIRS, 0),
    }
    for plural in _ALL_PLURAL_DIRS:
        registry[plural] = []
    for resource_type in ALL_RESOURCE_TYPES:
        plural = TYPE_TO_DIR[resource_type]
        counts = cast(dict[str, int], registry["counts"])
        for path, obj in iter_entries(resource_type):
            counts[plural] += 1
            cast(list[dict[str, Any]], registry[plural]).append(
                {
                    "id": obj.id,
                    "name": obj.official_db.name or resource_slug(obj),
                    "model_folder": obj.model_folder,
                    "file": str(path.relative_to(settings.project_root)),
                    "debug_status": obj.debug_status.value,
                    "added_status": obj.added_status.value,
                }
            )
    settings.registry_file.parent.mkdir(parents=True, exist_ok=True)
    with settings.registry_file.open("w", encoding="utf-8") as f:
        json.dump(registry, f, ensure_ascii=False, indent=2)


def init_db() -> None:
    """建表并执行存量库的状态列迁移。"""
    Base.metadata.create_all(bind=engine)
    _migrate_status_columns()


def _migrate_status_columns() -> None:
    """存量库迁移：布尔状态列 debug_passed/added → 三态列 debug_status/added_status。

    旧布尔值无法区分「调试不通过」与「待调试」，迁移时按等价映射回填：
    调试通过 → passed；已添加且调试通过 → official；已添加但未调试通过 → testing。
    """
    # 列信息必须在写事务之外读取：inspector 用独立连接，事务内读会撞上 SQLite 写锁
    inspector = inspect(engine)
    existing_tables = set(inspector.get_table_names())
    table_columns = {
        spec.plural: {col["name"] for col in inspector.get_columns(spec.plural)}
        for spec in RESOURCE_SPECS
        if spec.plural in existing_tables
    }
    with engine.begin() as conn:
        for table, columns in table_columns.items():
            if "debug_status" not in columns:
                conn.execute(text(f"ALTER TABLE {table} ADD COLUMN debug_status VARCHAR(16)"))
            if "added_status" not in columns:
                conn.execute(text(f"ALTER TABLE {table} ADD COLUMN added_status VARCHAR(16)"))
            if "debug_passed" in columns:
                conn.execute(
                    text(
                        f"UPDATE {table} SET debug_status = "
                        "CASE WHEN debug_passed = 1 THEN 'passed' ELSE 'pending' END "
                        "WHERE debug_status IS NULL"
                    )
                )
                conn.execute(text(f"ALTER TABLE {table} DROP COLUMN debug_passed"))
            if "added" in columns:
                conn.execute(
                    text(
                        f"UPDATE {table} SET added_status = CASE "
                        "WHEN added = 0 THEN 'not_added' "
                        "WHEN debug_status = 'passed' THEN 'official' "
                        "ELSE 'testing' END WHERE added_status IS NULL"
                    )
                )
                conn.execute(text(f"ALTER TABLE {table} DROP COLUMN added"))


def _sync_to_sqlite(resource: Resource) -> None:
    init_db()
    db = SessionLocal()
    try:
        spec = RESOURCE_SPEC_BY_TYPE.get(resource.resource_type)
        if spec is None:
            raise ValueError(f"未知资源类型：{resource.resource_type}")
        model_cls = spec.orm_cls
        data = resource.model_dump(exclude_none=False, mode="json")
        data.pop("resource_type", None)
        data.pop("created_at", None)
        data.pop("updated_at", None)
        existing = db.query(model_cls).filter(model_cls.id == resource.id).first()
        if existing:
            existing.model_folder = resource.model_folder
            existing.preview_image = resource.preview_image
            existing.debug_status = resource.debug_status.value
            existing.added_status = resource.added_status.value
            existing.raw_yaml = yaml.safe_dump(data, allow_unicode=True, sort_keys=False)
            for attr in SQLITE_EXTRA_COLUMNS:
                if hasattr(existing, attr) and attr in data:
                    setattr(existing, attr, _sqlite_extra_value(attr, data[attr]))
        else:
            kwargs: dict[str, Any] = {
                "id": resource.id,
                "model_folder": resource.model_folder,
                "preview_image": resource.preview_image,
                "debug_status": resource.debug_status.value,
                "added_status": resource.added_status.value,
                "raw_yaml": yaml.safe_dump(data, allow_unicode=True, sort_keys=False),
            }
            for attr in SQLITE_EXTRA_COLUMNS:
                if hasattr(model_cls, attr) and attr in data:
                    kwargs[attr] = _sqlite_extra_value(attr, data[attr])
            db.add(model_cls(**kwargs))
        db.commit()
    finally:
        db.close()


def _remove_from_sqlite(resource_type: str, resource_id: int) -> None:
    db = SessionLocal()
    try:
        spec = RESOURCE_SPEC_BY_TYPE.get(resource_type)
        if spec is None:
            return
        db.query(spec.orm_cls).filter(spec.orm_cls.id == resource_id).delete()
        db.commit()
    finally:
        db.close()


def sync_all_to_sqlite() -> None:
    """清空缓存表后从全部 YAML 重建 SQLite（启动/全量同步用）。"""
    init_db()
    db = SessionLocal()
    try:
        for spec in RESOURCE_SPECS:
            model_cls, schema_cls = spec.orm_cls, spec.schema_cls
            db.query(model_cls).delete()
            dir_path = settings.resources_dir / spec.plural
            for path in sorted(dir_path.glob("*.yaml")):
                data = load_yaml(path)
                obj = schema_cls(**data)
                data_dump = obj.model_dump(exclude_none=False, mode="json")
                data_dump.pop("resource_type", None)
                data_dump.pop("created_at", None)
                data_dump.pop("updated_at", None)
                kwargs: dict[str, Any] = {
                    "id": obj.id,
                    "model_folder": obj.model_folder,
                    "preview_image": obj.preview_image,
                    "debug_status": obj.debug_status.value,
                    "added_status": obj.added_status.value,
                    "raw_yaml": yaml.safe_dump(data_dump, allow_unicode=True, sort_keys=False),
                }
                for attr in SQLITE_EXTRA_COLUMNS:
                    if hasattr(model_cls, attr) and attr in data_dump:
                        kwargs[attr] = _sqlite_extra_value(attr, data_dump[attr])
                db.add(model_cls(**kwargs))
        db.commit()
    finally:
        db.close()


def get_db_session() -> Session:
    """直接拿一个 SQLite 会话（不走 FastAPI 依赖）。"""
    return SessionLocal()
