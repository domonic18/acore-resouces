import { describe, expect, it } from "vitest";
import { assetPathToModelName } from "./modelPath";

describe("assetPathToModelName", () => {
  it("strips project-relative resource root", () => {
    expect(
      assetPathToModelName("sources/mounts/0366-Panther/ShadowStalkerPanther.m2", "0366-Panther"),
    ).toBe("creature\\ShadowStalkerPanther.m2");
  });

  it("keeps nested subfolders inside the model folder", () => {
    expect(assetPathToModelName("sources/pets/0007-Owl/sub/owl.M2", "0007-Owl")).toBe(
      "creature\\sub\\owl.m2",
    );
  });

  it("handles absolute paths by locating the model folder segment", () => {
    expect(
      assetPathToModelName("/opt/data/sources/mounts/0002-Raptor/model.m2", "0002-Raptor"),
    ).toBe("creature\\model.m2");
  });

  it("handles a path already relative to the model folder", () => {
    expect(assetPathToModelName("0002-Raptor/Inner/model.m2", "0002-Raptor")).toBe(
      "creature\\Inner\\model.m2",
    );
  });

  it("falls back to the full path when the folder does not match", () => {
    expect(assetPathToModelName("custom/model.m2", "other")).toBe("creature\\custom\\model.m2");
  });
});
