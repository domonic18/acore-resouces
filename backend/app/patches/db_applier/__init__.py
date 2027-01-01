"""坐骑 SQL 的线上数据库导入。

把「仓库里的 SQL 文件 → 测试服 acore_world 库」这一步封装起来，避免每次都手拼
docker exec mysql 命令，也避免把账号密码写进脚本或日志。

判定「是否已导入」的依据是 ``acore_world.updates`` 表：AzerothCore 的
UpdateFetcher 以**文件名**为主键、以**文件内容的 SHA1** 判断是否需要重放。
因此本包的状态分为三种：

- ``pending``：表里没有这个文件名 → 还没导入过；
- ``changed``：表里有，但哈希与当前文件不一致 → 文件被改过，需要重放；
- ``applied``：表里有且哈希一致 → 已是最新。

导入动作本身委托给 acore-deploy 仓库的 ``acore-update-db.sh``（与
docs/arch/03Agent交互架构.md 的约定一致），导入成功后把文件登记进 ``updates``
表，保持与 AzerothCore 自动更新器的状态一致，避免下次 dbimport 重复重放。

调试构建（docs/arch/06）的 SQL 只落任务目录 ``workspace/patch-jobs/<job>/sql/``，
实机调试前经 ``apply_job_sql`` 直连导入测试库：不经过导入脚本、不登记
``updates``（账本按 basename 记模块文件，登记了会搅乱正式导入的状态）；
``revert`` 只跑文件里的 DELETE 与 lootid 回填的还原 UPDATE、按文件倒序。
"""

from __future__ import annotations

from app.patches.db_applier.errors import DbApplyError
from app.patches.db_applier.job_apply import (
    JobApplyReport,
    apply_job_sql,
    collect_job_sql_files,
    extract_revert_statements,
)
from app.patches.db_applier.module_apply import (
    STATUS_APPLIED,
    STATUS_CHANGED,
    STATUS_PENDING,
    DbApplyReport,
    SqlFileState,
    apply_sql_files,
    classify_files,
    collect_sql_files,
    file_hash,
)
from app.patches.db_applier.mysql import (
    fetch_applied_updates,
    import_sql_file,
    load_db_credentials,
    record_applied,
    run_mysql,
    run_mysql_file,
)

__all__ = [
    "STATUS_APPLIED",
    "STATUS_CHANGED",
    "STATUS_PENDING",
    "DbApplyError",
    "DbApplyReport",
    "JobApplyReport",
    "SqlFileState",
    "apply_job_sql",
    "apply_sql_files",
    "classify_files",
    "collect_job_sql_files",
    "collect_sql_files",
    "extract_revert_statements",
    "fetch_applied_updates",
    "file_hash",
    "import_sql_file",
    "load_db_credentials",
    "record_applied",
    "run_mysql",
    "run_mysql_file",
]
