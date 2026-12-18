"""openapi export CLI 测试：导出内容与提交的契约一致，防止生成物漂移。"""

from __future__ import annotations

import json
from pathlib import Path

from typer.testing import CliRunner

from app.cli.main import app as cli_app
from app.main import app as fastapi_app

runner = CliRunner()


def test_openapi_export_writes_fastapi_schema(tmp_path: Path) -> None:
    out = tmp_path / "openapi.json"
    result = runner.invoke(cli_app, ["openapi", "export", "--out", str(out)])

    assert result.exit_code == 0, result.output
    assert json.loads(out.read_text(encoding="utf-8")) == fastapi_app.openapi()


def test_committed_openapi_json_matches_export(tmp_path: Path) -> None:
    committed = Path(__file__).resolve().parents[2] / "openapi.json"
    out = tmp_path / "openapi.json"
    result = runner.invoke(cli_app, ["openapi", "export", "--out", str(out)])

    assert result.exit_code == 0, result.output
    assert json.loads(committed.read_text(encoding="utf-8")) == json.loads(
        out.read_text(encoding="utf-8")
    )
