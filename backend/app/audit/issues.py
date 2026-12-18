"""审计问题与严重级别：坐骑闭包审计各层共用的数据结构。"""

from __future__ import annotations

from dataclasses import dataclass

SEVERITY_ERROR = "error"
SEVERITY_WARNING = "warning"


@dataclass(frozen=True)
class AuditIssue:
    """单条审计问题。

    Attributes:
        severity: 严重级别（``error`` 阻断 / ``warning`` 提示）。
        code: 问题编码（如 ``dbc_cmd_missing``）。
        message: 面向人的问题描述。
    """

    severity: str
    code: str
    message: str

    @property
    def is_error(self) -> bool:
        """是否为阻断性问题。"""
        return self.severity == SEVERITY_ERROR
