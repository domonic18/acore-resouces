r"""客户端档案链状态：解析客户端当前实际生效的内容。

背景
----
MPQ 里的 DBC 是**整文件覆盖**：编号大的补丁里出现同名文件，就把小编号的
整张表顶掉。因此「我们的补丁」绝不能让客户端已有的内容变少——要么把客户端
的表并进我们发布的表，要么就别发布这张表。

档案链**不读客户端卷**（2026-12-01 起卷加载逻辑已移除），由两段自存基线构成：

* **patch-5 全量内容基线** ``workspace/patch5-baseline/patch-zhCN-5.mpq``
  —— 1 年前自制的 MCC 全量内容包（29441 文件：发行方图标库、历史坐骑资产、
  18 张 DBC），以发行方档案身份注册、槽位 5。它既是打包的底包（整包铺进
  staging，见 ``mount_builder._baseline``），也是 DBC 合并的发行方基线；
  我们的正式补丁同为 5 号（同名覆盖玩家的旧 5 号），角色组 OURS 压过
  PUBLISHER，但它独有的行仍必须并入我们发布的表；
* **正式补丁基线** ``workspace/baseline/baseline.mpq`` + dist 现存批次
  —— publish 成功时滚动的快照，是行保全校验与合并的「我们已发布状态」依据。

基线里的 DBC 一律是**路径形态** ``DBFilesClient\\Item.dbc``。历史上客户端卷上
的 patch-zhCN-5 曾是数字形态（``File%08d.dbc``，整档案重命名混淆），为此实现
过按参照物双向 ID 重合的数字形态识别；卷加载移除后链上不再有数字形态档案，
识别逻辑一并删除。

规则：按加载顺序**逆序**遍历档案，路径形态命中即生效；补丁合并取各档案副本
的**并集**——玩家删掉某个补丁后，生效的就会变成旧副本，我们发布的表少了
那些行，客户端就会掉内容。
"""

from __future__ import annotations

from app.patches.client_state.archives import (
    BASELINE_META_NAME,
    BASELINE_MPQ_NAME,
    MPQCLI_TIMEOUT,
    ROLE_GROUP,
    ArchiveRole,
    ClientArchive,
    ClientStateError,
    ResolvedFile,
    mpq_listing,
    mpq_read,
    normalize_path,
)
from app.patches.client_state.cache import (
    ArchiveCache,
    listing_cache_dir,
    table_cache_dir,
    variant_name,
)
from app.patches.client_state.dbc_bytes import dbc_ids, dbc_row_digests, dbc_shape
from app.patches.client_state.state import (
    ClientState,
    get_client_state,
    reset_client_state,
)

__all__ = [
    "BASELINE_META_NAME",
    "BASELINE_MPQ_NAME",
    "MPQCLI_TIMEOUT",
    "ROLE_GROUP",
    "ArchiveCache",
    "ArchiveRole",
    "ClientArchive",
    "ClientState",
    "ClientStateError",
    "ResolvedFile",
    "dbc_ids",
    "dbc_row_digests",
    "dbc_shape",
    "get_client_state",
    "listing_cache_dir",
    "mpq_listing",
    "mpq_read",
    "normalize_path",
    "reset_client_state",
    "table_cache_dir",
    "variant_name",
]
