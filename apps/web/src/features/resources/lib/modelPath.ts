/**
 * 资源文件相对路径 → M2 ModelName。
 *
 * 相对路径可能是项目根相对（sources/{root}/{folder}/...）或绝对路径，
 * 这里按 model_folder 目录段截取目录内相对路径，统一成客户端要求的
 * creature\...\文件.m2 形式（扩展名小写）。
 */
export function assetPathToModelName(relativePath: string, modelFolder: string): string {
  const normalizedPath = relativePath.replace(/\\/g, "/");
  const folder = modelFolder.replace(/\\/g, "/").replace(/^\/+|\/+$/g, "");
  let normalized = normalizedPath;

  if (folder) {
    const marker = `/${folder}/`;
    const markerIndex = normalizedPath.lastIndexOf(marker);
    if (markerIndex >= 0) {
      normalized = normalizedPath.slice(markerIndex + marker.length);
    } else if (normalizedPath.startsWith(`${folder}/`)) {
      normalized = normalizedPath.slice(folder.length + 1);
    }
  }

  normalized = normalized.replace(/\.M2$/i, ".m2").replace(/\//g, "\\");
  return `creature\\${normalized}`;
}
