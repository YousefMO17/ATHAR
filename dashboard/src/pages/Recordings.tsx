import { useEffect, useState } from "react";
import { get, post } from "../api";
import type { PageProps } from "../App";
import { Panel, Status } from "../components/ui";
import { bytes, NAME, num } from "../format";
import { ROBOT_IDS, type Recording } from "../types";

export function Recordings({ state, connected }: PageProps) {
  const [list, setList] = useState<Recording[]>([]);
  const active = state.recording;
  useEffect(() => { get<Recording[]>("/recordings").then((r) => r && setList(r)); }, [active?.id]);

  return (
    <div className="page recordings">
      <Panel title="Record this experiment"
        note="Recording saves a copy of the live data. Stopping it, or losing it, never affects the robots. It ends by itself when a new experiment starts.">
        <div className="row">
          <button className={active ? "" : "primary"} disabled={!connected} onClick={() => post(`/recordings/${active ? "stop" : "start"}`)}>
            {active ? "Stop recording" : "Start recording"}
          </button>
          {active
            ? <Status tone="bad">Recording {active.counts.telemetry ?? 0} telemetry rows, {bytes(active.size_bytes)}</Status>
            : <Status tone="idle">Not recording</Status>}
        </div>
      </Panel>
      <Panel title="Saved recordings" note="Stored in the data/recordings folder, outside Git.">
        {list.length === 0 && <p className="empty">Nothing recorded yet.</p>}
        {list.map((r) => {
          const file = (kind: string, robot?: string) => `/api/recordings/${r.id}/${kind}.csv${robot ? `?robot=${robot}` : ""}`;
          return (
            <article key={r.id} className="recording">
              <div>
                <b>{r.experiment.title}</b>
                <small>{r.experiment.id}, {new Date(r.started_at).toLocaleString("en-GB")}, seed {r.experiment.config.seed}, {bytes(r.id === active?.id ? active.size_bytes : r.size_bytes)}</small>
                <Status tone={r.status === "complete" ? "good" : r.status === "recording" ? "bad" : "warn"}>
                  {r.status}{r.stop_reason ? `, ${r.stop_reason}` : ""}
                </Status>
              </div>
              <ul>
                {ROBOT_IDS.map((id) => {
                  const s = r.robots[id];
                  return (
                    <li key={id}><span className={`tag ${id}`}>{NAME[id]}</span>{" "}
                      {s ? `${s.samples} samples, ${num(s.last_t - s.first_t, 1)} s, ${num(s.last_distance_m - s.first_distance_m)} m, top speed ${num(s.max_speed_mps)} m/s`
                        : r.status === "recording" ? "summary is ready when recording stops" : "no telemetry"}
                    </li>
                  );
                })}
              </ul>
              <div className="exports" aria-label="CSV export">
                <a className="button" href={file("telemetry")} download>Both robots CSV</a>
                <a className="button" href={file("telemetry", "R01")} download>Jaafar CSV</a>
                <a className="button" href={file("telemetry", "R02")} download>Sfaroot CSV</a>
                <a className="button" href={file("events")} download>Events CSV</a>
              </div>
            </article>
          );
        })}
      </Panel>
    </div>
  );
}
