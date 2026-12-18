"""模型资源路径解析（MPQ 路径 ↔ 本地源目录）。

客户端在 MPQ 内按路径找文件，且**大小写与分隔符都不敏感**；本地文件系统区分
大小写。「YAML 声明的模型路径 → 源目录里的文件」这条映射必须只有一处实现，
否则静态审计（audit.mount）与补丁打包（asset_closure）会得出不同结论，
出现「审计说没问题、打包却漏文件」的情况。
"""

from __future__ import annotations

from pathlib import Path

# 客户端资源根前缀：MPQ 内模型路径形如 creature\<子目录>\<模型>.m2
MPQ_CREATURE_ROOT = "creature"


def split_mpq_path(path: str) -> tuple[str, str]:
    """把客户端资源路径拆成 (目录, 文件名)，目录统一用反斜杠小写。

    Args:
        path: MPQ 内路径，斜杠或反斜杠均可。

    Returns:
        (目录, 文件名)。目录已转小写并去掉了首尾分隔符。
    """
    normalized = path.replace("/", "\\").strip("\\")
    if "\\" in normalized:
        directory, _, filename = normalized.rpartition("\\")
    else:
        directory, filename = "", normalized
    return directory.lower(), filename


def build_file_index(directory: Path) -> dict[str, str]:
    """建立目录内文件名（小写）→ 实际文件名的索引。

    客户端按大小写不敏感的方式解析 MPQ 内的文件名，而本地文件系统区分大小写，
    因此校验 .blp 是否存在必须走这个索引，否则 CAMELMOUNT_WHITE 与
    camelmount_white.blp 会被误判成缺失。

    Args:
        directory: 要索引的目录。

    Returns:
        小写文件名 → 实际文件名。目录不存在时返回空字典。
    """
    index: dict[str, str] = {}
    try:
        entries = list(directory.iterdir())
    except OSError:
        return index
    for entry in entries:
        if entry.is_file():
            index.setdefault(entry.name.lower(), entry.name)
    return index


def resolve_model_file(model_dir: Path, model_name: str) -> tuple[Path | None, Path]:
    r"""定位模型目录内的 .m2 文件。

    Args:
        model_dir: 原始资源目录（sources/mounts/<model_folder>）。
        model_name: YAML 声明的模型路径（creature\\<子目录>\\<模型>.m2）。

    Returns:
        (模型文件路径或 None, 模型文件相对 model_dir 的目录)。文件找不到时
        路径为 None。
    """
    parts = [part for part in model_name.replace("/", "\\").split("\\") if part]
    if not parts:
        return None, model_dir

    relative = Path(*parts[1:]) if parts[0].lower() == MPQ_CREATURE_ROOT else Path(*parts)
    candidate = model_dir / relative
    if candidate.is_file():
        return candidate, candidate.parent.relative_to(model_dir)

    # 回退：模型子目录名与 MPQ 路径不一致时，按文件名在模型目录内查找。
    matches = [path for path in model_dir.rglob(parts[-1]) if path.is_file()]
    if len(matches) == 1:
        return matches[0], matches[0].parent.relative_to(model_dir)
    return None, model_dir
