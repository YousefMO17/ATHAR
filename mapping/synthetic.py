"""Original synthetic test maps (ATH-501), drawn for ATHAR, metric by construction.

They exist so that tests and CI never depend on an external dataset. Their dimensions are design
values of the test maps themselves ("measured" in the sense that the geometry is exactly this), not
measurements of a real building. Heights are unknown: the maps are 2D.
"""
from mapping.model import Entity, Environment, Obstacle, Opening, Room, Wall, dimension

SOURCE = {"dataset": "ATHAR synthetic", "source_id": None, "license": "Same as ATHAR",
          "attribution": "Drawn for ATHAR tests", "url": None}
SCALE = {"basis": "measured", "meters_per_unit": 1.0,
         "note": "Synthetic test geometry defined in metres; not a real building"}
T = 0.15  # wall thickness of the test maps


def _env(id_, name, size, walls, openings, rooms, obstacles=(), entities=(), start=None, notes=()):
    w, h = size
    thick = lambda: dimension(T, "measured", "synthetic map definition")
    unknown = lambda: dimension(None, "unknown")
    outer = [((0, 0), (w, 0)), ((w, 0), (w, h)), ((w, h), (0, h)), ((0, h), (0, 0))]
    return Environment(
        id=id_, name=name, source=SOURCE, scale=SCALE, bounds=(0.0, 0.0, float(w), float(h)),
        walls=[Wall(f"w{i}", a, b, thick(), unknown()) for i, (a, b) in enumerate(outer + list(walls))],
        openings=[Opening(f"o{i}", kind, a, b, dimension(round(((a[0] - b[0]) ** 2 + (a[1] - b[1]) ** 2) ** 0.5, 3),
                                                         "measured", "synthetic map definition"))
                  for i, (kind, a, b) in enumerate(openings)],
        rooms=[Room(f"r{i}", n, cat, poly) for i, (n, cat, poly) in enumerate(rooms)],
        obstacles=[Obstacle(f"b{i}", kind, poly, unknown()) for i, (kind, poly) in enumerate(obstacles)],
        entities=[Entity(f"e{i}", kind, x, y) for i, (kind, x, y) in enumerate(entities)],
        outline=[(0, 0), (w, 0), (w, h), (0, h)], start=start or {"x": 1.5, "y": 1.5, "yaw": 0.0},
        notes=list(notes))


def box(x0, y0, x1, y1):
    return [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]


def apartment_a01() -> Environment:
    """Living room and kitchen, a bedroom, and a back room reached only through a 0.45 m gap."""
    return _env(
        "synthetic-apartment-a01", "Apartment A-01 (synthetic)", (12, 8),
        walls=[((6, 0), (6, 8)), ((0, 5), (12, 5))],
        openings=[("door", (6, 2.0), (6, 3.0)),          # living room to kitchen
                  ("door", (2.0, 5), (3.0, 5)),          # living room to bedroom
                  ("opening", (6, 6.5), (6, 6.95))],     # bedroom to back room: 0.45 m
        rooms=[("Living room", "living", box(0, 0, 6, 5)), ("Kitchen", "kitchen", box(6, 0, 12, 5)),
               ("Bedroom", "bedroom", box(0, 5, 6, 8)), ("Back room", "storage", box(6, 5, 12, 8))],
        obstacles=[("furniture", box(3.6, 0.4, 5.4, 1.2)), ("furniture", box(8.5, 2.0, 10.0, 3.0)),
                   ("debris", box(1.0, 6.2, 2.0, 7.2)), ("furniture", box(10.6, 6.0, 11.6, 7.6))],
        entities=[("person", 9.0, 6.6), ("hazard", 4.5, 3.8), ("chair", 9.3, 1.4)],
        start={"x": 2.0, "y": 2.5, "yaw": 0.0})


def narrow_passage() -> Environment:
    """Two rooms joined only by a 2 m long passage, 0.45 m clear."""
    return _env(
        "synthetic-narrow-passage", "Narrow Passage Test (synthetic)", (12, 6),
        walls=[((5, 0), (5, 2.7)), ((5, 3.3), (5, 6)), ((7, 0), (7, 2.7)), ((7, 3.3), (7, 6)),
               ((5, 2.7), (7, 2.7)), ((5, 3.3), (7, 3.3))],
        openings=[],
        rooms=[("Entry hall", "hall", box(0, 0, 5, 6)), ("Passage", "corridor", box(5, 2.7, 7, 3.3)),
               ("Inner room", "room", box(7, 0, 12, 6))],
        entities=[("person", 10.0, 4.5)], start={"x": 2.0, "y": 3.0, "yaw": 0.0},
        notes=["Passage 0.60 m between wall centre lines, 0.45 m clear between wall faces"])


def obstructed_building() -> Environment:
    """A corridor half blocked by debris, with rooms on both sides."""
    return _env(
        "synthetic-obstructed-building", "Obstructed Building Test (synthetic)", (14, 7),
        walls=[((0, 2.5), (14, 2.5)), ((0, 4.5), (14, 4.5)), ((7, 0), (7, 2.5)), ((7, 4.5), (7, 7))],
        openings=[("door", (2.0, 2.5), (3.0, 2.5)), ("door", (10.0, 2.5), (11.0, 2.5)),
                  ("door", (3.0, 4.5), (4.0, 4.5)), ("door", (11.0, 4.5), (12.0, 4.5))],
        rooms=[("Room 1", "room", box(0, 0, 7, 2.5)), ("Room 2", "room", box(7, 0, 14, 2.5)),
               ("Corridor", "corridor", box(0, 2.5, 14, 4.5)), ("Room 3", "room", box(0, 4.5, 7, 7)),
               ("Room 4", "room", box(7, 4.5, 14, 7))],
        obstacles=[("debris", box(6.5, 2.575, 7.5, 4.0))],  # leaves about 0.42 m clear in the corridor
        entities=[("person", 12.5, 1.2), ("hazard", 6.0, 3.0)], start={"x": 1.5, "y": 3.5, "yaw": 0.0})


def open_hall() -> Environment:
    """One room with a few obstacles; everything is reachable by both robots."""
    return _env(
        "synthetic-open-hall", "Open Hall (synthetic)", (10, 7), walls=[], openings=[],
        rooms=[("Hall", "hall", box(0, 0, 10, 7))],
        obstacles=[("column", box(4.8, 3.3, 5.2, 3.7)), ("furniture", box(7.0, 1.0, 8.5, 2.0))],
        entities=[("chair", 8.0, 5.5)], start={"x": 1.5, "y": 3.5, "yaw": 0.0})


BUILTIN = {f().id: f for f in (apartment_a01, narrow_passage, obstructed_building, open_hall)}
