"""账号/用户组 API 集成测试：用户组 CRUD、账号分组绑定、本地管理员账号管理。"""

from __future__ import annotations

from collections.abc import Generator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.api.deps import get_current_user, get_db, require_admin
from app.auth.security import AuthUser
from app.core.config import settings
from app.main import app
from app.models.local_user import LocalUser
from app.models.user_group import UserGroup


@pytest.fixture
def db_session(tmp_path: Path) -> Generator[Session, None, None]:
    engine = create_engine(f"sqlite:///{tmp_path / 'auth_routes.db'}")
    LocalUser.__table__.create(engine)
    UserGroup.__table__.create(engine)
    session = sessionmaker(bind=engine)()
    app.dependency_overrides[get_db] = lambda: session
    yield session
    app.dependency_overrides.pop(get_db, None)
    session.close()


@pytest.fixture
def admin_auth() -> Generator[AuthUser, None, None]:
    admin = AuthUser(
        account_id=1,
        username="admin",
        role="admin",
        permissions=frozenset({"dist", "mount", "pet", "npc"}),
    )
    app.dependency_overrides[get_current_user] = lambda: admin
    app.dependency_overrides[require_admin] = lambda: admin
    yield admin
    app.dependency_overrides.pop(get_current_user, None)
    app.dependency_overrides.pop(require_admin, None)


@pytest.fixture(autouse=True)
def auth_settings(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "auth_jwt_secret", "unit-test-secret-0123456789abcdef-32bytes!")
    monkeypatch.setattr(settings, "auth_bootstrap_admin_password", "bootstrap-pass-123")


@pytest.fixture
def client() -> TestClient:
    return TestClient(app)


def test_group_crud_and_account_binding(
    client: TestClient, db_session: Session, admin_auth: AuthUser
) -> None:
    created = client.post("/api/auth/groups", json={"name": "下载组", "permissions": ["dist"]})
    assert created.status_code == 201
    group = created.json()
    assert group == {
        "group_id": group["group_id"],
        "name": "下载组",
        "permissions": ["dist"],
        "member_count": 0,
    }
    assert client.get("/api/auth/groups").json() == [group]

    updated = client.put(
        f"/api/auth/groups/{group['group_id']}", json={"name": "下载组", "permissions": ["mount"]}
    )
    assert updated.status_code == 200
    assert updated.json()["permissions"] == ["mount"]

    account = client.post(
        "/api/auth/accounts", json={"username": "trader", "password": "password-123"}
    )
    assert account.status_code == 201
    account_id = account.json()["account_id"]
    assert account.json()["role"] == "admin"
    assert account.json()["group_id"] is None and account.json()["portal_user_id"] is None

    bound = client.put(
        f"/api/auth/accounts/{account_id}/group", json={"group_id": group["group_id"]}
    )
    assert bound.status_code == 200
    assert bound.json()["group_id"] == group["group_id"]
    assert bound.json()["group_name"] == "下载组"

    conflict = client.delete(f"/api/auth/groups/{group['group_id']}")
    assert conflict.status_code == 400
    assert "1 个账号绑定" in conflict.json()["detail"]

    unbound = client.put(f"/api/auth/accounts/{account_id}/group", json={"group_id": None})
    assert unbound.status_code == 200 and unbound.json()["group_id"] is None
    assert client.delete(f"/api/auth/groups/{group['group_id']}").status_code == 200


def test_group_route_errors_map_to_http_status(
    client: TestClient, db_session: Session, admin_auth: AuthUser
) -> None:
    assert (
        client.put("/api/auth/groups/999", json={"name": "x", "permissions": []}).status_code == 404
    )
    assert (
        client.post("/api/auth/groups", json={"name": "bad", "permissions": ["hack"]}).status_code
        == 400
    )
    assert client.put("/api/auth/accounts/999/group", json={"group_id": None}).status_code == 404
    account = client.post(
        "/api/auth/accounts", json={"username": "trader", "password": "password-123"}
    )
    account_id = account.json()["account_id"]
    bad_group = client.put(f"/api/auth/accounts/{account_id}/group", json={"group_id": 999})
    assert bad_group.status_code == 404


def test_account_listing_shows_portal_account_and_rejects_password_reset(
    client: TestClient, db_session: Session, admin_auth: AuthUser
) -> None:
    from datetime import datetime

    now = datetime.now()
    portal_user = LocalUser(
        username="玩家甲",
        password_hash="",
        role="viewer",
        portal_user_id=42,
        created_at=now,
        updated_at=now,
    )
    db_session.add(portal_user)
    db_session.commit()
    listed = client.get("/api/auth/accounts").json()
    target = next(item for item in listed if item["username"] == "玩家甲")
    assert target["portal_user_id"] == 42 and target["permissions"] == []
    assert target["group_name"] is None
    reset = client.put(
        f"/api/auth/accounts/{target['account_id']}/password", json={"password": "new-pass-456"}
    )
    assert reset.status_code == 400
    assert "主站账号" in reset.json()["detail"]
