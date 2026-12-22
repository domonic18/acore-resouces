"""用户组单元测试：CRUD、权限校验、账号绑定与实时生效权限（临时 SQLite）。"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.auth import groups, service
from app.auth.errors import AccountNotFoundError, AuthServiceError, GroupNotFoundError
from app.auth.permissions import parse_permissions, validate_permissions
from app.auth.security import AuthUser, decode_token
from app.core.config import settings
from app.models.local_user import LocalUser
from app.models.user_group import UserGroup

JWT_SECRET = "unit-test-secret-0123456789abcdef-32bytes!"


@pytest.fixture
def db(tmp_path: Path) -> Session:
    engine = create_engine(f"sqlite:///{tmp_path / 'groups_test.db'}")
    LocalUser.__table__.create(engine)
    UserGroup.__table__.create(engine)
    session = sessionmaker(bind=engine)()
    yield session
    session.close()


@pytest.fixture
def configured(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "auth_jwt_secret", JWT_SECRET)
    monkeypatch.setattr(settings, "auth_bootstrap_admin_password", "bootstrap-pass-123")


def _portal_user(db: Session, username: str, portal_user_id: int) -> LocalUser:
    now = datetime.now()
    user = LocalUser(
        username=username,
        password_hash="",
        role="viewer",
        portal_user_id=portal_user_id,
        created_at=now,
        updated_at=now,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


def test_create_list_update_delete_group(db: Session, configured: None) -> None:
    created = groups.create_group(db, " 下载组 ", ["mount", "dist", "dist"])
    assert created.name == "下载组" and created.permissions == ["dist", "mount"]
    assert created.member_count == 0
    listed = groups.list_groups(db)
    assert [(g.group_id, g.name, g.permissions) for g in listed] == [
        (created.group_id, "下载组", ["dist", "mount"])
    ]
    updated = groups.update_group(db, created.group_id, "资源组", ["pet"])
    assert updated.name == "资源组" and updated.permissions == ["pet"]
    groups.delete_group(db, created.group_id)
    assert groups.list_groups(db) == []


def test_group_name_validation(db: Session, configured: None) -> None:
    with pytest.raises(AuthServiceError, match="不能为空"):
        groups.create_group(db, "  ", [])
    with pytest.raises(AuthServiceError, match="过长"):
        groups.create_group(db, "x" * 33, [])
    created = groups.create_group(db, "Download", ["dist"])
    with pytest.raises(AuthServiceError, match="用户组已存在"):
        groups.create_group(db, "download", ["mount"])
    other = groups.create_group(db, "other", [])
    with pytest.raises(AuthServiceError, match="用户组已存在"):
        groups.update_group(db, other.group_id, "DOWNLOAD", [])
    # 改自己名称（仅大小写变化）不算冲突
    same = groups.update_group(db, created.group_id, "Download", ["dist"])
    assert same.name == "Download"


def test_group_permissions_validation(db: Session, configured: None) -> None:
    with pytest.raises(AuthServiceError, match="权限无效"):
        groups.create_group(db, "bad", ["admin"])
    created = groups.create_group(db, "ok", [])
    with pytest.raises(AuthServiceError, match="权限无效"):
        groups.update_group(db, created.group_id, "ok", ["hack"])


def test_group_missing_id_errors(db: Session, configured: None) -> None:
    with pytest.raises(GroupNotFoundError):
        groups.update_group(db, 999, "x", [])
    with pytest.raises(GroupNotFoundError):
        groups.delete_group(db, 999)
    with pytest.raises(AccountNotFoundError):
        groups.set_account_group(db, 999, None)
    account = _portal_user(db, "player", 7)
    with pytest.raises(GroupNotFoundError):
        groups.set_account_group(db, account.id, 999)


def test_delete_group_refuses_when_members_bound(db: Session, configured: None) -> None:
    group = groups.create_group(db, "玩家", ["dist"])
    account = _portal_user(db, "player", 7)
    groups.set_account_group(db, account.id, group.group_id)
    assert groups.list_groups(db)[0].member_count == 1
    with pytest.raises(AuthServiceError, match="1 个账号绑定"):
        groups.delete_group(db, group.group_id)
    bound = groups.set_account_group(db, account.id, None)
    assert bound.group_id is None and bound.group_name is None
    assert bound.permissions == []
    groups.delete_group(db, group.group_id)


def test_set_account_group_returns_effective_permissions(db: Session, configured: None) -> None:
    group = groups.create_group(db, "全资源", ["dist", "mount", "pet"])
    account = _portal_user(db, "player", 7)
    assert service.account_for(db, account).permissions == []
    bound = groups.set_account_group(db, account.id, group.group_id)
    assert bound.group_id == group.group_id and bound.group_name == "全资源"
    assert bound.permissions == ["dist", "mount", "pet"]
    assert bound.portal_user_id == 7


def test_group_changes_do_not_revoke_tokens(db: Session, configured: None) -> None:
    """绑定/调整用户组不递增 token_version：权限由中间件实时解析，旧令牌不失效。"""
    group = groups.create_group(db, "下载组", ["dist"])
    account = _portal_user(db, "player", 7)
    groups.set_account_group(db, account.id, group.group_id)
    db.refresh(account)
    assert account.token_version == 0
    groups.update_group(db, group.group_id, "下载组", ["mount"])
    db.refresh(account)
    assert account.token_version == 0


def test_start_session_uses_group_permissions(db: Session, configured: None) -> None:
    group = groups.create_group(db, "资源组", ["mount", "pet"])
    account = _portal_user(db, "player", 7)
    token, user = service.start_session(db, account)
    assert user.permissions == frozenset()
    assert decode_token(token).permissions == frozenset()
    groups.set_account_group(db, account.id, group.group_id)
    db.refresh(account)
    token, user = service.start_session(db, account)
    assert user.permissions == frozenset({"mount", "pet"})
    assert decode_token(token).permissions == frozenset({"mount", "pet"})
    assert account.last_login_at is not None


def test_admin_permissions_are_all_codes(db: Session, configured: None) -> None:
    service.ensure_bootstrapped(db)
    account = service.list_users(db)[0]
    assert account.role == "admin"
    assert account.permissions == ["costume", "dist", "item", "mount", "npc", "pet"]
    assert AuthUser(1, "admin", "admin", frozenset({"dist"})).has_perm("npc")


def test_permission_helpers() -> None:
    assert parse_permissions('["npc", "mount", "npc", "bogus"]') == ["mount", "npc"]
    assert parse_permissions("not-json") == []
    assert parse_permissions('{"a": 1}') == []
    assert parse_permissions(None) == []
    assert validate_permissions(["pet", "dist", "pet"]) == ["dist", "pet"]
