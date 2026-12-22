import { Pause, Play, RefreshCw } from "lucide-react";

interface ModelViewerCompactToolbarProps {
  hasSkeleton: boolean;
  isPlaying: boolean;
  setIsPlaying: (value: boolean) => void;
  onReset: () => void;
}

export function ModelViewerCompactToolbar({
  hasSkeleton,
  isPlaying,
  setIsPlaying,
  onReset,
}: ModelViewerCompactToolbarProps) {
  return (
    <div className="viewer-toolbar justify-center">
      <button className="btn btn-sm btn-ghost" title="重置视角" onClick={onReset}>
        <RefreshCw className="h-4 w-4" />
      </button>
      {hasSkeleton && (
        <button
          className={`btn btn-sm ${isPlaying ? "btn-primary" : "btn-ghost"}`}
          title={isPlaying ? "暂停" : "播放"}
          onClick={() => setIsPlaying(!isPlaying)}
        >
          {isPlaying ? <Pause className="h-4 w-4" /> : <Play className="h-4 w-4" />}
        </button>
      )}
    </div>
  );
}
