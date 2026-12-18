"""patch_store：job.json / manifest.json 读写收口的单元测试。"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from app.core.config import settings
from app.services import patch_store


@pytest.fixture
def jobs_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    root = tmp_path / "patch-jobs"
    monkeypatch.setattr(settings, "patch_jobs_dir", root)
    return root


class TestJobId:
    def test_accepts_resource_type_and_four_digits(self) -> None:
        assert patch_store.is_job_id("mount_0001")
        assert patch_store.is_job_id("pet_0012")

    @pytest.mark.parametrize(
        "value", ["../x", "Mount_0001", "mount_1", "mount_00001", "mount_0001/x", ""]
    )
    def test_rejects_everything_else(self, value: str) -> None:
        assert not patch_store.is_job_id(value)


class TestNormalizeJobStatus:
    def test_missing_is_requested(self) -> None:
        assert patch_store.normalize_job_status(None) == "requested"
        assert patch_store.normalize_job_status("") == "requested"

    def test_unknown_is_failed(self) -> None:
        assert patch_store.normalize_job_status("cancelled") == "failed"
        assert patch_store.normalize_job_status("GENERATED") == "failed"

    def test_valid_passthrough(self) -> None:
        for status in ("requested", "generated", "applied", "failed"):
            assert patch_store.normalize_job_status(status) == status


class TestJobJson:
    def test_strict_read_distinguishes_missing_and_corrupt(self, jobs_dir: Path) -> None:
        with pytest.raises(patch_store.PatchStoreError) as missing:
            patch_store.load_job(jobs_dir / "mount_0001")
        assert missing.value.missing is True

        corrupt = jobs_dir / "mount_0002"
        corrupt.mkdir(parents=True)
        (corrupt / "job.json").write_text("{broken", encoding="utf-8")
        with pytest.raises(patch_store.PatchStoreError) as broken:
            patch_store.load_job(corrupt)
        assert broken.value.missing is False and broken.value.path == corrupt / "job.json"

        (corrupt / "job.json").write_text("[1, 2]", encoding="utf-8")
        with pytest.raises(patch_store.PatchStoreError) as non_dict:
            patch_store.load_job(corrupt)
        assert non_dict.value.missing is False

    def test_lenient_read_returns_none_on_missing_and_corrupt(self, jobs_dir: Path) -> None:
        corrupt = jobs_dir / "mount_0002"
        corrupt.mkdir(parents=True)
        (corrupt / "job.json").write_text("not json", encoding="utf-8")
        assert patch_store.read_job(jobs_dir / "mount_0001") is None
        assert patch_store.read_job(corrupt) is None
        assert patch_store.read_job_by_id("mount_0001") is None

    def test_write_then_read_roundtrip_keeps_format_and_unknown_fields(
        self, jobs_dir: Path
    ) -> None:
        job_dir = jobs_dir / "mount_0003"
        patch_store.write_job(
            job_dir, {"job_id": "mount_0003", "status": "generated", "note": "中文"}
        )

        raw = (job_dir / "job.json").read_text(encoding="utf-8")
        assert raw == '{\n  "job_id": "mount_0003",\n  "status": "generated",\n  "note": "中文"\n}'
        assert patch_store.read_job_by_id("mount_0003") == {
            "job_id": "mount_0003",
            "status": "generated",
            "note": "中文",
        }

    def test_read_by_id_uses_configured_jobs_dir(self, jobs_dir: Path) -> None:
        assert patch_store.job_dir_for("mount_0004") == jobs_dir / "mount_0004"


class TestBatchManifest:
    def test_typed_properties(self, tmp_path: Path) -> None:
        (tmp_path / "manifest.json").write_text(
            json.dumps(
                {
                    "jobs": ["mount_0001", {"job_id": "mount_0002"}, "mount_0001", {"x": 1}, 7],
                    "mode": "production",
                    "obfuscation": "basic",
                    "generated_at": "2026-12-18T00:00:00+00:00",
                    "patch_number": 6,
                    "patch_file": "patch-zhCN-6.mpq",
                    "files": [{"path": "DBFilesClient/Item.dbc"}, "junk", 3],
                    "retired_auto": {"Item.dbc": [91003, 91004], "Spell.dbc": "bad"},
                }
            ),
            encoding="utf-8",
        )

        manifest = patch_store.load_batch_manifest(tmp_path)

        assert manifest.jobs == ["mount_0001", "mount_0002"]
        assert manifest.job_ids == frozenset({"mount_0001", "mount_0002"})
        assert manifest.mode == "production"
        assert manifest.obfuscation == "basic"
        assert manifest.generated_at == "2026-12-18T00:00:00+00:00"
        assert manifest.patch_number == 6
        assert manifest.patch_file == "patch-zhCN-6.mpq"
        assert manifest.files == [{"path": "DBFilesClient/Item.dbc"}]
        assert manifest.retired_auto == {"Item.dbc": [91003, 91004]}
        assert manifest.get("unknown", "fallback") == "fallback"
        assert not manifest.empty

    def test_invalid_values_read_as_none(self, tmp_path: Path) -> None:
        (tmp_path / "manifest.json").write_text(
            json.dumps(
                {
                    "jobs": None,
                    "mode": "encrypted",
                    "obfuscation": "strong",
                    "generated_at": "",
                    "patch_number": True,
                    "patch_file": "",
                    "files": None,
                    "retired_auto": [1, 2],
                }
            ),
            encoding="utf-8",
        )

        manifest = patch_store.load_batch_manifest(tmp_path)

        assert manifest.jobs == []
        assert manifest.mode is None
        assert manifest.obfuscation is None
        assert manifest.generated_at is None
        assert manifest.patch_number is None  # bool 不是合法编号
        assert manifest.patch_file is None
        assert manifest.files == []
        assert manifest.retired_auto is None

    def test_string_patch_number_is_rejected(self, tmp_path: Path) -> None:
        (tmp_path / "manifest.json").write_text('{"patch_number": "6"}', encoding="utf-8")
        assert patch_store.load_batch_manifest(tmp_path).patch_number is None

    def test_lenient_load_is_empty_on_missing_and_corrupt(self, tmp_path: Path) -> None:
        (tmp_path / "bad").mkdir()
        (tmp_path / "bad" / "manifest.json").write_text("{broken", encoding="utf-8")
        (tmp_path / "list").mkdir()
        (tmp_path / "list" / "manifest.json").write_text("[]", encoding="utf-8")

        for batch in (tmp_path / "missing", tmp_path / "bad", tmp_path / "list"):
            manifest = patch_store.load_batch_manifest(batch)
            assert manifest.empty and manifest.jobs == [] and manifest.mode is None

    def test_strict_load_raises_with_missing_flag(self, tmp_path: Path) -> None:
        with pytest.raises(patch_store.PatchStoreError) as missing:
            patch_store.load_batch_manifest(tmp_path, strict=True)
        assert missing.value.missing is True

        (tmp_path / "manifest.json").write_text("{broken", encoding="utf-8")
        with pytest.raises(patch_store.PatchStoreError) as corrupt:
            patch_store.load_batch_manifest(tmp_path, strict=True)
        assert corrupt.value.missing is False

    def test_save_preserves_unknown_fields_and_format(self, tmp_path: Path) -> None:
        (tmp_path / "manifest.json").write_text(
            json.dumps({"batch": "b", "custom_field": {"a": 1}}), encoding="utf-8"
        )

        manifest = patch_store.load_batch_manifest(tmp_path, strict=True)
        manifest.data["patch_number"] = 6
        manifest.save()

        raw = (tmp_path / "manifest.json").read_text(encoding="utf-8")
        assert json.loads(raw) == {"batch": "b", "custom_field": {"a": 1}, "patch_number": 6}
        assert raw.startswith('{\n  "batch": "b",\n')
