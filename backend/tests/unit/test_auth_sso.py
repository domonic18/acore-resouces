"""lokta 主站 SSO 单元测试：配置开关、state 签名/Cookie 核对、断言校验、自动建号。"""

from __future__ import annotations

import time
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import jwt
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.auth import groups, service, sso
from app.auth.sso import SsoError
from app.core.config import settings
from app.models.local_user import LocalUser
from app.models.user_group import UserGroup

JWT_SECRET = "unit-test-secret-0123456789abcdef-32bytes!"
SHARED_SECRET = "sso-shared-secret-0123456789abcdef"
PORTAL_URL = "https://portal.example.com"
REDIRECT_URI = "https://dl.example.com/api/auth/sso/callback"


@pytest.fixture
def db(tmp_path: Path) -> Session:
    engine = create_engine(f"sqlite:///{tmp_path / 'sso_test.db'}")
    LocalUser.__table__.create(engine)
    UserGroup.__table__.create(engine)
    session = sessionmaker(bind=engine)()
    yield session
    session.close()


@pytest.fixture
def sso_settings(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "auth_jwt_secret", JWT_SECRET)
    monkeypatch.setattr(settings, "auth_bootstrap_admin_password", "bootstrap-pass-123")
    monkeypatch.setattr(settings, "auth_sso_portal_url", PORTAL_URL)
    monkeypatch.setattr(settings, "auth_sso_shared_secret", SHARED_SECRET)
    monkeypatch.setattr(settings, "auth_sso_redirect_uri", REDIRECT_URI)
    monkeypatch.setattr(settings, "auth_sso_frontend_url", "")


def _config() -> sso.SsoConfig:
    config = sso.sso_config()
    assert config is not None
    return config


def _assertion(secret: str = SHARED_SECRET, **overrides: object) -> str:
    now = int(time.time())
    payload: dict[str, object] = {
        "iss": "acore-portal",
        "aud": "acore-resources",
        "sub": "42",
        "username": "玩家甲",
        "token_use": "sso",
        "iat": now,
        "exp": now + 60,
    }
    payload.update(overrides)
    return jwt.encode(payload, secret, algorithm="HS256")


# ---------- 配置开关 ----------


def test_sso_disabled_by_default() -> None:
    assert sso.sso_config() is None
    assert sso.sso_enabled() is False


def test_sso_requires_all_three_settings(
    sso_settings: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert sso.sso_enabled() is True
    for field in ("auth_sso_portal_url", "auth_sso_shared_secret", "auth_sso_redirect_uri"):
        original = getattr(settings, field)
        monkeypatch.setattr(settings, field, "")
        assert sso.sso_config() is None, field
        monkeypatch.setattr(settings, field, original)


def test_sso_config_derives_frontend_url_and_respects_override(
    sso_settings: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert _config().frontend_url == "https://dl.example.com"
    monkeypatch.setattr(settings, "auth_sso_frontend_url", "http://localhost:5173/")
    assert _config().frontend_url == "http://localhost:5173"
    monkeypatch.setattr(settings, "auth_sso_portal_url", "https://portal.example.com/")
    assert _config().portal_url == "https://portal.example.com"


# ---------- next 路径净化 ----------


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("/resources?type=mount#top", "/resources?type=mount#top"),
        ("", "/"),
        ("//evil.example/x", "/"),
        ("https://evil.example/x", "/"),
        ("/\\evil", "/"),
        ("/bad\x00path", "/"),
        ("/" + "a" * 600, "/"),
    ],
)
def test_sanitize_next(raw: str, expected: str) -> None:
    assert sso.sanitize_next(raw) == expected


# ---------- state 签发与核对 ----------


def test_build_login_and_verify_state_roundtrip(sso_settings: None) -> None:
    target, nonce = sso.build_login(_config(), "/dist")
    parts = urlsplit(target)
    assert f"{parts.scheme}://{parts.netloc}{parts.path}" == f"{PORTAL_URL}/sso/authorize"
    query = parse_qs(parts.query)
    assert query["redirect_uri"] == [REDIRECT_URI]
    assert sso.verify_state(query["state"][0], nonce) == "/dist"
    with pytest.raises(SsoError) as exc_info:
        sso.verify_state(query["state"][0], "other-nonce")
    assert exc_info.value.code == "state"


def test_verify_state_rejections(sso_settings: None) -> None:
    _, nonce = sso.build_login(_config(), "/")
    expired = jwt.encode(
        {"typ": "sso_state", "nonce": nonce, "next": "/", "exp": int(time.time()) - 1},
        JWT_SECRET,
        algorithm="HS256",
    )
    wrong_type = jwt.encode(
        {"typ": "other", "nonce": nonce, "next": "/", "exp": int(time.time()) + 60},
        JWT_SECRET,
        algorithm="HS256",
    )
    for bad_state, cookie in [
        ("", nonce),
        (expired, nonce),
        (wrong_type, nonce),
        ("not-a-jwt", nonce),
        (expired, None),
    ]:
        with pytest.raises(SsoError) as exc_info:
            sso.verify_state(bad_state, cookie)
        assert exc_info.value.code == "state"


def test_build_login_requires_jwt_secret(
    sso_settings: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "auth_jwt_secret", "")
    with pytest.raises(SsoError) as exc_info:
        sso.build_login(_config(), "/")
    assert exc_info.value.code == "config"


# ---------- 断言校验 ----------


def test_verify_assertion_success(sso_settings: None) -> None:
    identity = sso.verify_assertion(_config(), _assertion())
    assert identity.portal_user_id == 42 and identity.username == "玩家甲"


def test_verify_assertion_username_fallback(sso_settings: None) -> None:
    identity = sso.verify_assertion(_config(), _assertion(username="  "))
    assert identity.username == "lokta_42"
    identity = sso.verify_assertion(_config(), _assertion(username=None))
    assert identity.username == "lokta_42"


@pytest.mark.parametrize(
    "code_factory",
    [
        lambda: "",
        lambda: "not-a-jwt",
        lambda: _assertion(secret="wrong-secret", sso="1"),
        lambda: _assertion(aud="other-service"),
        lambda: _assertion(iss="someone-else"),
        lambda: _assertion(exp=int(time.time()) - 1),
        lambda: _assertion(token_use="login"),
        lambda: _assertion(sub="0"),
        lambda: _assertion(sub="not-int"),
        lambda: _assertion(sub=None),
    ],
)
def test_verify_assertion_rejections(sso_settings: None, code_factory: object) -> None:
    assert callable(code_factory)
    with pytest.raises(SsoError) as exc_info:
        sso.verify_assertion(_config(), code_factory())
    assert exc_info.value.code == "code"


# ---------- 自动建号 ----------


def test_find_or_create_portal_user_is_idempotent(db: Session, sso_settings: None) -> None:
    identity = sso.SsoIdentity(portal_user_id=42, username="玩家甲")
    first = sso.find_or_create_portal_user(db, identity)
    assert first.role == "viewer" and first.group_id is None
    assert first.portal_user_id == 42 and first.password_hash == ""
    assert first.username == "玩家甲"
    second = sso.find_or_create_portal_user(db, identity)
    assert second.id == first.id
    assert db.query(LocalUser).filter(LocalUser.portal_user_id == 42).count() == 1


def test_portal_user_username_collision_gets_suffix(db: Session, sso_settings: None) -> None:
    service._create_user_row(db, username="admin", password="bootstrap-pass-123", role="admin")
    user = sso.find_or_create_portal_user(db, sso.SsoIdentity(portal_user_id=42, username="admin"))
    assert user.username == "admin_p42"
    assert user.username != "admin"
    assert db.query(LocalUser).filter(LocalUser.role == "admin").count() == 1


def test_portal_user_can_be_bound_group_and_token_has_permissions(
    db: Session, sso_settings: None
) -> None:
    group = groups.create_group(db, "补丁下载", ["dist"])
    user = sso.find_or_create_portal_user(db, sso.SsoIdentity(portal_user_id=42, username="玩家甲"))
    token, auth_user = service.start_session(db, user)
    assert auth_user.permissions == frozenset()
    groups.set_account_group(db, user.id, group.group_id)
    db.refresh(user)
    token, auth_user = service.start_session(db, user)
    assert auth_user.permissions == frozenset({"dist"})
    payload = jwt.decode(token, JWT_SECRET, algorithms=["HS256"])
    assert payload["perms"] == ["dist"]


# ---------- 跳转地址 ----------


def test_redirect_targets(sso_settings: None) -> None:
    config = _config()
    success = sso.callback_redirect(config, "jwt-token", "/resources")
    parts = urlsplit(success)
    assert f"{parts.scheme}://{parts.netloc}{parts.path}" == "https://dl.example.com/sso/callback"
    fragment = parse_qs(parts.fragment)
    assert fragment == {"token": ["jwt-token"], "next": ["/resources"]}
    unsafe = sso.callback_redirect(config, "jwt-token", "//evil.example")
    assert parse_qs(urlsplit(unsafe).fragment)["next"] == ["/"]
    error = sso.error_redirect(config, "state")
    parts = urlsplit(error)
    assert f"{parts.scheme}://{parts.netloc}{parts.path}" == "https://dl.example.com/login"
    assert parse_qs(parts.query) == {"local": ["1"], "sso_error": ["state"]}
