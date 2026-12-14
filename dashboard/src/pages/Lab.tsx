import { useEffect, useState } from "react";
import { call, get, post } from "../api";
import type { PageProps } from "../App";
import { SimControls } from "../components/SimControls";
import { ConfirmButton, NumberField, Panel, Status } from "../components/ui";
import { degrees, describeParams, NAME, num } from "../format";
import { ROBOT_IDS, type Overrides, type Robot, type RobotId, type RobotSetup, type Scenario, type SimConfig } from "../types";

export function Lab({ state, connected }: PageProps) {
  const [scenarios, setScenarios] = useState<Scenario[]>([]);
  const [chosen, setChosen] = useState(state.experiment.scenario_id);
  const [draft, setDraft] = useState<SimConfig | null>(null);
  const [saveAs, setSaveAs] = useState("");

  const load = () => get<Scenario[]>("/scenarios").then((list) => list && setScenarios(list));
  useEffect(() => { load(); }, []);

  const scenario = scenarios.find((s) => s.id === chosen) ?? scenarios[0];
  const config = draft ?? scenario?.config;
  const choose = (id: string) => { setChosen(id); setDraft(null); };
  const edit = (change: Partial<SimConfig>) => setDraft({ ...config, ...change });
  const editRobot = (id: RobotId, change: Partial<RobotSetup>) =>
    edit({ robots: { ...config.robots, [id]: { ...config.robots[id], ...change } } });

  return (
    <div className="page lab">
      <div className="run-strip">
        <div>
          <b>{state.experiment.title}</b>
          <small>{state.experiment.id}, {state.experiment.interventions} operator actions</small>
        </div>
        <SimControls sim={state.simulation} disabled={!connected} />
      </div>

      <Panel title="Scenarios" className="scenarios">
        <ul>
          {scenarios.map((s) => (
            <li key={s.id}>
              <button aria-pressed={s.id === scenario?.id} onClick={() => choose(s.id)}>
                <b>{s.title}</b>
                <span>{s.description || "Saved configuration"}</span>
                {s.id === state.experiment.scenario_id && <Status tone="info">Loaded</Status>}
              </button>
            </li>
          ))}
        </ul>
      </Panel>

      {config && (
        <Panel title="Initial configuration" className="setup"
          note="Applied once, when a new experiment starts. Numbers are simulator settings, not hardware specifications."
          actions={<button disabled={!draft} onClick={() => setDraft(null)}>Restore defaults</button>}>
          <table className="setup-table">
            <thead><tr><th scope="col">Robot</th><th scope="col">Start X (m)</th><th scope="col">Start Y (m)</th><th scope="col">Heading (°)</th><th scope="col">Target speed (m/s)</th><th scope="col">Battery (%)</th><th scope="col">Powered</th></tr></thead>
            <tbody>
              {ROBOT_IDS.map((id) => {
                const r = config.robots[id];
                const cell = (key: "x_m" | "y_m" | "heading_deg" | "target_speed_mps" | "battery_pct", label: string, step: number) => (
                  <td><NumberField key={`${scenario.id}-${key}`} label={`${NAME[id]} ${label}`} step={step} value={r[key]}
                    onChange={(v) => v !== null && editRobot(id, { [key]: v })} /></td>
                );
                return (
                  <tr key={id}>
                    <th scope="row"><span className={`tag ${id}`}>{NAME[id]}</span></th>
                    {cell("x_m", "start X", 0.5)}{cell("y_m", "start Y", 0.5)}{cell("heading_deg", "heading", 15)}
                    {cell("target_speed_mps", "target speed", 0.1)}{cell("battery_pct", "battery", 5)}
                    <td><input type="checkbox" aria-label={`${NAME[id]} powered at start`} checked={r.powered}
                      onChange={(e) => editRobot(id, { powered: e.target.checked })} /></td>
                  </tr>
                );
              })}
            </tbody>
          </table>
          <div className="row">
            <NumberField label="Seed" step={1} value={config.seed} onChange={(v) => v !== null && edit({ seed: v })} />
            <NumberField label="Duration, empty for unlimited" unit="s" step={5} optional value={config.duration_s} onChange={(v) => edit({ duration_s: v })} />
            <NumberField label="Position noise" unit="m" step={0.01} value={config.position_noise_m} onChange={(v) => v !== null && edit({ position_noise_m: v })} />
          </div>
          {config.script.length > 0 && (
            <details className="script" open>
              <summary>{config.script.length} scripted commands</summary>
              <ol>
                {config.script.map((s, i) => (
                  <li key={i}><time>{s.at_s} s</time> <span className={`tag ${s.robot}`}>{NAME[s.robot]}</span> {s.command} {describeParams(s.params)}</li>
                ))}
              </ol>
            </details>
          )}
          <div className="row end">
            <button className="primary" disabled={!connected}
              onClick={() => post("/experiment", { scenario_id: scenario.id, ...(draft && { config: draft }) })}>
              Start new experiment
            </button>
            <label className="field"><span>Save as</span>
              <input value={saveAs} maxLength={60} placeholder="Scenario name" onChange={(e) => setSaveAs(e.target.value)} /></label>
            <button disabled={!saveAs.trim()} onClick={async () => {
              const saved = await post<Scenario>("/scenarios", { title: saveAs.trim(), config });
              if (saved) { setSaveAs(""); await load(); choose(saved.id); }
            }}>Save scenario</button>
            {!scenario.builtin && (
              <ConfirmButton label="Delete" confirm="Delete this scenario" onConfirm={async () => {
                await call("DELETE", `/scenarios/${scenario.id}`); choose("stationary"); load();
              }} />
            )}
          </div>
        </Panel>
      )}

      <Panel title="Live sensor faults" className="faults"
        note="Changes what a virtual sensor reports while the simulation runs. The simulated truth is not changed.">
        {state.robots.map((robot) => <FaultForm key={robot.id} robot={robot} disabled={!connected} />)}
      </Panel>

      <Panel title="Finished runs" className="history"
        note="Two runs with the same configuration, seed and no operator actions give the same fingerprints.">
        {state.history.length === 0 ? <p className="empty">A run appears here when it finishes or is reset.</p> : (
          <table>
            <thead><tr><th>Experiment</th><th>Scenario</th><th>Seed</th><th>Time</th><th>Actions</th><th>Jaafar result</th><th>Sfaroot result</th></tr></thead>
            <tbody>
              {state.history.map((h) => (
                <tr key={h.experiment_id}>
                  <td>{h.experiment_id}</td><td>{h.title}</td><td>{h.seed}</td><td>{num(h.sim_time_s, 1)} s</td>
                  <td>{h.interventions}</td><td><code>{h.fingerprints.R01 ?? "—"}</code></td><td><code>{h.fingerprints.R02 ?? "—"}</code></td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </Panel>
    </div>
  );
}

function FaultForm({ robot, disabled }: { robot: Robot; disabled: boolean }) {
  const [battery, setBattery] = useState<number | null>(robot.overrides.battery_soc_pct ?? null);
  const [heading, setHeading] = useState<number | null>(
    robot.overrides.heading_bias_rad === undefined ? null : Math.round(degrees(robot.overrides.heading_bias_rad)));
  const [x, setX] = useState<number | null>(robot.overrides.position_bias_x_m ?? null);
  const [y, setY] = useState<number | null>(robot.overrides.position_bias_y_m ?? null);
  const active = Object.keys(robot.overrides).length > 0;
  const send = (body: Overrides) => post(`/robots/${robot.id}/overrides`, body);
  const given = (v: number | null) => v ?? undefined;
  return (
    <form className="fault" aria-label={`${robot.name} sensor faults`} onSubmit={(e) => {
      e.preventDefault();
      send({
        battery_soc_pct: given(battery), position_bias_x_m: given(x), position_bias_y_m: given(y),
        heading_bias_rad: heading === null ? undefined : (heading * Math.PI) / 180,
      });
    }}>
      <span className={`tag ${robot.id}`}>{robot.name}</span>
      <NumberField label="Battery reads" unit="%" min={0} max={100} optional value={battery} onChange={setBattery} />
      <NumberField label="Heading error" unit="°" min={-180} max={180} optional value={heading} onChange={setHeading} />
      <NumberField label="X error" unit="m" min={-50} max={50} optional value={x} onChange={setX} />
      <NumberField label="Y error" unit="m" min={-50} max={50} optional value={y} onChange={setY} />
      <button disabled={disabled || [battery, heading, x, y].every((v) => v === null)}>Apply fault</button>
      <button type="button" disabled={disabled || !active}
        onClick={() => { setBattery(null); setHeading(null); setX(null); setY(null); send({}); }}>Restore sensors</button>
      <Status tone={active ? "warn" : "idle"}>{active ? "Fault active" : "Sensors normal"}</Status>
    </form>
  );
}
