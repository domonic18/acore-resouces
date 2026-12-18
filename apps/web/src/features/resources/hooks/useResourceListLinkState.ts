import { useLocation } from "react-router-dom";

/** 列表 → 详情跳转的链接状态：携带来源位置并在点击时记录滚动位置（返回列表时恢复） */
export function useResourceListLinkState() {
  const location = useLocation();
  const saveScrollAndNavigate = () => {
    sessionStorage.setItem("resourceListScrollY", String(window.scrollY));
  };
  return { listState: { from: location }, saveScrollAndNavigate };
}
