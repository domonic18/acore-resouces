/** TanStack Query 全局默认参数与共享 staleTime 档位（毫秒）。 */
export const STALE_TIME = {
  /** 高频状态：资源列表页补丁任务（10s） */
  short: 10_000,
  /** 玩家下载树（15s） */
  dist: 15_000,
  /** 账号列表 / 补丁预览 / 关联校验（30s） */
  medium: 30_000,
  /** 常规查询（60s，同时是 QueryClient 默认值） */
  default: 60_000,
  /** 低频元数据：DBC / MPQ 列表、ItemDisplayInfo、文件子目录（5 分钟） */
  long: 5 * 60 * 1000,
};

/** main.tsx 创建 QueryClient 时的全局默认查询选项。 */
export const QUERY_DEFAULTS = {
  retry: 1,
  staleTime: STALE_TIME.default,
};
