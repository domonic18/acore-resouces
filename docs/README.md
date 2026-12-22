# 文档目录

本目录存放 `acore-resouces` 资源管理系统的设计方案，分为 **需求（requirement）**、
**策划（game-design）**、**架构（arch）**、**流程（workflows）**、**参考资料（references）** 等几类。

> 需求与策划分开维护：requirement 只描述「对系统的需求」（做什么功能），
> game-design 描述「策划 / 测试 / 运营游戏的方案」（游戏内怎么玩、怎么投放）。
>
> `plan/` 为本地过渡性文档目录，不入 Git（见 `.gitignore`）；
> `references/` 为本地参考资料目录（`06资源DBC与SQL实现参考.md` 为历史遗留的已跟踪例外）。
> Agent 执行类工作流由 `.claude/skills/` 管理（skill 共享参考在 `.claude/skills/references/`），
> `workflows/` 仅保留被代码锚定的领域流程文档。

## 文档结构

```
docs/
├── requirement/                    # 需求文档：对系统的需求（做什么）
│   └── 资源管理系统需求v1.0.md
├── game-design/                    # 策划文档：游戏玩法/投放/运营方案
│   ├── WLK坐骑测试计划.md          # 论坛测试计划（patch-zhCN-6）；掉落总表/掉率以飞书「WLK 掉落总表」为准
│   └── 坐骑功能玩法策略方案.md
├── arch/                           # 架构文档：描述“怎么做”
│   ├── 01整体架构设计.md
│   ├── 02数据存储设计.md
│   ├── 03Agent交互架构.md
│   ├── 04模型与贴图渲染架构.md
│   ├── 05DBC维护与同步方案.md
│   ├── 06坐骑调试与发布分层方案.md  # 调试/发布分层（staging vs production）
│   ├── 07代码规范与工程基线.md      # 目录/命名/文件大小/常量/契约/测试/门禁的单一真相源
│   └── 08变装资源管理方案.md        # 变装（mod-costumes）资源类型、物品规范、管线与投放策划（P0 已实施）
├── plan/                           # 过渡性计划文档（本地维护，不入 Git）
├── prototypes/                     # 早期 HTML 原型（历史参考，实际以 apps/web 为准）
├── references/                     # 参考资料（本地维护，06 为已跟踪例外）
│   └── 06资源DBC与SQL实现参考.md
├── workflows/                      # 领域流程手册（被代码/测试锚定，不得随意移动）
│   ├── 01坐骑生产流程总纲.md       # 加一只新坐骑的完整流程（9 步）
│   ├── 02坐骑特性附录.md           # 7 个特殊功能的制作方法
│   └── 03变装生产流程.md           # 变装（costume）相对坐骑流程的差异与调试验收
└── README.md                       # 本文件
```

## 快速导航

| 你想了解什么 | 阅读文档 |
|-------------|---------|
| **怎么加一只新坐骑** | **[`workflows/01坐骑生产流程总纲.md`](./workflows/01坐骑生产流程总纲.md)** |
| **怎么加一款变装** | **[`workflows/03变装生产流程.md`](./workflows/03变装生产流程.md)**（设计见 [`arch/08变装资源管理方案.md`](./arch/08变装资源管理方案.md)） |
| 特殊功能坐骑怎么做（多人骑乘/水面/水下/采集/变色/拍卖行/商人修理） | [`workflows/02坐骑特性附录.md`](./workflows/02坐骑特性附录.md) |
| 系统需要实现哪些功能 | [`requirement/资源管理系统需求v1.0.md`](./requirement/资源管理系统需求v1.0.md) |
| WLK 坐骑掉落安排与掉率 | 飞书表格「WLK 掉落总表」（唯一真相源，不在仓库内：`W7RSssTzehi8fVtwKjIc3Tofneg` / 工作表 `2Ulvkk`）；落地 SQL 在 MCC `updates/wlk/` 与 `updates/mounts/` |
| 坐骑玩法还能怎么扩展 | [`game-design/坐骑功能玩法策略方案.md`](./game-design/坐骑功能玩法策略方案.md) |
| 系统的技术选型、模块划分、部署架构 | [`arch/01整体架构设计.md`](./arch/01整体架构设计.md) |
| 数据模型、字段映射、数据库表结构 | [`arch/02数据存储设计.md`](./arch/02数据存储设计.md) |
| Agent 如何读取和操作资源、CLI/REST 接口设计 | [`arch/03Agent交互架构.md`](./arch/03Agent交互架构.md) |
| `.m2`/`.blp` 渲染与 3D 预览方案 | [`arch/04模型与贴图渲染架构.md`](./arch/04模型与贴图渲染架构.md) |
| 使用 Blender + `m2conv` 编辑 `.m2` 模型（挂点/骨骼/顶点） | [`tools/m2conv/README.md`](../tools/m2conv/README.md) |
| DBC 维护职责划分、补丁生成、两层发布与部署同步 | [`arch/05DBC维护与同步方案.md`](./arch/05DBC维护与同步方案.md) |
| 坐骑调试构建与发布构建分层：YAML 状态门、产物归属、loot 删除语义（已实施，设计依据） | [`arch/06坐骑调试与发布分层方案.md`](./arch/06坐骑调试与发布分层方案.md) |
| 代码放哪、怎么命名、文件多大要拆、常量放哪、前后端类型怎么生成、提交与 PR 规则 | **[`arch/07代码规范与工程基线.md`](./arch/07代码规范与工程基线.md)** |
| 变装功能：物品口径、costume 资源模型、管线、模型与投放策划 | [`arch/08变装资源管理方案.md`](./arch/08变装资源管理方案.md) |
| 自定义物品：item 资源模型、获取渠道、发布链接线、手写 SQL 退役、与 wowdb 联动分期 | [`arch/09物品资源管理方案.md`](./arch/09物品资源管理方案.md) |
| 坐骑/宠物/NPC 所需的 DBC 文件、字段与 SQL 实现清单 | [`references/06资源DBC与SQL实现参考.md`](./references/06资源DBC与SQL实现参考.md) |

## 流程文档与代码的对应关系

流程的步骤目录在三个地方保持一致，改动任意一处都要同步另外两处
（`backend/tests/unit/test_flow_steps.py` 会断言它们不漂移）：

| 位置 | 内容 |
|---|---|
| `docs/workflows/01坐骑生产流程总纲.md` | 人类可读的流程说明与各步锚点 |
| `backend/app/schemas/flow.py` | `FLOW_STEP_IDS` —— 步骤 id 列表与状态推导 |
| `apps/web/src/features/resources/lib/patch-flow.ts` | `PATCH_FLOW_STEPS` —— 前端步骤目录 |

## workflows 与 .claude/skills 的分工

- **`workflows/`**：领域知识文档（怎么做坐骑、特性原理），被前端/后端代码与测试锚定，属于项目资产。
- **`.claude/skills/`**：Agent 执行指令（让 Claude 按步骤操作的 skill），执行所需的共享工作流
  参考放在 `.claude/skills/references/`（如资源数据补全工作流，供三个 enrich skill 共用）。

## 相关项目

- `wow-dbc`（原始 DBC 仓库）：`data/wow-dbc`
- `wow-dbc-tool`：`tools/wow-dbc-tool`
- `wow-mpq-cli`：`tools/wow-mpq-cli`
- `m2conv`（M2↔m2i / Blender 模型编辑工具）：[`tools/m2conv/README.md`](../tools/m2conv/README.md)
- `acore-deploy`：`/Users/deadwalk/Workspace/acore-deploy`
