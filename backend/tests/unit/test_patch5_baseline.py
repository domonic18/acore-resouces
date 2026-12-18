"""patch-5 基线进包与 client_state 注册的单测（真实 mpqcli 生成微型档案）。"""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from app.core.config import settings
from app.services import patch_paths
from app.services.client_state import ArchiveRole, ClientState
from app.services.mount_patch_builder._baseline import stage_patch5_baseline
from app.services.patch_errors import MountPatchBuilderError


def _make_baseline_mpq(tmp_path: Path) -> Path:
    """生成微型 patch-5 档案：一张 DBC + 一个图标。"""
    src = tmp_path / "baseline-src"
    (src / "DBFilesClient").mkdir(parents=True)
    (src / "Interface" / "icons").mkdir(parents=True)
    (src / "DBFilesClient" / "Map.dbc").write_bytes(b"WDBC-fake")
    (src / "Interface" / "icons" / "inv_x.blp").write_bytes(b"blp")
    mpq = tmp_path / "patch-zhCN-5.mpq"
    subprocess.run(
        [
            str(patch_paths.mpqcli_path()),
            "create",
            str(src),
            "--output",
            str(mpq),
            "--game",
            "wow-wotlk",
        ],
        check=True,
        capture_output=True,
    )
    return mpq


def test_missing_baseline_raises(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setattr(settings, "patch5_baseline_mpq", tmp_path / "nope.mpq")
    with pytest.raises(MountPatchBuilderError):
        stage_patch5_baseline(tmp_path / "staging")


def test_stage_extracts_baseline(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    mpq = _make_baseline_mpq(tmp_path)
    monkeypatch.setattr(settings, "patch5_baseline_mpq", mpq)
    staging = tmp_path / "staging"

    summary = stage_patch5_baseline(staging)

    assert (staging / "DBFilesClient" / "Map.dbc").is_file()
    assert (staging / "Interface" / "icons" / "inv_x.blp").is_file()
    assert not (staging / "(listfile)").exists()
    assert summary["files"] == 2
    assert summary["dbc_tables"] == ["Map.dbc"]
    assert summary["mpq"] == "patch-zhCN-5.mpq"
    assert len(summary["sha256"]) == 64
    assert summary["size_bytes"] == mpq.stat().st_size


def test_registered_as_publisher_archive(tmp_path: Path) -> None:
    mpq = _make_baseline_mpq(tmp_path)

    state = ClientState(full_baseline_mpq=mpq)
    archives = state.archives()
    assert [a.role for a in archives] == [ArchiveRole.PUBLISHER]
    assert archives[0].priority == 5
    resolved = state.resolve_dbc("Map.dbc")
    assert resolved is not None
    assert resolved.archive.label == "patch-zhCN-5.mpq"
    assert resolved.form == "path"


def test_unregistered_when_absent(tmp_path: Path) -> None:
    assert ClientState(full_baseline_mpq=None).archives() == []
    missing = tmp_path / "gone.mpq"
    assert ClientState(full_baseline_mpq=missing).archives() == []
