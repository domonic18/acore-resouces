"""SSO 端点集成测试：状态探测、跳转主站、回调换发 JWT、错误回跳。"""

from __future__ import annotations

import time
from collections.abc import Generator
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import jwt
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.auth import groups
from app.core.config import settings
from app.db.session import get_db
from app.main import app
from app.models.local_user import LocalUser
from app.models.user_group import UserGroup

JWT_SECRET = "unit-test-secret-0123456789abcdef-32bytes!"
SHARED_SECRET = "sso-shared-secret-0123456789abcdef"
PORTAL_URL = "https://portal.example.com"
REDIRECT_URI = "https://dl.example.com/api/auth/sso/callback"


@pytest.fixture
def db_session(tmp_path: Path) -> Generator[Session, None, None]:
    engine = create_engine(f"sqlite:///{tmp_path / 'sso_api.db'}")
    LocalUser.__table__.create(engine)
    UserGroup.__table__.create(engine)
    session = sessionmaker(bind=engine)()
    app.dependency_overrides[get_db] = lambda: session
    yield session
    app.dependency_overrides.pop(get_db, None)
    session.close()


@pytest.fixture
def sso_settings(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "auth_jwt_secret", JWT_SECRET)
    monkeypatch.setattr(settings, "auth_bootstrap_admin_password", "bootstrap-pass-123")
    monkeypatch.setattr(settings, "auth_sso_portal_url", PORTAL_URL)
    monkeypatch.setattr(settings, "auth_sso_shared_secret", SHARED_SECRET)
    monkeypatch.setattr(settings, "auth_sso_redirect_uri", REDIRECT_URI)
    monkeypatch.setattr(settings, "auth_sso_frontend_url", "")


def _assertion(
    sub: str = "42",
    username: str = "玩家甲",
    secret: str = SHARED_SECRET,
    **overrides: object,
) -> str:
    now = int(time.time())
    payload: dict[str, object] = {
        "iss": "acore-portal",
        "aud": "acore-resources",
        "sub": sub,
        "username": username,
        "token_use": "sso",
        "iat": now,
        "exp": now + 60,
    }
    payload.update(overrides)
    return jwt.encode(payload, secret, algorithm="HS256")


def _start_login(client: TestClient, next_path: str = "/dist") -> str:
    """走 /sso/login 拿 state，并让客户端保存 nonce Cookie。"""
    response = client.get("/api/auth/sso/login", params={"next": next_path}, follow_redirects=False)
    assert response.status_code == 302
    location = response.headers["location"]
    parts = urlsplit(location)
    assert f"{parts.scheme}://{parts.netloc}{parts.path}" == f"{PORTAL_URL}/sso/authorize"
    assert parse_qs(parts.query)["redirect_uri"] == [REDIRECT_URI]
    return parse_qs(parts.query)["state"][0]


@pytest.fixture
def client() -> TestClient:
    # https base URL：state Cookie 带 Secure 属性，http 的 TestClient 不会回传它
    return TestClient(app, base_url="https://testserver")


def test_sso_status_disabled_by_default(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    for field in ("auth_sso_portal_url", "auth_sso_shared_secret", "auth_sso_redirect_uri"):
        monkeypatch.setattr(settings, field, "")
    assert client.get("/api/auth/sso/status").json() == {"enabled": False}
    assert client.get("/api/auth/sso/login", follow_redirects=False).status_code == 503
    callback = client.get("/api/auth/sso/callback", params={"code": "x", "state": "y"})
    assert callback.status_code == 503


def test_sso_status_enabled(client: TestClient, sso_settings: None) -> None:
    assert client.get("/api/auth/sso/status").json() == {"enabled": True}


def test_sso_login_sets_state_cookie_and_redirects(client: TestClient, sso_settings: None) -> None:
    response = client.get(
        "/api/auth/sso/login", params={"next": "/resources"}, follow_redirects=False
    )
    assert response.status_code == 302
    assert response.headers["cache-control"] == "no-store"
    set_cookie = response.headers["set-cookie"]
    assert "acore_sso_state=" in set_cookie
    assert "HttpOnly" in set_cookie
    assert "Path=/api/auth/sso" in set_cookie
    assert "Secure" in set_cookie


def test_sso_callback_creates_account_and_redirects_with_token(
    client: TestClient, db_session: Session, sso_settings: None
) -> None:
    state = _start_login(client, "/dist?tab=1")
    response = client.get(
        "/api/auth/sso/callback",
        params={"code": _assertion(), "state": state},
        follow_redirects=False,
    )
    assert response.status_code == 302
    assert response.headers["cache-control"] == "no-store"
    target = urlsplit(response.headers["location"])
    assert (
        f"{target.scheme}://{target.netloc}{target.path}" == "https://dl.example.com/sso/callback"
    )
    fragment = parse_qs(target.fragment)
    assert fragment["next"] == ["/dist?tab=1"]
    token = fragment["token"][0]
    payload = jwt.decode(token, JWT_SECRET, algorithms=["HS256"])
    assert payload["role"] == "viewer" and payload["perms"] == []
    assert payload["username"] == "玩家甲"
    # 回调清理 state Cookie
    assert any(
        "acore_sso_state=" in value and "Max-Age=0" in value
        for value in response.headers.get_list("set-cookie")
    )
    row = db_session.query(LocalUser).filter(LocalUser.portal_user_id == 42).one()
    assert row.role == "viewer" and row.group_id is None and row.last_login_at is not None

    # 第二次登录复用同一本地账号；绑定用户组后新令牌带权限
    group = groups.create_group(db_session, "下载组", ["dist"])
    groups.set_account_group(db_session, row.id, group.group_id)
    state2 = _start_login(client, "/dist")
    second = client.get(
        "/api/auth/sso/callback",
        params={"code": _assertion(), "state": state2},
        follow_redirects=False,
    )
    second_token = parse_qs(urlsplit(second.headers["location"]).fragment)["token"][0]
    second_payload = jwt.decode(second_token, JWT_SECRET, algorithms=["HS256"])
    assert second_payload["sub"] == str(row.id)
    assert second_payload["perms"] == ["dist"]
    assert db_session.query(LocalUser).filter(LocalUser.portal_user_id == 42).count() == 1


def test_sso_callback_state_errors_redirect_to_login(
    client: TestClient, db_session: Session, sso_settings: None
) -> None:
    _start_login(client)
    response = client.get(
        "/api/auth/sso/callback",
        params={"code": _assertion(), "state": "not-a-state"},
        follow_redirects=False,
    )
    assert response.status_code == 302
    location = urlsplit(response.headers["location"])
    assert location.path == "/login"
    assert parse_qs(location.query) == {"local": ["1"], "sso_error": ["state"]}
    assert db_session.query(LocalUser).count() == 0


def test_sso_callback_code_errors_redirect_to_login(
    client: TestClient, db_session: Session, sso_settings: None
) -> None:
    state = _start_login(client)
    response = client.get(
        "/api/auth/sso/callback",
        params={"code": _assertion(secret="wrong"), "state": state},
        follow_redirects=False,
    )
    assert response.status_code == 302
    location = urlsplit(response.headers["location"])
    assert parse_qs(location.query) == {"local": ["1"], "sso_error": ["code"]}
    assert db_session.query(LocalUser).count() == 0
