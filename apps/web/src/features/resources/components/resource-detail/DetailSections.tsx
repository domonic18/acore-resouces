import type { ReactNode } from "react";
import type { ResourceDetailPageState } from "@/features/resources/hooks/useResourceDetailPage";
import type { ResourceDetailSectionId } from "@/shared/resourceTypes";
import { BasicInfoSection } from "./BasicInfoSection";
import { CostumeSection } from "./CostumeSection";
import { CreatureDisplayInfoSection } from "./CreatureDisplayInfoSection";
import { CreatureModelDataSection } from "./CreatureModelDataSection";
import { DropSection } from "./DropSection";
import { NotesSection } from "./NotesSection";
import { RelationshipCheckSection } from "./RelationshipCheckSection";
import { RawDataSection } from "./RawDataSection";
import { VehicleSection } from "./VehicleSection";
import { VendorSection } from "./VendorSection";
import { AcquisitionSection } from "./AcquisitionSection";
import { ContentsSection } from "./ContentsSection";
import { ItemInfoSection } from "./item-info/ItemInfoSection";
import { SpellInfoSection } from "./spell-info/SpellInfoSection";
import { scrollToSection } from "@/features/resources/lib/detailHelpers";

interface DetailSectionsProps {
  state: ResourceDetailPageState;
}

export function DetailSections({ state }: DetailSectionsProps) {
  const {
    resource,
    resourceType,
    resourceId,
    iconNames,
    formState,
    liveModelDataId,
    liveSpellId,
    activeTab,
    setActiveTab,
    setPickerTarget,
    updateBasicField,
    detailDescriptor,
    rawDataTabs,
    sections,
  } = state;

  if (!resource) return null;

  const sectionRenderers: Record<ResourceDetailSectionId, () => ReactNode> = {
    basic: () => (
      <BasicInfoSection
        resource={resource}
        form={formState.form}
        updateField={updateBasicField}
        compact
      />
    ),
    vehicle: () =>
      state.showVehicleSection ? (
        <VehicleSection
          vehicle={formState.vehicle}
          setVehicle={formState.setVehicle}
          specialFeatures={formState.form.special_features}
          compact
        />
      ) : null,
    model: () => (
      <CreatureModelDataSection
        resource={resource}
        creatureModelDataDbc={formState.creatureModelDataDbc}
        setCreatureModelDataDbc={formState.setCreatureModelDataDbc}
        assets={state.assets}
        compact
      />
    ),
    display: () => (
      <CreatureDisplayInfoSection
        resource={resource}
        creatureDisplayInfoDbc={formState.creatureDisplayInfoDbc}
        setCreatureDisplayInfoDbc={formState.setCreatureDisplayInfoDbc}
        assets={state.assets}
        linkedModelDataId={liveModelDataId}
        onNavigateToLinkedSection={() => scrollToSection("section-model")}
        compact
      />
    ),
    item: () => (
      <ItemInfoSection
        form={formState}
        resourceType={resource.resource_type}
        iconNames={iconNames}
        linkedSpellId={liveSpellId}
        onOpenIconPicker={() => setPickerTarget("item")}
        onOpenDisplayPicker={() => setPickerTarget("displayId")}
        onNavigateToLinkedSection={() => scrollToSection("section-spell")}
        compact
      />
    ),
    spell: () => (
      <SpellInfoSection
        form={formState}
        resourceType={resource.resource_type}
        iconNames={iconNames}
        movementType={
          detailDescriptor?.spellMovementField
            ? formState.form[detailDescriptor.spellMovementField]
            : ""
        }
        onOpenIconPicker={() => setPickerTarget("spell")}
        compact
      />
    ),
    drop: () => (
      <DropSection
        resource={resource}
        form={formState.form}
        updateField={formState.updateField}
        compact
      />
    ),
    costume: () => (
      <CostumeSection form={formState.form} updateField={formState.updateField} compact />
    ),
    vendor: () => (
      <VendorSection
        resource={resource}
        form={formState.form}
        updateField={formState.updateField}
        compact
      />
    ),
    acquisition: () => (
      <AcquisitionSection form={formState.form} updateField={formState.updateField} compact />
    ),
    contents: () => (
      <ContentsSection form={formState.form} updateField={formState.updateField} compact />
    ),
    notes: () => <NotesSection form={formState.form} updateField={formState.updateField} compact />,
    relationships: () => (
      <RelationshipCheckSection
        resourceType={resourceType}
        resourceId={resourceId}
        liveDbc={formState.liveDbc}
        liveDb={formState.liveDb}
        compact
      />
    ),
    rawdata: () => (
      <RawDataSection
        activeTab={activeTab}
        setActiveTab={setActiveTab}
        tabs={rawDataTabs}
        liveDbc={formState.liveDbc}
        liveDb={formState.liveDb}
        compact
      />
    ),
  };

  return (
    <>
      {sections.map((sectionId) => {
        const content = sectionRenderers[sectionId]();
        if (content === null) return null;
        return (
          <div key={sectionId} id={`section-${sectionId}`} className="scroll-mt-20">
            {content}
          </div>
        );
      })}
    </>
  );
}
