"""坐骑生产流程状态推导服务。

流程的 9 个步骤定义在 app/schemas/flow.py 的 FLOW_STEP_IDS，
前端 apps/web/src/features/resources/lib/patch-flow.ts 持有同一份目录。

本服务是「这只坐骑现在走到哪一步」的唯一判定方：判据依赖 job.json、
源 DBC 与校验报告等后端状态，前端无法可靠推导。
"""

from __future__ import annotations

from app.audit.mount_view import build_patch_preview
from app.audit.reports import load_validation_report_by_job
from app.patches.exporter import get_patch_job
from app.resources.validation import compute_required_fields
from app.schemas.flow import FLOW_STEP_IDS, FlowStepState, ResourceFlowStateOut
from app.schemas.patch import MountPatchPreviewOut, PatchJobManifest
from app.schemas.resource import (
    ADDED_STATUS_LABELS,
    DEBUG_STATUS_LABELS,
    AddedStatus,
    Resource,
)

# 「无官方数据」的豁免标签：补全步骤可显式跳过。
NO_OFFICIAL_DATA_TAG = "no_official_data"

# 任务已产出构建结果的终态。
BUILT_JOB_STATUSES = ("generated", "applied")

# 单步结果：(是否完成, 展示文案)；None 表示尚无判定依据（未构建）。
StepResult = tuple[bool | None, str]

# 无模型目录的类型在「模型贴图就位」步骤直接视为就位（文案按类型区分）
_NO_MODEL_MESSAGES: dict[str, str] = {
    "costume": "原生 display 款，无模型文件",
    "item": "物品无模型文件",
}
# 官方数据步骤按类型要求不同的 Wowhead 链接字段；缺省同时要求物品与法术链接
_DEFAULT_OFFICIAL_URL_FIELDS: tuple[str, ...] = ("item_wowhead_url", "spell_wowhead_url")
_OFFICIAL_URL_FIELDS: dict[str, tuple[str, ...]] = {
    "item": ("item_wowhead_url",),
}


def get_mount_flow_state(resource: Resource) -> ResourceFlowStateOut:
    """推导资源在 9 步生产流程中的位置与各步状态。

    Args:
        resource: 目标资源（坐骑 / 变装 / 物品）。

    Returns:
        流程状态，包含每一步的完成情况与当前所处步骤。
    """
    job_id = f"{resource.resource_type}_{resource.id:04d}"
    job = get_patch_job(job_id)
    job_status = job.status if job is not None else None
    preview = build_patch_preview(resource)
    validation_passed, review = _review_step(job_id, job_status)

    steps: list[StepResult] = [
        (True, "已入册"),
        _assets_step(preview, resource),
        _yaml_step(resource),
        _official_step(resource),
        _precheck_step(preview),
        _job_step(job_id, job),
        _build_step(job_status),
        review,
        _deploy_step(resource, job_status),
    ]

    states: list[FlowStepState] = []
    # 全部完成时停留在最后一步；否则停在第一个未完成的步骤。
    current_index = len(FLOW_STEP_IDS) - 1
    current_found = False
    for index, (step_id, (raw_completed, message)) in enumerate(
        zip(FLOW_STEP_IDS, steps, strict=True)
    ):
        completed = bool(raw_completed)
        if not completed and not current_found:
            current_index = index
            current_found = True
        states.append(
            FlowStepState(
                step_id=step_id,
                index=index + 1,
                status="done" if completed else ("active" if index == current_index else "pending"),
                completed=completed,
                message=message,
            )
        )

    return ResourceFlowStateOut(
        resource_type=resource.resource_type,
        resource_id=resource.id,
        current_step_id=FLOW_STEP_IDS[current_index],
        current_step_index=current_index + 1,
        completed=all(state.completed for state in states),
        steps=states,
        job=job.model_dump() if job is not None else None,
        validation_passed=validation_passed,
    )


def _assets_step(preview: MountPatchPreviewOut, resource: Resource) -> StepResult:
    """第 2 步：模型与贴图文件就位；无模型目录的类型（变装原生款 / 物品）直接视为就位。"""
    if resource.model_folder is None:
        return True, _NO_MODEL_MESSAGES.get(resource.resource_type, "无模型目录，无模型文件")
    assets = preview.assets
    completed = bool(assets.exists and assets.m2_files and assets.matched_textures)
    message = (
        f"{len(assets.m2_files)} 个模型文件 / {len(assets.matched_textures)} 张匹配贴图"
        if assets.exists
        else f"资源目录不存在：{assets.source_dir or assets.model_folder}"
    )
    return completed, message


def _yaml_step(resource: Resource) -> StepResult:
    """第 3 步：YAML 必填字段齐全（schema 含 mount_type 字段的类型另需填写）。"""
    required_fields = compute_required_fields(resource)
    message = (
        "必填字段齐全" if required_fields.ok else f"缺 {len(required_fields.missing)} 个必填字段"
    )
    typed = bool(resource.mount_type) if hasattr(resource, "mount_type") else True
    return required_fields.ok and typed, message


def _official_step(resource: Resource) -> StepResult:
    """第 4 步：官方数据已补全，或显式标记「无官方数据」。"""
    official = resource.official_db
    url_fields = _OFFICIAL_URL_FIELDS.get(resource.resource_type, _DEFAULT_OFFICIAL_URL_FIELDS)
    has_data = bool(official.name and all(getattr(official, field) for field in url_fields))
    exempted = NO_OFFICIAL_DATA_TAG in resource.tags
    message = (
        "已补全" if has_data else ("已标记无官方数据" if exempted else "缺少名称或 Wowhead 链接")
    )
    return has_data or exempted, message


def _precheck_step(preview: MountPatchPreviewOut) -> StepResult:
    """第 5 步：补丁预检无错误级问题。"""
    error_count = sum(1 for issue in preview.issues if issue.severity == "error")
    return preview.ready, "预检通过" if preview.ready else f"{error_count} 个错误"


def _job_step(job_id: str, job: PatchJobManifest | None) -> StepResult:
    """第 6 步：调试构建任务已创建。"""
    created = job is not None
    return created, f"任务 {job_id}" if created else "尚未创建调试构建任务"


def _build_step(job_status: str | None) -> StepResult:
    """第 7 步：调试构建已完成（产物只落 workspace/patch-jobs/<job>/sql/）。"""
    built = job_status in BUILT_JOB_STATUSES
    return built, f"任务状态：{job_status}" if job_status else "尚未调试构建"


def _review_step(job_id: str, job_status: str | None) -> tuple[bool | None, StepResult]:
    """第 8 步：审查构建产物的校验报告。

    Returns:
        (校验是否通过, 步骤结果)；未构建或报告缺失时校验结果为 None。
    """
    if job_status not in BUILT_JOB_STATUSES:
        return None, (False, "尚未构建，暂无校验报告")
    try:
        report = load_validation_report_by_job(job_id)
    except FileNotFoundError as exc:
        return None, (False, str(exc))
    failed = [
        check
        for job_report in report.jobs
        for check in job_report.checks
        if check.severity == "error" and not check.passed
    ]
    passed = not failed
    message = "校验全部通过" if passed else f"{len(failed)} 项错误级校验未通过"
    return passed, (passed, message)


def _deploy_step(resource: Resource, job_status: str | None) -> StepResult:
    """第 9 步：发布阵容 = passed ∧ testing/official，由 patch build --release 自动执行。"""
    published = job_status == "applied"
    accepted = resource.debug_passed and resource.added_status is AddedStatus.OFFICIAL
    deploy_ready = published and accepted
    message_parts: list[str] = []
    if not resource.in_lineup:
        message_parts.append("未进发布阵容（需 passed 且 testing/official）")
    if not resource.debug_passed:
        message_parts.append(f"调试状态：{DEBUG_STATUS_LABELS[resource.debug_status]}")
    elif resource.added_status is not AddedStatus.OFFICIAL:
        message_parts.append(f"添加状态：{ADDED_STATUS_LABELS[resource.added_status]}")
    if resource.in_lineup and not published:
        message_parts.append("尚未发布")
    return deploy_ready, "已上线" if deploy_ready else "、".join(message_parts)
