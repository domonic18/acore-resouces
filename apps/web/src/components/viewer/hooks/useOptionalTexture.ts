import { useEffect, useState } from "react";
import { useThree } from "@react-three/fiber";
import * as THREE from "three";
import { MAX_ANISOTROPY } from "../constants";

/** 异步加载贴图；贴图是 sRGB 编码，必须声明 colorSpace 否则会被当作线性值导致发白。 */
export function useOptionalTexture(url: string | null): THREE.Texture | null {
  const [texture, setTexture] = useState<THREE.Texture | null>(null);
  const gl = useThree((state) => state.gl);

  useEffect(() => {
    if (!url) {
      setTexture(null);
      return;
    }

    const loader = new THREE.TextureLoader();
    loader.crossOrigin = "anonymous";
    let cancelled = false;
    loader.load(
      url,
      (loaded) => {
        if (cancelled) {
          loaded.dispose();
          return;
        }
        loaded.flipY = false;
        loaded.wrapS = THREE.RepeatWrapping;
        loaded.wrapT = THREE.RepeatWrapping;
        loaded.colorSpace = THREE.SRGBColorSpace;
        loaded.anisotropy = Math.min(MAX_ANISOTROPY, gl.capabilities.getMaxAnisotropy());
        loaded.needsUpdate = true;
        setTexture(loaded);
      },
      undefined,
      (err) => {
        console.error("[useOptionalTexture] failed to load", url, err);
      },
    );

    return () => {
      cancelled = true;
      setTexture((current) => {
        current?.dispose();
        return null;
      });
    };
  }, [url, gl]);

  return texture;
}
