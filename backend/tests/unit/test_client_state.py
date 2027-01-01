"""client_state 单元测试（档案链全部注入，不依赖客户端卷与真实 MPQ）。"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from app.core.config import settings
from app.patches import client_state
from app.patches.client_state import (
    ArchiveRole,
    ClientArchive,
    ClientState,
    ResolvedFile,
    dbc_ids,
    dbc_row_digests,
    dbc_shape,
    normalize_path,
)
from app.patches.client_state import cache as cs_cache
from app.patches.client_state import state as cs_state
from tests.factories import make_wdbc


def _item_row(item_id: int) -> tuple[int, ...]:
    """一条 Item.dbc 记录（ID + 7 个 int32 字段）。"""
    return (item_id, 0, 0, 0, 0, 100, 0, 0)


def _archive(
    label: str,
    *,
    role: ArchiveRole = ArchiveRole.PUBLISHER,
    priority: int = 5,
) -> ClientArchive:
    """构造测试档案（路径只是占位，清单由注入提供）。"""
    return ClientArchive(Path("/archives") / label, role, priority, label)


class _FakeState(ClientState):
    """注入式客户端状态：档案链、清单与文件内容都由测试给定。"""

    def __init__(
        self,
        archives: list[ClientArchive],
        listings: dict[str, dict[str, str]],
        contents: dict[str, bytes] | None = None,
    ) -> None:
        super().__init__()
        self._archives = archives
        self._injected_listings = listings
        self._contents = contents or {}

    def listing(self, archive: ClientArchive) -> dict[str, str]:  # type: ignore[override]
        return self._injected_listings.get(archive.label, {})

    def read_archive_file(self, archive_path: Path, inner_path: str) -> bytes:  # type: ignore[override]
        try:
            return self._contents[inner_path]
        except KeyError:
            raise client_state.ClientStateError(
                f"读取档案文件失败：{inner_path}（[!] Failed: File doesn't exist）"
            ) from None


class TestNormalizePath:
    def test_lowercases_and_uses_backslash(self) -> None:
        assert (
            normalize_path("Interface/ICONS/INV_Bronto.blp") == "interface\\icons\\inv_bronto.blp"
        )

    def test_already_normalized_is_unchanged(self) -> None:
        assert normalize_path("dbfilesclient\\item.dbc") == "dbfilesclient\\item.dbc"


class TestDbcPrimitives:
    def test_shape_of_valid_file(self) -> None:
        data = make_wdbc([(1, 0, 0, 0, 0, 100, 0, 0), (2, 1, 1, 0, 0, 101, 0, 0)])
        assert dbc_shape(data) == (2, 8, 32)

    def test_shape_of_garbage_is_none(self) -> None:
        assert dbc_shape(b"not a dbc") is None
        assert dbc_shape(b"") is None

    def test_ids_are_first_field(self) -> None:
        data = make_wdbc([(7, 0, 0, 0, 0, 100, 0, 0), (9, 0, 0, 0, 0, 101, 0, 0)])
        assert dbc_ids(data) == {7, 9}

    def test_row_digests_detect_changed_row(self) -> None:
        data = make_wdbc([(7, 0, 0, 0, 0, 100, 0, 0)])
        changed = make_wdbc([(7, 5, 0, 0, 0, 100, 0, 0)])
        assert dbc_row_digests(data)[7] != dbc_row_digests(changed)[7]

    def test_row_digests_stable_for_same_bytes(self) -> None:
        data = make_wdbc([(7, 0, 0, 0, 0, 100, 0, 0)])
        assert dbc_row_digests(data)[7] == dbc_row_digests(data)[7]


class TestArchives:
    """档案链只来自自存的 patch-5 全量基线，不再扫描客户端卷。"""

    def test_available_when_baseline_registered(self, tmp_path: Path) -> None:
        mpq = tmp_path / "patch-zhCN-5.mpq"
        mpq.write_bytes(b"MPQ\x1a baseline")
        state = ClientState(full_baseline_mpq=mpq)
        assert state.available is True
        assert [a.role for a in state.archives()] == [ArchiveRole.PUBLISHER]
        assert [a.priority for a in state.archives()] == [5]

    def test_unavailable_without_baseline(self) -> None:
        state = ClientState()
        assert state.available is False
        assert state.archives() == []

    def test_missing_baseline_file_not_registered(self, tmp_path: Path) -> None:
        state = ClientState(full_baseline_mpq=tmp_path / "gone.mpq")
        assert state.available is False
        assert state.archives() == []


class TestResolveAsset:
    def test_highest_priority_archive_wins(self) -> None:
        state = _FakeState(
            [_archive("patch-4.mpq", priority=4), _archive("patch-zhCN-5.mpq", priority=5)],
            {
                "patch-4.mpq": {"interface\\icons\\a.blp": "Interface\\Icons\\a.blp"},
                "patch-zhCN-5.mpq": {"interface\\icons\\a.blp": "Interface\\Icons\\a.blp"},
            },
        )
        resolved = state.resolve_asset("Interface/icons/a.blp")
        assert resolved is not None
        assert resolved.archive.label == "patch-zhCN-5.mpq"

    def test_path_is_case_insensitive(self) -> None:
        state = _FakeState(
            [_archive("patch-zhCN-5.mpq")],
            {"patch-zhCN-5.mpq": {"interface\\icons\\inv_x.blp": "Interface\\Icons\\INV_X.blp"}},
        )
        assert state.has_asset("Interface/icons/INV_X.blp")
        assert state.has_asset("Interface/ICONS/inv_x.blp")

    def test_missing_asset_returns_none(self) -> None:
        state = _FakeState([_archive("patch-zhCN-5.mpq")], {"patch-zhCN-5.mpq": {}})
        assert state.resolve_asset("Interface/icons/a.blp") is None
        assert state.has_asset("Interface/icons/a.blp") is False

    def test_publisher_scope_excludes_our_patch(self) -> None:
        # 图标去重只看发行方档案：我们自己的旧补丁不算「客户端已有」
        state = _FakeState(
            [
                _archive("patch-zhCN-5.mpq"),
                _archive("patch-zhCN-9.mpq", role=ArchiveRole.OURS, priority=9),
            ],
            {
                "patch-zhCN-5.mpq": {},
                "patch-zhCN-9.mpq": {"interface\\icons\\a.blp": "Interface\\Icons\\a.blp"},
            },
        )
        resolved = state.resolve_asset("Interface/icons/a.blp")
        assert resolved is not None
        assert resolved.archive.label == "patch-zhCN-9.mpq"
        publisher_only = state.resolve_asset("Interface/icons/a.blp", scope="publisher")
        assert publisher_only is None


class TestResolveDbc:
    """表解析：链上只有路径形态 ``DBFilesClient\\<表名>``，命中即生效。"""

    def test_path_form_resolved(self) -> None:
        state = _FakeState(
            [_archive("patch-zhCN-5.mpq")],
            {"patch-zhCN-5.mpq": {"dbfilesclient\\item.dbc": "DBFilesClient\\Item.dbc"}},
        )
        resolved = state.resolve_dbc("Item.dbc")
        assert resolved is not None
        assert resolved.form == "path"
        assert resolved.inner_path == "DBFilesClient\\Item.dbc"

    def test_all_copies_listed_with_effective_one_first(self) -> None:
        # 生效的那份排在最前，旧副本也要列出来：玩家删掉某个补丁后生效的
        # 就会变成旧副本，我们的表必须也有那些行。
        state = _FakeState(
            [_archive("patch-4.mpq", priority=4), _archive("patch-zhCN-5.mpq", priority=5)],
            {
                "patch-4.mpq": {"dbfilesclient\\item.dbc": "DBFilesClient\\Item.dbc"},
                "patch-zhCN-5.mpq": {"dbfilesclient\\item.dbc": "DBFilesClient\\Item.dbc"},
            },
        )
        copies = state.resolve_dbc_copies("Item.dbc")
        assert [(c.archive.label, c.form) for c in copies] == [
            ("patch-zhCN-5.mpq", "path"),
            ("patch-4.mpq", "path"),
        ]
        effective = state.resolve_dbc("Item.dbc")
        assert effective is not None
        assert effective.archive.label == "patch-zhCN-5.mpq"

    def test_scope_all_includes_our_patches(self) -> None:
        state = _FakeState(
            [
                _archive("patch-zhCN-5.mpq"),
                _archive("patch-zhCN-9.mpq", role=ArchiveRole.OURS, priority=9),
            ],
            {
                "patch-zhCN-5.mpq": {"dbfilesclient\\item.dbc": "DBFilesClient\\Item.dbc"},
                "patch-zhCN-9.mpq": {"dbfilesclient\\item.dbc": "DBFilesClient\\Item.dbc"},
            },
        )
        copies = state.resolve_dbc_copies("Item.dbc", scope="all")
        assert [c.archive.label for c in copies] == ["patch-zhCN-9.mpq", "patch-zhCN-5.mpq"]
        assert [c.archive.label for c in state.resolve_dbc_copies("Item.dbc")] == [
            "patch-zhCN-5.mpq"
        ]

    def test_table_absent_returns_none(self) -> None:
        state = _FakeState([_archive("patch-zhCN-5.mpq")], {"patch-zhCN-5.mpq": {}})
        assert state.resolve_dbc("Item.dbc") is None
        assert state.resolve_dbc_copies("Item.dbc") == []

    def test_ours_same_slot_outranks_publisher_baseline(self) -> None:
        """正式补丁与发行方基线同为 5 号（同名覆盖）：角色组 OURS 必须压过 PUBLISHER。

        2026-12-29 起正式补丁统一 5 号——链上第一次出现同号档案，排序若只看
        编号，发行方旧 5 号就会跟我们的 5 号并列甚至压过它，生效副本解析反了
        会把我们的合并结果当成「客户端已有」而整表丢弃。
        """
        publisher = _archive("patch-zhCN-5.mpq", role=ArchiveRole.PUBLISHER, priority=5)
        ours = _archive("patch-zhCN-5.mpq", role=ArchiveRole.OURS, priority=5)
        chain = sorted([publisher, ours], key=lambda a: a.order_key)
        assert chain[-1] is ours

        state = _FakeState(
            chain,
            {
                "patch-zhCN-5.mpq": {"dbfilesclient\\item.dbc": "DBFilesClient\\Item.dbc"},
            },
        )
        copies = state.resolve_dbc_copies("Item.dbc", scope="all")
        assert [c.archive.role for c in copies] == [ArchiveRole.OURS, ArchiveRole.PUBLISHER]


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

    基线不依赖客户端卷——dist 批次可能被下线删除（复用槽位流程
    先删后发），publish 时滚动写入的快照保证删除后合并与校验仍有依据。
    """

    def _patched_roots(self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> tuple[Path, Path]:
        baseline = tmp_path / "workspace" / "baseline"
        dist = tmp_path / "workspace" / "dist"
        monkeypatch.setattr(settings, "workspace_dir", tmp_path / "workspace")
        return baseline, dist

    def test_snapshot_recognized_with_meta(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        baseline, _ = self._patched_roots(monkeypatch, tmp_path)
        _write_baseline_snapshot(baseline)
        state = ClientState()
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
        state = ClientState()
        assert [(a.label, a.priority) for a in state.published_archives()] == [
            ("patch-zhCN-8.mpq", 8)
        ]

    def test_snapshot_and_dist_sorted_ascending(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        baseline, dist = self._patched_roots(monkeypatch, tmp_path)
        _write_baseline_snapshot(baseline, number=9)
        _write_dist_batch(dist, 8)
        state = ClientState()
        assert [a.priority for a in state.published_archives()] == [8, 9]

    def test_unreleased_dist_dir_ignored(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        # 无发布信息（patch_number）的目录不算基线——构建产物没转正
        _, dist = self._patched_roots(monkeypatch, tmp_path)
        _write_dist_batch(dist, 6, releasable=False)
        state = ClientState()
        assert state.published_archives() == []
        assert not state.has_baseline()

    def test_corrupt_meta_falls_back_to_defaults(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        baseline, _ = self._patched_roots(monkeypatch, tmp_path)
        baseline.mkdir(parents=True)
        (baseline / "baseline.mpq").write_bytes(b"MPQ")
        (baseline / "baseline.json").write_text("not json", encoding="utf-8")
        state = ClientState()
        assert [(a.label, a.priority) for a in state.published_archives()] == [("baseline.mpq", 0)]

    def test_baseline_table_copies_newest_first(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        # 基线档案里的表按路径形态解析，编号降序（最新在前）
        baseline, dist = self._patched_roots(monkeypatch, tmp_path)
        _write_baseline_snapshot(baseline, number=9)
        _write_dist_batch(dist, 8)
        state = _FakeState(
            [],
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
        state = _FakeState([], {})
        assert state.baseline_table_copies("Item.dbc") == []

    def test_baseline_table_probed_when_listing_obfuscated(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        # 混淆基线：剥了 (listfile) 后清单只剩占位名，按路径形态显式探测
        # 仍要能取到表——否则合并丢行、行保全校验空转（2026-12-13 实锤）
        baseline, _ = self._patched_roots(monkeypatch, tmp_path)
        _write_baseline_snapshot(baseline, number=5, patch_file="patch-zhCN-5.mpq")
        state = _FakeState(
            [],
            {"patch-zhCN-5.mpq": {"file00000001.dbc": "File00000001.dbc"}},
            contents={"DBFilesClient\\Item.dbc": make_wdbc([_item_row(1)])},
        )
        copies = state.baseline_table_copies("Item.dbc")
        assert [(c.archive.label, c.form, c.inner_path) for c in copies] == [
            ("patch-zhCN-5.mpq", "path", "DBFilesClient\\Item.dbc")
        ]

    def test_probe_miss_when_obfuscated_archive_lacks_table(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        baseline, _ = self._patched_roots(monkeypatch, tmp_path)
        _write_baseline_snapshot(baseline, number=5, patch_file="patch-zhCN-5.mpq")
        state = _FakeState([], {"patch-zhCN-5.mpq": {"file00000001.blp": "File00000001.blp"}})
        assert state.baseline_table_copies("Item.dbc") == []


def _cache_listing_name(archive: ClientArchive) -> str:
    stat = archive.path.stat()
    return f"{archive.label}-{stat.st_mtime_ns}-{stat.st_size}.txt"


class TestCacheEviction:
    """缓存变体淘汰：槽位重发后档案同名但磁盘身份已变，旧键永远不再命中。"""

    def test_listing_evicts_stale_variants_of_same_label(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        monkeypatch.setattr(settings, "workspace_dir", tmp_path / "workspace")
        listings = tmp_path / "workspace" / "client-state" / "listings"
        listings.mkdir(parents=True)
        stale = listings / "patch-zhCN-5.mpq-1-1.txt"
        stale.write_text("stale", encoding="utf-8")
        other_label = listings / "patch-zhCN-6.mpq-1-1.txt"
        other_label.write_text("keep", encoding="utf-8")
        unrelated = listings / "notes.txt"
        unrelated.write_text("keep", encoding="utf-8")
        monkeypatch.setattr(cs_cache, "mpq_listing", lambda _p: {"dbfilesclient\\item.dbc": "X"})
        mpq = tmp_path / "patch-zhCN-5.mpq"
        mpq.write_bytes(b"MPQ\x1a baseline")

        state = ClientState(full_baseline_mpq=mpq)
        archive = state.archives()[0]
        state.listing(archive)

        assert (listings / _cache_listing_name(archive)).is_file()
        assert not stale.exists()
        assert other_label.exists()
        assert unrelated.exists()

    def test_same_label_archives_keep_their_own_variants(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        # 快照 baseline.mpq 与 dist 批次的 label 都是 patch-zhCN-5.mpq：
        # 两者的现行缓存都要保住，只淘汰哪个都对不上的旧键
        baseline = tmp_path / "workspace" / "baseline"
        dist = tmp_path / "workspace" / "dist"
        monkeypatch.setattr(settings, "workspace_dir", tmp_path / "workspace")
        _write_baseline_snapshot(baseline, number=5, patch_file="patch-zhCN-5.mpq")
        _write_dist_batch(dist, 5)
        listings = tmp_path / "workspace" / "client-state" / "listings"
        listings.mkdir(parents=True)
        stale = listings / "patch-zhCN-5.mpq-1-1.txt"
        stale.write_text("stale", encoding="utf-8")
        monkeypatch.setattr(cs_cache, "mpq_listing", lambda _p: {"x": "X"})

        state = ClientState()
        archives = state.published_archives()
        assert len(archives) == 2
        for archive in archives:
            state.listing(archive)

        for archive in archives:
            assert (listings / _cache_listing_name(archive)).is_file()
        assert not stale.exists()

    def test_preexisting_live_variants_survive_eviction(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        """两份现行缓存都已落盘（进程重启后的真实形态）：读一份不得删掉另一份。

        回归用例——淘汰端曾漏掉 listing 的 ``.txt`` 后缀，把链上另一份同名
        档案的现行缓存当成旧变体删掉，害得每次重启都要重新列举几百 MB 档案。
        """
        baseline = tmp_path / "workspace" / "baseline"
        dist = tmp_path / "workspace" / "dist"
        monkeypatch.setattr(settings, "workspace_dir", tmp_path / "workspace")
        _write_baseline_snapshot(baseline, number=5, patch_file="patch-zhCN-5.mpq")
        _write_dist_batch(dist, 5)
        listings = tmp_path / "workspace" / "client-state" / "listings"
        listings.mkdir(parents=True)
        monkeypatch.setattr(cs_cache, "mpq_listing", lambda _p: {"x": "X"})

        state = ClientState()
        archives = state.published_archives()
        cached = [listings / _cache_listing_name(archive) for archive in archives]
        for path in cached:
            path.write_text("cached", encoding="utf-8")

        state.listing(archives[0])

        assert all(path.is_file() for path in cached)

    def test_extract_table_evicts_stale_table_dirs(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        monkeypatch.setattr(settings, "workspace_dir", tmp_path / "workspace")
        tables = tmp_path / "workspace" / "client-state" / "tables"
        stale = tables / "patch-zhCN-5.mpq-1-1"
        stale.mkdir(parents=True)
        (stale / "Item.dbc").write_bytes(b"old")
        legacy = tables / "patch-zhCN-5.mpq"  # 早期不带磁盘身份的缓存目录
        legacy.mkdir()
        monkeypatch.setattr(cs_state, "mpq_read", lambda _p, _inner: make_wdbc([_item_row(1)]))
        mpq = tmp_path / "patch-zhCN-5.mpq"
        mpq.write_bytes(b"MPQ\x1a baseline")

        state = ClientState(full_baseline_mpq=mpq)
        archive = state.archives()[0]
        target = state.extract_table(ResolvedFile(archive, "DBFilesClient\\Item.dbc", "path"))

        assert target.parent.name.startswith("patch-zhCN-5.mpq-")
        assert target.read_bytes() == make_wdbc([_item_row(1)])
        assert not stale.exists()
        assert not legacy.exists()
