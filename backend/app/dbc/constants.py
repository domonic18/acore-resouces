"""DBC 域常量。"""

from __future__ import annotations

# 自定义/官方物品边界：WotLK Item.dbc 官方最大 ID 56806，≥60000 全是我们加的
# （9xxxx 自定义段与零售直提 ID 62461–258423）；复用的官方物品 44151/43951/
# 44168/33977/44177/44842/45802 均在边界之下。
CUSTOM_ITEM_MIN_ENTRY = 60000

# MPQ 内 DBC 归档目录（客户端按 DBFilesClient\<表名>.dbc 解析）
DBC_ARCHIVE_DIR = "DBFilesClient"
