import { useCallback, useEffect, useState } from "react";
import {
  ALWAYS_VISIBLE,
  type ResourceColumnKey,
  defaultHiddenColumns,
  loadHiddenColumns,
  saveHiddenColumns,
} from "@/features/resources/lib/tableColumns";

export function useResourceColumnVisibility(type: string) {
  const [hidden, setHidden] = useState<ResourceColumnKey[]>(() => loadHiddenColumns(type));

  // 页签切换类型时重读该类型的持久化配置
  useEffect(() => {
    setHidden(loadHiddenColumns(type));
  }, [type]);

  const update = useCallback(
    (next: ResourceColumnKey[]) => {
      setHidden(next);
      saveHiddenColumns(type, next);
    },
    [type],
  );

  const toggle = useCallback(
    (key: ResourceColumnKey) => {
      update(hidden.includes(key) ? hidden.filter((k) => k !== key) : [...hidden, key]);
    },
    [hidden, update],
  );

  const reset = useCallback(() => update(defaultHiddenColumns(type)), [type, update]);

  const isVisible = useCallback(
    (key: ResourceColumnKey) => ALWAYS_VISIBLE.includes(key) || !hidden.includes(key),
    [hidden],
  );

  return { hidden, toggle, reset, isVisible };
}
