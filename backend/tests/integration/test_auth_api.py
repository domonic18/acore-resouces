"""账号 API 集成测试：登录响应形状与错误码映射。

AuthMiddleware 由 conftest 剥离；鉴权规则在 tests/unit/test_auth_middleware.py 直测，
这里只验证路由层把服务层异常转成正确的 HTTP 状态（服务层用 monkeypatch 替身，不碰库）。
"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.auth import service
from app.auth.errors import AuthServiceError
from app.auth.security import AuthUser
from app.auth.throttle import LoginThrottledError
from app.core.config import settings
from app.main import app

client = TestClient(app)

PAYLOAD = {"username": "player", "password": "password-123"}


def test_login_returns_token_and_sorted_permissions(monkeypatch: pytest.MonkeyPatch) -> None:
    user = AuthUser(
        account_id=7, username="player", role="viewer", permissions=frozenset({"mount", "dist"})
    )
    monkeypatch.setattr(service, "login", lambda db, username, password: ("jwt-token", user))
    response = client.post("/api/auth/login", json=PAYLOAD)
    assert response.status_code == 200
    assert response.json() == {
        "token": "jwt-token",
        "account_id": 7,
        "username": "player",
        "role": "viewer",
        "permissions": ["dist", "mount"],
        "wowdb_base_url": settings.wowdb_base_url.rstrip("/"),
    }


def test_login_throttled_maps_to_429_with_retry_after(monkeypatch: pytest.MonkeyPatch) -> None:
    def throttled(db, username, password):
        raise LoginThrottledError(42)

    monkeypatch.setattr(service, "login", throttled)
    response = client.post("/api/auth/login", json=PAYLOAD)
    assert response.status_code == 429
    assert response.headers["retry-after"] == "42"
    assert "42" in response.json()["detail"]


def test_login_bad_credentials_maps_to_401(monkeypatch: pytest.MonkeyPatch) -> None:
    def bad_credentials(db, username, password):
        raise AuthServiceError("账号或密码错误")

    monkeypatch.setattr(service, "login", bad_credentials)
    response = client.post("/api/auth/login", json=PAYLOAD)
    assert response.status_code == 401
    assert response.json()["detail"] == "账号或密码错误"
