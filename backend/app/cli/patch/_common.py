"""补丁 CLI 公共设施：Typer 子应用实例与输出/退出辅助。"""

from __future__ import annotations

import contextlib
import json
import sys
from collections.abc import Iterator
from typing import Any

import typer
from rich.markup import escape

from app.cli.patch_views import console

app = typer.Typer(help="补丁任务管理命令")


def _split_job_ids(raw: list[str] | None) -> list[str] | None:
    """`--jobs` 同时接受重复选项与逗号分隔。"""
    if not raw:
        return None
    pieces = [piece.strip() for value in raw for piece in value.split(",")]
    return [job_id for job_id in pieces if job_id] or None


def _emit_json(payload: dict[str, Any]) -> None:
    """机读输出：stdout 上只允许这一份 JSON。"""
    console.print_json(json.dumps(payload, ensure_ascii=False, indent=2, default=str))


def _fail(
    as_json: bool,
    *,
    error: str,
    hint: str | None = None,
    details: dict[str, Any] | None = None,
    lines: list[str] | None = None,
    code: int = 1,
) -> typer.Exit:
    """失败退出：JSON 模式给结构化错误体，否则红字 + 黄字提示。

    ``lines`` 是文本模式下排在错误行之后的明细行（如逐条预检问题）；
    JSON 模式由 ``details`` 承载同样的信息。
    """
    if as_json:
        payload: dict[str, Any] = {"ok": False, "error": error, "exit_code": code}
        if hint:
            payload["hint"] = hint
        payload.update(details or {})
        _emit_json(payload)
    else:
        console.print(f"[red]{escape(error)}[/red]")
        for line in lines or []:
            console.print(f"[red]  {escape(line)}[/red]")
        if hint:
            console.print(f"[yellow]{hint}[/yellow]")
    return typer.Exit(code)


@contextlib.contextmanager
def _progress_to_stderr(as_json: bool) -> Iterator[None]:
    """JSON 模式下把构建过程的 print 进度挪到 stderr，保证 stdout 只有 JSON。"""
    if not as_json:
        yield
        return
    with contextlib.redirect_stdout(sys.stderr):
        yield
