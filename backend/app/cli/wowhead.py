"""Wowhead 查询 CLI。"""

from __future__ import annotations

import typer

from app.wowhead import search_mount_json, search_npc_json, search_pet_json

app = typer.Typer(help="Wowhead 官方数据查询")


@app.command("lookup-pet", help="查询 Wowhead 宠物官方数据（自动回退 WotLK/零售版与中英文）")
def lookup_pet(query: str = typer.Argument(..., help="宠物中文或英文名称")) -> None:
    """以 JSON 格式输出 Wowhead 宠物查询结果。"""
    typer.echo(search_pet_json(query))


@app.command("lookup-mount", help="查询 Wowhead 坐骑官方数据（自动回退 WotLK/零售版与中英文）")
def lookup_mount(query: str = typer.Argument(..., help="坐骑中文或英文名称")) -> None:
    """以 JSON 格式输出 Wowhead 查询结果。"""
    typer.echo(search_mount_json(query))


@app.command("lookup-npc", help="查询 Wowhead NPC 官方数据（自动回退 WotLK/零售版与中英文）")
def lookup_npc(query: str = typer.Argument(..., help="NPC 中文或英文名称")) -> None:
    """以 JSON 格式输出 Wowhead NPC 查询结果。"""
    typer.echo(search_npc_json(query))
