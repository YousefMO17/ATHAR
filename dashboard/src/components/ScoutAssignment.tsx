import { useState } from "react";
import { post } from "../api";
import { localTime, NAME, num } from "../format";
import { MAX_WAYPOINTS, moveItem, nextId, problem, toParams } from "../mission";
import { notify } from "../store";
import type { MissionRecord, PlannedWaypoint, Point, Robot, Sample, Simulation, State, RobotId } from "../types";
import { MissionMap, type LinkState } from "./MissionMap";
import { NumberField, Panel, Status, type Tone } from "./ui";

export const RECORD_STATUS: Record<MissionRecord["status"], [Tone, string]> = {
  submitted: ["info", "Submitted"], accepted: ["info", "Accepted"], running: ["info", "Running"],
  paused: ["warn", "Paused"], completed: ["good", "Completed"], rejected: ["bad", "Rejected"],
  cancelled: ["warn", "Cancelled"], failed: ["bad", "Failed"], unknown: ["idle", "No final report"],
};

/** Straight lines from the robot through every waypoint. It ignores obstacles and turning. */
export function routeLength(start: Point | null, points: Point[]): number {
  const line = [...(start ? [start] : []), ...points];
  return line.slice(1).reduce((sum, p, i) => sum + Math.hypot(p.x_m - line[i].x_m, p.y_m - line[i].y_m), 0);
}

const toText = (points: PlannedWaypoint[]) => points.map((w) => `${w.x_m}, ${w.y_m}`).join("\n");

/** Manual text, one "x, y" per line, into the same waypoint list the map builds. */
export function parseManual(text: string, area: Simulation["area"], scout: Robot): { points: PlannedWaypoint[]; error: string | null } {
  const points: PlannedWaypoint[] = [];
  const lines = text.split("\n").map((l) => l.trim()).filter(Boolean);
  for (const [i, line] of lines.entries()) {
    const values = line.split(",").map((v) => Number(v.trim()));
    if (values.length !== 2 || !values.every(Number.isFinite)) return { points, error: `line ${i + 1}: write "x, y" in metres` };
    const waypoint = { waypoint_id: nextId("R02", points.map((p) => p.waypoint_id)), x_m: values[0], y_m: values[1], speed_mps: null };
    const error = problem(waypoint, area, scout.max_speed_mps);
    if (error) return { points, error: `line ${i + 1}: ${error}` };
    points.push(waypoint);
  }
  if (points.length > MAX_WAYPOINTS) return { points, error: `at most ${MAX_WAYPOINTS} waypoints` };
  return { points, error: null };
}

/** Jaafar (R01) gives Sfaroot (R02) a waypoint mission. Planning is here; Jaafar's own client sends
 *  it through the broker and Sfaroot's own mission engine runs it. */
export function ScoutAssignment(props: {
  state: State; samples: Record<RobotId, Sample[]>; connected: boolean; links: Partial<Record<RobotId, LinkState>>;
}) {
  const { state } = props;
  const area = state.simulation.area;
  const scout = state.robots.find((r) => r.id === "R02")!;
  const [mode, setMode] = useState<"map" | "manual">("map");
  const [draft, setDraft] = useState<PlannedWaypoint[]>([]);
  const [text, setText] = useState("1, -3.5\n3, -3.5\n3, -1.5");
  const [chosen, setChosen] = useState<string | null>(null);
  const manual = parseManual(text, area, scout);
  const points = mode === "map" ? draft : manual.points;
  const error = mode === "manual" ? manual.error : null;

  const add = (point: Point) => {
    const waypoint = { waypoint_id: nextId("R02", draft.map((w) => w.waypoint_id)), ...point, speed_mps: null };
    const why = problem(waypoint, area, scout.max_speed_mps);
    if (why || draft.length >= MAX_WAYPOINTS) return notify(why ? `Destination not added: ${why}.` : `At most ${MAX_WAYPOINTS} waypoints.`);
    setDraft([...draft, waypoint]);
  };
  const edit = (id: string, change: Partial<PlannedWaypoint>) => {
    const next = draft.map((w) => (w.waypoint_id === id ? { ...w, ...change } : w));
    const changed = next.find((w) => w.waypoint_id === id)!;
    const why = problem(changed, area, scout.max_speed_mps);
    if (why) return notify(`Not changed: ${why}.`);
    setDraft(next);
  };
  const switchTo = (next: "map" | "manual") => {
    // One list, two editors: nothing is sent and nothing moves when the editor changes.
    if (next === "manual" && draft.length) setText(toText(draft));
    if (next === "map" && !manual.error) setDraft(manual.points);
    setMode(next);
  };
  const assign = async () => {
    const sent = await post<{ plan_id: string }>("/network/assign", { waypoints: toParams(points) });
    if (sent) { if (mode === "map") setDraft([]); setChosen(null); }
  };
  const record = (state.network.history ?? []).find((r) => r.coordinator === "R01") ?? null;
  const length = routeLength(scout.pose, points);
  const ready = props.connected && points.length > 0 && !error;

  return (
    <Panel title="Jaafar assigns Sfaroot" className="wide assignment"
      note="Plan here; Jaafar's own MQTT client sends the mission to Sfaroot through the broker, and Sfaroot checks it, accepts or refuses it, and runs it with its own mission engine. A broker acknowledgement is not proof of execution: only Sfaroot's acknowledgement and mission reports are.">
      <div className="segmented" role="radiogroup" aria-label="Assignment mode">
        <button role="radio" aria-checked={mode === "map"} onClick={() => switchTo("map")}>Map-based</button>
        <button role="radio" aria-checked={mode === "manual"} onClick={() => switchTo("manual")}>Manual waypoints</button>
      </div>
      <div className="assign-grid">
        <div className="assign-map">
          <MissionMap environment={state.environment} robots={state.robots} samples={props.samples} area={area} selected="R02" links={props.links}
            plan={{ robot: "R02", kind: "draft", points }} selectedWaypoint={chosen} onSelectWaypoint={setChosen}
            onPick={mode === "map" ? add : undefined} />
        </div>
        <div className="assign-side">
          <dl className="values compact">
            <div className="value"><dt>Coordinator</dt><dd>Jaafar (R01)</dd></div>
            <div className="value"><dt>Assigned robot</dt><dd>Sfaroot (R02)</dd></div>
          </dl>
          {mode === "map" ? (
            <>
              <p className="hint">Click the map to add destinations in order. Drag to pan, wheel to zoom.
                Nothing is sent until you press Assign.</p>
              {draft.length === 0 ? <p className="empty">No destinations yet.</p> : (
                <table className="waypoint-table" data-testid="assign-draft">
                  <thead><tr><th>#</th><th>ID</th><th>X (m)</th><th>Y (m)</th><th /></tr></thead>
                  <tbody>{draft.map((w, i) => (
                    <tr key={w.waypoint_id} aria-selected={chosen === w.waypoint_id} onClick={() => setChosen(w.waypoint_id)}>
                      <td>{i + 1}</td><td>{w.waypoint_id}</td>
                      {chosen === w.waypoint_id ? <>
                        <td><NumberField label="X" step={0.1} value={w.x_m} onChange={(x) => x !== null && edit(w.waypoint_id, { x_m: x })} /></td>
                        <td><NumberField label="Y" step={0.1} value={w.y_m} onChange={(y) => y !== null && edit(w.waypoint_id, { y_m: y })} /></td>
                      </> : <><td>{num(w.x_m)}</td><td>{num(w.y_m)}</td></>}
                      <td className="row-tools" onClick={(e) => e.stopPropagation()}>
                        <button aria-label={`Move ${w.waypoint_id} earlier`} disabled={i === 0} onClick={() => setDraft(moveItem(draft, i, i - 1))}>↑</button>
                        <button aria-label={`Move ${w.waypoint_id} later`} disabled={i === draft.length - 1} onClick={() => setDraft(moveItem(draft, i, i + 1))}>↓</button>
                        <button aria-label={`Remove ${w.waypoint_id}`} onClick={() => setDraft(draft.filter((d) => d !== w))}>✕</button>
                      </td>
                    </tr>))}</tbody>
                </table>
              )}
            </>
          ) : (
            <label className="field"><span>Waypoints, one "x, y" per line (metres)</span>
              <textarea rows={6} value={text} onChange={(e) => setText(e.target.value)} aria-label="Manual waypoints" /></label>
          )}
          {error && <p className="callout bad" role="alert">{error}</p>}
          {points.length > 0 && (
            <p className="hint" data-testid="route-estimate">{points.length} destinations, about {num(length, 1)} m in straight
              lines from Sfaroot's position. A geometric estimate: it ignores obstacles and turning.</p>
          )}
          <div className="button-row">
            <button className="primary" disabled={!ready} onClick={() => void assign()}>
              Assign {points.length} waypoint{points.length === 1 ? "" : "s"} through Jaafar</button>
            {mode === "map" && <button disabled={!draft.length} onClick={() => { setDraft([]); setChosen(null); }}>Clear draft</button>}
          </div>
          <AssignmentStatus record={record} scout={scout} />
        </div>
      </div>
    </Panel>
  );
}

function AssignmentStatus({ record, scout }: { record: MissionRecord | null; scout: Robot }) {
  if (!record) return <p className="empty" data-testid="assignment-state">No assignment from Jaafar yet.</p>;
  const [tone, label] = RECORD_STATUS[record.status];
  return (
    <div className="assignment-status" data-testid="assignment-status" data-status={record.status}>
      <Status tone={tone}><span data-testid="assignment-state">{label}</span></Status>
      <dl className="values compact">
        <div className="value"><dt>Assignment ID</dt><dd className="mono">{record.assignment_id.slice(0, 8)}</dd></div>
        <div className="value"><dt>Mission ID</dt><dd className="mono">{record.plan_id.slice(0, 8)}</dd></div>
        <div className="value"><dt>Destinations</dt><dd>{record.waypoints}</dd></div>
        <div className="value"><dt>Sfaroot's ACK</dt><dd>{record.ack ?? "not yet received"}</dd></div>
        <div className="value"><dt>Active waypoint</dt><dd>{record.active_waypoint ?? "—"}</dd></div>
        <div className="value"><dt>Reached, remaining</dt><dd>{record.reached}, {record.remaining}</dd></div>
        <div className="value"><dt>Submitted</dt><dd>{localTime(record.created_at)}</dd></div>
        <div className="value"><dt>Accepted</dt><dd>{record.accepted_at ? localTime(record.accepted_at) : "—"}</dd></div>
        <div className="value"><dt>Ended</dt><dd>{record.finished_at ? localTime(record.finished_at) : "—"}</dd></div>
        <div className="value"><dt>Jaafar informed</dt><dd>{record.coordinator_informed ? `${record.coordinator_informed.code} at ${localTime(record.coordinator_informed.at)}` : "—"}</dd></div>
      </dl>
      {record.reason && <p className="note">Reason: {record.reason}</p>}
      {scout.power === "off" && <p className="note">Sfaroot is powered off.</p>}
    </div>
  );
}

export function MissionHistory({ history }: { history: MissionRecord[] }) {
  return (
    <Panel title="Mission history" className="wide"
      note="Missions given to a robot and what became of them, from the robots' own acknowledgements and mission reports. Kept while ATHAR runs, last 50.">
      {history.length === 0 ? <p className="empty">No missions yet.</p> : (
        <table data-testid="mission-history">
          <thead><tr><th>Created</th><th>Source</th><th>Robot</th><th>Mission ID</th><th>Waypoints</th><th>Result</th><th>Ended</th><th>Reason</th></tr></thead>
          <tbody>{history.map((r) => (
            <tr key={r.plan_id} data-status={r.status}>
              <td>{localTime(r.created_at)}</td>
              <td>{r.coordinator === "GS" ? "Operator (GS)" : `${NAME[r.coordinator as RobotId]} (${r.coordinator})`}</td>
              <td>{NAME[r.robot]} ({r.robot})</td><td className="mono">{r.plan_id.slice(0, 8)}</td>
              <td>{r.reached} of {r.waypoints}</td>
              <td><Status tone={RECORD_STATUS[r.status][0]}>{RECORD_STATUS[r.status][1]}</Status></td>
              <td>{r.finished_at ? localTime(r.finished_at) : "—"}</td><td>{r.reason || "—"}</td>
            </tr>))}</tbody>
        </table>
      )}
    </Panel>
  );
}
