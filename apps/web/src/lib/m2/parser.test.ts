import { describe, expect, it } from "vitest";
import { parseM2, parseSkin } from "./parser";
import {
  M2_HEADER_SIZE,
  M2_MAGIC,
  M2_VERSION_CATACLYSM,
  M2_VERSION_WOTLK,
  SKIN_MAGIC,
} from "./constants";

interface HeaderSpec {
  version: number;
  name?: string;
  textures?: { type: number; flags: number; filename: string }[];
}

function buildM2Buffer(spec: HeaderSpec): ArrayBuffer {
  const nameBytes = new TextEncoder().encode(spec.name ?? "test");
  const prefixSize = M2_HEADER_SIZE;

  const headerFields: number[] = [];
  const pushArray = (count = 0, offset = 0) => headerFields.push(count, offset);
  const pushUint = (value = 0) => headerFields.push(value);

  pushUint(); // global_flags
  pushArray(); // globalSequences
  pushArray(); // sequences
  pushArray(); // animationLookup
  pushArray(); // bones
  pushArray(); // keyBoneLookup
  pushArray(); // vertices
  if (spec.version === M2_VERSION_WOTLK) {
    pushUint(); // numViews
    pushUint(); // numSkinProfiles
  } else {
    pushUint(); // num_skin_profiles
  }
  pushArray(); // colors

  const textures = spec.textures ?? [];
  const texturesHeaderIndex = headerFields.length;
  pushArray(textures.length, 0); // offset 在算出 header 大小后回填
  pushArray(); // transparency
  pushArray(); // textureAnimations
  pushArray(); // textureReplaceLookup
  pushArray(); // materials
  pushArray(); // boneLookupTable
  pushArray(); // textureLookups

  const headerSize = prefixSize + headerFields.length * 4;
  const nameOffset = headerSize;
  const texturesOffset = nameOffset + nameBytes.length;
  if (textures.length > 0) {
    headerFields[texturesHeaderIndex + 1] = texturesOffset;
  }
  const textureRecordsSize = textures.length * 16;
  const filenames = textures.map((t) => new TextEncoder().encode(t.filename));
  const filenamesOffset = texturesOffset + textureRecordsSize;
  const totalSize = filenamesOffset + filenames.reduce((sum, f) => sum + f.length, 0);

  const buffer = new ArrayBuffer(totalSize);
  const view = new DataView(buffer);
  view.setUint32(0, M2_MAGIC, true);
  view.setUint32(4, spec.version, true);
  view.setUint32(8, nameBytes.length, true);
  view.setUint32(12, nameOffset, true);
  new Uint8Array(buffer, nameOffset, nameBytes.length).set(nameBytes);

  let cursor = prefixSize;
  for (const value of headerFields) {
    view.setUint32(cursor, value, true);
    cursor += 4;
  }
  if (cursor !== headerSize) throw new Error("header size mismatch");

  let filenameCursor = filenamesOffset;
  textures.forEach((texture, index) => {
    const recordOffset = texturesOffset + index * 16;
    view.setUint32(recordOffset, texture.type, true);
    view.setUint32(recordOffset + 4, texture.flags, true);
    const bytes = filenames[index];
    if (!bytes) throw new Error("missing filename bytes");
    view.setUint32(recordOffset + 8, bytes.length, true);
    view.setUint32(recordOffset + 12, filenameCursor, true);
    new Uint8Array(buffer, filenameCursor, bytes.length).set(bytes);
    filenameCursor += bytes.length;
  });

  return buffer;
}

describe("parseM2", () => {
  it("魔数错误抛出 Invalid M2 magic", () => {
    const buffer = new ArrayBuffer(16);
    new DataView(buffer).setUint32(0, 0xdeadbeef, true);
    expect(() => parseM2(buffer)).toThrow(/Invalid M2 magic/);
  });

  it("不支持的版本抛出 Unsupported M2 version", () => {
    const buffer = new ArrayBuffer(16);
    const view = new DataView(buffer);
    view.setUint32(0, M2_MAGIC, true);
    view.setUint32(4, 262, true);
    expect(() => parseM2(buffer)).toThrow(/Unsupported M2 version/);
  });

  it("解析最小 WotLK (263) 模型：名称与空表", () => {
    const parsed = parseM2(buildM2Buffer({ version: M2_VERSION_WOTLK, name: "minimal" }));
    expect(parsed.version).toBe(263);
    expect(parsed.name).toBe("minimal");
    expect(parsed.vertices).toEqual([]);
    expect(parsed.bones).toEqual([]);
    expect(parsed.sequences).toEqual([]);
    expect(parsed.textures).toEqual([]);
  });

  it("解析最小 Cataclysm (264) 模型", () => {
    const parsed = parseM2(buildM2Buffer({ version: M2_VERSION_CATACLYSM, name: "cata" }));
    expect(parsed.version).toBe(264);
    expect(parsed.name).toBe("cata");
    expect(parsed.vertices).toEqual([]);
  });

  it("按绝对偏移读取贴图文件名", () => {
    const parsed = parseM2(
      buildM2Buffer({
        version: M2_VERSION_WOTLK,
        name: "tex",
        textures: [
          { type: 11, flags: 3, filename: "armorreflect.blp" },
          { type: 0, flags: 0, filename: "body01.blp" },
        ],
      }),
    );
    expect(parsed.textures).toEqual([
      { type: 11, flags: 3, filename: "armorreflect.blp" },
      { type: 0, flags: 0, filename: "body01.blp" },
    ]);
  });
});

describe("parseSkin", () => {
  it("魔数错误抛出 Invalid skin magic", () => {
    const buffer = new ArrayBuffer(44);
    const view = new DataView(buffer);
    view.setUint32(0, 0x12345678, true);
    expect(() => parseSkin(buffer)).toThrow(/Invalid skin magic/);
  });

  it("解析空 skin：五组数组头均为空", () => {
    const buffer = new ArrayBuffer(44);
    const view = new DataView(buffer);
    view.setUint32(0, SKIN_MAGIC, true);
    const skin = parseSkin(buffer);
    expect(skin.indices).toHaveLength(0);
    expect(skin.triangles).toHaveLength(0);
    expect(skin.submeshes).toEqual([]);
    expect(skin.batches).toEqual([]);
    expect(skin.skinBoneIndices).toHaveLength(0);
  });
});
