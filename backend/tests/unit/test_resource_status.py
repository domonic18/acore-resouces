"""资源三态状态位（debug_status / added_status）测试。

核心契约：
- 调试状态三态互斥——「调试不通过」既不是待调试也不算通过；
- 添加状态三态互斥——「正式添加」与「测试添加」都能进补丁包，但只有正式添加算上线；
- YAML 落盘只写三态字段，不再写旧的布尔位。
"""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.core.config import settings
from app.schemas.resource import (
    ADDED_STATUS_LABELS,
    DEBUG_STATUS_LABELS,
    AddedStatus,
    DebugStatus,
    Mount,
)
from app.services import resource_store
from app.services.resource_store import save_resource


def test_debug_status_three_states_are_exclusive() -> None:
    assert Mount(id=1, model_folder="f").debug_status is DebugStatus.PENDING
    assert Mount(id=1, model_folder="f", debug_status="failed").debug_status is DebugStatus.FAILED
    assert Mount(id=1, model_folder="f", debug_status="passed").debug_status is DebugStatus.PASSED


def test_failed_debug_is_not_passed() -> None:
    """「调试不通过」不能被当作通过——这是旧布尔位无法表达的状态。"""
    failed = Mount(id=1, model_folder="f", debug_status=DebugStatus.FAILED)
    assert failed.debug_passed is False
    assert failed.added is False


def test_added_status_three_states_are_exclusive() -> None:
    testing = Mount(id=1, model_folder="f", added_status=AddedStatus.TESTING)
    official = Mount(id=1, model_folder="f", added_status=AddedStatus.OFFICIAL)
    none = Mount(id=1, model_folder="f")
    assert testing.added is True
    assert official.added is True
    assert none.added is False
    assert testing.added_status is not official.added_status


def test_labels_cover_all_states() -> None:
    assert set(DEBUG_STATUS_LABELS) == set(DebugStatus)
    assert set(ADDED_STATUS_LABELS) == set(AddedStatus)


@pytest.fixture()
def resources_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    (tmp_path / "mounts").mkdir()
    monkeypatch.setattr(settings, "resources_dir", tmp_path)
    monkeypatch.setattr(settings, "project_root", tmp_path)
    monkeypatch.setattr(settings, "registry_file", tmp_path / "registry.json")
    # resource_store 的 engine/SessionLocal 在 import 时绑定真实缓存库，
    # 不隔离会把测试资源写进 workspace/data/acore_resource.db
    test_engine = create_engine(f"sqlite:///{tmp_path / 'cache.db'}")
    monkeypatch.setattr(resource_store, "engine", test_engine)
    monkeypatch.setattr(resource_store, "SessionLocal", sessionmaker(bind=test_engine))
    return tmp_path


def test_save_writes_three_state_fields(resources_dir: Path) -> None:
    mount = Mount(
        id=7,
        model_folder="folder",
        debug_status=DebugStatus.FAILED,
        added_status=AddedStatus.TESTING,
    )
    path = save_resource(mount)
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    assert data["debug_status"] == "failed"
    assert data["added_status"] == "testing"
    assert "debug_passed" not in data
    assert "added" not in data
