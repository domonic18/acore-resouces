"""构建进度输出。

构建过程向 stdout 输出进度（CLI 行为）；``--json`` 时调用方用 redirect_stdout
把这条流转到 stderr，机读结果仍是干净的 stdout。
"""

from __future__ import annotations

import sys


def log(msg: str = "") -> None:
    """构建进度输出。

    进度是面向 CLI 的输出流而非调试信息，因此直接写 stdout 而不走 logging。
    """
    sys.stdout.write(f"{msg}\n")
