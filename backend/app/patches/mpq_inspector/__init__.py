"""MPQ 档案只读查看服务。

对 workspace/mpq/{batch}/ 与 workspace/dist/{batch}/ 下的补丁 MPQ 档案
提供档案浏览：档案列表、文件清单（三级来源回退）、档案元信息、单文件
提取（带缓存）与按扩展名的内容分发。另有单个档案的删除能力——多出来的
补丁产物需要在界面上能清理掉，不必去命令行。

MPQ 产物一律经补丁构建 / 发布流程生成；删除只清理产物，不触碰
资源真相源与源 DBC。

清单三级来源：① 同批次 manifest.json（构建时持久化、发布时随附复制到
dist，含 size/sha256/kind）→ ② 同批次 listfile.txt 外部清单（经
mpqcli list -l）→ ③ mpqcli list（依赖档案内 (listfile)，仅 none 混淆
有效）。三级全部落空时抛「无法枚举」而非返回空列表——basic 混淆档案
剥除 (listfile) 后哈希表只存哈希，无法还原文件名；按显式路径 extract
不受混淆影响。

子模块：``archives``（档案定位、根目录白名单、mpqcli 底层访问、档案列表 /
删除、批次伴随文件）、``listing``（三级来源文件清单、层级树、档案元信息）、
``extract``（单文件提取缓存与按扩展名内容分发）。
"""

from __future__ import annotations

from app.patches.mpq_inspector.archives import (
    MPQCLI_TIMEOUT,
    MpqArchiveNotFoundError,
    MpqFileNotFoundError,
    MpqInspectionError,
    MpqInvalidPathError,
    delete_archive,
    list_archives,
    read_changelog,
    resolve_archive,
)
from app.patches.mpq_inspector.extract import (
    TEXT_PREVIEW_LIMIT,
    extract_file,
    read_file_preview,
)
from app.patches.mpq_inspector.listing import SEARCH_LIMIT, get_archive_info, list_files

__all__ = [
    "MPQCLI_TIMEOUT",
    "SEARCH_LIMIT",
    "TEXT_PREVIEW_LIMIT",
    "MpqArchiveNotFoundError",
    "MpqFileNotFoundError",
    "MpqInspectionError",
    "MpqInvalidPathError",
    "delete_archive",
    "extract_file",
    "get_archive_info",
    "list_archives",
    "list_files",
    "read_changelog",
    "read_file_preview",
    "resolve_archive",
]
