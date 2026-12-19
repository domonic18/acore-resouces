"""FastAPI 应用入口：挂载鉴权/CORS 中间件、各 API 路由与容器部署用的 SPA 静态回退。"""

from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse

from app.api import (
    auth,
    auth_groups,
    auth_sso,
    dbc,
    dist,
    files,
    mpq,
    patches,
    preview,
    resources,
    settings,
    system,
    wowhead,
)
from app.auth.security import AuthMiddleware
from app.schemas.system import HealthOut

app = FastAPI(title="acore-resouces API", version="0.1.0")

# 鉴权中间件先 add（位于 CORS 内层）：CORS 保持最外层处理预检，
# 401/403 响应也能带上跨域头；中间件仅拦 /api/*，静态资源与 /health 放行。
app.add_middleware(AuthMiddleware)

# 本地开发调试：允许任意 localhost 端口的跨域请求
app.add_middleware(
    CORSMiddleware,
    allow_origin_regex=r"^http://localhost:\d+$",
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth.router)
app.include_router(auth_groups.router)
app.include_router(auth_sso.router)
app.include_router(dist.router)
app.include_router(resources.router)
app.include_router(dbc.router)
app.include_router(mpq.router)
app.include_router(preview.router)
app.include_router(files.router)
app.include_router(patches.router)
app.include_router(settings.router)
app.include_router(system.router)
app.include_router(wowhead.router)


@app.get("/health")
def health() -> HealthOut:
    """存活探针（不经鉴权，桌面端/容器用它确认后端身份）。"""
    return HealthOut(status="ok")


# 生产/容器部署：挂载前端构建产物，并支持 SPA 路由回退
_STATIC_DIR = Path(__file__).resolve().parent / "static"


def _static_cache_headers(relative: str) -> dict[str, str]:
    """静态出口缓存策略：带哈希的 assets 长缓存，index.html 每次协商。

    否则浏览器按 Last-Modified 启发式长缓存 index.html，发版后仍加载旧版
    JS/CSS（手机端曾出现旧桌面布局缓存不更新的问题）。
    """
    if relative.startswith("assets/"):
        return {"Cache-Control": "public, max-age=31536000, immutable"}
    return {"Cache-Control": "no-cache"}


def _register_spa_route(app: FastAPI, static_root: Path) -> None:
    """注册 SPA 回退路由：静态目录内的文件原样返回，其余回退 index.html。

    该路由不经鉴权中间件，目标路径必须 resolve 后仍在静态目录内：`..` 段及其
    百分号编码变体一律回退 index.html，防止借此读取容器内任意文件。
    """
    static_root = static_root.resolve()

    # SPA 回退不是 API 契约，且只在容器内存在静态目录时注册：
    # 不入 OpenAPI schema 才能保证本机与 CI 导出一致
    @app.get("/{full_path:path}", include_in_schema=False)
    def serve_spa(full_path: str) -> FileResponse:
        """优先返回静态目录内的文件，否则回退到 index.html。"""
        target = (static_root / full_path).resolve()
        if target != static_root and target.is_relative_to(static_root) and target.is_file():
            relative = target.relative_to(static_root).as_posix()
            return FileResponse(target, headers=_static_cache_headers(relative))
        return FileResponse(static_root / "index.html", headers=_static_cache_headers("index.html"))


if _STATIC_DIR.is_dir():
    _register_spa_route(app, _STATIC_DIR)
