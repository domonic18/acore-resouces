"""模型导入预检：判断模型目录是否满足「登记 → verify → patch」管线的入口门槛。

只做存在性与可解析性检查（复用 preview 管线的 m2_reader），不做任何字段推导；
error 级问题阻断登记，warning/info 级问题随草稿写进 notes 供人工跟进。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from app.preview.m2_reader import M2Metadata, read_external_anim_files, read_m2_metadata

LEVEL_ERROR = "error"
LEVEL_WARNING = "warning"
LEVEL_INFO = "info"

_MAX_LISTED_FILES = 5


@dataclass
class CheckIssue:
    """单条预检结论。level 取 LEVEL_* 常量。"""

    level: str
    message: str


@dataclass
class ImportCheckReport:
    """导入预检报告：问题清单与目录内发现的贴图名。"""

    m2_path: Path
    model_name: str
    issues: list[CheckIssue] = field(default_factory=list)
    # 模型目录内实际找到的贴图文件名（供 notes 生成贴图变体候选建议）
    found_textures: list[str] = field(default_factory=list)

    @property
    def has_errors(self) -> bool:
        """是否存在 error 级问题（存在即不生成草稿）。"""
        return any(issue.level == LEVEL_ERROR for issue in self.issues)

    def summary(self) -> str:
        """多行文本摘要（进草稿 notes）。"""
        lines = [f"主模型 {self.model_name}"]
        if not self.issues:
            lines.append("- 未发现问题")
        lines.extend(f"- [{issue.level}] {issue.message}" for issue in self.issues)
        return "\n".join(lines)


def _find_by_name(model_dir: Path, filename: str) -> Path | None:
    """按文件名在模型目录内查找（大小写不敏感，含子目录）。"""
    lowered = filename.lower()
    for path in sorted(model_dir.rglob("*")):
        if path.is_file() and path.name.lower() == lowered:
            return path
    return None


def _check_skin(metadata: M2Metadata, report: ImportCheckReport) -> None:
    if not metadata.skin_files:
        report.issues.append(
            CheckIssue(LEVEL_ERROR, "未找到可解析的 .skin 文件（必须与 .m2 同目录、同词根）")
        )


def _check_textures(model_dir: Path, metadata: M2Metadata, report: ImportCheckReport) -> None:
    referenced = [
        tex.filename for tex in metadata.textures if tex.filename and not tex.filename.endswith("/")
    ]
    for filename in referenced:
        if _find_by_name(model_dir, filename.rpartition("\\")[-1].rpartition("/")[-1]) is None:
            report.issues.append(
                CheckIssue(LEVEL_WARNING, f"M2 引用的贴图在目录内找不到：{filename}")
            )
    report.found_textures = sorted(
        {
            path.name
            for path in model_dir.rglob("*")
            if path.suffix.lower() in (".blp", ".png", ".gif")
        }
    )


def _check_external_anims(model_dir: Path, m2_path: Path, report: ImportCheckReport) -> None:
    for name in dict.fromkeys(read_external_anim_files(m2_path)):
        if _find_by_name(model_dir, name) is None:
            report.issues.append(
                CheckIssue(
                    LEVEL_ERROR,
                    f"外部动画缺失：{name}（动画数据在外部 .anim，缺失即 ERROR #132 崩溃）",
                )
            )


def _check_extension_case(model_dir: Path, report: ImportCheckReport) -> None:
    bad = sorted(
        path.name
        for path in model_dir.rglob("*")
        if path.is_file() and path.suffix != path.suffix.lower()
    )
    if bad:
        listed = ", ".join(bad[:_MAX_LISTED_FILES]) + ("…" if len(bad) > _MAX_LISTED_FILES else "")
        report.issues.append(
            CheckIssue(
                LEVEL_WARNING,
                f"存在 {len(bad)} 个大写扩展名文件（补丁打包要求小写，需 mv -f 改名）：{listed}",
            )
        )


def run_prechecks(model_dir: Path, m2_path: Path, model_name: str) -> ImportCheckReport:
    r"""对选定的主模型执行全部预检。

    Args:
        model_dir: 模型目录（sources/{type}s/{model_folder}）。
        m2_path: 选定的主模型文件。
        model_name: 将写入 YAML 的 MPQ 路径（creature\\...\\x.m2）。

    Returns:
        ImportCheckReport，调用方据 has_errors 决定是否阻断登记。
    """
    report = ImportCheckReport(m2_path=m2_path, model_name=model_name)

    metadata: M2Metadata | None = None
    try:
        metadata = read_m2_metadata(m2_path)
    except (OSError, ValueError) as exc:
        report.issues.append(CheckIssue(LEVEL_ERROR, f"M2 解析失败：{exc}"))

    if metadata is not None:
        _check_skin(metadata, report)
        _check_textures(model_dir, metadata, report)
        _check_external_anims(model_dir, m2_path, report)
        if metadata.partial:
            report.issues.append(
                CheckIssue(
                    LEVEL_WARNING,
                    f"M2 版本 {metadata.version} 未经验证，"
                    f"仅完成基础解析（{metadata.partial_reason}）",
                )
            )

    _check_extension_case(model_dir, report)
    return report
