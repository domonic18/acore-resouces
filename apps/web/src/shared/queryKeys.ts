/**
 * TanStack Query 查询键单一来源：所有 useQuery / invalidateQueries / setQueryData
 * 统一经此工厂生成，禁止在调用处内联数组字面量。
 */
export const queryKeys = {
  accounts: {
    all: () => ["accounts"] as const,
    list: (search: string) => ["accounts", search] as const,
  },
  auth: {
    ssoStatus: () => ["auth", "sso-status"] as const,
  },
  dbc: {
    files: () => ["dbc", "files"] as const,
    records: (file: string | null, params: object) => ["dbc", "records", file, params] as const,
    record: (file: string | null, recordId: number | null) =>
      ["dbc", "record", file, recordId] as const,
    itemDisplayInfo: (search: string) => ["dbc", "item-display-info", search] as const,
    itemDisplayInfoItem: (id: number | null) => ["dbc", "item-display-info-item", id] as const,
  },
  dist: {
    tree: () => ["dist", "tree"] as const,
    changelog: (batch: string | null) => ["dist", "changelog", batch] as const,
    adminBatches: () => ["dist", "admin-batches"] as const,
  },
  files: {
    tree: (root: string, depth: number) => ["file-tree", root, depth] as const,
    /** 顶层目录树全部查询（各根 / 各深度）的失效前缀 */
    trees: () => ["file-tree"] as const,
    children: (root: string, path: string) => ["file-tree-children", root, path] as const,
    /** 懒加载子节点查询的失效前缀 */
    childrenAll: () => ["file-tree-children"] as const,
    folderModelPreview: (modelFolder: string | undefined, resourceType: string | undefined) =>
      ["folder-model-preview", modelFolder, resourceType] as const,
    folderModelPreviews: () => ["folder-model-preview"] as const,
    impact: (root: string, path: string | null) => ["file-impact", root, path] as const,
  },
  mpq: {
    archives: () => ["mpq", "archives"] as const,
    files: (archive: string | null, params: object) => ["mpq", "files", archive, params] as const,
    file: (archive: string | null, path: string | null) => ["mpq", "file", archive, path] as const,
    dbcRecords: (archive: string | null, path: string | null, params: object) =>
      ["mpq", "dbc-records", archive, path, params] as const,
    dbcRecord: (archive: string | null, path: string | null, recordId: number | null) =>
      ["mpq", "dbc-record", archive, path, recordId] as const,
    changelog: (archive: string | null) => ["mpq", "changelog", archive] as const,
  },
  patches: {
    /** 任务列表失效前缀（与 mountJobs 不同族，保持既有失效语义） */
    jobs: () => ["patch-jobs"] as const,
    /** 批次列表失效前缀 */
    batches: () => ["patch-batches"] as const,
    mountJobs: () => ["mount-patch-jobs"] as const,
    preview: (resourceType: string, resourceId: number | null) =>
      ["patch-preview", resourceType, resourceId] as const,
    /** 补丁预检查询的失效前缀 */
    previews: () => ["patch-preview"] as const,
  },
  resources: {
    /** 全部资源列表的失效前缀 */
    allLists: () => ["resources-all"] as const,
    list: (typeParam: string) => ["resources-all", typeParam] as const,
    detail: (resourceType: string, resourceId: number) =>
      ["resource", resourceType, resourceId] as const,
    /** 单资源详情 / 资产 / 预览 / 关联 / 流程查询的失效前缀 */
    details: () => ["resource"] as const,
    assets: (resourceType: string, resourceId: number) =>
      ["assets", resourceType, resourceId] as const,
    assetsAll: () => ["assets"] as const,
    modelPreview: (modelFolder: string | undefined, resourceType: string | undefined) =>
      ["model-preview", modelFolder, resourceType] as const,
    modelPreviews: () => ["model-preview"] as const,
    resourcePreview: (resourceType: string, resourceId: number) =>
      ["resource-model-preview", resourceType, resourceId] as const,
    resourcePreviews: () => ["resource-model-preview"] as const,
    count: (type: string) => ["count", type] as const,
    stats: (type: string) => ["stats", type] as const,
    statsPending: (type: string) => ["stats", type, "pending"] as const,
    recent: (type: string) => ["recent", type] as const,
    recents: () => ["recent"] as const,
    icons: () => ["icons"] as const,
    fieldReference: (resourceType: string) => ["field-reference", resourceType] as const,
    relationships: (resourceType: string, resourceId: number | null) =>
      ["resource-relationships", resourceType, resourceId] as const,
    relationshipsAll: () => ["resource-relationships"] as const,
    flow: (resourceType: string, resourceId: number | null) =>
      ["resource-flow", resourceType, resourceId] as const,
    flowsAll: () => ["resource-flow"] as const,
  },
  settings: {
    aiConfig: () => ["ai-config"] as const,
  },
  system: {
    info: () => ["system-info"] as const,
  },
  userGroups: {
    all: () => ["user-groups"] as const,
  },
};
