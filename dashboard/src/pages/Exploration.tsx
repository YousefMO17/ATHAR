import { useState } from "react";
import { post, sendCommand } from "../api";
import type { PageProps } from "../App";
import { MissionMap } from "../components/MissionMap";
import { Panel, Status, type Tone } from "../components/ui";
import type { ExplorationLayer } from "../types";

const LAYERS = { combined: "Combined", R01: "Jaafar only", R02: "Sfaroot only" } as const;
type LayerId = keyof typeof LAYERS;

const STATE_TONE: Record<string, Tone> = {
  EXPLORING: "good", RETURNING: "info", AT_RENDEZVOUS: "info", WAITING_FOR_SCOUT: "info", PAUSED: "warn",
  COMPLETED: "good", INCOMPLETE: "warn", ABORTED: "bad",
};

const pct = (v: number | null) => (v === null ? "unavailable" : `${v}%`);

/** LOCAL autonomy and simulated exploration (ATH-502). Every number comes from the robots' own maps;
 *  the evaluation compares them with the simulator's ground truth and is never sent to a robot. */
export function Exploration({ state, samples }: PageProps) {
  const [layer, setLayer] = useState<LayerId>("combined");
  const [reveal, setReveal] = useState(false);
  const [deployScout, setDeployScout] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const env = state.environment;
  const view = state.exploration;
  const auto = view?.autonomy ?? null;
  const r01 = state.robots.find((r) => r.id === "R01");
  const mission = r01?.mission;
  const exploring = mission && ["RUNNING", "PAUSED"].includes(mission.state)
    && mission.waypoints.some((w) => w.explore);
  const version = view ? `${view.versions.R01}-${view.versions.R02}` : "0";

  const start = async () => {
    setError(null);
    const r = await post<{ status: string; detail?: string }>("/autonomy/start", { deploy_scout: deployScout });
    if (!r) setError("ATHAR Core refused: see the event log");
  };
  const missionCommand = (name: string) => mission && sendCommand("R01", name, { plan_id: mission.plan_id });

  if (!env) {
    return <div className="page"><Panel title="Exploration">
      <p className="empty">Insert a map in the Map Library first (LOCAL - KNOWN MAP or LOCAL - UNKNOWN ENVIRONMENT).</p>
    </Panel></div>;
  }
  return (
    <div className="page exploration">
      <Panel title="LOCAL autonomy" note={<>
        {env.knowledge === "known" ? "KNOWN MAP: the robots plan on the imported floor plan; their sensors only mark what was seen."
          : "UNKNOWN ENVIRONMENT: the robots start with an empty map; the simulator gives them only range readings."}
        {" "}Simulated exploration and mapping with known poses: not full SLAM, not a physical result.
      </>} actions={<>
        <label className="check"><input type="checkbox" checked={deployScout} onChange={(e) => setDeployScout(e.target.checked)}
          data-testid="deploy-scout" /> Jaafar may deploy Sfaroot</label>
        <button className="primary" data-testid="start-autonomy" disabled={!!exploring || state.simulation.state !== "running"}
          onClick={start}>Start LOCAL autonomy</button>
        <button disabled={mission?.state !== "RUNNING"} onClick={() => missionCommand("MISSION_PAUSE")}>Pause</button>
        <button disabled={mission?.state !== "PAUSED"} onClick={() => missionCommand("MISSION_RESUME")}>Resume</button>
        <button className="danger" disabled={!exploring} onClick={() => missionCommand("MISSION_CANCEL")}>Abort</button>
      </>}>
        {state.simulation.state !== "running" && <p className="note">Run the simulation to start.</p>}
        {error && <p className="error">{error}</p>}
        {auto ? (
          <div className="row" data-testid="autonomy-state">
            <Status tone={STATE_TONE[auto.state] ?? "idle"}>{auto.state}</Status>
            <span>{auto.reason}</span>
          </div>
        ) : <p className="empty">Jaafar has not started LOCAL autonomy in this experiment.</p>}
      </Panel>

      <div className="split">
        <Panel title="Discovered map" note={view?.label} actions={<>
          {(Object.keys(LAYERS) as LayerId[]).map((id) => (
            <button key={id} className={layer === id ? "on" : ""} data-testid={`layer-${id}`} onClick={() => setLayer(id)}>{LAYERS[id]}</button>
          ))}
          <label className="check" title="Engineer evaluation only: never sent to a robot">
            <input type="checkbox" checked={reveal} onChange={(e) => setReveal(e.target.checked)} data-testid="reveal-truth" />
            Reveal ground truth (engineer)
          </label>
        </>}>
          <MissionMap environment={env} robots={state.robots} samples={samples} area={state.simulation.area} sortie={state.sortie}
            revealTruth={reveal}
            discovered={view ? { url: `/api/exploration/${layer}.png?truth=${reveal}&v=${version}`, bounds: view.bounds } : null} />
        </Panel>

        <Panel title="Jaafar's decisions" note="Decided on the robot from its own map: never timer-based.">
          {auto?.rendezvous && (
            <p data-testid="rendezvous">Rendezvous <b>v{auto.rendezvous.version}</b> at ({auto.rendezvous.x_m.toFixed(2)},{" "}
              {auto.rendezvous.y_m.toFixed(2)}) m: {auto.rendezvous.reason}</p>
          )}
          {auto && auto.scout_regions.length > 0 && (
            <p>Regions only Sfaroot fits: {auto.scout_regions.map((r) => `(${r.x_m.toFixed(1)}, ${r.y_m.toFixed(1)}) ${r.size_m} m`).join("; ")}</p>
          )}
          <ol className="decisions" data-testid="decisions">
            {(auto?.decisions ?? []).slice().reverse().map((d, i) => (
              <li key={i}><small>{d.at_s.toFixed(1)} s</small> <b>{d.decision}</b> {d.reason}</li>
            ))}
          </ol>
        </Panel>
      </div>

      <Panel title="Evaluation against the simulator's ground truth" note={view
        ? `Measured from the maps the robots shared. Denominator: ${view.evaluation.reachable_floor_m2} m² of floor reachable by the smaller footprint. Map updates received: Jaafar ${view.evaluation.map_updates.R01}, Sfaroot ${view.evaluation.map_updates.R02}.`
        : undefined}>
        {view && (
          <table className="table" data-testid="evaluation">
            <thead><tr><th>Map</th><th>Covered</th><th>Coverage</th><th>Cell accuracy</th><th>Free marked on a wall</th>
              <th>Wall marked on free floor</th><th>Rooms at least half seen</th><th>Bytes shared</th></tr></thead>
            <tbody>
              {(Object.keys(LAYERS) as LayerId[]).map((id) => {
                const l: ExplorationLayer = view.evaluation.layers[id];
                return <tr key={id}><td>{LAYERS[id]}</td><td>{l.covered_m2} m²</td><td>{pct(l.coverage_pct)}</td>
                  <td>{pct(l.accuracy_pct)}</td><td>{l.free_marked_wrongly}</td><td>{l.occupied_marked_wrongly}</td>
                  <td>{l.rooms_seen_half} / {l.rooms_total}</td>
                  <td>{id === "combined" ? "-" : `${(view.evaluation.map_bytes[id] / 1024).toFixed(1)} KiB`}</td></tr>;
              })}
            </tbody>
          </table>
        )}
      </Panel>
    </div>
  );
}
