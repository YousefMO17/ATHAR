import { useEffect, useState } from "react";
import { get } from "./api";
import type { MapGeometry } from "./types";

const cache = new Map<string, MapGeometry>();

/** The inserted map's geometry, fetched once per map from ATHAR Core (never ground-truth entities). */
export function useGeometry(mapId: string | null | undefined): MapGeometry | null {
  const [geometry, setGeometry] = useState<MapGeometry | null>(mapId ? cache.get(mapId) ?? null : null);
  useEffect(() => {
    if (!mapId) { setGeometry(null); return; }
    if (cache.has(mapId)) { setGeometry(cache.get(mapId)!); return; }
    let live = true;
    get<MapGeometry>(`/maps/${encodeURIComponent(mapId)}`).then((g) => {
      if (g) cache.set(mapId, g);
      if (live) setGeometry(g);
    });
    return () => { live = false; };
  }, [mapId]);
  return geometry;
}
