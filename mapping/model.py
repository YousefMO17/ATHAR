"""ATHAR environment format `athar-map-1` (ATH-501): metric indoor geometry for navigation.

All coordinates are metres in the map's own frame (`frame_id` "map", x right, y up). Every
dimension that may come from a measurement carries its basis, so a map from a metric dataset, an
assumption for the simulator and a future measurement from a robot are never confused:

    {"value": 0.15, "basis": "measured" | "estimated" | "assumed" | "unknown",
     "uncertainty_m": 0.01 | null, "source": "Swiss Dwellings v3.0.0"}

A pre-mapped environment is imported geometry (a floor plan), not a map built by a robot's LiDAR
or SLAM. Entities (people, hazards) are ground truth for the simulator and for evaluation only;
robots never receive them (see mapping/provider.py).
"""
from __future__ import annotations

import json
import math
from dataclasses import dataclass, field
from pathlib import Path

FORMAT = "athar-map-1"
BASES = ("measured", "estimated", "assumed", "unknown")
Point = tuple[float, float]


def dimension(value: float | None, basis: str, source: str = "", uncertainty_m: float | None = None) -> dict:
    if basis not in BASES:
        raise ValueError(f"unknown dimension basis {basis!r}")
    if (value is None) != (basis == "unknown"):
        raise ValueError("a dimension has a value exactly when its basis is not 'unknown'")
    return {"value": value, "basis": basis, "uncertainty_m": uncertainty_m, "source": source}


@dataclass
class Wall:
    id: str
    a: Point
    b: Point
    thickness: dict
    height: dict
    polygon: list | None = None  # exact footprint when the source gives one (Swiss Dwellings)

    @property
    def length(self) -> float:
        return math.dist(self.a, self.b)


@dataclass
class Opening:
    """A passable gap in a wall: a door, an open doorway or an opening between rooms."""

    id: str
    kind: str  # door, opening
    a: Point
    b: Point
    width: dict
    depth_m: float | None = None  # wall depth to cut through, when the source gives it


@dataclass
class Room:
    id: str
    name: str
    category: str
    polygon: list[Point]

    @property
    def area(self) -> float:
        p = self.polygon
        return abs(sum(p[i][0] * p[(i + 1) % len(p)][1] - p[(i + 1) % len(p)][0] * p[i][1]
                       for i in range(len(p)))) / 2


@dataclass
class Obstacle:
    id: str
    kind: str  # furniture, debris, column, fixture
    polygon: list[Point]
    height: dict


@dataclass
class Entity:
    """Ground truth that a perception system may detect: a person, a hazard, an object."""

    id: str
    kind: str
    x: float
    y: float
    radius_m: float = 0.25


@dataclass
class Environment:
    id: str
    name: str
    source: dict
    scale: dict
    bounds: tuple[float, float, float, float]  # min_x, min_y, max_x, max_y
    walls: list[Wall] = field(default_factory=list)
    openings: list[Opening] = field(default_factory=list)
    rooms: list[Room] = field(default_factory=list)
    obstacles: list[Obstacle] = field(default_factory=list)
    entities: list[Entity] = field(default_factory=list)
    outline: list[Point] | None = None  # building footprint; outside it is not navigable
    start: dict = field(default_factory=dict)  # suggested start pose of Jaafar {x, y, yaw}
    revision: int = 1
    notes: list[str] = field(default_factory=list)

    @property
    def width(self) -> float:
        return self.bounds[2] - self.bounds[0]

    @property
    def height(self) -> float:
        return self.bounds[3] - self.bounds[1]

    def to_dict(self, ground_truth: bool = True) -> dict:
        data = {
            "format": FORMAT, "id": self.id, "name": self.name, "revision": self.revision, "frame_id": "map",
            "units": "m", "source": self.source, "scale": self.scale, "bounds": list(self.bounds),
            "outline": [list(p) for p in self.outline] if self.outline else None, "start": self.start,
            "walls": [{"id": w.id, "a": list(w.a), "b": list(w.b), "thickness": w.thickness, "height": w.height,
                       **({"polygon": [list(q) for q in w.polygon]} if w.polygon else {})} for w in self.walls],
            "openings": [{"id": o.id, "kind": o.kind, "a": list(o.a), "b": list(o.b), "width": o.width,
                          **({"depth_m": o.depth_m} if o.depth_m else {})} for o in self.openings],
            "rooms": [{"id": r.id, "name": r.name, "category": r.category, "polygon": [list(p) for p in r.polygon]}
                      for r in self.rooms],
            "obstacles": [{"id": o.id, "kind": o.kind, "polygon": [list(p) for p in o.polygon], "height": o.height}
                          for o in self.obstacles],
            "notes": self.notes,
        }
        if ground_truth:
            data["entities"] = [{"id": e.id, "kind": e.kind, "x": e.x, "y": e.y, "radius_m": e.radius_m}
                                for e in self.entities]
        return data

    @classmethod
    def from_dict(cls, d: dict) -> "Environment":
        if d.get("format") != FORMAT:
            raise ValueError(f"not an {FORMAT} map")
        pt = lambda p: (float(p[0]), float(p[1]))
        return cls(
            id=d["id"], name=d["name"], source=d["source"], scale=d["scale"], bounds=tuple(d["bounds"]),
            revision=d.get("revision", 1), start=d.get("start") or {}, notes=d.get("notes", []),
            outline=[pt(p) for p in d["outline"]] if d.get("outline") else None,
            walls=[Wall(w["id"], pt(w["a"]), pt(w["b"]), w["thickness"], w["height"],
                        [pt(q) for q in w["polygon"]] if w.get("polygon") else None) for w in d["walls"]],
            openings=[Opening(o["id"], o["kind"], pt(o["a"]), pt(o["b"]), o["width"], o.get("depth_m")) for o in d["openings"]],
            rooms=[Room(r["id"], r["name"], r["category"], [pt(p) for p in r["polygon"]]) for r in d["rooms"]],
            obstacles=[Obstacle(o["id"], o["kind"], [pt(p) for p in o["polygon"]], o["height"])
                       for o in d["obstacles"]],
            entities=[Entity(e["id"], e["kind"], e["x"], e["y"], e.get("radius_m", 0.25))
                      for e in d.get("entities", [])],
        )

    def save(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(self.to_dict(), indent=1), encoding="utf-8")

    @classmethod
    def load(cls, path: Path) -> "Environment":
        return cls.from_dict(json.loads(path.read_text(encoding="utf-8")))

    def centred(self) -> "Environment":
        """The same map shifted so its bounds are centred on (0, 0), as the simulator's area is.
        A translation only: no scaling, so every metric dimension is kept."""
        cx, cy = (self.bounds[0] + self.bounds[2]) / 2, (self.bounds[1] + self.bounds[3]) / 2
        if abs(cx) < 1e-9 and abs(cy) < 1e-9:
            return self
        d = json.loads(json.dumps(self.to_dict()))
        move = lambda p: [round(p[0] - cx, 4), round(p[1] - cy, 4)]
        for w in d["walls"] + d["openings"]:
            w["a"], w["b"] = move(w["a"]), move(w["b"])
            if w.get("polygon"):
                w["polygon"] = [move(q) for q in w["polygon"]]
        for r in d["rooms"] + d["obstacles"]:
            r["polygon"] = [move(p) for p in r["polygon"]]
        if d["outline"]:
            d["outline"] = [move(p) for p in d["outline"]]
        for e in d["entities"]:
            e["x"], e["y"] = move((e["x"], e["y"]))
        if d["start"]:
            d["start"]["x"], d["start"]["y"] = move((d["start"]["x"], d["start"]["y"]))
        b = d["bounds"]
        d["bounds"] = [round(b[0] - cx, 4), round(b[1] - cy, 4), round(b[2] - cx, 4), round(b[3] - cy, 4)]
        d["notes"] = d["notes"] + [f"translated by ({-cx:.3f}, {-cy:.3f}) m to centre the map; not scaled"]
        return Environment.from_dict(d)
