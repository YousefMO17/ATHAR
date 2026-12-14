import { useState } from "react";
import type { PageProps } from "../App";
import { Chart } from "../components/Chart";
import { Panel, Status, Value } from "../components/ui";
import { age, degrees, NAME, num } from "../format";
import { ROBOT_IDS, type RobotId, type Sample } from "../types";

const RANGES: [string, number][] = [["30 s", 30], ["1 min", 60], ["5 min", 300], ["All", Infinity]];

/** Rows where the robot's operational state or movement differs from the sample before it. */
export function changes(samples: Sample[]) {
  return samples.filter((s, i) => i === 0 || s.state !== samples[i - 1].state || s.movement !== samples[i - 1].movement);
}

export function Telemetry({ state, samples }: PageProps) {
  const [shown, setShown] = useState<RobotId[]>(ROBOT_IDS);
  const [range, setRange] = useState(60);
  const [frozen, setFrozen] = useState<PageProps["samples"] | null>(null);
  const [clearedAt, setClearedAt] = useState(0);

  const source = frozen ?? samples;
  const now = Math.max(0, ...ROBOT_IDS.map((id) => source[id].at(-1)?.t ?? 0));
  const visible = Object.fromEntries(ROBOT_IDS.map((id) =>
    [id, source[id].filter((s) => s.t >= now - range && s.i > clearedAt)])) as PageProps["samples"];
  const common = { robots: shown, samples: visible };
  const toggle = (id: RobotId) => setShown((list) => {
    const next = ROBOT_IDS.filter((r) => (r === id ? !list.includes(r) : list.includes(r)));
    return next.length ? next : list;
  });
  const rows = shown.flatMap((id) => changes(visible[id])).sort((a, b) => b.t - a.t).slice(0, 12);

  return (
    <div className="page telemetry">
      <div className="filters">
        <div className="segmented" role="group" aria-label="Robots">
          {ROBOT_IDS.map((id) => (
            <button key={id} className={id} aria-pressed={shown.includes(id)} onClick={() => toggle(id)}>{NAME[id]}</button>
          ))}
        </div>
        <div className="segmented" role="group" aria-label="Time range">
          {RANGES.map(([label, seconds]) => (
            <button key={label} aria-pressed={range === seconds} onClick={() => setRange(seconds)}>{label}</button>
          ))}
        </div>
        <button aria-pressed={frozen !== null} onClick={() => setFrozen(frozen ? null : samples)}>
          {frozen ? "Resume charts" : "Pause charts"}
        </button>
        <button onClick={() => setClearedAt(Math.max(0, ...ROBOT_IDS.map((id) => samples[id].at(-1)?.i ?? 0)))}>Clear charts</button>
        {frozen && <span className="hint">Charts are paused. The simulation is not affected.</span>}
        <span className="legend"><i className="R01" /> Jaafar, solid <i className="R02" /> Sfaroot, dashed</span>
      </div>

      <div className="charts">
        <Chart title="Battery" unit="%" digits={1} min={0} max={100} pick={(s) => s.soc_pct} {...common} />
        <Chart title="Speed" unit="m/s" pick={(s) => s.linear_mps} {...common} />
        <Chart title="Distance travelled" unit="m" min={0} pick={(s) => s.distance_m} {...common} />
        <Chart title="X position" unit="m" pick={(s) => s.x_m} {...common} />
        <Chart title="Y position" unit="m" pick={(s) => s.y_m} {...common} />
        <Chart title="Heading" unit="°" digits={0} min={-180} max={180} pick={(s) => degrees(s.yaw_rad)} {...common} />
      </div>

      <Panel title="Stream health" className="streams">
        {state.robots.filter((r) => shown.includes(r.id)).map((r) => (
          <dl className="values" key={r.id}>
            <Value label="Robot"><span className={`tag ${r.id}`}>{r.name}</span></Value>
            <Value label="Heartbeat">
              <Status tone={r.data === "fresh" ? "good" : r.data === "off" ? "idle" : "bad"}>{r.data === "off" ? "off" : age(r.heartbeat_age_s)}</Status>
            </Value>
            <Value label="Last pose sequence">{r.seq ?? "—"}</Value>
            <Value label="Samples kept">{r.samples}</Value>
            <Value label="Messages received">{r.received}</Value>
            <Value label="Sequence gaps">{r.missed_seq}</Value>
          </dl>
        ))}
      </Panel>
      <Panel title="State changes" className="changes">
        <table>
          <thead><tr><th>Time</th><th>Robot</th><th>State</th><th>Movement</th><th>X, Y (m)</th></tr></thead>
          <tbody>
            {rows.map((s) => (
              <tr key={`${s.robot_id}${s.i}`}>
                <td>{num(s.t)} s</td><td><span className={`tag ${s.robot_id}`}>{NAME[s.robot_id]}</span></td>
                <td>{s.state}</td><td>{s.movement}</td><td>{num(s.x_m)}, {num(s.y_m)}</td>
              </tr>
            ))}
          </tbody>
        </table>
        {!rows.length && <p className="empty">No telemetry in this range.</p>}
      </Panel>
    </div>
  );
}
