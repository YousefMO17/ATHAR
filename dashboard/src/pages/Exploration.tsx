import { useState } from "react";
import { post, sendCommand } from "../api";
import type { PageProps } from "../App";
import { MissionMap } from "../components/MissionMap";
import { Panel, Status, type Tone } from "../components/ui";
import type { ExplorationLayer, State } from "../types";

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
            revealTruth={reveal} semantic={state.semantic?.entries}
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

      <SemanticPanel state={state} />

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

/** ATH-602: what the robots concluded they saw. Only the operator can confirm a victim. */
function SemanticPanel({ state }: { state: State }) {
  const view = state.semantic;
  if (!view) return null;
  const review = (id: string, verdict: "confirmed" | "rejected" | null) =>
    post(`/semantic/${encodeURIComponent(id)}/review`, { verdict });
  const ev = view.evaluation, cmp = view.comparison;
  const kib = (b: number | null | undefined) => (b == null ? "unavailable" : `${(b / 1024).toFixed(1)} KiB`);
  return (
    <Panel title="Semantic observations" note={<>Fused from both robots' tracks ({view.tracks} tracks; messages received:
      Jaafar {view.received.R01 ?? 0}, Sfaroot {view.received.R02 ?? 0}, {view.replayed} after a link loss). A person is a
      possible person until you review it. Application-level semantic messaging, not physical-layer semantic communication.</>}>
      {view.entries.length === 0 ? <p className="empty">Nothing observed yet.</p> : (
        <table className="table semantic-table" data-testid="semantic-table">
          <thead><tr><th>Entry</th><th>Source</th><th>Status</th><th>Position</th><th>Observed by</th><th>Detections</th><th>Operator review</th></tr></thead>
          <tbody>
            {view.entries.map((e) => (
              <tr key={e.id} data-testid={`semantic-row-${e.id}`}>
                <td><b>{e.label}</b></td>
                <td><span className={`source-badge ${e.source}`} data-testid={`semantic-source-${e.id}`}>{e.source}</span></td><td>{e.status}</td><td>({e.x_m.toFixed(2)}, {e.y_m.toFixed(2)}) m</td>
                <td>{e.observers.join(", ")}</td><td>{e.observations}</td>
                <td>{e.class === "person" ? <>
                  <button onClick={() => review(e.id, "confirmed")} disabled={e.review?.verdict === "confirmed"}>Confirm victim</button>
                  <button onClick={() => review(e.id, "rejected")} disabled={e.review?.verdict === "rejected"}>Reject</button>
                  {e.review && <button onClick={() => review(e.id, null)}>Clear</button>}
                </> : "-"}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      <p data-testid="semantic-comparison">Bytes, measured: semantic messages {kib((cmp.semantic_bytes.R01 ?? 0) + (cmp.semantic_bytes.R02 ?? 0))};
        raw perception stream {kib((cmp.raw_bytes.R01 ?? 0) + (cmp.raw_bytes.R02 ?? 0))}
        {cmp.ratio !== null ? ` (raw is ${cmp.ratio}× larger)` : ""}. <small>{cmp.note}</small></p>
      <p data-testid="semantic-evaluation"><small>Engineer evaluation against the simulator's entities (within {ev.match_radius_m} m):
        {" "}{ev.correct} correct, {ev.wrong_class} wrong class, {ev.false_positives} false positives, {ev.missed} of {ev.entities} missed;
        people found {ev.people_found} of {ev.people}.</small></p>
    </Panel>
  );
}
