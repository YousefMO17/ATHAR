"""ATHAR Core's semantic map (ATH-602): the robots' tracked observations, fused and reviewed.

Tracks arrive as `sim.semantic`, live or replayed after a link loss (an observation stays true when
it arrives late, so replayed ones are merged too). Tracks of either robot with the same class
within FUSE_M are shown as one entry. A person entry is a *possible person* until an operator
reviews it; only that review can say "confirmed victim", and it is recorded as the operator's.

The evaluation compares observed entries with the simulator's entities. It is for the engineer,
never sent to a robot, and every figure is counted, not estimated.
"""
from __future__ import annotations

import math

from simulation.appearance import class_of

FUSE_M = 0.75
MATCH_M = 0.75
VERDICTS = ("confirmed", "rejected")


class SemanticView:
    def __init__(self, entities=()):
        self.tracks: dict[str, dict] = {}
        self.reviews: dict[str, dict] = {}   # fused entry id -> {"verdict", "at", "by"}
        self.received = {"R01": 0, "R02": 0}
        self.replayed = 0
        self.bytes = {"R01": 0, "R02": 0}
        self.entities = list(entities)
        self._seen: set[str] = set()

    def ingest(self, sender: str, msg_id: str, payload: dict, size: int, replayed: bool) -> None:
        if msg_id in self._seen:  # the same message live and again as a replay
            return
        self._seen.add(msg_id)
        track = self.tracks.get(payload["track_id"])
        if track is None or payload["observations"] >= track["observations"]:
            self.tracks[payload["track_id"]] = dict(payload)
        self.received[sender] = self.received.get(sender, 0) + 1
        self.bytes[sender] = self.bytes.get(sender, 0) + size
        self.replayed += bool(replayed)

    def fused(self) -> list[dict]:
        entries: list[dict] = []
        for t in sorted(self.tracks.values(), key=lambda t: t["track_id"]):
            if t["class"] == "unknown":
                continue
            home = next((e for e in entries if e["class"] == t["class"] and e["source"] == t["source"]
                         and math.dist((e["x_m"], e["y_m"]), (t["x_m"], t["y_m"])) <= FUSE_M), None)
            if home is None:
                home = {"id": f"S-{t['track_id']}", "class": t["class"], "source": t["source"], "x_m": t["x_m"], "y_m": t["y_m"],
                        "tracks": [], "observers": [], "observations": 0, "status": "candidate"}
                entries.append(home)
            n0, n = home["observations"], t["observations"]
            home["x_m"] = round((home["x_m"] * n0 + t["x_m"] * n) / (n0 + n), 3)
            home["y_m"] = round((home["y_m"] * n0 + t["y_m"] * n) / (n0 + n), 3)
            home["observations"] = n0 + n
            home["tracks"].append(t["track_id"])
            if t["observer"] not in home["observers"]:
                home["observers"].append(t["observer"])
            if t["status"] == "observed":
                home["status"] = "observed"
        for e in entries:
            review = self.reviews.get(e["id"])
            e["review"] = review
            if e["class"] == "person":
                e["label"] = ("confirmed victim (operator)" if review and review["verdict"] == "confirmed"
                              else "rejected by operator" if review else "possible person")
            else:
                e["label"] = f"possible {e['class']}" if e["class"] == "hazard" else e["class"]
        return entries

    def review(self, entry_id: str, verdict: str | None, at: str) -> dict:
        if entry_id not in {e["id"] for e in self.fused()}:
            raise KeyError(entry_id)
        if verdict is None:
            self.reviews.pop(entry_id, None)
        else:
            if verdict not in VERDICTS:
                raise ValueError(verdict)
            self.reviews[entry_id] = {"verdict": verdict, "at": at, "by": "operator"}
        return next(e for e in self.fused() if e["id"] == entry_id)

    def evaluation(self) -> dict:
        """Observed simulated entries against the simulator's entities (engineer only). Hardware
        observations have no ground truth here and are never counted."""
        entries = [e for e in self.fused() if e["status"] == "observed" and e["source"] == "simulated"]
        truth = [(e, class_of(e.kind)) for e in self.entities]
        matched_truth, correct, wrong_class, false_pos = set(), 0, 0, 0
        for entry in entries:
            near = [(i, cls) for i, (e, cls) in enumerate(truth) if math.dist((e.x, e.y), (entry["x_m"], entry["y_m"])) <= MATCH_M]
            if not near:
                false_pos += 1
                continue
            same = [i for i, cls in near if cls == entry["class"]]
            if same:
                correct += 1
                matched_truth.update(same)
            else:
                wrong_class += 1
        people = [i for i, (_, cls) in enumerate(truth) if cls == "person"]
        return {"entities": len(truth), "observed_entries": len(entries), "correct": correct,
                "wrong_class": wrong_class, "false_positives": false_pos,
                "missed": len(truth) - len(matched_truth),
                "people": len(people), "people_found": sum(1 for i in people if i in matched_truth),
                "match_radius_m": MATCH_M}

    def view(self, raw_bytes: dict) -> dict:
        semantic = sum(self.bytes.values())
        raw = sum(v for v in raw_bytes.values() if v is not None)
        return {"entries": self.fused(), "tracks": len(self.tracks), "received": dict(self.received),
                "replayed": self.replayed, "evaluation": self.evaluation(),
                "comparison": {"semantic_bytes": dict(self.bytes), "raw_bytes": raw_bytes,
                               "ratio": round(raw / semantic, 1) if semantic and raw else None,
                               "note": "raw = every camera frame's blobs serialised by the robot (measured); "
                                       "semantic = sim.semantic messages received (measured). Application-level "
                                       "semantic messaging, not physical-layer semantic communication."}}
