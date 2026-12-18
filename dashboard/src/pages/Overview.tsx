import type { PageProps } from "../App";
import { MissionMap } from "../components/MissionMap";
import { RobotCard } from "../components/RobotCard";
import { SimControls } from "../components/SimControls";
import { CommandList, EventList, Panel } from "../components/ui";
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
