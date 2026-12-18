import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";

vi.mock("uplot", () => ({
  default: class { static join = (t: unknown[][]) => t[0]; setData() {} setSize() {} destroy() {} },
}));

import { App } from "./App";
import { align } from "./components/Chart";
import { problems } from "./format";
import { changes } from "./pages/Telemetry";
import { FUTURE } from "./pages/FutureModule";
import { linkHealth } from "./pages/Communication";
import { applyUpdate, notify, setDisconnected } from "./store";
import type { LinkStats, MissionReport, Robot, RobotId, Sample, SortieReport, State } from "./types";

const robot = (id: RobotId, change: Partial<Robot> = {}): Robot => ({
  id, name: id === "R01" ? "Jaafar" : "Sfaroot", role: "rover", source: "simulated",
  process: { status: "running", pid: 1, error: null, restarts: 0 }, power: "on", data: "fresh",
  session_id: "s", last_message_age_s: 0.1, telemetry_age_s: 0.1, heartbeat_age_s: 0.4, state: "READY",
  movement: "stationary", pose: { x_m: 1.234, y_m: -2, yaw_rad: 0 }, linear_mps: 0, angular_radps: 0,
  battery: { soc_pct: 80, voltage_v: 11 }, distance_m: 0, target: null, remaining_m: null,
  target_speed_mps: 0.5, max_speed_mps: 1, overrides: {}, seq: 3, received: 9, samples: 1, missed_seq: 0,
  stale_dropped: 0, transport: null, mission: null, ...change,
});

const state = (robots: Robot[], change: Partial<State> = {}): State => ({
  mode: "simulation", version: "t", uptime_s: 1,
  simulation: { state: "running", time_s: 12.5, tick: 250, dt_s: 0.05, speed: 1, duration_s: null, area: { width_m: 20, height_m: 12 } },
  experiment: { id: "EXP-1", title: "Test", scenario_id: "stationary", interventions: 0, mission_id: "M" },
  robots, events: [], commands: [], history: [], recording: null,
  diagnostics: { scheduler: "running", transport: "mqtt", validation_failures: 0, errors: [], messages_logged: 0 },
  network: network(),
  ...change,
});

function network(change: Partial<State["network"]> = {}): State["network"] {
  return {
    requested: "mqtt", active: "mqtt",
    broker: { state: "running", detail: "", host: "127.0.0.1", port: 1884, pid: 7, owned: true, uptime_s: 5,
              executable: "mosquitto", config: "c" },
    gs_client: null, sys: { version: "mosquitto version 2.1.4" },
    clients: (["GS", "R01", "R02"] as const).map((identity) => ({
      identity, client_id: `athar-${identity.toLowerCase()}`, username: `athar-${identity.toLowerCase()}`,
      connected: true, presence: true, presence_reason: "connected", presence_at: null })),
    lab: [], lab_summary: [], assignment: null, history: [], peers: { R01: ["R02"], R02: ["R01"] }, late_commands: { R01: 0, R02: 0 },
    monitor: { probing: false, period_s: 1, links: [], throughput: [], faults: { R01: null, R02: null } },
    ...change,
  };
}

const sample = (id: RobotId, i: number, t: number, change: Partial<Sample> = {}): Sample => ({
  i, robot_id: id, t, seq: i, x_m: 0, y_m: 0, yaw_rad: 0, linear_mps: 0, angular_radps: 0, soc_pct: 80,
  distance_m: 0, movement: "stationary", state: "READY", ...change,
});

const requests: { method: string; path: string; body: any }[] = [];
let answer: (path: string) => [number, unknown];

beforeEach(() => {
  requests.length = 0;
  answer = () => [200, { id: "cmd-1", status: "submitted" }];
  Element.prototype.setPointerCapture = () => {}; // jsdom only accepts real pointers
  vi.stubGlobal("ResizeObserver", class { observe() {} disconnect() {} });
  vi.stubGlobal("fetch", async (path: string, init: RequestInit) => {
    // the periodic version check is not an operator request
    if (path !== "/api/health") requests.push({ method: init.method!, path, body: init.body ? JSON.parse(String(init.body)) : undefined });
    const [status, body] = answer(path);
    return new Response(JSON.stringify(body), { status });
  });
});
afterEach(() => { cleanup(); notify(null); });

function show(page: string, robots = [robot("R01"), robot("R02")], change: Partial<State> = {}) {
  location.hash = `#/${page}`;
  applyUpdate({ ...state(robots, change), samples: [] });
  return render(<App />);
}

test("live values replace the old ones when Core sends an update", () => {
  show("overview");
  const card = screen.getByTestId("card-R01");
  expect(within(card).getByText("1.23, -2.00")).toBeTruthy();
  act(() => applyUpdate({ ...state([robot("R01", { pose: { x_m: 5, y_m: 0, yaw_rad: 0 } }), robot("R02")]), samples: [] }));
  expect(within(card).getByText("5.00, 0.00")).toBeTruthy();
});

test("powered off, stale and crashed robots are shown as three different things", () => {
  show("overview", [robot("R01", { power: "off", data: "off" }), robot("R02", { data: "stale" })]);
  const [r01, r02] = [screen.getByTestId("card-R01"), screen.getByTestId("card-R02")];
  expect(within(r01).getByText("Powered off")).toBeTruthy();
  expect(within(r01).getByText("Process running")).toBeTruthy();
  expect(within(r02).getByText("Stale data")).toBeTruthy();
  act(() => applyUpdate({
    ...state([robot("R01", { power: "unknown", data: "unavailable", process: { status: "failed", pid: 1, error: "exit code 1", restarts: 0 } }), robot("R02")]),
    samples: [],
  }));
  expect(within(r01).getByText("Process failed")).toBeTruthy();
  expect(within(r01).getByText("Data unavailable")).toBeTruthy();
});

test("health is never reported as good when something is missing", () => {
  const ok = state([robot("R01"), robot("R02")]);
  expect(problems(ok, true)).toEqual([]);
  expect(problems(ok, false)).toHaveLength(1);
  expect(problems(null, true)).toHaveLength(1);
  expect(problems({ ...ok, diagnostics: { ...ok.diagnostics, scheduler: "stalled" } }, true)).toHaveLength(1);
  expect(problems(state([robot("R01", { data: "stale" }), robot("R02")]), true)).toEqual(["Jaafar data is stale"]);
});

test("commands go to the selected robot only", async () => {
  show("mission");
  fireEvent.click(screen.getByRole("tab", { name: /Sfaroot/ }));
  fireEvent.change(screen.getByLabelText(/Target X/), { target: { value: "3" } });
  fireEvent.change(screen.getByLabelText(/Target Y/), { target: { value: "-1.5" } });
  expect(requests).toEqual([]); // choosing a target sends nothing
  fireEvent.click(screen.getByRole("button", { name: "Go to target" }));
  await waitFor(() => expect(requests).toHaveLength(1));
  expect(requests[0].body).toEqual({ robot_id: "R02", name: "GO_TO", params: { x_m: 3, y_m: -1.5 } });
});

test("holding a drive button renews its lease and releasing it stops the robot", async () => {
  vi.useFakeTimers();
  try {
    show("mission");
    const forward = screen.getByRole("button", { name: "Forward" });
    fireEvent.pointerDown(forward, { button: 0 });
    await act(() => vi.advanceTimersByTimeAsync(600));
    fireEvent.pointerUp(forward);
    await act(() => vi.advanceTimersByTimeAsync(1000));
    expect(requests.map((r) => r.body.name)).toEqual(["MOVE", "RENEW_LEASE", "RENEW_LEASE", "STOP"]);
    expect(requests[1].body.params.move_command_id).toBe("cmd-1");
  } finally { vi.useRealTimers(); }
});

test("a refused request is explained", async () => {
  show("mission");
  answer = () => [200, { id: "x", status: "rejected", detail: "robot is BOOTING" }];
  fireEvent.click(screen.getByRole("button", { name: "STOP" }));
  expect((await screen.findByRole("alert")).textContent).toContain("robot is BOOTING");
});

test("controls are disabled when the robot is off or Core is gone", () => {
  show("mission", [robot("R01", { power: "off", data: "off" }), robot("R02")]);
  expect(screen.getByRole("button", { name: "Forward" })).toHaveProperty("disabled", true);
  expect(screen.getByRole("button", { name: "Switch Jaafar on" })).toHaveProperty("disabled", false);
  act(setDisconnected);
  expect(screen.getByRole("alert").textContent).toContain("last known state");
  expect(screen.getByRole("button", { name: "STOP ALL" })).toHaveProperty("disabled", true);
});

test("every planned module says it is unavailable and offers no control", () => {
  for (const module of FUTURE) {
    show(module.id);
    const panel = screen.getByRole("region", { name: module.title });
    expect(within(panel).getByText(module.status)).toBeTruthy();
    expect(within(panel).queryAllByRole("button")).toEqual([]);
    cleanup();
  }
});

test("a new experiment discards the samples of the old one", () => {
  show("telemetry", undefined, {});
  act(() => applyUpdate({ ...state([robot("R01"), robot("R02")]), samples: [sample("R01", 1, 0), sample("R01", 2, 1, { movement: "go_to" })] }));
  expect(screen.getByText("go_to")).toBeTruthy();
  const next = state([robot("R01"), robot("R02")]);
  act(() => applyUpdate({ ...next, experiment: { ...next.experiment, id: "EXP-2" }, samples: [] }));
  expect(screen.queryByText("go_to")).toBeNull();
});

test("silence is drawn as a gap and only real changes are listed", () => {
  const series = [sample("R01", 1, 0), sample("R01", 2, 1), sample("R01", 3, 9, { state: "BOOTING" })];
  expect([...align([series], (s) => s.x_m)[1]]).toEqual([0, 0, null, 0]);
  expect(changes(series).map((s) => s.i)).toEqual([1, 3]);
});

const report = (change: Partial<MissionReport> = {}): MissionReport => ({
  plan_id: "p-1", state: "RUNNING", revision: 3, active_waypoint_id: "J2", started_at_s: 1, finished_at_s: null,
  distance_m: 2.5, reason: null, progress: { total: 4, done: 1, remaining: 3, reached: 1 },
  waypoints: [
    { waypoint_id: "J1", x_m: 1, y_m: 1, speed_mps: null, status: "reached", at_s: 4, reason: null },
    { waypoint_id: "J2", x_m: 2, y_m: 2, speed_mps: null, status: "active", at_s: 4, reason: null },
    { waypoint_id: "J3", x_m: 3, y_m: 3, speed_mps: null, status: "pending", at_s: null, reason: null },
    { waypoint_id: "J4", x_m: 4, y_m: 4, speed_mps: 0.3, status: "pending", at_s: null, reason: null },
  ],
  ...change,
});

function planMission() {
  show("mission");
  fireEvent.click(screen.getByRole("radio", { name: "Waypoint mission" }));
  const add = (x: string, y: string) => {
    const form = screen.getByRole("button", { name: "Add waypoint" }).closest("form")!;
    fireEvent.change(within(form).getByLabelText(/^X/), { target: { value: x } });
    fireEvent.change(within(form).getByLabelText(/^Y/), { target: { value: y } });
    fireEvent.click(within(form).getByRole("button", { name: "Add waypoint" }));
  };
  return add;
}

test("waypoints are planned locally, reordered, then sent once in the displayed order", async () => {
  const add = planMission();
  add("1", "1"); add("2", "-1"); add("3", "2");
  expect(requests).toEqual([]); // planning sends nothing
  const ids = () => within(screen.getByTestId("waypoint-table")).getAllByRole("row").slice(1)
    .map((r) => within(r).getAllByRole("cell")[1].textContent);
  expect(ids()).toEqual(["J1", "J2", "J3"]);
  fireEvent.click(screen.getByRole("button", { name: "Move J3 up" }));
  fireEvent.click(screen.getByRole("button", { name: "Move J3 up" }));
  fireEvent.click(screen.getByRole("button", { name: "Delete J2" }));
  expect(ids()).toEqual(["J3", "J1"]);
  expect(screen.getByTestId("waypoint-J3").getAttribute("data-label")).toBe("1"); // map renumbered
  fireEvent.click(screen.getByRole("button", { name: "Start mission (2)" }));
  await waitFor(() => expect(requests).toHaveLength(1));
  expect(requests[0].body).toMatchObject({ robot_id: "R01", name: "MISSION_START", params: {
    replace: false, waypoints: [{ waypoint_id: "J3", x_m: 3, y_m: 2 }, { waypoint_id: "J1", x_m: 1, y_m: 1 }] } });
});

test("a waypoint outside the area or with bad numbers is not accepted", async () => {
  const add = planMission();
  add("11", "0");
  expect((await screen.findByRole("alert")).textContent).toContain("outside the operating area");
  expect(screen.queryByTestId("waypoint-table")).toBeNull();
});

test("a running mission is shown from the robot's report and edits need an explicit apply", async () => {
  show("mission", [robot("R01", { mission: report(), movement: "mission" }), robot("R02")]);
  fireEvent.click(screen.getByRole("radio", { name: "Waypoint mission" }));
  expect(screen.getByTestId("mission-status").textContent).toContain("Waypoint 2 of 4 (J2)");
  expect(screen.getByRole("button", { name: "Forward" })).toHaveProperty("disabled", true); // one controller
  expect(screen.getByRole("button", { name: "STOP" })).toHaveProperty("disabled", false);
  expect(screen.queryByRole("button", { name: "Move J2 up" })).toBeNull(); // the active target is fixed
  fireEvent.click(screen.getByRole("button", { name: "Move J4 up" }));
  expect(requests).toEqual([]);
  fireEvent.click(screen.getByRole("button", { name: "Apply queue changes" }));
  await waitFor(() => expect(requests).toHaveLength(1));
  expect(requests[0].body).toEqual({ robot_id: "R01", name: "MISSION_UPDATE", params: { plan_id: "p-1", pending: [
    { waypoint_id: "J4", x_m: 4, y_m: 4, speed_mps: 0.3 }, { waypoint_id: "J3", x_m: 3, y_m: 3 }] } });
  const skip = screen.getByRole("button", { name: "Skip J2" });
  fireEvent.click(skip);
  expect(requests).toHaveLength(1); // first click only arms it
  fireEvent.click(screen.getByRole("button", { name: "Confirm skip" }));
  await waitFor(() => expect(requests[1].body).toEqual({ robot_id: "R01", name: "MISSION_SKIP",
    params: { plan_id: "p-1", waypoint_id: "J2" } }));
});

test("the Communication Lab still draws when Core is older and sends no trace or history", async () => {
  answer = (path) => path === "/api/health" ? [200, { app: "athar" }] : [200, {}];
  const old = network({ lab: [{ request_id: "a", from: "R01", to: "R02", kind: "ping", outcome: "timeout", rtt_ms: null,
    detail: "no answer", sent_at: "2026-01-01T00:00:00Z" } as never] });
  delete (old as Partial<State["network"]>).history;
  show("comm-lab", undefined, { network: old });
  expect(screen.queryByTestId("page-error")).toBeNull();
  expect(screen.getByText("Mission history")).toBeTruthy();
  fireEvent.click(screen.getAllByText("ping")[0]);
  // a Core without a code fingerprint predates it, so the operator is told to restart
  expect(await screen.findByTestId("stale-code")).toBeTruthy();
});

test("a page that fails to draw shows why and leaves STOP ALL usable", () => {
  vi.spyOn(console, "error").mockImplementation(() => {});
  const broken = network();
  (broken as { lab: unknown }).lab = [null];
  show("comm-lab", undefined, { network: broken });
  expect(screen.getByTestId("page-error").textContent).toContain("Stop-ATHAR.bat");
  expect(screen.getByRole("button", { name: "STOP ALL" })).toBeTruthy();
  vi.restoreAllMocks();
});

test("the Communication Lab sends a real request and shows only measured times", async () => {
  answer = () => [200, { request_id: "q", outcome: "pending" }];
  show("comm-lab", undefined, { network: network({
    lab: [
      { request_id: "a", from: "R01", to: "R02", kind: "ping", outcome: "answered", rtt_ms: 12.34, detail: "", sent_at: "2026-01-01T00:00:00Z", stopped_at: null,
        trace: [{ stage: "created", ms: 0, detail: "" }, { stage: "published", ms: 1, detail: "" }, { stage: "seen_on_broker", ms: 3, detail: "" },
                { stage: "destination_answered", ms: 9, detail: "" }, { stage: "response_received", ms: 13, detail: "" }, { stage: "completed", ms: 14, detail: "" }] },
      { request_id: "b", from: "GS", to: "R02", kind: "ping", outcome: "timeout", rtt_ms: null, detail: "no answer within 3 s", sent_at: "2026-01-01T00:00:01Z", stopped_at: "destination",
        trace: [{ stage: "created", ms: 0, detail: "" }, { stage: "published", ms: 1, detail: "" }, { stage: "timeout", ms: 3000, detail: "" }] },
    ],
    lab_summary: [{ pair: "R01→R02", sent: 1, answered: 1, timeout: 0, last_ms: 12.34, min_ms: 12.34, avg_ms: 12.34, max_ms: 12.34 }],
  }) });
  const rows = screen.getAllByTestId("lab-entry");
  expect(rows.map((r) => r.dataset.outcome)).toEqual(["timeout", "answered"]);
  expect(within(rows[0]).getByText("—")).toBeTruthy();  // no answer, no invented time
  expect(within(rows[1]).getByText("12.3 ms")).toBeTruthy();
  // The latest request's trace is open: the timeout says where it stopped, and nothing unseen is claimed.
  const trace = screen.getByTestId("lab-trace");
  expect(within(trace).queryByText("Destination received it and answered")).toBeNull();
  expect(within(rows[0]).getByText(/stopped: the request was out/)).toBeTruthy();
  expect(screen.getByTestId("leg-answer-out").getAttribute("data-seen")).toBe("false");
  fireEvent.click(rows[1]);
  expect(within(screen.getByTestId("lab-trace")).getByText("Sender received the answer")).toBeTruthy();
  expect(screen.getByTestId("leg-answer-in").getAttribute("data-seen")).toBe("true");
  fireEvent.click(screen.getByRole("button", { name: "Send" }));
  await waitFor(() => expect(requests.at(-1)).toMatchObject({ path: "/api/network/lab", body: { source: "R01", to: "R02", kind: "ping" } }));
});

test("map-based assignment is the default; clicks become ordered waypoints sent through Jaafar", async () => {
  answer = () => [200, { plan_id: "p", command_id: "c" }];
  show("comm-lab");
  expect(screen.getByRole("radio", { name: "Map-based" }).getAttribute("aria-checked")).toBe("true");
  const svg = screen.getAllByRole("img", { name: /Simulated coordinate view/ }).at(-1)!;
  const box = svg.closest(".map")!;
  box.getBoundingClientRect = () => ({ left: 0, top: 0, width: 800, height: 480, right: 800, bottom: 480, x: 0, y: 0, toJSON: () => ({}) });
  const click = (x: number, y: number) => {
    fireEvent.pointerDown(svg, { button: 0, clientX: x, clientY: y });
    fireEvent.pointerUp(svg, { button: 0, clientX: x, clientY: y });
  };
  click(420, 220); click(460, 260);
  click(5000, 5000); // far outside the area: refused, not added
  const rows = () => within(screen.getByTestId("assign-draft")).getAllByRole("row").slice(1);
  expect(rows().map((r) => (r as HTMLTableRowElement).cells[1].textContent)).toEqual(["S1", "S2"]);
  fireEvent.click(screen.getByRole("button", { name: "Move S2 earlier" }));
  expect(rows().map((r) => (r as HTMLTableRowElement).cells[1].textContent)).toEqual(["S2", "S1"]);
  expect(screen.getByTestId("route-estimate").textContent).toMatch(/geometric estimate/);
  fireEvent.click(screen.getByRole("button", { name: /Assign 2 waypoints through Jaafar/ }));
  await waitFor(() => expect(requests.at(-1)?.path).toBe("/api/network/assign"));
  const sent = (requests.at(-1)!.body as { waypoints: { waypoint_id: string }[] }).waypoints;
  expect(sent.map((w) => w.waypoint_id)).toEqual(["S2", "S1"]);
});

test("manual waypoint assignment still works and shares the same list", async () => {
  answer = () => [200, { plan_id: "p", command_id: "c" }];
  show("comm-lab");
  fireEvent.click(screen.getByRole("radio", { name: "Manual waypoints" }));
  fireEvent.change(screen.getByLabelText("Manual waypoints"), { target: { value: "1, -1\n99, 0" } });
  expect(screen.getByRole("alert").textContent).toMatch(/line 2: outside the operating area/);
  fireEvent.change(screen.getByLabelText("Manual waypoints"), { target: { value: "1, -1\n2, -2" } });
  fireEvent.click(screen.getByRole("button", { name: /Assign 2 waypoints through Jaafar/ }));
  await waitFor(() => expect(requests.at(-1)?.path).toBe("/api/network/assign"));
  // Exactly what the API accepts: no extra fields, the same model as the map editor.
  expect(requests.at(-1)!.body).toEqual({ waypoints: [{ waypoint_id: "S1", x_m: 1, y_m: -1 }, { waypoint_id: "S2", x_m: 2, y_m: -2 }] });
  fireEvent.click(screen.getByRole("radio", { name: "Map-based" }));
  expect(within(screen.getByTestId("assign-draft")).getAllByRole("row")).toHaveLength(3); // carried over, nothing sent
});

test("link health needs answered requests, not just connected clients", () => {
  const now = Date.parse("2026-01-01T00:00:30Z");
  const base = network();
  expect(linkHealth(base, "R01", "R02", now).verdict[1]).toBe("Not tested recently");
  const lab = (outcome: "answered" | "timeout", i: number) => ({ request_id: `x${i}`, from: "R01" as const, to: "R02" as const,
    kind: "ping" as const, outcome, rtt_ms: outcome === "answered" ? 20 : null, detail: "", sent_at: `2026-01-01T00:00:0${i}Z`, trace: [], stopped_at: null });
  expect(linkHealth(network({ lab: [0, 1, 2, 3].map((i) => lab("answered", i)) }), "R01", "R02", now).verdict[1]).toBe("Healthy");
  expect(linkHealth(network({ lab: [0, 1, 2, 3].map((i) => lab("timeout", i)) }), "R01", "R02", now).verdict[1]).toBe("Failing");
});

test("the Communication Lab is locked and says why when MQTT is not in use", () => {
  show("comm-lab", undefined, { network: network({ active: "local-ipc", broker: { state: "port_in_use", detail: "port 1884 is used by another program", host: "127.0.0.1", port: 1884, pid: null, owned: false, uptime_s: null, executable: null, config: null } }) });
  expect(screen.getByRole("alert").textContent).toContain("port 1884 is used by another program");
  expect((screen.getByRole("button", { name: "Send" }) as HTMLButtonElement).disabled).toBe(true);
  expect(problems({ ...state([robot("R01"), robot("R02")]), network: network({ active: "local-ipc" }) }, true))
    .toContain("MQTT broker unavailable, local IPC in use");
});

test("the broker page lists every client and marks missing statistics as unavailable", () => {
  show("broker");
  for (const id of ["GS", "R01", "R02"]) expect(within(screen.getByTestId(`client-${id}`)).getByText("Connected")).toBeTruthy();
  expect(screen.getByText("2.1.4")).toBeTruthy();
  expect(screen.getAllByText("unavailable").length).toBeGreaterThan(0);
});

const link = (name: string, change: Partial<LinkStats> = {}): LinkStats => ({
  link: name, probes: 4, answered: 3, unanswered: 1, unanswered_pct: 25, last_ms: 12, min_ms: 10, avg_ms: 12,
  p95_ms: 14, max_ms: 14, jitter_ms: 2,
  series: [["2026-01-01T00:00:00Z", 10], ["2026-01-01T00:00:01Z", null], ["2026-01-01T00:00:02Z", 12], ["2026-01-01T00:00:03Z", 14]],
  ...change,
});

test("network monitoring shows measured statistics and breaks the line at unanswered probes", () => {
  show("network", undefined, { network: network({ monitor: {
    probing: true, period_s: 1, throughput: [],
    links: [link("GS→R01"), link("GS→R02", { probes: 0, answered: 0, unanswered: 0, unanswered_pct: null, last_ms: null,
      min_ms: null, avg_ms: null, p95_ms: null, max_ms: null, jitter_ms: null, series: [] }), link("R01→R02")],
    faults: { R01: null, R02: null } } }) });
  const row = screen.getByTestId("link-GS→R01");
  expect(within(row).getByText("1 (25.0 %)")).toBeTruthy();
  expect(within(screen.getByTestId("link-GS→R02")).getAllByText("—").length).toBeGreaterThan(5);
  const path = document.querySelector(".rtt-chart path")!.getAttribute("d")!;
  expect(path.match(/M/g)!.length).toBe(2);  // the unanswered probe splits the line in two
});

test("fault testing applies values to one robot and needs two clicks to cut a link", async () => {
  answer = () => [200, {}];
  show("faults");
  const form = screen.getByTestId("faults-R02");
  fireEvent.change(within(form).getByLabelText(/Added delay/), { target: { value: "150" } });
  fireEvent.click(within(form).getByRole("button", { name: "Apply" }));
  await waitFor(() => expect(requests.at(-1)).toMatchObject({ method: "PUT", path: "/api/network/faults/R02", body: { delay_ms: 150 } }));
  const count = requests.length;
  fireEvent.click(within(form).getByRole("button", { name: "Cut link" }));
  expect(requests.length).toBe(count);
  fireEvent.click(within(form).getByRole("button", { name: /Confirm: R02 leaves the broker/ }));
  await waitFor(() => expect(requests.at(-1)?.body).toMatchObject({ link_down: true }));
});

const sortieReport = (change: Partial<SortieReport> = {}): SortieReport => ({
  sim_time_s: 3, profile: "operational_rescue", sortie_id: null, state: "DOCKED_OFF", stage: "docked_off",
  reason: "sortie closed; Sfaroot docked and powered off", attempt: 0,
  scout: { power_good: false, halt_ok: false, link: "off", robot_state: null, session_id: null },
  lock: "engaged", in_bay: true, bay: { x_m: -6, y_m: 0, yaw_rad: 0 }, exit: null, prepared: [], plan_id: null,
  auto_deploy: false, stages: [],
  blocked: { prepare: null, clear_plan: "no mission is prepared", wake: null, deploy: "wake Sfaroot first",
             recall: "Sfaroot is not out of the bay", shutdown: "only after a failed save", acknowledge: "there is no fault to acknowledge" },
  ...change,
});

const rescue = (report: SortieReport): Partial<State> => ({
  profile: "operational_rescue",
  sortie: { profile: "operational_rescue", report, report_age_s: 0.2, docked_pose: { x_m: -6, y_m: 0, yaw_rad: 0 },
            faults: { storage_fails: false }, setup: {} },
});

test("a docked, powered-off scout is shown inside Jaafar, is not a problem, and only Jaafar's allowed actions are enabled", async () => {
  answer = () => [200, sortieReport()];
  const scout = robot("R02", { power: "off", data: "off", expected_off: true, state: null });
  show("scout", [robot("R01", { pose: { x_m: -6, y_m: 0, yaw_rad: 0 } }), scout], rescue(sortieReport()));
  expect(screen.getByTestId("sortie-state").textContent).toBe("DOCKED_OFF");
  expect(screen.getByTestId("marker-R02-docked")).toBeTruthy();
  expect(screen.queryByTestId("marker-R02")).toBeNull(); // not drawn from its stale own pose
  expect((screen.getByTestId("sortie-deploy") as HTMLButtonElement).disabled).toBe(true);
  expect(screen.getAllByText("wake Sfaroot first").length).toBeGreaterThan(0);
  expect(problems(state([robot("R01"), scout]), true)).toEqual([]);
  fireEvent.click(screen.getByTestId("sortie-wake"));
  await waitFor(() => expect(requests.at(-1)?.path).toBe("/api/sortie/wake"));
});

test("the timeline marks only reported stages and shows a fault", () => {
  const report = sortieReport({
    state: "SYNC_INCOMPLETE", stage: "fault", reason: "Sfaroot did not save its data",
    stages: [{ stage: "wake_pulse", sim_time_s: 1 }, { stage: "booting", sim_time_s: 1.2 }],
    blocked: { ...sortieReport().blocked, acknowledge: null, shutdown: null },
  });
  show("scout", [robot("R01"), robot("R02")], rescue(report));
  const items = within(screen.getByTestId("sortie-timeline")).getAllByRole("listitem");
  const done = items.filter((li) => li.className === "done").map((li) => li.dataset.stage);
  expect(done).toEqual(["wake_pulse", "booting"]);
  expect(items.at(-1)!.textContent).toContain("SYNC_INCOMPLETE");
  expect(screen.getByRole("button", { name: "Acknowledge fault" })).toBeTruthy();
});

test("the Engineering Lab offers a confirmed switch to Operational Rescue", async () => {
  show("scout");
  fireEvent.click(screen.getByRole("button", { name: "Switch to Operational Rescue" }));
  fireEvent.click(screen.getByRole("button", { name: /Confirm: start a new experiment/ }));
  await waitFor(() => expect(requests.at(-1)?.body).toEqual({ scenario_id: "rescue_docked" }));
});
