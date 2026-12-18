export interface DropInfo {
  source?: "creature" | "gameobject";
  entry: number | null;
  instance: string | null;
  boss: string | null;
  rate: number | null;
}

export interface OfficialDbInfo {
  name: string | null;
  spell_icon_name: string | null;
  icon_name: string | null;
  spell_wowhead_url: string | null;
  item_wowhead_url: string | null;
  npc_wowhead_url: string | null;
}

export interface DbcInfo {
  creature_model_data: Record<string, unknown>;
  creature_display_info: Record<string, unknown>;
  spell: Record<string, unknown>;
  item: Record<string, unknown>;
}

export interface DbInfo {
  creature_template: Record<string, unknown>;
  creature_model_info: Record<string, unknown>;
  item_template: Record<string, unknown>;
}

export interface VehicleAccessory {
  accessory_entry: number;
  seat_id: number;
  minion: number;
  summontype: number;
  summontimer: number;
}

export interface VehicleConfig {
  vehicle_id: number;
  seat_ids: number[];
  spellclick_spell_id: number;
  accessories: VehicleAccessory[];
}

/** 客户端实测状态：待调试 / 调试通过 / 调试不通过 */
export type DebugStatus = "pending" | "passed" | "failed";

/** 补丁添加状态：未添加 / 测试添加（仅进补丁包测试）/ 正式添加（随游戏补丁发布） */
export type AddedStatus = "not_added" | "testing" | "official";

/** 资源阶段（展示态）：候选 / 测试中 / 已上线 / 已下架 / 已淘汰；发布资格只看 in_lineup */
export type ResourceStage =
  "candidate" | "testing" | "shipped" | "retired" | "eliminated";

/** 批次身份：staging = 调试构建；production = 发布构建（唯一可 publish 的来源） */
export type BatchMode = "staging" | "production";

export type ResourceType = "mount" | "pet" | "npc";

export interface ResourceBase {
  id: number;
  resource_type: ResourceType;
  model_folder: string;
  name: string;
  preview_image: string | null;
  debug_status: DebugStatus;
  added_status: AddedStatus;
  /** 发布阵容：唯一发布门（debug passed ∧ added testing/official） */
  in_lineup: boolean;
  stage: ResourceStage;
  stage_label: string;
  created_at: string | null;
  updated_at: string | null;
  notes?: string | null;
  drop: DropInfo;
  official_db: OfficialDbInfo;
  dbc: DbcInfo;
  db: DbInfo;
  tags?: string[];
  duplicate_issues?: DuplicateIssue[];
}

export interface MountResource extends ResourceBase {
  resource_type: "mount";
  mount_type?: string | null;
  star_rating?: string | null;
  subtype?: string | null;
  special_features?: string[];
  vehicle?: VehicleConfig | null;
}

export interface PetResource extends ResourceBase {
  resource_type: "pet";
  rarity?: string | null;
  pet_type?: string | null;
  subtype?: string | null;
}

export interface NpcResource extends ResourceBase {
  resource_type: "npc";
  rarity?: string | null;
  npc_type?: string | null;
  subtype?: string | null;
}

export type Resource = MountResource | PetResource | NpcResource;

export interface ResourceUpdate {
  name?: string | null;
  icon_name?: string | null;
  spell_icon_name?: string | null;
  spell_wowhead_url?: string | null;
  item_wowhead_url?: string | null;
  notes?: string | null;
  mount_type?: string | null;
  star_rating?: string | null;
  subtype?: string | null;
  special_features?: string[];
  vehicle?: VehicleConfig | null;
  rarity?: string | null;
  pet_type?: string | null;
  npc_type?: string | null;
  tags?: string[];
  drop?: Partial<DropInfo>;
  dbc_item?: Record<string, unknown>;
  dbc_spell?: Record<string, unknown>;
  dbc_creature_model_data?: Record<string, unknown>;
  dbc_creature_display_info?: Record<string, unknown>;
  db_item_template?: Record<string, unknown>;
  db_creature_template?: Record<string, unknown>;
  debug_status?: DebugStatus;
  added_status?: AddedStatus;
}

export interface DuplicateIssueResource {
  id: number;
  resource_type: ResourceType;
  model_folder: string;
  name: string | null;
}

export interface DuplicateIssue {
  field: string;
  value: number;
  resources: DuplicateIssueResource[];
}

export interface PaginatedResources {
  total: number;
  page: number;
  page_size: number;
  items: Resource[];
}

export interface AssetFile {
  name: string;
  relative_path: string;
  file_type: string;
}

export interface ResourceAssets {
  model_folder: string;
  resource_dir: string;
  exists: boolean;
  m2_files: AssetFile[];
  texture_files: AssetFile[];
  image_files: AssetFile[];
  icon_files: AssetFile[];
  matched_textures: AssetFile[];
  anim_files: AssetFile[];
}

export interface ModelPreview {
  model_folder: string;
  resource_type: string;
  status: "available" | "skin_missing" | "not_found";
  m2_files: string[];
  main_m2: string;
  skin_files: string[];
  blp_files: string[];
  anim_files: string[];
  metadata: Record<string, unknown> | null;
}

export interface PatchJob {
  job_id: string;
  created_at: string;
  created_by: string;
  resource_type: string;
  resource_id: number;
  resource_name: string;
  resource_model_folder: string;
  status: "requested" | "generated" | "applied" | "failed";
  updated_at: string | null;
  artifacts: {
    // 后端 job.json 的 sql_files 等值为数组，此处只透传不约束结构
    output: Record<string, unknown>;
  };
  /** 是否查得到校验报告（试运行与从未构建的任务为 false） */
  has_validation_report: boolean;
  completed_at: string | null;
  summary: string | null;
}

/* ---------- 生产流程：预览 / 流程状态 / 校验报告 / 计划 / 产物 ---------- */

export interface PreviewIssue {
  severity: "error" | "warning";
  code: string;
  message: string;
  expected?: unknown;
  actual?: unknown;
}

export interface PreviewAssetFile {
  name: string;
  relative_path: string;
  file_type: string;
}

export interface PreviewAssets {
  model_folder: string;
  source_dir: string | null;
  exists: boolean;
  model_name: string | null;
  m2_files: PreviewAssetFile[];
  blp_files: PreviewAssetFile[];
  matched_textures: PreviewAssetFile[];
  icon_files: PreviewAssetFile[];
}

export interface DbcPlanOperation {
  action: "add" | "edit";
  record_id: number;
  reason: string;
  fields: Record<string, unknown>;
}

export interface DbcPlanFile {
  dbc_file: string;
  operations: DbcPlanOperation[];
}

export interface DbcPlan {
  source_dbc_dir: string;
  output_dbc_dir: string;
  spell_profile: Record<string, unknown>;
  plans: DbcPlanFile[];
}

export interface SqlPlanTable {
  name: string;
  operation: string;
  records: Record<string, unknown>[];
}

export interface SqlPlan {
  target_database: string;
  output_sql_file: string;
  tables: SqlPlanTable[];
}

export interface RelationshipFieldOut {
  source: "dbc" | "db";
  table: string;
  field: string;
  value?: unknown;
}

export interface RelationshipRuleOut {
  key: string;
  name: string;
  description: string;
  fields: RelationshipFieldOut[];
}

export interface RelationshipCheckOut {
  rule: RelationshipRuleOut;
  status: "ok" | "mismatch" | "missing";
  values: RelationshipFieldOut[];
  common_value?: unknown;
}

export interface DuplicateIssueOut {
  field: string;
  value: number;
  resources: {
    id: number;
    resource_type: string;
    model_folder: string;
    name: string | null;
  }[];
}

export interface RequiredFieldsReport {
  missing: { path: string; label: string }[];
  ok: boolean;
}

export interface MountPatchPreview {
  resource_type: string;
  resource_id: number;
  resource_name: string;
  model_folder: string;
  dbc_plan: DbcPlan;
  sql_plan: SqlPlan;
  assets: PreviewAssets;
  relationships: RelationshipCheckOut[];
  duplicates: DuplicateIssueOut[];
  required_fields: RequiredFieldsReport;
  issues: PreviewIssue[];
  ready: boolean;
}

export interface ResourceRelationshipReport {
  resource_type: string;
  resource_id: number;
  overall_status: "ok" | "mismatch" | "missing";
  relationships: RelationshipCheckOut[];
  duplicates: DuplicateIssueOut[];
  required_fields: RequiredFieldsReport;
}

export interface FlowStepState {
  step_id: string;
  index: number;
  status: "pending" | "active" | "done" | "blocked";
  completed: boolean;
  message: string | null;
  details?: Record<string, unknown> | null;
}

export interface ResourceFlowState {
  resource_type: string;
  resource_id: number;
  current_step_id: string;
  current_step_index: number;
  completed: boolean;
  steps: FlowStepState[];
  job: PatchJob | null;
  validation_passed: boolean | null;
}

export interface ValidationCheckOut {
  name: string;
  passed: boolean;
  severity: "error" | "warning";
  expected?: unknown;
  actual?: unknown;
  message: string;
}

export interface ValidationJobOut {
  job_id: string;
  mount_name: string;
  passed: boolean;
  checks: ValidationCheckOut[];
}

export interface ValidationReportOut {
  batch: string | null;
  generated_at: string | null;
  batch_size: number;
  job_ids: string[];
  all_passed: boolean;
  path: string | null;
  jobs: ValidationJobOut[];
}

export interface JobPlansOut {
  job_id: string;
  source: "stored" | "live";
  dbc_plan: DbcPlan;
  sql_plan: SqlPlan;
  assets: Record<string, unknown>;
}

export interface ArtifactEntry {
  kind: string;
  label: string;
  path: string | null;
  url: string | null;
  exists: boolean;
  is_dir: boolean;
  size_bytes: number | null;
}

export interface JobArtifactsOut {
  job_id: string;
  batch: string | null;
  entries: ArtifactEntry[];
}

export interface SystemInfo {
  paths: {
    project_root: string;
    data_dir: string;
    resources_dir: string;
    sources_dir: string;
    workspace_dir: string;
    patch_jobs_dir: string;
    acore_sql_updates_dir: string | null;
    logs_dir: string;
    db_file: string;
  };
  counts: { mounts: number; pets: number; npcs: number };
  health: { registry_exists: boolean; db_exists: boolean };
}

export interface Paginated<T> {
  total: number;
  page: number;
  page_size: number;
  items: T[];
}

export interface ItemDisplayInfoEntry {
  id: number;
  icon_name: string | null;
}

export interface ItemDisplayInfoPage {
  items: ItemDisplayInfoEntry[];
  total: number;
}

export interface DbcFieldDef {
  name: string;
  type: string;
}

export interface DbcFileInfo {
  name: string;
  size: number;
  mtime: string;
  record_count: number | null;
  schema_registered: boolean;
  header: {
    magic: string;
    record_count: number;
    field_count: number;
    record_size: number;
    string_block_size: number;
  } | null;
}

export interface DbcFilesPage {
  total: number;
  base_dir?: string;
  items: DbcFileInfo[];
}

export interface DbcSourceResource {
  id: number | null;
  type: string;
  name: string | null;
  model_folder: string | null;
}

export interface DbcAnnotation {
  record_id: number;
  resources: DbcSourceResource[];
}

export type DbcRecordRow = { _record_id: number; _index: number } & Record<
  string,
  unknown
>;

export interface DbcRecordsPage {
  total: number;
  page: number;
  page_size: number;
  items: DbcRecordRow[];
  fields: DbcFieldDef[];
  annotations: DbcAnnotation[];
}

export interface DbcRecordField {
  name: string;
  type: string;
  value: unknown;
}

export interface DbcRecordDetail {
  file: string;
  record_id: number;
  index: number;
  fields: DbcRecordField[];
  resources: DbcSourceResource[];
}

export interface MpqArchiveItem {
  name: string;
  batch: string;
  source: "mpq" | "dist";
  rel_path: string;
  abs_path?: string;
  size: number;
  mtime: string;
  obfuscation: string | null;
  file_count: number | null;
  has_manifest: boolean;
  has_changelog: boolean;
  published: boolean;
  /** null = 分层上线前的历史批次，按 staging 对待 */
  mode: BatchMode | null;
}

export interface MpqArchivesPage {
  total: number;
  items: MpqArchiveItem[];
}

export interface MpqFileEntry {
  name: string;
  path: string;
  type: "dir" | "file";
  size?: number | null;
  kind?: string | null;
  file_count?: number;
}

export interface MpqFilesPage {
  archive: string;
  rel_path: string;
  source: string;
  obfuscation: string | null;
  total_files: number;
  prefix?: string;
  truncated?: boolean;
  entries: MpqFileEntry[];
  archive_info?: Record<string, string>;
}

export interface MpqFilePreview {
  kind: "text" | "blp" | "dbc" | "binary";
  path: string;
  size: number;
  cache_path: string | null;
  cache_abs_path?: string | null;
  content?: string;
  preview_url?: string;
  download_url?: string;
}

export interface MpqChangelog {
  archive: string;
  batch: string;
  content: string;
}

export interface AiConfig {
  configured: boolean;
  base_url: string;
  model: string;
  protocol: "openai" | "anthropic";
  api_key_masked: string | null;
  timeout_seconds: number;
  max_tokens: number;
  enabled: boolean;
  last_tested_at: string | null;
  last_test_status: string | null;
  last_test_error: string | null;
}

export interface AiConfigUpdateRequest {
  base_url: string;
  model: string;
  protocol: "openai" | "anthropic";
  api_key?: string;
  clear_api_key?: boolean;
  timeout_seconds: number;
  max_tokens: number;
  enabled: boolean;
}

export interface AiConfigTestResult {
  ok: boolean;
  error: string | null;
  tested_at: string;
}
