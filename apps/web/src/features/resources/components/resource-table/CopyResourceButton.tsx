import { useState } from "react";
import { Check, Copy } from "lucide-react";
import { COPY_FEEDBACK_MS } from "@/shared/hooks/useClipboard";
import type { Resource } from "@/shared/types";

export function CopyResourceButton({ resource }: { resource: Resource }) {
  const [copied, setCopied] = useState(false);

  const handleCopy = async (event: React.MouseEvent<HTMLButtonElement>) => {
    event.preventDefault();
    event.stopPropagation();
    const modelFolder = resource.model_folder ?? "—";
    const text = `${String(resource.id).padStart(4, "0")} ${resource.name || modelFolder} (${modelFolder})`;
    await navigator.clipboard.writeText(text);
    setCopied(true);
    setTimeout(() => setCopied(false), COPY_FEEDBACK_MS);
  };

  return (
    <button
      type="button"
      onClick={handleCopy}
      className="btn btn-icon btn-sm btn-ghost shrink-0 text-text-tertiary hover:text-text-primary"
      title="复制资源信息"
      aria-label="复制资源信息"
    >
      {copied ? <Check className="h-3.5 w-3.5 text-success" /> : <Copy className="h-3.5 w-3.5" />}
    </button>
  );
}
