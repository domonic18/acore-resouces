"""模型导入编排：模型目录 / zip → 预检 → 资源登记草稿。

登记是「辅助」不是「上线」：草稿只填 id / model_folder / model_name / notes，
其余字段吃 schema 默认值（pending / not_added）；星级、official_db、DBC/DB
四件套全部留给人工补全——YAML 是真相源，代码不做推导。
"""

from __future__ import annotations

import re
import shutil
import zipfile
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from app.core.config import settings
from app.schemas.resource import Mount, Npc, Pet, ResourceUnion
from app.services import resource_store
from app.services.model_import_check import (
    LEVEL_INFO,
    LEVEL_WARNING,
    CheckIssue,
    ImportCheckReport,
    run_prechecks,
)

SCHEMA_BY_TYPE: dict[str, type[ResourceUnion]] = {"mount": Mount, "pet": Pet, "npc": Npc}
_UNSUPPORTED_ARCHIVE = (".rar", ".7z")


class ModelImportError(ValueError):
    """导入前置条件不满足（来源无法解析 / id 冲突 / 主模型歧义 / 预检 error）。"""


@dataclass
class ResolvedSource:
    """归一化后的导入来源。"""

    model_dir: Path
    kind: str  # inplace / copy / zip
    description: str


@dataclass
class ImportResult:
    """导入结果。预检存在 error 时 resource 为 None（不构造草稿）。"""

    report: ImportCheckReport
    source: ResolvedSource
    resource: ResourceUnion | None


def _type_dir(resource_type: str) -> Path:
    return settings.sources_dir / f"{resource_type}s"


def _extract_zip(zip_path: Path, target: Path) -> None:
    target.mkdir(parents=True, exist_ok=True)
    try:
        with zipfile.ZipFile(zip_path) as zf:
            for name in zf.namelist():
                parts = Path(name).parts
                if name.startswith(("/", "__MACOSX")) or ".." in parts:
                    raise ModelImportError(f"zip 内含不安全/垃圾路径，拒绝解压：{name}")
            members = [info for info in zf.infolist() if not info.filename.endswith(".DS_Store")]
            zf.extractall(target, members)
    except zipfile.BadZipFile as exc:
        shutil.rmtree(target, ignore_errors=True)
        raise ModelImportError(f"zip 解压失败：{exc}") from exc
    _flatten_single_root(target)


def _flatten_single_root(target: Path) -> None:
    """Zip 只有一个打包根目录时，把其内容上移一层。"""
    entries = sorted(target.iterdir())
    if len(entries) == 1 and entries[0].is_dir():
        root = entries[0]
        for child in sorted(root.iterdir()):
            shutil.move(str(child), str(target / child.name))
        root.rmdir()


def resolve_source(source: Path, resource_type: str, folder: str | None) -> ResolvedSource:
    """把三种来源归一化成 sources/{type}s/ 下的模型目录。

    - 在位目录：source 就在 sources/{type}s/ 第一层 → 原样使用；
    - 外部目录：复制到 sources/{type}s/{folder}/；
    - zip：解压到 sources/{type}s/{folder}/（保留内部结构，仅剥单一打包根目录）。

    目标已存在一律报错，绝不覆盖。
    """
    if not source.exists():
        raise ModelImportError(f"来源不存在：{source}")
    if source.suffix.lower() in _UNSUPPORTED_ARCHIVE:
        raise ModelImportError(f"暂不支持 {source.suffix}（本机无解压工具），请先转成 .zip 再导入")

    inplace = source.is_dir() and source.resolve().parent == _type_dir(resource_type).resolve()
    if source.is_dir():
        if inplace:
            return ResolvedSource(source, "inplace", f"在位目录 {source}")
        if not folder:
            raise ModelImportError(
                "外部目录导入必须用 --folder 指定外层文件夹名（约定 {英文名}{中文名}）"
            )
        target = _type_dir(resource_type) / folder
        if target.exists():
            raise ModelImportError(f"目标目录已存在，拒绝覆盖：{target}")
        shutil.copytree(source, target)
        return ResolvedSource(target, "copy", f"外部目录 {source} → 复制到 {target}")

    if source.is_file() and source.suffix.lower() == ".zip":
        if not folder:
            raise ModelImportError(
                "zip 导入必须用 --folder 指定外层文件夹名（约定 {英文名}{中文名}）"
            )
        target = _type_dir(resource_type) / folder
        if target.exists():
            raise ModelImportError(f"目标目录已存在，拒绝覆盖：{target}")
        _extract_zip(source, target)
        return ResolvedSource(target, "zip", f"压缩包 {source} → 解压到 {target}")

    raise ModelImportError(f"不支持的来源类型（需要目录或 .zip）：{source}")


def find_m2_candidates(model_dir: Path) -> list[Path]:
    """目录内全部 .m2（含子目录，按路径排序）。"""
    return sorted(path for path in model_dir.rglob("*.m2") if path.is_file())


def pick_main_m2(model_dir: Path, model_name_hint: str | None) -> Path:
    """选定主模型：唯一 M2 直接用；多个时优先与目录名同词根，仍歧义则报错。"""
    candidates = find_m2_candidates(model_dir)
    if not candidates:
        raise ModelImportError(f"目录内没有 .m2 模型文件：{model_dir}")

    if model_name_hint:
        filename = model_name_hint.replace("/", "\\").rpartition("\\")[-1].lower()
        matches = [path for path in candidates if path.name.lower() == filename]
        if not matches:
            listed = "\n".join(f"  {p.relative_to(model_dir)}" for p in candidates)
            raise ModelImportError(
                f"--model-name 指定的文件不在目录内：{model_name_hint}\n候选：\n{listed}"
            )
        return matches[0]

    if len(candidates) == 1:
        return candidates[0]
    # 目录名约定为 {英文名}{中文名}：取 ASCII 前缀与文件词根比对
    stem = re.sub(r"[^\x00-\x7f]", "", model_dir.name).lower()
    if stem:
        same_root = [p for p in candidates if stem in p.stem.lower()]
        if len(same_root) == 1:
            return same_root[0]
    listed = "\n".join(f"  {p.relative_to(model_dir)}" for p in candidates)
    raise ModelImportError(
        f"目录内有 {len(candidates)} 个 .m2，无法确定主模型，请用 --model-name 指定：\n{listed}"
    )


def build_model_name(model_dir: Path, m2_path: Path) -> str:
    r"""按库内约定生成 MPQ 路径：creature\\{内层}\\{文件名}.m2。

    内层目录与主名保留磁盘大小写（MPQ 路径大小写不敏感），扩展名统一小写。
    """
    relative_dir = m2_path.parent.relative_to(model_dir)
    parts = (
        ["creature", *relative_dir.parts] if relative_dir != Path() else ["creature", m2_path.stem]
    )
    return "\\".join([*parts, m2_path.stem + m2_path.suffix.lower()])


def allocate_id(resource_type: str, explicit: int | None) -> int:
    """显式 id 查重后使用；否则取该类型现有最大 id + 1。"""
    taken = {r.id for r in resource_store.list_resources(resource_type)}
    if explicit is not None:
        if explicit in taken:
            raise ModelImportError(f"ID {explicit} 已被占用（{resource_type}）")
        return explicit
    return max(taken, default=0) + 1


def build_notes(source: ResolvedSource, report: ImportCheckReport) -> str:
    """草稿 notes：导入来源 + 预检报告 + 贴图变体候选（仅建议）。"""
    lines = [
        f"## 导入登记草稿（{date.today().isoformat()}）",
        f"- 来源：{source.description}",
        f"- 主模型：{report.model_name}",
        "- 状态默认 pending / not_added；补全 official_db、星级等字段并调试通过后才可上线",
        "",
        "### 预检报告",
        report.summary(),
    ]
    if report.found_textures:
        lines.append("")
        lines.append("### 贴图变体候选（仅建议，人工确认后才可写入 TextureVariation）")
        lines.extend(f"- {name}" for name in report.found_textures)
    return "\n".join(lines)


def _warn_duplicate_folder(resource_type: str, folder: str, report: ImportCheckReport) -> None:
    for existing in resource_store.list_resources(resource_type):
        if existing.model_folder == folder:
            report.issues.append(
                CheckIssue(
                    LEVEL_WARNING,
                    f"与已有资源 ID={existing.id} 共用 model_folder「{folder}」，"
                    "MPQ 内路径可能互相覆盖",
                )
            )
            return


def import_resource(
    source: Path,
    resource_type: str,
    folder: str | None = None,
    model_name_hint: str | None = None,
    rid: int | None = None,
    execute: bool = False,
) -> ImportResult:
    """执行导入：解析来源 → 选主模型 → 预检 → 构造草稿。

    execute=False 只做登记演练（不落 YAML）；execute=True 写入草稿文件。
    预检存在 error 时不构造草稿（resource=None），由调用方展示报告后失败退出。
    """
    if resource_type not in SCHEMA_BY_TYPE:
        raise ModelImportError(f"未知资源类型：{resource_type}（可选 mount/pet/npc）")

    resolved = resolve_source(source, resource_type, folder)
    m2_path = pick_main_m2(resolved.model_dir, model_name_hint)
    model_name = build_model_name(resolved.model_dir, m2_path)
    report = run_prechecks(resolved.model_dir, m2_path, model_name)

    candidates = find_m2_candidates(resolved.model_dir)
    if len(candidates) > 1:
        report.issues.append(
            CheckIssue(
                LEVEL_INFO,
                f"目录内有 {len(candidates)} 个 .m2，"
                f"已选中 {m2_path.relative_to(resolved.model_dir)}，请确认",
            )
        )
    _warn_duplicate_folder(resource_type, resolved.model_dir.name, report)

    if report.has_errors:
        return ImportResult(report=report, source=resolved, resource=None)

    schema_cls = SCHEMA_BY_TYPE[resource_type]
    resource = schema_cls(
        id=allocate_id(resource_type, rid),
        model_folder=resolved.model_dir.name,
        notes=build_notes(resolved, report),
    )
    resource.dbc.creature_model_data.model_name = model_name
    if execute:
        resource_store.save_resource(resource)
    return ImportResult(report=report, source=resolved, resource=resource)
