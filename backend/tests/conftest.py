"""全局测试配置。

autouse：默认旁路 app.main 的 AuthMiddleware——集成测试不带令牌；鉴权自身的
放行/401/403 规则由 tests/unit/test_auth_middleware.py 用独立最小应用直测。
"""

from __future__ import annotations

from pathlib import Path

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.auth.security import AuthMiddleware
from app.core.config import settings
from app.resources import store


@pytest.fixture(autouse=True)
def _disable_auth_middleware():
    from app.main import app

    original = list(app.user_middleware)
    app.user_middleware = [m for m in original if m.cls is not AuthMiddleware]
    app.middleware_stack = app.build_middleware_stack()
    yield
    app.user_middleware = original
    app.middleware_stack = app.build_middleware_stack()


@pytest.fixture
def workspace_dirs(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> dict[str, Path]:
    """补丁工作区目录整体指向临时目录，展示路径相对 tmp_path。

    服务层经 ``app.core.paths`` 在调用时读 ``settings``，所以这里
    打在共享的 settings 对象上（不要给模块换一份新的 Settings）。
    ``project_root`` 一并指向 tmp_path：``project_rel`` 产出的相对路径与
    批次目录名拼接后就是断言里的 ``mpq/{批次}`` 形态。依赖真实 mpqcli
    二进制的测试不要用它（mpqcli 路径由 project_root 派生）。
    """
    dirs = {
        "root": tmp_path,
        "patch_jobs": tmp_path / "patch-jobs",
        "mpq": tmp_path / "mpq",
        "reports": tmp_path / "reports",
        "dist": tmp_path / "dist",
        "superseded": tmp_path / "dist-superseded",
        "baseline": tmp_path / "baseline",
    }
    for d in dirs.values():
        d.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(settings, "project_root", tmp_path)
    monkeypatch.setattr(settings, "workspace_dir", tmp_path)
    monkeypatch.setattr(settings, "patch_jobs_dir", dirs["patch_jobs"])
    monkeypatch.setattr(settings, "mpq_output_dir", dirs["mpq"])
    monkeypatch.setattr(settings, "reports_dir", dirs["reports"])
    return dirs


@pytest.fixture
def resource_workspace(
    workspace_dirs: dict[str, Path], monkeypatch: pytest.MonkeyPatch
) -> dict[str, Path]:
    """在 workspace_dirs 之上把资源真相源也指到临时目录。

    额外给出 ``resources``（YAML 根）与 ``sources``（原始素材根）；registry 与
    SQLite 缓存一并隔离——store 的写路径会同步缓存，不隔离会把测试数据写进
    真实缓存库。配合 ``tests.factories.write_resource`` 落 YAML。
    """
    root = workspace_dirs["root"]
    dirs = {
        **workspace_dirs,
        "resources": root / "data" / "resources",
        "sources": root / "sources",
    }
    dirs["resources"].mkdir(parents=True)
    dirs["sources"].mkdir(parents=True)
    monkeypatch.setattr(settings, "resources_dir", dirs["resources"])
    monkeypatch.setattr(settings, "sources_dir", dirs["sources"])
    monkeypatch.setattr(settings, "registry_file", root / "data" / "registry.json")
    test_engine = create_engine(f"sqlite:///{root / 'cache.db'}")
    monkeypatch.setattr(store, "engine", test_engine)
    monkeypatch.setattr(store, "SessionLocal", sessionmaker(bind=test_engine))
    return dirs
