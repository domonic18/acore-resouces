"""贴图闭包校验：M2 贴图表的 type 0 硬编码路径与 type 11/12/13 替换槽。"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

from app.audit.issues import SEVERITY_ERROR, SEVERITY_WARNING, AuditIssue
from app.preview.m2_reader import M2Metadata
from app.preview.model_paths import MPQ_CREATURE_ROOT
from app.preview.model_paths import split_mpq_path as _split_mpq_path
from app.preview.texture_variations import TEXTURE_VARIATION_SLOTS

_UNUSED_NOTE = "（当前几何未引用，不影响外观）"


@dataclass(frozen=True)
class TextureContext:
    r"""贴图闭包校验的共享上下文。

    Attributes:
        mpq_dir: 模型在 MPQ 内的目录（creature\\<子目录>，小写）。
        file_index: 模型目录内文件名（小写）→ 实际文件名。
        issues: 问题收集列表。
    """

    mpq_dir: str
    file_index: dict[str, str]
    issues: list[AuditIssue]


@dataclass(frozen=True)
class TextureRef:
    """M2 贴图表里一条记录的校验输入。

    Attributes:
        index: 贴图表下标。
        filename: M2 自带的贴图文件名（可能为空）。
        unused: 当前几何是否未引用该贴图（未引用的问题只提示）。
        slot: 替换槽序号（type 11/12/13 才有）。
        variation: 该槽实际生效的 TextureVariation 值。
    """

    index: int
    filename: str
    unused: bool
    slot: int | None = None
    variation: str = ""


def audit_textures(
    metadata: M2Metadata,
    variations: Mapping[int, str],
    used_textures: set[int],
    context: TextureContext,
) -> None:
    r"""校验 M2 贴图表引用的 .blp 是否都能解析到。

    Args:
        metadata: M2 元数据。
        variations: 各替换槽实际生效的 TextureVariation 值。
        used_textures: 被几何实际引用的贴图下标；空集合表示无法判定。
        context: 模型目录上下文与问题收集列表。
    """
    for index, texture in enumerate(metadata.textures):
        unused = bool(used_textures) and index not in used_textures
        slot = TEXTURE_VARIATION_SLOTS.get(texture.texture_type)
        if slot is not None:
            _audit_texture_variation(
                TextureRef(index, texture.filename, unused, slot, variations.get(slot, "")),
                context,
            )
            continue
        if texture.texture_type != 0:
            continue
        _audit_hardcoded_texture(TextureRef(index, texture.filename, unused), context)


def _severity(unused: bool) -> str:
    """未被几何引用的贴图问题只提示，不影响外观。"""
    return SEVERITY_WARNING if unused else SEVERITY_ERROR


def _effect(unused: bool, white_model: str) -> str:
    """问题后果：未引用说明不影响外观，被引用说明白模后果。"""
    return _UNUSED_NOTE if unused else white_model


def _audit_hardcoded_texture(ref: TextureRef, context: TextureContext) -> None:
    """校验 type 0（硬编码路径）贴图。"""
    if not ref.filename.strip():
        context.issues.append(
            AuditIssue(
                _severity(ref.unused),
                "texture_name_empty",
                f"TEX[{ref.index}] 是 type 0 硬编码贴图但文件名为空"
                + _effect(ref.unused, " → 客户端必然渲染成白色"),
            )
        )
        return

    texture_dir, texture_file = _split_mpq_path(ref.filename)
    if texture_dir in ("", MPQ_CREATURE_ROOT) or texture_dir == context.mpq_dir:
        if texture_file.lower() not in context.file_index:
            context.issues.append(
                AuditIssue(
                    _severity(ref.unused),
                    "texture_file_missing",
                    f"TEX[{ref.index}] 引用 {ref.filename}，模型目录里没有 {texture_file}"
                    + _effect(ref.unused, " → 白模"),
                )
            )
        return

    context.issues.append(
        AuditIssue(
            SEVERITY_WARNING,
            "texture_external_ref",
            f"TEX[{ref.index}] 引用了其它目录的贴图 {ref.filename}，本地无法校验是否存在"
            "（原版客户端资源通常如此）",
        )
    )


def _audit_texture_variation(ref: TextureRef, context: TextureContext) -> None:
    """校验 type 11/12/13（替换槽）贴图。

    客户端优先使用 CreatureDisplayInfo 的 TextureVariation_N；该槽为空时回退到
    M2 自带的文件名。两者都没有可用贴图才会白模。
    """
    if ref.variation.strip():
        _audit_variation_file(ref, context)
        return

    if ref.filename.strip():
        _audit_hardcoded_texture(ref, context)
        return

    context.issues.append(
        AuditIssue(
            _severity(ref.unused),
            "texture_variation_unset",
            f"TEX[{ref.index}] 使用 TextureVariation_{ref.slot} 槽，"
            f"但该槽未设置且 M2 未自带贴图名{_effect(ref.unused, ' → 贴图无法解析')}",
        )
    )


def _audit_variation_file(ref: TextureRef, context: TextureContext) -> None:
    """替换槽已设置：对应的 .blp 必须在模型目录里。"""
    texture_file = ref.variation.replace("\\", "/").split("/")[-1]
    if texture_file.lower().endswith(".blp"):
        texture_file = texture_file[:-4]
    if f"{texture_file}.blp".lower() not in context.file_index:
        context.issues.append(
            AuditIssue(
                _severity(ref.unused),
                "texture_variation_missing",
                f"TEX[{ref.index}] 的 TextureVariation_{ref.slot}={ref.variation} → "
                f"模型目录里没有 {texture_file}.blp{_effect(ref.unused, ' → 白模')}",
            )
        )
