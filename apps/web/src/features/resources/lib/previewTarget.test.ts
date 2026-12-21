import { describe, expect, it } from "vitest";
import type { ModelPreview, Resource } from "@/shared/types";
import {
  livePreviewScale,
  previewVariations,
  resolvePreviewVariations,
  resourcePreviewScale,
} from "./previewTarget";

function resourceOf(resourceType: "mount" | "costume", scale: number): Resource {
  return {
    resource_type: resourceType,
    costume: { scale },
    dbc: { creature_display_info: { scale } },
  } as unknown as Resource;
}

describe("previewTarget", () => {
  it("returns no variations when all slots are empty", () => {
    expect(previewVariations(undefined)).toBeUndefined();
    expect(previewVariations({ texture_variations: ["", "", ""] } as ModelPreview)).toBeUndefined();
  });

  it("maps texture variations into nullable slots", () => {
    expect(previewVariations({ texture_variations: ["A", "", "C"] } as ModelPreview)).toEqual([
      "A",
      null,
      "C",
    ]);
  });

  it("prefers live variations over resolved preview slots", () => {
    expect(
      resolvePreviewVariations(["Live", null, null], {
        texture_variations: ["Saved", "", ""],
      } as ModelPreview),
    ).toEqual(["Live", null, null]);
  });

  it("falls back to preview variations when live slots are empty", () => {
    expect(
      resolvePreviewVariations([null, null, null], {
        texture_variations: ["Saved", "", ""],
      } as ModelPreview),
    ).toEqual(["Saved", null, null]);
  });

  it("reads scale from the type-specific source", () => {
    expect(resourcePreviewScale(resourceOf("costume", 1.8))).toBe(1.8);
    expect(resourcePreviewScale(resourceOf("mount", 0.6))).toBe(0.6);
  });

  it("uses live costume scale and ignores display scale for costumes", () => {
    expect(
      livePreviewScale(resourceOf("costume", 1.8), {
        costumeScale: "2.2",
        displayScale: 9,
      }),
    ).toBe(2.2);
  });

  it("uses live display scale for mounts", () => {
    expect(
      livePreviewScale(resourceOf("mount", 0.6), {
        costumeScale: 4,
        displayScale: "1.25",
      }),
    ).toBe(1.25);
  });

  it("falls back to 1 when live scale is empty", () => {
    expect(livePreviewScale(resourceOf("costume", 1.8), { costumeScale: "" })).toBe(1);
  });
});
