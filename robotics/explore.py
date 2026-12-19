"""Frontier exploration and Jaafar's LOCAL autonomy (ATH-502).

`Explorer` runs one explore waypoint on either robot: it repeatedly drives to the nearest place from
which unseen space can be observed, using only the robot's own map (navigation.py). A frontier the
robot cannot get closer to, or that stays after the robot reached its viewpoint, is set aside, so the
exploration always ends. It never reports completion it did not observe: the summary says how many
frontiers were left and why.

`Autonomy` is Jaafar's mission-level logic in LOCAL mode. It is active while Jaafar runs a mission
whose explore waypoint covers the whole map. It decides to deploy Sfaroot only from its map: a
frontier that Sfaroot's footprint can reach and Jaafar's cannot (a narrow passage), never from a
timer. It fixes a versioned rendezvous (where Jaafar is when it decides, which both footprints can
reach and where the hatch is known to be clear), keeps exploring while the scout works, returns to
the rendezvous, stops, and only then lets the existing sortie recover, dock and synchronise
Sfaroot. If Jaafar cannot get back, the rendezvous gets a new version where Jaafar is, the scout is
told, and the reason is reported; it is never moved silently.
"""
from __future__ import annotations

import math

import numpy as np

from mapping.occupancy import frontier_targets
from robotics.hardware import wrap_angle
from mapping.planner import Footprint, Planner

VIEW_REACH_M = 2.5          # how far from a frontier a viewpoint may be
TARGET_TIMEOUT_S = 90.0     # simulated seconds to reach one viewpoint before giving it up
SCOUT_REGION_MIN_CELLS = 6   # a scout-only frontier must be at least this big (0.3 m at 5 cm cells)
# Sfaroot explores every frontier its footprint can reach, as Jaafar does: no fixed radius (an 8 m
# cap, sized for the small synthetic maps, left the rooms of large floors unexplored). The limits that
# end its exploration are the real ones: nothing reachable left, low battery, the guard, an operator.
SCOUT_EXPLORE_RADIUS_M = None
VIEW_TRIES = 3              # viewpoints tried for a frontier that stays before it is set aside
VIEWPOINT_SPACING_M = 0.3   # a new viewpoint for the same frontier is at least this far from a used one
MIN_FRONTIER_CELLS = 6      # as frontier_targets: smaller remnants are not worth another look


class Explorer:
    def __init__(self, nav, centre: tuple[float, float], radius_m: float | None, now: float):
        self.nav = nav
        self.centre, self.radius = centre, radius_m
        self.ignore = np.zeros(nav.grid.shape, dtype=bool)
        self.avoid = np.zeros(nav.grid.shape, dtype=bool)   # viewpoints already used for a frontier that stayed
        self.tries = np.zeros(nav.grid.shape, dtype=np.int16)  # viewpoint attempts per frontier cell
        self.goal: tuple[float, float] | None = None
        self.cluster = None
        self.goal_since = now
        self.visited = 0
        self.set_aside = 0
        self.done = False
        self.stopped_early = False  # ended for a reason other than "nothing left to see" (low battery)
        self.summary = ""

    def _targets(self, pose):
        nav = self.nav
        here = nav.grid.cell(pose.x_m, pose.y_m)
        targets = frontier_targets(nav.local, nav.traversable(), here, VIEW_REACH_M, ignore=self.ignore, avoid=self.avoid)
        if self.radius is not None:
            targets = [t for t in targets
                       if math.dist(nav.grid.centre(*t["frontier"]), self.centre) <= self.radius]
        return targets

    def frontiers_left(self, pose) -> int:
        return len(self._targets(pose))

    def step(self, pose, now: float) -> tuple[float, float] | None:
        """The point to drive to now, or None when exploration is over (see `summary`)."""
        if self.done:
            return None
        nav = self.nav
        if self.goal is not None:
            arrived = math.dist((pose.x_m, pose.y_m), self.goal) <= 0.08
            if arrived or nav.status == "unreachable" or now - self.goal_since > TARGET_TIMEOUT_S:
                if not arrived:
                    self.set_aside += 1
                    self.ignore |= self.cluster  # cannot get there: do not come back for it
                else:
                    # Looked from here. Whatever is no longer a frontier is done. If much of it still
                    # is (an occluded or grazing view), try another viewpoint, at most VIEW_TRIES times,
                    # then set it aside as not observable. (Dropping it at the first look left whole
                    # rooms unseen on large floors, defect 2026-12-19.)
                    left = self.cluster & nav.local.frontier_mask()
                    self.tries[self.cluster] += 1
                    retry = False
                    if left.sum() >= MIN_FRONTIER_CELLS and (self.tries[left] < VIEW_TRIES).any():
                        r, c = nav.grid.cell(*self.goal)
                        k = int(round(VIEWPOINT_SPACING_M / nav.grid.resolution))
                        self.avoid[max(r - k, 0):r + k + 1, max(c - k, 0):c + k + 1] = True
                        # only if another viewpoint exists for what is left; else it is set aside now
                        retry = any((tg["mask"] & left).any() for tg in self._targets(pose))
                    if retry:
                        self.ignore |= self.cluster & ~left
                    else:
                        if left.sum() >= MIN_FRONTIER_CELLS:
                            self.set_aside += 1
                        self.ignore |= self.cluster
                    self.visited += 1
                self.goal = None
                nav.cancel()
            else:
                return self.goal
        planner = nav.planner()
        for target in self._targets(pose):
            if target["distance_cells"] <= 2:
                self.ignore |= target["mask"]  # already as close as the footprint allows
                self.set_aside += 1
                continue
            fine = nav.grid.centre(*target["cell"])
            goal = planner.grid.centre(*planner.grid.cell(*fine))  # the coarse cell whose clearance was checked
            self.goal, self.cluster, self.goal_since = goal, target["mask"], now
            return goal
        self.done = True
        self.summary = (f"no reachable frontier left; {self.visited} viewpoints visited, "
                        f"{self.set_aside} frontiers set aside as not observable with this footprint")
        return None


class Autonomy:
    """Jaafar's LOCAL autonomy around an exploring mission. `agent` is Jaafar's RobotAgent."""

    def __init__(self, agent, now: float, deploy_scout: bool, scout_radius_m: float):
        self.agent = agent
        self.state = "EXPLORING"
        self.reason = "exploring with Jaafar's own map"
        self.deploy_scout = deploy_scout
        self.scout_footprint = Footprint(scout_radius_m, agent.nav.footprint.margin_m)
        self.decisions: list[dict] = []
        self.rendezvous: dict | None = None
        self.scout_regions: list[dict] = []
        self.started = now
        self._scout_checked_version = -1
        self._scout_planner: Planner | None = None
        self.deployed = False
        self.exploration_done = False

    # ---- reporting -----------------------------------------------------------------
    def decide(self, decision: str, reason: str) -> None:
        self.decisions.append({"at_s": round(self.agent.now, 3), "decision": decision, "reason": reason[:300]})
        self.decisions = self.decisions[-50:]
        self.agent.publish_event(f"AUTONOMY_{decision}", "info", reason)

    def report(self) -> dict:
        a = self.agent
        explorer = a.explorer
        target = explorer.goal if explorer and explorer.goal else None
        return {"sim_time_s": round(a.now, 6), "state": self.state, "reason": self.reason[:300],
                "knowledge": a.nav.knowledge, "coverage_m2": a.nav.local.coverage_m2(own=True),
                "combined_coverage_m2": a.nav.local.coverage_m2(),
                "frontiers": int(explorer.frontiers_left(a.hw.read_pose())) if explorer and not explorer.done else 0,
                "scout_regions": self.scout_regions[:20], "decisions": self.decisions[-50:],
                "rendezvous": self.rendezvous,
                "target": {"x_m": round(target[0], 3), "y_m": round(target[1], 3)} if target else None}

    # ---- the deployment decision ----------------------------------------------------
    def scout_only_regions(self) -> list[dict]:
        """Frontiers Sfaroot's footprint can reach from Jaafar's position and Jaafar cannot observe:
        no viewpoint for Jaafar's footprint, or Jaafar went to its viewpoint and the frontier stayed
        (it set it aside)."""
        nav = self.agent.nav
        explorer = self.agent.explorer
        key = (nav.version, int(explorer.ignore.sum()) if explorer else 0, int(explorer.tries.sum()) if explorer else 0)
        if self._scout_checked_version == key:
            return self.scout_regions
        self._scout_checked_version = key
        jaafar = nav.planner()
        scout = Planner(jaafar.grid, self.scout_footprint)
        f = round(jaafar.grid.resolution / nav.grid.resolution)
        up = lambda m: np.kron(m, np.ones((f, f), dtype=bool))
        trav = np.zeros(nav.grid.shape, dtype=bool)
        s = up(scout.free)
        trav[:min(s.shape[0], trav.shape[0]), :min(s.shape[1], trav.shape[1])] = s[:trav.shape[0], :trav.shape[1]]
        pose = self.agent.hw.read_pose()
        here = nav.grid.cell(pose.x_m, pose.y_m)
        # a frontier Jaafar already looked at once and that stayed counts as tried, even while Jaafar's
        # explorer tries it from other viewpoints (its own work), so the deploy decision is not delayed
        ignore = (explorer.ignore | (explorer.tries > 0)) if explorer else None
        mine = {t["frontier"] for t in frontier_targets(nav.local, nav.traversable(), here, VIEW_REACH_M, ignore=ignore)}
        regions = []
        for t in frontier_targets(nav.local, trav, here, VIEW_REACH_M):
            if t["frontier"] in mine or t["size"] < SCOUT_REGION_MIN_CELLS:
                continue
            x, y = nav.grid.centre(*t["frontier"])
            vx, vy = nav.grid.centre(*t["cell"])
            tried = bool(ignore is not None and ignore[t["frontier"]])
            regions.append({"x_m": round(x, 3), "y_m": round(y, 3), "size_m": round(t["size"] * nav.grid.resolution, 2),
                            "tried_by_jaafar": tried, "_view": (round(vx, 3), round(vy, 3))})
        self.scout_regions = [{k: v for k, v in r.items() if not k.startswith("_")} for r in regions]
        self._regions_full = regions
        return self.scout_regions

    def tick(self) -> None:
        a = self.agent
        sortie = a.sortie
        if self.state in ("COMPLETED", "INCOMPLETE", "ABORTED"):
            return
        mission = a.mission
        if not mission or mission.state in ("CANCELLED", "FAILED"):
            self._finish("ABORTED", f"exploring mission {mission.state.lower() if mission else 'cleared'}")
            if sortie and sortie.state in ("COOPERATING", "DEPLOYING", "WAKING", "PREPARING"):
                self._recall_now("LOCAL autonomy aborted")
            return
        if mission.state == "PAUSED":
            self.state, self.reason = "PAUSED", mission.reason or "paused"
            return
        if self.state == "PAUSED":
            self.state, self.reason = "EXPLORING", "resumed"
        # 1. deploy Sfaroot once, when the map shows space only it can reach
        if (self.deploy_scout and not self.deployed and sortie and sortie.state == "DOCKED_OFF"
                and self.state == "EXPLORING" and sortie.blocked()["wake"] is None):
            # while Jaafar still explores, only a frontier it went to and could not observe counts:
            # a gap seen early from far away often opens up once Jaafar gets closer
            regions = [r for r in self.scout_only_regions() if r["tried_by_jaafar"]]
            if regions:
                self._deploy(regions)
        # 2. both robots meet at the rendezvous before docking
        if self.deployed and sortie:
            self._meet(sortie)

    def exploration_finished(self, summary: str) -> str | None:
        """Jaafar's own explorer has nothing left. Returns a goal (the rendezvous) to drive to, or
        None if the exploring waypoint may complete now."""
        self.exploration_done = True
        sortie = self.agent.sortie
        if self.deploy_scout and not self.deployed and sortie and sortie.state == "DOCKED_OFF":
            regions = self.scout_only_regions()
            if regions and sortie.blocked()["wake"] is None:
                self._deploy(regions)
                if not self.deployed:
                    # The rear hatch faces a wall here, and Jaafar's exploration is over, so there is no
                    # "next place" to decide from: turn in place (a disc) to the nearest heading whose
                    # hatch exit is clear for Sfaroot, then deploy. Never end INCOMPLETE for that alone.
                    if self._turn_for_hatch():
                        return "turning"
                    self.no_hatch = "no heading here gives Sfaroot a clear rear hatch exit"
        if self.deployed and self.agent.sortie and self.agent.sortie.state not in ("DOCKED_OFF", "SORTIE_ABORTED"):
            self.state = "RETURNING"
            self.reason = f"Jaafar's area explored ({summary}); returning to rendezvous v{self.rendezvous['version']}"
            return "rendezvous"
        regions = self.scout_only_regions()
        explorer = self.agent.explorer
        if explorer and explorer.stopped_early:
            self._finish("INCOMPLETE", summary)
            return None
        no_hatch = getattr(self, "no_hatch", None)
        self._finish("INCOMPLETE" if regions else "COMPLETED",
                     (f"{summary}; {len(regions)} region(s) only Sfaroot could reach were not explored"
                      + (f" ({no_hatch})" if no_hatch else "") if regions else summary))
        return None

    HATCH_HEADINGS = 24

    def _turn_for_hatch(self) -> bool:
        """Turn towards the heading whose rear hatch exit has the most room for Sfaroot (the deploy and
        docking geometry), among those clear for it; ties go to the smaller turn. True while turning;
        False if no heading is clear."""
        a = self.agent
        sortie, pose = a.sortie, a.hw.read_pose()
        d = max(sortie.setup.deploy_distance_m, sortie.setup.approach_distance_m)
        scout = Planner(a.nav.planner().grid, self.scout_footprint)
        _, room = a.nav._local_clearance(pose.x_m, pose.y_m, d + 0.6)
        best, best_key = None, None
        for k in range(self.HATCH_HEADINGS):
            yaw = -math.pi + 2 * math.pi * k / self.HATCH_HEADINGS
            bx, by = pose.x_m - d * math.cos(yaw), pose.y_m - d * math.sin(yaw)
            if not (scout.traversable(bx, by) and a.scout_fits(bx, by, True)):
                continue
            steps = [0.5 + 0.05 * i for i in range(int(round((d - 0.5) / 0.05)) + 1)]
            if not all(a.scout_fits(pose.x_m - s * math.cos(yaw), pose.y_m - s * math.sin(yaw), False) for s in steps):
                continue
            least = min(room(pose.x_m - s * math.cos(yaw), pose.y_m - s * math.sin(yaw)) for s in steps)
            key = (round(least, 2), -abs(wrap_angle(yaw - pose.yaw_rad)))  # most room first, then the smaller turn
            if best_key is None or key > best_key:
                best, best_key = yaw, key
        if best is None:
            return False
        error = wrap_angle(best - pose.yaw_rad)
        turn = a.config.turn_rate_radps
        a.hw.set_velocity(0.0, max(-turn, min(turn, 2.5 * error)))
        self.reason = "turning so the rear hatch opens onto free space for Sfaroot"
        return True

    def _deploy(self, regions: list[dict]) -> None:
        a = self.agent
        nav = a.nav
        pose = a.hw.read_pose()
        sortie = a.sortie
        behind = sortie._behind(max(sortie.setup.deploy_distance_m, sortie.setup.approach_distance_m))
        scout = Planner(nav.planner().grid, self.scout_footprint)
        if not scout.traversable(*behind):
            return  # the rear hatch would open onto a wall here; decide again from the next place
        full = {(r["x_m"], r["y_m"]): r for r in self._regions_full}
        region = full[(regions[0]["x_m"], regions[0]["y_m"])]
        self.rendezvous = {"version": 1, "x_m": round(pose.x_m, 3), "y_m": round(pose.y_m, 3),
                           "yaw_rad": round(pose.yaw_rad, 4),
                           "reason": "where Jaafar decided to deploy: reachable by both robots, rear hatch clear"}
        approach = sortie._behind(sortie.setup.approach_distance_m)
        view = region["_view"]
        waypoints = [{"waypoint_id": "SC1", "x_m": view[0], "y_m": view[1],
                      "explore": {"radius_m": SCOUT_EXPLORE_RADIUS_M}},
                     {"waypoint_id": "RV1", "x_m": round(approach[0], 3), "y_m": round(approach[1], 3)}]
        why = (f"frontier of {region['size_m']} m at ({region['x_m']}, {region['y_m']}) is reachable by Sfaroot's "
               f"footprint and not by Jaafar's; {len(regions)} such region(s) on Jaafar's map")
        try:
            sortie.request("prepare", {"waypoints": waypoints, "auto_deploy": True})
            sortie.decision = why
            sortie.rendezvous = self.rendezvous
            sortie.free_while_cooperating = True
            sortie.wait_for_jaafar = True
            sortie.request("wake", {"trigger": "LOCAL autonomy: narrow passage found"})
        except Exception as error:  # noqa: BLE001 - a refused sortie is reported, exploring goes on
            self.decide("DEPLOY_REFUSED", str(error))
            return
        self.deployed = True
        self.decide("DEPLOY_SCOUT", why)
        self.decide("RENDEZVOUS_SET", f"v1 at ({self.rendezvous['x_m']}, {self.rendezvous['y_m']})")
        self.reason = "Sfaroot deploying; Jaafar holds position until it is clear of the bay"

    def _meet(self, sortie) -> None:
        a = self.agent
        if sortie.state in ("WAKING", "PREPARING", "DEPLOYING"):
            return
        if sortie.state == "COOPERATING" and self.state == "EXPLORING":
            self.reason = "Sfaroot explores its region; Jaafar explores the rest"
        if self.state == "AT_RENDEZVOUS":
            sortie.jaafar_ready = True
            if sortie.state == "COOPERATING" and sortie.mission_state == "COMPLETED":
                self.decide("RECOVER_SCOUT", f"both robots at rendezvous v{self.rendezvous['version']}; Jaafar stopped")
                sortie.jaafar_ready = True
                sortie._recall("both robots at the rendezvous")
                sortie.changed()
                self.state, self.reason = "WAITING_FOR_SCOUT", "Sfaroot is docking; Jaafar stays stopped"
            elif sortie.state == "COOPERATING" and sortie.mission_state in ("FAILED", "CANCELLED"):
                # Sfaroot's mission ended without finishing its region (e.g. a gap its guard would not
                # enter): recover it, and the run cannot count as COMPLETED. A mission PAUSED by link
                # loss is not this case: nothing resumes or recalls by itself (D-30).
                # Waypoint failure is not exploration failure: if Sfaroot's own explorer finished its region
                # ("no reachable frontier left"), only a later waypoint (the meeting point) failed.
                done = (getattr(sortie, "scout_exploration", None) or "").startswith("no reachable frontier left")
                what = f"Sfaroot's mission ended {sortie.mission_state}"
                if done:
                    self.scout_note = f"{what} after its exploration finished (a later waypoint failed); recalled from where it was"
                else:
                    self.scout_failed = what
                self.decide("RECOVER_SCOUT", f"{what}; recalled to rendezvous v{self.rendezvous['version']}")
                sortie._recall(what)
                sortie.changed()
                self.state, self.reason = "WAITING_FOR_SCOUT", "Sfaroot is docking; Jaafar stays stopped"
            elif sortie.state == "COOPERATING":
                self.reason = "Jaafar stopped at the rendezvous; waiting for Sfaroot to finish its region"
            else:  # the sortie went on by itself (scout done after Jaafar parked, or a fault)
                self.decide("RECOVER_SCOUT", f"sortie is {sortie.state}; Jaafar stays stopped at rendezvous "
                                             f"v{self.rendezvous['version']}")
                self.state, self.reason = "WAITING_FOR_SCOUT", f"sortie {sortie.state}; Jaafar stays stopped"
        if self.state == "WAITING_FOR_SCOUT" and sortie.state == "COOPERATING" and sortie.pending is None:
            # the return failed and Sfaroot holds where it is (SCOUT_RETURN_FAILED): say so at once and
            # leave the sortie open, so the operator can recall it again; never wait in silence
            self._finish("INCOMPLETE", f"Sfaroot was not recovered: {sortie.reason}; the sortie stays open "
                                       "for an operator recall")
            self.agent.mission_complete_autonomy()
            return
        if self.state == "WAITING_FOR_SCOUT" and sortie.state in ("DOCKED_OFF", "SORTIE_ABORTED", "SYNC_INCOMPLETE",
                                                                   "MECH_FAULT", "R02_UNRECOVERED", "POWER_FAULT"):
            ok = sortie.state == "DOCKED_OFF"
            sync = (sortie.sync or {}).get("phase")
            failed = getattr(self, "scout_failed", None)
            # Waypoints reached is not exploration finished. Each robot's explorer says how its own
            # exploration ended, on its own map: "no reachable frontier left" (with the frontiers it set
            # aside as not observable with its footprint) or "stopped early" (battery). Never ground truth.
            explorer = self.agent.explorer
            mine = explorer.summary if explorer and explorer.done else "Jaafar's exploration did not finish"
            theirs = getattr(sortie, "scout_exploration", None) or "Sfaroot did not report the end of its exploration"
            finished = (not (explorer and explorer.stopped_early) and mine.startswith("no reachable frontier left")
                        and theirs.startswith("no reachable frontier left"))
            self._finish("COMPLETED" if ok and not failed and finished else "INCOMPLETE",
                         ("scout recovered, data synchronised and Sfaroot powered off" if ok
                          else f"sortie ended in {sortie.state} (sync {sync}); see the sortie report")
                         + (f"; its region is not finished ({failed})" if failed else "")
                         + (f"; {self.scout_note}" if getattr(self, "scout_note", None) else "")
                         + f"; exploration: Jaafar: {mine}; Sfaroot: {theirs}")
            a.mission_complete_autonomy()

    def arrived_at_rendezvous(self) -> None:
        self.state = "AT_RENDEZVOUS"
        self.reason = f"Jaafar stopped at rendezvous v{self.rendezvous['version']}"
        self.decide("AT_RENDEZVOUS", self.reason)

    def cannot_reach_rendezvous(self, why: str) -> None:
        """Jaafar cannot get back: a new rendezvous where Jaafar is, announced, never silent."""
        a = self.agent
        sortie = a.sortie
        pose = a.hw.read_pose()
        version = self.rendezvous["version"] + 1
        self.rendezvous = {"version": version, "x_m": round(pose.x_m, 3), "y_m": round(pose.y_m, 3),
                           "yaw_rad": round(pose.yaw_rad, 4), "reason": f"Jaafar could not return to v{version - 1}: {why}"}
        sortie.rendezvous = self.rendezvous
        self.decide("RENDEZVOUS_CHANGED", self.rendezvous["reason"])
        self.arrived_at_rendezvous()

    def _recall_now(self, why: str) -> None:
        sortie = self.agent.sortie
        try:
            if sortie.state == "COOPERATING":
                sortie._recall(why)
                sortie.changed()
        except Exception:  # noqa: BLE001
            pass

    def _finish(self, state: str, reason: str) -> None:
        self.state, self.reason = state, reason
        self.decide(state, reason)
