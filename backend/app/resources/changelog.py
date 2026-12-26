"""补丁批次 changelog 生成：素材组装、AI 起草与模板回退。

构建流程在校验报告落盘后调用 write_changelog：AI 配置启用且有效时由
OpenAI 兼容端点起草「玩家公告 + 维护摘要」两段式中文 markdown，任何
失败（未配置/网络/超时/响应异常）回退代码模板，绝不阻塞构建。
"""

from __future__ import annotations

import json
import logging
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from app.ai.service import EffectiveAiConfig, chat_completions, load_effective_config
from app.core.config import settings
from app.schemas.resource import AddedStatus

logger = logging.getLogger(__name__)

# 批次计数输出键：契约固定为 mount_count / costume_count / item_count；
# mount_count 沿用「其余任务均按坐骑计」的历史口径。
_COUNT_KEY_BY_TYPE: dict[str, str] = {
    "mount": "mount_count",
    "costume": "costume_count",
    "item": "item_count",
}
# 资源类型专属的展示字段（常量列在条目上，没有该字段的类型取 None）
_TAG_FIELDS: tuple[str, ...] = (
    "mount_type",
    "subtype",
    "star_rating",
    "costume_type",
    "item_type",
)

SYSTEM_PROMPT = (
    "你是魔兽世界私服的补丁公告撰写助手。根据用户给出的结构化批次数据（JSON），"
    "用中文撰写补丁变更日志，输出纯 Markdown 文本（不要用代码块包裹），"
    "结构固定为两段：\n"
    "## 玩家公告\n面向玩家的更新介绍：一两句友好综述，然后列出新增坐骑亮点"
    "（名称加粗，附类型/星级与获取方式，有 Wowhead 链接的用 markdown 链接）。\n"
    "## 维护摘要\n面向服务器维护者的技术摘要：批次号、坐骑与文件统计、校验状态、"
    "SQL 应用说明，用列表呈现关键数字。\n"
    "只使用给定数据，禁止编造任何数值或名称。"
)


def _format_rate_percent(rate: Any) -> str:
    """YAML 的 rate 是小数字面量（0.03 = 3%），公告里展示为百分数。"""
    try:
        percent = round(float(rate) * 100.0, 4)
    except (TypeError, ValueError):
        return f"{rate}%"
    return f"{percent:g}%"


def _drop_context(res: Any) -> dict[str, Any] | None:
    """提取非空的获取方式，rate 转为公告可读的百分数文案（含 additional 追加挂点）。"""
    if res.drop is None:
        return None
    values = {k: v for k, v in res.drop.model_dump().items() if v not in (None, "", 0, [])}
    if not values:
        return None
    if values.get("rate") is not None:
        values["rate"] = _format_rate_percent(values["rate"])
    if values.get("additional"):
        values["additional"] = [
            {
                **spot,
                **(
                    {"rate": _format_rate_percent(spot["rate"])}
                    if spot.get("rate") is not None
                    else {}
                ),
            }
            for spot in values["additional"]
        ]
    return values


def build_context(
    contexts: list[Any],
    sql_files: list[Path],
    manifest: dict[str, Any],
    report_path: Path,
) -> dict[str, Any]:
    """组装 changelog 素材：坐骑列表、文件统计、SQL 清单与校验摘要。"""
    report: dict[str, Any] = {}
    if Path(report_path).is_file():
        try:
            loaded = json.loads(Path(report_path).read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                report = loaded
        except (OSError, json.JSONDecodeError):
            logger.warning("校验报告读取失败，changelog 略过校验摘要：%s", report_path)

    mounts: list[dict[str, Any]] = []
    counts: dict[str, int] = dict.fromkeys(_COUNT_KEY_BY_TYPE.values(), 0)
    for ctx in contexts:
        res = ctx.resource
        name = res.official_db.name or ctx.job_id
        drop = _drop_context(res)
        count_key = _COUNT_KEY_BY_TYPE.get(res.resource_type)
        if count_key is not None and count_key != "mount_count":
            counts[count_key] += 1
        mounts.append(
            {
                "job_id": ctx.job_id,
                "name": name,
                "resource_type": res.resource_type,
                **{field: getattr(res, field, None) for field in _TAG_FIELDS},
                "already_in_game": res.added_status is AddedStatus.OFFICIAL,
                "item_wowhead_url": res.official_db.item_wowhead_url,
                "acquisition": drop,
            }
        )
    counts["mount_count"] = len(contexts) - counts["costume_count"] - counts["item_count"]

    by_kind: dict[str, int] = {}
    for entry in manifest.get("files", []):
        kind = str(entry.get("kind", "asset"))
        by_kind[kind] = by_kind.get(kind, 0) + 1

    sql_rel: list[str] = []
    for f in sql_files:
        try:
            sql_rel.append(Path(f).relative_to(settings.project_root).as_posix())
        except ValueError:
            sql_rel.append(str(f))

    return {
        "batch": manifest.get("batch"),
        "generated_at": datetime.now(UTC).isoformat(),
        **counts,
        "mounts": mounts,
        "files": {"total": len(manifest.get("files", [])), "by_kind": by_kind},
        "obfuscation": manifest.get("obfuscation"),
        "sql_files": sql_rel,
        "validation": {
            "all_passed": report.get("all_passed"),
            "failed_jobs": [
                job.get("job_id")
                for job in report.get("jobs", [])
                if isinstance(job, dict) and not job.get("passed")
            ],
        },
    }


def _mount_line(mount: dict[str, Any]) -> str:
    parts: list[str] = [f"**{mount['name']}**"]
    tags = [
        t
        for t in (
            mount.get("mount_type"),
            mount.get("costume_type"),
            mount.get("item_type"),
            mount.get("subtype"),
            mount.get("star_rating"),
        )
        if t
    ]
    if tags:
        parts.append(f"（{'·'.join(tags)}）")
    acq = mount.get("acquisition")
    if acq:
        bits = [str(acq.get(k)) for k in ("instance", "boss") if acq.get(k) is not None]
        if acq.get("rate") is not None:
            bits.append(f"{acq['rate']} 掉落")
        if bits:
            parts.append(f" — 获取：{' · '.join(bits)}")
    if mount.get("already_in_game"):
        parts.append("（已上线，本次更新资源）")
    url = mount.get("item_wowhead_url")
    if url:
        parts.append(f"（[Wowhead]({url})）")
    return "- " + "".join(parts)


def render_template(ctx: dict[str, Any]) -> str:
    """代码模板生成两段式 markdown（AI 不可用时的回退与兜底格式）。"""
    files = ctx.get("files", {})
    by_kind = files.get("by_kind", {})
    kind_bits = " / ".join(f"{k} {v}" for k, v in sorted(by_kind.items())) or "无"
    mounts = ctx.get("mounts", [])
    validation = ctx.get("validation", {})
    all_passed = validation.get("all_passed")
    failed = [j for j in validation.get("failed_jobs", []) if j]

    mount_count = ctx.get("mount_count", 0)
    costume_count = ctx.get("costume_count", 0)
    item_count = ctx.get("item_count", 0)
    costume_bit = f"｜变装 {costume_count} 件" if costume_count else ""
    item_bit = f"｜物品 {item_count} 件" if item_count else ""
    lines = [
        f"# 补丁变更日志 {ctx.get('batch') or ''}".rstrip(),
        "",
        f"> 生成时间：{ctx.get('generated_at', '')}｜坐骑 {mount_count} 只{costume_bit}{item_bit}"
        f"｜档案文件 {files.get('total', 0)} 个",
        "",
        "## 玩家公告",
        "",
        f"本批次补丁包含 {mount_count} 只坐骑的内容更新，新增坐骑可在游戏内"
        "通过对应获取方式入手，已有坐骑的资源文件随本批次一并刷新。",
        "",
    ]
    lines.extend(_mount_line(m) for m in mounts)
    lines += [
        "",
        "## 维护摘要",
        "",
        f"- 批次：`{ctx.get('batch', '')}`",
        f"- 文件统计：共 {files.get('total', 0)} 个（{kind_bits}）",
        f"- 混淆等级：{ctx.get('obfuscation') or 'none'}",
        "- 校验状态："
        f"{'全部通过' if all_passed else ('存在失败项' if all_passed is False else '未知')}",
    ]
    if failed:
        lines.append(f"  - 未通过任务：{', '.join(failed)}")
    sql_files = ctx.get("sql_files", [])
    if sql_files:
        lines.append(f"- SQL（{len(sql_files)} 个，需在服务端 acore_world 执行）：")
        lines.extend(f"  - `{p}`" for p in sql_files)
    else:
        lines.append("- SQL：无新增（所有坐骑 SQL 均已存在）")
    lines += [
        "- MPQ 应用：把 `patch-zhCN-*.mpq` 放进客户端 `Data/zhCN/` 目录",
        "- 清理旧补丁：删掉 `Data/zhCN/` 下**我们之前发的**旧补丁（7/8 号，"
        "以及从我们这里下载过的 6 号）；**官方发行方的 `patch-zhCN.MPQ`、"
        "`patch-zhCN-2.MPQ`…`patch-zhCN-6.mpq` 必须保留**"
        "（游戏原有自定义物品的行在这些补丁里，删了会丢图标）",
        "- 若 `patch-zhCN-6.mpq` 位置上是我们旧的同名补丁，删掉它后启动一次游戏，"
        "启动器会自动重新下载官方 6 号",
        "- 重新下载本次补丁（同名覆盖），必要时清 `Data/cache/` 后重启客户端",
        "",
    ]
    return "\n".join(lines)


def generate_ai(ctx: dict[str, Any], cfg: EffectiveAiConfig) -> str:
    """调用 AI 端点起草 changelog，超时与 max_tokens 由 AI 配置决定。"""
    user_message = "批次数据（JSON）：\n" + json.dumps(ctx, ensure_ascii=False, indent=2)
    return chat_completions(
        cfg,
        [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": user_message},
        ],
        timeout=float(cfg.timeout_seconds),
        max_tokens=cfg.max_tokens,
    )


def write_changelog(mpq_dir: Path, ctx: dict[str, Any]) -> str:
    """生成 changelog.md 到批次目录，返回来源（"ai" | "template"）。

    AI 任何失败回退模板并在文首注明原因，不抛异常、不阻塞构建。
    """
    source = "template"
    content = render_template(ctx)
    cfg = load_effective_config()
    if cfg is not None:
        try:
            ai_text = generate_ai(ctx, cfg)
            if ai_text.strip():
                content = ai_text.strip()
                source = "ai"
        except Exception as exc:
            logger.warning("changelog AI 生成失败，回退模板：%s", exc)
            content = f"> ⚠️ AI 生成失败，已回退模板：{exc}\n\n" + render_template(ctx)
    target = Path(mpq_dir) / "changelog.md"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8")
    return source
