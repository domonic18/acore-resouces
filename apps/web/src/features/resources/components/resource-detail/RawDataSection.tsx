import { ChevronDown } from "lucide-react";
import { FormGroup } from "@/features/resources/components/form/FormGroup";
import { cn } from "@/shared/utils";
import type { RawDataTab } from "../../lib/constants/resourceTypes";
import { getTabData } from "../../lib/detailHelpers";

interface RawDataSectionProps {
  activeTab: string;
  setActiveTab: (tab: string) => void;
  tabs: readonly RawDataTab[];
  liveDbc: Record<string, unknown>;
  liveDb: Record<string, unknown>;
  compact?: boolean;
}

const SOURCE_BADGE_CLASS: Record<string, string> = {
  dbc: "badge badge-purple",
  sql: "badge badge-blue",
};

/**
 * 明细数据：表单当前值的原始 JSON 镜像，缺省折叠。
 * 逐条 DBC/SQL 审查以 CLI dry-run 计划与校验/审计报告为准，这里只做对照查阅。
 * 折叠用原生 details/summary——viewer 下 fieldset[disabled] 不会禁掉 summary。
 */
export function RawDataSection({
  activeTab,
  setActiveTab,
  tabs,
  liveDbc,
  liveDb,
  compact,
}: RawDataSectionProps) {
  return (
    <details className="card group">
      <summary
        className={cn(
          "card-header cursor-pointer select-none list-none border-b-0 group-open:border-b [&::-webkit-details-marker]:hidden",
          compact && "px-4 py-3",
        )}
      >
        <div>
          <div className="card-title">明细数据</div>
          <div className="card-subtitle">
            表单当前值的原始 JSON；逐条审查以 CLI dry-run 计划与校验/审计报告为准
          </div>
        </div>
        <ChevronDown className="h-4 w-4 shrink-0 text-text-secondary transition-transform duration-200 group-open:rotate-180" />
      </summary>
      <div className={cn("card-body", compact && "p-4")}>
        <div className={cn("tabs mb-5", compact ? "px-0" : "px-5")}>
          {tabs.map((tab) => (
            <button
              key={tab.key}
              className={cn("tab", activeTab === tab.key && "active")}
              onClick={() => setActiveTab(tab.key)}
            >
              {tab.label}
              <span className={cn("ml-2", SOURCE_BADGE_CLASS[tab.source])}>
                {tab.source.toUpperCase()}
              </span>
            </button>
          ))}
        </div>
        <FormGroup label="原始 JSON 数据" className="full-width">
          <textarea
            className="form-textarea font-mono text-xs"
            rows={compact ? 10 : 12}
            value={getTabData({ dbc: liveDbc, db: liveDb }, activeTab)}
            readOnly
          />
          <p className="form-hint">上方区域修改时，本明细会同步更新</p>
        </FormGroup>
      </div>
    </details>
  );
}
