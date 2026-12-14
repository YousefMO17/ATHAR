import { useState } from "react";
import type { PageProps } from "../App";
import { DrivePanel } from "../components/DrivePanel";
import { MissionMap } from "../components/MissionMap";
import { Battery, RobotStatus } from "../components/RobotCard";
import { SimControls } from "../components/SimControls";
import { CommandList, Panel, Value } from "../components/ui";
import { degrees, num } from "../format";
import type { Point, RobotId } from "../types";

export function Mission({ state, samples, connected }: PageProps) {
  const [selected, setSelected] = useState<RobotId>("R01");
  const [draft, setDraft] = useState<Point | null>(null);
  const robot = state.robots.find((r) => r.id === selected)!;
  const sim = state.simulation;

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
        <MissionMap robots={state.robots} samples={samples} area={sim.area} selected={selected} draft={draft}
          onSelect={setSelected} onPick={setDraft} />
      </section>

      <div className="side">
        <section className="panel control" aria-label="Robot control">
          <div className="robot-tabs" role="tablist" aria-label="Robot to control">
            {state.robots.map((r) => (
              <button key={r.id} role="tab" className={r.id} aria-selected={r.id === selected} onClick={() => setSelected(r.id)}>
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
          <DrivePanel key={robot.id} robot={robot} simSpeed={sim.speed} disabled={!connected} draft={draft} setDraft={setDraft} />
        </section>
        <Panel title="Commands"><CommandList commands={state.commands} limit={5} /></Panel>
      </div>
    </div>
  );
}
