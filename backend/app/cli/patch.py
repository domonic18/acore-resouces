"""补丁任务管理命令。"""

from __future__ import annotations

import contextlib
import dataclasses
import json
import sys
from collections.abc import Iterator
from typing import Any

import typer
from rich.markup import escape
from rich.table import Table

from app.cli.patch_views import (
    console,
    format_size,
    print_audit_report,
    print_job_apply,
    print_lineup,
    print_mount_status,
    print_release_result,
)
from app.schemas.patch import PatchJobStatus
from app.schemas.resource import Resource
from app.services import patch_paths
from app.services.build_runner import BuildAlreadyRunningError
from app.services.mount_patch_builder import (
    DBCConflictError,
    MountPatchBuilderError,
    ReleasePreflightError,
    build_mount_patches,
)
from app.services.patch_audit import load_audit_by_batch, load_audit_by_job
from app.services.patch_db_applier import (
    DbApplyError,
    DbApplyReport,
    apply_job_sql,
    apply_sql_files,
    collect_sql_files,
)
from app.services.patch_exporter import (
    create_patch_job,
    delete_patch_job,
    get_patch_job,
    list_patch_jobs,
    update_patch_job_status,
)
from app.services.patch_lineup import collect_mount_status, derive_lineup, lineup_job_id
from app.services.patch_publisher import (
    DEFAULT_START_NUMBER,
    PatchPublisherError,
    publish_patches,
)
from app.services.workspace_cleaner import (
    WorkspaceCleanerError,
    clean_workspace,
)

app = typer.Typer(help="补丁任务管理命令")


def _split_job_ids(raw: list[str] | None) -> list[str] | None:
    """`--jobs` 同时接受重复选项与逗号分隔。"""
    if not raw:
        return None
    pieces = [piece.strip() for value in raw for piece in value.split(",")]
    return [job_id for job_id in pieces if job_id] or None


def _emit_json(payload: dict[str, Any]) -> None:
    """机读输出：stdout 上只允许这一份 JSON。"""
    console.print_json(json.dumps(payload, ensure_ascii=False, indent=2, default=str))


def _fail(
    as_json: bool,
    *,
    error: str,
    hint: str | None = None,
    details: dict[str, Any] | None = None,
    code: int = 1,
) -> typer.Exit:
    """失败退出：JSON 模式给结构化错误体，否则红字 + 黄字提示。"""
    if as_json:
        payload: dict[str, Any] = {"ok": False, "error": error, "exit_code": code}
        if hint:
            payload["hint"] = hint
        payload.update(details or {})
        _emit_json(payload)
    else:
        console.print(f"[red]{escape(error)}[/red]")
        if hint:
            console.print(f"[yellow]{hint}[/yellow]")
    return typer.Exit(code)


@contextlib.contextmanager
def _progress_to_stderr(as_json: bool) -> Iterator[None]:
    """JSON 模式下把构建过程的 print 进度挪到 stderr，保证 stdout 只有 JSON。"""
    if not as_json:
        yield
        return
    with contextlib.redirect_stdout(sys.stderr):
        yield


@app.command("export", help="创建补丁任务（仅写任务元数据，构建时现场读取真相源）")
def export_patch(
    resource_type: str = typer.Option("mount", "--type", "-t", help="资源类型"),
    resource_id: int = typer.Option(..., "--id", "-i", help="资源 ID"),
) -> None:
    """为单个资源创建补丁任务。"""
    try:
        manifest = create_patch_job(resource_type, resource_id)
    except ValueError as e:
        console.print(f"[red]{e}[/red]")
        raise typer.Exit(1) from e

    console.print(f"[green]已创建补丁任务: {manifest.job_id}[/green]")
    console.print(f"任务目录: workspace/patch-jobs/{manifest.job_id}/（仅含 job.json）")
    console.print(
        f"资源真相源: data/resources/{manifest.resource_type}s/{manifest.resource_id:04d}-*.yaml"
    )


@app.command("build", help="构建坐骑补丁（DBC/SQL/MPQ）；--release 走发布流水线")
def build_patch(
    all_requested: bool = typer.Option(False, "--all-requested", help="处理所有可处理状态的任务"),
    jobs: list[str] | None = typer.Option(
        None, "--jobs", help="指定任务 ID 列表（可重复，或逗号分隔）"
    ),
    dry_run: bool = typer.Option(
        False,
        "--dry-run",
        help="仅校验冲突并落盘审查计划，不修改源文件；--release 时输出结构化发布计划",
    ),
    force: bool = typer.Option(
        False,
        "--force",
        help="已存在的 DBC 记录按计划强制重写（改已构建过的坐骑必须带）；SQL 不受影响，内容不变则不写",
    ),
    release: bool = typer.Option(
        False,
        "--release",
        help="发布构建：以 YAML 发布阵容（debug passed 且 added testing/official）为输入重建发布区"
        "（模块 SQL / wow-dbc / 阵容），批次 mode=production；忽略 --all-requested/--jobs/--force",
    ),
    accept_lineup_shrink: bool = typer.Option(
        False,
        "--accept-lineup-shrink",
        help="发布预检：现役补丁含非阵容 job 时确认收缩放行（先看 --dry-run 的 lineup_shrink）",
    ),
    obfuscation: str | None = typer.Option(
        None,
        "--obfuscation",
        help="MPQ 混淆等级 none|basic；缺省：--release 为 basic（正式补丁默认混淆），调试构建为 none",
    ),
    json_output: bool = typer.Option(
        False, "--json", help="以 JSON 输出结果或错误体（构建进度转 stderr）"
    ),
) -> None:
    """读取补丁任务并批量构建坐骑补丁；``--release`` 按 YAML 阵容重建发布区。

    退出码：0 成功；1 一般构建错误；2 DBC ID 冲突；3 发布预检未过（零写入）。
    """
    job_ids = _split_job_ids(jobs)
    if not release and not all_requested and not job_ids:
        raise _fail(json_output, error="请指定 --all-requested 或 --jobs（发布构建用 --release）")

    try:
        with _progress_to_stderr(json_output):
            result = build_mount_patches(
                all_requested=all_requested,
                job_ids=job_ids,
                dry_run=dry_run,
                force=force,
                obfuscation=obfuscation,
                release=release,
                accept_lineup_shrink=accept_lineup_shrink,
            )
    except ReleasePreflightError as e:
        raise _fail(
            json_output,
            error=str(e),
            hint="核对 lineup_shrink：无误则加 --accept-lineup-shrink 重跑；有误则先修 YAML 状态",
            details={"lineup_shrink": e.shrink, "job_ids": e.job_ids},
            code=3,
        ) from e
    except DBCConflictError as e:
        raise _fail(json_output, error=str(e), details={"job_ids": e.job_ids}, code=2) from e
    except MountPatchBuilderError as e:
        raise _fail(json_output, error=str(e), details={"job_ids": e.job_ids}, code=1) from e

    if json_output:
        _emit_json({"ok": True, **result})
        return
    if result.get("mode") == "production":
        print_release_result(result)
        return

    console.print(f"[green]处理任务: {', '.join(result['jobs'])}[/green]")
    sql_files = result.get("sql_files", [])
    if sql_files:
        for sql_file in sql_files:
            console.print(f"SQL: {sql_file}")
    else:
        console.print("SQL: (无新增)")
    console.print(f"MPQ: {result['mpq_path']}")
    console.print(f"校验报告: {result['report_path']}")
    console.print(f"审计报告: {result['audit_path']}")
    if not result["dry_run"]:
        console.print(f"变更日志: {result['changelog_path']}")
    else:
        console.print("[yellow]干跑完成，未修改任何文件。[/yellow]")


@app.command("publish", help="发布 MPQ 补丁到分发目录")
def publish_patch(
    start_number: int = typer.Option(
        DEFAULT_START_NUMBER, "--start-number", help="补丁编号（正式补丁统一 6 号，严禁 7/8/9）"
    ),
    dry_run: bool = typer.Option(False, "--dry-run", help="仅预览，不执行发布"),
    batch: list[str] = typer.Option(
        None, "--batch", help="只发布指定批次（可重复）；未发布的发布批次多于一个时必须指定"
    ),
    allow_missing_client_state: bool = typer.Option(
        False,
        "--allow-missing-client-state",
        help="发行方基线不可用时跳过行保全校验（默认拦截）",
    ),
    allow_unobfuscated: bool = typer.Option(
        False,
        "--allow-unobfuscated",
        help="批次未混淆（manifest obfuscation != basic）时放行（默认拦截；正式补丁默认 basic）",
    ),
    json_output: bool = typer.Option(False, "--json", help="以 JSON 输出结果或错误体"),
) -> None:
    """将 workspace/mpq/ 下未发布的批次移动发布到 workspace/dist/。

    MPQ 大文件移动改名（不重复占磁盘），manifest/readme 等元数据随发布
    复制到 dist，发布成功后清理构建侧批次目录。

    发布即上架：dist 下带 manifest 的批次会立即出现在玩家「补丁下载」页。

    只发布 ``patch build --release`` 产出的发布批次（mode=production）；调试批次
    （mode=staging 或分层前的无 mode 历史批次）一律拒绝。批次还必须是混淆的
    （manifest obfuscation=basic，``--release`` 缺省）——未混淆包默认拦截。

    发布前会校验补丁里的表是否覆盖客户端当前生效的全部行——MPQ 的 DBC 是
    整文件覆盖，少一行客户端就丢一件东西（2026-11-29 远征补给包图标消失
    即此因）。校验不通过会阻止发布。
    """
    try:
        result = publish_patches(
            start_number=start_number,
            dry_run=dry_run,
            batch_ids=list(batch) if batch else None,
            allow_missing_client_state=allow_missing_client_state,
            allow_unobfuscated=allow_unobfuscated,
        )
    except PatchPublisherError as e:
        raise _fail(json_output, error=str(e)) from e
    except ValueError as e:
        raise _fail(json_output, error=str(e)) from e

    if json_output:
        _emit_json({"ok": True, **result})
        return

    if result["archived"]:
        console.print("[yellow]已归档旧批次 -> workspace/dist-superseded/:[/yellow]")
        for name in result["archived"]:
            console.print(f"  {name}")

    if result["published"]:
        console.print("[green]已发布批次:[/green]")
        for item in result["published"]:
            console.print(f"  {item['batch']} -> {item['path']}")
        console.print("发布即上架，玩家可在「补丁下载」页获取。")
    elif result["preview"]:
        console.print("[yellow]将发布批次（dry-run 预览，未执行）:[/yellow]")
        for item in result["preview"]:
            console.print(f"  {item['batch']} -> {item['path']}（{item['patch_number']} 号）")
    else:
        console.print("workspace/mpq/ 中没有可发布的批次。")

    if result["skipped"]:
        console.print(f"[yellow]已跳过（已发布）: {', '.join(result['skipped'])}[/yellow]")


@app.command("list", help="列出补丁任务")
def list_patches(
    resource_type: str | None = typer.Option(None, "--type", "-t", help="资源类型"),
    resource_id: int | None = typer.Option(None, "--id", "-i", help="资源 ID"),
    status: PatchJobStatus | None = typer.Option(None, "--status", "-s", help="任务状态"),
    page: int = typer.Option(1, "--page", "-p", help="页码"),
    page_size: int = typer.Option(20, "--page-size", "-n", help="每页数量"),
) -> None:
    """列出补丁任务。"""
    result = list_patch_jobs(
        resource_type=resource_type,
        resource_id=resource_id,
        status=status,
        page=page,
        page_size=page_size,
    )

    table = Table(title="补丁任务列表")
    table.add_column("Job ID", style="cyan")
    table.add_column("资源", style="magenta")
    table.add_column("状态", style="green")
    table.add_column("创建时间", style="yellow")

    for item in result["items"]:
        table.add_row(
            item["job_id"],
            f"{item['resource_type']}-{item['resource_id']:04d} {item['resource_name']}",
            item["status"],
            item["created_at"],
        )

    console.print(table)
    console.print(f"共 {result['total']} 条记录，第 {result['page']} 页")


@app.command("get", help="查看补丁任务详情")
def get_patch(
    job_id: str = typer.Argument(..., help="任务 ID"),
) -> None:
    """查看单个补丁任务详情。"""
    manifest = get_patch_job(job_id)
    if manifest is None:
        console.print(f"[red]未找到任务 {job_id}[/red]")
        raise typer.Exit(1)

    console.print_json(json.dumps(manifest.model_dump(), ensure_ascii=False, indent=2))


@app.command("update", help="更新补丁任务状态")
def update_patch(
    job_id: str = typer.Argument(..., help="任务 ID"),
    status: PatchJobStatus = typer.Argument(..., help="新状态: requested/generated/applied/failed"),
    summary: str | None = typer.Option(None, "--summary", help="摘要"),
) -> None:
    """更新补丁任务状态。"""
    manifest = update_patch_job_status(job_id, status=status, summary=summary)
    if manifest is None:
        console.print(f"[red]未找到任务 {job_id}[/red]")
        raise typer.Exit(1)

    console.print(f"[green]已更新 {job_id} 状态为 {status}[/green]")


@app.command("audit", help="查看补丁审计报告（任务 ID 或批次时间戳）")
def audit_patch(
    key: str = typer.Argument(
        ..., help="任务 ID（如 mount_0091）或批次时间戳（如 20260906_102929）"
    ),
    json_output: bool = typer.Option(False, "--json", help="以 JSON 输出完整报告"),
) -> None:
    """查看字段级审计报告（DBC before→after / SQL / MPQ 清单）。"""
    try:
        if patch_paths.is_batch_name(key):
            report: dict[str, Any] = load_audit_by_batch(key)
            console.print(
                f"[bold]批次审计 · {escape(key)} · {len(report.get('job_ids', []))} 个任务[/bold]\n"
            )
        else:
            report = load_audit_by_job(key)
            console.print(
                f"[bold]任务审计 · {escape(key)} {escape(str(report.get('resource_name') or ''))}[/bold]\n"
            )
    except FileNotFoundError as e:
        console.print(f"[red]{e}[/red]")
        raise typer.Exit(1) from e

    if json_output:
        console.print_json(json.dumps(report, ensure_ascii=False, indent=2))
        return

    print_audit_report(report)


@app.command("delete", help="删除补丁任务（仅移除任务目录，不影响真相源与已生成产物）")
def delete_patch(
    job_id: str = typer.Argument(..., help="任务 ID"),
    yes: bool = typer.Option(False, "--yes", "-y", help="跳过确认"),
) -> None:
    """删除单个补丁任务目录。"""
    manifest = get_patch_job(job_id)
    if manifest is None:
        console.print(f"[red]未找到任务 {job_id}[/red]")
        raise typer.Exit(1)

    console.print(
        f"任务: {job_id}（{manifest.resource_type}-{manifest.resource_id:04d} "
        f"{manifest.resource_name}，状态 {manifest.status}）"
    )
    if not yes:
        typer.confirm("确认删除？仅移除任务目录，不影响真相源与已生成产物", abort=True)

    try:
        delete_patch_job(job_id)
    except ValueError as e:
        console.print(f"[red]{e}[/red]")
        raise typer.Exit(1) from e
    except BuildAlreadyRunningError as e:
        console.print(f"[red]{e}[/red]")
        raise typer.Exit(1) from e

    console.print(f"[green]已删除任务 {job_id}[/green]")


@app.command("clean", help="清理工作区中间产物（默认 dry-run 预览，--execute 才真正删除）")
def clean_workspace_cmd(
    execute: bool = typer.Option(False, "--execute", help="真正执行删除（默认仅预览）"),
    older_than: int | None = typer.Option(None, "--older-than", help="仅清理 N 天前的产物"),
    include_published: bool = typer.Option(False, "--include-published", help="包含已发布批次"),
    include_jobs: bool = typer.Option(
        False,
        "--include-jobs",
        help="包含任务记录（requested、发布阵容与所在调试批次仍保留的任务永不删除）",
    ),
    keep_latest: int = typer.Option(
        1, "--keep-latest", help="保留最新 N 个未发布调试批次（待部署/验证），0 表示不保留"
    ),
) -> None:
    """预览或清理工作区中间产物（未发布 MPQ 批次 / 未发布报告 / 超出留存的归档）。"""
    if keep_latest < 0:
        console.print("[red]--keep-latest 不能为负数[/red]")
        raise typer.Exit(1)
    if execute:
        typer.confirm(
            "确认清理？发布批次、已发布批次与最新未发布批次默认跳过，dist 与真相源永不受影响",
            abort=True,
        )

    try:
        result = clean_workspace(
            execute=execute,
            older_than_days=older_than,
            include_published=include_published,
            include_jobs=include_jobs,
            keep_latest=keep_latest,
        )
    except WorkspaceCleanerError as e:
        console.print(f"[red]{e}[/red]")
        raise typer.Exit(1) from e

    if result["targets"]:
        table = Table(title="清理目标")
        table.add_column("路径", style="cyan")
        table.add_column("大小", style="yellow", justify="right")
        table.add_column("原因", style="magenta")
        for target in result["targets"]:
            table.add_row(target["path"], format_size(target["size_bytes"]), target["reason"])
        console.print(table)
    else:
        console.print("没有可清理的产物。")

    if result["skipped"]:
        skipped_table = Table(title="跳过项")
        skipped_table.add_column("路径", style="cyan")
        skipped_table.add_column("原因", style="magenta")
        for item in result["skipped"]:
            skipped_table.add_row(item["path"], item["reason"])
        console.print(skipped_table)

    console.print(f"总计可释放: [yellow]{format_size(result['total_size_bytes'])}[/yellow]")

    if result["errors"]:
        for err in result["errors"]:
            console.print(f"[red]删除失败 {err['path']}: {err['error']}[/red]")

    if result["dry_run"]:
        console.print("[yellow]dry-run 预览，未删除任何文件；加 --execute 执行[/yellow]")
    else:
        console.print(f"[green]清理完成，共删除 {len(result['targets'])} 个目录[/green]")


@app.command("lineup", help="发布阵容：按 YAML 状态推导（debug passed 且 added testing/official）")
def lineup_cmd(
    json_output: bool = typer.Option(False, "--json", help="以 JSON 输出阵容与排除明细"),
    show_excluded: bool = typer.Option(
        False, "--excluded", help="文本模式下同时列出不在阵容的坐骑及原因"
    ),
) -> None:
    """阵容是 ``patch build --release`` 的输入，也是发布区（模块 SQL / wow-dbc）的目标集合。"""
    snapshot = derive_lineup()
    if json_output:
        _emit_json(
            {
                "ok": True,
                "count": len(snapshot.resources),
                "lineup": [_lineup_row(mount) for mount in snapshot.resources],
                "excluded": [dataclasses.asdict(item) for item in snapshot.excluded],
            }
        )
        return
    print_lineup(snapshot, show_excluded=show_excluded)


def _lineup_row(resource: Resource) -> dict[str, Any]:
    return {
        "job_id": lineup_job_id(resource),
        "id": resource.id,
        "name": resource.official_db.name or resource.model_folder,
        "stage": resource.stage,
        "stage_label": resource.stage_label,
        "debug_status": str(resource.debug_status),
        "added_status": str(resource.added_status),
    }


@app.command("status", help="查看一只坐骑所处的层：阶段 / 任务 / 批次 / 测试库 SQL / DBC 行")
def status_cmd(
    resource_id: int = typer.Option(..., "--id", "-i", help="坐骑 ID"),
    json_output: bool = typer.Option(False, "--json", help="以 JSON 输出完整状态"),
) -> None:
    """定位「这只坐骑现在到哪一步了」：YAML 阶段、调试任务、调试/发布批次、测试库与 DBC 行。"""
    try:
        status = collect_mount_status(resource_id)
    except LookupError as e:
        raise _fail(json_output, error=str(e)) from e
    if json_output:
        _emit_json({"ok": True, **status})
        return
    print_mount_status(status)


@app.command("db-apply", help="把坐骑 SQL 导入测试服数据库（默认 dry-run 预览）")
def db_apply(
    resource_id: int | None = typer.Option(None, "--id", "-i", help="只处理指定坐骑 ID 的模块 SQL"),
    job: str | None = typer.Option(
        None,
        "--job",
        help="调试任务 ID（如 mount_0001）：直连导入该任务 sql/ 目录（不登记 updates），与 --id 互斥",
    ),
    revert: bool = typer.Option(
        False, "--revert", help="配合 --job：回滚该任务 SQL（只跑各文件 DELETE、文件倒序）"
    ),
    execute: bool = typer.Option(False, "--execute", help="真正导入数据库（默认仅预览待导入清单）"),
    include_changed: bool = typer.Option(
        False, "--include-changed", help="连同「内容被改过」的文件一起重新导入"
    ),
    json_output: bool = typer.Option(False, "--json", help="以 JSON 输出结果或错误体"),
) -> None:
    """模块 SQL 经导入脚本入库并登记 ``updates``；``--job`` 直连导入调试任务 SQL。

    退出码：0 成功或 dry-run 预览；1 失败（含部分文件失败）。
    """
    if revert and not job:
        raise _fail(json_output, error="--revert 需要同时指定 --job mount_NNNN")
    if job and resource_id is not None:
        raise _fail(json_output, error="--id 与 --job 互斥")
    if job:
        _db_apply_job(job, revert=revert, execute=execute, json_output=json_output)
        return
    _db_apply_module(
        resource_id, execute=execute, include_changed=include_changed, json_output=json_output
    )


def _db_apply_job(job: str, *, revert: bool, execute: bool, json_output: bool) -> None:
    """调试任务 SQL 的直连导入 / 回滚（默认 dry-run 列计划）。"""
    try:
        report = apply_job_sql(job, revert=revert, dry_run=not execute)
    except DbApplyError as e:
        raise _fail(json_output, error=str(e)) from e

    if json_output:
        _emit_json({"ok": not report.failed, **report.to_dict()})
    else:
        print_job_apply(report)
    if report.failed:
        raise typer.Exit(1)


def _module_report_payload(report: DbApplyReport, *, dry_run: bool) -> dict[str, Any]:
    return {
        "scope": "module",
        "dry_run": dry_run,
        "files": [
            {
                "path": str(state.path),
                "name": state.name,
                "status": state.status,
                "content_hash": state.content_hash,
                "applied_hash": state.applied_hash,
            }
            for state in report.states
        ],
        "imported": [state.name for state in report.imported],
        "failed": [{"name": state.name, "error": error} for state, error in report.failed],
    }


def _db_apply_module(
    resource_id: int | None,
    *,
    execute: bool,
    include_changed: bool,
    json_output: bool,
) -> None:
    """模块 SQL：对比仓库文件与线上 ``acore_world.updates``，导入尚未生效的文件。

    导入通过 acore-deploy 的 ``acore-update-db.sh`` 完成，成功后把文件登记进
    ``updates`` 表，与 AzerothCore 自动更新器保持一致。
    """
    files = collect_sql_files(resource_id)
    if not files:
        if json_output:
            _emit_json(
                {
                    "ok": True,
                    "scope": "module",
                    "dry_run": not execute,
                    "files": [],
                    "imported": [],
                    "failed": [],
                    "message": "没有找到坐骑 SQL 文件",
                }
            )
        else:
            console.print("[yellow]没有找到坐骑 SQL 文件[/yellow]")
        raise typer.Exit(0)

    try:
        report = apply_sql_files(
            files,
            include_changed=include_changed,
            dry_run=not execute,
            progress=None
            if json_output
            else (lambda message: console.print(f"[dim]{message}[/dim]")),
        )
    except DbApplyError as e:
        raise _fail(json_output, error=str(e)) from e

    if json_output:
        _emit_json({"ok": not report.failed, **_module_report_payload(report, dry_run=not execute)})
        if report.failed:
            raise typer.Exit(1)
        return

    table = Table(title="坐骑 SQL 导入状态")
    table.add_column("文件", style="cyan")
    table.add_column("状态")
    table.add_column("说明")
    for state in report.states:
        if state.status == "applied":
            table.add_row(escape(state.name), "[green]已导入[/green]", "内容与线上一致")
        elif state.status == "changed":
            table.add_row(
                escape(state.name),
                "[yellow]内容有改动[/yellow]",
                "线上哈希与本地不一致",
            )
        else:
            table.add_row(escape(state.name), "[red]未导入[/red]", "线上无此文件")
    console.print(table)

    console.print(
        f"共 {len(report.states)} 个文件："
        f"[red]{len(report.pending)} 个未导入[/red]、"
        f"[yellow]{len(report.changed)} 个内容有改动[/yellow]、"
        f"[green]{len(report.applied)} 个已是最新[/green]"
    )

    if not execute:
        console.print("[yellow]dry-run 预览，未写入数据库；加 --execute 执行[/yellow]")
        raise typer.Exit(0)

    if report.failed:
        for state, message in report.failed:
            console.print(f"[red]导入失败 {escape(state.name)}：{escape(message)}[/red]")
    console.print(f"[green]已导入 {len(report.imported)} 个文件[/green]")
    if report.failed:
        raise typer.Exit(1)
