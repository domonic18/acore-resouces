import type { ResourceDetailPageState } from "@/features/resources/hooks/useResourceDetailPage";
import { DisplayInfoPickerDialog } from "./DisplayInfoPickerDialog";
import { IconPickerDialog } from "./IconPickerDialog";

interface DetailPickersProps {
  state: ResourceDetailPageState;
}

export function DetailPickers({ state }: DetailPickersProps) {
  const {
    pickerTarget,
    setPickerTarget,
    pickerSearch,
    setPickerSearch,
    iconNames,
    iconsLoading,
    iconsError,
    iconsErrorObj,
    refetchIcons,
    formState,
    liveItemDisplayId,
  } = state;

  return (
    <>
      {pickerTarget === "displayId" && (
        <DisplayInfoPickerDialog
          selectedId={liveItemDisplayId}
          onSelect={(id) => {
            formState.setItemDbc((prev) => ({ ...prev, display_id: id ?? 0 }));
            setPickerTarget(null);
          }}
          onClose={() => setPickerTarget(null)}
        />
      )}

      {(pickerTarget === "item" || pickerTarget === "spell") && (
        <IconPickerDialog
          title={pickerTarget === "item" ? "选择 Item 图标" : "选择 Spell 图标"}
          selectedValue={pickerTarget === "item" ? formState.itemIcon : formState.spellIcon}
          iconNames={iconNames}
          isLoading={iconsLoading}
          isError={iconsError}
          error={iconsErrorObj}
          search={pickerSearch}
          onSearch={setPickerSearch}
          onRefresh={refetchIcons}
          onSelect={(name) => {
            if (pickerTarget === "item") {
              formState.setItemIcon(name);
            } else {
              formState.setSpellIcon(name);
            }
            setPickerTarget(null);
            setPickerSearch("");
          }}
          onClose={() => {
            setPickerTarget(null);
            setPickerSearch("");
          }}
        />
      )}
    </>
  );
}
