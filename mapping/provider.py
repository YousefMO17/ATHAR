"""Map providers and the map catalog (ATH-501, ATH-503).

A provider lists environments and loads one by ID. Today there are two: the original synthetic test
maps, and the processed dataset cache written by `tools/prepare_maps.py`. A future ROS 2 provider
(a SLAM `nav_msgs/OccupancyGrid` from the real robot) implements the same two methods; it is not
implemented yet and the catalog says so instead of pretending.

The catalog adds the navigation validation of every map, computed once per process.
"""
from __future__ import annotations

import json
import os
from pathlib import Path

from mapping.model import Environment
from mapping.render import svg_preview
from mapping.synthetic import BUILTIN
from mapping.validate import validate

ROOT = Path(__file__).resolve().parents[1]


def datasets_dir() -> Path:
    return Path(os.environ.get("ATHAR_DATASETS_DIR") or ROOT / "datasets")


class SyntheticProvider:
    name = "synthetic"

    def ids(self) -> list[str]:
        return list(BUILTIN)

    def load(self, map_id: str) -> Environment:
        return BUILTIN[map_id]()


class DatasetCacheProvider:
    """Processed maps in `<datasets>/processed/maps/<id>.json`, listed in `catalog.json`."""

    name = "dataset"

    def __init__(self, folder: Path | None = None):
        self.folder = (folder or datasets_dir()) / "processed"

    def _index(self) -> dict[str, dict]:
        index = self.folder / "catalog.json"
        if not index.exists():
            return {}
        return {e["id"]: e for e in json.loads(index.read_text(encoding="utf-8"))["maps"]}

    def ids(self) -> list[str]:
        return list(self._index())

    def validation(self, map_id: str) -> dict | None:
        """Stats computed when the map was prepared; every listed map passed validation then."""
        entry = self._index().get(map_id)
        return {"ok": True, "problems": [], "stats": entry["stats"]} if entry and "stats" in entry else None

    def load(self, map_id: str) -> Environment:
        return Environment.load(self.folder / "maps" / f"{map_id}.json")


class Ros2MapProvider:
    """Placeholder for maps from the robots' ROS 2 mapping stack (O-01). Not implemented."""

    name = "ros2"

    def ids(self) -> list[str]:
        return []

    def load(self, map_id: str) -> Environment:
        raise LookupError("the ROS 2 map provider is not implemented yet (no robot mapping stack)")


class MapCatalog:
    def __init__(self, providers=None):
        self.providers = providers or [SyntheticProvider(), DatasetCacheProvider(), Ros2MapProvider()]
        self._entries: dict[str, dict] = {}
        self._cache: dict[str, Environment] = {}

    def _provider(self, map_id: str):
        for p in self.providers:
            if map_id in p.ids():
                return p
        raise LookupError(f"no map {map_id!r}")

    def load(self, map_id: str) -> Environment:
        """The environment centred on (0, 0) as the simulator uses it. Translation only, never scaled."""
        if map_id not in self._cache:
            self._cache[map_id] = self._provider(map_id).load(map_id).centred()
        return self._cache[map_id]

    def entry(self, map_id: str) -> dict:
        if map_id not in self._entries:
            env = self.load(map_id)
            provider = self._provider(map_id)
            report = (getattr(provider, "validation", lambda _id: None)(map_id)) or validate(env)
            self._entries[map_id] = {
                "id": env.id, "name": env.name, "provider": self._provider(map_id).name, "source": env.source,
                "scale": env.scale, "revision": env.revision, "width_m": round(env.width, 3),
                "height_m": round(env.height, 3), "rooms": [{"name": r.name, "category": r.category,
                                                             "area_m2": round(r.area, 2)} for r in env.rooms],
                "openings": len(env.openings), "ready": report["ok"], "problems": report["problems"],
                "stats": report["stats"], "preview_svg": svg_preview(env),
            }
        return self._entries[map_id]

    def entries(self, query: str = "") -> list[dict]:
        q = query.lower().strip()
        out = []
        for p in self.providers:
            for map_id in p.ids():
                try:
                    e = self.entry(map_id)
                except (OSError, ValueError, KeyError) as error:
                    e = {"id": map_id, "name": map_id, "provider": p.name, "ready": False,
                         "problems": [f"cannot load: {error}"]}
                if not q or q in e["name"].lower() or q in map_id.lower() or q in json.dumps(e.get("source", "")).lower():
                    out.append(e)
        return out
