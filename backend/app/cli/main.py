"""CLI 根应用：挂载所有领域 Typer 子命令组。"""

import typer

from app.cli import client_state as client_state_cli
from app.cli import dbc as dbc_cli
from app.cli import openapi as openapi_cli
from app.cli import patch as patch_cli
from app.cli import resource as resource_cli
from app.cli import verify as verify_cli
from app.cli import wago as wago_cli
from app.cli import wowhead as wowhead_cli

app = typer.Typer(help="acore-resouces CLI")
app.add_typer(resource_cli.app, name="resource", help="资源管理")
app.add_typer(wowhead_cli.app, name="wowhead", help="Wowhead 官方数据查询")
app.add_typer(wago_cli.app, name="wago", help="wago.tools 资源查询与下载")
app.add_typer(patch_cli.app, name="patch", help="补丁任务")
app.add_typer(dbc_cli.app, name="dbc", help="DBC 只读查询")
app.add_typer(verify_cli.app, name="verify", help="闭环验证")
app.add_typer(client_state_cli.app, name="client-state", help="客户端状态（生效内容与差异）")
app.add_typer(openapi_cli.app, name="openapi", help="OpenAPI 契约导出")


@app.callback()
def callback() -> None:
    """acore-resouces 命令行工具。"""


if __name__ == "__main__":
    app()
