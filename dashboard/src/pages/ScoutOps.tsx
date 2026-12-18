import { useState } from "react";
import type { PageProps } from "../App";
import { call, post } from "../api";
import { age, linkStates, num } from "../format";
import { MAX_WAYPOINTS, nextId, problem } from "../mission";
import { notify } from "../store";
import type { PlannedWaypoint, Point, SortieAction, SortieReport, SortieState } from "../types";
import { MissionMap } from "../components/MissionMap";
import { ConfirmButton, EventList, Panel, Status, Value, type Tone } from "../components/ui";

/** The stages of one sortie in order, as Jaafar reports them (robotics/sortie.py). */
const STAGES: [string, string][] = [
  ["docked_off", "Docked, off"], ["wake_pulse", "Wake pulse"], ["booting", "Booting"], ["connecting", "MQTT connect"],
  ["ready", "Ready"], ["deploying", "Deploying"], ["exploring", "Exploring"], ["return_requested", "Recall sent"],
  ["returning", "Returning"], ["docking", "Docking"], ["docked", "Docked"], ["saving", "Saving and syncing data"],
  ["shutting_down", "Shutting down"],
];

const FAULT_STATES: SortieState[] = ["SORTIE_ABORTED", "MECH_FAULT", "R02_UNRECOVERED", "SYNC_INCOMPLETE", "POWER_FAULT"];

export const sortieTone = (s: SortieState): Tone =>
  FAULT_STATES.includes(s) ? "bad" : s === "DOCKED_OFF" ? "idle" : s === "COOPERATING" ? "good" : "info";

const FAULTS: [string, string][] = [
  ["wake_no_response", "Scout ignores the wake pulse"], ["boot_hangs", "Scout hangs while booting"],
  ["mqtt_refused", "Broker refuses the scout"], ["dock_sensor_fails", "Bay sensor never confirms docking"],
  ["storage_fails", "Scout cannot save its record"], ["halt_missing", "Scout never raises HALT_OK"],
  ["sync_corrupt", "First copy of each file arrives corrupted"], ["sync_stalls", "Scout sends no file data"],
];

const LIFECYCLE = /^(SCOUT_|WAKE_|SORTIE_|SIMULATED_TRIGGER|POWER_CUT)/;

/** Operational Rescue: Jaafar carries Sfaroot and owns every step of a sortie. This page only asks
 *  Jaafar; Jaafar decides, sends the commands to Sfaroot over MQTT and reports the result. */
export function ScoutOps({ state, samples, connected }: PageProps) {
  const sortie = state.sortie;
  const report = sortie?.report ?? null;
  if (state.profile !== "operational_rescue" || !sortie) return <LabProfile connected={connected} />;
  return (
    <div className="page scout-ops">
      <SortieStatus report={report} age={sortie.report_age_s} />
      {report && <Timeline report={report} />}
      <div className="two">
        {report && <Controls report={report} connected={connected} />}
        <Panel title="Simulated sortie faults" note="Simulated failures for testing. They change the virtual dock and scout only.">
          <div className="fault-list">
            {FAULTS.map(([key, label]) => (
              <label key={key}>
                <input type="checkbox" checked={Boolean(sortie.faults[key])} disabled={!connected}
                  onChange={(e) => call("PUT", "/sortie/faults", { ...sortie.faults, [key]: e.target.checked })} />
                {label}
              </label>
            ))}
          </div>
        </Panel>
      </div>
      {report && <Prepare state={state} samples={samples} report={report} connected={connected} />}
      <Panel title="Lifecycle events">
        <EventList events={state.events.filter((e) => LIFECYCLE.test(e.code))} limit={14} />
      </Panel>
    </div>
  );
}

function LabProfile({ connected }: { connected: boolean }) {
  return (
    <div className="page">
      <Panel title="Engineering Lab profile"
        note="Both robots are independent and Sfaroot can be powered and driven directly. The scout sortie exists only in Operational Rescue.">
        <ConfirmButton className="primary" label="Switch to Operational Rescue" disabled={!connected}
          confirm="Confirm: start a new experiment with Sfaroot docked"
          onConfirm={() => post("/experiment", { scenario_id: "rescue_docked" })} />
      </Panel>
    </div>
  );
}

function SortieStatus({ report, age: reportAge }: { report: SortieReport | null; age: number | null }) {
  if (!report) {
    return <Panel title="Scout sortie"><p className="empty">Jaafar has not reported its sortie state yet.</p></Panel>;
  }
  const s = report.scout;
  return (
    <Panel title="Scout sortie" actions={<Status tone="info">Operational Rescue</Status>}
      note="Reported by Jaafar over MQTT. Wake, lock, bay sensor and power contacts are simulated (no hardware yet).">
      <div className="sortie-head">
        <Status tone={sortieTone(report.state)}><span data-testid="sortie-state">{report.state}</span></Status>
        <span className="reason" data-testid="sortie-reason">{report.reason}</span>
      </div>
      <dl className="values">
        <Value label="Sortie">{report.sortie_id ? report.sortie_id.slice(0, 8) : "none"}</Value>
        <Value label="Wake attempt">{report.attempt || "—"}</Value>
        <Value label="Data sync">
          <span data-testid="sortie-sync">{report.sync
            ? `${report.sync.phase}: ${report.sync.required_verified} of ${report.sync.required_total} files verified`
              + (report.sync.mismatches ? `, ${report.sync.mismatches} resent` : "")
            : "—"}</span>
        </Value>
        <Value label="Scout power">{s.power_good ? "on" : "off"}</Value>
        <Value label="Bay lock">{report.lock}</Value>
        <Value label="In bay (sensor)">{report.in_bay ? "yes" : "no"}</Value>
        <Value label="Scout MQTT"><span data-testid="scout-link">{s.link}</span></Value>
        <Value label="Scout state">{s.robot_state ?? "—"}</Value>
        <Value label="HALT_OK">{s.halt_ok ? "raised" : "low"}</Value>
        <Value label="Prepared mission">{report.prepared.length ? `${report.prepared.length} waypoints` : "none"}</Value>
        <Value label="Report">{age(reportAge)}</Value>
      </dl>
    </Panel>
  );
}

function Timeline({ report }: { report: SortieReport }) {
  const reached = new Map(report.stages.map((s) => [s.stage, s]));
  const fault = FAULT_STATES.includes(report.state);
  return (
    <Panel title="Sortie lifecycle" note="Only stages Jaafar has reported for this sortie are marked; nothing is animated ahead of the simulation.">
      <ol className="timeline" data-testid="sortie-timeline">
        {STAGES.map(([id, label]) => {
          const seen = reached.get(id);
          const current = report.stage === id;
          return (
            <li key={id} className={current ? (fault ? "fault" : "current") : seen ? "done" : ""} data-stage={id}>
              <i aria-hidden="true" />
              <span>{label}</span>
              {seen && <small>{num(seen.sim_time_s, 1)} s</small>}
            </li>
          );
        })}
        {fault && <li className="fault current" data-stage="fault"><i aria-hidden="true" /><span>{report.state}</span></li>}
      </ol>
    </Panel>
  );
}

function Controls({ report, connected }: { report: SortieReport; connected: boolean }) {
  const act = (action: SortieAction) => post(`/sortie/${action}`);
  const why = (action: SortieAction) => (!connected ? "no connection to ATHAR Core" : report.blocked[action]);
  const button = (action: SortieAction, label: string, primary = false) => (
    <div className="control" key={action}>
      <button type="button" className={primary ? "primary" : ""} disabled={Boolean(why(action))} title={why(action) ?? ""}
        data-testid={`sortie-${action}`} onClick={() => act(action)}>{label}</button>
      {why(action) && <small>{why(action)}</small>}
    </div>
  );
  return (
    <Panel title="Sortie controls" note="Requests go to Jaafar, which checks its interlocks and commands Sfaroot. STOP ALL stays available at all times.">
      <div className="sortie-controls">
        {button("wake", "Wake Sfaroot", true)}
        {button("deploy", "Deploy")}
        {button("recall", "Recall to Jaafar")}
        <div className="control">
          <ConfirmButton label="Retry save and shut down" confirm="Confirm shutdown" disabled={Boolean(why("shutdown"))}
            onConfirm={() => act("shutdown")} />
          {why("shutdown") && <small>{why("shutdown")}</small>}
        </div>
        <div className="control">
          <ConfirmButton label="Acknowledge fault" confirm="Confirm: close the sortie" disabled={Boolean(why("acknowledge"))}
            onConfirm={() => act("acknowledge")} />
          {why("acknowledge") && <small>{why("acknowledge")}</small>}
        </div>
      </div>
    </Panel>
  );
}

function Prepare({ state, samples, report, connected }: PageProps & { report: SortieReport }) {
  const area = state.simulation.area;
  const scout = state.robots.find((r) => r.id === "R02")!;
  const [draft, setDraft] = useState<PlannedWaypoint[]>([]);
  const [auto, setAuto] = useState(false);
  const blocked = !connected ? "no connection to ATHAR Core" : report.blocked.prepare;
  const add = (point: Point) => {
    const waypoint = { waypoint_id: nextId("R02", draft.map((w) => w.waypoint_id)), ...point, speed_mps: null };
    const why = problem(waypoint, area, scout.max_speed_mps);
    if (why || draft.length >= MAX_WAYPOINTS) return notify(why ? `Destination not added: ${why}.` : `At most ${MAX_WAYPOINTS} waypoints.`);
    setDraft([...draft, waypoint]);
  };
  const send = async () => {
    const waypoints = draft.map(({ waypoint_id, x_m, y_m }) => ({ waypoint_id, x_m, y_m }));
    if (await post("/sortie/prepare", { waypoints, auto_deploy: auto })) setDraft([]);
  };
  return (
    <Panel title="Scout mission" note="Click the map to plan. Jaafar keeps the prepared mission and sends it to Sfaroot only after deployment. Routes are straight lines that ignore obstacles.">
      <div className="prepare">
        <MissionMap environment={state.environment} robots={state.robots} samples={samples} area={area} sortie={state.sortie} links={linkStates(state)}
          onPick={blocked ? undefined : add} plan={draft.length ? { robot: "R02", kind: "draft", points: draft } : null} />
        <div className="prepare-side">
          <ol className="plan-list">
            {draft.map((w) => <li key={w.waypoint_id}>{w.waypoint_id}: ({w.x_m}, {w.y_m}) m</li>)}
            {!draft.length && report.prepared.map((w) => <li key={w.waypoint_id} className="kept">{w.waypoint_id}: ({w.x_m}, {w.y_m}) m, on Jaafar</li>)}
          </ol>
          <label><input type="checkbox" checked={auto} onChange={(e) => setAuto(e.target.checked)} /> Deploy as soon as Sfaroot is ready</label>
          <button type="button" className="primary" disabled={Boolean(blocked) || !draft.length} title={blocked ?? ""}
            data-testid="sortie-prepare" onClick={send}>Prepare on Jaafar</button>
          <button type="button" disabled={!draft.length} onClick={() => setDraft([])}>Discard draft</button>
          <button type="button" disabled={Boolean(!connected || report.blocked.clear_plan)}
            onClick={() => post("/sortie/clear_plan")}>Clear Jaafar's prepared mission</button>
          {blocked && <small>{blocked}</small>}
        </div>
      </div>
    </Panel>
  );
}
