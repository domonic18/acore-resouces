"""坐骑 SQL 数据库导入单元测试。"""

from __future__ import annotations

import hashlib
from pathlib import Path

import pytest

from app.core.config import settings
from app.patches import db_applier as applier
from app.patches import sql_parsing
from app.patches.db_applier import job_apply, module_apply, mysql


def test_collect_sql_files_filters_by_mount_id(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    mounts = tmp_path / "mounts"
    (mounts / "0001_demo").mkdir(parents=True)
    (mounts / "0001_demo" / "0001_mount_add.sql").write_text("SELECT 1;")
    (mounts / "0002_other").mkdir()
    (mounts / "0002_other" / "0002_mount_add.sql").write_text("SELECT 1;")
    monkeypatch.setattr(settings, "sql_mounts_dir", mounts)

    assert [p.name for p in applier.collect_sql_files()] == [
        "0001_mount_add.sql",
        "0002_mount_add.sql",
    ]
    assert [p.name for p in applier.collect_sql_files(mount_id=2)] == ["0002_mount_add.sql"]


def test_collect_sql_files_returns_empty_when_dir_missing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "sql_mounts_dir", tmp_path / "missing")
    assert applier.collect_sql_files() == []


def test_file_hash_matches_uppercase_sha1(tmp_path: Path) -> None:
    path = tmp_path / "a.sql"
    path.write_bytes(b"SELECT 1;")
    expected = hashlib.sha1(b"SELECT 1;").hexdigest().upper()
    assert applier.file_hash(path) == expected


def test_classify_files_detects_statuses(tmp_path: Path) -> None:
    pending = tmp_path / "0001_pending.sql"
    pending.write_bytes(b"a")
    changed = tmp_path / "0002_changed.sql"
    changed.write_bytes(b"b")
    same = tmp_path / "0003_same.sql"
    same.write_bytes(b"c")

    applied = {
        "0002_changed.sql": "DIFFERENT",
        "0003_same.sql": applier.file_hash(same),
    }
    states = applier.classify_files([pending, changed, same], applied)

    assert [state.status for state in states] == [
        applier.STATUS_PENDING,
        applier.STATUS_CHANGED,
        applier.STATUS_APPLIED,
    ]
    assert states[0].needs_import and states[1].needs_import
    assert not states[2].needs_import


def test_read_env_value_parses_quotes(tmp_path: Path) -> None:
    env = tmp_path / ".env"
    env.write_text('# 注释\nFOO="bar"\nBAZ=qux\n', encoding="utf-8")
    assert mysql._read_env_value(env, "FOO") == "bar"
    assert mysql._read_env_value(env, "BAZ") == "qux"
    with pytest.raises(applier.DbApplyError):
        mysql._read_env_value(env, "MISSING")


def test_load_db_credentials_parses_connection_string(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    env = tmp_path / ".env"
    env.write_text(
        "AC_WORLD_DATABASE_INFO=host.docker.internal;3306;acore_test;secret;acore_world\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(settings, "acore_deploy_dir", tmp_path)

    assert applier.load_db_credentials() == ("acore_test", "secret", "acore_world")


def test_record_applied_escapes_quotes(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    statements: list[str] = []
    monkeypatch.setattr(mysql, "run_mysql", lambda sql: statements.append(sql) or "")

    applier.record_applied("0001_o'brien.sql", "ABC123")

    assert statements[0] == (
        "REPLACE INTO `updates` (`name`, `hash`, `state`, `speed`) VALUES "
        "('0001_o''brien.sql', 'ABC123', 'MODULE', 0);"
    )


def test_apply_sql_files_dry_run_does_not_import(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    sql = tmp_path / "0001_demo.sql"
    sql.write_bytes(b"a")
    monkeypatch.setattr(module_apply, "fetch_applied_updates", dict)

    def _fail_import(path: Path) -> str:
        raise AssertionError("dry-run 不应触发导入")

    monkeypatch.setattr(module_apply, "import_sql_file", _fail_import)

    report = applier.apply_sql_files([sql], dry_run=True)

    assert len(report.pending) == 1
    assert report.imported == []


# ------------------------------------------------------------ 调试任务 SQL 直连导入

_ADD_SQL = (
    "-- header\n"
    "DELETE FROM `creature_template` WHERE `entry` = 914001;\n"
    "INSERT INTO `creature_template` (`entry`, `name`)\n"
    "VALUES (914001, '测试坐骑, 有逗号');\n"
    "\n"
    "DELETE FROM `item_template` WHERE `entry` = 91001;\n"
    "INSERT INTO `item_template` (`entry`, `name`)\n"
    "VALUES (91001, '缰绳 ''test''');\n"
)
_LOOT_SQL = (
    "DELETE FROM `creature_loot_template` WHERE `Item` = 91001;\n"
    "DELETE FROM `gameobject_loot_template` WHERE `Item` = 91001;\n"
    "DELETE FROM `item_loot_template` WHERE `Item` = 91001;\n"
    "INSERT INTO `creature_loot_template` (`Entry`, `Item`, `Chance`)\n"
    "VALUES (914001, 91001, 100);\n"
)


def _job_sql_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, *, add: str = _ADD_SQL) -> Path:
    jobs = tmp_path / "patch-jobs"
    monkeypatch.setattr(settings, "patch_jobs_dir", jobs)
    sql_dir = jobs / "mount_0001" / "sql"
    sql_dir.mkdir(parents=True)
    (sql_dir / "0001_mount_add.sql").write_text(add, encoding="utf-8")
    (sql_dir / "0001_mount_loot.sql").write_text(_LOOT_SQL, encoding="utf-8")
    return sql_dir


def test_collect_job_sql_files_sorted_and_validated(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    sql_dir = _job_sql_dir(tmp_path, monkeypatch)

    files = applier.collect_job_sql_files("mount_0001")

    assert [p.name for p in files] == ["0001_mount_add.sql", "0001_mount_loot.sql"]
    assert all(p.parent == sql_dir for p in files)
    assert applier.collect_job_sql_files("mount_0002") == []
    for bad in ("../mount_0001", "mount_1", "Mount_0001", ""):
        with pytest.raises(applier.DbApplyError, match="非法任务 ID"):
            applier.collect_job_sql_files(bad)


def test_extract_revert_statements_skips_inserts_and_comments(tmp_path: Path) -> None:
    sql = tmp_path / "a.sql"
    sql.write_text(_ADD_SQL, encoding="utf-8")

    assert applier.extract_revert_statements(sql) == [
        "DELETE FROM `creature_template` WHERE `entry` = 914001;",
        "DELETE FROM `item_template` WHERE `entry` = 91001;",
    ]


def test_extract_revert_statements_restores_lootid_backfill(tmp_path: Path) -> None:
    """loot 文件含 lootid 回填：回滚语句 = DELETE + 还原 UPDATE（导入语句本身不跑）。"""
    sql = tmp_path / "0001_mount_loot.sql"
    sql.write_text(
        _LOOT_SQL + "-- 尸体掉落开关\n" + sql_parsing.render_lootid_backfill(1853) + "\n",
        encoding="utf-8",
    )

    statements = applier.extract_revert_statements(sql)

    assert statements[:3] == [
        "DELETE FROM `creature_loot_template` WHERE `Item` = 91001;",
        "DELETE FROM `gameobject_loot_template` WHERE `Item` = 91001;",
        "DELETE FROM `item_loot_template` WHERE `Item` = 91001;",
    ]
    assert statements[3:] == [
        "UPDATE `creature_template` SET `lootid` = 0 WHERE `entry` = 1853 AND `lootid` = 1853;"
    ]


def test_run_mysql_file_feeds_stdin_without_ledger(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """直连导入：文件经 stdin 喂 docker exec -i mysql，不登记 updates 账本。"""
    sql = tmp_path / "a.sql"
    sql.write_text("SELECT 1;", encoding="utf-8")
    monkeypatch.setattr(
        mysql, "load_db_credentials", lambda: ("acore_test", "secret", "acore_world")
    )
    captured: dict[str, object] = {}

    class _Proc:
        returncode = 0
        stdout = ""
        stderr = ""

    def _fake_run(args: list[str], **kwargs: object) -> _Proc:
        captured["args"] = args
        captured["env"] = kwargs["env"]
        stdin = kwargs["stdin"]
        assert hasattr(stdin, "read")
        captured["stdin"] = stdin.read()  # type: ignore[attr-defined]
        return _Proc()

    monkeypatch.setattr(mysql.subprocess, "run", _fake_run)
    ledgers: list[str] = []
    monkeypatch.setattr(mysql, "record_applied", lambda *a: ledgers.append(str(a)))

    applier.run_mysql_file(sql)

    args = captured["args"]
    assert args[:5] == ["docker", "exec", "-i", "-e", "MYSQL_PWD"]
    assert "--default-character-set=utf8mb4" in args
    assert args[-3:] == ["-u", "acore_test", "acore_world"]
    assert b"SELECT 1;" in captured["stdin"]  # type: ignore[operator,arg-type]
    assert ledgers == []


def test_mysql_password_travels_via_env_not_argv(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """密码只经环境透传（docker exec -e MYSQL_PWD 不带值），argv 里不出现明文。"""
    monkeypatch.setattr(
        mysql, "load_db_credentials", lambda: ("acore_test", "s3cret", "acore_world")
    )
    monkeypatch.setenv("PATH", "/usr/bin:/bin")
    captured: dict[str, object] = {}

    class _Proc:
        returncode = 0
        stdout = ""
        stderr = ""

    def _fake_run(args: list[str], **kwargs: object) -> _Proc:
        captured["args"] = args
        captured["env"] = kwargs["env"]
        return _Proc()

    monkeypatch.setattr(mysql.subprocess, "run", _fake_run)

    applier.run_mysql("SELECT 1;")

    args = captured["args"]
    assert "s3cret" not in " ".join(args)  # type: ignore[arg-type]
    env = captured["env"]
    assert env["MYSQL_PWD"] == "s3cret"  # type: ignore[index]
    assert env["PATH"] == "/usr/bin:/bin"  # type: ignore[index]
    assert args[-4:] == ["-N", "-B", "-e", "SELECT 1;"]  # type: ignore[index]


def test_load_db_credentials_error_omits_connection_string(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """连接串格式错误时的报错不回显原值（含密码）。"""
    env = tmp_path / ".env"
    env.write_text("AC_WORLD_DATABASE_INFO=broken;secret\n", encoding="utf-8")
    monkeypatch.setattr(settings, "acore_deploy_dir", tmp_path)
    with pytest.raises(applier.DbApplyError) as exc_info:
        applier.load_db_credentials()
    assert "secret" not in str(exc_info.value)


def test_run_mysql_file_raises_on_failure(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    sql = tmp_path / "a.sql"
    sql.write_text("SELECT 1;", encoding="utf-8")
    monkeypatch.setattr(mysql, "load_db_credentials", lambda: ("u", "p", "d"))

    class _Proc:
        returncode = 1
        stdout = ""
        stderr = "ERROR 1064: syntax"

    monkeypatch.setattr(mysql.subprocess, "run", lambda *a, **k: _Proc())

    with pytest.raises(applier.DbApplyError, match=r"a.sql 失败.*ERROR 1064"):
        applier.run_mysql_file(sql)


def test_apply_job_sql_import_dry_run_lists_files(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _job_sql_dir(tmp_path, monkeypatch)

    def _fail(path: Path) -> str:
        raise AssertionError("dry-run 不应触发导入")

    monkeypatch.setattr(job_apply, "run_mysql_file", _fail)

    report = applier.apply_job_sql("mount_0001", dry_run=True)

    assert [p.name for p, _ in report.files] == ["0001_mount_add.sql", "0001_mount_loot.sql"]
    assert report.applied == [] and report.failed == []
    payload = report.to_dict()
    assert payload["action"] == "import" and payload["dry_run"] is True
    assert payload["files"][0] == {"path": str(report.files[0][0]), "statements": []}


def test_apply_job_sql_import_runs_each_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _job_sql_dir(tmp_path, monkeypatch)
    ran: list[str] = []
    monkeypatch.setattr(job_apply, "run_mysql_file", lambda path: ran.append(path.name) or "")

    report = applier.apply_job_sql("mount_0001", dry_run=False)

    assert ran == ["0001_mount_add.sql", "0001_mount_loot.sql"]
    assert [p.name for p in report.applied] == ran and report.failed == []


def test_apply_job_sql_import_collects_failure_and_continues(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _job_sql_dir(tmp_path, monkeypatch)

    def _run(path: Path) -> str:
        if path.name.endswith("_add.sql"):
            raise applier.DbApplyError("ERROR 1064")
        return ""

    monkeypatch.setattr(job_apply, "run_mysql_file", _run)

    report = applier.apply_job_sql("mount_0001", dry_run=False)

    assert [p.name for p in report.applied] == ["0001_mount_loot.sql"]
    assert [(p.name, err) for p, err in report.failed] == [("0001_mount_add.sql", "ERROR 1064")]


def test_apply_job_sql_revert_dry_run_lists_deletes_in_reverse_order(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _job_sql_dir(tmp_path, monkeypatch)

    def _fail(*_a: object) -> str:
        raise AssertionError("dry-run 不应执行任何 SQL")

    monkeypatch.setattr(job_apply, "run_mysql", _fail)

    report = applier.apply_job_sql("mount_0001", revert=True, dry_run=True)

    assert [p.name for p, _ in report.files] == ["0001_mount_loot.sql", "0001_mount_add.sql"]
    loot_deletes, add_deletes = (stmts for _, stmts in report.files)
    assert loot_deletes == [
        "DELETE FROM `creature_loot_template` WHERE `Item` = 91001;",
        "DELETE FROM `gameobject_loot_template` WHERE `Item` = 91001;",
        "DELETE FROM `item_loot_template` WHERE `Item` = 91001;",
    ]
    assert add_deletes == [
        "DELETE FROM `creature_template` WHERE `entry` = 914001;",
        "DELETE FROM `item_template` WHERE `entry` = 91001;",
    ]
    assert report.to_dict()["action"] == "revert"


def test_apply_job_sql_revert_runs_only_deletes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _job_sql_dir(tmp_path, monkeypatch)
    scripts: list[str] = []
    monkeypatch.setattr(job_apply, "run_mysql", lambda sql: scripts.append(sql) or "")

    def _fail(path: Path) -> str:
        raise AssertionError("回滚不应整文件导入")

    monkeypatch.setattr(job_apply, "run_mysql_file", _fail)

    report = applier.apply_job_sql("mount_0001", revert=True, dry_run=False)

    assert len(scripts) == 2
    assert "creature_loot_template" in scripts[0] and "INSERT" not in scripts[0]
    assert "`entry` = 914001" in scripts[1] and "INSERT" not in scripts[1]
    assert [p.name for p in report.applied] == ["0001_mount_loot.sql", "0001_mount_add.sql"]


def test_apply_job_sql_revert_refused_when_add_reuses_official_item(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """add 文件 INSERT 了官方物品（entry < 60000）：回滚整体拒绝，提示从备份恢复。"""
    _job_sql_dir(
        tmp_path,
        monkeypatch,
        add=_ADD_SQL.replace("91001", "44151"),
    )
    ran: list[str] = []
    monkeypatch.setattr(job_apply, "run_mysql", lambda sql: ran.append(sql) or "")

    with pytest.raises(applier.DbApplyError, match=r"44151.*备份"):
        applier.apply_job_sql("mount_0001", revert=True, dry_run=False)

    assert ran == []
    with pytest.raises(applier.DbApplyError):
        applier.apply_job_sql("mount_0001", revert=True, dry_run=True)
