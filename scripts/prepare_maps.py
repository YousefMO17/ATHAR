"""Prepare the curated map set from downloaded datasets (ATH-503).

    .venv\\Scripts\\python scripts\\prepare_maps.py            # Swiss Dwellings, 20 maps
    .venv\\Scripts\\python scripts\\prepare_maps.py --houseexpo 4

Reads `datasets/raw/` and writes `datasets/processed/` (both outside Git):
  maps/<id>.json        athar-map-1, with seeded ground-truth entities for evaluation
  thumbnails/<id>.svg   geometry preview without entities
  catalog.json          id, name, source, licence, scale, readiness, validation stats
  rejected.json         every candidate not taken, with the reason

Selection is deterministic: candidates in file order, one floor per building, size 4-45 m, valid for
navigation (mapping/validate.py), the same geometry only once. Download the raw files first; see
docs/MAP_DATASETS.md.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from mapping.datasets import (houseexpo_maps, houseexpo_to_env, place_entities, size_ok,  # noqa: E402
                              swiss_floors, swiss_to_env)
from mapping.provider import datasets_dir  # noqa: E402
from mapping.render import svg_preview  # noqa: E402
from mapping.validate import validate  # noqa: E402


def signature(env) -> str:
    areas = sorted(round(r.area, 1) for r in env.rooms)
    return hashlib.sha1(json.dumps([round(env.width, 1), round(env.height, 1), areas]).encode()).hexdigest()


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--swiss", type=int, default=20, help="how many Swiss Dwellings maps to keep")
    ap.add_argument("--houseexpo", type=int, default=0, help="HouseExpo maps to keep (SUNCG-derived; off by default)")
    ap.add_argument("--candidates", type=int, default=90, help="Swiss floors to examine")
    args = ap.parse_args()

    raw, out = datasets_dir() / "raw", datasets_dir() / "processed"
    (out / "maps").mkdir(parents=True, exist_ok=True)
    (out / "thumbnails").mkdir(parents=True, exist_ok=True)
    kept, rejected, seen_sig, seen_building = [], [], set(), set()

    def consider(env, building=None, limit=None, provider_count=None):
        if building is not None and building in seen_building:
            rejected.append({"id": env.id, "reason": "another floor of the same building already taken"})
            return False
        if not size_ok(env):
            rejected.append({"id": env.id, "reason": f"size {env.width:.1f} x {env.height:.1f} m outside 4-45 m"})
            return False
        if not env.start:
            rejected.append({"id": env.id, "reason": "no free start pose for Jaafar"})
            return False
        sig = signature(env)
        if sig in seen_sig:
            rejected.append({"id": env.id, "reason": "same geometry as a map already taken"})
            return False
        report = validate(env)
        if not report["ok"]:
            rejected.append({"id": env.id, "reason": "; ".join(report["problems"])})
            return False
        seen_sig.add(sig)
        if building is not None:
            seen_building.add(building)
        place_entities(env, seed=int(sig[:8], 16))
        env.save(out / "maps" / f"{env.id}.json")
        (out / "thumbnails" / f"{env.id}.svg").write_text(svg_preview(env), encoding="utf-8")
        kept.append({"id": env.id, "name": env.name, "source": env.source, "scale": env.scale,
                     "stats": report["stats"]})
        print(f"  kept {env.id}: {env.width:.1f} x {env.height:.1f} m, {len(env.rooms)} rooms, "
              f"{len(env.openings)} doors, scout-only {report['stats']['sfaroot_only_m2']} m2", flush=True)
        return True

    swiss_zip = raw / "swiss-dwellings-v3.0.0.zip"
    if args.swiss and swiss_zip.exists():
        started = time.perf_counter()
        floors = swiss_floors(swiss_zip, args.candidates // 3 + 1)[: args.candidates]
        print(f"Swiss Dwellings: {len(floors)} candidate floors read in {time.perf_counter() - started:.1f} s", flush=True)
        taken = 0
        for floor_id, rows in floors:
            if taken >= args.swiss:
                break
            try:
                env = swiss_to_env(floor_id, rows)
            except (ValueError, KeyError) as error:
                rejected.append({"id": f"swiss-floor-{floor_id}", "reason": f"conversion failed: {error}"})
                continue
            taken += consider(env, building=rows[0]["building_id"])
        if taken < args.swiss:
            print(f"  only {taken} Swiss maps passed; raise --candidates for more", flush=True)
    elif args.swiss:
        print(f"Swiss Dwellings archive not found at {swiss_zip}", flush=True)

    he_tar = raw / "houseexpo-json.tar.gz"
    if args.houseexpo and he_tar.exists():
        taken = 0
        for house_id, data in houseexpo_maps(he_tar, args.houseexpo):
            if taken >= args.houseexpo:
                break
            taken += consider(houseexpo_to_env(house_id, data))

    (out / "catalog.json").write_text(json.dumps({"format": "athar-map-catalog-1", "maps": kept}, indent=1), encoding="utf-8")
    (out / "rejected.json").write_text(json.dumps(rejected, indent=1), encoding="utf-8")
    print(f"{len(kept)} maps written to {out}; {len(rejected)} candidates rejected (rejected.json)")
    return 0 if kept else 1


if __name__ == "__main__":
    sys.exit(main())
