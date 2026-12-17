import type { RobotId, State } from "./types";
import type { LinkState } from "./components/MissionMap";

export const COLOR: Record<RobotId, string> = { R01: "#3f7cf0", R02: "#17ab9a" };
export const NAME: Record<RobotId, string> = { R01: "Jaafar", R02: "Sfaroot" };

export const num = (value: number | null | undefined, digits = 2) =>
  value === null || value === undefined ? "—" : value.toFixed(digits).replace(/^-(0(?:\.0*)?)$/, "$1");

export const degrees = (radians: number) => (radians * 180) / Math.PI;

export const age = (seconds: number | null) =>
  seconds === null ? "never" : seconds < 60 ? `${seconds.toFixed(1)} s ago` : `${Math.round(seconds / 60)} min ago`;

export const clock = (seconds: number) => {
  const minutes = Math.floor(seconds / 60);
  return `${String(minutes).padStart(2, "0")}:${(seconds % 60).toFixed(2).padStart(5, "0")}`;
};

export const localTime = (ts: string) => new Date(ts).toLocaleTimeString("en-GB");

export const bytes = (n: number) =>
  n < 1024 ? `${n} B` : n < 1024 ** 2 ? `${(n / 1024).toFixed(1)} KB` : `${(n / 1024 ** 2).toFixed(1)} MB`;

export const MOVEMENT = {
  stationary: "Stationary", manual: "Manual drive", go_to: "Going to target", mission: "Waypoint mission",
} as const;

export const RUN_STATE = { ready: "Ready", running: "Running", paused: "Paused", finished: "Finished" } as const;

export function describeParams(params: Record<string, unknown>): string {
  const { x_m, y_m, speed_mps, direction, lease_s } = params as Record<string, number | string>;
  const { waypoints, pending, waypoint_id, replace } = params as {
    waypoints?: { waypoint_id: string }[]; pending?: { waypoint_id: string }[]; waypoint_id?: string; replace?: boolean };
  if (waypoints) return `${waypoints.map((w) => w.waypoint_id).join(" → ")}${replace ? ", replacing" : ""}`;
  if (pending) return pending.length ? `queue ${pending.map((w) => w.waypoint_id).join(" → ")}` : "empty queue";
  if (waypoint_id !== undefined) return waypoint_id;
  if (x_m !== undefined) return `(${x_m}, ${y_m}) m`;
  if (speed_mps !== undefined) return `${speed_mps} m/s`;
  if (direction !== undefined) return `${direction}, up to ${lease_s} s`;
  return "";
}

/** Everything currently wrong. An empty list is the only way to show "all running". */
export function problems(state: State | null, connected: boolean): string[] {
  if (!connected || !state) return ["No connection to ATHAR Core"];
  const found: string[] = [];
  for (const robot of state.robots) {
    if (robot.process.status !== "running") found.push(`${robot.name} process ${robot.process.status}`);
    else if (robot.data === "stale") found.push(`${robot.name} data is stale`);
  }
  const net = state.network;
  if (net.requested === "mqtt" && net.active !== "mqtt") found.push("MQTT broker unavailable, local IPC in use");
  else if (net.active === "mqtt" && net.broker?.state !== "running") found.push("MQTT broker stopped");
  if (!["running", "manual"].includes(state.diagnostics.scheduler)) {
    found.push(`Simulation scheduler ${state.diagnostics.scheduler}`);
  }
  return found;
}

/** Each robot's MQTT link as the dashboard knows it. Undefined over local IPC, where there is no link. */
export function linkStates(state: State): Partial<Record<RobotId, LinkState>> {
  if (state.network.active !== "mqtt") return {};
  const result: Partial<Record<RobotId, LinkState>> = {};
  for (const robot of state.robots) {
    const client = state.network.clients.find((c) => c.identity === robot.id);
    result[robot.id] = robot.power === "off" ? "off" : client?.connected === true ? "ok" : client?.connected === false ? "lost" : "unknown";
  }
  return result;
}
