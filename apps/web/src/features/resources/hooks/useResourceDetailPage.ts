import { useMemo, useState } from "react";
import { useLocation, useParams } from "react-router-dom";
import { useCanWrite, useAuth, resourcePermsOf } from "@/features/auth/hooks/useAuth";
import { useResourceDetail } from "./useResourceDetail";
import { useResourceAssets } from "./useResourceAssets";
import { useResourceIcons } from "./useResourceIcons";
import { useResourceForm } from "./useResourceForm";
import { useResourceUpdate } from "./useResourceUpdate";
import { useResourceFlow } from "./usePatchFlow";
import { buildVehicleDraft } from "../lib/vehicle";
import { getResourceDetailDescriptor } from "../lib/detailDescriptors";
import { livePreviewScale } from "../lib/previewTarget";
import { uniqueFiles } from "@/shared/utils";
import {
  RESOURCE_TYPE_REGISTRY,
  getResourceTypeMeta,
  isManagedResourceType,
  parseResourceType,
  type ResourceDetailSectionId,
} from "@/shared/resourceTypes";
import type { AssetFile } from "@/shared/types";

export function useResourceDetailPage() {
  const canWrite = useCanWrite();
  const { user, isAdmin } = useAuth();
  const { resourceType = "", id } = useParams<{
    resourceType: string;
    id: string;
  }>();
  const resourceId = parseInt(id || "0", 10);
  // 只打开资源管理范围内的类型（NPC 不在范围）；viewer 还须有该类型权限，否则回列表页
  const typeAllowed =
    isManagedResourceType(resourceType) &&
    (isAdmin || resourcePermsOf(user).includes(resourceType));
  const location = useLocation();
  const listLocation = location.state?.from as { pathname: string; search: string } | undefined;
  const backTo = listLocation
    ? { pathname: listLocation.pathname, search: listLocation.search }
    : "/resources";
  const backState = { restoreScroll: true };

  const detailDescriptor = isManagedResourceType(resourceType)
    ? getResourceDetailDescriptor(resourceType)
    : null;
  const rawDataTabs = useMemo(() => detailDescriptor?.rawDataTabs ?? [], [detailDescriptor]);
  const [selectedTab, setSelectedTab] = useState<string | null>(null);
  const activeTab = useMemo(() => {
    if (selectedTab && rawDataTabs.some((tab) => tab.key === selectedTab)) return selectedTab;
    return detailDescriptor?.defaultRawDataTab ?? "";
  }, [selectedTab, rawDataTabs, detailDescriptor]);
  const setActiveTab = (tab: string) => setSelectedTab(tab);
  const [selectedImage, setSelectedImage] = useState<AssetFile | null>(null);
  const [pickerTarget, setPickerTarget] = useState<"item" | "spell" | "displayId" | null>(null);
  const [pickerSearch, setPickerSearch] = useState("");

  const {
    data: resource,
    isLoading,
    error,
  } = useResourceDetail(resourceType, resourceId, typeAllowed);

  const { data: assets } = useResourceAssets(resourceType, resourceId, typeAllowed && !!resource);

  const flowAllowed =
    typeAllowed && getResourceTypeMeta(parseResourceType(resourceType))?.hasPatchFlow === true;

  const flowQuery = useResourceFlow(resourceType, flowAllowed && resource ? resourceId : null);

  const {
    data: iconNames = [],
    isLoading: iconsLoading,
    isError: iconsError,
    error: iconsErrorObj,
    refetch: refetchIcons,
  } = useResourceIcons(typeAllowed && !!resource);

  const formState = useResourceForm(resource);
  const { updateMutation, handleSave } = useResourceUpdate(resourceType, resourceId);

  // 勾选双人/三人骑乘时预填载具配置草稿；两标签全取消时提示清除
  const updateBasicField = <K extends keyof ReturnType<typeof useResourceForm>["form"]>(
    key: K,
    value: ReturnType<typeof useResourceForm>["form"][K],
  ) => {
    if (key === "special_features") {
      const features = value as string[];
      const hasDouble = features.includes("双人骑乘");
      const hasTriple = features.includes("三人骑乘");
      if ((hasDouble || hasTriple) && !formState.vehicle) {
        formState.setVehicle(buildVehicleDraft(hasTriple ? "triple" : "double"));
      } else if (!hasDouble && !hasTriple && formState.vehicle) {
        if (window.confirm("已取消双人/三人骑乘标签，是否同时清除载具配置？")) {
          formState.setVehicle(null);
        }
      }
    }
    formState.updateField(key, value);
  };

  const liveScale = useMemo(() => {
    if (!resource) return 1;
    const displayScale =
      "scale" in formState.creatureDisplayInfoDbc
        ? formState.creatureDisplayInfoDbc.scale
        : resource.dbc.creature_display_info.scale;
    return livePreviewScale(resource, {
      costumeScale: formState.form.costume_scale,
      displayScale,
    });
  }, [formState.creatureDisplayInfoDbc, formState.form.costume_scale, resource]);

  const liveVariations = useMemo(() => {
    if (!resource) return [null, null, null] as [string | null, string | null, string | null];
    const getValue = (key: string) =>
      key in formState.creatureDisplayInfoDbc
        ? formState.creatureDisplayInfoDbc[key]
        : (resource.dbc.creature_display_info as Record<string, unknown>)[key];
    return [
      getValue("texture_variation_1") ? String(getValue("texture_variation_1")) : null,
      getValue("texture_variation_2") ? String(getValue("texture_variation_2")) : null,
      getValue("texture_variation_3") ? String(getValue("texture_variation_3")) : null,
    ] as [string | null, string | null, string | null];
  }, [formState.creatureDisplayInfoDbc, resource]);

  const liveModelName = useMemo(() => {
    if (!resource) return null;
    const value =
      "model_name" in formState.creatureModelDataDbc
        ? formState.creatureModelDataDbc.model_name
        : resource.dbc.creature_model_data.model_name;
    return value ? String(value) : null;
  }, [formState.creatureModelDataDbc, resource]);

  const liveModelDataId = useMemo(() => {
    if (!resource) return null;
    const raw =
      "id" in formState.creatureModelDataDbc
        ? formState.creatureModelDataDbc.id
        : resource.dbc.creature_model_data.id;
    const n = Number(raw);
    return raw !== null && raw !== undefined && raw !== "" && !Number.isNaN(n) ? n : null;
  }, [formState.creatureModelDataDbc, resource]);

  const liveSpellId = useMemo(() => {
    if (!resource) return null;
    const raw = "id" in formState.spellDbc ? formState.spellDbc.id : resource.dbc.spell.id;
    const n = Number(raw);
    return raw !== null && raw !== undefined && raw !== "" && !Number.isNaN(n) ? n : null;
  }, [formState.spellDbc, resource]);

  const liveItemDisplayId = useMemo(() => {
    if (!resource) return null;
    const raw =
      "display_id" in formState.itemDbc
        ? formState.itemDbc.display_id
        : resource.dbc.item.display_id;
    const n = Number(raw);
    return raw !== null && raw !== undefined && raw !== "" && !Number.isNaN(n) ? n : null;
  }, [formState.itemDbc, resource]);

  const allFiles = assets
    ? uniqueFiles([
        ...assets.m2_files,
        ...assets.texture_files,
        ...assets.image_files,
        ...assets.icon_files,
      ])
    : [];

  const sections: readonly ResourceDetailSectionId[] = resource
    ? RESOURCE_TYPE_REGISTRY[resource.resource_type].detailSections
    : [];
  const hasPatchFlow = resource
    ? RESOURCE_TYPE_REGISTRY[resource.resource_type].hasPatchFlow
    : false;
  const showVehicleSection =
    !!resource &&
    sections.includes("vehicle") &&
    (formState.form.special_features.includes("双人骑乘") ||
      formState.form.special_features.includes("三人骑乘") ||
      formState.vehicle !== null);
  const navSections = sections.filter((sectionId) => sectionId !== "vehicle" || showVehicleSection);

  const saveError = updateMutation.isError
    ? updateMutation.error instanceof Error
      ? updateMutation.error.message
      : "保存失败"
    : null;

  return {
    typeAllowed,
    canWrite,
    resourceType,
    resourceId,
    backTo,
    backState,
    resource,
    isLoading,
    error,
    assets,
    flowQuery,
    iconNames,
    iconsLoading,
    iconsError,
    iconsErrorObj,
    refetchIcons,
    formState,
    updateMutation,
    handleSave,
    updateBasicField,
    detailDescriptor,
    rawDataTabs,
    liveScale,
    liveVariations,
    liveModelName,
    liveModelDataId,
    liveSpellId,
    liveItemDisplayId,
    allFiles,
    sections,
    hasPatchFlow,
    showVehicleSection,
    navSections,
    activeTab,
    setActiveTab,
    selectedImage,
    setSelectedImage,
    pickerTarget,
    setPickerTarget,
    pickerSearch,
    setPickerSearch,
    saveError,
  };
}

export type ResourceDetailPageState = ReturnType<typeof useResourceDetailPage>;
