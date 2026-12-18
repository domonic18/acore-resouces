"""dbc_merge 单元测试（用构造出来的 WDBC 夹具，不依赖真实客户端）。"""

from __future__ import annotations

import struct
from pathlib import Path

import pytest
import yaml

from app.core.config import settings
from app.patches.client_state import dbc_ids
from app.patches.dbc_merge import (
    ClientCopies,
    DbcMergeError,
    RetiredRows,
    load_retired_ids,
    merge_table,
    resolve_merge_copies,
    verify_mpq_preserves_client_rows,
    verify_row_preservation,
)
from app.patches.dbc_merge import client as dbc_client


def _wdbc(records: list[tuple[int, ...]], *, field_count: int = 8) -> bytes:
    """构造 WDBC 字节流（字段全为 int32，无字符串块）。"""
    record_size = field_count * 4
    body = b"".join(struct.pack(f"<{field_count}I", *record) for record in records)
    header = b"WDBC" + struct.pack("<4I", len(records), field_count, record_size, 0)
    return header + body


def _item_row(item_id: int, display_id: int = 100) -> tuple[int, ...]:
    """一条 Item.dbc 记录（ID + 7 个 int32 字段）。"""
    return (item_id, 0, 0, 0, 0, display_id, 0, 0)


def _write(tmp_path: Path, name: str | Path, data: bytes) -> Path:
    """按逻辑表名落盘——wow-dbc-tool 按文件名查 schema，名字不能随意改。"""
    path = tmp_path / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return path


class TestMergeTable:
    def test_copies_our_table_when_client_has_none(self, tmp_path: Path) -> None:
        ours = _write(tmp_path, "Item.dbc", _wdbc([_item_row(1), _item_row(2)]))
        out = tmp_path / "out" / "Item.dbc"
        result = merge_table("Item.dbc", ours, out, None)
        assert out.read_bytes() == ours.read_bytes()
        assert result.client_rows == 0
        assert result.our_rows == 2
        assert result.merged_rows == 2
        assert result.restored_ids == []

    def test_keeps_our_file_verbatim_when_client_rows_are_subset(self, tmp_path: Path) -> None:
        ours = _write(tmp_path, "Item.dbc", _wdbc([_item_row(1), _item_row(2)]))
        client = _write(tmp_path, Path("client") / "Item.dbc", _wdbc([_item_row(1)]))
        out = tmp_path / "out" / "Item.dbc"
        result = merge_table("Item.dbc", ours, out, ClientCopies([client]))
        # 不重写：字符串块顺序不动，客户端有而我们没有的行数为 0
        assert out.read_bytes() == ours.read_bytes()
        assert result.restored_ids == []
        assert result.merged_rows == 2

    def test_records_conflicts_when_same_id_differs(self, tmp_path: Path) -> None:
        ours = _write(tmp_path, "Item.dbc", _wdbc([_item_row(1, 100), _item_row(2, 101)]))
        client = _write(tmp_path, Path("client") / "Item.dbc", _wdbc([_item_row(2, 999)]))
        out = tmp_path / "out" / "Item.dbc"
        result = merge_table("Item.dbc", ours, out, ClientCopies([client]))
        assert result.conflict_ids == [2]
        # 冲突保留我们的值
        assert out.read_bytes() == ours.read_bytes()

    def test_restores_client_only_rows(self, tmp_path: Path) -> None:
        ours = _write(tmp_path, "Item.dbc", _wdbc([_item_row(1), _item_row(2)]))
        client = _write(
            tmp_path,
            Path("client") / "Item.dbc",
            _wdbc([_item_row(1), _item_row(2), _item_row(90007)]),
        )
        out = tmp_path / "out" / "Item.dbc"
        result = merge_table(
            "Item.dbc", ours, out, ClientCopies([client], source="patch-zhCN-5.mpq")
        )
        assert result.restored_ids == [90007]
        assert result.merged_rows == 3
        assert dbc_ids(out.read_bytes()) == {1, 2, 90007}

    def test_merged_rows_sorted_by_id(self, tmp_path: Path) -> None:
        # 客户端按 ID 二分查找，追加行落在升序区间外会查不到
        ours = _write(tmp_path, "Item.dbc", _wdbc([_item_row(10)]))
        client = _write(tmp_path, Path("client") / "Item.dbc", _wdbc([_item_row(5), _item_row(10)]))
        out = tmp_path / "out" / "Item.dbc"
        merge_table("Item.dbc", ours, out, ClientCopies([client]))
        data = out.read_bytes()
        record_count = struct.unpack_from("<I", data, 4)[0]
        record_size = struct.unpack_from("<I", data, 12)[0]
        ids = [
            struct.unpack_from("<I", data, 20 + index * record_size)[0]
            for index in range(record_count)
        ]
        assert ids == sorted(ids)

    def test_shape_mismatch_raises(self, tmp_path: Path) -> None:
        ours = _write(tmp_path, "Item.dbc", _wdbc([_item_row(1)]))
        client = _write(tmp_path, Path("client") / "Item.dbc", _wdbc([(1, 2)], field_count=2))
        with pytest.raises(DbcMergeError, match="字段布局不一致"):
            merge_table("Item.dbc", ours, tmp_path / "out.dbc", ClientCopies([client]))

    def test_missing_rows_without_schema_raises(self, tmp_path: Path) -> None:
        # SpellIcon.dbc 的 schema 是空壳，没有注册 schema 就不能补行
        ours = _write(tmp_path, "SpellIcon.dbc", _wdbc([(1, 0, 0, 0, 0, 0, 0, 0)]))
        client = _write(
            tmp_path,
            Path("client") / "SpellIcon.dbc",
            _wdbc([(1, 0, 0, 0, 0, 0, 0, 0), (2, 0, 0, 0, 0, 0, 0, 0)]),
        )
        with pytest.raises(DbcMergeError, match="schema"):
            merge_table("SpellIcon.dbc", ours, tmp_path / "out.dbc", ClientCopies([client]))

    def test_result_dict_shape(self, tmp_path: Path) -> None:
        ours = _write(tmp_path, "Item.dbc", _wdbc([_item_row(1)]))
        client = _write(tmp_path, Path("client") / "Item.dbc", _wdbc([_item_row(1), _item_row(2)]))
        result = merge_table(
            "Item.dbc",
            ours,
            tmp_path / "out.dbc",
            ClientCopies([client], source="patch-zhCN-5.mpq", form="numeric"),
        )
        payload = result.to_dict()
        assert payload["table"] == "Item.dbc"
        assert payload["client_source"] == "patch-zhCN-5.mpq"
        assert payload["client_form"] == "numeric"
        assert payload["restored_count"] == 1
        assert payload["restored_ids"] == [2]
        assert payload["missing_ids"] == []


class TestVerifyRowPreservation:
    def test_reports_missing_ids(self, tmp_path: Path) -> None:
        merged = _write(tmp_path, Path("merged") / "Item.dbc", _wdbc([_item_row(1)]))
        client = _write(
            tmp_path, Path("client") / "Item.dbc", _wdbc([_item_row(1), _item_row(90007)])
        )
        assert verify_row_preservation(merged, client) == [90007]

    def test_passes_when_superset(self, tmp_path: Path) -> None:
        merged = _write(tmp_path, Path("merged") / "Item.dbc", _wdbc([_item_row(1), _item_row(2)]))
        client = _write(tmp_path, Path("client") / "Item.dbc", _wdbc([_item_row(1)]))
        assert verify_row_preservation(merged, client) == []


class TestVerifyMpqPreservesClientRows:
    """校验 MPQ 里的表是否覆盖客户端表的全部行（发布前的最后一道闸）。"""

    @staticmethod
    def _copy(archive_path: str, label: str, inner_path: str):
        """构造 ResolvedFile 形状的假副本（duck typing）。"""
        copy = type("R", (), {})()
        copy.archive = type("A", (), {"label": label, "path": Path(archive_path)})()
        copy.inner_path = inner_path
        copy.form = "path"
        return copy

    def _patch_mpq(self, monkeypatch: pytest.MonkeyPatch, tables: dict[str, bytes]) -> Path:
        """伪造 MPQ 读取：清单与文件内容由测试给定。"""

        listing = {f"dbfilesclient\\{name}".lower(): name for name in tables}
        monkeypatch.setattr(dbc_client, "mpq_listing", lambda _path: listing)
        monkeypatch.setattr(dbc_client, "mpq_read", lambda _path, inner: tables[inner])
        return Path("fake-patch.mpq")

    def test_reports_table_missing_client_rows(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        client = _write(
            tmp_path, Path("client") / "Item.dbc", _wdbc([_item_row(1), _item_row(90007)])
        )
        volume_copy = self._copy("/v/patch-5.mpq", "patch-zhCN-5.mpq", "File00000007.dbc")

        class _State:
            available = True

            def resolve_dbc_copies(self, _table: str, *, scope: str = "publisher") -> list:
                return [volume_copy]

            def baseline_table_copies(self, _table: str) -> list:
                return []

            def extract_table(self, _resolved: object, name: str | None = None) -> Path:
                return client

        mpq = self._patch_mpq(monkeypatch, {"Item.dbc": _wdbc([_item_row(1)])})
        problems = verify_mpq_preserves_client_rows(mpq, _State())  # type: ignore[arg-type]
        assert len(problems) == 1
        assert "90007" in problems[0]

    def test_passes_when_mpq_table_is_superset(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        client = _write(tmp_path, Path("client") / "Item.dbc", _wdbc([_item_row(1)]))
        client_bytes = client.read_bytes()
        volume_copy = self._copy("/v/patch-5.mpq", "patch-zhCN-5.mpq", "DBFilesClient\\Item.dbc")

        class _State:
            available = True

            def resolve_dbc_copies(self, _table: str, *, scope: str = "publisher") -> list:
                return [volume_copy]

            def baseline_table_copies(self, _table: str) -> list:
                return []

            def extract_table(self, _resolved: object, name: str | None = None) -> Path:
                return client

        mpq = self._patch_mpq(monkeypatch, {"Item.dbc": client_bytes})
        assert verify_mpq_preserves_client_rows(mpq, _State()) == []  # type: ignore[arg-type]

    def test_baseline_copies_checked_when_volume_unavailable(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        # 客户端卷没挂载时，正式补丁基线兜底：新补丁不得比已发布的
        # 正式补丁少任何行（2026-11-29 图标消失事故的回归防线）
        baseline_table = _write(
            tmp_path, Path("baseline") / "Item.dbc", _wdbc([_item_row(1), _item_row(90007)])
        )
        baseline_copy = self._copy("/b/baseline.mpq", "patch-zhCN-9.mpq", "DBFilesClient\\Item.dbc")

        class _State:
            available = False

            def resolve_dbc_copies(self, _table: str, *, scope: str = "publisher") -> list:
                return []

            def baseline_table_copies(self, _table: str) -> list:
                return [baseline_copy]

            def extract_table(self, _resolved: object, name: str | None = None) -> Path:
                return baseline_table

        mpq = self._patch_mpq(monkeypatch, {"Item.dbc": _wdbc([_item_row(1)])})
        problems = verify_mpq_preserves_client_rows(mpq, _State())  # type: ignore[arg-type]
        assert len(problems) == 1
        assert "patch-zhCN-9.mpq" in problems[0]
        assert "90007" in problems[0]

    def test_obfuscated_mpq_without_tables_raises(self, monkeypatch: pytest.MonkeyPatch) -> None:
        # 混淆包清单只剩占位名：不传 tables 就无法枚举表，静默放行等于
        # 丢行事故复发（2026-12-13 实锤），必须显式报错

        monkeypatch.setattr(
            dbc_client,
            "mpq_listing",
            lambda _path: {"file00000001.dbc": "File00000001.dbc"},
        )
        with pytest.raises(DbcMergeError, match="混淆包"):
            verify_mpq_preserves_client_rows(Path("fake.mpq"), None)  # type: ignore[arg-type]

    def test_obfuscated_mpq_verified_with_explicit_tables(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:

        baseline_table = _write(
            tmp_path, Path("baseline") / "Item.dbc", _wdbc([_item_row(1), _item_row(90007)])
        )
        baseline_copy = self._copy("/b/baseline.mpq", "patch-zhCN-6.mpq", "DBFilesClient\\Item.dbc")

        class _State:
            available = False

            def resolve_dbc_copies(self, _table: str, *, scope: str = "publisher") -> list:
                return []

            def baseline_table_copies(self, _table: str) -> list:
                return [baseline_copy]

            def extract_table(self, _resolved: object, name: str | None = None) -> Path:
                return baseline_table

        monkeypatch.setattr(
            dbc_client, "mpq_listing", lambda _path: {"file00000001.dbc": "File00000001.dbc"}
        )
        monkeypatch.setattr(dbc_client, "mpq_read", lambda _path, _inner: _wdbc([_item_row(1)]))
        problems = verify_mpq_preserves_client_rows(
            Path("fake.mpq"),
            _State(),
            tables=["Item.dbc"],  # type: ignore[arg-type]
        )
        assert len(problems) == 1
        assert "90007" in problems[0]


class TestResolveMergeCopies:
    """合并基线解析：客户端卷发行方档案在前，正式补丁基线殿后。"""

    @staticmethod
    def _copy(archive_path: str, label: str, inner_path: str):
        copy = type("R", (), {})()
        copy.archive = type("A", (), {"label": label, "path": Path(archive_path)})()
        copy.inner_path = inner_path
        copy.form = "path"
        return copy

    def test_baseline_only_when_volume_unavailable(self, tmp_path: Path) -> None:
        # 卷不可用且未注册 patch-5 基线：发行方解析为空，只用正式补丁基线。
        baseline_copy = self._copy("/b/baseline.mpq", "patch-zhCN-9.mpq", "DBFilesClient\\Item.dbc")

        class _State:
            available = False

            def resolve_dbc_copies(self, _table: str, *, scope: str = "publisher") -> list:
                return []

            def baseline_table_copies(self, _table: str) -> list:
                return [baseline_copy]

        copies = resolve_merge_copies("Item.dbc", _State())  # type: ignore[arg-type]
        assert [c.archive.label for c in copies] == ["patch-zhCN-9.mpq"]

    def test_full_baseline_even_when_volume_unavailable(self, tmp_path: Path) -> None:
        # 卷不可用但注册了 patch-5 全量基线：发行方副本照常参与合并，
        # 且排在正式补丁基线之前（生效的那份在最前）。
        p5_copy = self._copy("/p5/patch-zhCN-5.mpq", "patch-zhCN-5.mpq", "DBFilesClient\\Item.dbc")
        baseline_copy = self._copy("/b/baseline.mpq", "patch-zhCN-9.mpq", "DBFilesClient\\Item.dbc")

        class _State:
            available = False

            def resolve_dbc_copies(self, _table: str, *, scope: str = "publisher") -> list:
                return [p5_copy]

            def baseline_table_copies(self, _table: str) -> list:
                return [baseline_copy]

        copies = resolve_merge_copies("Item.dbc", _State())  # type: ignore[arg-type]
        assert [c.archive.label for c in copies] == ["patch-zhCN-5.mpq", "patch-zhCN-9.mpq"]

    def test_volume_first_then_baseline_deduped(self, tmp_path: Path) -> None:
        # 链上档案与基线指向同一 (path, inner_path) 时只留一份；
        # 内路径不同的副本（如快照外的更老副本）并入并集。
        volume = self._copy("/v/patch-5.mpq", "patch-zhCN-5.mpq", "DBFilesClient\\Item.dbc")
        baseline = self._copy("/b/baseline.mpq", "patch-zhCN-9.mpq", "DBFilesClient\\Item.dbc")
        baseline_alt = self._copy(
            "/b/baseline.mpq", "patch-zhCN-9.mpq", "DBFilesClient\\Item_old.dbc"
        )

        class _State:
            available = True

            def resolve_dbc_copies(self, _table: str, *, scope: str = "publisher") -> list:
                return [volume, baseline]

            def baseline_table_copies(self, _table: str) -> list:
                return [baseline, baseline_alt]

        copies = resolve_merge_copies("Item.dbc", _State())  # type: ignore[arg-type]
        assert [(c.archive.label, c.inner_path) for c in copies] == [
            ("patch-zhCN-5.mpq", "DBFilesClient\\Item.dbc"),
            ("patch-zhCN-9.mpq", "DBFilesClient\\Item.dbc"),
            ("patch-zhCN-9.mpq", "DBFilesClient\\Item_old.dbc"),
        ]


@pytest.fixture(autouse=True)
def _retired_list(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Path:
    """每个用例的退役行名单指向空文件路径（= 空名单）；需要的用例自己写入。"""
    path = tmp_path / "dbc-retired.yaml"
    monkeypatch.setattr(settings, "dbc_retired_file", path)
    return path


def _retire(path: Path, table: str, ids: list[int]) -> None:
    path.write_text(yaml.safe_dump({table: ids}), encoding="utf-8")


class TestRetiredRows:
    """退役行集合：已发布后退场的行不并回、守卫豁免、源表残留报错。"""

    def test_missing_list_file_means_no_retired(self, tmp_path: Path) -> None:
        assert load_retired_ids() == {}
        assert RetiredRows.load().for_table("Item.dbc") == frozenset()

    def test_table_name_lookup_is_case_insensitive(self, tmp_path: Path) -> None:
        _retire(tmp_path / "dbc-retired.yaml", "Item.dbc", [90007])
        assert RetiredRows.load().for_table("item.dbc") == {90007}

    def test_non_mapping_list_raises(self, tmp_path: Path) -> None:
        (tmp_path / "dbc-retired.yaml").write_text("- not-a-mapping\n", encoding="utf-8")
        with pytest.raises(DbcMergeError, match="退役行名单"):
            load_retired_ids()

    def test_non_integer_ids_raise(self, tmp_path: Path) -> None:
        (tmp_path / "dbc-retired.yaml").write_text("Item.dbc: [90007, abc]\n", encoding="utf-8")
        with pytest.raises(DbcMergeError, match="整数列表"):
            load_retired_ids()

    def test_auto_retired_unions_with_file_and_is_case_insensitive(self, tmp_path: Path) -> None:
        _retire(tmp_path / "dbc-retired.yaml", "Item.dbc", [90007])
        retired = RetiredRows.load(auto={"item.dbc": [91000], "Spell.dbc": [80500]})
        assert retired.for_table("Item.dbc") == {90007, 91000}
        assert retired.for_table("spell.dbc") == {80500}

    def test_auto_retired_belongs_to_the_instance_not_the_process(self) -> None:
        # 自动退役只属于显式构造的那个集合：其它集合（及同进程后续调用）互不可见
        first = RetiredRows.load(auto={"Item.dbc": [91000]})
        second = RetiredRows.load(auto={"Item.dbc": [91001]})
        assert first.for_table("Item.dbc") == {91000}
        assert second.for_table("Item.dbc") == {91001}
        assert RetiredRows.load().for_table("Item.dbc") == frozenset()

    def test_merge_does_not_restore_auto_retired_rows(self, tmp_path: Path) -> None:
        ours = _write(tmp_path, "Item.dbc", _wdbc([_item_row(1), _item_row(2)]))
        client = _write(
            tmp_path,
            Path("client") / "Item.dbc",
            _wdbc([_item_row(1), _item_row(2), _item_row(91000)]),
        )
        out = tmp_path / "out" / "Item.dbc"
        retired = RetiredRows.load(auto={"Item.dbc": [91000]})
        result = merge_table("Item.dbc", ours, out, ClientCopies([client]), retired=retired)
        assert out.read_bytes() == ours.read_bytes()
        assert result.restored_ids == []
        assert result.retired_skipped == [91000]
        assert RetiredRows.load().for_table("Item.dbc") == frozenset()

    def test_merge_does_not_restore_retired_rows(self, tmp_path: Path) -> None:
        # 客户端（已发布基线）有、我们撤回了：既不补回，也不触发重写
        _retire(tmp_path / "dbc-retired.yaml", "Item.dbc", [90007])
        ours = _write(tmp_path, "Item.dbc", _wdbc([_item_row(1), _item_row(2)]))
        client = _write(
            tmp_path,
            Path("client") / "Item.dbc",
            _wdbc([_item_row(1), _item_row(2), _item_row(90007)]),
        )
        out = tmp_path / "out" / "Item.dbc"
        result = merge_table("Item.dbc", ours, out, ClientCopies([client]))
        assert out.read_bytes() == ours.read_bytes()
        assert result.restored_ids == []
        assert result.retired_skipped == [90007]
        assert result.to_dict()["retired_skipped"] == [90007]

    def test_merge_restores_only_non_retired_rows(self, tmp_path: Path) -> None:
        _retire(tmp_path / "dbc-retired.yaml", "Item.dbc", [90007])
        ours = _write(tmp_path, "Item.dbc", _wdbc([_item_row(1)]))
        client = _write(
            tmp_path,
            Path("client") / "Item.dbc",
            _wdbc([_item_row(1), _item_row(90007), _item_row(90008)]),
        )
        out = tmp_path / "out" / "Item.dbc"
        result = merge_table("Item.dbc", ours, out, ClientCopies([client]))
        assert result.restored_ids == [90008]
        assert result.retired_skipped == [90007]
        assert dbc_ids(out.read_bytes()) == {1, 90008}

    def test_stale_retired_row_in_source_raises(self, tmp_path: Path) -> None:
        # 名单是「撤回」的承诺：源表还留着这行就是操作序漏了一步，不能带着出包
        _retire(tmp_path / "dbc-retired.yaml", "Item.dbc", [90007])
        ours = _write(tmp_path, "Item.dbc", _wdbc([_item_row(1), _item_row(90007)]))
        with pytest.raises(DbcMergeError, match="退役行"):
            merge_table("Item.dbc", ours, tmp_path / "out.dbc", None)

    def test_verify_row_preservation_exempts_retired_only_with_table(self, tmp_path: Path) -> None:
        _retire(tmp_path / "dbc-retired.yaml", "Item.dbc", [90007])
        merged = _write(tmp_path, Path("merged") / "Item.dbc", _wdbc([_item_row(1)]))
        client = _write(
            tmp_path, Path("client") / "Item.dbc", _wdbc([_item_row(1), _item_row(90007)])
        )
        assert verify_row_preservation(merged, client) == [90007]
        assert verify_row_preservation(merged, client, table="Item.dbc") == []
        # 显式传入的自动退役集合同样只在给出 table 时豁免
        auto = RetiredRows.load(auto={"Item.dbc": [90007]})
        assert verify_row_preservation(merged, client, retired=auto) == [90007]
        assert verify_row_preservation(merged, client, table="Item.dbc", retired=auto) == []

    def _baseline_only_state(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path, extra_ids: list[int]
    ) -> object:
        """客户端只剩正式补丁基线（无发行方卷）：基线表含 extra_ids，补丁表只有第 1 行。"""
        baseline_table = _write(
            tmp_path,
            Path("baseline") / "Item.dbc",
            _wdbc([_item_row(1), *(_item_row(rid) for rid in extra_ids)]),
        )
        baseline_copy = TestVerifyMpqPreservesClientRows._copy(
            "/b/baseline.mpq", "patch-zhCN-6.mpq", "DBFilesClient\\Item.dbc"
        )

        class _State:
            available = False

            def resolve_dbc_copies(self, _table: str, *, scope: str = "publisher") -> list:
                return []

            def baseline_table_copies(self, _table: str) -> list:
                return [baseline_copy]

            def extract_table(self, _resolved: object, name: str | None = None) -> Path:
                return baseline_table

        monkeypatch.setattr(
            dbc_client,
            "mpq_listing",
            lambda _path: {"dbfilesclient\\item.dbc": "DBFilesClient\\Item.dbc"},
        )
        monkeypatch.setattr(dbc_client, "mpq_read", lambda _path, _inner: _wdbc([_item_row(1)]))
        return _State()

    def test_verify_mpq_exempts_retired_rows(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        _retire(tmp_path / "dbc-retired.yaml", "Item.dbc", [90007])
        state = self._baseline_only_state(monkeypatch, tmp_path, [90007])
        mpq = Path("fake-patch.mpq")
        assert verify_mpq_preserves_client_rows(mpq, state) == []  # type: ignore[arg-type]
        # 名单撤掉后同一包必须被拦下（守卫仍有效，豁免只来自名单）
        (tmp_path / "dbc-retired.yaml").unlink()
        problems = verify_mpq_preserves_client_rows(mpq, state)  # type: ignore[arg-type]
        assert len(problems) == 1
        assert "90007" in problems[0]

    def test_verify_mpq_exempts_auto_retired_rows_passed_explicitly(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        # --release 刚剪掉的行不在名单文件里：只有把 manifest 的 retired_auto 显式传进来
        # 才豁免；不传或传得不全，仍按「补丁丢行」拦下
        state = self._baseline_only_state(monkeypatch, tmp_path, [90007, 91000])
        mpq = Path("fake-patch.mpq")
        full = RetiredRows.load(auto={"Item.dbc": [90007, 91000]})
        assert (
            verify_mpq_preserves_client_rows(mpq, state, retired=full) == []  # type: ignore[arg-type]
        )
        problems = verify_mpq_preserves_client_rows(mpq, state)  # type: ignore[arg-type]
        assert len(problems) == 1
        assert "90007" in problems[0] and "91000" in problems[0]
        partial = RetiredRows.load(auto={"Item.dbc": [90007]})
        problems = verify_mpq_preserves_client_rows(mpq, state, retired=partial)  # type: ignore[arg-type]
        assert len(problems) == 1
        assert "91000" in problems[0] and "90007" not in problems[0]
