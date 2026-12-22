"""AuthMiddleware 规则测试：放行清单、401/403、写操作豁免、令牌生命周期。"""

from __future__ import annotations

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.auth import security
from app.auth.security import AuthMiddleware, create_token
from app.core.config import settings

# 测试账号 id：1 = admin，2 = viewer
ADMIN_ID = 1
VIEWER_ID = 2


@pytest.fixture(autouse=True)
def accounts(monkeypatch: pytest.MonkeyPatch) -> dict[int, tuple[str, int, frozenset[str]]]:
    """中间件每请求回查的账号状态 {account_id: (角色, token_version, 生效权限)}；
    缺 id = 账号已删。

    单元测试不碰真实 SQLite，固定应答；用例可改字典模拟改角色/吊销/删号/调权限。
    """
    state: dict[int, tuple[str, int, frozenset[str]]] = {
        ADMIN_ID: ("admin", 0, frozenset()),
        VIEWER_ID: ("viewer", 0, frozenset()),
    }
    monkeypatch.setattr(security, "load_account_state", state.get)
    return state


@pytest.fixture
def secret(monkeypatch: pytest.MonkeyPatch) -> str:
    value = "unit-test-secret-0123456789abcdef-32bytes!"
    monkeypatch.setattr(settings, "auth_jwt_secret", value)
    return value


@pytest.fixture
def client(secret: str) -> TestClient:
    """挂了 AuthMiddleware 的最小应用，路由只回显方法。"""
    app = FastAPI()
    app.add_middleware(AuthMiddleware)

    @app.get("/api/demo")
    @app.post("/api/demo")
    @app.put("/api/demo")
    @app.delete("/api/demo")
    def demo() -> dict[str, str]:
        return {"ok": "yes"}

    @app.get("/api/dist/tree")
    def dist_tree() -> dict[str, str]:
        return {"ok": "tree"}

    @app.get("/api/dist/download/{path:path}")
    def dist_download(path: str) -> dict[str, str]:
        return {"ok": path}

    @app.get("/api/resources/{resource_type}")
    def list_resources(resource_type: str) -> dict[str, str]:
        return {"ok": resource_type}

    @app.get("/api/resources/{resource_type}/{resource_id}/relationships")
    def resource_relationships(resource_type: str, resource_id: int) -> dict[str, str]:
        return {"ok": f"{resource_type}/{resource_id}"}

    @app.get("/api/preview/icon/{icon_name}")
    def preview_icon(icon_name: str) -> dict[str, str]:
        return {"ok": icon_name}

    @app.get("/api/preview/blp/{path:path}")
    def preview_blp(path: str) -> dict[str, str]:
        return {"ok": path}

    @app.get("/api/files/artifact/{path:path}")
    def artifact(path: str) -> dict[str, str]:
        return {"ok": path}

    @app.post("/api/auth/login")
    def login() -> dict[str, str]:
        return {"ok": "login"}

    @app.post("/api/auth/verify")
    def verify() -> dict[str, str]:
        return {"ok": "verify"}

    @app.get("/api/auth/sso/status")
    def sso_status() -> dict[str, str]:
        return {"ok": "status"}

    @app.get("/api/auth/sso/login")
    def sso_login() -> dict[str, str]:
        return {"ok": "login"}

    @app.get("/api/auth/sso/callback")
    def sso_callback() -> dict[str, str]:
        return {"ok": "callback"}

    @app.post("/api/wowhead/search")
    def wowhead_search() -> dict[str, str]:
        return {"ok": "search"}

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/assets/app.js")
    def asset() -> dict[str, str]:
        return {"ok": "asset"}

    return TestClient(app, raise_server_exceptions=False)


def _token(
    secret: str,
    role: str = "viewer",
    perms: frozenset[str] = frozenset(),
    token_version: int = 0,
) -> str:
    account_id = ADMIN_ID if role == "admin" else VIEWER_ID
    return create_token(account_id, "tester", role, perms, token_version)


def _auth(secret: str, role: str = "viewer", perms: frozenset[str] = frozenset()) -> dict[str, str]:
    return {"Authorization": f"Bearer {_token(secret, role, perms)}"}


def _perms(*codes: str) -> frozenset[str]:
    return frozenset(codes)


def test_health_and_static_bypass_auth(client: TestClient) -> None:
    assert client.get("/health").status_code == 200
    assert client.get("/assets/app.js").status_code == 200


def test_login_endpoint_is_public(client: TestClient) -> None:
    assert client.post("/api/auth/login").status_code == 200


def test_verify_endpoint_is_public(client: TestClient) -> None:
    """分发站委托验证公开放行，密钥校验由路由内部完成。"""
    assert client.post("/api/auth/verify").status_code == 200


def test_sso_endpoints_are_public(client: TestClient) -> None:
    """SSO 探测/跳转/回调是浏览器导航，不需要 Bearer（内部自校验 state/断言）。"""
    assert client.get("/api/auth/sso/status").status_code == 200
    assert client.get("/api/auth/sso/login").status_code == 200
    assert client.get("/api/auth/sso/callback").status_code == 200


def test_options_prefetch_passes(client: TestClient) -> None:
    assert client.options("/api/demo").status_code in (200, 405)


def test_missing_token_rejected(client: TestClient) -> None:
    assert client.get("/api/demo").status_code == 401


def test_bad_token_rejected(client: TestClient) -> None:
    assert client.get("/api/demo", headers={"Authorization": "Bearer not-a-jwt"}).status_code == 401


def test_viewer_write_rule_inside_allowed_prefix(
    client: TestClient, secret: str, accounts: dict[int, tuple[str, int, frozenset[str]]]
) -> None:
    """viewer 在权限放行的前缀内仍受写规则约束：GET 可用，非 GET 拒绝（写规则先于路由）。"""
    accounts[VIEWER_ID] = ("viewer", 0, _perms("dist"))
    headers = _auth(secret, perms=_perms("dist"))
    assert client.get("/api/dist/tree", headers=headers).status_code == 200
    assert client.post("/api/dist/tree", headers=headers).status_code == 403
    assert client.delete("/api/dist/batches/20261123_040000", headers=headers).status_code == 403


def test_admin_can_write(client: TestClient, secret: str) -> None:
    for method in ("post", "put", "delete"):
        resp = client.request(method, "/api/demo", headers=_auth(secret, "admin"))
        assert resp.status_code == 200, method


def test_write_exempt_lets_viewer_change_own_password(client: TestClient, secret: str) -> None:
    """改自己密码豁免写规则（PUT /api/auth/me/password，最小 app 未定义路由）。"""
    assert client.put("/api/auth/me/password", headers=_auth(secret)).status_code == 404


def test_viewer_without_perm_locked_out(client: TestClient, secret: str) -> None:
    """无任何权限的 viewer：仅 /api/auth* 自助可用，其余一律 403。"""
    assert client.get("/api/auth/me", headers=_auth(secret)).status_code == 404
    resp = client.get("/api/dist/tree", headers=_auth(secret))
    assert resp.status_code == 403
    assert "权限不足" in resp.json()["detail"]
    assert client.get("/api/resources/mount", headers=_auth(secret)).status_code == 403


def test_viewer_with_dist_perm(
    client: TestClient, secret: str, accounts: dict[int, tuple[str, int, frozenset[str]]]
) -> None:
    """dist 权限：补丁下载端点可用，资源端点仍 403。"""
    accounts[VIEWER_ID] = ("viewer", 0, _perms("dist"))
    headers = _auth(secret, perms=_perms("dist"))
    assert client.get("/api/dist/tree", headers=headers).status_code == 200
    assert client.get("/api/resources/mount", headers=headers).status_code == 403
    assert client.get("/api/preview/icon/inv_check", headers=headers).status_code == 403


def test_viewer_with_mount_perm_only(
    client: TestClient, secret: str, accounts: dict[int, tuple[str, int, frozenset[str]]]
) -> None:
    """mount 权限：坐骑资源与预览可用，宠物/补丁下载不可用。"""
    accounts[VIEWER_ID] = ("viewer", 0, _perms("mount"))
    headers = _auth(secret, perms=_perms("mount"))
    assert client.get("/api/resources/mount", headers=headers).status_code == 200
    assert client.get("/api/resources/mount/42/relationships", headers=headers).status_code == 200
    assert client.get("/api/preview/icon/inv_check", headers=headers).status_code == 200
    assert client.get("/api/resources/pet", headers=headers).status_code == 403
    assert client.get("/api/dist/tree", headers=headers).status_code == 403
    assert client.get("/api/demo", headers=headers).status_code == 403


def test_viewer_with_all_resource_perms_sees_types(
    client: TestClient, secret: str, accounts: dict[int, tuple[str, int, frozenset[str]]]
) -> None:
    """五类型权限齐备：mount/pet/npc/costume/item 全通。"""
    accounts[VIEWER_ID] = ("viewer", 0, _perms("mount", "pet", "npc", "costume", "item"))
    headers = _auth(secret, perms=_perms("mount", "pet", "npc", "costume", "item"))
    for code in ("mount", "pet", "npc", "costume", "item"):
        assert client.get(f"/api/resources/{code}", headers=headers).status_code == 200, code


def test_viewer_with_costume_perm_only(
    client: TestClient, secret: str, accounts: dict[int, tuple[str, int, frozenset[str]]]
) -> None:
    """costume 权限：变装资源与预览可用，坐骑 / 下载不可用。"""
    accounts[VIEWER_ID] = ("viewer", 0, _perms("costume"))
    headers = _auth(secret, perms=_perms("costume"))
    assert client.get("/api/resources/costume", headers=headers).status_code == 200
    assert client.get("/api/resources/costume/1/relationships", headers=headers).status_code == 200
    assert client.get("/api/preview/icon/inv_check", headers=headers).status_code == 200
    assert client.get("/api/resources/mount", headers=headers).status_code == 403
    assert client.get("/api/dist/tree", headers=headers).status_code == 403


def test_viewer_with_item_perm_only(
    client: TestClient, secret: str, accounts: dict[int, tuple[str, int, frozenset[str]]]
) -> None:
    """item 权限：物品资源与预览可用，变装 / 下载不可用。"""
    accounts[VIEWER_ID] = ("viewer", 0, _perms("item"))
    headers = _auth(secret, perms=_perms("item"))
    assert client.get("/api/resources/item", headers=headers).status_code == 200
    assert client.get("/api/resources/item/1/relationships", headers=headers).status_code == 200
    assert client.get("/api/preview/icon/inv_check", headers=headers).status_code == 200
    assert client.get("/api/resources/costume", headers=headers).status_code == 403
    assert client.get("/api/dist/tree", headers=headers).status_code == 403


def test_permissions_resolved_live_from_account_state(
    client: TestClient, secret: str, accounts: dict[int, tuple[str, int, frozenset[str]]]
) -> None:
    """权限按请求实时解析：令牌里的 perms 不生效，账号库用户组权限变动立即生效。"""
    headers = _auth(secret, "viewer", _perms("dist"))
    assert client.get("/api/dist/tree", headers=headers).status_code == 403
    accounts[VIEWER_ID] = ("viewer", 0, _perms("dist"))
    assert client.get("/api/dist/tree", headers=headers).status_code == 200
    accounts[VIEWER_ID] = ("viewer", 0, frozenset())
    assert client.get("/api/dist/tree", headers=headers).status_code == 403


def test_admin_access_everywhere(client: TestClient, secret: str) -> None:
    """admin 不受权限路由限制。"""
    assert client.get("/api/dist/tree", headers=_auth(secret, "admin")).status_code == 200
    assert client.get("/api/demo", headers=_auth(secret, "admin")).status_code == 200
    assert client.get("/api/resources/pet", headers=_auth(secret, "admin")).status_code == 200


def test_query_param_token_fallback(
    client: TestClient, secret: str, accounts: dict[int, tuple[str, int, frozenset[str]]]
) -> None:
    """浏览器 <a href> 下载带不了 Header，?token= 兜底鉴权。"""
    accounts[VIEWER_ID] = ("viewer", 0, _perms("dist"))
    token = _token(secret, "viewer", _perms("dist"))
    assert (
        client.get(f"/api/dist/download/20261123_040000/patch-zhCN-6.mpq?token={token}").status_code
        == 200
    )
    assert client.get("/api/dist/download/x.mpq", params={"token": "not-a-jwt"}).status_code == 401


def test_header_token_takes_precedence_over_query(client: TestClient, secret: str) -> None:
    """Authorization 头优先于 ?token=：坏查询参数不干扰合法头。"""
    headers = _auth(secret, "admin")
    resp = client.get("/api/demo?token=garbage", headers=headers)
    assert resp.status_code == 200


# ---------- ?token= 兜底范围 ----------


def test_query_token_ignored_outside_download_prefixes(client: TestClient, secret: str) -> None:
    """普通接口不认 ?token=（避免令牌经日志/Referer 扩散），只认请求头。"""
    token = _token(secret, "admin")
    assert client.get("/api/demo", params={"token": token}).status_code == 401


def test_query_token_accepted_on_preview_and_artifact_routes(
    client: TestClient, secret: str, accounts: dict[int, tuple[str, int, frozenset[str]]]
) -> None:
    """图片/下载路由（浏览器 <img>/<a> 带不了 Header）接受 ?token=。"""
    accounts[VIEWER_ID] = ("viewer", 0, _perms("mount"))
    token = _token(secret, perms=_perms("mount"))
    assert client.get("/api/preview/blp/x.blp", params={"token": token}).status_code == 200
    admin_token = _token(secret, "admin")
    assert (
        client.get(
            "/api/files/artifact/workspace/a.json", params={"token": admin_token}
        ).status_code
        == 200
    )


# ---------- 令牌生命周期 ----------


def test_expired_token_rejected(
    client: TestClient, secret: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """exp 过期即 401，提示重新登录。"""
    monkeypatch.setattr(settings, "auth_jwt_expire_hours", -1)
    resp = client.get("/api/demo", headers=_auth(secret, "admin"))
    assert resp.status_code == 401
    assert "过期" in resp.json()["detail"]


def test_token_without_expiry_claim_rejected(client: TestClient, secret: str) -> None:
    """无 exp 的旧式令牌（曾有签名不过期的实现）一律拒绝。"""
    import jwt

    legacy = jwt.encode(
        {"sub": str(ADMIN_ID), "username": "tester", "role": "admin"}, secret, algorithm="HS256"
    )
    resp = client.get("/api/demo", headers={"Authorization": f"Bearer {legacy}"})
    assert resp.status_code == 401


def test_token_version_mismatch_rejected(
    client: TestClient, secret: str, accounts: dict[int, tuple[str, int, frozenset[str]]]
) -> None:
    """登出/改密/改权限后 token_version 递增，旧令牌立即 401。"""
    headers = _auth(secret, "admin")
    assert client.get("/api/demo", headers=headers).status_code == 200
    accounts[ADMIN_ID] = ("admin", 1, frozenset())
    resp = client.get("/api/demo", headers=headers)
    assert resp.status_code == 401
    assert "失效" in resp.json()["detail"]
    # 新版本令牌照常可用
    fresh = {"Authorization": f"Bearer {_token(secret, 'admin', token_version=1)}"}
    assert client.get("/api/demo", headers=fresh).status_code == 200


def test_role_change_rejects_old_token(
    client: TestClient, secret: str, accounts: dict[int, tuple[str, int, frozenset[str]]]
) -> None:
    """账号角色与令牌声明不一致即 401，不能用降权前的 admin 令牌继续写。"""
    headers = _auth(secret, "admin")
    accounts[ADMIN_ID] = ("viewer", 1, frozenset())
    assert client.post("/api/demo", headers=headers).status_code == 401


def test_deleted_account_rejects_token(
    client: TestClient, secret: str, accounts: dict[int, tuple[str, int, frozenset[str]]]
) -> None:
    """账号已删（回查无此 id）→ 401。"""
    headers = _auth(secret, "admin")
    accounts.pop(ADMIN_ID)
    assert client.get("/api/demo", headers=headers).status_code == 401


def test_account_db_unavailable_rejects_token(
    client: TestClient, secret: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """账号库不可用时 fail-closed：无法核对状态就不放行。"""
    monkeypatch.setattr(security, "load_account_state", lambda account_id: None)
    assert client.get("/api/demo", headers=_auth(secret, "admin")).status_code == 401


def test_logout_exempt_for_viewer(client: TestClient, secret: str) -> None:
    """登出是本人自助操作，viewer 可 POST（最小 app 未定义路由，落到 404 即未被 403 拦）。"""
    resp = client.post("/api/auth/logout", headers=_auth(secret))
    assert resp.status_code == 404
