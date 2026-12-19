"""lokta 主站 SSO 路由：状态探测、跳转主站授权、回调换发本系统 JWT。

三个端点均为公开端点（浏览器导航无 Bearer 头），安全性由 state（签名 JWT +
HttpOnly nonce Cookie）与主站短时断言（共享密钥 HS256）保证。回调成功把 JWT 放
URL 片段跳前端回调页；失败跳登录页本地表单并带 sso_error 错误码。
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import RedirectResponse
from sqlalchemy.orm import Session

from app.api.deps import get_db
from app.auth import service, sso
from app.schemas.auth import SsoStatusOut

router = APIRouter(prefix="/api/auth/sso", tags=["auth"])

_COOKIE_PATH = "/api/auth/sso"


def _no_store(response: RedirectResponse) -> RedirectResponse:
    response.headers["Cache-Control"] = "no-store"
    return response


@router.get("/status", response_model=SsoStatusOut)
def sso_status() -> SsoStatusOut:
    """前端探测 SSO 是否启用（配置齐全才为 true）。"""
    return SsoStatusOut(enabled=sso.sso_enabled())


@router.get("/login")
def sso_login(next: str = Query("/", alias="next")) -> RedirectResponse:
    """生成 state 并 302 到主站授权页；nonce 写入 HttpOnly Cookie 供回调核对。"""
    config = sso.sso_config()
    if config is None:
        raise HTTPException(status_code=503, detail="SSO 未配置")
    try:
        target, nonce = sso.build_login(config, next)
    except sso.SsoError as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc
    response = RedirectResponse(target, status_code=302)
    response.set_cookie(
        sso.STATE_COOKIE,
        nonce,
        max_age=sso.STATE_TTL_SECONDS,
        httponly=True,
        samesite="lax",
        path=_COOKIE_PATH,
        secure=config.redirect_uri.lower().startswith("https://"),
    )
    return _no_store(response)


@router.get("/callback")
def sso_callback(
    request: Request,
    code: str = "",
    state: str = "",
    db: Session = Depends(get_db),
) -> RedirectResponse:
    """校验 state 与主站断言，找/建本地账号并换发本系统 JWT 后跳前端。"""
    config = sso.sso_config()
    if config is None:
        raise HTTPException(status_code=503, detail="SSO 未配置")
    try:
        next_path = sso.verify_state(state, request.cookies.get(sso.STATE_COOKIE))
        identity = sso.verify_assertion(config, code)
        user = sso.find_or_create_portal_user(db, identity)
        token, _ = service.start_session(db, user)
        response = RedirectResponse(
            sso.callback_redirect(config, token, next_path), status_code=302
        )
    except sso.SsoError as exc:
        response = RedirectResponse(sso.error_redirect(config, exc.code), status_code=302)
    response.delete_cookie(sso.STATE_COOKIE, path=_COOKIE_PATH)
    return _no_store(response)
