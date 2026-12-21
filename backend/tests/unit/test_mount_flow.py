"""坐骑生产流程推导：分层后的第 6/7/9 步文案与完成态。"""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest

from app.audit import mount_flow
from app.schemas.flow import FLOW_STEP_IDS
from app.schemas.resource import AddedStatus, DebugStatus, Mount
from tests.factories import make_costume, make_mount


def _mount(
    debug: DebugStatus = DebugStatus.PASSED, added: AddedStatus = AddedStatus.TESTING
) -> Mount:
    return make_mount(
        467,
        debug_status=debug,
        added_status=added,
        official_db={"name": "鱼人坐骑"},
        mount_type="ground",
    )


def _stub_deps(monkeypatch: pytest.MonkeyPatch, job_status: str | None) -> dict[str, Any] | None:
    """替换 flow 依赖的后端读取；返回写入的 job manifest（None = 无任务）。"""
    job: dict[str, Any] | None = None
    if job_status is not None:
        job = {"job_id": "mount_0467", "status": job_status}
    monkeypatch.setattr(
        mount_flow,
        "get_patch_job",
        lambda _job_id: job and SimpleNamespace(**job, model_dump=lambda: job),
    )
    assets = SimpleNamespace(
        exists=True, m2_files=["a.m2"], matched_textures=["a.blp"], source_dir="m", model_folder="m"
    )
    monkeypatch.setattr(
        mount_flow,
        "build_patch_preview",
        lambda _resource: SimpleNamespace(assets=assets, ready=True, issues=[]),
    )
    monkeypatch.setattr(
        mount_flow,
        "compute_required_fields",
        lambda _resource: SimpleNamespace(ok=True, missing=[]),
    )

    def _no_report(_job_id: str) -> None:
        raise FileNotFoundError("校验报告不存在")

    monkeypatch.setattr(mount_flow, "load_validation_report_by_job", _no_report)
    return job


def _messages(state: Any) -> dict[str, str | None]:
    return {step.step_id: step.message for step in state.steps}


def test_steps_6_7_wording_without_job(monkeypatch: pytest.MonkeyPatch) -> None:
    """没有任务：第 6 步「尚未创建调试构建任务」、第 7 步「尚未调试构建」。"""
    _stub_deps(monkeypatch, None)
    messages = _messages(mount_flow.get_mount_flow_state(_mount()))
    assert messages[FLOW_STEP_IDS[5]] == "尚未创建调试构建任务"
    assert messages[FLOW_STEP_IDS[6]] == "尚未调试构建"


@pytest.mark.parametrize(
    ("debug", "added", "job_status", "expected", "completed"),
    [
        (
            DebugStatus.PENDING,
            AddedStatus.NOT_ADDED,
            None,
            "未进发布阵容（需 passed 且 testing/official）、调试状态：待调试",
            False,
        ),
        (
            DebugStatus.FAILED,
            AddedStatus.NOT_ADDED,
            None,
            "未进发布阵容（需 passed 且 testing/official）、调试状态：调试不通过",
            False,
        ),
        (
            DebugStatus.PENDING,
            AddedStatus.TESTING,
            "applied",
            "未进发布阵容（需 passed 且 testing/official）、调试状态：待调试",
            False,
        ),
        (
            DebugStatus.PASSED,
            AddedStatus.NOT_ADDED,
            None,
            "未进发布阵容（需 passed 且 testing/official）、添加状态：未添加",
            False,
        ),
        (
            DebugStatus.PASSED,
            AddedStatus.TESTING,
            "generated",
            "添加状态：测试添加、尚未发布",
            False,
        ),
        (DebugStatus.PASSED, AddedStatus.TESTING, "applied", "添加状态：测试添加", False),
        (DebugStatus.PASSED, AddedStatus.OFFICIAL, "generated", "尚未发布", False),
        (DebugStatus.PASSED, AddedStatus.OFFICIAL, "applied", "已上线", True),
    ],
)
def test_step_9_message_by_lineup_and_publish_state(
    monkeypatch: pytest.MonkeyPatch,
    debug: DebugStatus,
    added: AddedStatus,
    job_status: str | None,
    expected: str,
    completed: bool,
) -> None:
    """第 9 步：不在阵容先说阵容门槛；在阵容看是否发布、是否已验收。"""
    _stub_deps(monkeypatch, job_status)
    state = mount_flow.get_mount_flow_state(_mount(debug, added))
    step9 = state.steps[8]
    assert step9.step_id == FLOW_STEP_IDS[8]
    assert step9.message == expected
    assert step9.completed is completed


def test_costume_flow_assets_and_yaml_steps(monkeypatch: pytest.MonkeyPatch) -> None:
    """变装原生 display 款无模型文件：第 2 步直接就位，第 3 步不看 mount_type。"""
    _stub_deps(monkeypatch, None)
    native = mount_flow.get_mount_flow_state(make_costume(1))
    messages = _messages(native)
    assert messages[FLOW_STEP_IDS[1]] == "原生 display 款，无模型文件"
    assert messages[FLOW_STEP_IDS[2]] == "必填字段齐全"
    assert native.steps[1].completed is True
    assert native.steps[2].completed is True
    assert native.resource_type == "costume"

    custom = mount_flow.get_mount_flow_state(make_costume(2, model_folder="lichking"))
    custom_messages = _messages(custom)
    assert custom_messages[FLOW_STEP_IDS[1]] == "1 个模型文件 / 1 张匹配贴图"
    assert custom.steps[1].completed is True
