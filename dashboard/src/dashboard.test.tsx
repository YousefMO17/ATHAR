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
import { applyUpdate, notify, setDisconnected } from "./store";
import type { Robot, RobotId, Sample, State } from "./types";

const robot = (id: RobotId, change: Partial<Robot> = {}): Robot => ({
  id, name: id === "R01" ? "Jaafar" : "Sfaroot", role: "rover", source: "simulated",
  process: { status: "running", pid: 1, error: null, restarts: 0 }, power: "on", data: "fresh",
  session_id: "s", last_message_age_s: 0.1, telemetry_age_s: 0.1, heartbeat_age_s: 0.4, state: "READY",
  movement: "stationary", pose: { x_m: 1.234, y_m: -2, yaw_rad: 0 }, linear_mps: 0, angular_radps: 0,
  battery: { soc_pct: 80, voltage_v: 11 }, distance_m: 0, target: null, remaining_m: null,
  target_speed_mps: 0.5, max_speed_mps: 1, overrides: {}, seq: 3, received: 9, samples: 1, missed_seq: 0,
  stale_dropped: 0, transport: null, ...change,
});

const state = (robots: Robot[], change: Partial<State> = {}): State => ({
  mode: "simulation", version: "t", uptime_s: 1,
  simulation: { state: "running", time_s: 12.5, tick: 250, dt_s: 0.05, speed: 1, duration_s: null, area: { width_m: 20, height_m: 12 } },
  experiment: { id: "EXP-1", title: "Test", scenario_id: "stationary", interventions: 0, mission_id: "M" },
  robots, events: [], commands: [], history: [], recording: null,
  diagnostics: { scheduler: "running", transport: "local-ipc", validation_failures: 0, errors: [], messages_logged: 0 },
  ...change,
});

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
    requests.push({ method: init.method!, path, body: init.body ? JSON.parse(String(init.body)) : undefined });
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
