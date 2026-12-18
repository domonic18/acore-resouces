"""资源 stage / in_lineup 派生规则与批次 mode 字段测试。"""

from __future__ import annotations

import pytest

from app.schemas.patch import PatchBatch
from app.schemas.resource import STAGE_LABELS, AddedStatus, DebugStatus, Mount, ResourceStage
from tests.factories import make_mount


def _mount(debug: DebugStatus, added: AddedStatus) -> Mount:
    return make_mount(1, model_folder="m", debug_status=debug, added_status=added)


STAGE_TRUTH_TABLE = [
    (DebugStatus.PENDING, AddedStatus.NOT_ADDED, "candidate", False),
    (DebugStatus.PENDING, AddedStatus.TESTING, "testing", False),
    (DebugStatus.PASSED, AddedStatus.NOT_ADDED, "retired", False),
    (DebugStatus.PASSED, AddedStatus.TESTING, "testing", True),
    (DebugStatus.PASSED, AddedStatus.OFFICIAL, "shipped", True),
    (DebugStatus.FAILED, AddedStatus.NOT_ADDED, "eliminated", False),
]


@pytest.mark.parametrize(("debug", "added", "stage", "in_lineup"), STAGE_TRUTH_TABLE)
def test_stage_and_lineup_truth_table(
    debug: DebugStatus, added: AddedStatus, stage: ResourceStage, in_lineup: bool
) -> None:
    mount = _mount(debug, added)
    assert mount.stage == stage
    assert mount.in_lineup is in_lineup
    assert mount.stage_label == STAGE_LABELS[stage]


def test_lineup_gate_requires_both_passed_and_added() -> None:
    assert _mount(DebugStatus.PASSED, AddedStatus.NOT_ADDED).in_lineup is False
    assert _mount(DebugStatus.PENDING, AddedStatus.TESTING).in_lineup is False
    assert _mount(DebugStatus.PASSED, AddedStatus.TESTING).in_lineup is True


def test_every_stage_has_label() -> None:
    assert set(STAGE_LABELS) == {"candidate", "testing", "shipped", "retired", "eliminated"}


def test_patch_batch_mode_defaults_to_none() -> None:
    batch = PatchBatch(batch_id="b", status="generated", job_count=0)
    assert batch.mode is None
    prod = PatchBatch(batch_id="b", status="generated", job_count=0, mode="production")
    assert prod.mode == "production"
