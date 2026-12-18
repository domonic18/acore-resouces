"""OpenAPI 契约导出命令。"""

from __future__ import annotations

import json
from pathlib import Path

import typer
from rich.console import Console

from app.main import app as fastapi_app

app = typer.Typer(help="OpenAPI 契约导出（前端 api-schema.d.ts 的唯一生成源）")
console = Console()


@app.command("export", help="从 FastAPI 应用导出 OpenAPI 3.1 JSON")
def export(
    out: Path = typer.Option(
        Path("openapi.json"), "--out", "-o", help="输出文件路径（backend/openapi.json）"
    ),
) -> None:
    """导出 OpenAPI 规范 JSON，供前端 openapi-typescript 生成类型契约。"""
    spec = fastapi_app.openapi()
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(spec, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    console.print(f"已导出 OpenAPI：{out}")
