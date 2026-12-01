"""client_state 单元测试（档案清单全部注入，不依赖真实客户端）。"""

from __future__ import annotations

import json
import struct
from pathlib import Path

import pytest

from app.services import client_state
from app.services.client_state import (
    ArchiveRole,
    ClientState,
    dbc_ids,
    dbc_row_digests,
    dbc_shape,
    normalize_path,
    table_identity,
)


def _wdbc(records: list[tuple[int, ...]], *, field_count: int = 8) -> bytes:
    """构造一个 WDBC 字节流（每条记录全部为 int32 字段）。"""
    record_size = field_count * 4
    body = b"".join(struct.pack(f"<{field_count}I", *record) for record in records)
    header = b"WDBC" + struct.pack("<4I", len(records), field_count, record_size, 0)
    return header + body


def _item_row(item_id: int) -> tuple[int, ...]:
    """一条 Item.dbc 记录（ID + 7 个 int32 字段）。"""
    return (item_id, 0, 0, 0, 0, 100, 0, 0)


class _FakeState(ClientState):
    """注入式客户端状态：档案清单与文件内容都由测试给定。"""

    def __init__(
        self,
        client_dir: Path,
        listings: dict[str, dict[str, str]],
        contents: dict[str, bytes] | None = None,
        our_patch_root: Path | None = None,
    ) -> None:
        super().__init__(
            client_dir,
            our_patch_root=our_patch_root or client_dir / "dist",
            superseded_patch_root=client_dir / "dist-superseded",
        )
        self._listings = listings
        self._contents = contents or {}

    def listing(self, archive):  # type: ignore[override]
        return self._listings.get(archive.label, {})

    def read_archive_file(self, archive_path: Path, inner_path: str) -> bytes:  # type: ignore[override]
        return self._contents[inner_path]


def _make_client_dir(tmp_path: Path, names: list[str]) -> Path:
    """建立只含空档案文件的客户端目录（档案内容由测试注入）。"""
    client_dir = tmp_path / "Data"
    (client_dir / "zhCN").mkdir(parents=True)
    for name in names:
        (client_dir / name).write_bytes(b"")
    return client_dir


def _isolated_state(client_dir: Path) -> ClientState:
    """构造与真实工作区隔离的客户端状态（不读项目里的 dist 目录）。"""
    return ClientState(
        client_dir,
        our_patch_root=client_dir / "dist",
        superseded_patch_root=client_dir / "dist-superseded",
    )


class TestNormalizePath:
    def test_lowercases_and_uses_backslash(self) -> None:
        assert (
            normalize_path("Interface/ICONS/INV_Bronto.blp") == "interface\\icons\\inv_bronto.blp"
        )

    def test_already_normalized_is_unchanged(self) -> None:
        assert normalize_path("dbfilesclient\\item.dbc") == "dbfilesclient\\item.dbc"


class TestDbcPrimitives:
    def test_shape_of_valid_file(self) -> None:
        data = _wdbc([(1, 0, 0, 0, 0, 100, 0, 0), (2, 1, 1, 0, 0, 101, 0, 0)])
        assert dbc_shape(data) == (2, 8, 32)

    def test_shape_of_garbage_is_none(self) -> None:
        assert dbc_shape(b"not a dbc") is None
        assert dbc_shape(b"") is None

    def test_ids_are_first_field(self) -> None:
        data = _wdbc([(7, 0, 0, 0, 0, 100, 0, 0), (9, 0, 0, 0, 0, 101, 0, 0)])
        assert dbc_ids(data) == {7, 9}

    def test_row_digests_detect_changed_row(self) -> None:
        data = _wdbc([(7, 0, 0, 0, 0, 100, 0, 0)])
        changed = _wdbc([(7, 5, 0, 0, 0, 100, 0, 0)])
        assert dbc_row_digests(data)[7] != dbc_row_digests(changed)[7]

    def test_row_digests_stable_for_same_bytes(self) -> None:
        data = _wdbc([(7, 0, 0, 0, 0, 100, 0, 0)])
        assert dbc_row_digests(data)[7] == dbc_row_digests(data)[7]

    def test_identity_carries_shape_and_ids(self) -> None:
        identity = table_identity(_wdbc([(7, 0, 0, 0, 0, 100, 0, 0)]))
        assert identity is not None
        assert identity.shape == (8, 32)
        assert identity.ids == frozenset({7})

    def test_identity_of_garbage_is_none(self) -> None:
        assert table_identity(b"not a dbc") is None


class TestArchiveClassification:
    def test_publisher_patch_numbering(self, tmp_path: Path) -> None:
        client_dir = _make_client_dir(
            tmp_path, ["patch.MPQ", "patch-2.MPQ", "patch-zhCN.MPQ", "patch-zhCN-5.MPQ"]
        )
        state = _isolated_state(client_dir)
        by_label = {a.label: a for a in state.archives()}
        assert by_label["patch.MPQ"].role is ArchiveRole.RETAIL
        assert by_label["patch-2.MPQ"].role is ArchiveRole.RETAIL
        assert by_label["patch-zhCN.MPQ"].role is ArchiveRole.PUBLISHER
        assert by_label["patch-zhCN.MPQ"].priority == 1
        assert by_label["patch-zhCN-5.MPQ"].priority == 5

    def test_locale_and_retail_roles(self, tmp_path: Path) -> None:
        client_dir = _make_client_dir(tmp_path, ["locale-zhCN.MPQ", "common.MPQ"])
        (client_dir / "zhCN").mkdir(exist_ok=True)
        state = _isolated_state(client_dir)
        by_label = {a.label: a for a in state.archives()}
        assert by_label["locale-zhCN.MPQ"].role is ArchiveRole.LOCALE
        assert by_label["common.MPQ"].role is ArchiveRole.RETAIL

    def test_our_patch_detected_by_name_and_size(self, tmp_path: Path) -> None:
        client_dir = _make_client_dir(tmp_path, ["patch-zhCN-9.mpq"])
        patch = client_dir / "patch-zhCN-9.mpq"
        patch.write_bytes(b"x" * 42)
        dist = tmp_path / "dist"
        (dist / "batch").mkdir(parents=True)
        (dist / "batch" / "manifest.json").write_text(
            '{"patch_file": "patch-zhCN-9.mpq", "patch_size_bytes": 42}', encoding="utf-8"
        )
        state = ClientState(
            client_dir,
            our_patch_root=dist,
            superseded_patch_root=tmp_path / "dist-superseded",
        )
        archive = state.archives()[0]
        assert archive.role is ArchiveRole.OURS
        assert archive.priority == 9

    def test_our_patch_detected_in_superseded_dir(self, tmp_path: Path) -> None:
        # 已下线的批次同样是我们发的补丁：客户端里残留的那份不能被当成发行方内容
        client_dir = _make_client_dir(tmp_path, ["patch-zhCN-9.mpq"])
        (client_dir / "patch-zhCN-9.mpq").write_bytes(b"x" * 42)
        superseded = tmp_path / "dist-superseded"
        (superseded / "batch").mkdir(parents=True)
        (superseded / "batch" / "manifest.json").write_text(
            '{"patch_file": "patch-zhCN-9.mpq", "patch_size_bytes": 42}', encoding="utf-8"
        )
        state = ClientState(
            client_dir,
            our_patch_root=tmp_path / "dist",
            superseded_patch_root=superseded,
        )
        assert state.archives()[0].role is ArchiveRole.OURS

    def test_same_name_different_sizes_all_recognized(self, tmp_path: Path) -> None:
        # 同一槽位反复覆盖：同名补丁有多个历史体积，客户端那份都得认出来
        client_dir = _make_client_dir(tmp_path, ["patch-zhCN-9.mpq"])
        (client_dir / "patch-zhCN-9.mpq").write_bytes(b"x" * 7)
        for root, size in (("dist", 11), ("dist-superseded", 7)):
            batch = tmp_path / root / "batch"
            batch.mkdir(parents=True)
            (batch / "manifest.json").write_text(
                json.dumps({"patch_file": "patch-zhCN-9.mpq", "patch_size_bytes": size}),
                encoding="utf-8",
            )
        state = ClientState(
            client_dir,
            our_patch_root=tmp_path / "dist",
            superseded_patch_root=tmp_path / "dist-superseded",
        )
        assert state.archives()[0].role is ArchiveRole.OURS

    def test_load_order_is_ascending(self, tmp_path: Path) -> None:
        client_dir = _make_client_dir(
            tmp_path, ["patch-zhCN-5.MPQ", "locale-zhCN.MPQ", "patch-zhCN.MPQ", "common.MPQ"]
        )
        state = _isolated_state(client_dir)
        labels = [a.label for a in state.archives()]
        assert labels == ["common.MPQ", "locale-zhCN.MPQ", "patch-zhCN.MPQ", "patch-zhCN-5.MPQ"]

    def test_unavailable_when_dir_missing(self, tmp_path: Path) -> None:
        state = ClientState(tmp_path / "nope")
        assert state.available is False
        assert state.archives() == []


class TestResolveAsset:
    def test_highest_priority_archive_wins(self, tmp_path: Path) -> None:
        client_dir = _make_client_dir(tmp_path, ["patch-zhCN.MPQ", "patch-zhCN-5.MPQ"])
        state = _FakeState(
            client_dir,
            {
                "patch-zhCN.MPQ": {"interface\\icons\\a.blp": "Interface\\Icons\\a.blp"},
                "patch-zhCN-5.MPQ": {"interface\\icons\\a.blp": "Interface\\Icons\\a.blp"},
            },
        )
        resolved = state.resolve_asset("Interface/icons/a.blp")
        assert resolved is not None
        assert resolved.archive.label == "patch-zhCN-5.MPQ"

    def test_path_is_case_insensitive(self, tmp_path: Path) -> None:
        client_dir = _make_client_dir(tmp_path, ["patch-zhCN-5.MPQ"])
        state = _FakeState(
            client_dir,
            {"patch-zhCN-5.MPQ": {"interface\\icons\\inv_x.blp": "Interface\\Icons\\INV_X.blp"}},
        )
        assert state.has_asset("Interface/icons/INV_X.blp")
        assert state.has_asset("Interface/ICONS/inv_x.blp")

    def test_missing_asset_returns_none(self, tmp_path: Path) -> None:
        client_dir = _make_client_dir(tmp_path, ["patch-zhCN-5.MPQ"])
        state = _FakeState(client_dir, {"patch-zhCN-5.MPQ": {}})
        assert state.resolve_asset("Interface/icons/a.blp") is None
        assert state.has_asset("Interface/icons/a.blp") is False

    def test_publisher_scope_excludes_our_patch(self, tmp_path: Path) -> None:
        client_dir = _make_client_dir(tmp_path, ["patch-zhCN-9.mpq"])
        (client_dir / "patch-zhCN-9.mpq").write_bytes(b"x" * 42)
        dist = tmp_path / "dist"
        (dist / "batch").mkdir(parents=True)
        (dist / "batch" / "manifest.json").write_text(
            '{"patch_file": "patch-zhCN-9.mpq", "patch_size_bytes": 42}', encoding="utf-8"
        )
        state = _FakeState(
            client_dir,
            {"patch-zhCN-9.mpq": {"interface\\icons\\a.blp": "Interface\\Icons\\a.blp"}},
            our_patch_root=dist,
        )
        assert state.resolve_asset("Interface/icons/a.blp") is not None
        assert state.resolve_asset("Interface/icons/a.blp", scope="publisher") is None


class TestResolveDbc:
    """表解析：路径形态直接认；数字形态靠「我们自己那张表」辨认。"""

    # 数字形态的识别是双向重合：候选与参照物的 ID 集合必须基本是同一批，
    # 且字段布局一致。夹具里的 ID 数量要够（9/10 这种比例刚好过 0.9 的门槛）。
    BASE_IDS = list(range(1, 11))

    def test_path_form_wins_within_archive(self, tmp_path: Path) -> None:
        client_dir = _make_client_dir(tmp_path, ["patch-zhCN-5.MPQ"])
        state = _FakeState(
            client_dir,
            {
                "patch-zhCN-5.MPQ": {
                    "dbfilesclient\\item.dbc": "DBFilesClient\\Item.dbc",
                    "file00000007.dbc": "File00000007.dbc",
                }
            },
            contents={
                "DBFilesClient\\Item.dbc": _wdbc([_item_row(1)]),
                "File00000007.dbc": _wdbc([_item_row(i) for i in self.BASE_IDS]),
            },
        )
        reference = table_identity(_wdbc([_item_row(i) for i in self.BASE_IDS]))
        resolved = state.resolve_dbc("Item.dbc", reference=reference)
        assert resolved is not None
        assert resolved.form == "path"
        assert resolved.inner_path == "DBFilesClient\\Item.dbc"

    def test_numeric_form_recognized_by_reference_table(self, tmp_path: Path) -> None:
        # 发行方把整个档案重命名成 File%08d.dbc，文件名里没有表名：
        # 只能靠「我们的 Item.dbc」认出哪个数字文件是它。
        client_dir = _make_client_dir(tmp_path, ["patch-zhCN-5.MPQ"])
        state = _FakeState(
            client_dir,
            {"patch-zhCN-5.MPQ": {"file00000007.dbc": "File00000007.dbc"}},
            contents={"File00000007.dbc": _wdbc([_item_row(i) for i in self.BASE_IDS + [90007]])},
        )
        reference = table_identity(_wdbc([_item_row(i) for i in self.BASE_IDS]))
        resolved = state.resolve_dbc("Item.dbc", reference=reference)
        assert resolved is not None
        assert resolved.form == "numeric"
        assert resolved.inner_path == "File00000007.dbc"

    def test_numeric_form_not_claimed_by_other_table(self, tmp_path: Path) -> None:
        # 档案里那张 ID 完全不同的表不是我们的 Item.dbc —— 不能认错
        client_dir = _make_client_dir(tmp_path, ["patch-zhCN-5.MPQ"])
        state = _FakeState(
            client_dir,
            {"patch-zhCN-5.MPQ": {"file00029413.dbc": "File00029413.dbc"}},
            contents={"File00029413.dbc": _wdbc([_item_row(500), _item_row(501)])},
        )
        reference = table_identity(_wdbc([_item_row(i) for i in self.BASE_IDS]))
        assert state.resolve_dbc("Item.dbc", reference=reference) is None

    def test_small_reference_does_not_claim_big_table(self, tmp_path: Path) -> None:
        # 真实事故：我们维护的 VehicleUIIndicator.dbc 只有 9 行，而发行方的
        # SpellIcon.dbc（数字形态，29070 行）恰好包含这 9 个 ID——只看
        # 「客户端那份覆盖了我们多少 ID」会把它当成 VehicleUIIndicator 并进来。
        client_dir = _make_client_dir(tmp_path, ["patch-zhCN-5.MPQ"])
        small_ids = list(range(221, 229)) + [249]
        big_ids = list(range(1, 301))
        state = _FakeState(
            client_dir,
            {"patch-zhCN-5.MPQ": {"file00028004.dbc": "File00028004.dbc"}},
            contents={"File00028004.dbc": _wdbc([_item_row(i) for i in big_ids])},
        )
        reference = table_identity(_wdbc([_item_row(i) for i in small_ids]))
        assert state.resolve_dbc("VehicleUIIndicator.dbc", reference=reference) is None

    def test_shape_mismatch_is_not_recognized(self, tmp_path: Path) -> None:
        # ID 相同但字段布局不同 = 不是同一张表的同一版本，不能当成副本
        client_dir = _make_client_dir(tmp_path, ["patch-zhCN-5.MPQ"])
        state = _FakeState(
            client_dir,
            {"patch-zhCN-5.MPQ": {"file00000008.dbc": "File00000008.dbc"}},
            contents={"File00000008.dbc": _wdbc([(i, 0) for i in self.BASE_IDS], field_count=2)},
        )
        reference = table_identity(_wdbc([_item_row(i) for i in self.BASE_IDS]))
        assert state.resolve_dbc("Item.dbc", reference=reference) is None

    def test_client_path_copy_serves_as_reference(self, tmp_path: Path) -> None:
        # 我们维护的表越滚越大（每只坐骑加一行 CMD/CDI 行），只看自己那张表
        # 迟早认不出客户端的副本；客户端自己那张才是稳的参照物。
        client_dir = _make_client_dir(tmp_path, ["patch-zhCN.MPQ", "patch-zhCN-5.MPQ"])
        state = _FakeState(
            client_dir,
            {
                "patch-zhCN.MPQ": {"dbfilesclient\\item.dbc": "DBFilesClient\\Item.dbc"},
                "patch-zhCN-5.MPQ": {"file00000007.dbc": "File00000007.dbc"},
            },
            contents={
                "DBFilesClient\\Item.dbc": _wdbc([_item_row(i) for i in self.BASE_IDS]),
                "File00000007.dbc": _wdbc([_item_row(i) for i in self.BASE_IDS]),
            },
        )
        reference = table_identity(_wdbc([_item_row(i) for i in range(1, 41)]))
        copies = state.resolve_dbc_copies("Item.dbc", reference=reference)
        assert [(c.archive.label, c.form) for c in copies] == [
            ("patch-zhCN-5.MPQ", "numeric"),
            ("patch-zhCN.MPQ", "path"),
        ]

    def test_numeric_form_ambiguity_returns_all_candidates(self, tmp_path: Path) -> None:
        # 两个数字文件都像我们的表 → 都列出来（合并取并集），不替人做主
        client_dir = _make_client_dir(tmp_path, ["patch-zhCN-5.MPQ"])
        state = _FakeState(
            client_dir,
            {
                "patch-zhCN-5.MPQ": {
                    "file00000007.dbc": "File00000007.dbc",
                    "file00000009.dbc": "File00000009.dbc",
                }
            },
            contents={
                "File00000007.dbc": _wdbc([_item_row(i) for i in self.BASE_IDS + [3]]),
                "File00000009.dbc": _wdbc([_item_row(i) for i in self.BASE_IDS + [4]]),
            },
        )
        reference = table_identity(_wdbc([_item_row(i) for i in self.BASE_IDS]))
        copies = state.resolve_dbc_copies("Item.dbc", reference=reference)
        assert sorted(c.inner_path for c in copies) == [
            "File00000007.dbc",
            "File00000009.dbc",
        ]

    def test_all_copies_listed_with_effective_one_first(self, tmp_path: Path) -> None:
        # 生效的那份排在最前，旧副本也要列出来：玩家删掉某个补丁后生效的
        # 就会变成旧副本，我们的表必须也有那些行。
        client_dir = _make_client_dir(tmp_path, ["patch-zhCN.MPQ", "patch-zhCN-5.MPQ"])
        state = _FakeState(
            client_dir,
            {
                "patch-zhCN.MPQ": {"dbfilesclient\\item.dbc": "DBFilesClient\\Item.dbc"},
                "patch-zhCN-5.MPQ": {
                    "dbfilesclient\\item.dbc": "DBFilesClient\\Item.dbc",
                    "file00000007.dbc": "File00000007.dbc",
                },
            },
            contents={
                "DBFilesClient\\Item.dbc": _wdbc([_item_row(i) for i in self.BASE_IDS]),
                "File00000007.dbc": _wdbc([_item_row(i) for i in self.BASE_IDS + [90007]]),
            },
        )
        reference = table_identity(_wdbc([_item_row(i) for i in self.BASE_IDS]))
        copies = state.resolve_dbc_copies("Item.dbc", reference=reference)
        assert [(c.archive.label, c.form) for c in copies] == [
            ("patch-zhCN-5.MPQ", "path"),
            ("patch-zhCN-5.MPQ", "numeric"),
            ("patch-zhCN.MPQ", "path"),
        ]
        # 生效的那份就是列表第一个
        effective = state.resolve_dbc("Item.dbc", reference=reference)
        assert effective is not None
        assert effective.archive.label == "patch-zhCN-5.MPQ"
        assert effective.form == "path"

    def test_higher_numbered_archive_wins_over_earlier(self, tmp_path: Path) -> None:
        client_dir = _make_client_dir(tmp_path, ["patch-zhCN.MPQ", "patch-zhCN-5.MPQ"])
        state = _FakeState(
            client_dir,
            {
                "patch-zhCN.MPQ": {"dbfilesclient\\item.dbc": "DBFilesClient\\Item.dbc"},
                "patch-zhCN-5.MPQ": {"file00000007.dbc": "File00000007.dbc"},
            },
            contents={
                "DBFilesClient\\Item.dbc": _wdbc([_item_row(i) for i in self.BASE_IDS]),
                "File00000007.dbc": _wdbc([_item_row(i) for i in self.BASE_IDS + [90007]]),
            },
        )
        reference = table_identity(_wdbc([_item_row(i) for i in self.BASE_IDS]))
        resolved = state.resolve_dbc("Item.dbc", reference=reference)
        assert resolved is not None
        # 5 号的数值形态压过 4 号的路径形态（物品 90007 只在 5 号里且当时生效）
        assert resolved.archive.label == "patch-zhCN-5.MPQ"
        assert resolved.form == "numeric"

    def test_without_reference_numeric_form_is_not_resolved(self, tmp_path: Path) -> None:
        # 没有参照物就认不出数字形态 —— 只认路径形态，不猜
        client_dir = _make_client_dir(tmp_path, ["patch-zhCN-5.MPQ"])
        state = _FakeState(
            client_dir,
            {"patch-zhCN-5.MPQ": {"file00000007.dbc": "File00000007.dbc"}},
            contents={"File00000007.dbc": _wdbc([_item_row(i) for i in self.BASE_IDS])},
        )
        assert state.resolve_dbc("Item.dbc") is None

    def test_table_absent_returns_none(self, tmp_path: Path) -> None:
        client_dir = _make_client_dir(tmp_path, ["patch-zhCN-5.MPQ"])
        state = _FakeState(client_dir, {"patch-zhCN-5.MPQ": {}})
        assert state.resolve_dbc("Item.dbc") is None


def _write_baseline_snapshot(
    baseline_dir: Path, *, number: int = 9, patch_file: str = "patch-zhCN-9.mpq"
) -> None:
    baseline_dir.mkdir(parents=True, exist_ok=True)
    (baseline_dir / "baseline.mpq").write_bytes(b"MPQ\x1a baseline")
    (baseline_dir / "baseline.json").write_text(
        json.dumps({"patch_file": patch_file, "patch_number": number}), encoding="utf-8"
    )


def _write_dist_batch(dist_dir: Path, number: int, *, releasable: bool = True) -> None:
    batch = dist_dir / "20261123_040000"
    batch.mkdir(parents=True)
    name = f"patch-zhCN-{number}.mpq" if releasable else "patch-mounts.mpq"
    (batch / name).write_bytes(b"MPQ\x1a batch")
    manifest: dict[str, object] = {"obfuscation": "none"}
    if releasable:
        manifest |= {"patch_file": name, "patch_number": number}
    (batch / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")


class TestPublishedBaseline:
    """正式补丁基线：workspace/baseline 快照 + dist 现存批次。

    基线不依赖挂载的客户端卷——dist 批次可能被下线删除（复用槽位流程
    先删后发），publish 时滚动写入的快照保证删除后合并与校验仍有依据。
    """

    def _patched_roots(self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> tuple[Path, Path]:
        baseline = tmp_path / "workspace" / "baseline"
        dist = tmp_path / "workspace" / "dist"
        monkeypatch.setattr(client_state, "BASELINE_DIR", baseline)
        monkeypatch.setattr(client_state, "DIST_DIR", dist)
        return baseline, dist

    def test_snapshot_recognized_with_meta(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        baseline, _ = self._patched_roots(monkeypatch, tmp_path)
        _write_baseline_snapshot(baseline)
        state = _isolated_state(tmp_path / "Data")
        archives = state.published_archives()
        assert [(a.label, a.priority) for a in archives] == [("patch-zhCN-9.mpq", 9)]
        assert archives[0].role is ArchiveRole.OURS
        assert state.has_baseline()

    def test_dist_batch_recognized_without_snapshot(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        # 快照缺失时 dist 现存批次兜底（老版本升级上来还没跑过新 publish）
        _, dist = self._patched_roots(monkeypatch, tmp_path)
        _write_dist_batch(dist, 8)
        state = _isolated_state(tmp_path / "Data")
        assert [(a.label, a.priority) for a in state.published_archives()] == [
            ("patch-zhCN-8.mpq", 8)
        ]

    def test_snapshot_and_dist_sorted_ascending(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        baseline, dist = self._patched_roots(monkeypatch, tmp_path)
        _write_baseline_snapshot(baseline, number=9)
        _write_dist_batch(dist, 8)
        state = _isolated_state(tmp_path / "Data")
        assert [a.priority for a in state.published_archives()] == [8, 9]

    def test_unreleased_dist_dir_ignored(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        # 无发布信息（patch_number）的目录不算基线——构建产物没转正
        _, dist = self._patched_roots(monkeypatch, tmp_path)
        _write_dist_batch(dist, 6, releasable=False)
        state = _isolated_state(tmp_path / "Data")
        assert state.published_archives() == []
        assert not state.has_baseline()

    def test_corrupt_meta_falls_back_to_defaults(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        baseline, _ = self._patched_roots(monkeypatch, tmp_path)
        baseline.mkdir(parents=True)
        (baseline / "baseline.mpq").write_bytes(b"MPQ")
        (baseline / "baseline.json").write_text("not json", encoding="utf-8")
        state = _isolated_state(tmp_path / "Data")
        assert [(a.label, a.priority) for a in state.published_archives()] == [("baseline.mpq", 0)]

    def test_baseline_table_copies_newest_first(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        # 基线档案里的表按路径形态解析，编号降序（最新在前）
        baseline, dist = self._patched_roots(monkeypatch, tmp_path)
        _write_baseline_snapshot(baseline, number=9)
        _write_dist_batch(dist, 8)
        state = _FakeState(
            tmp_path / "Data",
            {
                "patch-zhCN-9.mpq": {"dbfilesclient\\item.dbc": "DBFilesClient\\Item.dbc"},
                "patch-zhCN-8.mpq": {"dbfilesclient\\item.dbc": "DBFilesClient\\Item.dbc"},
            },
        )
        copies = state.baseline_table_copies("Item.dbc")
        assert [(c.archive.label, c.form) for c in copies] == [
            ("patch-zhCN-9.mpq", "path"),
            ("patch-zhCN-8.mpq", "path"),
        ]

    def test_baseline_table_copies_empty_when_absent(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        self._patched_roots(monkeypatch, tmp_path)
        state = _FakeState(tmp_path / "Data", {})
        assert state.baseline_table_copies("Item.dbc") == []
