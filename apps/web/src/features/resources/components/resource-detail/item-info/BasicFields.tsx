import { useMemo, useState } from "react";
import { AlertTriangle, Image as ImageIcon, Search } from "lucide-react";
import { FormGroup } from "@/features/resources/components/form/FormGroup";
import { NumberInput } from "@/features/resources/components/form/NumberInput";
import { FieldHint } from "@/features/resources/components/form/FieldHint";
import { useFieldReference } from "@/features/resources/hooks/useFieldReference";
import { useLinkedFieldValue } from "@/features/resources/hooks/useLinkedFieldValue";
import { useItemDisplayInfo } from "@/features/resources/hooks/useItemDisplayInfo";
import type { ResourceFormState } from "@/features/resources/hooks/useResourceForm";
import { getIconPreviewUrl } from "@/shared/resources";
import { cn } from "@/shared/utils";
import { IconEditor } from "../IconEditor";
import { IdOriginBadge } from "../IdOriginBadge";
import { LinkedIdField } from "../LinkedIdField";
import { isRequiredEmpty, REQUIRED_FIELD_HINT } from "@/features/resources/requiredFields";
import type { Resource } from "@/shared/types";

interface BasicFieldsProps {
  form: ResourceFormState;
  resourceType: Resource["resource_type"];
  iconNames: string[];
  onOpenIconPicker: () => void;
  onOpenDisplayPicker: () => void;
  compact?: boolean;
}

export function BasicFields({
  form,
  resourceType,
  iconNames,
  onOpenIconPicker,
  onOpenDisplayPicker,
  compact,
}: BasicFieldsProps) {
  const getReference = useFieldReference(resourceType);
  const [displayIdLocked, setDisplayIdLocked] = useState(true);

  const { itemIcon, setItemIcon, itemWowheadUrl, setItemWowheadUrl, itemDbc, setItemDbc } = form;
  const { itemDb, setItemDb } = form;

  const liveDisplayId = useMemo(() => {
    const n = Number(itemDbc.display_id);
    return itemDbc.display_id !== null &&
      itemDbc.display_id !== undefined &&
      itemDbc.display_id !== "" &&
      !Number.isNaN(n)
      ? n
      : null;
  }, [itemDbc.display_id]);

  useLinkedFieldValue(
    displayIdLocked,
    liveDisplayId !== null && liveDisplayId > 0 ? liveDisplayId : null,
    "displayid",
    setItemDb,
  );

  const { data: displayInfo } = useItemDisplayInfo(liveDisplayId);
  const displayIconName = displayInfo?.icon_name ?? null;
  const iconMismatch =
    displayIconName !== null &&
    itemIcon.trim() !== "" &&
    displayIconName.toLowerCase() !== itemIcon.trim().toLowerCase();
  // 左侧唯一图标框：优先显示 display_id 解析出的图标（即游戏内实际图标），未收录时回退 Item 图标
  const previewIcon = displayIconName ?? (itemIcon.trim() ? itemIcon.trim() : null);

  const dbcIdInvalid = isRequiredEmpty(itemDbc.id);
  const dbEntryInvalid = isRequiredEmpty(itemDb.entry);

  return (
    <>
      <div className="flex items-start gap-3">
        <IconEditor
          label="Item 图标"
          value={itemIcon}
          iconNames={iconNames}
          onChange={setItemIcon}
          onOpenPicker={onOpenIconPicker}
          compact
        />
        <div className="grid flex-1 gap-3 sm:grid-cols-2">
          <FormGroup
            label={
              <>
                DBC ID <IdOriginBadge value={itemDbc.id} type="item" wowheadUrl={itemWowheadUrl} />
              </>
            }
            compact={compact}
            hint={
              <FieldHint description="物品 entry（item_template.entry）。官方坐骑用官方物品 ID，自定义坐骑走自定义段位" />
            }
            error={dbcIdInvalid ? REQUIRED_FIELD_HINT : undefined}
          >
            <NumberInput
              value={itemDbc.id}
              onChange={(v) => setItemDbc((prev) => ({ ...prev, id: v }))}
              compact={compact}
              invalid={dbcIdInvalid}
            />
          </FormGroup>
          <FormGroup
            label={
              <>
                DB entry{" "}
                <IdOriginBadge value={itemDb.entry} type="item" wowheadUrl={itemWowheadUrl} />
              </>
            }
            compact={compact}
            hint={<FieldHint description="数据库侧引用的物品 entry，一般与 DBC ID 保持一致" />}
            error={dbEntryInvalid ? REQUIRED_FIELD_HINT : undefined}
          >
            <NumberInput
              value={itemDb.entry}
              onChange={(v) => setItemDb((prev) => ({ ...prev, entry: v }))}
              compact={compact}
              invalid={dbEntryInvalid}
            />
          </FormGroup>
        </div>
      </div>

      <div className="flex items-start gap-3">
        <div
          className="flex h-12 w-12 shrink-0 items-center justify-center rounded-md border border-border bg-bg-surface"
          title={
            displayIconName
              ? `物品图标（来自显示 ID ${liveDisplayId}）：${displayIconName}`
              : itemIcon.trim()
                ? `物品图标（Item 图标）：${itemIcon}（显示 ID 未设置或未收录）`
                : "物品图标预览"
          }
        >
          {previewIcon ? (
            <img
              src={getIconPreviewUrl(previewIcon, 96)}
              alt={previewIcon}
              className="h-8 w-8 object-contain"
              onError={(e) => {
                (e.currentTarget as HTMLImageElement).style.display = "none";
              }}
            />
          ) : (
            <ImageIcon className="h-6 w-6 text-text-tertiary" />
          )}
        </div>
        <div className="grid flex-1 gap-3 sm:grid-cols-2">
          <FormGroup
            label="DBC Display ID"
            compact={compact}
            hint={
              <FieldHint
                description="物品外观显示 ID，对应 ItemDisplayInfo.dbc 记录（决定游戏内图标，见左侧预览）；点「选择」可按图标可视化挑选，清空为 0（未设置）"
                reference={getReference("dbc.item.display_id")}
              />
            }
          >
            <div className="flex items-center gap-1.5">
              {iconMismatch && (
                <span
                  className="shrink-0"
                  title={`显示 ID 的图标（${displayIconName}）与 Item 图标（${itemIcon}）不一致，请核对`}
                >
                  <AlertTriangle className="h-4 w-4 text-warning" />
                </span>
              )}
              <div className="min-w-0 flex-1">
                <NumberInput
                  value={itemDbc.display_id}
                  onChange={(v) => setItemDbc((prev) => ({ ...prev, display_id: v }))}
                  compact={compact}
                />
              </div>
              <button
                type="button"
                className="btn btn-ghost btn-sm shrink-0 px-2 text-xs"
                onClick={onOpenDisplayPicker}
                title="从 ItemDisplayInfo.dbc 按图标选择显示 ID"
              >
                <Search className="h-3.5 w-3.5" />
                选择
              </button>
            </div>
          </FormGroup>
          <FormGroup
            label="DB displayid"
            compact={compact}
            hint={
              <FieldHint description="数据库侧物品外观显示 ID（item_template.displayid），默认锁定跟随 DBC Display ID，解锁后可手动覆盖" />
            }
          >
            <LinkedIdField
              value={displayIdLocked ? liveDisplayId : itemDb.displayid}
              linkedLabel="显示 ID → dbc.item.display_id"
              locked={displayIdLocked}
              onToggleLock={() => setDisplayIdLocked((prev) => !prev)}
              onChange={(v) => setItemDb((prev) => ({ ...prev, displayid: v }))}
              compact={compact}
            />
          </FormGroup>
        </div>
      </div>

      <FormGroup
        label="Wowhead 物品页 URL"
        compact={compact}
        hint={
          <FieldHint description="官方物品页链接（wowhead.com/item=ID），用于数据核对与官方信息补全" />
        }
      >
        <input
          type="text"
          className={cn(compact ? "form-input-compact" : "form-input")}
          value={itemWowheadUrl}
          onChange={(e) => setItemWowheadUrl(e.target.value)}
          placeholder="https://www.wowhead.com/item=..."
        />
      </FormGroup>
    </>
  );
}
