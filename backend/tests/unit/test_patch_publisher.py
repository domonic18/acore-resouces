"""app.patches.publisher 发布移动语义单元测试。"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

from app.core.config import settings
from app.patches import publisher, superseded
from app.patches.dbc_merge import RetiredRows
from app.patches.preservation import check_client_preservation
from app.patches.publisher import PatchPublisherError, publish_batch, publish_patches
from tests.factories import make_batch_dir


@pytest.fixture
def pub_dirs(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> dict[str, Path]:
    """将发布范围目录指向临时目录（publish_patches 输出依赖 project_root）。"""
    mpq_dir = tmp_path / "mpq"
    dist_dir = tmp_path / "dist"
    superseded_dir = tmp_path / "dist-superseded"
    mpq_dir.mkdir()
    dist_dir.mkdir()
    monkeypatch.setattr(settings, "project_root", tmp_path)
    monkeypatch.setattr(settings, "workspace_dir", tmp_path)
    monkeypatch.setattr(settings, "mpq_output_dir", mpq_dir)
    # 行保全校验需要真实客户端与真实 MPQ，单独由 TestClientPreservation 覆盖；
    # 这里只测发布机制本身。
    monkeypatch.setattr(publisher, "check_client_preservation", lambda *a, **k: [])
    return {"mpq": mpq_dir, "dist": dist_dir, "superseded": superseded_dir}


def _make_batch(
    mpq_dir: Path,
    name: str = "20260907_024029",
    *,
    mode: str | None = "production",
    obfuscation: str | None = "basic",
) -> Path:
    """构造含 MPQ/manifest/readme/changelog/staging 的批次目录。

    mode 缺省 production：publish 只放行 ``--release`` 批次；传 "staging" 或
    None（分层上线前的历史批次）构造被守卫拒绝的调试批次。
    obfuscation 缺省 basic：传 "none" 或 None（manifest 不登记）构造被混淆
    守卫拒绝的未混淆批次。
    """
    manifest: dict[str, object] = {}
    if obfuscation is not None:
        manifest["obfuscation"] = obfuscation
    if mode is not None:
        manifest["mode"] = mode
    return make_batch_dir(
        mpq_dir,
        name,
        manifest=manifest,
        files={"readme.txt": "readme", "changelog.md": "## 玩家公告", "staging/tmp.txt": "x"},
    )


def test_publish_batch_moves_mpq_and_copies_metadata(pub_dirs: dict[str, Path]) -> None:
    """发布为移动语义：MPQ 移动改名，元数据随附复制，构建侧目录清理。"""
    batch = _make_batch(pub_dirs["mpq"])

    target = publish_batch(batch, pub_dirs["dist"], 5)

    dist_batch = pub_dirs["dist"] / "20260907_024029"
    assert target == dist_batch / "patch-zhCN-5.mpq"
    assert target.read_bytes() == b"MPQ\x1a fake"
    # dist 侧 manifest 回写发布信息：序号/文件名/大小/校验和
    stamped = json.loads((dist_batch / "manifest.json").read_text(encoding="utf-8"))
    assert stamped["obfuscation"] == "basic"
    assert stamped["patch_number"] == 5
    assert stamped["patch_file"] == "patch-zhCN-5.mpq"
    assert stamped["patch_size_bytes"] == len(b"MPQ\x1a fake")
    assert stamped["patch_sha256"] == hashlib.sha256(b"MPQ\x1a fake").hexdigest()
    assert stamped["patch_md5"] == hashlib.md5(b"MPQ\x1a fake").hexdigest()
    assert (dist_batch / "readme.txt").exists()
    assert (dist_batch / "changelog.md").read_text(encoding="utf-8") == "## 玩家公告"
    # 构建侧批次目录（含 staging 中间产物）整体清理
    assert not batch.exists()


def test_publish_batch_marks_jobs_applied(
    pub_dirs: dict[str, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    """发布后把批次内的任务标记为 applied，并更新产物路径登记。

    路径登记不更新的话，产物清单里的 MPQ 链接会指向发布前那个
    已被移动走的位置，点开是 404。
    """
    batch = _make_batch(pub_dirs["mpq"])
    (batch / "manifest.json").write_text(
        json.dumps({"jobs": ["mount_0003", "mount_0004"]}), encoding="utf-8"
    )

    marked: list[tuple[str, str, dict | None]] = []
    monkeypatch.setattr("app.patches.exporter.get_patch_job", lambda job_id: None)
    monkeypatch.setattr(
        "app.patches.exporter.update_patch_job_status",
        lambda job_id, status, output_artifacts=None, summary=None: marked.append(
            (job_id, status, output_artifacts)
        ),
    )

    publish_batch(batch, pub_dirs["dist"], 5)

    assert [(job_id, status) for job_id, status, _ in marked] == [
        ("mount_0003", "applied"),
        ("mount_0004", "applied"),
    ]


def test_publish_batch_without_mpq_raises_before_write(pub_dirs: dict[str, Path]) -> None:
    """无 MPQ 的批次报错且不在 dist 留下任何产物。"""
    batch = pub_dirs["mpq"] / "20260908_000000"
    batch.mkdir()
    (batch / "manifest.json").write_text("{}", encoding="utf-8")

    with pytest.raises(PatchPublisherError):
        publish_batch(batch, pub_dirs["dist"], 5)

    assert not (pub_dirs["dist"] / "20260908_000000").exists()


def test_publish_batches_end_to_end(pub_dirs: dict[str, Path]) -> None:
    """完整发布流程：按指定编号发布（槽位复用，不自动递增），构建侧清理。"""
    _make_batch(pub_dirs["mpq"])

    result = publish_patches(start_number=5)

    assert [item["batch"] for item in result["published"]] == ["20260907_024029"]
    assert result["next_number"] == 5
    assert result["archived"] == []
    assert (pub_dirs["dist"] / "20260907_024029" / "patch-zhCN-5.mpq").exists()
    assert not (pub_dirs["mpq"] / "20260907_024029").exists()


def test_publish_archives_superseded_batches(pub_dirs: dict[str, Path]) -> None:
    """dist 里有编号 ≥ 目标编号的批次时先归档到 dist-superseded，再以目标编号发布。

    客户端高编号后加载会压住低编号——同号旧批次会被新包覆盖同名文件，更高
    编号的旧批次会把新包整个压住；两种都不能留在 dist。编号不再自动续接
    （2026-12-29 改定：正式补丁统一 5 号，严禁 6–9）。dist 里的 6 号批次模拟
    切换槽位前的遗留现役批次：首次发 5 号时被归档。
    """
    _make_batch(pub_dirs["mpq"])
    same_slot = pub_dirs["dist"] / "20260903_010709"
    same_slot.mkdir()
    (same_slot / "patch-zhCN-5.mpq").write_bytes(b"z")
    higher = pub_dirs["dist"] / "20260904_010709"
    higher.mkdir()
    (higher / "patch-zhCN-6.mpq").write_bytes(b"z")

    result = publish_patches(start_number=5)

    assert result["archived"] == ["20260903_010709", "20260904_010709"]
    assert (pub_dirs["superseded"] / "20260903_010709" / "patch-zhCN-5.mpq").exists()
    assert (pub_dirs["superseded"] / "20260904_010709" / "patch-zhCN-6.mpq").exists()
    assert not same_slot.exists() and not higher.exists()
    assert (pub_dirs["dist"] / "20260907_024029" / "patch-zhCN-5.mpq").exists()
    assert result["next_number"] == 5


def test_publish_keeps_lower_numbered_batches(pub_dirs: dict[str, Path]) -> None:
    """编号低于目标值的 dist 批次不受影响（客户端后加载的 5 号覆盖它）。

    用合成的 4 号批次钉住归档的 ``>=`` 边界；实际 dist 不会出现 <5 的批次
    （1–4 是官方发行方的槽位，我们从不占用）。
    """
    _make_batch(pub_dirs["mpq"])
    lower = pub_dirs["dist"] / "20260903_010709"
    lower.mkdir()
    (lower / "patch-zhCN-4.mpq").write_bytes(b"z")

    result = publish_patches(start_number=5)

    assert result["archived"] == []
    assert (lower / "patch-zhCN-4.mpq").exists()
    assert not pub_dirs["superseded"].exists()


def test_archive_refuses_when_archive_dir_has_same_batch(pub_dirs: dict[str, Path]) -> None:
    """归档目录已有同名批次时整体拒绝，dist 原样不动（先校验再移动）。"""
    batch = _make_batch(pub_dirs["mpq"], "20260107_024029")
    current = pub_dirs["dist"] / "20260103_010709"
    current.mkdir()
    (current / "patch-zhCN-5.mpq").write_bytes(b"z")
    clash = pub_dirs["superseded"] / "20260103_010709"
    clash.mkdir(parents=True)
    (clash / "patch-zhCN-5.mpq").write_bytes(b"old")

    with pytest.raises(PatchPublisherError, match="归档目录已存在同名批次"):
        publish_patches(start_number=5)

    assert (current / "patch-zhCN-5.mpq").exists()
    assert (batch / "patch-mounts.mpq").exists()


def test_publish_dry_run_previews_archive(pub_dirs: dict[str, Path]) -> None:
    """干跑如实回报将归档的旧批次，且不移动任何东西。"""
    _make_batch(pub_dirs["mpq"])
    current = pub_dirs["dist"] / "20260903_010709"
    current.mkdir()
    (current / "patch-zhCN-5.mpq").write_bytes(b"z")

    result = publish_patches(start_number=5, dry_run=True)

    assert result["archived"] == ["20260903_010709"]
    assert result["published"] == []
    assert (current / "patch-zhCN-5.mpq").exists()
    assert not pub_dirs["superseded"].exists()


def test_publish_refuses_multiple_pending_batches(pub_dirs: dict[str, Path]) -> None:
    """多个未发布批次而不指定 --batch 时拒绝：避免把调试过程中的历史批次发出去。"""
    _make_batch(pub_dirs["mpq"], "20260101_000000")
    _make_batch(pub_dirs["mpq"], "20260101_000001")

    with pytest.raises(PatchPublisherError, match="待发布批次多于一个"):
        publish_patches(start_number=5)

    assert not (pub_dirs["dist"] / "20260101_000000").exists()
    assert not (pub_dirs["dist"] / "20260101_000001").exists()


class TestBatchModeGuard:
    """publish 只放行 ``--release`` 产出的 production 批次（docs/arch/06 §五）。

    调试构建只进 workspace，YAML 状态才是发布门；调试批次能绕过 --release
    直接发出去，等于这道门形同虚设。
    """

    def test_explicit_staging_batch_is_refused(self, pub_dirs: dict[str, Path]) -> None:
        batch = _make_batch(pub_dirs["mpq"], "20260101_000000", mode="staging")

        with pytest.raises(PatchPublisherError, match="patch build --release"):
            publish_patches(start_number=5, batch_ids=[batch.name])

        assert (batch / "patch-mounts.mpq").exists()
        assert not (pub_dirs["dist"] / batch.name).exists()

    def test_explicit_legacy_batch_without_mode_is_refused(self, pub_dirs: dict[str, Path]) -> None:
        """分层上线前的历史批次（无 mode）按调试批次对待。"""
        batch = _make_batch(pub_dirs["mpq"], "20260101_000000", mode=None)

        with pytest.raises(PatchPublisherError, match="拒绝发布"):
            publish_patches(start_number=5, batch_ids=[batch.name])

        assert (batch / "patch-mounts.mpq").exists()

    def test_staging_only_lists_them_instead_of_publishing(self, pub_dirs: dict[str, Path]) -> None:
        """未指定 --batch 且只有调试批次：报错并列出批次名，dist 零写入。"""
        _make_batch(pub_dirs["mpq"], "20260101_000000", mode="staging")
        _make_batch(pub_dirs["mpq"], "20260101_000001", mode=None)

        with pytest.raises(PatchPublisherError) as exc_info:
            publish_patches(start_number=5)

        assert "20260101_000000" in str(exc_info.value)
        assert "20260101_000001" in str(exc_info.value)
        assert not any(pub_dirs["dist"].iterdir())

    def test_single_production_wins_among_staging(self, pub_dirs: dict[str, Path]) -> None:
        """未指定 --batch：调试批次不参与挑选，唯一的 production 批次直接放行。"""
        staging = _make_batch(pub_dirs["mpq"], "20260101_000000", mode="staging")
        production = _make_batch(pub_dirs["mpq"], "20260101_000001")

        result = publish_patches(start_number=5)

        assert [item["batch"] for item in result["published"]] == [production.name]
        assert (staging / "patch-mounts.mpq").exists()

    def test_ambiguity_only_counts_production(self, pub_dirs: dict[str, Path]) -> None:
        """多于一个 production 仍报歧义，调试批次不进歧义清单。"""
        _make_batch(pub_dirs["mpq"], "20260101_000000", mode="staging")
        _make_batch(pub_dirs["mpq"], "20260101_000001")
        _make_batch(pub_dirs["mpq"], "20260101_000002")

        with pytest.raises(PatchPublisherError, match="待发布批次多于一个") as exc_info:
            publish_patches(start_number=5)

        assert "20260101_000000" not in str(exc_info.value)
        assert "20260101_000001" in str(exc_info.value)


class TestObfuscationGuard:
    """publish 默认只放行混淆批次（manifest obfuscation=basic）。

    正式补丁默认混淆是用户的硬规则；2026-12-18 首个 ``--release`` 批次因
    CLI 没有混淆参数而未混淆，publish 若无守卫就会把未混淆包发到玩家侧。
    """

    def test_unobfuscated_production_is_refused(self, pub_dirs: dict[str, Path]) -> None:
        batch = _make_batch(pub_dirs["mpq"], "20260101_000000", obfuscation="none")

        with pytest.raises(PatchPublisherError, match="未混淆"):
            publish_patches(start_number=5)

        assert (batch / "patch-mounts.mpq").exists()
        assert not (pub_dirs["dist"] / batch.name).exists()

    def test_manifest_without_obfuscation_is_refused(self, pub_dirs: dict[str, Path]) -> None:
        """manifest 没登记混淆等级按未混淆对待，不能放行。"""
        _make_batch(pub_dirs["mpq"], "20260101_000000", obfuscation=None)

        with pytest.raises(PatchPublisherError, match="未混淆"):
            publish_patches(start_number=5, dry_run=True)

        assert not any(pub_dirs["dist"].iterdir())

    def test_explicit_batch_is_refused_too(self, pub_dirs: dict[str, Path]) -> None:
        batch = _make_batch(pub_dirs["mpq"], "20260101_000000", obfuscation="none")

        with pytest.raises(PatchPublisherError, match="--allow-unobfuscated"):
            publish_patches(start_number=5, batch_ids=[batch.name])

    def test_allow_unobfuscated_publishes(self, pub_dirs: dict[str, Path]) -> None:
        """显式放行才发未混淆包。"""
        batch = _make_batch(pub_dirs["mpq"], "20260101_000000", obfuscation="none")

        result = publish_patches(start_number=5, allow_unobfuscated=True)

        assert [item["batch"] for item in result["published"]] == [batch.name]
        assert (pub_dirs["dist"] / batch.name / "patch-zhCN-5.mpq").exists()


def test_publish_rejects_number_beyond_client_max(pub_dirs: dict[str, Path]) -> None:
    """编号超出客户端加载名单（1-9）直接拒绝，更大编号客户端静默不加载。"""
    _make_batch(pub_dirs["mpq"])

    with pytest.raises(ValueError, match="加载名单范围"):
        publish_patches(start_number=10)

    assert (pub_dirs["mpq"] / "20260907_024029" / "patch-mounts.mpq").exists()


@pytest.mark.parametrize("number", [6, 7, 9])
def test_publish_rejects_slots_above_production(pub_dirs: dict[str, Path], number: int) -> None:
    """6–9 一律拒绝：发过高号后，之后的 5 号更新在玩家机器上永远不生效。

    守卫必须在挑选批次、归档之前生效——dist 零写入，mpq 侧批次原样不动。
    """
    batch = _make_batch(pub_dirs["mpq"])
    current = pub_dirs["dist"] / "20260903_010709"
    current.mkdir()
    (current / "patch-zhCN-5.mpq").write_bytes(b"z")

    with pytest.raises(ValueError, match="正式补丁只占 5 号"):
        publish_patches(start_number=number)

    assert (current / "patch-zhCN-5.mpq").exists()
    assert not pub_dirs["superseded"].exists()
    assert (batch / "patch-mounts.mpq").exists()


def test_preservation_failure_leaves_dist_untouched(
    pub_dirs: dict[str, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    """行保全校验先于归档：校验不过时 dist 里的现行版本原样不动。"""
    _make_batch(pub_dirs["mpq"])
    current = pub_dirs["dist"] / "20260903_010709"
    current.mkdir()
    (current / "patch-zhCN-5.mpq").write_bytes(b"z")

    def _fail(*_a: object, **_k: object) -> list[str]:
        raise PatchPublisherError("补丁会让客户端丢失内容")

    monkeypatch.setattr(publisher, "check_client_preservation", _fail)

    with pytest.raises(PatchPublisherError, match="丢失内容"):
        publish_patches(start_number=5)

    assert (current / "patch-zhCN-5.mpq").exists()
    assert not pub_dirs["superseded"].exists()


def test_publish_batches_dry_run_keeps_everything(pub_dirs: dict[str, Path]) -> None:
    """干跑只预览，不移动不清理。"""
    _make_batch(pub_dirs["mpq"])

    result = publish_patches(start_number=5, dry_run=True)

    assert result["published"] == []
    assert (pub_dirs["mpq"] / "20260907_024029" / "patch-mounts.mpq").exists()
    assert not (pub_dirs["dist"] / "20260907_024029").exists()


def test_publish_batches_skip_legacy_published(pub_dirs: dict[str, Path]) -> None:
    """历史复制语义遗留的已发布批次（mpq 侧仍在）跳过不重复发布。"""
    legacy = _make_batch(pub_dirs["mpq"], "20260903_010709")
    dist_batch = pub_dirs["dist"] / "20260903_010709"
    dist_batch.mkdir()
    (dist_batch / "patch-zhCN-5.mpq").write_bytes(b"z")

    result = publish_patches(start_number=5)

    assert result["skipped"] == ["20260903_010709"]
    assert (legacy / "patch-mounts.mpq").exists()


def test_collect_source_batches_ignores_empty_batch(pub_dirs: dict[str, Path]) -> None:
    """无 patch-*.mpq 的批次目录不算可发布批次。"""
    empty = pub_dirs["mpq"] / "20260908_000000"
    empty.mkdir()
    (empty / "readme.txt").write_text("x", encoding="utf-8")

    assert publisher.collect_source_batches() == []


def test_publish_dry_run_reports_preview(pub_dirs: dict[str, Path]) -> None:
    """干跑必须如实回报「将要发布什么」。

    早期实现干跑时 published 恒为空，前端只能显示
    「没有找到可发布的批次」，把预览误报成失败。
    """
    batch = _make_batch(pub_dirs["mpq"], "20260101_000000")

    result = publish_patches(start_number=5, dry_run=True, batch_ids=[batch.name])

    assert result["published"] == []
    assert result["preview"], "干跑必须返回将要发布的批次"
    preview = result["preview"][0]
    assert preview["batch"] == batch.name
    assert preview["patch_number"] == 5
    assert preview["path"].endswith("patch-zhCN-5.mpq")
    # 干跑不能移动任何文件
    assert batch.exists()
    assert not (pub_dirs["dist"] / batch.name).exists()


def test_publish_batch_filter_limits_scope(pub_dirs: dict[str, Path]) -> None:
    """指定批次时只处理该批次，不动其它未发布批次。"""
    wanted = _make_batch(pub_dirs["mpq"], "20260101_000000")
    other = _make_batch(pub_dirs["mpq"], "20260101_000001")

    result = publish_patches(start_number=5, dry_run=True, batch_ids=[wanted.name])

    assert [item["batch"] for item in result["preview"]] == [wanted.name]
    assert other.name not in [item["batch"] for item in result["preview"]]


def test_publish_returns_same_shape_when_no_batches(pub_dirs: dict[str, Path]) -> None:
    """没有可发布批次时，返回的字段集必须与正常路径一致。

    早期实现在这个提前返回里漏了 preview，前端读 preview.length 会崩。
    不传 start_number 钉住缺省：正式补丁统一 5 号。
    """
    result = publish_patches(dry_run=True)

    assert set(result) == {"published", "skipped", "archived", "preview", "next_number"}
    assert result["preview"] == []
    assert result["archived"] == []
    assert result["next_number"] == 5


def test_publish_rejects_unknown_batch(pub_dirs: dict[str, Path]) -> None:
    """--batch 写错批次名必须报错，而不是静默发布成「没有可发布的批次」。

    静默过滤时手滑打错批次名，命令会报成功却什么都没发。
    """
    batch = _make_batch(pub_dirs["mpq"])

    with pytest.raises(PatchPublisherError, match="指定的批次不存在"):
        publish_patches(start_number=5, batch_ids=["20260101_999999"])

    assert batch.exists()
    assert not (pub_dirs["dist"] / batch.name).exists()


def test_dist_batch_number_takes_max(pub_dirs: dict[str, Path]) -> None:
    """同目录残留多个编号时取最大——客户端高编号覆盖低编号，那才是真实风险。"""
    leftover = pub_dirs["dist"] / "20260903_010709"
    leftover.mkdir()
    (leftover / "patch-zhCN-5.mpq").write_bytes(b"z")
    (leftover / "patch-zhCN-6.mpq").write_bytes(b"z")

    assert superseded.dist_batch_number(leftover) == 6
    assert [b.name for b in superseded.superseded_conflicts(pub_dirs["dist"], 5)] == [
        "20260903_010709"
    ]


def test_publish_failure_rolls_back_archived_batches(
    pub_dirs: dict[str, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    """归档后发布失败必须把旧批次移回 dist——否则玩家侧短暂没有可下载的补丁。"""
    _make_batch(pub_dirs["mpq"])
    current = pub_dirs["dist"] / "20260903_010709"
    current.mkdir()
    (current / "patch-zhCN-5.mpq").write_bytes(b"z")

    def _boom(*_a: object, **_k: object) -> Path:
        raise OSError("磁盘写满")

    monkeypatch.setattr(publisher, "publish_batch", _boom)

    with pytest.raises(OSError, match="磁盘写满"):
        publish_patches(start_number=5)

    assert (current / "patch-zhCN-5.mpq").exists()
    assert not (pub_dirs["superseded"] / current.name).exists()


def test_publish_batch_updates_mpq_path_registration(
    pub_dirs: dict[str, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    """发布是移动语义，MPQ 换了位置——job.json 的产物登记必须跟着更新。"""
    from app.schemas.patch import PatchJobManifest

    batch = _make_batch(pub_dirs["mpq"])
    (batch / "manifest.json").write_text(json.dumps({"jobs": ["mount_0003"]}), encoding="utf-8")

    manifest = PatchJobManifest(
        job_id="mount_0003",
        created_at="2026-01-01T00:00:00+00:00",
        created_by="system",
        resource_type="mount",
        resource_id=3,
        resource_name="测试坐骑",
        resource_model_folder="TestMount",
        status="generated",
        artifacts={"output": {"mpq": "workspace/mpq/old/patch-mounts.mpq"}},
    )
    monkeypatch.setattr("app.patches.exporter.get_patch_job", lambda job_id: manifest)

    captured: list[dict | None] = []
    monkeypatch.setattr(
        "app.patches.exporter.update_patch_job_status",
        lambda job_id, status, output_artifacts=None, summary=None: captured.append(
            output_artifacts
        ),
    )

    publish_batch(batch, pub_dirs["dist"], 5)

    assert captured, "应更新产物登记"
    assert captured[0] is not None
    assert captured[0]["mpq"].endswith("patch-zhCN-5.mpq")
    assert "dist" in captured[0]["mpq"]


class _FakeClientState:
    """只提供行保全校验需要的字段。"""

    def __init__(self, available: bool = True, *, has_baseline: bool = False) -> None:
        self.available = available
        self._has_baseline = has_baseline

    def has_baseline(self) -> bool:
        return self._has_baseline


class TestClientPreservation:
    """发布前的行保全闸门：补丁不能让客户端内容变少。"""

    def test_blocks_when_client_state_unavailable(
        self, monkeypatch: pytest.MonkeyPatch, pub_dirs: dict[str, Path]
    ) -> None:
        monkeypatch.setattr(
            "app.patches.client_state.get_client_state",
            lambda: _FakeClientState(available=False),
        )
        batch = _make_batch(pub_dirs["mpq"])
        with pytest.raises(PatchPublisherError, match="发行方基线不可用"):
            check_client_preservation(batch)

    def test_passes_when_baseline_exists_without_publisher_baseline(
        self, monkeypatch: pytest.MonkeyPatch, pub_dirs: dict[str, Path]
    ) -> None:
        # patch-5 发行方基线缺失但有正式补丁基线（publish 滚动快照 /
        # dist 现存批次）→ 校验仍有依据，不放行豁免也能过
        monkeypatch.setattr(
            "app.patches.client_state.get_client_state",
            lambda: _FakeClientState(available=False, has_baseline=True),
        )
        monkeypatch.setattr(
            "app.patches.dbc_merge.verify_mpq_preserves_client_rows",
            lambda _mpq, _state, tables=None, retired=None: [],
        )
        batch = _make_batch(pub_dirs["mpq"])
        assert check_client_preservation(batch) == []

    def test_tables_derived_from_batch_manifest(
        self, monkeypatch: pytest.MonkeyPatch, pub_dirs: dict[str, Path]
    ) -> None:
        # 混淆包无法从 MPQ 清单枚举表名，发布侧须把构建 manifest 的
        # DBFilesClient 清单显式传给行保全校验
        monkeypatch.setattr("app.patches.client_state.get_client_state", _FakeClientState)
        captured: dict[str, object] = {}

        def fake_verify(
            _mpq: Path,
            _state: object,
            tables: list[str] | None = None,
            *,
            retired: RetiredRows | None = None,
        ) -> list[str]:
            captured["tables"] = tables
            return []

        monkeypatch.setattr("app.patches.dbc_merge.verify_mpq_preserves_client_rows", fake_verify)
        batch = _make_batch(pub_dirs["mpq"])
        (batch / "manifest.json").write_text(
            json.dumps(
                {
                    "files": [
                        {"path": "DBFilesClient/Item.dbc"},
                        {"path": "DBFilesClient/Spell.dbc"},
                        {"path": "creature/PandarenSerpent/body.blp"},
                    ]
                }
            ),
            encoding="utf-8",
        )
        assert check_client_preservation(batch) == []
        assert captured["tables"] == ["Item.dbc", "Spell.dbc"]

    def test_allows_unavailable_client_state_when_explicit(
        self, monkeypatch: pytest.MonkeyPatch, pub_dirs: dict[str, Path]
    ) -> None:
        monkeypatch.setattr(
            "app.patches.client_state.get_client_state", lambda: _FakeClientState(available=False)
        )
        batch = _make_batch(pub_dirs["mpq"])
        assert check_client_preservation(batch, allow_missing_client_state=True) == []

    def test_blocks_when_patch_drops_client_rows(
        self, monkeypatch: pytest.MonkeyPatch, pub_dirs: dict[str, Path]
    ) -> None:
        monkeypatch.setattr("app.patches.client_state.get_client_state", _FakeClientState)
        monkeypatch.setattr(
            "app.patches.dbc_merge.verify_mpq_preserves_client_rows",
            lambda _mpq, _state, tables=None, retired=None: [
                "Item.dbc 缺少客户端的 19 行（前 10 条：[90007]）"
            ],
        )
        batch = _make_batch(pub_dirs["mpq"])
        with pytest.raises(PatchPublisherError, match="丢失内容"):
            check_client_preservation(batch)

    def test_passes_when_patch_keeps_client_rows(
        self, monkeypatch: pytest.MonkeyPatch, pub_dirs: dict[str, Path]
    ) -> None:
        monkeypatch.setattr("app.patches.client_state.get_client_state", _FakeClientState)
        monkeypatch.setattr(
            "app.patches.dbc_merge.verify_mpq_preserves_client_rows",
            lambda _mpq, _state, tables=None, retired=None: [],
        )
        batch = _make_batch(pub_dirs["mpq"])
        assert check_client_preservation(batch) == []

    def test_manifest_retired_auto_passed_to_preservation_check(
        self, monkeypatch: pytest.MonkeyPatch, pub_dirs: dict[str, Path]
    ) -> None:
        """manifest 的 retired_auto 显式传给本次行保全校验。

        --release 修剪掉的非阵容行仍在客户端现行补丁里，不登记为退役就会把
        刚剪掉的行误报成「补丁丢行」；退役集合随调用传参而非进程状态，别的
        调用方（如不读 manifest 的校验）不会被它影响。
        """
        monkeypatch.setattr(settings, "dbc_retired_file", pub_dirs["mpq"] / "no-retired.yaml")
        monkeypatch.setattr("app.patches.client_state.get_client_state", _FakeClientState)
        seen: dict[str, frozenset[int]] = {}

        def fake_verify(
            _mpq: Path,
            _state: object,
            tables: list[str] | None = None,
            *,
            retired: RetiredRows | None = None,
        ) -> list[str]:
            assert retired is not None
            seen["during"] = retired.for_table("Item.dbc")
            return []

        monkeypatch.setattr("app.patches.dbc_merge.verify_mpq_preserves_client_rows", fake_verify)
        batch = _make_batch(pub_dirs["mpq"])
        (batch / "manifest.json").write_text(
            json.dumps({"mode": "production", "retired_auto": {"Item.dbc": [91003, 91004]}}),
            encoding="utf-8",
        )

        assert check_client_preservation(batch) == []

        assert seen["during"] == {91003, 91004}

    def test_without_retired_auto_the_check_gets_file_retired_only(
        self, monkeypatch: pytest.MonkeyPatch, pub_dirs: dict[str, Path]
    ) -> None:
        monkeypatch.setattr("app.patches.client_state.get_client_state", _FakeClientState)
        monkeypatch.setattr(settings, "dbc_retired_file", pub_dirs["mpq"] / "no-retired.yaml")
        seen: dict[str, RetiredRows] = {}

        def fake_verify(
            _mpq: Path,
            _state: object,
            tables: list[str] | None = None,
            *,
            retired: RetiredRows | None = None,
        ) -> list[str]:
            assert retired is not None
            seen["during"] = retired
            return []

        monkeypatch.setattr("app.patches.dbc_merge.verify_mpq_preserves_client_rows", fake_verify)
        batch = _make_batch(pub_dirs["mpq"])
        (batch / "manifest.json").write_text(json.dumps({"mode": "production"}), encoding="utf-8")

        assert check_client_preservation(batch) == []

        # manifest 没有 retired_auto → 只剩名单文件（本用例指向不存在的路径 = 空集）
        assert seen["during"].for_table("Item.dbc") == frozenset()


class TestBaselineSnapshot:
    """发布成功后滚动正式补丁基线快照（不依赖客户端卷的行保全依据）。"""

    def test_publish_rolls_baseline_snapshot(
        self, monkeypatch: pytest.MonkeyPatch, pub_dirs: dict[str, Path]
    ) -> None:
        baseline_dir = pub_dirs["dist"].parent / "baseline"
        batch = _make_batch(pub_dirs["mpq"])

        publish_batch(batch, pub_dirs["dist"], 5)

        assert (baseline_dir / "baseline.mpq").read_bytes() == b"MPQ\x1a fake"
        meta = json.loads((baseline_dir / "baseline.json").read_text(encoding="utf-8"))
        assert meta == {"patch_file": "patch-zhCN-5.mpq", "patch_number": 5}

    def test_snapshot_failure_does_not_block_publish(
        self, monkeypatch: pytest.MonkeyPatch, pub_dirs: dict[str, Path]
    ) -> None:
        # 快照写不进去只降级（校验退回 dist 现存批次），不阻断发布
        occupied = pub_dirs["dist"].parent / "baseline"
        occupied.write_text("occupied", encoding="utf-8")
        batch = _make_batch(pub_dirs["mpq"])

        mpq_target = publish_batch(batch, pub_dirs["dist"], 5)

        assert mpq_target.exists()
        assert (pub_dirs["dist"] / batch.name / "patch-zhCN-5.mpq").exists()
