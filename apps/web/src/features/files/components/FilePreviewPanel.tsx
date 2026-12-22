import { Box, FolderOpen, ImageOff } from "lucide-react";
import { ModelViewer } from "@/components/viewer/ModelViewer";
import { BlpPreviewPanel } from "@/features/files/components/BlpPreviewPanel";
import { useFolderModelPreview } from "@/features/files/hooks/useFolderModelPreview";
import { isImage, isM2 } from "@/features/files/lib/fileTypes";
import type { FileSelection } from "@/features/files/lib/selection";
import { parseModelPath } from "@/shared/files";

/** 资源目录页右侧预览区：按选中文件类型分派图片 / 模型 / 不支持 */
export function FilePreviewPanel({ selection }: { selection: FileSelection }) {
  const { file, texture } = selection;
  const modelInfo = file && isM2(file) ? parseModelPath(file.path) : null;

  const { data: modelPreview, isLoading: modelLoading } = useFolderModelPreview(
    modelInfo?.modelFolder,
    modelInfo?.resourceType,
    !!modelInfo,
  );

  if (!file) {
    return (
      <div className="empty-state h-full">
        <FolderOpen />
        <p>选择一个文件以预览</p>
        <p className="mt-1 text-sm">支持 .blp/.png/.jpg/.webp/.gif 图片和 .m2 模型</p>
      </div>
    );
  }

  if (isImage(file)) {
    return <BlpPreviewPanel path={file.path} name={file.name} />;
  }

  if (isM2(file)) {
    if (!modelInfo) {
      return (
        <div className="empty-state h-full text-danger">
          <Box />
          <p>无法识别该模型路径</p>
        </div>
      );
    }

    if (modelLoading) {
      return (
        <div className="empty-state h-full">
          <div className="h-8 w-8 animate-spin rounded-full border-2 border-accent border-t-transparent" />
          <p className="mt-3 text-sm">加载模型预览...</p>
        </div>
      );
    }

    if (!modelPreview || modelPreview.status === "not_found") {
      return (
        <div className="empty-state h-full text-danger">
          <Box />
          <p>模型暂不可用</p>
          <p className="mt-1 text-sm text-text-tertiary">状态：{modelPreview?.status || "未知"}</p>
        </div>
      );
    }

    return (
      <div className="flex h-full flex-col">
        <div className="panel-header">{file.name}</div>
        <div className="viewer-canvas relative flex-1">
          <ModelViewer
            preview={modelPreview}
            resourceType={modelInfo.resourceType}
            selectedTexture={texture}
          />
        </div>
        {texture && (
          <div className="panel-footer truncate text-xs text-text-tertiary">
            覆盖贴图：{texture}
          </div>
        )}
      </div>
    );
  }

  return (
    <div className="empty-state h-full">
      <ImageOff />
      <p>该文件类型暂不支持预览</p>
      <p className="mt-1 text-sm">{file.name}</p>
    </div>
  );
}
