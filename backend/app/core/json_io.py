"""JSON 文件读写的统一口径：UTF-8、indent=2、保留非 ASCII 字符。

任务/批次清单、校验与审计报告、registry 全部经这里落盘，格式只定义一次；
文件缺失 / 损坏的语义分类由调用方按场景处理。
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, cast


def load_json(path: Path) -> dict[str, Any]:
    """读取顶层为对象的 JSON 文件（非对象内容由调用方按场景处理）。

    Raises:
        OSError: 文件不可读（含不存在）。
        json.JSONDecodeError / UnicodeDecodeError: 内容损坏。
    """
    with path.open("r", encoding="utf-8") as f:
        return cast(dict[str, Any], json.load(f))


def save_json(path: Path, data: Any) -> None:
    """写入 JSON 文件（父目录不存在时自动创建，整体覆盖）。"""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
