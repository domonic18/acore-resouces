"""文件大小棘轮：阈值 py 350 / ts(x) 300 / css 400，基线只记录当前超标文件。

用法（仓库根目录执行）：
  python scripts/check_file_sizes.py                    # 校验，CI 与本地同一入口
  python scripts/check_file_sizes.py --update-baseline  # 下调基线（只降不升）

失败条件：出现基线外的新超标文件，或基线内文件行数超过记录值；基线里残留
已不存在 / 已降到阈值以下的路径也失败（移动或拆分后必须刷新基线）。
--update-baseline 会登记新超标文件、下调已缩小的记录、删除过期记录，但拒绝
抬高任何已有记录——变大只能先拆分，或经用户裁定手改基线。

范围是生产代码（backend/app、tools/m2conv、apps/web/src、apps/desktop/src）；
测试文件与 .d.ts 生成物不计数。
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
BASELINE_PATH = REPO_ROOT / "scripts" / "file-size-baseline.json"

THRESHOLDS = {".py": 350, ".ts": 300, ".tsx": 300, ".css": 400}
SCAN_ROOTS = {
    ".py": ("backend/app", "tools/m2conv"),
    ".ts": ("apps/web/src", "apps/desktop/src"),
    ".tsx": ("apps/web/src",),
    ".css": ("apps/web/src",),
}
SKIP_DIR_NAMES = {"__pycache__", "node_modules", "dist", "tests"}
SKIP_FILE_SUFFIXES = (".d.ts", ".test.ts", ".test.tsx")


def count_lines(path: Path) -> int:
    with path.open("rb") as handle:
        return sum(1 for _ in handle)


def collect_sizes() -> dict[str, int]:
    sizes: dict[str, int] = {}
    for suffix, roots in SCAN_ROOTS.items():
        for root in roots:
            for path in sorted((REPO_ROOT / root).rglob(f"*{suffix}")):
                relative = path.relative_to(REPO_ROOT)
                if SKIP_DIR_NAMES & set(relative.parts):
                    continue
                if relative.name.endswith(SKIP_FILE_SUFFIXES):
                    continue
                sizes[relative.as_posix()] = count_lines(path)
    return sizes


def load_baseline() -> dict[str, int]:
    if not BASELINE_PATH.exists():
        return {}
    data = json.loads(BASELINE_PATH.read_text(encoding="utf-8"))
    return {str(k): int(v) for k, v in data["files"].items()}


def write_baseline(files: dict[str, int]) -> None:
    payload = {"files": dict(sorted(files.items()))}
    BASELINE_PATH.write_text(
        json.dumps(payload, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )


def threshold_of(path: str) -> int:
    for suffix, threshold in THRESHOLDS.items():
        if path.endswith(suffix):
            return threshold
    raise ValueError(f"不在扫描范围内的文件类型：{path}")


def update_baseline(sizes: dict[str, int], baseline: dict[str, int]) -> dict[str, int]:
    over = {p: n for p, n in sizes.items() if n > threshold_of(p)}
    raised = {p: (baseline[p], over[p]) for p in over if p in baseline and over[p] > baseline[p]}
    if raised:
        lines = [f"  {p} {old} -> {new}" for p, (old, new) in sorted(raised.items())]
        raise RuntimeError("拒绝抬高基线（只降不升），先拆分这些文件：\n" + "\n".join(lines))
    return over


def report(sizes: dict[str, int], baseline: dict[str, int]) -> list[str]:
    over = {p: n for p, n in sizes.items() if n > threshold_of(p)}
    problems: list[str] = []
    for path, lines in sorted(over.items()):
        recorded = baseline.get(path)
        if recorded is None:
            problems.append(f"  新超标  {path} {lines} > {threshold_of(path)}")
        elif lines > recorded:
            problems.append(f"  超基线  {path} {lines} > {recorded}")
    for path in sorted(set(baseline) - set(over)):
        problems.append(f"  已过期  {path}（已拆分 / 已移动，刷新基线）")

    print(
        f"文件大小棘轮：py 350 / ts,tsx 300 / css 400；超标 {len(over)} 个，基线 {len(baseline)} 条"
    )
    if problems:
        print("FAIL")
        problems_str = "\n".join(problems)
        print(f"{problems_str}\n拆分后运行 python scripts/check_file_sizes.py --update-baseline")
    else:
        print("PASS：全部在基线内")
    return problems


def main(argv: list[str]) -> int:
    if len(argv) > 1 or (argv and argv[0] != "--update-baseline"):
        print(__doc__, file=sys.stderr)
        return 2
    sizes = collect_sizes()
    baseline = load_baseline()
    if argv:
        try:
            baseline = update_baseline(sizes, baseline)
        except RuntimeError as error:
            print(f"FAIL\n{error}", file=sys.stderr)
            return 1
        write_baseline(baseline)
        print(f"基线已写入 {BASELINE_PATH.relative_to(REPO_ROOT).as_posix()}（{len(baseline)} 条）")
    return 1 if report(sizes, baseline) else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
