import { useEffect, useState } from "react";
import { call, get } from "../api";
import type { PageProps } from "../App";
import { NumberField, Panel, Status } from "../components/ui";
import { notify } from "../store";
import type { Mode, Settings as SettingsData } from "../types";

const NUMBERS: [string, string, string | undefined, number][] = [
  ["area_width_m", "Operating area width", "m", 1],
  ["area_height_m", "Operating area height", "m", 1],
  ["dt_s", "Simulation time step", "s", 0.01],
  ["pose_rate_hz", "Pose telemetry rate", "Hz", 1],
  ["battery_period_s", "Battery telemetry period", "s", 0.5],
  ["default_speed", "Speed at start-up", "x", 0.5],
  ["stale_after_s", "Data is stale after", "s", 0.5],
  ["recording_max_mb", "Recording size limit", "MB", 10],
];

export function Settings({ state, connected }: PageProps) {
  const [modes, setModes] = useState<Mode[]>([]);
  const [settings, setSettings] = useState<SettingsData | null>(null);
  const [draft, setDraft] = useState<SettingsData["preferences"] | null>(null);

  useEffect(() => {
    get<{ modes: Mode[] }>("/modes").then((m) => m && setModes(m.modes));
    get<SettingsData>("/settings").then((s) => { if (s) { setSettings(s); setDraft(s.preferences); } });
  }, []);

  const set = (key: string, value: string | number | boolean) => setDraft({ ...draft!, [key]: value });

  return (
    <div className="page settings">
      <Panel title="Operating mode" className="modes">
        <div className="mode-list">
          {modes.map((mode) => (
            <article key={mode.id} className={mode.available ? "available" : "locked"} data-testid={`mode-${mode.id}`}>
              <h3>{mode.title}</h3>
              <Status tone={mode.available ? "good" : "idle"}>{mode.available ? "Active" : "Not implemented"}</Status>
              <ul>{mode.configurations.map((c) => <li key={c}>{c}</li>)}</ul>
              {mode.requires.length > 0 && (<><p>Needs first:</p><ul className="requires">{mode.requires.map((r) => <li key={r}>{r}</li>)}</ul></>)}
              <button disabled>{mode.available ? "In use" : "Unavailable"}</button>
            </article>
          ))}
        </div>
      </Panel>

      <Panel title="Robot identities" note="One active source per identity. Core refuses a second R01 or R02.">
        <table>
          <thead><tr><th>ID</th><th>Name</th><th>Role</th><th>Source now</th></tr></thead>
          <tbody>{state.robots.map((r) => (
            <tr key={r.id}><td><span className={`tag ${r.id}`}>{r.id}</span></td><td>{r.name}</td><td>{r.role}</td><td>Virtual, local process{state.network.active === "mqtt" ? `, own MQTT client athar-${r.id.toLowerCase()}` : ""}</td></tr>
          ))}</tbody>
        </table>
      </Panel>

      {draft && settings && (
        <Panel title="Preferences" note="Saved on this computer. Area, time step and telemetry rates apply to the next experiment. Changing the transport or mission ID restarts both robot processes.">
          <form className="preferences" onSubmit={async (e) => {
            e.preventDefault();
            if (await call("PUT", "/settings", draft)) notify("Settings saved.");
          }}>
            <label className="field"><span>Robot transport</span>
              <select value={String(draft.transport)} onChange={(e) => set("transport", e.target.value)} aria-label="Robot transport">
                <option value="mqtt">MQTT through ATHAR's broker</option>
                <option value="local-ipc">Local IPC (exactly repeatable)</option>
              </select></label>
            <label className="field"><span>Mission ID</span>
              <input value={String(draft.mission_id)} onChange={(e) => set("mission_id", e.target.value)} /></label>
            {NUMBERS.map(([key, label, unit, step]) => (
              <NumberField key={key} label={label} unit={unit} step={step} value={draft[key] as number}
                onChange={(v) => v !== null && set(key, v)} />
            ))}
            <label className="check"><input type="checkbox" checked={Boolean(draft.auto_record)}
              onChange={(e) => set("auto_record", e.target.checked)} /> Record every new experiment</label>
            <button className="primary" disabled={!connected}>Save settings</button>
          </form>
        </Panel>
      )}

      <Panel title="Connection">
        <div className="preferences">
          <label className="field"><span>Dashboard address</span><input readOnly value={settings ? `${settings.deployment.host}:${settings.deployment.port}` : ""} /></label>
          <label className="field"><span>Robot transport in use</span><input readOnly value={state.network.active === "mqtt" ? "MQTT (ATHAR broker)" : "Local IPC"} /></label>
          <label className="field"><span>MQTT broker</span><input readOnly value={state.network.broker ? `${state.network.broker.host}:${state.network.broker.port}` : "—"} /></label>
        </div>
        <p className="note">ATHAR and its broker listen on this computer only. Broker passwords are generated in the data folder and never sent to the dashboard.</p>
      </Panel>
    </div>
  );
}
