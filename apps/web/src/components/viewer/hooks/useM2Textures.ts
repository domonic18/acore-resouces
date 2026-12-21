import { useMemo } from "react";
import { getBlpCompositeUrl, getBlpPreviewUrl } from "@/shared/resources";
import type { ParsedM2 } from "@/lib/m2/types";
import type { ModelPreview } from "@/shared/types";

function extractVariationSuffix(path: string): string | null {
  const name = path.split("/").pop()?.replace(".blp", "") ?? "";
  const lastUnderscore = name.lastIndexOf("_");
  if (lastUnderscore <= 0) {
    return null;
  }
  return name.slice(lastUnderscore + 1).toLowerCase();
}

function resolveSkinTextures(
  selectedPath: string | null | undefined,
  blpFiles: string[],
  modelFolder: string,
): string[] {
  if (!selectedPath) {
    return blpFiles.filter(function (path) {
      return path.toLowerCase().includes(modelFolder.toLowerCase());
    });
  }

  const suffix = extractVariationSuffix(selectedPath);
  if (!suffix) {
    return [selectedPath];
  }

  const matching = blpFiles.filter(function (path) {
    const name = path.split("/").pop()?.replace(".blp", "").toLowerCase() ?? "";
    return name.endsWith(`_${suffix}`);
  });

  return matching.length > 0 ? matching.sort() : [selectedPath];
}

function resolveVariationPath(
  variation: string | null | undefined,
  blpFiles: string[],
): string | null {
  if (!variation) return null;
  const target = variation
    .toLowerCase()
    .replace(/\\/g, "/")
    .replace(/\.blp$/, "");

  const exactMatch = blpFiles.find((path) => {
    const name = path
      .replace(/\\/g, "/")
      .split("/")
      .pop()
      ?.toLowerCase()
      .replace(/\.blp$/, "");
    return name === target;
  });
  if (exactMatch) return exactMatch;

  const normalizedTarget = target.replace(/\//g, "\\");
  const containsMatch = blpFiles.find((path) => {
    const normalizedPath = path.toLowerCase().replace(/\\/g, "/");
    return normalizedPath.includes(target) || path.toLowerCase().includes(normalizedTarget);
  });
  return containsMatch ?? null;
}

export function useM2Textures(
  parsed: ParsedM2 | null,
  preview: ModelPreview,
  selectedTexture?: string | null,
  selectedVariations?: [string | null, string | null, string | null] | null,
): Record<number, string> {
  return useMemo(
    function () {
      const urls: Record<number, string> = {};
      if (!parsed) return urls;

      parsed.m2.textures.forEach(function (texture, index) {
        if (texture.type === 0 && texture.filename) {
          const baseName = texture.filename
            .replace(/\\/g, "/")
            .split("/")
            .pop()
            ?.toLowerCase()
            .replace(/\.blp$/, "");
          if (!baseName) return;

          const exactMatch = preview.blp_files.find(function (path) {
            const name = path
              .split("/")
              .pop()
              ?.toLowerCase()
              .replace(/\.blp$/, "");
            return name === baseName;
          });
          const candidate =
            exactMatch ??
            preview.blp_files.find(function (path) {
              return path.toLowerCase().includes(baseName);
            });
          if (candidate) {
            urls[index] = getBlpPreviewUrl(candidate, undefined, true);
          }
        }
      });

      // 玩家种族模型：贴图类型槽（1 身体 / 2 面部 / 6 头发 / 7 胡须 / 8 内衣）取服务端合成图
      const textureSlots = preview.texture_slots ?? [];
      parsed.m2.textures.forEach(function (texture, index) {
        const slot = textureSlots.find(function (candidate) {
          return candidate.texture_type === texture.type;
        });
        if (slot) {
          urls[index] = getBlpCompositeUrl(slot.width, slot.height, slot.layers ?? []);
        }
      });

      const skinSlots = parsed.m2.textures
        .map(function (texture, index) {
          return { texture, index };
        })
        .filter(function ({ texture, index }) {
          return (
            (texture.type === 11 || texture.type === 12 || texture.type === 13) && !urls[index]
          );
        })
        .map(function ({ index }) {
          return index;
        });

      if (selectedVariations) {
        selectedVariations.forEach(function (variation, arrayIndex) {
          const slot = skinSlots[arrayIndex];
          if (slot === undefined) return;
          const path = resolveVariationPath(variation, preview.blp_files);
          if (path) {
            urls[slot] = getBlpPreviewUrl(path, undefined, true);
          }
        });
      } else {
        const skinTextures = resolveSkinTextures(
          selectedTexture,
          preview.blp_files,
          preview.model_folder,
        );
        skinTextures.forEach(function (path, arrayIndex) {
          const slot = skinSlots[arrayIndex];
          if (slot !== undefined) {
            urls[slot] = getBlpPreviewUrl(path, undefined, true);
          }
        });
      }

      return urls;
    },
    [parsed, preview, selectedTexture, selectedVariations],
  );
}
