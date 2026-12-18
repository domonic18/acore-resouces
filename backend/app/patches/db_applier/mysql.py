"""线上 world 库执行层：部署 ``.env`` 凭据读取、容器内 mysql 调用与导入脚本。

密码经 ``-e MYSQL_PWD``（不带值）由 docker 从当前进程环境透传进容器，不进
argv、不进日志；错误文案也不回显连接串原值。
"""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

from app.core.config import settings
from app.patches.db_applier.errors import DbApplyError

# AC_WORLD_DATABASE_INFO 形如 host;port;user;password;database
CONN_INFO_MIN_PARTS = 5
# updates 表导出的 name \t hash 两列
UPDATES_TABLE_COLUMNS = 2
# 带引号的 .env 值至少要有一对引号
QUOTED_VALUE_MIN_LENGTH = 2

STATE_MODULE = "MODULE"


def _read_env_value(env_path: Path, key: str) -> str:
    """从 .env 文件读取指定键的值（不做 shell 展开）。"""
    if not env_path.is_file():
        raise DbApplyError(f"找不到部署配置文件：{env_path}")
    for raw_line in env_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        name, _, value = line.partition("=")
        if name.strip() != key:
            continue
        value = value.strip()
        if (
            len(value) >= QUOTED_VALUE_MIN_LENGTH
            and value[0] == value[-1]
            and value[0] in ("'", '"')
        ):
            value = value[1:-1]
        return value
    raise DbApplyError(f"{env_path} 中缺少 {key}")


def load_db_credentials() -> tuple[str, str, str]:
    """读取 world 库的用户名、密码与库名。

    Returns:
        (user, password, database)。
    """
    env_path = settings.acore_deploy_dir / ".env"
    conn = _read_env_value(env_path, "AC_WORLD_DATABASE_INFO")
    parts = conn.split(";")
    if len(parts) < CONN_INFO_MIN_PARTS:
        # 错误文案不带原值：连接串含密码
        raise DbApplyError(
            "AC_WORLD_DATABASE_INFO 格式不正确（应为 host;port;user;password;database）"
        )
    _host, _port, user, password, database = parts[:5]
    return user, password, database


def _mysql_invocation(
    user: str, password: str, database: str, *, feed_stdin: bool = False
) -> tuple[list[str], dict[str, str]]:
    """容器内 mysql 客户端的 (argv, env)。

    密码经 ``-e MYSQL_PWD``（不带值）由 docker 从当前进程环境透传进容器——不进
    argv：argv 对同机任何进程可见（ps），等于把密码写在进程列表里。
    """
    argv = [
        "docker",
        "exec",
        *(["-i"] if feed_stdin else []),
        "-e",
        "MYSQL_PWD",
        settings.acore_mysql_container,
        "mysql",
        "--default-character-set=utf8mb4",
        "-u",
        user,
        database,
    ]
    return argv, {**os.environ, "MYSQL_PWD": password}


def run_mysql(sql: str) -> str:
    """在 MySQL 容器内执行一条 SQL 并返回输出。

    Args:
        sql: 待执行的 SQL（可含多条语句，以分号分隔）。

    Returns:
        mysql 客户端的标准输出。

    Raises:
        DbApplyError: 容器不存在或 SQL 执行失败。
    """
    user, password, database = load_db_credentials()
    argv, env = _mysql_invocation(user, password, database)
    result = subprocess.run(
        [*argv, "-N", "-B", "-e", sql],
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode != 0:
        raise DbApplyError(f"MySQL 执行失败：{result.stderr.strip() or result.stdout.strip()}")
    return result.stdout


def run_mysql_file(path: Path) -> str:
    """把 SQL 文件经 stdin 喂给容器内 mysql 执行（直连导入，不登记账本）。

    Args:
        path: SQL 文件路径。

    Returns:
        mysql 客户端的标准输出。

    Raises:
        DbApplyError: 容器不存在或 SQL 执行失败。
    """
    user, password, database = load_db_credentials()
    argv, env = _mysql_invocation(user, password, database, feed_stdin=True)
    with path.open("rb") as source:
        result = subprocess.run(
            argv,
            env=env,
            stdin=source,
            capture_output=True,
            text=True,
            check=False,
        )
    if result.returncode != 0:
        raise DbApplyError(
            f"MySQL 导入 {path.name} 失败：{result.stderr.strip() or result.stdout.strip()}"
        )
    return result.stdout


def fetch_applied_updates() -> dict[str, str]:
    """读取线上 ``updates`` 表。

    Returns:
        {文件名: 记录的哈希}。
    """
    output = run_mysql("SELECT `name`, `hash` FROM `updates`;")
    applied: dict[str, str] = {}
    for line in output.splitlines():
        parts = line.split("\t")
        if len(parts) >= UPDATES_TABLE_COLUMNS and parts[0]:
            applied[parts[0]] = parts[1]
    return applied


def record_applied(name: str, content_hash: str) -> None:
    """把已导入的文件登记进 ``updates`` 表。

    登记的内容与 AzerothCore UpdateFetcher 写入的格式一致，使自动更新器不会
    在下次运行时重复重放同一个文件。

    Args:
        name: SQL 文件名。
        content_hash: 文件内容的 SHA1（大写十六进制）。
    """
    safe_name = name.replace("\\", "\\\\").replace("'", "''")
    safe_hash = content_hash.replace("\\", "\\\\").replace("'", "''")
    run_mysql(
        "REPLACE INTO `updates` (`name`, `hash`, `state`, `speed`) VALUES "
        f"('{safe_name}', '{safe_hash}', '{STATE_MODULE}', 0);"
    )


def import_sql_file(path: Path) -> str:
    """通过 acore-update-db.sh 把单个 SQL 文件导入 world 库。

    Args:
        path: SQL 文件路径。

    Returns:
        导入脚本的标准输出。

    Raises:
        DbApplyError: 脚本不存在或导入失败。
    """
    script = settings.acore_deploy_dir / "scripts" / "acore-update-db.sh"
    if not script.is_file():
        raise DbApplyError(f"找不到导入脚本：{script}")
    result = subprocess.run(
        [
            str(script),
            "--sql-file",
            str(path),
            "--database",
            settings.acore_world_database,
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode != 0:
        raise DbApplyError(f"导入失败：{result.stderr.strip() or result.stdout.strip()}")
    return result.stdout
