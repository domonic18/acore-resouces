"""应用配置：环境变量 / .env 驱动的路径与开关，`settings` 为全局唯一实例。"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """全局配置；相对路径在 `model_post_init` 中统一挂到 project_root 下。"""

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    # 项目根：开发态按本文件位置（backend/app/core/）推导；容器内包路径是
    # /app/app/core，层数不同，必须由环境变量 PROJECT_ROOT 显式指定（见
    # docker/web/Dockerfile），否则会推导到文件系统根，「项目内路径」约束全部失效。
    project_root: Path = Path(__file__).resolve().parents[3]
    data_dir: Path = Path("data")
    workspace_dir: Path = Path("workspace")
    sources_dir: Path = Path("sources")
    assets_dir: Path = Path("workspace/assets")
    patch_jobs_dir: Path = Path("workspace/patch-jobs")
    mpq_output_dir: Path = Path("workspace/mpq")
    reports_dir: Path = Path("workspace/reports")

    db_url: str = ""

    registry_file: Path = Path("data/registry.json")
    resources_dir: Path = Path("data/resources")
    schemas_dir: Path = Path("data/schemas")
    # 退役 DBC 行名单：我们发布过、现已退场的行——合并不并回、行保全守卫豁免。
    dbc_retired_file: Path = Path("data/dbc-retired.yaml")

    # wow-dbc 子模块内的源 DBC 目录（ItemDisplayInfo/SpellIcon 等查询与补丁构建共用）。
    wow_dbc_dir: Path = Path("data/wow-dbc/src/dbc")

    # patch-5 全量内容基线（1 年前自制 MCC 全量内容包，29441 文件：发行方图标
    # 库、历史坐骑资产、Map/CurrencyTypes 等 18 张 DBC）。每次发版在它基础上
    # 打包：整包文件铺进 staging 底层 + 以发行方档案身份并入 DBC 合并链——产物
    # 以同名 patch-zhCN-5.mpq 发布覆盖旧 5，单补丁自足不丢内容。客户端卷加载
    # 逻辑已移除：发行方内容只来自这份自存基线，不扫描 /Volumes 客户端目录。
    patch5_baseline_mpq: Path = Path("workspace/patch5-baseline/patch-zhCN-5.mpq")

    # 构建收尾自动修剪：workspace/mpq 与 reports 只保留最新 N 个未发布批次
    # （更旧的调试批次每份 ~700 MB，不修剪会堆满磁盘）。
    patch_keep_builds: int = 3

    thumbnails_dir: Path = Path("workspace/assets/thumbnails")
    gltf_dir: Path = Path("workspace/assets/gltf")
    logs_dir: Path = Path("workspace/logs")

    acore_sql_updates_dir: Path | None = None
    acore_sql_mounts_subdir: Path = Path("mounts")

    # 仓库内指向 AzerothCore updates 目录的软链接及其坐骑子目录。
    sql_updates_link_dir: Path = Path("data/sql/azerothcore-updates")
    sql_mounts_dir: Path = Path("data/sql/azerothcore-updates/mounts")

    # 测试服部署仓库（提供 acore-update-db.sh 与数据库连接串）。
    acore_deploy_dir: Path = Path("~/Workspace/acore-deploy")
    acore_mysql_container: str = "acore-mysql"
    acore_world_database: str = "acore_world"

    # 容器部署时宿主侧的项目根（如 /Users/xxx/acore-resouces）。
    # 设置后对外展示的磁盘路径由 /app 前缀映射回宿主真实路径，便于复制/前往。
    host_project_root: str = ""

    # 鉴权：本系统自建账号（SQLite user 表 + bcrypt），资源系统是账号中心，
    # 分发站（acore-patch-distro）通过 /api/auth/verify 委托验证。
    # auth_jwt_secret 必须通过 .env 提供，缺失时登录接口返回配置错误提示，
    # 绝不回退到硬编码默认值；auth_bootstrap_admin_password 仅在用户表为空的
    # 首次启动时用于创建初始 admin 账号；auth_delegation_key 为空时 verify
    # 端点整体禁用。
    auth_jwt_secret: str = ""
    auth_jwt_expire_hours: int = 8
    auth_bootstrap_admin_password: str = ""
    auth_delegation_key: str = ""

    # 主站单点登录（SSO）：portal_url / shared_secret / redirect_uri 三项
    # 齐全才启用，缺省整体禁用。portal_url 为主站根地址（如 https://portal.example.com）；
    # shared_secret 与主站 RESOURCES_SSO_SECRET 相同（HS256 断言签名）；
    # redirect_uri 是本系统回调地址（须与主站 RESOURCES_SSO_ORIGIN 白名单匹配）；
    # frontend_url 为回调后前端落点（缺省取 redirect_uri 的协议+主机）。
    auth_sso_portal_url: str = ""
    auth_sso_shared_secret: str = ""
    auth_sso_redirect_uri: str = ""
    auth_sso_frontend_url: str = ""

    # 游戏数据库站根地址（资源页掉落来源 creature / gameobject entry 跳转 /npc/{entry}
    # 与 /object/{entry}）不在此处配置：站点地址属业务配置，不写代码默认值、不走环境变量，
    # 值存 SQLite 的 site_config 表，经 /api/settings/site-config 读写，
    # 随 GET /api/auth/me 与登录响应下发给前端；库内为空 = 前端不出跳转链接。

    def model_post_init(self, __context: Any) -> None:
        """把相对路径解析到 project_root 下，并推导 SQLite 连接串。"""
        root = self.project_root
        self.data_dir = root / "data"
        self.workspace_dir = root / "workspace"
        self.sources_dir = root / "sources"
        self.assets_dir = self.workspace_dir / "assets"
        self.patch_jobs_dir = root / "workspace" / "patch-jobs"
        self.mpq_output_dir = self.workspace_dir / "mpq"
        self.reports_dir = self.workspace_dir / "reports"

        self.db_url = f"sqlite:///{self.workspace_dir / 'data' / 'acore_resource.db'}"

        self.registry_file = self.data_dir / "registry.json"
        self.resources_dir = self.data_dir / "resources"
        self.schemas_dir = self.data_dir / "schemas"
        self.dbc_retired_file = self.data_dir / "dbc-retired.yaml"
        self.wow_dbc_dir = self.data_dir / "wow-dbc" / "src" / "dbc"

        if not self.patch5_baseline_mpq.is_absolute():
            self.patch5_baseline_mpq = root / self.patch5_baseline_mpq

        self.thumbnails_dir = self.assets_dir / "thumbnails"
        self.gltf_dir = self.assets_dir / "gltf"
        self.logs_dir = self.workspace_dir / "logs"

        if self.acore_sql_updates_dir is not None:
            self.acore_sql_updates_dir = root / self.acore_sql_updates_dir

        self.sql_updates_link_dir = self.data_dir / "sql" / "azerothcore-updates"
        self.sql_mounts_dir = self.sql_updates_link_dir / self.acore_sql_mounts_subdir
        self.acore_deploy_dir = self.acore_deploy_dir.expanduser()


settings = Settings()
