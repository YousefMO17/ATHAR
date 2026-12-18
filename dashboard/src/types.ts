// Shapes returned by ATHAR Core (backend/core.py, backend/registry.py).

export type RobotId = "R01" | "R02";
export const ROBOT_IDS: RobotId[] = ["R01", "R02"];

export interface Point { x_m: number; y_m: number }

export interface TransportStatus {
  name: string; connected: boolean; sent: number; received: number; dropped: number;
  reconnects?: number; received_by_sender?: Record<string, number>; detail?: string;
}

export interface Robot {
  id: RobotId;
  name: string;
  role: string;
  source: "simulated" | "physical" | "synthetic";
  process: { status: "running" | "failed" | "stopped"; pid: number | null; error: string | null; restarts: number };
  power: "on" | "off" | "unknown";
  /** Powered off on purpose: Sfaroot docked in Jaafar's bay (Operational Rescue). Not a fault. */
  expected_off?: boolean;
  /** The robot's own navigation state (ATH-501), read over the simulator's control pipe. */
  nav?: NavView | null;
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
  explore?: { radius_m: number | null; deploy_scout?: boolean };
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
  network: Network;
  /** "operational_rescue": Sfaroot is carried by Jaafar and deployed through it (ATH-401). */
  profile?: "engineering_lab" | "operational_rescue";
  sortie?: SortieView | null;
  /** The inserted indoor map, if any (ATH-501). */
  environment?: EnvironmentView | null;
  exploration?: ExplorationView | null;
  semantic?: SemanticView | null;
  comms?: CommsView | null;
}

export interface Dimension { value: number | null; basis: "measured" | "estimated" | "assumed" | "unknown";
  uncertainty_m: number | null; source: string }
export interface NavView { knowledge: "known" | "unknown"; status: string; goal: [number, number] | null;
  path: [number, number][]; replans: number; footprint_m: number; map_version: number }
export interface EnvironmentView {
  map_id: string; name: string; knowledge: "known" | "unknown"; revision: number; width_m: number; height_m: number;
  scale: { basis: string; meters_per_unit: number; note: string }; source: MapSource; safety_margin_m: number;
  footprints_m: Record<RobotId, number>;
}
export interface MapSource { dataset: string; source_id: string | null; license: string; attribution: string; url: string | null }
export interface MapGeometry {
  id: string; name: string; bounds: [number, number, number, number];
  outline: [number, number][] | null;
  walls: { id: string; a: [number, number]; b: [number, number]; thickness: Dimension; height: Dimension;
           polygon?: [number, number][] }[];
  openings: { id: string; kind: string; a: [number, number]; b: [number, number]; width: Dimension }[];
  rooms: { id: string; name: string; category: string; polygon: [number, number][] }[];
  obstacles: { id: string; kind: string; polygon: [number, number][]; height: Dimension }[];
}
export interface MapEntry {
  id: string; name: string; provider: string; source: MapSource; scale: EnvironmentView["scale"]; revision: number;
  width_m: number; height_m: number; rooms: { name: string; category: string; area_m2: number }[]; openings: number;
  ready: boolean; problems: string[]; preview_svg: string;
  stats: { reachable_jaafar_m2: number; reachable_sfaroot_m2: number; sfaroot_only_m2: number; free_m2: number;
           narrowest_opening_m: number | null };
}

export type SortieState = "DOCKED_OFF" | "WAKING" | "PREPARING" | "DEPLOYING" | "COOPERATING" | "RENDEZVOUS"
  | "RECOVERING" | "SECURED" | "SYNCING" | "POWERING_DOWN" | "SORTIE_ABORTED" | "MECH_FAULT" | "R02_UNRECOVERED"
  | "SYNC_INCOMPLETE" | "POWER_FAULT";
export type SortieAction = "prepare" | "clear_plan" | "wake" | "deploy" | "recall" | "shutdown" | "acknowledge";
export type Pose = Point & { yaw_rad: number };

/** Jaafar's sim.sortie report, as received over the network. */
export interface SortieReport {
  sim_time_s: number; profile: string; sortie_id: string | null; state: SortieState; stage: string; reason: string;
  attempt: number;
  scout: { power_good: boolean; halt_ok: boolean; link: "off" | "waiting" | "connected" | "lost";
           robot_state: string | null; session_id: string | null };
  lock: "engaged" | "released"; in_bay: boolean; bay: Pose; exit: Point | null;
  prepared: { waypoint_id: string; x_m: number; y_m: number }[]; plan_id: string | null; auto_deploy: boolean;
  stages: { stage: string; sim_time_s: number; detail?: string }[];
  blocked: Record<SortieAction, string | null>;
  /** Final sync at docking (ATH-303), counted by Jaafar after checking size and SHA-256. */
  sync?: { manifest_id: string | null; phase: string; required_total: number; required_verified: number;
           failed: number; mismatches: number } | null;
}

export interface SortieView {
  profile: "operational_rescue"; report: SortieReport | null; report_age_s: number | null;
  /** From Jaafar's own pose telemetry while the lock is engaged; Sfaroot sends nothing then. */
  docked_pose: Pose | null;
  faults: Record<string, boolean>; setup: Record<string, number | string | boolean>;
}

export type Identity = "GS" | RobotId;
export type LabKind = "ping" | "status" | "position" | "battery" | "notify";

export interface LabEntry {
  request_id: string; from: Identity; to: Identity; kind: LabKind;
  outcome: "pending" | "answered" | "refused" | "timeout" | "not_sent";
  rtt_ms: number | null; detail: string; sent_at: string; data?: Record<string, unknown>;
  /** Steps Core has evidence for, timed on Core's clock from creation. */
  trace: { stage: LabStage; ms: number; detail: string }[];
  /** For a timeout: the last place the request or its answer was seen. */
  stopped_at: "request" | "destination" | "response" | "result" | "sender" | null;
}

export type LabStage = "created" | "published" | "seen_on_broker" | "destination_answered" | "destination_refused"
  | "response_received" | "completed" | "refused" | "timeout" | "not_sent" | "validation_error";

/** One mission given to a robot, by the operator or by Jaafar, from observed messages only. */
export interface MissionRecord {
  plan_id: string; assignment_id: string; coordinator: Identity; robot: RobotId; waypoints: number; waypoint_ids: string[];
  status: "submitted" | "accepted" | "running" | "paused" | "completed" | "rejected" | "cancelled" | "failed" | "unknown";
  ack: "accepted" | "rejected" | null; reason: string; created_at: string; accepted_at: string | null;
  finished_at: string | null; active_waypoint: string | null; reached: number; remaining: number;
  coordinator_informed: { code: string; at: string } | null;
}

export interface BrokerInfo {
  state: "stopped" | "running" | "not_installed" | "port_in_use" | "failed"; detail: string;
  host: string; port: number; pid: number | null; owned: boolean; uptime_s: number | null;
  executable: string | null; config: string | null;
}

export interface TransportCounters {
  name: string; connected: boolean; sent: number; received: number; dropped: number;
  reconnects: number; received_by_sender: Record<string, number>; detail: string;
}

export interface Network {
  requested: "mqtt" | "local-ipc"; active: "mqtt" | "local-ipc";
  broker: BrokerInfo | null; gs_client: TransportCounters | null; gs_client_id?: string | null;
  keepalive_s?: number | null; broker_acks?: number; sys: Record<string, string>;
  foreign_messages?: number; retained_skipped?: number;
  clients: { identity: Identity; client_id: string; username: string; connected: boolean | null;
    /** Sfaroot docked and off on purpose: no connection is expected. */ expected_off?: boolean;
             presence: boolean | null | undefined; presence_reason: string | null | undefined;
             presence_at: string | null | undefined }[];
  lab: LabEntry[];
  lab_summary: { pair: string; sent: number; answered: number; timeout: number;
                 last_ms: number | null; min_ms: number | null; avg_ms: number | null; max_ms: number | null }[];
  assignment: { robot: RobotId; plan_id: string; command_id: string; state: string } | null;
  history: MissionRecord[];
  peers: Record<RobotId, string[]>;
  late_commands: Record<RobotId, number>;
  monitor: Monitor;
}

export interface Faults {
  delay_ms: number; jitter_ms: number; drop_out_pct: number; drop_in_pct: number; link_down: boolean;
  active: boolean; dropped_out: number; dropped_in: number; delayed: number;
}

export interface LinkStats {
  /** Why this link is not measured now (a docked, powered-off scout), or null. */
  not_applicable?: string | null;
  link: string; probes: number; answered: number; unanswered: number; unanswered_pct: number | null;
  last_ms: number | null; min_ms: number | null; avg_ms: number | null; p95_ms: number | null;
  max_ms: number | null; jitter_ms: number | null; series: [string, number | null][];
}

export interface Monitor {
  probing: boolean; period_s: number; links: LinkStats[];
  throughput: ({ ts: string } & Record<RobotId, { messages_per_s: number; bytes_per_s: number }>)[];
  faults: Record<RobotId, Faults | null | undefined>;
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
  id: number; direction: "in" | "out" | "peer"; source: string; destination: string; type: string | null;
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

/** ATH-502: the robots' own maps and Jaafar's LOCAL autonomy, as ATHAR Core sees them. */
export interface ExplorationLayer {
  covered_m2: number; coverage_pct: number | null; cells_known: number; accuracy_pct: number | null;
  free_marked_wrongly: number; occupied_marked_wrongly: number; rooms_seen_half: number; rooms_total: number;
}
export interface AutonomyDecision { at_s: number; decision: string; reason: string }
export interface Rendezvous { version: number; x_m: number; y_m: number; yaw_rad: number; reason: string }
export interface AutonomyReport {
  sim_time_s: number; state: string; reason: string; knowledge: "known" | "unknown";
  coverage_m2: number; combined_coverage_m2: number; frontiers: number;
  scout_regions: { x_m: number; y_m: number; size_m: number; tried_by_jaafar?: boolean }[];
  decisions: AutonomyDecision[]; rendezvous: Rendezvous | null; target: { x_m: number; y_m: number } | null;
}
export interface ExplorationView {
  evaluation: { reachable_floor_m2: number; layers: Record<"R01" | "R02" | "combined", ExplorationLayer>;
                map_updates: Record<RobotId, number>; map_bytes: Record<RobotId, number> };
  bounds: [number, number, number, number];
  autonomy: AutonomyReport | null;
  versions: Record<RobotId, number>;
  label: string;
}

/** ATH-602: the robots' tracked observations, fused by ATHAR Core. A person is a possible person
 *  until an operator reviews it. */
export interface SemanticEntry {
  id: string; class: "person" | "hazard" | "object"; label: string; status: "candidate" | "observed";
  /** Where the perception came from (D-62): ATHAR's simulated classifier or a model on the robot's hardware. */
  source: "simulated" | "hardware";
  x_m: number; y_m: number; tracks: string[]; observers: RobotId[]; observations: number;
  review: { verdict: "confirmed" | "rejected"; at: string; by: string } | null;
}
export interface SemanticView {
  entries: SemanticEntry[]; tracks: number; received: Record<RobotId, number>; replayed: number;
  evaluation: { entities: number; observed_entries: number; correct: number; wrong_class: number; false_positives: number;
                missed: number; people: number; people_found: number; match_radius_m: number };
  comparison: { semantic_bytes: Record<RobotId, number>; raw_bytes: Record<RobotId, number | null>; ratio: number | null; note: string };
}

/** ATH-603: the simulated link profile and each robot's edge decisions and sending queues. */
export type LinkProfile = "OFF" | "HIGH" | "MEDIUM" | "LOW" | "AUTO";
export interface ShaperClass {
  queued: number; sent: number; sent_bytes: number; dropped_obsolete: number; dropped_overflow: number;
  coalesced: number; last_wait_s: number; max_wait_s: number;
}
export interface EdgeReport {
  sim_time_s: number; mode: "HIGH" | "MEDIUM" | "LOW"; since_s: number; up_after_s: number; media: boolean;
  decisions: { at_s: number; from: string; to: string; reason: string }[];
  settings: { size: [number, number]; quality: number; period_s: number | null };
  shaper: { profile: string; in_force: string; rate_bytes_per_s: number; classes: Record<"P0" | "P1" | "P2" | "P3" | "P4", ShaperClass> } | null;
  frames_sent: { count: number; bytes: number }; semantic_bytes: number;
}
export interface CommsView {
  profile: LinkProfile; label: string;
  robots: Record<RobotId, { edge: EdgeReport | null;
    frames: { frames: number; bytes: number; by_mode: Record<string, number>; by_reason: Record<string, number> } | null;
    last_frame: { frame: number; mode: string; width: number; height: number; bytes: number; reason: string;
                  age_on_arrival_s: number; captured_at_s: number } | null }>;
}
