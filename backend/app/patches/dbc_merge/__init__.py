"""DBC 合并：客户端生效的表 ∪ 我们维护的表。

MPQ 的 DBC 是**整文件覆盖**：我们发布的表必须包含客户端当前生效的全部行，
否则补丁会让客户端「少掉」内容。2026-11-29 的远征补给包（物品 90007）图标
消失即此因——我们发布的 Item.dbc 少了发行方 patch-zhCN-5 里的 19 行。

合并规则（并集，我们优先）：

* 客户端有、我们没有的 ID → **补进来**（恢复发行方的行）；
* 两边都有但内容不同 → 保留我们的值，并把 ID 记入冲突清单供人工核对；
* 客户端行全部已在我们表里 → **原样拷贝我们的文件**（不重写，避免无谓的
  字符串块重排）；
* 写盘前按 ID 升序（客户端按 ID 列二分查找，乱序会查不到）；
* 退役行（``RetiredRows``：名单文件 ``data/dbc-retired.yaml`` ∪ 调用方传入的发布
  修剪集合）例外：这些行我们发布过、现已随坐骑退场，**不并回**、行保全守卫豁免；
  源表仍含退役行则报错（必须先删源行）。

比较在**原始字节层**完成（同一张表的字符串块由 wow-dbc-tool 规范化重建，
偏移一致，记录字节可直接逐字节比对；实现上只留每行 8 字节摘要，避免
Spell.dbc 那种 5 万行大表把整行留在内存里），因此不需要 schema；只有真正
要补行时才用 schema 化的 DBCFile 写入——表没有注册 schema 时直接报错，不
产出可能被写坏的文件。

合并只作用于 MPQ staging 目录，**不修改 data/wow-dbc 子模块**——子模块保持
「我们维护的行」语义，评审与 PR 不受影响。
"""

from __future__ import annotations

from app.patches.dbc_merge.client import (
    DBFilesClient_PREFIX,
    merge_client_table,
    merge_with_client_state,
    resolve_client_tables,
    resolve_merge_copies,
    verify_mpq_preserves_client_rows,
)
from app.patches.dbc_merge.errors import DbcMergeError
from app.patches.dbc_merge.merge import (
    ClientCopies,
    TableMergeResult,
    merge_table,
    sort_records_by_id,
    verify_row_preservation,
)
from app.patches.dbc_merge.retired import RetiredRows, load_retired_ids

__all__ = [
    "ClientCopies",
    "DBFilesClient_PREFIX",
    "DbcMergeError",
    "RetiredRows",
    "TableMergeResult",
    "load_retired_ids",
    "merge_client_table",
    "merge_table",
    "merge_with_client_state",
    "resolve_client_tables",
    "resolve_merge_copies",
    "sort_records_by_id",
    "verify_mpq_preserves_client_rows",
    "verify_row_preservation",
]
