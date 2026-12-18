"""资源依赖闭包：补丁到底该发哪些客户端文件。

打包时把整个素材目录塞进 MPQ 有两个问题：

1. **体积**：wago 素材包往往带着整个模型家族（原型龙的 8 个 .m2、剃刀鳞翼等），
   实际那只坐骑只用到其中一个。
2. **覆盖官方资源**：MPQ 内同名文件按编号整文件替换。我们的编号最高，
   于是把客户端零售档案里的官方模型也换掉了（2026-11-30 实测：坐骑 0323
   只引用 `KorKronProtodrakeMount.m2`，却连带替换了客户端的 ProtoDragon /
   ProtoDragon_Razorscale / ProtoDragonMount / MDProtoDrakeMount 四套模型）。

闭包按「客户端真正会去读的文件」倒推：模型 → 皮肤 → 贴图 → 外部动画。
目录里其余文件（未引用的模型变体、下划线命名的动画、客户端不加载的
`*_lod01.skin`）一律不发。

判定规则全部来自实测（见记忆 reference_m2_skin_binary_layout）：

- **皮肤**：客户端只加载 `<模型名>00.skin` 与 `<模型名>01.skin`，由 DBC 的
  model_name 推导；`*_lod01.skin` 之类永不加载。
- **贴图**：type 0 是硬编码路径，type 11/12/13 是替换槽，实际贴图取自
  CreatureDisplayInfo 的 TextureVariation_1/2/3，在**模型所在目录**找同名 .blp。
- **外部动画**：序列记录的 ``(flags & 0x130) == 0`` 表示数据不在 M2 内，客户端
  改读 `<模型名><animID:04d>-<variation:02d>.anim`；缺这个文件是安全的
  （客户端不加载），但把**轨道偏移越界**的 .anim 发进补丁会让客户端读越界
  崩溃——那种要排除掉。
"""

from __future__ import annotations

import struct
from dataclasses import dataclass, field
from pathlib import Path

from app.preview.asset_resolver import resolve_resource_dir
from app.preview.m2_reader import (
    M2Metadata,
    external_anim_filename,
    read_animations,
    read_m2_metadata,
    read_skin_texture_usage,
)
from app.preview.model_paths import (
    MPQ_CREATURE_ROOT,
    resolve_model_file,
    split_mpq_path,
)
from app.preview.texture_variations import TEXTURE_VARIATION_FIELDS, TEXTURE_VARIATION_SLOTS
from app.schemas.resource import Resource
from m2conv import layout as m2_layout

# 客户端只加载这两个皮肤文件（由 model_name 推导）
CLIENT_SKIN_SUFFIXES = ("00.skin", "01.skin")

# 物理文件：文件名以模型名开头即视为该模型的附属（鱼尾、马尾、球体等）
PHYS_EXT = ".phys"

# 外部 .anim 文件格式魔数
ANIM_FILE_MAGIC = b"AFM2"
ANIM_MODERN_MAGIC = b"MAOF"
ANIM_FILE_HEADER_SIZE = 8
MAX_TRACK_ENTRY_COUNT = 100_000

# 骨骼轨道 → 单键值字节数（时间戳固定 u32×count）
BONE_TRACK_VALUE_SIZES: dict[int, int] = {
    m2_layout.BONE_TRACK_TRANSLATION: 12,
    m2_layout.BONE_TRACK_ROTATION: 8,
    m2_layout.BONE_TRACK_SCALE: 12,
}


@dataclass(frozen=True)
class ClosureFile:
    """闭包内的一个待发布文件。

    Attributes:
        source: 本地源文件绝对路径。
        relative: 相对素材目录的路径（POSIX 风格），与 MPQ 内路径一一对应。
    """

    source: Path
    relative: str

    @property
    def mpq_path(self) -> str:
        """MPQ 内路径（creature/<relative>）。"""
        return f"{MPQ_CREATURE_ROOT}/{self.relative}"


@dataclass
class ClosureResult:
    """单个资源的依赖闭包。

    Attributes:
        model_file: 解析到的 .m2 路径。
        files: 需要发布的文件。
        missing: 被引用但本地缺失的文件（会造成白模）。
        unused_missing: 被引用但几何未实际使用、本地又缺失的文件。
        excluded: 已知不能发布的文件（如越界的外部动画）。
        external: 由客户端官方资源提供、不由我们发布的引用。
    """

    model_file: Path | None = None
    files: list[ClosureFile] = field(default_factory=list)
    missing: list[str] = field(default_factory=list)
    unused_missing: list[str] = field(default_factory=list)
    excluded: list[dict[str, str]] = field(default_factory=list)
    external: list[str] = field(default_factory=list)

    @property
    def complete(self) -> bool:
        """闭包是否完整（没有会导致白模的缺失）。"""
        return not self.missing


def _build_index(source_dir: Path) -> dict[str, str]:
    """素材目录内的小写相对路径 → 实际相对路径索引。

    客户端按小写路径哈希解析 MPQ 内容，本地文件系统区分大小写，因此查找
    必须走这张索引。
    """
    index: dict[str, str] = {}
    if not source_dir.is_dir():
        return index
    for path in source_dir.rglob("*"):
        if not path.is_file():
            continue
        relative = path.relative_to(source_dir).as_posix()
        index.setdefault(relative.lower(), relative)
    return index


@dataclass(frozen=True)
class _SourceTree:
    """素材目录视图：根目录、模型所在子目录与小写路径索引一起在收集函数间传递。"""

    root: Path
    model_subdir: str
    index: dict[str, str]

    @classmethod
    def open(cls, source_dir: Path, model_subdir: str) -> _SourceTree:
        """为一次闭包计算建立目录视图。"""
        return cls(root=source_dir, model_subdir=model_subdir, index=_build_index(source_dir))

    def resolve(self, relative: str) -> ClosureFile | None:
        """按小写相对路径定位实际文件；不存在返回 None。"""
        actual = self.index.get(relative.lower())
        if actual is None:
            return None
        return ClosureFile(source=self.root / actual, relative=actual)


def _texture_variations(resource: Resource) -> list[str]:
    """取 CreatureDisplayInfo 的三个贴图变体名。"""
    display_info = getattr(resource.dbc, "creature_display_info", None)
    if display_info is None:
        return []
    variations: list[str] = []
    for yaml_field in TEXTURE_VARIATION_FIELDS:
        value = getattr(display_info, yaml_field, None)
        variations.append(value if isinstance(value, str) else "")
    return variations


def _resolve_reference(
    reference: str,
    model_subdir: str,
) -> tuple[str, bool]:
    r"""把模型里的贴图引用换算成素材目录内的相对路径。

    M2 贴图表里的路径是 **MPQ 根相对**的（实测全语料 1998 处形如
    ``creature\\<子目录>\\<文件>``，另有 278 处指向 item/spells/world 等
    官方根目录），不是模型目录相对。素材目录本身就对应 MPQ 的 creature 根，
    因此去掉 ``creature\\`` 前缀即得素材目录内的相对路径。

    Args:
        reference: M2 贴图表里的原始文件名。
        model_subdir: 模型在素材目录内的子目录（MPQ 内 creature\\<子目录>）。

    Returns:
        (相对路径, 是否属于我们自己的模型目录)。不属于时说明该贴图由客户端
        官方资源提供，缺失也不该由我们负责。
    """
    directory, filename = split_mpq_path(reference)
    if not filename:
        return "", True
    if not directory:
        # 全语料未见无目录写法；按模型目录解析兜底
        return (f"{model_subdir}/{filename}" if model_subdir else filename), True
    if not directory.startswith(MPQ_CREATURE_ROOT):
        # item\ / spells\ / world\ 等官方根目录
        return "", False
    remainder = directory[len(MPQ_CREATURE_ROOT) :].strip("\\/")
    if not remainder:
        return filename, False
    return f"{remainder}/{filename}", remainder.lower() == model_subdir.lower()


def _variation_reference(variation: str, model_subdir: str) -> str:
    """贴图变体名 → 素材目录内相对路径（客户端在模型目录里找同名 .blp）。"""
    name = variation.replace("\\", "/").split("/")[-1]
    if name.lower().endswith(".blp"):
        name = name[:-4]
    return f"{model_subdir}/{name}.blp" if model_subdir else f"{name}.blp"


def _collect_skins(tree: _SourceTree, model_stem: str) -> list[ClosureFile]:
    """收集客户端会加载的皮肤文件（<模型名>00.skin / 01.skin）。"""
    files: list[ClosureFile] = []
    for suffix in CLIENT_SKIN_SUFFIXES:
        relative = (
            f"{tree.model_subdir}/{model_stem}{suffix}"
            if tree.model_subdir
            else f"{model_stem}{suffix}"
        )
        found = tree.resolve(relative)
        if found is not None:
            files.append(found)
    return files


def _collect_phys(tree: _SourceTree, model_stem: str) -> list[ClosureFile]:
    """收集以模型名开头的物理文件（鱼尾、马尾、附属球体等）。"""
    files: list[ClosureFile] = []
    prefix = (
        f"{tree.model_subdir}/{model_stem}".lower() if tree.model_subdir else model_stem.lower()
    )
    for lowered, actual in tree.index.items():
        if not lowered.startswith(prefix) or not lowered.endswith(PHYS_EXT):
            continue
        files.append(ClosureFile(source=tree.root / actual, relative=actual))
    return files


def _collect_textures(
    metadata: M2Metadata,
    resource: Resource,
    tree: _SourceTree,
    used_textures: set[int],
) -> tuple[list[ClosureFile], list[str], list[str], list[str]]:
    """收集模型引用的贴图。

    Returns:
        (文件, 缺失且会被用到的, 缺失但几何未用到的, 客户端自带的引用)。
    """
    variations = _texture_variations(resource)
    files: list[ClosureFile] = []
    missing: list[str] = []
    unused_missing: list[str] = []
    external: list[str] = []

    for index_no, texture in enumerate(metadata.textures):
        slot = TEXTURE_VARIATION_SLOTS.get(texture.texture_type)
        variation = (
            variations[slot - 1].strip() if slot is not None and slot <= len(variations) else ""
        )

        if variation:
            relative = _variation_reference(variation, tree.model_subdir)
            own_directory = True
        else:
            relative, own_directory = _resolve_reference(texture.filename, tree.model_subdir)

        if not relative:
            if not own_directory:
                external.append(texture.filename)
                continue
            # 既没有贴图名、也没有替换槽变体 → 客户端解析不出来（白模）
            message = f"TEX[{index_no}] 没有贴图名也没有 TextureVariation"
            if not used_textures or index_no in used_textures:
                missing.append(message)
            else:
                unused_missing.append(message)
            continue

        found = tree.resolve(relative)
        if found is not None:
            files.append(found)
            continue

        if own_directory:
            message = f"TEX[{index_no}] 引用 {texture.filename or relative}"
            if not used_textures or index_no in used_textures:
                missing.append(message)
            else:
                unused_missing.append(message)
        else:
            external.append(texture.filename)

    return files, missing, unused_missing, external


@dataclass(frozen=True)
class _SequenceBounds:
    """一条外部序列对目标 .anim 做越界检查的上下文。"""

    data: bytes
    seq_index: int
    base: int
    anim_size: int

    def track_out_of_range(self, count_in_table: int, table_offset: int, element_size: int) -> bool:
        """判断某条轨道在外部 .anim 里的键块是否越过文件末尾。"""
        if self.seq_index >= count_in_table or table_offset == 0:
            return False
        pair_offset = table_offset + 8 * self.seq_index
        if pair_offset + 8 > len(self.data):
            return False
        count = m2_layout.u32(self.data, pair_offset)
        offset = m2_layout.u32(self.data, pair_offset + 4)
        if count == 0 or offset == 0:
            return False
        if count > MAX_TRACK_ENTRY_COUNT:
            return True
        return self.base + offset + count * element_size > self.anim_size


def _sequence_tracks_out_of_range(data: bytes, seq_index: int, anim_data: bytes) -> bool:
    """判断外部序列 seq_index 的骨骼轨道是否在 .anim 里越界。

    客户端按逐序列轨道对表读骨骼 translate/rotate/scale；任一非零键块越过
    .anim 末尾即越界。现代（MAOF）格式不走 M2 轨道偏移，无从校验，视为不越界。
    """
    if anim_data[:4] == ANIM_MODERN_MAGIC:
        return False
    if len(data) < m2_layout.Header.HEADER_SIZE:
        return False
    n_bones, ofs_bones = m2_layout.arr(data, m2_layout.Header.BONES)
    if n_bones == 0 or ofs_bones == 0:
        return False
    bounds = _SequenceBounds(
        data=data,
        seq_index=seq_index,
        base=ANIM_FILE_HEADER_SIZE if anim_data[:4] == ANIM_FILE_MAGIC else 0,
        anim_size=len(anim_data),
    )
    for bone in range(n_bones):
        bone_base = ofs_bones + bone * m2_layout.STRIDE_BONE
        if bone_base + m2_layout.STRIDE_BONE > len(data):
            break
        for track_offset, value_size in BONE_TRACK_VALUE_SIZES.items():
            _interp, _gseq, n_times, ofs_times, n_values, ofs_values = struct.unpack_from(
                "<HHIIII", data, bone_base + track_offset
            )
            if bounds.track_out_of_range(n_times, ofs_times, 4):
                return True
            if bounds.track_out_of_range(n_values, ofs_values, value_size):
                return True
    return False


def _collect_animations(
    model_file: Path,
    tree: _SourceTree,
) -> tuple[list[ClosureFile], list[dict[str, str]]]:
    """收集客户端会读的外部 .anim，并排除轨道偏移越界的那几个。

    轨道偏移越过 .anim 末尾的 .anim 进了补丁会让客户端读动画块越界 → 崩溃。
    缺这个文件反而安全（客户端不加载），所以直接排除。
    """
    files: list[ClosureFile] = []
    excluded: list[dict[str, str]] = []
    if not model_file.is_file():
        return files, excluded

    data = model_file.read_bytes()
    animations = read_animations(data)
    if not animations:
        return files, excluded

    stem = model_file.stem
    for seq_index, animation in enumerate(animations):
        if not animation.external:
            continue
        name = external_anim_filename(stem, animation)
        relative = f"{tree.model_subdir}/{name}" if tree.model_subdir else name
        found = tree.resolve(relative)
        if found is None:
            continue
        if _sequence_tracks_out_of_range(data, seq_index, found.source.read_bytes()):
            excluded.append(
                {
                    "path": f"{MPQ_CREATURE_ROOT}/{found.relative}",
                    "reason": "外部动画轨道偏移越界，发进补丁会导致客户端崩溃",
                }
            )
            continue
        files.append(found)

    return files, excluded


def compute_closure(resource: Resource) -> ClosureResult:
    """计算单个资源的客户端文件闭包。

    Args:
        resource: 资源真相源对象。

    Returns:
        ClosureResult：待发布文件、缺失引用、被排除的文件。
    """
    result = ClosureResult()
    source_dir = resolve_resource_dir(resource.resource_type, resource.model_folder)
    if not source_dir.is_dir():
        return result

    model_data = getattr(resource.dbc, "creature_model_data", None)
    model_name = getattr(model_data, "model_name", None)
    if not model_name:
        # 宠物等资源没有模型声明，无从算闭包
        return result

    model_file, model_relative_dir = resolve_model_file(source_dir, model_name)
    if model_file is None:
        result.missing.append(f"模型文件缺失：{model_name}")
        return result

    result.model_file = model_file
    model_subdir = model_relative_dir.as_posix() if model_relative_dir.parts else ""
    tree = _SourceTree.open(source_dir, model_subdir)
    model_stem = model_file.stem

    try:
        metadata = read_m2_metadata(model_file)
    except (OSError, ValueError) as exc:
        result.missing.append(f"模型无法解析：{model_file.name}（{exc}）")
        return result

    used_textures = read_skin_texture_usage(model_file, metadata)

    files: list[ClosureFile] = [
        ClosureFile(source=model_file, relative=model_file.relative_to(source_dir).as_posix())
    ]
    files.extend(_collect_skins(tree, model_stem))
    files.extend(_collect_phys(tree, model_stem))

    texture_files, missing, unused_missing, external = _collect_textures(
        metadata, resource, tree, used_textures
    )
    files.extend(texture_files)

    animation_files, excluded = _collect_animations(model_file, tree)
    files.extend(animation_files)

    seen: set[str] = set()
    unique: list[ClosureFile] = []
    for item in files:
        if item.relative.lower() in seen:
            continue
        seen.add(item.relative.lower())
        unique.append(item)

    result.files = sorted(unique, key=lambda item: item.relative.lower())
    result.missing = missing
    result.unused_missing = unused_missing
    result.excluded = excluded
    result.external = external
    return result
