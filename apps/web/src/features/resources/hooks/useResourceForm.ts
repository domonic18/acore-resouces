import { useEffect, useMemo, useState } from "react";
import { resourceVehicle } from "@/shared/resourceTypes";
import type {
  AddedStatus,
  DebugStatus,
  Resource,
  ResourceAcquisition,
  ResourceLootContent,
  VehicleConfig,
} from "@/shared/types";

export interface FormState {
  name: string;
  mount_type: string;
  star_rating: string;
  subtype: string;
  special_features: string[];
  rarity: string;
  pet_type: string;
  npc_type: string;
  costume_type: string;
  item_type: string;
  external_sql_owner: string;
  acquisition: ResourceAcquisition[];
  contents: ResourceLootContent[];
  costume_display_id: string | number;
  costume_sound_id: string | number;
  costume_scale: string | number;
  costume_duration: string | number;
  costume_cooldown: string | number;
  vendor_npc_entry: string | number;
  vendor_extended_cost: string | number;
  drop_entry: string | number;
  drop_instance: string;
  drop_boss: string;
  drop_rate: string | number;
  debug_status: DebugStatus;
  added_status: AddedStatus;
  notes: string;
}

export function buildForm(resource?: Resource): FormState {
  const rateDecimal = resource?.drop.rate;
  const mount = resource?.resource_type === "mount" ? resource : null;
  const pet = resource?.resource_type === "pet" ? resource : null;
  const npc = resource?.resource_type === "npc" ? resource : null;
  const costume = resource?.resource_type === "costume" ? resource : null;
  const item = resource?.resource_type === "item" ? resource : null;
  return {
    name: resource?.official_db.name || resource?.name || "",
    mount_type: mount?.mount_type || "",
    star_rating: mount?.star_rating || "",
    subtype: mount?.subtype || pet?.subtype || npc?.subtype || "",
    special_features: mount?.special_features ?? [],
    rarity: pet?.rarity || npc?.rarity || "",
    pet_type: pet?.pet_type || "",
    npc_type: npc?.npc_type || "",
    costume_type: costume?.costume_type || "",
    item_type: item?.item_type || "",
    external_sql_owner: item?.external_sql_owner || "",
    acquisition: item?.acquisition ?? [],
    contents: item?.contents ?? [],
    costume_display_id: costume?.costume.display_id ?? "",
    costume_sound_id: costume?.costume.sound_id ?? "",
    costume_scale: costume?.costume.scale ?? "",
    costume_duration: costume?.costume.duration ?? "",
    costume_cooldown: costume?.costume.cooldown ?? "",
    vendor_npc_entry: costume?.vendor?.npc_entry ?? "",
    vendor_extended_cost: costume?.vendor?.extended_cost ?? "",
    drop_entry: resource?.drop.entry ?? "",
    drop_instance: resource?.drop.instance ?? "",
    drop_boss: resource?.drop.boss ?? "",
    // YAML 中 rate 是小数表示（0.01 = 1%），UI 用百分比展示（1 = 1%），保存时再除 100；
    // toFixed(4) 抹掉 0.035*100=3.5000000000000004 这类浮点残渣
    drop_rate:
      rateDecimal === null || rateDecimal === undefined
        ? ""
        : Number((rateDecimal * 100).toFixed(4)),
    debug_status: resource?.debug_status ?? "pending",
    added_status: resource?.added_status ?? "not_added",
    notes: resource?.notes || "",
  };
}

export function useResourceForm(resource?: Resource) {
  const [form, setForm] = useState<FormState>(() => buildForm(resource));
  const [itemIcon, setItemIcon] = useState(resource?.official_db.icon_name || "");
  const [spellIcon, setSpellIcon] = useState(resource?.official_db.spell_icon_name || "");
  const [itemWowheadUrl, setItemWowheadUrl] = useState(
    resource?.official_db.item_wowhead_url || "",
  );
  const [spellWowheadUrl, setSpellWowheadUrl] = useState(
    resource?.official_db.spell_wowhead_url || "",
  );
  const [itemDbc, setItemDbc] = useState<Record<string, unknown>>(resource?.dbc.item ?? {});
  const [itemDb, setItemDb] = useState<Record<string, unknown>>(resource?.db.item_template ?? {});
  const [spellDbc, setSpellDbc] = useState<Record<string, unknown>>(resource?.dbc.spell ?? {});
  const [spellDb, setSpellDb] = useState<Record<string, unknown>>(
    resource?.db.creature_template ?? {},
  );
  const [creatureDisplayInfoDbc, setCreatureDisplayInfoDbc] = useState<Record<string, unknown>>(
    resource?.dbc.creature_display_info ?? {},
  );
  const [creatureModelDataDbc, setCreatureModelDataDbc] = useState<Record<string, unknown>>(
    resource?.dbc.creature_model_data ?? {},
  );
  // vehicle_id = 0 表示草稿状态（勾选双人骑乘预填后尚未分配 ID），
  // 保存时仅当 vehicle_id > 0 才会写入。
  const [vehicle, setVehicle] = useState<VehicleConfig | null>(resourceVehicle(resource));

  useEffect(() => {
    if (!resource) return;
    setForm(buildForm(resource));
    setItemIcon(resource.official_db.icon_name || "");
    setSpellIcon(resource.official_db.spell_icon_name || "");
    setItemWowheadUrl(resource.official_db.item_wowhead_url || "");
    setSpellWowheadUrl(resource.official_db.spell_wowhead_url || "");
    setItemDbc(resource.dbc.item ?? {});
    setItemDb(resource.db.item_template ?? {});
    setSpellDbc(resource.dbc.spell ?? {});
    setSpellDb(resource.db.creature_template ?? {});
    setCreatureDisplayInfoDbc(resource.dbc.creature_display_info ?? {});
    setCreatureModelDataDbc(resource.dbc.creature_model_data ?? {});
    setVehicle(resourceVehicle(resource));
  }, [resource]);

  const updateField = <K extends keyof FormState>(key: K, value: FormState[K]) => {
    setForm((prev) => ({ ...prev, [key]: value }));
  };

  const hasChanges = useMemo(() => {
    if (!resource) return false;
    const baseForm = buildForm(resource);
    if (JSON.stringify(form) !== JSON.stringify(baseForm)) return true;
    if (itemIcon !== (resource.official_db.icon_name || "")) return true;
    if (spellIcon !== (resource.official_db.spell_icon_name || "")) return true;
    if (itemWowheadUrl !== (resource.official_db.item_wowhead_url || "")) return true;
    if (spellWowheadUrl !== (resource.official_db.spell_wowhead_url || "")) return true;
    if (JSON.stringify(itemDbc) !== JSON.stringify(resource.dbc.item ?? {})) return true;
    if (JSON.stringify(itemDb) !== JSON.stringify(resource.db.item_template ?? {})) return true;
    if (JSON.stringify(spellDbc) !== JSON.stringify(resource.dbc.spell ?? {})) return true;
    if (JSON.stringify(spellDb) !== JSON.stringify(resource.db.creature_template ?? {}))
      return true;
    if (
      JSON.stringify(creatureDisplayInfoDbc) !==
      JSON.stringify(resource.dbc.creature_display_info ?? {})
    )
      return true;
    if (
      JSON.stringify(creatureModelDataDbc) !==
      JSON.stringify(resource.dbc.creature_model_data ?? {})
    )
      return true;
    if (JSON.stringify(vehicle) !== JSON.stringify(resourceVehicle(resource))) return true;
    return false;
  }, [
    form,
    resource,
    itemIcon,
    spellIcon,
    itemWowheadUrl,
    spellWowheadUrl,
    itemDbc,
    itemDb,
    spellDbc,
    spellDb,
    creatureDisplayInfoDbc,
    creatureModelDataDbc,
    vehicle,
  ]);

  const liveDbc = useMemo(
    () => ({
      ...resource?.dbc,
      item: itemDbc,
      spell: spellDbc,
      creature_display_info: creatureDisplayInfoDbc,
      creature_model_data: creatureModelDataDbc,
    }),
    [resource?.dbc, itemDbc, spellDbc, creatureDisplayInfoDbc, creatureModelDataDbc],
  );

  const liveDb = useMemo(
    () => ({
      ...resource?.db,
      item_template: itemDb,
      creature_template: spellDb,
      costume: {
        display_id: form.costume_display_id,
        sound_id: form.costume_sound_id,
        scale: form.costume_scale,
        duration: form.costume_duration,
        cooldown: form.costume_cooldown,
      },
    }),
    [
      resource?.db,
      itemDb,
      spellDb,
      form.costume_display_id,
      form.costume_sound_id,
      form.costume_scale,
      form.costume_duration,
      form.costume_cooldown,
    ],
  );

  return {
    form,
    setForm,
    updateField,
    itemIcon,
    setItemIcon,
    spellIcon,
    setSpellIcon,
    itemWowheadUrl,
    setItemWowheadUrl,
    spellWowheadUrl,
    setSpellWowheadUrl,
    itemDbc,
    setItemDbc,
    itemDb,
    setItemDb,
    spellDbc,
    setSpellDbc,
    spellDb,
    setSpellDb,
    creatureDisplayInfoDbc,
    setCreatureDisplayInfoDbc,
    creatureModelDataDbc,
    setCreatureModelDataDbc,
    vehicle,
    setVehicle,
    hasChanges,
    liveDbc,
    liveDb,
  };
}

/** 资源详情编辑表单的整体状态（基础字段 + 图标 / Wowhead URL / DBC 与 DB 切片） */
export type ResourceFormState = ReturnType<typeof useResourceForm>;
