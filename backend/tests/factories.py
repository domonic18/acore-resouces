"""测试数据工厂：资源 YAML、补丁任务、批次目录与 M2 / SKIN / WDBC 二进制夹具的共享构造器。

纯函数：不依赖 pytest fixture，也不读写全局 ``settings``——需要落盘的都显式
传入根目录，再由 ``workspace_dirs`` / ``resource_workspace`` fixture 把服务侧
路径指向同一临时目录。测试文件内禁止重复定义同类构造器（docs/arch/07 §六）；
只补本场景参数、机制全部委托这里的薄封装允许。
"""

from __future__ import annotations

import json
import struct
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import TYPE_CHECKING, Any

import yaml

from app.patches import mount_builder
from app.preview.m2_reader import (
    ANIM_RECORD_SIZE,
    SKIN_BATCH_SIZE,
    SKIN_BATCH_TEXTURE_LOOKUP_OFFSET,
    SKIN_BATCHES_COUNT_OFFSET,
    SKIN_SUBMESHES_COUNT_OFFSET,
)
from app.resources import store as resource_store
from app.resources.costume_validation import COSTUME_CDI_BASE, COSTUME_CMD_BASE, COSTUME_ENTRY_BASE
from app.resources.repository import TYPE_TO_DIR, resource_slug
from app.schemas.resource import Costume, Item, Mount, Npc, Pet, Resource

if TYPE_CHECKING:
    import pytest

    from app.patches.context import JobContext

# -- 资源 YAML ------------------------------------------------------------------

# 与 store.save_resource 同口径：序列化全字段，剔除运行时派生键
_RUNTIME_KEYS = ("resource_type", "created_at", "updated_at")


def make_mount(mount_id: int, *, model_folder: str | None = None, **overrides: Any) -> Mount:
    """最小坐骑：只有 id 与 model_folder（缺省 ``m{id}``），其余字段按关键字覆盖。"""
    return Mount(id=mount_id, model_folder=model_folder or f"m{mount_id}", **overrides)


def make_pet(pet_id: int, *, model_folder: str | None = None, **overrides: Any) -> Pet:
    """最小宠物：只有 id 与 model_folder（缺省 ``p{id}``），其余字段按关键字覆盖。"""
    return Pet(id=pet_id, model_folder=model_folder or f"p{pet_id}", **overrides)


def make_npc(npc_id: int, *, model_folder: str | None = None, **overrides: Any) -> Npc:
    """最小 NPC：只有 id 与 model_folder（缺省 ``n{id}``），其余字段按关键字覆盖。"""
    return Npc(id=npc_id, model_folder=model_folder or f"n{npc_id}", **overrides)


def make_costume(
    costume_id: int,
    *,
    model_folder: str | None = None,
    icon_display_id: int = 62832,
    **overrides: Any,
) -> Costume:
    """最小变装：物品 / 形态 / 掉落按 docs/arch/08 §2.1 口径写全。

    ``ItemTemplate`` 默认值是坐骑画像，故逐项显式覆盖（slot 2 清空、不需要骑术）。
    缺省原生 display（无模型目录，Patchwerk 16174）；给 ``model_folder`` 即自定义
    模型款，CMD / CDI / 形态 display 按 120000 / 160000 + id 公式填入。
    """
    entry = COSTUME_ENTRY_BASE + costume_id
    display_id = COSTUME_CDI_BASE + costume_id if model_folder else 16174
    fields: dict[str, Any] = {
        "id": costume_id,
        "model_folder": model_folder,
        "official_db": {"name": f"变装{costume_id}"},
        "costume": {
            "display_id": display_id,
            "sound_id": 8910,
            "scale": 1.0,
            "duration": 3600,
            "cooldown": 30,
        },
        "drop": {
            "source": "creature",
            "entry": 16028,
            "instance": "纳克萨玛斯",
            "difficulty": "25N",
            "boss": "缝合者",
            "rate": 0.03,
        },
        "dbc": {
            "item": {
                "id": entry,
                "class": 0,
                "subclass": 4,
                "material": 7,
                "display_id": icon_display_id,
                "inventory_type": 0,
            },
            **(
                {
                    "creature_model_data": {
                        "id": COSTUME_CMD_BASE + costume_id,
                        "model_name": "test.m2",
                    },
                    "creature_display_info": {
                        "id": display_id,
                        "model_id": COSTUME_CMD_BASE + costume_id,
                    },
                }
                if model_folder
                else {}
            ),
        },
        "db": {
            "item_template": {
                "entry": entry,
                "name": f"伪装宝珠·变装{costume_id}",
                "class": 0,
                "subclass": 4,
                "displayid": icon_display_id,
                "Quality": 3,
                "AllowableClass": -1,
                "AllowableRace": -1,
                "BuyPrice": 0,
                "SellPrice": 0,
                "InventoryType": 0,
                "ItemLevel": 1,
                "RequiredLevel": 0,
                "RequiredSkill": 0,
                "RequiredSkillRank": 0,
                "bonding": 1,
                "Material": 7,
                "stackable": 1,
                "maxcount": 1,
                "description": f"使用：变成变装{costume_id}的外形。",
                "spellid_1": 18282,
                "spelltrigger_1": 0,
                "spellcharges_1": 0,
                "spellcooldown_1": -1,
                "spellcategory_1": 0,
                "spellcategorycooldown_1": -1,
                "spellid_2": 0,
                "spelltrigger_2": 0,
                "spellcooldown_2": -1,
            }
        },
    }
    fields.update(overrides)
    return Costume(**fields)


# docs/arch/09 §2.2：ItemTemplate 缺省是坐骑画像，物品 YAML 必须显式写全的字段
# （class / subclass / displayid / entry / name 由 make_item 按场景拼好）。
ITEM_TEMPLATE_EXPLICIT_FIELDS: dict[str, Any] = {
    "spellid_1": 0,
    "spelltrigger_1": 0,
    "spellcharges_1": 0,
    "spellcooldown_1": -1,
    "spellcategory_1": 0,
    "spellcategorycooldown_1": -1,
    "Quality": 1,
    "BuyPrice": 0,
    "SellPrice": 0,
    "ItemLevel": 1,
    "RequiredLevel": 0,
    "RequiredSkill": 0,
    "RequiredSkillRank": 0,
    "bonding": 1,
    "Material": 7,
    "sheath": 0,
    "stackable": 1,
    "description": "",
    "Flags": 0,
}


def make_item(
    item_id: int,
    *,
    entry: int | None = None,
    item_type: str = "其他",
    acquisition: Sequence[Mapping[str, Any]] = (),
    contents: Sequence[Mapping[str, Any]] = (),
    **overrides: Any,
) -> Item:
    """最小物品：entry 缺省 ``90000 + id``，class/subclass/display 两表一致。

    item_template 按 docs/arch/09 §2.2 写全显式字段（ItemTemplate 缺省为坐骑画像）；
    ``acquisition`` / ``contents`` 传映射列表。
    """
    actual_entry = entry if entry is not None else 90000 + item_id
    display_id = 37851
    name = f"物品{item_id}"
    fields: dict[str, Any] = {
        "id": item_id,
        "slug": f"item-{item_id}",
        "item_type": item_type,
        "acquisition": list(acquisition),
        "contents": list(contents),
        "official_db": {"name": name},
        "dbc": {
            "item": {
                "id": actual_entry,
                "class": 0,
                "subclass": 0,
                "material": 7,
                "display_id": display_id,
                "inventory_type": 0,
            }
        },
        "db": {
            "item_template": {
                "entry": actual_entry,
                "name": name,
                "class": 0,
                "subclass": 0,
                "displayid": display_id,
                **ITEM_TEMPLATE_EXPLICIT_FIELDS,
            }
        },
    }
    fields.update(overrides)
    return Item(**fields)


def write_resource(resources_dir: Path, resource: Resource) -> Path:
    """按 store 命名约定落 YAML：``{resources_dir}/{类型目录}/{id:04d}-{slug}.yaml``。

    与 ``store.save_resource`` 同一序列化口径，但不重建 registry、不写 SQLite；
    需要缓存的测试先用 ``resource_workspace`` 隔离再调 store。
    """
    data = resource.model_dump(by_alias=True, exclude_none=False, mode="json")
    for key in _RUNTIME_KEYS:
        data.pop(key, None)
    plural = TYPE_TO_DIR[resource.resource_type]
    path = resources_dir / plural / f"{resource.id:04d}-{resource_slug(resource)}.yaml"
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as f:
        yaml.safe_dump(data, f, allow_unicode=True, sort_keys=False)
    return path


# -- 补丁任务 -------------------------------------------------------------------

JOB_JSON = "job.json"


def write_job(
    jobs_dir: Path,
    job_id: str,
    *,
    resource_id: int | None = None,
    resource_type: str = "mount",
    resource_name: str | None = None,
    resource_model_folder: str = "test",
    status: str = "requested",
    output: Mapping[str, Any] | None = None,
    **fields: Any,
) -> Path:
    """裸写一份 job.json（不经 Pydantic，形状与 builder 落盘一致），返回任务目录。

    基线字段：job_id / resource_* / status / artifacts.output；``fields`` 在顶层
    合并，可整体覆盖 ``artifacts``、追加 ``created_at`` 等键。``resource_id``
    缺省取 job id 的编号段。
    """
    rid = resource_id if resource_id is not None else int(job_id.rsplit("_", 1)[-1])
    record: dict[str, Any] = {
        "job_id": job_id,
        "resource_type": resource_type,
        "resource_id": rid,
        "resource_name": resource_name if resource_name is not None else f"测试资源{rid}",
        "resource_model_folder": resource_model_folder,
        "status": status,
        "artifacts": {"output": dict(output) if output is not None else {}},
    }
    record.update(fields)
    job_dir = jobs_dir / job_id
    job_dir.mkdir(parents=True, exist_ok=True)
    (job_dir / JOB_JSON).write_text(json.dumps(record, ensure_ascii=False), encoding="utf-8")
    return job_dir


def write_resource_job(job_dir: Path, resource: Resource, **fields: Any) -> Path:
    """按资源落 job.json：job id 取目录名，名称 / 目录字段回落资源短名（原生变装无模型目录）。"""
    slug = resource_slug(resource)
    return write_job(
        job_dir.parent,
        job_dir.name,
        resource_type=resource.resource_type,
        resource_id=resource.id,
        resource_name=resource.official_db.name or slug,
        resource_model_folder=slug,
        created_at="2026-01-01T00:00:00+00:00",
        created_by="test",
        **fields,
    )


def make_job_context(
    job_dir: Path, resource: Resource, monkeypatch: pytest.MonkeyPatch
) -> JobContext:
    """按资源写 job.json 并现场构建 JobContext；资源读取固定返回 ``resource``。"""
    write_resource_job(job_dir, resource)
    monkeypatch.setattr(resource_store, "load_resource", lambda _t, _i: resource)
    return mount_builder.build_job_context(job_dir)


# -- 批次目录 -------------------------------------------------------------------

FAKE_MPQ_BYTES = b"MPQ\x1a fake"


def make_batch_dir(
    root: Path,
    batch: str,
    *,
    archive: str | None = "patch-mounts.mpq",
    manifest: Mapping[str, Any] | None = None,
    files: Mapping[str, str] | None = None,
) -> Path:
    """建批次目录 ``root/{batch}/``：可选假 MPQ、manifest.json 与若干文本文件。

    ``archive`` 为 None 时不落 MPQ（发布后构建侧目录已清理的形态）；``files``
    的键是相对批次目录的路径，可带子目录（如 ``staging/tmp.txt``）。
    """
    batch_dir = root / batch
    batch_dir.mkdir(parents=True, exist_ok=True)
    if archive is not None:
        (batch_dir / archive).write_bytes(FAKE_MPQ_BYTES)
    if manifest is not None:
        (batch_dir / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    for relative, text in (files or {}).items():
        target = batch_dir / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8")
    return batch_dir


# -- WDBC（纯 int32 字段，无字符串块）-------------------------------------------


def make_string_block(*strings: str) -> tuple[bytes, list[int]]:
    """构造 WDBC 字符串块（偏移 0 恒为空串），返回块字节与各字符串的偏移。"""
    block = bytearray(b"\x00")
    offsets: list[int] = []
    for text in strings:
        if not text:
            offsets.append(0)
            continue
        offsets.append(len(block))
        block += text.encode("utf-8") + b"\x00"
    return bytes(block), offsets


def make_wdbc(
    records: Sequence[Sequence[int]], *, field_count: int = 8, string_block: bytes = b""
) -> bytes:
    """构造 WDBC 字节流：每条记录全部为 int32 字段，可带字符串块。"""
    record_size = field_count * 4
    body = b"".join(struct.pack(f"<{field_count}I", *record) for record in records)
    header = b"WDBC" + struct.pack("<4I", len(records), field_count, record_size, len(string_block))
    return header + body + string_block


def make_blp2_paletted(
    width: int,
    height: int,
    indices: bytes,
    *,
    palette: Sequence[tuple[int, int, int]] | None = None,
    alpha_depth: int = 0,
    alpha: bytes = b"",
) -> bytes:
    """构造 BLP2 调色板编码字节流。

    ``indices`` 是调色板索引平面；``alpha_depth`` 为 1/4/8 时 ``alpha`` 是随后的
    独立 alpha 平面（位宽见 ``alpha_depth``）。调色板项按 RGB 给出，落盘为 BGRA。
    """
    pixel_count = width * height
    alpha_bytes = (pixel_count * alpha_depth + 7) // 8
    if len(indices) != pixel_count or len(alpha) != alpha_bytes:
        raise ValueError("索引平面或 alpha 平面长度与尺寸不符")
    colors = palette if palette is not None else [(i, i, i) for i in range(256)]
    palette_block = b"".join(struct.pack("4B", b, g, r, 0) for r, g, b in colors)
    data_offset = 0x94 + 1024
    data_size = pixel_count + alpha_bytes
    header = b"BLP2" + struct.pack("<I4B2I", 1, 1, alpha_depth, 0, 1, width, height)
    mips = struct.pack("<16I", data_offset, *([0] * 15)) + struct.pack(
        "<16I", data_size, *([0] * 15)
    )
    return header + mips + palette_block.ljust(1024, b"\x00") + indices + alpha


# -- M2 / SKIN（最小可解析的 v264 夹具）-------------------------------------------

_M2_NAME_OFFSET = 0x100
_M2_TEXTURES_OFFSET = 0x200
_M2_ANIMATIONS_OFFSET = 0x280
_M2_LOOKUPS_MIN_OFFSET = 0x380
_M2_STRINGS_MIN_OFFSET = 0x400
_M2_BONES_MIN_OFFSET = 0x500
_M2_BONE_TRANSLATION_TIMES_OFFSET = 0x10
_SKIN_HEADER_SIZE = 0x40
_SKIN_BATCHES_OFFSET = 0x100


def make_anim_record(
    anim_id: int, variation: int = 0, *, length: int = 0, speed: float = 0.0, flags: int = 0
) -> bytes:
    """一条 64 字节 v264 动画序列记录；``flags`` 与 0x130 相与为 0 即外置 .anim。"""
    head = struct.pack("<HHIfI", anim_id, variation, length, speed, flags)
    return head + b"\x00" * (ANIM_RECORD_SIZE - len(head))


def make_m2_bytes(
    name: str = "model",
    textures: Sequence[tuple[int, str]] = (),
    animations: Sequence[bytes] = (),
    bone_times_pair: tuple[int, int] | None = None,
) -> bytes:
    """最小可解析的 v264 M2 字节流。

    布局：名字 @0x100、贴图表 @0x200、动画表 @0x280、贴图查找表紧随动画表
    （≥0x380）、字符串块 ≥0x400。``bone_times_pair`` 给出时追加 1 根骨骼，其
    平移轨道 0 的时间键对 (count, offset) 写在骨骼块内——用于构造合法/越界的
    外部 .anim 轨道。
    """
    raw_name = name.encode("utf-8") + b"\x00"
    lookups_offset = max(
        _M2_LOOKUPS_MIN_OFFSET, _M2_ANIMATIONS_OFFSET + ANIM_RECORD_SIZE * len(animations)
    )
    strings_offset = max(_M2_STRINGS_MIN_OFFSET, lookups_offset + 2 * len(textures))

    filename_offsets: list[int] = []
    filenames = b""
    for _, filename in textures:
        filename_offsets.append(strings_offset + len(filenames))
        filenames += filename.encode("utf-8") + b"\x00"
    entries = b"".join(
        struct.pack("<IIII", tex_type, 0, len(filename.encode("utf-8")) + 1, filename_offsets[i])
        for i, (tex_type, filename) in enumerate(textures)
    )
    anim_entries = b"".join(animations)

    size = strings_offset + len(filenames)
    bone_offset = 0
    pair_offset = 0
    if bone_times_pair is not None:
        strings_end = strings_offset + len(filenames)
        bone_offset = max(_M2_BONES_MIN_OFFSET, ((strings_end + 0x10) // 0x10) * 0x10)
        pair_offset = bone_offset + 0x58
        size = max(strings_end, pair_offset + 8)

    data = bytearray(size)
    data[0:4] = b"MD20"
    struct.pack_into("<I", data, 0x04, 264)
    struct.pack_into("<II", data, 0x08, len(raw_name), _M2_NAME_OFFSET)
    struct.pack_into("<II", data, 0x1C, len(animations), _M2_ANIMATIONS_OFFSET)
    struct.pack_into("<II", data, 0x50, len(textures), _M2_TEXTURES_OFFSET)
    struct.pack_into("<II", data, 0x80, len(textures), lookups_offset)
    struct.pack_into(f"<{len(textures)}h", data, lookups_offset, *range(len(textures)))
    data[_M2_NAME_OFFSET : _M2_NAME_OFFSET + len(raw_name)] = raw_name
    data[_M2_TEXTURES_OFFSET : _M2_TEXTURES_OFFSET + len(entries)] = entries
    data[_M2_ANIMATIONS_OFFSET : _M2_ANIMATIONS_OFFSET + len(anim_entries)] = anim_entries
    data[strings_offset : strings_offset + len(filenames)] = filenames
    if bone_times_pair is not None:
        struct.pack_into("<II", data, 0x2C, 1, bone_offset)
        bone_times = bone_offset + _M2_BONE_TRANSLATION_TIMES_OFFSET
        struct.pack_into("<HHIIII", data, bone_times, 0, 0, 1, pair_offset, 0, 0)
        struct.pack_into("<II", data, pair_offset, *bone_times_pair)
    return bytes(data)


def write_m2(
    path: Path,
    textures: Sequence[tuple[int, str]] = (),
    animations: Sequence[bytes] = (),
    bone_times_pair: tuple[int, int] | None = None,
) -> Path:
    """写出 ``make_m2_bytes`` 的结果，模型名取文件词干。"""
    path.write_bytes(
        make_m2_bytes(
            name=path.stem,
            textures=textures,
            animations=animations,
            bone_times_pair=bone_times_pair,
        )
    )
    return path


def make_skin_bytes(texture_lookups: Sequence[int] = ()) -> bytes:
    """最小可解析的 SKIN：nSubmeshes=1；给出 lookups 时批次表落在 0x100。

    无 lookups 时只有 0x40 字节头、无批次表（导入预检只要求头部可读）；
    有 lookups 时每条批次 24 字节，第 16 字节为 textureLookup。
    """
    if not texture_lookups:
        data = bytearray(_SKIN_HEADER_SIZE)
        data[0:4] = b"SKIN"
        struct.pack_into("<I", data, SKIN_SUBMESHES_COUNT_OFFSET, 1)
        return bytes(data)
    data = bytearray(_SKIN_BATCHES_OFFSET + len(texture_lookups) * SKIN_BATCH_SIZE)
    data[0:4] = b"SKIN"
    struct.pack_into(
        "<II", data, SKIN_BATCHES_COUNT_OFFSET, len(texture_lookups), _SKIN_BATCHES_OFFSET
    )
    for index, lookup in enumerate(texture_lookups):
        entry = _SKIN_BATCHES_OFFSET + index * SKIN_BATCH_SIZE
        struct.pack_into("<H", data, entry + SKIN_BATCH_TEXTURE_LOOKUP_OFFSET, lookup)
    return bytes(data)


def write_skin(path: Path, texture_lookups: Sequence[int] = ()) -> Path:
    """写出 ``make_skin_bytes`` 的结果。"""
    path.write_bytes(make_skin_bytes(texture_lookups))
    return path
