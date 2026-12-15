// Waypoint planning helpers. Planning happens here; execution happens only on the robot.
import type { MissionReport, PlannedWaypoint, RobotId, Simulation } from "./types";

export const MAX_WAYPOINTS = 50;
export const PREFIX: Record<RobotId, string> = { R01: "J", R02: "S" };

/** Next free ID such as J7: never reuses an ID already planned or sent to the robot. */
export function nextId(robot: RobotId, taken: string[]): string {
  const prefix = PREFIX[robot];
  const used = taken.filter((id) => id.startsWith(prefix)).map((id) => Number(id.slice(prefix.length)));
  return `${prefix}${Math.max(0, ...used.filter(Number.isFinite)) + 1}`;
}

/** Why a waypoint cannot be accepted, or null. The robot checks the same rules again. */
export function problem(point: PlannedWaypoint, area: Simulation["area"], maxSpeed: number): string | null {
  const { x_m, y_m, speed_mps } = point;
  if (![x_m, y_m].every(Number.isFinite)) return "X and Y must be numbers";
  if (Math.abs(x_m) > area.width_m / 2 || Math.abs(y_m) > area.height_m / 2) {
    return `outside the operating area (±${area.width_m / 2} m by ±${area.height_m / 2} m)`;
  }
  if (speed_mps !== null && !(Number.isFinite(speed_mps) && speed_mps > 0 && speed_mps <= maxSpeed)) {
    return `speed must be above 0 and at most ${maxSpeed} m/s`;
  }
  return null;
}

export function moveItem<T>(list: T[], from: number, to: number): T[] {
  if (to < 0 || to >= list.length || from === to) return list;
  const copy = [...list];
  const [item] = copy.splice(from, 1);
  copy.splice(to, 0, item);
  return copy;
}

export const isLive = (m: MissionReport | null): m is MissionReport & { state: "RUNNING" | "PAUSED" } =>
  m !== null && (m.state === "RUNNING" || m.state === "PAUSED");

export const pendingOf = (m: MissionReport): PlannedWaypoint[] =>
  m.waypoints.filter((w) => w.status === "pending")
    .map(({ waypoint_id, x_m, y_m, speed_mps }) => ({ waypoint_id, x_m, y_m, speed_mps }));

export const toParams = (points: PlannedWaypoint[]) =>
  points.map(({ waypoint_id, x_m, y_m, speed_mps }) =>
    speed_mps === null ? { waypoint_id, x_m, y_m } : { waypoint_id, x_m, y_m, speed_mps });

export const sameRoute = (a: PlannedWaypoint[], b: PlannedWaypoint[]) =>
  JSON.stringify(toParams(a)) === JSON.stringify(toParams(b));
