import { useEffect, useRef, useState } from "react";
import { sendCommand } from "../api";
import { num } from "../format";
import { isLive, MAX_WAYPOINTS, moveItem, nextId, pendingOf, problem, sameRoute, toParams } from "../mission";
import { notify } from "../store";
import type { Command, MissionReport, PlannedWaypoint, ReportedWaypoint, Robot, Simulation } from "../types";
import { ConfirmButton, NumberField, Status, type Tone } from "./ui";

const STATE_TONE: Record<MissionReport["state"], Tone> = {
  RUNNING: "info", PAUSED: "warn", COMPLETED: "good", CANCELLED: "warn", FAILED: "bad",
};
const WAYPOINT_TONE: Record<ReportedWaypoint["status"] | "draft", Tone> = {
  draft: "idle", pending: "idle", active: "info", reached: "good", skipped: "warn", cancelled: "warn", failed: "bad",
};

export interface Planning {
  draft: PlannedWaypoint[];
  edit: PlannedWaypoint[] | null; // new pending queue for the live mission, not yet applied
  replacing: boolean;
}
export const EMPTY_PLAN: Planning = { draft: [], edit: null, replacing: false };

/** Where a click on the map goes: the live queue while a mission runs, otherwise the draft. */
export function addPoint(robot: Robot, plan: Planning, point: { x_m: number; y_m: number },
  area: Simulation["area"]): Planning | null {
  const live = isLive(robot.mission) && !plan.replacing ? robot.mission : null;
  const list = live ? (plan.edit ?? pendingOf(live)) : plan.draft;
  const taken = [...plan.draft, ...(plan.edit ?? []), ...(robot.mission?.waypoints ?? [])].map((w) => w.waypoint_id);
  const waypoint = { waypoint_id: nextId(robot.id, taken), ...point, speed_mps: null };
  const error = problem(waypoint, area, robot.max_speed_mps);
  const total = (live ? live.waypoints.filter((w) => w.status !== "pending").length : 0) + list.length;
  if (error || total >= MAX_WAYPOINTS) {
    notify(error ? `Waypoint not added: ${error}.` : `A mission holds at most ${MAX_WAYPOINTS} waypoints.`);
    return null;
  }
  return live ? { ...plan, edit: [...list, waypoint] } : { ...plan, draft: [...list, waypoint] };
}

export function WaypointPanel(props: {
  robot: Robot; area: Simulation["area"]; commands: Command[]; disabled: boolean;
  plan: Planning; setPlan: (plan: Planning) => void; selected: string | null; setSelected: (id: string | null) => void;
}) {
  const { robot, plan, setPlan } = props;
  const mission = robot.mission;
  const live = isLive(mission) && !plan.replacing ? mission : null;
  const off = props.disabled || robot.power !== "on";
  const [sent, setSent] = useState<{ id: string; plan?: string } | null>(null);
  const [typed, setTyped] = useState<{ x: number | null; y: number | null }>({ x: null, y: null });

  // A command's result comes from the robot's acknowledgement, a moment later.
  const outcome = sent && props.commands.find((c) => c.id === sent.id);
  useEffect(() => {
    if (!sent || !outcome) return;
    if (outcome.status === "rejected" || outcome.status === "failed") {
      notify(`${robot.name} refused ${outcome.name}: ${outcome.detail}`);
      setSent(null);
    } else if (outcome.status === "completed") {
      if (sent.plan) setPlan({ ...plan, draft: [], replacing: false });
      if (outcome.name === "MISSION_UPDATE") setPlan({ ...plan, edit: null });
      setSent(null);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [outcome?.status]);

  const send = async (name: string, params: object, planId?: string) => {
    const command = await sendCommand(robot.id, name, params);
    if (command && command.status !== "rejected") setSent({ id: command.id, plan: planId });
  };
  const planId = mission?.plan_id ?? "";

  const start = () => {
    const id = crypto.randomUUID();
    send("MISSION_START", { plan_id: id, waypoints: toParams(plan.draft), replace: isLive(mission) }, id);
  };

  // The list being edited, and how to write it back.
  const queue = live ? (plan.edit ?? pendingOf(live)) : plan.draft;
  const setQueue = (points: PlannedWaypoint[]) =>
    setPlan(live ? { ...plan, edit: sameRoute(points, pendingOf(live)) ? null : points } : { ...plan, draft: points });
  const chosen = queue.find((w) => w.waypoint_id === props.selected) ?? null;
  const fixed = live ? live.waypoints.filter((w) => w.status !== "pending" && w.status !== "cancelled") : [];

  return (
    <div className="waypoints" data-testid="waypoint-panel">
      {live ? (
        <LiveStatus mission={live} />
      ) : (
        <>
          {plan.replacing && (
            <p className="callout warn">
              Planning a replacement route. Starting it cancels the running mission.{" "}
              <button type="button" className="link" onClick={() => setPlan({ ...plan, replacing: false, draft: [] })}>Back</button>
            </p>
          )}
          {mission && !isLive(mission) && (
            <div className="finished" data-testid="finished-mission">
              <Status tone={STATE_TONE[mission.state]}>Last mission {mission.state.toLowerCase()}</Status>
              <span>{mission.progress.reached} of {mission.progress.total} reached, {num(mission.distance_m)} m
                {mission.reason ? `, ${mission.reason}` : ""}</span>
              <button disabled={off} onClick={() => send("MISSION_CLEAR", { plan_id: planId })}>Clear completed mission</button>
            </div>
          )}
          <p className="hint">Click inside the area to add waypoints, or type them. Nothing moves until you start.</p>
          <form className="add-waypoint" onSubmit={(e) => {
            e.preventDefault();
            if (typed.x === null || typed.y === null) return notify("Type both X and Y.");
            const next = addPoint(robot, plan, { x_m: typed.x, y_m: typed.y }, props.area);
            if (next) { setPlan(next); setTyped({ x: null, y: null }); }
          }}>
            <NumberField label="X" unit="m" step={0.1} value={typed.x} onChange={(x) => setTyped({ ...typed, x })} optional />
            <NumberField label="Y" unit="m" step={0.1} value={typed.y} onChange={(y) => setTyped({ ...typed, y })} optional />
            <button>Add waypoint</button>
          </form>
        </>
      )}

      <WaypointTable fixed={fixed} queue={queue} selected={props.selected} onSelect={props.setSelected}
        editable={!off} onChange={setQueue} live={Boolean(live)} />

      {chosen && (
        <div className="edit-waypoint" data-testid="waypoint-editor">
          <b>{chosen.waypoint_id}</b>
          <NumberField label="X" unit="m" step={0.1} value={chosen.x_m}
            onChange={(x) => x !== null && update(chosen, { x_m: x })} />
          <NumberField label="Y" unit="m" step={0.1} value={chosen.y_m}
            onChange={(y) => y !== null && update(chosen, { y_m: y })} />
          <NumberField label="Speed" unit="m/s" step={0.05} value={chosen.speed_mps} optional
            onChange={(s) => update(chosen, { speed_mps: s })} />
        </div>
      )}

      {live ? (
        <>
          {plan.edit && (
            <div className="row apply">
              <button className="primary" disabled={off} onClick={() => send("MISSION_UPDATE", { plan_id: planId, pending: toParams(plan.edit!) })}>
                Apply queue changes
              </button>
              <button onClick={() => setPlan({ ...plan, edit: null })}>Discard</button>
              <span className="hint">The active waypoint is kept.</span>
            </div>
          )}
          <div className="row mission-actions">
            {live.state === "RUNNING"
              ? <button disabled={off} onClick={() => send("MISSION_PAUSE", { plan_id: planId })}>Pause mission</button>
              : <button className="primary" disabled={off} onClick={() => send("MISSION_RESUME", { plan_id: planId })}>Resume mission</button>}
            <ConfirmButton label={`Skip ${live.active_waypoint_id ?? ""}`} confirm="Confirm skip" disabled={off || !live.active_waypoint_id}
              onConfirm={() => send("MISSION_SKIP", { plan_id: planId, waypoint_id: live.active_waypoint_id })} />
            <ConfirmButton label="Cancel mission" confirm="Confirm cancel" className="danger" disabled={off}
              onConfirm={() => send("MISSION_CANCEL", { plan_id: planId })} />
            <button onClick={() => setPlan({ ...plan, replacing: true, edit: null })}>Replace route…</button>
          </div>
        </>
      ) : (
        <div className="row mission-actions">
          {plan.replacing
            ? <ConfirmButton label="Replace running mission" confirm="Confirm: cancel current mission" className="primary"
                disabled={off || !plan.draft.length} onConfirm={start} />
            : <button className="primary" disabled={off || !plan.draft.length} onClick={start}>
                Start mission ({plan.draft.length})
              </button>}
          <button disabled={!plan.draft.length} onClick={() => { setPlan({ ...plan, draft: [] }); props.setSelected(null); }}>
            Clear draft
          </button>
        </div>
      )}
    </div>
  );

  function update(point: PlannedWaypoint, change: Partial<PlannedWaypoint>) {
    const next = { ...point, ...change };
    const error = problem(next, props.area, robot.max_speed_mps);
    if (error) return notify(`${point.waypoint_id} not changed: ${error}.`);
    setQueue(queue.map((w) => (w.waypoint_id === point.waypoint_id ? next : w)));
  }
}

function LiveStatus({ mission }: { mission: MissionReport }) {
  const { progress } = mission;
  const index = mission.waypoints.filter((w) => ["reached", "skipped", "failed"].includes(w.status)).length + 1;
  return (
    <div className="mission-status" data-testid="mission-status" data-state={mission.state}>
      <Status tone={STATE_TONE[mission.state]}>Mission {mission.state.toLowerCase()}</Status>
      <span>Waypoint <b>{Math.min(index, progress.total)}</b> of {progress.total}
        {mission.active_waypoint_id && <> ({mission.active_waypoint_id})</>}</span>
      <div className="meter" aria-label="Mission progress"><i style={{ width: `${(100 * progress.done) / Math.max(1, progress.total)}%` }} /></div>
      <small>{progress.reached} reached, {progress.remaining} remaining, {num(mission.distance_m)} m driven
        {mission.reason ? `. ${mission.reason}` : ""}</small>
    </div>
  );
}

function WaypointTable(props: {
  fixed: ReportedWaypoint[]; queue: PlannedWaypoint[]; live: boolean; editable: boolean;
  selected: string | null; onSelect: (id: string | null) => void; onChange: (points: PlannedWaypoint[]) => void;
}) {
  const dragged = useRef<number | null>(null);
  const { fixed, queue } = props;
  if (!fixed.length && !queue.length) return <p className="empty">No waypoints yet.</p>;
  const rows: { w: PlannedWaypoint; status: ReportedWaypoint["status"] | "draft"; queued: number | null }[] = [
    ...fixed.map((w) => ({ w, status: w.status, queued: null })),
    ...queue.map((w, i) => ({ w, status: (props.live ? "pending" : "draft") as "pending" | "draft", queued: i })),
  ];
  return (
    <table className="waypoint-table" data-testid="waypoint-table">
      <thead><tr><th>#</th><th>ID</th><th>X</th><th>Y</th><th>Speed</th><th>Status</th><th><span className="sr">Actions</span></th></tr></thead>
      <tbody>
        {rows.map(({ w, status, queued }, i) => (
          <tr key={w.waypoint_id} data-testid={`row-${w.waypoint_id}`} aria-selected={props.selected === w.waypoint_id}
            draggable={queued !== null && props.editable}
            onDragStart={() => { dragged.current = queued; }}
            onDragOver={(e) => { if (queued !== null && dragged.current !== null) e.preventDefault(); }}
            onDrop={() => {
              if (queued !== null && dragged.current !== null) props.onChange(moveItem(queue, dragged.current, queued));
              dragged.current = null;
            }}
            onClick={() => props.onSelect(queued === null ? null : w.waypoint_id)}>
            <td>{i + 1}</td>
            <td><b>{w.waypoint_id}</b></td>
            <td>{num(w.x_m)}</td>
            <td>{num(w.y_m)}</td>
            <td>{w.speed_mps === null ? "auto" : num(w.speed_mps)}</td>
            <td><Status tone={WAYPOINT_TONE[status]}>{status}</Status></td>
            <td className="row-actions">
              {queued !== null && (
                <>
                  <button aria-label={`Move ${w.waypoint_id} up`} disabled={!props.editable || queued === 0}
                    onClick={(e) => { e.stopPropagation(); props.onChange(moveItem(queue, queued, queued - 1)); }}>↑</button>
                  <button aria-label={`Move ${w.waypoint_id} down`} disabled={!props.editable || queued === queue.length - 1}
                    onClick={(e) => { e.stopPropagation(); props.onChange(moveItem(queue, queued, queued + 1)); }}>↓</button>
                  <button aria-label={`Delete ${w.waypoint_id}`} disabled={!props.editable}
                    onClick={(e) => {
                      e.stopPropagation();
                      props.onChange(queue.filter((q) => q.waypoint_id !== w.waypoint_id));
                      if (props.selected === w.waypoint_id) props.onSelect(null);
                    }}>✕</button>
                </>
              )}
            </td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}
