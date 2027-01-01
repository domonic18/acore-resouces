"""API JSON 响应形状契约 + response_model 覆盖门禁。

形状测试逐路由钉死「当前」JSON 键集（含条件键的有无），是给全部路由补 Pydantic
response_model 的安全网：补模型前后输出必须零差异；门禁测试保证新增路由不能再
以 ``dict[str, Any]`` 逃过契约。
"""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path
from types import UnionType
from typing import Annotated, Any, Union, get_args, get_origin

import pytest
from fastapi import routing
from fastapi.testclient import TestClient
from pydantic import BaseModel

from app.api.deps import get_current_user, require_admin
from app.auth import service
from app.auth.security import AuthUser
from app.core.config import settings
from app.main import app
from app.patches import mpq_inspector
from app.schemas.resource import Item, Mount, Pet, ResourceBase
from app.site import service as site_service
from tests.factories import (
    make_batch_dir,
    make_item,
    make_mount,
    make_pet,
    make_wdbc,
    write_job,
    write_m2,
    write_resource,
    write_skin,
)
from wow_dbc_tool import FieldDef, SchemaRegistry

client = TestClient(app)

# 路由响应在 YAML 字段之外附加的展示字段
_RESOURCE_RESPONSE_EXTRAS = {"name", "duplicate_issues", "in_lineup", "stage", "stage_label"}
_M2_METADATA_KEYS = {
    "version",
    "name",
    "file_size",
    "vertices_count",
    "animations_count",
    "textures_count",
    "geosets_count",
    "partial",
    "partial_reason",
    "textures",
    "texture_lookups",
    "skin_files",
}
_MPQ_ARCHIVE_KEYS = {
    "name",
    "batch",
    "source",
    "rel_path",
    "abs_path",
    "size",
    "mtime",
    "obfuscation",
    "file_count",
    "has_manifest",
    "has_changelog",
    "published",
    "mode",
}
_MPQ_FILES_KEYS = {"archive", "rel_path", "source", "obfuscation", "total_files", "entries"}
_TEST_DBC_SCHEMA = [FieldDef("ID", "uint32", 0)] + [
    FieldDef(f"F{i}", "uint32", 4 * i) for i in range(1, 8)
]


@pytest.fixture
def model_dir(resource_workspace: dict[str, Path]) -> Path:
    """在临时 sources 下建一个带 M2 + skin + 贴图 的坐骑模型目录。"""
    target = resource_workspace["sources"] / "mounts" / "contract-mount"
    target.mkdir(parents=True)
    write_m2(target / "contractmount.m2", textures=[(0, "contractmount.blp")])
    write_skin(target / "contractmount00.skin")
    (target / "contractmount.blp").write_bytes(b"BLP1")
    return target


@pytest.fixture
def admin_override(monkeypatch: pytest.MonkeyPatch) -> Any:
    """所有需要登录/管理员的依赖都替换成同一个 admin 身份，服务层写操作替身为空。"""
    admin = AuthUser(account_id=1, username="admin", role="admin", permissions=frozenset())
    app.dependency_overrides[get_current_user] = lambda: admin
    app.dependency_overrides[require_admin] = lambda: admin
    monkeypatch.setattr(service, "logout", lambda db, account_id: None)
    monkeypatch.setattr(service, "delete_user", lambda db, account_id, acting_username: None)
    monkeypatch.setattr(service, "change_own_password", lambda db, account_id, old, new: None)
    yield admin
    app.dependency_overrides.clear()


@pytest.fixture(autouse=True)
def _register_test_schema():
    """契约测试用的 8 × uint32 DBC（make_wdbc 缺省即此布局）。"""
    SchemaRegistry.register("Mount.dbc", _TEST_DBC_SCHEMA)


# -- 门禁 -----------------------------------------------------------------------


def _is_contract_type(type_: Any) -> bool:
    if get_origin(type_) is Annotated:
        return _is_contract_type(get_args(type_)[0])
    if not isinstance(type_, type):
        origin, args = get_origin(type_), get_args(type_)
        if origin is list:
            return bool(args) and all(
                isinstance(arg, type) and issubclass(arg, (BaseModel, str)) for arg in args
            )
        if origin in (Union, UnionType):
            return bool(args) and all(_is_contract_type(arg) for arg in args)
        return False
    return issubclass(type_, BaseModel)


def _iter_api_routes(routes: list[Any]) -> Iterator[routing.APIRoute]:
    """展平 app.routes：FastAPI 0.139 起 include_router 以 _IncludedRouter 挂载子路由。"""
    for route in routes:
        inner = getattr(route, "routes", None) or getattr(
            getattr(route, "original_router", None), "routes", None
        )
        if inner is not None:
            yield from _iter_api_routes(inner)
        elif isinstance(route, routing.APIRoute):
            yield route


def test_every_json_route_declares_a_response_model() -> None:
    """除直接返回 Response 的路由外，每个路由的响应都必须是 Pydantic 模型契约。"""
    offenders: list[str] = []
    for route in _iter_api_routes(app.routes):
        if route.response_model is None or _is_contract_type(route.response_model):
            continue
        offenders.append(
            f"{','.join(sorted(route.methods))} {route.path} -> {route.response_model!r}"
        )
    assert offenders == [], "以下路由仍以 dict/Any 作为响应契约：\n" + "\n".join(offenders)
    assert len(list(_iter_api_routes(app.routes))) > 60, "路由展平失效会让门禁空转"


# -- 系统 / 文件树 ---------------------------------------------------------------


def test_health_shape() -> None:
    body = client.get("/health").json()
    assert body == {"status": "ok", "app": "acore-resouces"}


def test_system_info_shape() -> None:
    body = client.get("/api/system/info").json()
    assert set(body) == {"paths", "counts", "health"}
    assert set(body["paths"]) == {
        "project_root",
        "data_dir",
        "resources_dir",
        "sources_dir",
        "workspace_dir",
        "patch_jobs_dir",
        "acore_sql_updates_dir",
        "logs_dir",
        "db_file",
    }
    assert {"mounts", "pets", "npcs"} <= set(body["counts"])
    assert set(body["health"]) == {"registry_exists", "db_exists"}


def test_file_tree_omits_children_when_exhausted_and_truncated_when_false(
    resource_workspace: dict[str, Path],
) -> None:
    leaf = resource_workspace["sources"] / "mounts" / "x"
    leaf.mkdir(parents=True)
    (leaf / "a.m2").write_bytes(b"")

    top = client.get("/api/files/tree", params={"root": "sources", "depth": 2}).json()
    assert set(top) == {"name", "path", "type", "children"}
    assert top["path"] == "sources"
    mounts = next(c for c in top["children"] if c["name"] == "mounts")
    assert set(mounts) == {"name", "path", "type", "children"}
    x = next(c for c in mounts["children"] if c["name"] == "x")
    assert set(x) == {"name", "path", "type"}, "深度耗尽：children 省略"
    assert x["path"] == "sources/mounts/x"

    sub = client.get("/api/files/tree/sources", params={"path": "mounts/x", "depth": 1}).json()
    assert set(sub) == {"name", "path", "type", "children"}
    assert sub["path"] == "sources/mounts/x"
    assert {c["type"] for c in sub["children"]} == {"file"}


def test_file_impact_rename_delete_shapes(
    resource_workspace: dict[str, Path], admin_override: Any
) -> None:
    deer = resource_workspace["sources"] / "mounts" / "deer"
    deer.mkdir(parents=True)
    (deer / "Deer.m2").write_bytes(b"")
    write_resource(resource_workspace["resources"], make_mount(1, model_folder="deer"))

    impact = client.get("/api/files/sources/impact", params={"path": "mounts/deer"}).json()
    assert set(impact) == {
        "path",
        "name",
        "type",
        "references",
        "rename_allowed",
        "rename_block_reason",
        "delete_allowed",
        "delete_block_reason",
    }
    (ref,) = impact["references"]
    assert set(ref) == {"resource_type", "resource_id", "resource_name", "kind", "field"}
    assert impact["rename_allowed"] is True and impact["delete_allowed"] is True

    renamed = client.post(
        "/api/files/sources/rename", json={"path": "mounts/deer", "new_name": "stag"}
    ).json()
    assert set(renamed) == {"old_path", "new_path", "updated", "failed"}
    assert renamed["new_path"] == "mounts/stag" and renamed["failed"] == []
    assert set(renamed["updated"][0]) == set(ref)

    deleted = client.post(
        "/api/files/sources/delete", json={"path": "mounts/stag", "acknowledge": True}
    ).json()
    assert set(deleted) == {"path", "trash_path"}
    assert deleted["trash_path"].startswith("trash/")
    assert deleted["trash_path"].endswith("/mounts/stag")


def test_file_entry_routes_reject_data_root(
    resource_workspace: dict[str, Path], admin_override: Any
) -> None:
    (resource_workspace["resources"] / "mounts").mkdir(exist_ok=True)

    impact = client.get("/api/files/resources/impact", params={"path": "mounts"})
    assert impact.status_code == 400
    assert "只读" in impact.json()["detail"]
    rename = client.post("/api/files/resources/rename", json={"path": "mounts", "new_name": "x"})
    assert rename.status_code == 400
    delete = client.post("/api/files/resources/delete", json={"path": "mounts"})
    assert delete.status_code == 400


def test_file_entry_errors_map_to_domain_status_codes(
    resource_workspace: dict[str, Path], admin_override: Any
) -> None:
    (resource_workspace["sources"] / "mounts" / "deer").mkdir(parents=True)
    write_resource(resource_workspace["resources"], make_mount(1, model_folder="deer"))

    missing = client.get("/api/files/sources/impact", params={"path": "mounts/nope"})
    assert missing.status_code == 404
    forbidden = client.get("/api/files/sources/impact", params={"path": "../x"})
    assert forbidden.status_code == 403
    invalid = client.post(
        "/api/files/sources/rename", json={"path": "mounts/deer", "new_name": "bad/name"}
    )
    assert invalid.status_code == 400
    blocked = client.post("/api/files/sources/rename", json={"path": "mounts", "new_name": "x"})
    assert blocked.status_code == 409
    unacknowledged = client.post("/api/files/sources/delete", json={"path": "mounts/deer"})
    assert unacknowledged.status_code == 409


# -- MPQ -------------------------------------------------------------------------


def test_mpq_archives_shape(workspace_dirs: dict[str, Path]) -> None:
    make_batch_dir(
        workspace_dirs["mpq"],
        "b1",
        manifest={"batch": "b1", "obfuscation": "basic", "mode": "staging", "files": []},
        files={"changelog.md": "# 变更"},
    )
    body = client.get("/api/mpq/archives").json()
    assert set(body) == {"total", "items"}
    (item,) = body["items"]
    assert set(item) == _MPQ_ARCHIVE_KEYS
    assert item["mode"] == "staging" and item["has_changelog"] and not item["published"]


def test_mpq_delete_archive_shape(workspace_dirs: dict[str, Path]) -> None:
    make_batch_dir(workspace_dirs["mpq"], "b1")
    body = client.delete("/api/mpq/archives/mpq/b1/patch-mounts.mpq").json()
    assert set(body) == {"deleted", "batch", "source", "size_bytes", "reset_jobs"}


def test_mpq_files_prefix_mode_shape(workspace_dirs: dict[str, Path]) -> None:
    make_batch_dir(
        workspace_dirs["mpq"],
        "b1",
        manifest={
            "batch": "b1",
            "obfuscation": "basic",
            "files": [{"path": "DBFilesClient/Mount.dbc", "kind": "dbc"}, {"path": "readme.txt"}],
        },
    )
    body = client.get("/api/mpq/files", params={"archive": "mpq/b1/patch-mounts.mpq"}).json()
    assert _MPQ_FILES_KEYS | {"prefix"} <= set(body)
    assert "truncated" not in body
    entries = {e["name"]: e for e in body["entries"]}
    assert set(entries["DBFilesClient"]) == {"name", "path", "type", "file_count"}
    assert set(entries["readme.txt"]) == {"name", "path", "type", "size", "kind"}


def test_mpq_files_search_mode_shape(
    workspace_dirs: dict[str, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    make_batch_dir(
        workspace_dirs["mpq"],
        "b1",
        manifest={"batch": "b1", "files": [{"path": "DBFilesClient/Mount.dbc", "kind": "dbc"}]},
    )
    monkeypatch.setattr(
        "app.patches.mpq_inspector.listing.get_archive_info", lambda rel: {"Format": "V1"}
    )
    body = client.get(
        "/api/mpq/files", params={"archive": "mpq/b1/patch-mounts.mpq", "search": "dbc"}
    ).json()
    assert _MPQ_FILES_KEYS | {"truncated", "archive_info"} == set(body)
    assert "prefix" not in body
    assert body["archive_info"] == {"Format": "V1"}
    assert set(body["entries"][0]) == {"name", "path", "type", "size", "kind"}


def test_mpq_changelog_shape(workspace_dirs: dict[str, Path]) -> None:
    make_batch_dir(workspace_dirs["mpq"], "b1", files={"changelog.md": "# 变更"})
    body = client.get("/api/mpq/changelog", params={"archive": "mpq/b1/patch-mounts.mpq"}).json()
    assert set(body) == {"archive", "batch", "content"}


def test_mpq_file_preview_shapes(
    workspace_dirs: dict[str, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    cache = workspace_dirs["root"] / "workspace" / "mpq-cache"
    (cache / "note.txt").parent.mkdir(parents=True)
    (cache / "note.txt").write_text("hello", encoding="utf-8")
    (cache / "blob.bin").write_bytes(b"\x00\x01")

    def fake_extract(archive: str, inner: str) -> Path:
        return cache / Path(inner).name

    monkeypatch.setattr("app.patches.mpq_inspector.extract.extract_file", fake_extract)
    base = {"archive": "mpq/b1/patch-mounts.mpq"}

    text = client.get("/api/mpq/file", params={**base, "path": "note.txt"}).json()
    assert set(text) == {"kind", "path", "size", "cache_path", "cache_abs_path", "content"}
    assert text["kind"] == "text" and text["content"] == "hello"

    binary = client.get("/api/mpq/file", params={**base, "path": "blob.bin"}).json()
    assert set(binary) == {"kind", "path", "size", "cache_path", "cache_abs_path", "download_url"}
    assert binary["kind"] == "binary" and binary["download_url"].startswith("/api/preview/file/")


def test_mpq_dbc_records_shape(
    workspace_dirs: dict[str, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    dbc = workspace_dirs["root"] / "x" / "Mount.dbc"
    dbc.parent.mkdir()
    dbc.write_bytes(make_wdbc([[1, 10, 0, 0, 0, 0, 0, 0], [2, 20, 0, 0, 0, 0, 0, 0]]))
    monkeypatch.setattr(mpq_inspector, "extract_file", lambda archive, path: dbc)
    base = {"archive": "mpq/b1/patch-mounts.mpq", "path": "DBFilesClient/Mount.dbc"}

    page = client.get("/api/mpq/file/records", params=base).json()
    assert set(page) == {"total", "page", "page_size", "items", "fields"}
    assert set(page["items"][0]) == {
        "ID",
        "F1",
        "F2",
        "F3",
        "F4",
        "F5",
        "F6",
        "F7",
        "_record_id",
        "_index",
    }
    assert set(page["fields"][0]) == {"name", "type"}

    detail = client.get("/api/mpq/file/record", params={**base, "record_id": 2}).json()
    assert set(detail) == {"file", "record_id", "index", "fields"}, "档案内查询无来源标注"
    assert set(detail["fields"][0]) == {"name", "type", "value"}


# -- DBC -------------------------------------------------------------------------


@pytest.fixture
def dbc_dir(resource_workspace: dict[str, Path], monkeypatch: pytest.MonkeyPatch) -> Path:
    """wow_dbc_dir 指到临时目录并放一份 8 × uint32 的 Mount.dbc。"""
    target = resource_workspace["root"] / "wow-dbc"
    target.mkdir()
    (target / "Mount.dbc").write_bytes(
        make_wdbc([[1, 10, 0, 0, 0, 0, 0, 0], [2, 20, 0, 0, 0, 0, 0, 0]])
    )
    monkeypatch.setattr(settings, "wow_dbc_dir", target)
    return target


def test_dbc_files_shape(dbc_dir: Path) -> None:
    body = client.get("/api/dbc/files").json()
    assert set(body) == {"total", "base_dir", "items"}
    (item,) = body["items"]
    assert set(item) == {"name", "size", "mtime", "record_count", "schema_registered", "header"}
    assert set(item["header"]) == {
        "magic",
        "record_count",
        "field_count",
        "record_size",
        "string_block_size",
    }


def test_dbc_records_shape(dbc_dir: Path) -> None:
    page = client.get("/api/dbc/Mount.dbc/records").json()
    assert set(page) == {"total", "page", "page_size", "items", "fields", "annotations"}
    assert set(page["items"][0]) == {
        "ID",
        "F1",
        "F2",
        "F3",
        "F4",
        "F5",
        "F6",
        "F7",
        "_record_id",
        "_index",
    }
    assert page["annotations"] == [], "Mount.dbc 不在来源标注映射表内"

    detail = client.get("/api/dbc/Mount.dbc/records/2").json()
    assert set(detail) == {"file", "record_id", "index", "fields", "resources"}
    assert set(detail["fields"][0]) == {"name", "type", "value"}
    assert detail["resources"] == []


def test_dbc_next_free_id_shape(dbc_dir: Path) -> None:
    body = client.get("/api/dbc/Mount.dbc/next-free-id", params={"start": 5}).json()
    assert set(body) == {"file", "start", "next_free_id"}


# -- 资源 -------------------------------------------------------------------------


def test_resource_list_and_detail_shape(resource_workspace: dict[str, Path]) -> None:
    write_resource(
        resource_workspace["resources"],
        make_mount(1, model_folder="m1", official_db={"name": "甲"}, dbc={"item": {"id": 91000}}),
    )
    for mount_id in (2, 3):
        write_resource(
            resource_workspace["resources"],
            make_mount(mount_id, model_folder=f"m{mount_id}", dbc={"spell": {"id": 80001}}),
        )
    expected = set(Mount.model_fields) | _RESOURCE_RESPONSE_EXTRAS

    page = client.get("/api/resources/mount").json()
    assert set(page) == {"total", "page", "page_size", "items"}
    first = next(i for i in page["items"] if i["id"] == 1)
    assert set(first) == expected
    assert first["name"] == "甲"
    assert (
        first["in_lineup"] is False
        and first["stage"] == "candidate"
        and first["stage_label"] == "候选"
    )
    assert first["duplicate_issues"] == []
    assert "class" in first["dbc"]["item"] and "class_" not in first["dbc"]["item"]
    second = next(i for i in page["items"] if i["id"] == 2)
    (issue,) = second["duplicate_issues"]
    assert set(issue) == {"field", "value", "resources"}
    assert set(issue["resources"][0]) == {"id", "resource_type", "model_folder", "name"}

    detail = client.get("/api/resources/mount/1").json()
    assert set(detail) == expected

    updated = client.put("/api/resources/mount/1", json={"notes": "备注"}).json()
    assert set(updated) == expected

    icon = client.put("/api/resources/mount/1", params={}, json={"icon_name": "inv_x"}).json()
    assert set(icon) == expected
    assert icon["official_db"]["icon_name"] == "inv_x"


def test_pet_list_shape(resource_workspace: dict[str, Path]) -> None:
    write_resource(resource_workspace["resources"], make_pet(1, model_folder="p1"))
    page = client.get("/api/resources/pet").json()
    assert set(page["items"][0]) == set(Pet.model_fields) | _RESOURCE_RESPONSE_EXTRAS


def test_item_list_shape(resource_workspace: dict[str, Path]) -> None:
    write_resource(resource_workspace["resources"], make_item(1, item_type="容器"))
    page = client.get("/api/resources/item").json()
    assert set(page["items"][0]) == set(Item.model_fields) | _RESOURCE_RESPONSE_EXTRAS
    assert page["items"][0]["model_folder"] is None
    assert page["items"][0]["name"] == "物品1"


def test_resource_assets_shape(resource_workspace: dict[str, Path], model_dir: Path) -> None:
    write_resource(resource_workspace["resources"], make_mount(1, model_folder="contract-mount"))
    body = client.get("/api/resources/mount/1/assets").json()
    assert set(body) == {
        "model_folder",
        "resource_dir",
        "exists",
        "m2_files",
        "texture_files",
        "image_files",
        "icon_files",
        "matched_textures",
        "anim_files",
    }
    assert body["exists"] is True
    assert set(body["m2_files"][0]) == {"name", "relative_path", "file_type"}


# -- 预览 -------------------------------------------------------------------------


def test_preview_icons_shape(resource_workspace: dict[str, Path]) -> None:
    assert client.get("/api/preview/icons").json() == []


def test_preview_model_shapes(resource_workspace: dict[str, Path], model_dir: Path) -> None:
    empty = resource_workspace["sources"] / "mounts" / "empty-mount"
    empty.mkdir()
    not_found = client.get(
        "/api/preview/model/empty-mount", params={"resource_type": "mount"}
    ).json()
    assert set(not_found) == {
        "model_folder",
        "resource_type",
        "status",
        "m2_files",
        "skin_files",
        "blp_files",
        "anim_files",
        "metadata",
        "message",
    }
    assert not_found["status"] == "not_found" and not_found["metadata"] is None

    available = client.get("/api/preview/model/contract-mount").json()
    assert set(available) == {
        "model_folder",
        "resource_type",
        "status",
        "m2_files",
        "main_m2",
        "skin_files",
        "blp_files",
        "anim_files",
        "metadata",
    }
    assert available["status"] == "available"
    assert set(available["metadata"]) == _M2_METADATA_KEYS
    assert set(available["metadata"]["textures"][0]) == {"type", "flags", "filename"}


# -- 补丁 / 分发 ------------------------------------------------------------------


def test_patch_jobs_and_batches_shape(workspace_dirs: dict[str, Path]) -> None:
    write_job(
        workspace_dirs["patch_jobs"],
        "mount_0001",
        created_at="2026-01-01T00:00:00+00:00",
        created_by="test",
    )
    job_keys = {
        "job_id",
        "created_at",
        "created_by",
        "resource_type",
        "resource_id",
        "resource_name",
        "resource_model_folder",
        "status",
        "updated_at",
        "artifacts",
        "completed_at",
        "summary",
        "has_validation_report",
    }
    page = client.get("/api/patches").json()
    assert set(page) == {"total", "page", "page_size", "items"}
    assert set(page["items"][0]) == job_keys
    assert set(client.get("/api/patches/mount_0001").json()) == job_keys

    batches = client.get("/api/patches/batches").json()
    assert set(batches) == {"total", "items"}
    (batch,) = batches["items"]
    assert set(batch) == {"batch_id", "created_at", "status", "job_count", "mode", "output", "jobs"}
    assert set(batch["jobs"][0]) == {
        "job_id",
        "resource_id",
        "resource_name",
        "status",
        "completed_at",
        "summary",
        "audit",
        "has_validation_report",
    }


def test_patch_job_audit_shape(
    workspace_dirs: dict[str, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.api import patches as patches_api

    audit = {
        "job_id": "mount_0001",
        "resource_name": "甲",
        "model_folder": "m1",
        "report": {"batch": "b1", "generated_at": None, "path": "reports/b1.json"},
        "dbc": [],
        "sql": None,
        "mpq": None,
    }
    monkeypatch.setattr(patches_api, "load_audit_by_job", lambda job_id: audit)
    body = client.get("/api/patches/mount_0001/audit").json()
    assert set(body) == {"job_id", "resource_name", "model_folder", "report", "dbc", "sql", "mpq"}
    assert set(body["report"]) == {"batch", "generated_at", "path"}


def test_dist_debug_batches_shape(workspace_dirs: dict[str, Path]) -> None:
    make_batch_dir(
        workspace_dirs["mpq"],
        "20260101_000000",
        manifest={
            "batch": "20260101_000000",
            "mode": "staging",
            "generated_at": "2026-01-01",
            "mount_count": 3,
        },
    )
    body = client.get("/api/dist/debug/batches").json()
    assert set(body) == {"batches"}
    (item,) = body["batches"]
    assert set(item) == {
        "batch",
        "generated_at",
        "mount_count",
        "file_count",
        "has_mpq",
        "size_bytes",
        "mode",
    }


def test_dist_tree_node_shape(workspace_dirs: dict[str, Path]) -> None:
    body = client.get("/api/dist/tree").json()
    assert set(body) == {"name", "path", "type", "meta", "children"}


# -- 账号 -------------------------------------------------------------------------


def test_auth_verify_shape_with_and_without_credentials(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(service, "verify_credentials", lambda db, username, password, key: None)
    rejected = client.post("/api/auth/verify", json={"username": "u", "password": "p"}).json()
    assert rejected == {"valid": False}

    monkeypatch.setattr(
        service,
        "verify_credentials",
        lambda db, username, password, key: {"account_id": 1, "username": "u", "role": "viewer"},
    )
    accepted = client.post("/api/auth/verify", json={"username": "u", "password": "p"}).json()
    assert set(accepted) == {"valid", "account_id", "username", "role"}
    assert accepted["valid"] is True


def test_auth_message_and_me_shapes(admin_override: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    # 数据库站地址由库内配置下发（site_config 表），替身固定取值，不依赖开发库
    monkeypatch.setattr(site_service, "wowdb_base_url", lambda db: "https://db.example.com")
    me = client.get("/api/auth/me").json()
    assert set(me) == {"account_id", "username", "role", "permissions", "wowdb_base_url"}
    assert me["wowdb_base_url"] == "https://db.example.com"
    assert client.post("/api/auth/logout").json() == {"detail": "admin 已登出"}
    assert client.delete("/api/auth/accounts/2").json() == {"detail": "账号已删除"}
    assert client.put(
        "/api/auth/me/password", json={"old_password": "a", "new_password": "b"}
    ).json() == {"detail": "密码已更新"}


# -- 契约模型 vs 服务层字典（不经 HTTP 的补充钉死） -----------------------------------


def test_annotation_resource_summary_matches_contract(
    resource_workspace: dict[str, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.dbc import annotation

    monkeypatch.setattr(annotation._cache, "key", None)
    write_resource(
        resource_workspace["resources"],
        make_mount(1, model_folder="m1", official_db={"name": "甲"}, dbc={"spell": {"id": 80001}}),
    )
    (annotation_entry,) = annotation.get_annotations("Spell.dbc", [80001])
    assert set(annotation_entry) == {"record_id", "resources"}
    (summary,) = annotation_entry["resources"]
    assert set(summary) == {"id", "type", "name", "model_folder"}
    assert summary == {"id": 1, "type": "mount", "name": "甲", "model_folder": "m1"}


def test_resource_response_extras_cover_resource_base_fields() -> None:
    """门禁常量自检：附加字段不能与 YAML 字段重名，否则响应模型会静默丢键。"""
    assert not _RESOURCE_RESPONSE_EXTRAS & set(ResourceBase.model_fields)
