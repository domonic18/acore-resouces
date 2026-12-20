"""DBC 表注册表与打包表清单单元测试。"""

from __future__ import annotations

from app.dbc.registry import DBC_TABLES, MAP_DIFFICULTY, PRUNE_MIN_IDS, REQUIRED_DBC_FILES
from app.patches.mount_builder import _mpq


def test_map_difficulty_is_required_and_never_pruned() -> None:
    """MapDifficulty 是全局覆盖表：必发、无自定义段下界（不参与修剪）。"""
    assert MAP_DIFFICULTY.required_in_patch is True
    assert MAP_DIFFICULTY.prune_min_id is None
    assert "MapDifficulty.dbc" in REQUIRED_DBC_FILES
    assert "MapDifficulty.dbc" not in PRUNE_MIN_IDS


def test_registry_is_single_source_for_required_set() -> None:
    """必发集与注册表同源，不另维护清单。"""
    expected = [spec.name for spec in DBC_TABLES.values() if spec.required_in_patch]
    assert expected == REQUIRED_DBC_FILES


def test_dbc_file_list_ships_map_difficulty_without_vehicle_family() -> None:
    """无载具坐骑的批次也打包 MapDifficulty，且不附带载具四表。"""
    files = _mpq._dbc_file_list([])
    assert "MapDifficulty.dbc" in files
    assert "Vehicle.dbc" not in files
    assert "VehicleSeat.dbc" not in files
