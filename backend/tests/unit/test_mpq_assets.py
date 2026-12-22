"""MPQ 资产闭包入 staging 单元测试。"""

from __future__ import annotations

from pathlib import Path

from app.core.config import settings
from app.patches.mount_builder._mpq_assets import copy_assets_to_staging


def test_copy_assets_skips_job_without_source_dir(workspace_dirs: dict[str, Path]) -> None:
    """source_dir 为空（原生外观变装，无模型目录）不得退化成从项目根整目录复制。"""
    (settings.project_root / "sources" / "x").mkdir(parents=True)
    (settings.project_root / "sources" / "x" / "a.blp").write_bytes(b"\0")
    (settings.project_root / "workspace" / "y").mkdir(parents=True)
    (settings.project_root / "workspace" / "y" / "b.m2").write_bytes(b"\0")
    staging = settings.project_root / "staging"

    written, skipped = copy_assets_to_staging(
        {"source_dir": None, "closure_resolved": False, "client_files": []}, staging
    )

    assert written == []
    assert skipped == []
    assert not (staging / "creature").exists()


def test_copy_assets_falls_back_to_whole_dir_when_unresolved(
    workspace_dirs: dict[str, Path],
) -> None:
    """闭包解析不出来时仍按素材目录整目录复制，且只带客户端会读的游戏资源扩展名。"""
    src = settings.project_root / "sources" / "mounts" / "fam"
    src.mkdir(parents=True)
    (src / "fam.m2").write_bytes(b"MD20")
    (src / "fam.blp").write_bytes(b"BLP1")
    (src / "notes.txt").write_text("x", encoding="utf-8")
    staging = settings.project_root / "staging"

    written, _ = copy_assets_to_staging(
        {"source_dir": "sources/mounts/fam", "closure_resolved": False, "client_files": []},
        staging,
    )

    assert sorted(p.as_posix() for p in written) == ["creature/fam.blp", "creature/fam.m2"]
    assert not (staging / "creature" / "notes.txt").exists()
