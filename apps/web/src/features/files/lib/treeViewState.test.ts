import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import {
  DEFAULT_TREE_VIEW_STATE,
  ancestorsOf,
  applyDelete,
  applyRename,
  isPathAtOrUnder,
  loadTreeViewState,
  remapPath,
  resolveExpanded,
  saveTreeViewState,
  selectPath,
  toggleExpanded,
} from "./treeViewState";

const TOP = ["sources/mounts", "sources/pets"];

/** vitest 跑在 node 环境，没有 localStorage：用内存 Map 模拟 Storage */
function installLocalStorage(): void {
  const store = new Map<string, string>();
  vi.stubGlobal("localStorage", {
    getItem: (key: string) => store.get(key) ?? null,
    setItem: (key: string, value: string) => {
      store.set(key, value);
    },
    removeItem: (key: string) => {
      store.delete(key);
    },
    clear: () => store.clear(),
    key: (index: number) => [...store.keys()][index] ?? null,
    get length() {
      return store.size;
    },
  });
}

describe("treeViewState persistence", () => {
  beforeEach(installLocalStorage);
  afterEach(() => vi.unstubAllGlobals());

  it("round-trips a state through localStorage per root", () => {
    saveTreeViewState("sources", {
      expanded: ["sources/mounts"],
      selectedPath: "sources/mounts/x",
    });
    saveTreeViewState("resources", { expanded: null, selectedPath: null });

    expect(loadTreeViewState("sources")).toEqual({
      expanded: ["sources/mounts"],
      selectedPath: "sources/mounts/x",
    });
    expect(loadTreeViewState("resources")).toEqual({ expanded: null, selectedPath: null });
  });

  it("falls back to the default state on missing or malformed data", () => {
    expect(loadTreeViewState("missing")).toEqual({ expanded: null, selectedPath: null });
    localStorage.setItem("file-tree-view:bad:v1", "{not json");
    localStorage.setItem("file-tree-view:bad2:v1", JSON.stringify({ expanded: "mounts" }));
    localStorage.setItem("file-tree-view:bad3:v1", JSON.stringify({ expanded: [1] }));
    expect(loadTreeViewState("bad")).toEqual({ expanded: null, selectedPath: null });
    expect(loadTreeViewState("bad2")).toEqual({ expanded: null, selectedPath: null });
    expect(loadTreeViewState("bad3")).toEqual({ expanded: null, selectedPath: null });
  });

  it("degrades silently when localStorage is unavailable", () => {
    vi.unstubAllGlobals();
    expect(loadTreeViewState("sources")).toEqual(DEFAULT_TREE_VIEW_STATE);
    expect(() =>
      saveTreeViewState("sources", { expanded: ["a"], selectedPath: null }),
    ).not.toThrow();
  });
});

describe("treeViewState path helpers", () => {
  it("detects path containment at any depth", () => {
    expect(isPathAtOrUnder("a/b", "a")).toBe(true);
    expect(isPathAtOrUnder("a", "a")).toBe(true);
    expect(isPathAtOrUnder("ab", "a")).toBe(false);
    expect(isPathAtOrUnder("a/c", "a/b")).toBe(false);
  });

  it("remaps the renamed path and everything under it", () => {
    expect(remapPath("a/b", "a/b", "a/c")).toBe("a/c");
    expect(remapPath("a/b/x/y", "a/b", "a/c")).toBe("a/c/x/y");
    expect(remapPath("a/bc", "a/b", "a/c")).toBe("a/bc");
  });

  it("lists ancestors below the root from outermost to innermost", () => {
    expect(ancestorsOf("sources/mounts/deer/Deer.m2")).toEqual([
      "sources/mounts",
      "sources/mounts/deer",
    ]);
    expect(ancestorsOf("sources/mounts")).toEqual([]);
    expect(ancestorsOf("sources")).toEqual([]);
  });
});

describe("treeViewState reducers", () => {
  it("expands only top-level dirs while never toggled", () => {
    const expanded = resolveExpanded({ expanded: null, selectedPath: null }, TOP);
    expect(expanded.has("sources/mounts")).toBe(true);
    expect(expanded.has("sources/mounts/deer")).toBe(false);
  });

  it("materializes top-level dirs on first toggle and keeps siblings expanded", () => {
    const collapsed = toggleExpanded({ expanded: null, selectedPath: null }, "sources/mounts", TOP);
    expect(collapsed.expanded).toEqual(["sources/pets"]);

    const deep = toggleExpanded(collapsed, "sources/pets/p1", TOP);
    expect(deep.expanded).toEqual(["sources/pets", "sources/pets/p1"]);
    const reopened = toggleExpanded(deep, "sources/pets/p1", TOP);
    expect(reopened.expanded).toEqual(["sources/pets"]);
  });

  it("selecting a path expands its ancestors without dropping materialized dirs", () => {
    const state = selectPath(
      { expanded: ["sources/pets"], selectedPath: null },
      "sources/mounts/deer/Deer.m2",
      TOP,
    );
    expect(state.selectedPath).toBe("sources/mounts/deer/Deer.m2");
    expect(state.expanded).toEqual(["sources/pets", "sources/mounts", "sources/mounts/deer"]);
  });

  it("selecting from the untouched default state materializes top-level dirs", () => {
    const state = selectPath(
      { expanded: null, selectedPath: null },
      "sources/mounts/deer/Deer.m2",
      TOP,
    );
    expect(state.expanded).toEqual([...TOP, "sources/mounts/deer"]);
  });

  it("selecting null only clears the selection", () => {
    expect(selectPath({ expanded: ["x"], selectedPath: "y" }, null, TOP)).toEqual({
      expanded: ["x"],
      selectedPath: null,
    });
  });

  it("applyRename moves expanded entries and the selection under the old path", () => {
    const state = {
      expanded: ["sources/mounts/deer", "sources/mounts/deer/sub", "sources/pets"],
      selectedPath: "sources/mounts/deer/Deer.m2",
    };
    const renamed = applyRename(state, "sources/mounts/deer", "sources/mounts/stag");
    expect(renamed.expanded).toEqual([
      "sources/mounts/stag",
      "sources/mounts/stag/sub",
      "sources/pets",
    ]);
    expect(renamed.selectedPath).toBe("sources/mounts/stag/Deer.m2");
    expect(applyRename({ expanded: null, selectedPath: null }, "a", "b")).toEqual({
      expanded: null,
      selectedPath: null,
    });
  });

  it("applyDelete prunes expanded entries and clears a selection under the path", () => {
    const state = {
      expanded: ["sources/mounts/deer", "sources/mounts/deer/sub", "sources/pets"],
      selectedPath: "sources/mounts/deer/Deer.m2",
    };
    const deleted = applyDelete(state, "sources/mounts/deer");
    expect(deleted.expanded).toEqual(["sources/pets"]);
    expect(deleted.selectedPath).toBeNull();

    const kept = applyDelete(
      { ...state, selectedPath: "sources/pets/p1.blp" },
      "sources/mounts/deer",
    );
    expect(kept.selectedPath).toBe("sources/pets/p1.blp");
  });
});
