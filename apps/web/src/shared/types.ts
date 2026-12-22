/**
 * 后端 API 契约类型的薄映射：所有字段来自 openapi-typescript 生成的 `api-schema.d.ts`
 * （`npm run gen:api` 由 backend/openapi.json 重新生成），本文件只做命名别名，禁止手写字段。
 */
import type { components } from "@/shared/api-schema";

type S = components["schemas"];

/**
 * 响应模型的深度必选视图：FastAPI 以 response_model 序列化时总会输出全部字段，
 * OpenAPI 却因 Pydantic 默认值把其中一部分标成可选。不套用于 exclude_unset 路由
 * 的响应（ModelPreview / MpqFilesPage / MpqFilePreview）；带索引签名的
 * extra=allow 模型原样保留，避免映射丢失键类型。
 */
type Serialized<T> = T extends readonly (infer U)[]
  ? Serialized<U>[]
  : T extends object
    ? string extends keyof T
      ? T
      : { [K in keyof T]-?: Serialized<Exclude<T[K], undefined>> }
    : T;

/* ---------- 枚举 / 判别字段（从生成的模型字段派生，不重复声明字面量） ---------- */

/** 客户端实测状态：待调试 / 调试通过 / 调试不通过 */
export type DebugStatus = S["DebugStatus"];
/** 补丁添加状态：未添加 / 测试添加 / 正式添加 */
export type AddedStatus = S["AddedStatus"];
/** 资源阶段（展示态）：候选 / 测试中 / 已上线 / 已下架 / 已淘汰 */
export type ResourceStage = S["MountOut"]["stage"];
/** 批次身份：staging = 调试构建；production = 发布构建 */
export type BatchMode = NonNullable<S["MpqArchiveItem"]["mode"]>;
export type ResourceType = S["ModelPreviewOut"]["resource_type"];

/* ---------- 资源域 ---------- */

export type MountResource = Serialized<S["MountOut"]>;
export type PetResource = Serialized<S["PetOut"]>;
export type NpcResource = Serialized<S["NpcOut"]>;
export type CostumeResource = Serialized<S["CostumeOut"]>;
export type ItemResource = Serialized<S["ItemOut"]>;
export type Resource = MountResource | PetResource | NpcResource | CostumeResource | ItemResource;
export type ResourceAcquisition = ItemResource["acquisition"][number];
export type ResourceLootContent = ItemResource["contents"][number];
export type ResourceUpdate = S["ResourceUpdateRequest"];
export type PaginatedResources = Serialized<S["ResourceListOut"]>;
export type VehicleAccessory = Serialized<S["VehicleAccessory"]>;
export type VehicleConfig = Serialized<S["VehicleConfig"]>;

/* ---------- 预览 / 资源文件 ---------- */

export type AssetFile = Serialized<S["PreviewAssetFile"]>;
export type ResourceAssets = Serialized<S["ResourceAssetsOut"]>;
export type ModelPreview = S["ModelPreviewOut"];
export type TextureSlot = S["TextureSlotOut"];
export type CompositeTextureLayer = S["CompositeLayerOut"];

/* ---------- 资源目录（sources）删除 / 重命名 ---------- */

export type FileRef = Serialized<S["FileRefOut"]>;
export type FileImpact = Serialized<S["FileImpactOut"]>;
export type FileRenameResult = Serialized<S["FileRenameResultOut"]>;
export type FileUpdateFailure = Serialized<S["FileUpdateFailureOut"]>;
export type FileDeleteResult = Serialized<S["FileDeleteResultOut"]>;

/* ---------- 补丁域（只读） ---------- */

export type PatchJob = Serialized<S["PatchJobOut"]>;
export type MountPatchPreview = Serialized<S["MountPatchPreviewOut"]>;
export type RelationshipCheckOut = Serialized<S["RelationshipCheckOut"]>;
export type RelationshipFieldOut = Serialized<S["RelationshipFieldOut"]>;
export type RelationshipRuleOut = Serialized<S["RelationshipRuleOut"]>;
export type ResourceRelationshipReport = Serialized<S["ResourceRelationshipReportOut"]>;
export type ResourceFlowState = Serialized<S["ResourceFlowStateOut"]>;

/* ---------- DBC ---------- */

export type DbcFieldDef = Serialized<S["DbcFieldMeta"]>;
export type DbcFilesPage = Serialized<S["DbcFileListOut"]>;
export type DbcRecordRow = Serialized<S["DbcRecordRow"]>;
export type DbcRecordsPage = Serialized<S["DbcRecordPageAnnotatedOut"]>;
export type DbcRecordDetail = Serialized<S["DbcRecordDetailAnnotatedOut"]>;
export type DbcSourceResource = Serialized<S["DbcRecordResource"]>;
export type DbcAnnotation = Serialized<S["DbcRecordAnnotation"]>;
export type ItemDisplayInfoEntry = Serialized<S["ItemDisplayInfoEntry"]>;
export type ItemDisplayInfoPage = Serialized<S["ItemDisplayInfoPage"]>;

/* ---------- MPQ ---------- */

export type MpqArchiveItem = Serialized<S["MpqArchiveItem"]>;
export type MpqArchivesPage = Serialized<S["MpqArchiveListOut"]>;
export type MpqFileEntry = S["MpqDirEntry"] | S["MpqFileEntry"];
export type MpqFilesPage = S["MpqFilesOut"];
export type MpqFilePreview = S["MpqFilePreviewOut"];
export type MpqChangelog = Serialized<S["MpqChangelogOut"]>;
export type MpqArchiveDeleteOut = Serialized<S["MpqArchiveDeleteOut"]>;
export type MpqObfuscateOut = Serialized<S["MpqObfuscateOut"]>;

/* ---------- 系统 / 设置 ---------- */

export type SystemInfo = Serialized<S["SystemInfoOut"]>;
export type AiConfig = Serialized<S["AiConfigOut"]>;
export type AiConfigUpdateRequest = S["AiConfigUpdateRequest"];
export type AiConfigTestResult = Serialized<S["AiConfigTestOut"]>;

/* ---------- 通用分页容器（各域共享的列表信封） ---------- */

export interface Paginated<T> {
  total: number;
  page: number;
  page_size: number;
  items: T[];
}
