"""DBC 域常量。"""

from __future__ import annotations

# 自定义/官方物品边界：WotLK Item.dbc 官方最大 ID 56806，≥60000 全是我们加的
CUSTOM_ITEM_MIN_ENTRY = 60000

# MPQ 内 DBC 归档目录名与源 DBC 目录（项目根相对路径）
DBC_ARCHIVE_DIR = "DBFilesClient"
DBC_SOURCE_DIR = "data/wow-dbc/src/dbc"
