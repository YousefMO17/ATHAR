// Shapes returned by ATHAR Core (backend/core.py, backend/registry.py).

export type RobotId = "R01" | "R02";
export const ROBOT_IDS: RobotId[] = ["R01", "R02"];

export interface Point { x_m: number; y_m: number }

export interface TransportStatus { name: string; connected: boolean; sent: number; received: number; dropped: number }

export interface Robot {
  id: RobotId;
  name: string;
  role: string;
  source: "simulated" | "physical" | "synthetic";
  process: { status: "running" | "failed" | "stopped"; pid: number | null; error: string | null; restarts: number };
  power: "on" | "off" | "unknown";
  data: "fresh" | "stale" | "off" | "unavailable";
  session_id: string | null;
  last_message_age_s: number | null;
  telemetry_age_s: number | null;
  heartbeat_age_s: number | null;
  state: string | null;
  movement: "stationary" | "manual" | "go_to" | "mission" | null;
  pose: (Point & { yaw_rad: number }) | null;
  linear_mps: number | null;
  angular_radps: number | null;
  battery: { soc_pct: number; voltage_v: number } | null;
  distance_m: number | null;
  target: Point | null;
  remaining_m: number | null;
  target_speed_mps: number | null;
  mission: MissionReport | null;
  max_speed_mps: number;
  overrides: Overrides;
  seq: number | null;
  received: number;
  samples: number;
  missed_seq: number;
  stale_dropped: number;
  transport: { core: TransportStatus; robot: TransportStatus | null } | null;
}

export type WaypointStatus = "pending" | "active" | "reached" | "skipped" | "cancelled" | "failed";
export type MissionState = "RUNNING" | "PAUSED" | "COMPLETED" | "CANCELLED" | "FAILED";

/** A waypoint as the operator plans it. `speed_mps` null means the robot's target speed. */
export interface PlannedWaypoint { waypoint_id: string; x_m: number; y_m: number; speed_mps: number | null }

export interface ReportedWaypoint extends PlannedWaypoint {
  status: WaypointStatus; at_s: number | null; reason: string | null;
}

/** sim.mission, sent by the robot that executes the mission (robotics/mission.py). */
export interface MissionReport {
  plan_id: string; state: MissionState; revision: number; waypoints: ReportedWaypoint[];
  active_waypoint_id: string | null; progress: { total: number; done: number; remaining: number; reached: number };
  started_at_s: number; finished_at_s: number | null; distance_m: number; reason: string | null;
}

export interface Overrides {
  battery_soc_pct?: number;
  heading_bias_rad?: number;
  position_bias_x_m?: number;
  position_bias_y_m?: number;
}

export interface SimEvent {
  id: number; ts: string; t: number; origin: string;
  severity: "info" | "warning" | "critical"; code: string; detail: string;
}

export type CommandStatus =
  | "submitted" | "accepted" | "rejected" | "executing" | "completed" | "cancelled" | "failed";

export interface Command {
  id: string; robot_id: RobotId; name: string; params: Record<string, unknown>; origin: string;
  status: CommandStatus; reason: string | null; detail: string; decided_by: string | null;
  sim_time_s: number; history: { status: CommandStatus; ts: string }[];
}

export interface Sample {
  i: number; robot_id: RobotId; t: number; seq: number; x_m: number; y_m: number; yaw_rad: number;
  linear_mps: number; angular_radps: number; soc_pct: number | null; distance_m: number;
  movement: string; state: string;
}

export interface Simulation {
  state: "ready" | "running" | "paused" | "finished";
  time_s: number; tick: number; dt_s: number; speed: number; duration_s: number | null;
  area: { width_m: number; height_m: number };
}

export interface State {
  mode: string;
  version: string;
  uptime_s: number;
  simulation: Simulation;
  experiment: { id: string; title: string; scenario_id: string; interventions: number; mission_id: string };
  robots: Robot[];
  events: SimEvent[];
  commands: Command[];
  history: {
    experiment_id: string; title: string; seed: number; sim_time_s: number; interventions: number;
    fingerprints: Record<RobotId, string | null>;
  }[];
  recording: { id: string; started_at: string; size_bytes: number; counts: Record<string, number> } | null;
  diagnostics: {
    scheduler: string; transport: string; validation_failures: number; errors: SimEvent[]; messages_logged: number;
  };
}

export interface RobotSetup {
  x_m: number; y_m: number; heading_deg: number; target_speed_mps: number; max_speed_mps: number;
  turn_rate_radps: number; battery_pct: number; powered: boolean;
}

export interface SimConfig {
  seed: number; duration_s: number | null; position_noise_m: number;
  area_width_m: number; area_height_m: number;
  robots: Record<RobotId, RobotSetup>;
  script: { at_s: number; robot: RobotId; command: string; params: Record<string, unknown> }[];
  [key: string]: unknown;
}

export interface Scenario { id: string; title: string; description: string; config: SimConfig; builtin: boolean }

export interface LoggedMessage {
  id: number; direction: "in" | "out"; source: string; destination: string; type: string | null;
  session_id: string | null; seq: number | null; ts: string; valid: boolean; errors: string[];
  transport: string; routing_key: string; size_bytes: number; command_id: string | null; message: unknown;
}

export interface Recording {
  id: string; status: "recording" | "complete" | "interrupted"; started_at: string; stopped_at: string | null;
  stop_reason: string | null; size_bytes: number; counts: Record<string, number>;
  experiment: { id: string; title: string; interventions: number; config: SimConfig };
  robots: Partial<Record<RobotId, {
    samples: number; first_t: number; last_t: number; max_speed_mps: number;
    first_distance_m: number; last_distance_m: number; first_soc_pct: number | null; last_soc_pct: number | null;
  }>>;
}

export interface Mode {
  id: string; title: string; available: boolean; requires: string[]; configurations: string[];
}

export interface Settings {
  preferences: Record<string, string | number | boolean>;
  deployment: { host: string; port: number; data_folder: string };
}
