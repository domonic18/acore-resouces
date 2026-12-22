"""auth_service 单元测试：bootstrap、登录（仅管理员）、委托验证、账号 CRUD、令牌吊销。"""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime
from pathlib import Path

import jwt
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.auth import service
from app.auth.errors import AccountNotFoundError, AuthServiceError
from app.auth.security import AuthError
from app.auth.throttle import DEFAULT_MAX_FAILURES, LoginThrottle, LoginThrottledError
from app.core.config import settings
from app.models.local_user import LocalUser
from app.models.user_group import UserGroup

JWT_SECRET = "unit-test-secret-0123456789abcdef-32bytes!"
DELEGATION_KEY = "delegation-key-0123456789abcdef"


@pytest.fixture
def db(tmp_path: Path) -> Session:
    """独立临时 SQLite 会话，含 local_user / user_group 表。"""
    engine = create_engine(f"sqlite:///{tmp_path / 'auth_test.db'}")
    LocalUser.__table__.create(engine)
    UserGroup.__table__.create(engine)
    session = sessionmaker(bind=engine)()
    yield session
    session.close()


@pytest.fixture(autouse=True)
def fresh_throttle(monkeypatch: pytest.MonkeyPatch) -> LoginThrottle:
    """每个用例独立的限流器：进程级单例会跨用例串计数。"""
    throttle = LoginThrottle()
    monkeypatch.setattr(service, "login_throttle", throttle)
    return throttle


@pytest.fixture
def configured(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "auth_jwt_secret", JWT_SECRET)
    monkeypatch.setattr(settings, "auth_bootstrap_admin_password", "bootstrap-pass-123")
    monkeypatch.setattr(settings, "auth_delegation_key", DELEGATION_KEY)


def _user_count(db: Session) -> int:
    return db.query(LocalUser).count()


def _insert_user(
    db: Session,
    username: str,
    password: str,
    role: str,
    *,
    portal_user_id: int | None = None,
) -> LocalUser:
    """直接落库的账号（绕过 create_user 的角色限制，用于模拟存量/主站账号）。"""
    now = datetime.now()
    user = LocalUser(
        username=username,
        password_hash=service._hash_password(password) if password else "",
        role=role,
        portal_user_id=portal_user_id,
        created_at=now,
        updated_at=now,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


# ---------- bootstrap ----------


def test_bootstrap_creates_admin(db: Session, configured: None) -> None:
    service.ensure_bootstrapped(db)
    assert _user_count(db) == 1
    admin = db.query(LocalUser).filter(LocalUser.username == "admin").one()
    assert admin.role == "admin"


def test_bootstrap_skips_when_users_exist(db: Session, configured: None) -> None:
    _insert_user(db, "someone", "password-123", "viewer")
    service.ensure_bootstrapped(db)
    assert _user_count(db) == 1


def test_bootstrap_without_password_leaves_table_empty(
    db: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "auth_bootstrap_admin_password", "")
    service.ensure_bootstrapped(db)
    assert _user_count(db) == 0


def test_login_without_bootstrap_reports_config_error(
    db: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "auth_bootstrap_admin_password", "")
    with pytest.raises(AuthServiceError, match="AUTH_BOOTSTRAP_ADMIN_PASSWORD"):
        service.login(db, "admin", "whatever")


# ---------- login ----------


def test_login_success_updates_last_login(db: Session, configured: None) -> None:
    service.ensure_bootstrapped(db)
    token, user = service.login(db, "admin", "bootstrap-pass-123")
    assert token
    assert user.username == "admin" and user.role == "admin" and user.is_admin
    assert user.permissions == frozenset({"dist", "mount", "pet", "npc", "costume", "item"})
    row = db.query(LocalUser).one()
    assert row.last_login_at is not None


def test_login_case_insensitive_username(db: Session, configured: None) -> None:
    service.create_user(db, "Trader", "password-123")
    _, user = service.login(db, "trader", "password-123")
    assert user.username == "Trader"


def test_login_wrong_password(db: Session, configured: None) -> None:
    service.ensure_bootstrapped(db)
    with pytest.raises(AuthServiceError, match="账号或密码错误"):
        service.login(db, "admin", "wrong-pass")


def test_login_unknown_account(db: Session, configured: None) -> None:
    service.ensure_bootstrapped(db)
    with pytest.raises(AuthServiceError, match="账号或密码错误"):
        service.login(db, "ghost", "password-123")


def test_login_rejects_non_admin_local_account(db: Session, configured: None) -> None:
    """存量本地 viewer 的密码登录已停用，提示改用 lokta 主站账号。"""
    _insert_user(db, "old-player", "password-123", "viewer")
    with pytest.raises(AuthServiceError, match="lokta 主站"):
        service.login(db, "old-player", "password-123")


def test_login_rejects_portal_account(db: Session, configured: None) -> None:
    """主站账号无本地密码，密码登录按「账号或密码错误」拒绝。"""
    _insert_user(db, "player", "", "viewer", portal_user_id=42)
    with pytest.raises(AuthServiceError, match="账号或密码错误"):
        service.login(db, "player", "password-123")


def test_login_requires_jwt_secret(
    db: Session, configured: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "auth_jwt_secret", "")
    service.ensure_bootstrapped(db)
    with pytest.raises(AuthError, match="AUTH_JWT_SECRET"):
        service.login(db, "admin", "bootstrap-pass-123")


def test_login_token_carries_expiry_and_version(db: Session, configured: None) -> None:
    """签发的 JWT 带 exp（按配置小时数）与 ver（账号 token_version）。"""
    token, user = service.login(db, "admin", "bootstrap-pass-123")
    payload = jwt.decode(token, JWT_SECRET, algorithms=["HS256"])
    assert payload["exp"] - payload["iat"] == settings.auth_jwt_expire_hours * 3600
    assert payload["ver"] == 0 and user.token_version == 0


# ---------- 登录限流 ----------


def test_login_throttles_after_repeated_failures(
    db: Session, configured: None, fresh_throttle: LoginThrottle, monkeypatch: pytest.MonkeyPatch
) -> None:
    """同一用户名连续失败达上限后抛 LoginThrottledError；其他用户名不受影响。"""
    monkeypatch.setattr(service, "_verify_password", lambda password, hashed: False)
    service.ensure_bootstrapped(db)
    for _ in range(DEFAULT_MAX_FAILURES):
        with pytest.raises(AuthServiceError, match="账号或密码错误"):
            service.login(db, "admin", "wrong-pass")
    with pytest.raises(LoginThrottledError) as exc_info:
        service.login(db, "admin", "wrong-pass")
    assert exc_info.value.retry_after >= 1
    with pytest.raises(AuthServiceError, match="账号或密码错误"):
        service.login(db, "ghost", "whatever")


def test_login_success_resets_throttle(
    db: Session, configured: None, fresh_throttle: LoginThrottle, monkeypatch: pytest.MonkeyPatch
) -> None:
    """登录成功清零失败计数，不会因历史失败累积被锁。"""
    monkeypatch.setattr(service, "_verify_password", lambda password, hashed: True)
    service.ensure_bootstrapped(db)
    for _ in range(DEFAULT_MAX_FAILURES - 1):
        fresh_throttle.record_failure("admin")
    service.login(db, "admin", "bootstrap-pass-123")
    fresh_throttle.check("admin")


def test_unknown_user_login_verifies_dummy_hash(
    db: Session, configured: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    """用户名不存在时同样走一次 bcrypt（抹平响应耗时），错误文案与密码错误一致。"""
    calls: list[str] = []
    original = service._verify_password

    def spy(password: str, password_hash: str) -> bool:
        calls.append(password_hash)
        return original(password, password_hash)

    monkeypatch.setattr(service, "_verify_password", spy)
    service.ensure_bootstrapped(db)
    with pytest.raises(AuthServiceError, match="账号或密码错误"):
        service.login(db, "ghost", "password-123")
    assert calls == [service._DUMMY_HASH]
    with pytest.raises(AuthServiceError, match="账号或密码错误"):
        service.login(db, "admin", "wrong-pass")
    assert calls[1] != service._DUMMY_HASH


# ---------- 令牌吊销（token_version） ----------


def _token_version(db: Session, account_id: int) -> int:
    return db.get(LocalUser, account_id).token_version


def test_logout_revokes_all_tokens(db: Session, configured: None) -> None:
    account = service.create_user(db, "trader", "password-123")
    service.logout(db, account.account_id)
    assert _token_version(db, account.account_id) == 1
    service.logout(db, account.account_id)
    assert _token_version(db, account.account_id) == 2
    with pytest.raises(AccountNotFoundError):
        service.logout(db, 999)


@pytest.mark.parametrize(
    "mutate",
    [
        lambda db, account_id: service.set_role(db, account_id, "admin", acting_username="system"),
        lambda db, account_id: service.reset_password(db, account_id, "new-pass-456"),
        lambda db, account_id: service.change_own_password(
            db, account_id, "password-123", "new-pass-456"
        ),
    ],
    ids=["set_role", "reset_password", "change_own_password"],
)
def test_account_mutations_revoke_tokens(
    db: Session, configured: None, mutate: Callable[[Session, int], object]
) -> None:
    """改角色/重置密码/本人改密都递增 token_version，旧令牌立即失效。"""
    account = service.create_user(db, "trader", "password-123")
    mutate(db, account.account_id)
    assert _token_version(db, account.account_id) == 1


def test_failed_own_password_change_keeps_version(db: Session, configured: None) -> None:
    """旧密码错误时改密失败，不吊销现有会话。"""
    account = service.create_user(db, "trader", "password-123")
    with pytest.raises(AuthServiceError, match="旧密码错误"):
        service.change_own_password(db, account.account_id, "bad-old", "new-pass-456")
    assert _token_version(db, account.account_id) == 0


# ---------- verify_credentials（分发站委托） ----------


def test_verify_success(db: Session, configured: None) -> None:
    service.ensure_bootstrapped(db)
    result = service.verify_credentials(db, "admin", "bootstrap-pass-123", DELEGATION_KEY)
    assert result == {"account_id": 1, "username": "admin", "role": "admin"}
    assert db.query(LocalUser).one().last_login_at is None


def test_verify_rejects_wrong_key(db: Session, configured: None) -> None:
    service.ensure_bootstrapped(db)
    assert service.verify_credentials(db, "admin", "bootstrap-pass-123", "bad-key") is None


def test_verify_rejects_missing_key(db: Session, configured: None) -> None:
    service.ensure_bootstrapped(db)
    assert service.verify_credentials(db, "admin", "bootstrap-pass-123", None) is None


def test_verify_rejects_bad_credentials(db: Session, configured: None) -> None:
    assert service.verify_credentials(db, "admin", "wrong-pass", DELEGATION_KEY) is None


def test_verify_rejects_non_admin_account(db: Session, configured: None) -> None:
    """普通账号的委托验证已停用（与本地密码登录口径一致）。"""
    _insert_user(db, "old-player", "password-123", "viewer")
    assert service.verify_credentials(db, "old-player", "password-123", DELEGATION_KEY) is None


def test_verify_disabled_without_key(db: Session, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "auth_delegation_key", "")
    service.ensure_bootstrapped(db)
    assert service.verify_credentials(db, "admin", "bootstrap-pass-123", DELEGATION_KEY) is None


# ---------- 账号 CRUD ----------


def test_create_user_creates_admin(db: Session, configured: None) -> None:
    account = service.create_user(db, "trader", "password-123")
    assert account.username == "trader" and account.role == "admin"
    assert account.portal_user_id is None and account.group_id is None
    assert _user_count(db) == 1


def test_create_user_ensures_schema_without_bootstrapping(db: Session, configured: None) -> None:
    """create_user 只确保表结构就绪，不触发首启 bootstrap 管理员创建。"""
    account = service.create_user(db, "first", "password-123")
    assert account.role == "admin"
    assert _user_count(db) == 1


def test_create_user_duplicate_rejected(db: Session, configured: None) -> None:
    service.create_user(db, "trader", "password-123")
    with pytest.raises(AuthServiceError, match="用户名已存在"):
        service.create_user(db, "Trader", "password-456")


def test_create_user_short_password_rejected(db: Session, configured: None) -> None:
    with pytest.raises(AuthServiceError, match="密码长度"):
        service.create_user(db, "trader", "short")


def test_create_user_blank_username_rejected(db: Session, configured: None) -> None:
    with pytest.raises(AuthServiceError, match="用户名不能为空"):
        service.create_user(db, "   ", "password-123")


def test_set_role_success_and_refuse_self(db: Session, configured: None) -> None:
    service.ensure_bootstrapped(db)
    target = service.create_user(db, "trader", "password-123")
    updated = service.set_role(db, target.account_id, "viewer", acting_username="admin")
    assert updated.role == "viewer"
    admin = db.query(LocalUser).filter(LocalUser.username == "admin").one()
    with pytest.raises(AuthServiceError, match="不能修改自己的角色"):
        service.set_role(db, admin.id, "viewer", acting_username="admin")


def test_set_role_invalid_role_and_missing_account(db: Session, configured: None) -> None:
    with pytest.raises(AuthServiceError, match="角色无效"):
        service.set_role(db, 999, "root", acting_username="admin")
    with pytest.raises(AccountNotFoundError):
        service.set_role(db, 999, "admin", acting_username="admin")


def test_reset_password(db: Session, configured: None) -> None:
    account = service.create_user(db, "trader", "password-123")
    service.reset_password(db, account.account_id, "new-pass-456")
    _, user = service.login(db, "trader", "new-pass-456")
    assert user.username == "trader"
    with pytest.raises(AuthServiceError, match="密码长度"):
        service.reset_password(db, account.account_id, "short")


def test_reset_password_rejects_portal_account(db: Session, configured: None) -> None:
    account = _insert_user(db, "player", "", "viewer", portal_user_id=42)
    with pytest.raises(AuthServiceError, match="主站账号"):
        service.reset_password(db, account.id, "new-pass-456")


def test_delete_user_refuses_self(db: Session, configured: None) -> None:
    service.ensure_bootstrapped(db)
    admin = db.query(LocalUser).one()
    with pytest.raises(AuthServiceError, match="不能删除自己的账号"):
        service.delete_user(db, admin.id, acting_username="admin")
    target = service.create_user(db, "trader", "password-123")
    service.delete_user(db, target.account_id, acting_username="admin")
    assert _user_count(db) == 1


def test_delete_missing_account(db: Session, configured: None) -> None:
    with pytest.raises(AccountNotFoundError):
        service.delete_user(db, 999, acting_username="admin")


# ---------- 本人改密 ----------


def test_change_own_password_flow(db: Session, configured: None) -> None:
    account = service.create_user(db, "trader", "password-123")
    with pytest.raises(AuthServiceError, match="旧密码错误"):
        service.change_own_password(db, account.account_id, "bad-old", "new-pass-456")
    service.change_own_password(db, account.account_id, "password-123", "new-pass-456")
    _, user = service.login(db, "trader", "new-pass-456")
    assert user.username == "trader"


def test_change_own_password_rejects_portal_account(db: Session, configured: None) -> None:
    account = _insert_user(db, "player", "", "viewer", portal_user_id=42)
    with pytest.raises(AuthServiceError, match="lokta 主站"):
        service.change_own_password(db, account.id, "", "new-pass-456")


def test_change_own_password_validates_length(db: Session, configured: None) -> None:
    account = service.create_user(db, "trader", "password-123")
    with pytest.raises(AuthServiceError, match="密码长度"):
        service.change_own_password(db, account.account_id, "password-123", "short")


def test_change_password_missing_account(db: Session, configured: None) -> None:
    with pytest.raises(AccountNotFoundError):
        service.change_own_password(db, 999, "password-123", "new-pass-456")


def test_list_users_join_group(db: Session, configured: None) -> None:
    """账号列表带出用户组名与生效权限。"""
    from app.auth import groups

    account = _insert_user(db, "trader", "", "viewer", portal_user_id=42)
    group = groups.create_group(db, "下载员", ["dist"])
    groups.set_account_group(db, account.id, group.group_id)
    listed = service.list_users(db, search="trad")
    assert len(listed) == 1
    assert listed[0].group_id == group.group_id and listed[0].group_name == "下载员"
    assert listed[0].permissions == ["dist"]


# ---------- 存量库迁移 ----------


def test_legacy_table_migration_adds_columns_and_index(tmp_path: Path) -> None:
    """存量库（无 group_id / portal_user_id / token_version 列）经 _ensure_local_table
    ALTER 补齐后：旧 viewer 无用户组即无查看权限；token_version 缺省 0；唯一索引存在。"""
    import sqlalchemy

    engine = create_engine(f"sqlite:///{tmp_path / 'legacy.db'}")
    with engine.begin() as conn:
        conn.execute(
            sqlalchemy.text(
                """
                CREATE TABLE local_user (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    username VARCHAR NOT NULL,
                    password_hash VARCHAR NOT NULL,
                    role VARCHAR NOT NULL,
                    permissions VARCHAR NOT NULL DEFAULT '["dist"]',
                    created_at DATETIME NOT NULL,
                    updated_at DATETIME NOT NULL,
                    last_login_at DATETIME,
                    CONSTRAINT uq_local_user_username UNIQUE (username)
                )
                """
            )
        )
        conn.execute(
            sqlalchemy.text(
                "INSERT INTO local_user (username, password_hash, role, created_at, updated_at)"
                " VALUES ('old-player', 'x', 'viewer', CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)"
            )
        )
    session = sessionmaker(bind=engine)()
    try:
        service._ensure_local_table(session)
        service._ensure_local_table(session)  # 幂等：第二次不重复 ALTER
        account = service.list_users(session)[0]
        assert account.permissions == []
        assert account.group_id is None and account.portal_user_id is None
        assert session.query(LocalUser).one().token_version == 0
        indexes = {
            row[1]
            for row in session.execute(sqlalchemy.text("PRAGMA index_list(local_user)")).fetchall()
        }
        assert "uq_local_user_portal_user_id" in indexes
        tables = {
            row[0]
            for row in session.execute(
                sqlalchemy.text("SELECT name FROM sqlite_master WHERE type='table'")
            ).fetchall()
        }
        assert "user_group" in tables
    finally:
        session.close()
