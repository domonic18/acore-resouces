import { describe, expect, it } from "vitest";
import { RESOURCE_TYPES } from "@/shared/resourceTypes";
import { getResourceDetailDescriptor } from "./detailDescriptors";

describe("detail descriptors", () => {
  it("covers every resource type", () => {
    for (const type of RESOURCE_TYPES) {
      expect(getResourceDetailDescriptor(type).basicFields.length).toBeGreaterThan(0);
    }
  });

  it("exposes the category field as a select for every type", () => {
    const categoryKeys = {
      mount: "mount_type",
      pet: "pet_type",
      npc: "npc_type",
      costume: "costume_type",
      item: "item_type",
    } as const;

    for (const type of RESOURCE_TYPES) {
      const fields = getResourceDetailDescriptor(type).basicFields;
      const category = fields.find((field) => field.key === categoryKeys[type]);
      expect(category?.kind).toBe("select");
    }
  });

  it("defines raw data tabs containing the default tab", () => {
    for (const type of RESOURCE_TYPES) {
      const descriptor = getResourceDetailDescriptor(type);
      expect(descriptor.rawDataTabs.length).toBeGreaterThan(0);
      expect(descriptor.rawDataTabs.some((tab) => tab.key === descriptor.defaultRawDataTab)).toBe(
        true,
      );
    }
  });

  it("tailors costume raw data to its SQL/DBC contract", () => {
    const descriptor = getResourceDetailDescriptor("costume");
    const keys = descriptor.rawDataTabs.map((tab) => tab.key);
    expect(keys).toContain("costume");
    expect(keys).toContain("item");
    expect(keys).toContain("item_template");
    expect(keys).not.toContain("spell");
    expect(keys).not.toContain("creature_template");
    expect(keys).not.toContain("creature_model_info");
  });

  it("only mounts derive spell movement fields", () => {
    expect(getResourceDetailDescriptor("mount").spellMovementField).toBe("mount_type");
    expect(getResourceDetailDescriptor("pet").spellMovementField).toBeUndefined();
    expect(getResourceDetailDescriptor("npc").spellMovementField).toBeUndefined();
    expect(getResourceDetailDescriptor("costume").spellMovementField).toBeUndefined();
    expect(getResourceDetailDescriptor("item").spellMovementField).toBeUndefined();
  });
});
