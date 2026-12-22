import { describe, expect, it } from "vitest";
import { EMPTY_SELECTION, nextSelection, pruneSelection, remapSelection } from "./selection";
import type { FileTreeNode } from "@/shared/files";

function file(path: string): FileTreeNode {
  return { name: path.slice(path.lastIndexOf("/") + 1), path, type: "file" };
}

const M2 = file("sources/mounts/deer/Deer.m2");
const SKIN = file("sources/mounts/deer/Deer00.skin");
const TEX = file("sources/mounts/deer/Deer.blp");
const OTHER_TEX = file("sources/mounts/stag/Stag.blp");

describe("nextSelection", () => {
  it("selects the clicked node and clears the texture override by default", () => {
    expect(nextSelection({ file: M2, texture: TEX.path }, SKIN)).toEqual({
      file: SKIN,
      texture: null,
    });
    expect(nextSelection({ file: M2, texture: TEX.path }, M2)).toEqual({ file: M2, texture: null });
  });

  it("switches only the texture when a sibling .blp is clicked under the selected m2", () => {
    expect(nextSelection({ file: M2, texture: null }, TEX)).toEqual({
      file: M2,
      texture: TEX.path,
    });
  });

  it("treats a .blp outside the selected m2's directory as a new file selection", () => {
    expect(nextSelection({ file: M2, texture: TEX.path }, OTHER_TEX)).toEqual({
      file: OTHER_TEX,
      texture: null,
    });
    expect(nextSelection(EMPTY_SELECTION, TEX)).toEqual({ file: TEX, texture: null });
  });
});

describe("remapSelection", () => {
  it("moves the selected file and texture when an ancestor directory is renamed", () => {
    const moved = remapSelection(
      { file: M2, texture: TEX.path },
      "sources/mounts/deer",
      "sources/mounts/stag",
    );
    expect(moved.file?.path).toBe("sources/mounts/stag/Deer.m2");
    expect(moved.file?.name).toBe("Deer.m2");
    expect(moved.texture).toBe("sources/mounts/stag/Deer.blp");
  });

  it("updates the file name when the selected file itself is renamed", () => {
    const moved = remapSelection(
      { file: M2, texture: null },
      M2.path,
      "sources/mounts/deer/deer.m2",
    );
    expect(moved.file?.name).toBe("deer.m2");
  });

  it("leaves entries outside the renamed path untouched and keeps the same node reference", () => {
    const moved = remapSelection(
      { file: OTHER_TEX, texture: null },
      "sources/mounts/deer",
      "sources/mounts/stag",
    );
    expect(moved.file).toBe(OTHER_TEX);
    expect(remapSelection(EMPTY_SELECTION, "a", "b")).toEqual(EMPTY_SELECTION);
  });
});

describe("pruneSelection", () => {
  it("clears the selection and texture that fall under the removed path", () => {
    expect(pruneSelection({ file: M2, texture: TEX.path }, "sources/mounts/deer")).toEqual({
      file: null,
      texture: null,
    });
  });

  it("keeps entries outside the removed path and only drops the texture inside it", () => {
    expect(pruneSelection({ file: OTHER_TEX, texture: null }, "sources/mounts/deer")).toEqual({
      file: OTHER_TEX,
      texture: null,
    });
    expect(pruneSelection({ file: M2, texture: TEX.path }, "sources/mounts/deer/Deer.blp")).toEqual(
      { file: M2, texture: null },
    );
  });
});
