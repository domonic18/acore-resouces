import { useMutation, useQueryClient } from "@tanstack/react-query";
import { updateResource } from "@/shared/resources";
import { queryKeys } from "@/shared/queryKeys";
import { resourceVehicle } from "@/shared/resourceTypes";
import { buildForm, type FormState } from "./useResourceForm";
import { normalizeInt, normalizeFloat } from "../lib/detailHelpers";
import type { Resource, ResourceUpdate, VehicleConfig } from "@/shared/types";

interface SaveableState {
  form: FormState;
  itemIcon: string;
  spellIcon: string;
  itemWowheadUrl: string;
  spellWowheadUrl: string;
  itemDbc: Record<string, unknown>;
  itemDb: Record<string, unknown>;
  spellDbc: Record<string, unknown>;
  spellDb: Record<string, unknown>;
  creatureDisplayInfoDbc: Record<string, unknown>;
  creatureModelDataDbc: Record<string, unknown>;
  vehicle: VehicleConfig | null;
}

export function useResourceUpdate(resourceType: string, resourceId: number) {
  const queryClient = useQueryClient();

  const updateMutation = useMutation({
    mutationFn: (update: ResourceUpdate) => updateResource(resourceType, resourceId, update),
    onSuccess: () => {
      queryClient.invalidateQueries({
        queryKey: queryKeys.resources.detail(resourceType, resourceId),
      });
      queryClient.invalidateQueries({
        queryKey: queryKeys.resources.assets(resourceType, resourceId),
      });
      queryClient.invalidateQueries({
        queryKey: queryKeys.resources.resourcePreview(resourceType, resourceId),
      });
      // 流程位置 / 关联校验 / 补丁预检都从 YAML 真相源推导，保存后必须重算
      queryClient.invalidateQueries({
        queryKey: queryKeys.resources.flow(resourceType, resourceId),
      });
      queryClient.invalidateQueries({
        queryKey: queryKeys.resources.relationships(resourceType, resourceId),
      });
      queryClient.invalidateQueries({
        queryKey: queryKeys.patches.preview(resourceType, resourceId),
      });
      queryClient.invalidateQueries({ queryKey: queryKeys.resources.allLists() });
    },
  });

  const handleSave = (resource: Resource, state: SaveableState) => {
    const {
      form,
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
    } = state;

    const update: ResourceUpdate = {};
    const baseline = buildForm(resource);

    if (form.name !== baseline.name) update.name = form.name || null;
    if (form.mount_type !== baseline.mount_type) {
      update.mount_type = form.mount_type || null;
    }
    if (form.star_rating !== baseline.star_rating) {
      update.star_rating = form.star_rating || null;
    }
    if (form.subtype !== baseline.subtype) update.subtype = form.subtype || null;
    if (JSON.stringify(form.special_features) !== JSON.stringify(baseline.special_features)) {
      update.special_features = form.special_features;
    }
    if (form.rarity !== baseline.rarity) update.rarity = form.rarity || null;
    if (form.pet_type !== baseline.pet_type) {
      update.pet_type = form.pet_type || null;
    }
    if (form.npc_type !== baseline.npc_type) {
      update.npc_type = form.npc_type || null;
    }
    if (form.costume_type !== baseline.costume_type) {
      update.costume_type = form.costume_type || null;
    }
    if (form.item_type !== baseline.item_type) {
      update.item_type = form.item_type || null;
    }
    if (form.external_sql_owner !== baseline.external_sql_owner) {
      update.external_sql_owner = form.external_sql_owner || null;
    }
    if (JSON.stringify(form.acquisition) !== JSON.stringify(baseline.acquisition)) {
      update.acquisition = form.acquisition;
    }
    if (JSON.stringify(form.contents) !== JSON.stringify(baseline.contents)) {
      update.contents = form.contents;
    }

    // 变装参数：仅回传有变化且非空的字段（后端按字段覆盖，null 会破坏非空字段）
    const costume = resource.resource_type === "costume" ? resource : null;
    if (costume) {
      const costumeUpdate: NonNullable<ResourceUpdate["costume"]> = {};
      const displayId = normalizeInt(form.costume_display_id);
      if (displayId !== null && displayId !== costume.costume.display_id) {
        costumeUpdate.display_id = displayId;
      }
      const soundId = normalizeInt(form.costume_sound_id);
      if (soundId !== null && soundId !== costume.costume.sound_id) {
        costumeUpdate.sound_id = soundId;
      }
      const scale = normalizeFloat(form.costume_scale);
      if (scale !== null && scale !== costume.costume.scale) {
        costumeUpdate.scale = scale;
      }
      const duration = normalizeInt(form.costume_duration);
      if (duration !== null && duration !== costume.costume.duration) {
        costumeUpdate.duration = duration;
      }
      const cooldown = normalizeInt(form.costume_cooldown);
      if (cooldown !== null && cooldown !== costume.costume.cooldown) {
        costumeUpdate.cooldown = cooldown;
      }
      if (Object.keys(costumeUpdate).length > 0) {
        update.costume = costumeUpdate;
      }
    }

    // 商人货架：已有则字段级部分更新；没有时填了 npc_entry 才新建（后端不支持清空）
    if (costume) {
      const vendorBaseline = costume.vendor;
      const npcEntry = normalizeInt(form.vendor_npc_entry);
      const extendedCost = normalizeInt(form.vendor_extended_cost);
      if (vendorBaseline === null) {
        if (npcEntry !== null) {
          update.vendor = { npc_entry: npcEntry };
          if (extendedCost !== null) update.vendor.extended_cost = extendedCost;
        }
      } else {
        const vendorUpdate: NonNullable<ResourceUpdate["vendor"]> = {};
        if (npcEntry !== null && npcEntry !== vendorBaseline.npc_entry) {
          vendorUpdate.npc_entry = npcEntry;
        }
        if (extendedCost !== (vendorBaseline.extended_cost ?? null)) {
          vendorUpdate.extended_cost = extendedCost;
        }
        if (Object.keys(vendorUpdate).length > 0) {
          update.vendor = vendorUpdate;
        }
      }
    }
    if (form.notes !== baseline.notes) update.notes = form.notes || null;

    // 载具配置：vehicle_id = 0 的草稿（未分配 ID）不写入，由 VehicleSection 提示
    if (JSON.stringify(vehicle) !== JSON.stringify(resourceVehicle(resource))) {
      if (vehicle === null || vehicle.vehicle_id > 0) {
        update.vehicle = vehicle;
      }
    }
    if (
      form.debug_status !== baseline.debug_status ||
      form.added_status !== baseline.added_status
    ) {
      update.debug_status = form.debug_status;
      update.added_status = form.added_status;
    }

    const dropUpdate: ResourceUpdate["drop"] = {};
    const entry = normalizeInt(form.drop_entry);
    if (entry !== resource.drop.entry) dropUpdate.entry = entry;
    // 表单中 drop_rate 是百分比表示（1 = 1%），写回 YAML 时转为小数（0.01）；
    // toFixed(10) 避免 0.35/100 的 1-ulp 偏差把未改动的掉率写脏
    const ratePercent = normalizeFloat(form.drop_rate);
    const rate = ratePercent === null ? null : Number((ratePercent / 100).toFixed(10));
    if (rate !== resource.drop.rate) dropUpdate.rate = rate;
    if (form.drop_instance !== (resource.drop.instance ?? "")) {
      dropUpdate.instance = form.drop_instance || null;
    }
    if (form.drop_boss !== (resource.drop.boss ?? "")) {
      dropUpdate.boss = form.drop_boss || null;
    }
    if (Object.keys(dropUpdate).length > 0) {
      update.drop = dropUpdate;
    }

    if (itemIcon !== (resource.official_db.icon_name || "")) {
      update.icon_name = itemIcon || null;
    }
    if (spellIcon !== (resource.official_db.spell_icon_name || "")) {
      update.spell_icon_name = spellIcon || null;
    }
    if (itemWowheadUrl !== (resource.official_db.item_wowhead_url || "")) {
      update.item_wowhead_url = itemWowheadUrl || null;
    }
    if (spellWowheadUrl !== (resource.official_db.spell_wowhead_url || "")) {
      update.spell_wowhead_url = spellWowheadUrl || null;
    }

    if (JSON.stringify(itemDbc) !== JSON.stringify(resource.dbc.item ?? {})) {
      update.dbc_item = itemDbc;
    }
    if (JSON.stringify(itemDb) !== JSON.stringify(resource.db.item_template ?? {})) {
      update.db_item_template = itemDb;
    }
    if (JSON.stringify(spellDbc) !== JSON.stringify(resource.dbc.spell ?? {})) {
      update.dbc_spell = spellDbc;
    }
    if (JSON.stringify(spellDb) !== JSON.stringify(resource.db.creature_template ?? {})) {
      update.db_creature_template = spellDb;
    }
    if (
      JSON.stringify(creatureDisplayInfoDbc) !==
      JSON.stringify(resource.dbc.creature_display_info ?? {})
    ) {
      update.dbc_creature_display_info = creatureDisplayInfoDbc;
    }
    if (
      JSON.stringify(creatureModelDataDbc) !==
      JSON.stringify(resource.dbc.creature_model_data ?? {})
    ) {
      update.dbc_creature_model_data = creatureModelDataDbc;
    }

    updateMutation.mutate(update);
  };

  return { updateMutation, handleSave };
}
