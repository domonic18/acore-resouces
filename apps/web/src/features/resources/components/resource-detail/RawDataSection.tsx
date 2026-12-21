import { SectionCard } from "@/features/resources/components/form/SectionCard";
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

export function RawDataSection({
  activeTab,
  setActiveTab,
  tabs,
  liveDbc,
  liveDb,
  compact,
}: RawDataSectionProps) {
  return (
    <SectionCard title="明细数据" compact={compact}>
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
    </SectionCard>
  );
}
