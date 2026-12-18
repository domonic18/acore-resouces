import { Link } from "react-router-dom";
import { ArrowLeft, Save } from "lucide-react";
import type { ResourceDetailPageState } from "@/features/resources/hooks/useResourceDetailPage";

interface DetailHeaderProps {
  backTo: ResourceDetailPageState["backTo"];
  backState: ResourceDetailPageState["backState"];
  canWrite: boolean;
  hasChanges: boolean;
  isSaving: boolean;
  saveError: string | null;
  onSave: () => void;
}

export function DetailHeader({
  backTo,
  backState,
  canWrite,
  hasChanges,
  isSaving,
  saveError,
  onSave,
}: DetailHeaderProps) {
  return (
    <>
      <header className="topbar">
        <div className="flex items-center gap-3">
          <Link to={backTo} state={backState} className="btn btn-sm btn-ghost">
            <ArrowLeft className="h-4 w-4" /> 返回列表
          </Link>
          <h1 className="page-title">编辑资源</h1>
        </div>
        <div className="topbar-actions">
          {canWrite && (
            <>
              <button className="btn btn-danger" disabled title="删除功能开发中">
                删除
              </button>
              <button
                className="btn btn-success"
                disabled={!hasChanges || isSaving}
                onClick={onSave}
              >
                <Save className="h-4 w-4" />
                {isSaving ? "保存中..." : "保存"}
              </button>
            </>
          )}
        </div>
      </header>

      {saveError && (
        <div className="mb-4 rounded-md border border-danger/30 bg-danger/10 px-4 py-2 text-sm text-danger">
          {saveError}
        </div>
      )}
    </>
  );
}
