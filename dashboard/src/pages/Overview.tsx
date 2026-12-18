import type { PageProps } from "../App";
import { MissionMap } from "../components/MissionMap";
import { RobotCard } from "../components/RobotCard";
import { SimControls } from "../components/SimControls";
import { CommandList, EventList, Panel, Status, type Tone } from "../components/ui";
import type { State } from "../types";
import { linkStates } from "../format";

export function Overview({ state, samples, connected }: PageProps) {
  return (
    <div className="page overview">
      <div className="run-strip">
        <div>
          <b>{state.experiment.title}</b>
          <small>{state.simulation.duration_s ? `Stops at ${state.simulation.duration_s} s` : "Runs until you stop it"}</small>
        </div>
        <SimControls sim={state.simulation} disabled={!connected} />
        <a className="button" href="#/mission">Drive the robots</a>
        <a className="button" href="#/lab">Change scenario</a>
      </div>
      <OperationSummary state={state} />
      <div className="cards">
        {state.robots.map((robot) => <RobotCard key={robot.id} robot={robot} />)}
      </div>
      <Panel title="Positions" className="mini-map">
        <MissionMap environment={state.environment} robots={state.robots} samples={samples} area={state.simulation.area} links={linkStates(state)} sortie={state.sortie} compact />
      </Panel>
      <Panel title="Recent events"><EventList events={state.events} limit={8} /></Panel>
      <Panel title="Recent commands"><CommandList commands={state.commands} limit={6} /></Panel>
    </div>
  );
}

const AUTONOMY_TONE: Record<string, Tone> = { COMPLETED: "good", INCOMPLETE: "warn", ABORTED: "bad", PAUSED: "warn" };

/** ATH-402: one line per subsystem, each from what ATHAR Core received; links to the detail pages. */
function OperationSummary({ state }: { state: State }) {
  const auto = state.exploration?.autonomy;
  const layers = state.exploration?.evaluation.layers;
  const entries = state.semantic?.entries ?? [];
  const people = entries.filter((e) => e.class === "person" && e.status === "observed");
  const confirmed = people.filter((e) => e.review?.verdict === "confirmed").length;
  const comms = state.comms;
  // a robot that is off sends nothing: its last media report is stale, so it is not shown
  const mode = (r: "R01" | "R02") => state.robots.find((x) => x.id === r)?.power !== "on" ? "off"
    : comms?.profile === "OFF" ? "no media" : comms?.robots[r].edge?.mode ?? "-";
  const sortie = state.sortie?.report?.state;
  return (
    <Panel title="Operation summary" className="summary" note="Simulation. Coverage is the engineer's evaluation against the simulator's ground truth.">
      <dl className="summary-grid" data-testid="operation-summary">
        <div><dt>Environment</dt><dd>{state.environment ? `${state.environment.name} (${state.environment.knowledge})` : "open area"}</dd></div>
        <div><dt>LOCAL autonomy</dt><dd>{auto ? <Status tone={AUTONOMY_TONE[auto.state] ?? "info"}>{auto.state}</Status> : "not started"}
          {" "}<a href="#/exploration">Exploration</a></dd></div>
        <div><dt>Coverage (combined)</dt><dd>{layers?.combined.coverage_pct != null ? `${layers.combined.coverage_pct}%` : "unavailable"}</dd></div>
        <div><dt>Possible persons</dt><dd>{people.length}{confirmed ? `, ${confirmed} confirmed by operator` : ""}</dd></div>
        <div><dt>Scout sortie</dt><dd>{sortie ?? "-"} <a href="#/scout">Scout Operations</a></dd></div>
        <div><dt>Simulated link · media</dt><dd>link {comms?.profile ?? "-"} · Jaafar {mode("R01")}, Sfaroot {mode("R02")}
          {" "}<a href="#/adaptive">Adaptive Comms</a></dd></div>
      </dl>
    </Panel>
  );
}
