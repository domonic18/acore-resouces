import { Link, Navigate } from "react-router-dom";
import { ArrowLeft } from "lucide-react";
import { useResourceDetailPage } from "@/features/resources/hooks/useResourceDetailPage";
import { DetailHeader } from "@/features/resources/components/resource-detail/DetailHeader";
import { DetailSectionNav } from "@/features/resources/components/resource-detail/DetailSectionNav";
import { DetailSections } from "@/features/resources/components/resource-detail/DetailSections";
import { DetailPickers } from "@/features/resources/components/resource-detail/DetailPickers";
import { ResourceDetailSidebar } from "@/features/resources/components/resource-detail/ResourceDetailSidebar";
import { ResourceFlowStepper } from "@/features/resources/components/resource-detail/ResourceFlowStepper";
import { PatchPreviewPanel } from "@/features/resources/components/resource-detail/PatchPreviewPanel";
import { cn } from "@/shared/utils";

export function ResourceDetailPage() {
  const state = useResourceDetailPage();
  const { typeAllowed, isLoading, error, resource, canWrite, resourceType, resourceId, formState } =
    state;

  if (!typeAllowed) {
    return <Navigate to="/resources" replace />;
  }

  if (isLoading) {
    return (
      <div className="content">
        <p className="text-text-secondary">加载中...</p>
      </div>
    );
  }

  if (error || !resource) {
    return (
      <div className="content">
        <div className="card p-6">
          <Link to={state.backTo} state={state.backState} className="btn btn-sm btn-ghost mb-4">
            <ArrowLeft className="h-4 w-4" /> 返回列表
          </Link>
          <p className="text-danger">{error instanceof Error ? error.message : "资源不存在"}</p>
        </div>
      </div>
    );
  }

  return (
    <div className="content">
      <DetailHeader
        backTo={state.backTo}
        backState={state.backState}
        canWrite={canWrite}
        hasChanges={formState.hasChanges}
        isSaving={state.updateMutation.isPending}
        saveError={state.saveError}
        onSave={() => state.handleSave(resource, formState)}
      />

      {/* viewer 整体只读：fieldset[disabled] 一次禁掉全部输入/按钮/选择器入口（导航栏在外的区域不受影响） */}
      <div className="detail-layout">
        <DetailSectionNav sections={state.navSections} />

        <fieldset
          disabled={!canWrite}
          className={cn("detail-main space-y-4", !canWrite && "viewer-readonly")}
        >
          {state.hasPatchFlow && state.flowQuery.data && (
            <div className="card">
              <div className="card-body">
                <ResourceFlowStepper flow={state.flowQuery.data} />
              </div>
            </div>
          )}

          {state.hasPatchFlow && canWrite && (
            <div className="card">
              <div className="card-header">
                <div className="card-title">补丁预检</div>
                <div className="card-subtitle">创建补丁任务前预览将要写入的 DBC/SQL 记录</div>
              </div>
              <div className="card-body">
                <PatchPreviewPanel resourceType={resourceType} resourceId={resourceId} />
              </div>
            </div>
          )}

          <DetailSections state={state} />
        </fieldset>

        <ResourceDetailSidebar
          resourceType={resourceType}
          resourceId={resourceId}
          assets={state.assets}
          selectedImage={state.selectedImage}
          onSelectImage={state.setSelectedImage}
          allFiles={state.allFiles}
          selectedVariations={state.liveVariations}
          scale={state.liveScale}
          modelName={state.liveModelName}
        />
      </div>

      <DetailPickers state={state} />
    </div>
  );
}
