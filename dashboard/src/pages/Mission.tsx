import { useState } from "react";
import type { PageProps } from "../App";
import { DrivePanel, GoToForm } from "../components/DrivePanel";
import { MissionMap } from "../components/MissionMap";
import { Battery, RobotStatus } from "../components/RobotCard";
import { SimControls } from "../components/SimControls";
import { CommandList, Panel, Value } from "../components/ui";
import { addPoint, EMPTY_PLAN, WaypointPanel, type Planning } from "../components/WaypointPanel";
import { degrees, linkStates, num } from "../format";
import { isLive } from "../mission";
import type { Point, RobotId } from "../types";

export type NavigationMode = "goto" | "mission";

export function Mission({ state, samples, connected }: PageProps) {
  const [selected, setSelected] = useState<RobotId>("R01");
  const [mode, setMode] = useState<NavigationMode>("goto");
  const [draft, setDraft] = useState<Point | null>(null);
  const [plans, setPlans] = useState<Record<RobotId, Planning>>({ R01: EMPTY_PLAN, R02: EMPTY_PLAN });
  const [waypoint, setWaypoint] = useState<string | null>(null);
  const robot = state.robots.find((r) => r.id === selected)!;
  const sim = state.simulation;
  const plan = plans[selected];
  const setPlan = (next: Planning) => setPlans((all) => ({ ...all, [selected]: next }));
  const liveEdit = isLive(robot.mission) && !plan.replacing;
  const choose = (id: RobotId) => { setSelected(id); setWaypoint(null); };

  return (
    <div className="page mission">
      <section className="panel map-panel" aria-label="Mission environment">
        <header>
          <SimControls sim={sim} disabled={!connected} />
          {sim.state !== "running" && (
            <span className="hint">
              {sim.state === "finished" ? "Experiment finished. Reset to run it again."
                : "Time is not running. Commands are accepted, but robots move only after you press Run."}
            </span>
          )}
        </header>
        <MissionMap environment={state.environment} robots={state.robots} samples={samples} area={sim.area} selected={selected} sortie={state.sortie}
          draft={mode === "goto" ? draft : null} onSelect={choose} links={linkStates(state)}
          plan={mode === "mission"
            ? (liveEdit ? (plan.edit ? { robot: selected, kind: "edit", points: plan.edit } : null)
              : { robot: selected, kind: "draft", points: plan.draft })
            : null}
          selectedWaypoint={mode === "mission" ? waypoint : null} onSelectWaypoint={setWaypoint}
          onPick={(point) => {
            if (mode === "goto") return setDraft(point);
            const next = addPoint(robot, plan, point, sim.area);
            if (next) setPlan(next);
          }} />
      </section>

      <div className="side">
        <section className="panel control" aria-label="Robot control">
          <div className="robot-tabs" role="tablist" aria-label="Robot to control">
            {state.robots.map((r) => (
              <button key={r.id} role="tab" className={r.id} aria-selected={r.id === selected} onClick={() => choose(r.id)}>
                {r.name} <small>{r.id}</small>
              </button>
            ))}
          </div>
          <RobotStatus robot={robot} />
          <Battery robot={robot} />
          <dl className={`values ${robot.data === "fresh" ? "" : "dim"}`} data-testid="selected-values">
            <Value label="Position X, Y" unit="m">{num(robot.pose?.x_m)}, {num(robot.pose?.y_m)}</Value>
            <Value label="Heading" unit="°">{robot.pose ? num(degrees(robot.pose.yaw_rad), 1) : "—"}</Value>
            <Value label="Speed" unit="m/s">{num(robot.linear_mps)}</Value>
            <Value label="State">{robot.state ?? "—"}</Value>
          </dl>
          <DrivePanel key={robot.id} robot={robot} simSpeed={sim.speed} disabled={!connected} />
        </section>

        <section className="panel" aria-label="Navigation">
          <div className="segmented nav-mode" role="radiogroup" aria-label="Navigation mode">
            {([["goto", "Single Go To"], ["mission", "Waypoint mission"]] as const).map(([id, label]) => (
              <button key={id} role="radio" aria-checked={mode === id} onClick={() => setMode(id)}>{label}</button>
            ))}
          </div>
          {mode === "goto" ? (
            <>
              <p className="hint">One target at a time: a new Go To replaces the current one. Click the map or type a point.
                It is refused while a waypoint mission runs.</p>
              <GoToForm robot={robot} disabled={!connected} draft={draft} setDraft={setDraft} />
            </>
          ) : (
            <WaypointPanel key={selected} robot={robot} area={sim.area} commands={state.commands} disabled={!connected}
              plan={plan} setPlan={setPlan} selected={waypoint} setSelected={setWaypoint} />
          )}
        </section>
        <Panel title="Commands"><CommandList commands={state.commands} limit={5} /></Panel>
      </div>
    </div>
  );
}
