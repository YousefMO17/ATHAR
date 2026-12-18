import { call } from "../api";
import type { PageProps } from "../App";
import { Panel, Status } from "../components/ui";
import { localTime, num } from "../format";
import type { LinkStats } from "../types";

const COLORS: Record<string, string> = { "GS→R01": "#3f7cf0", "GS→R02": "#17ab9a", "R01→R02": "#e0a43a" };
const ms = (v: number | null) => (v === null ? "—" : `${num(v, 1)} ms`);

/** Measured link behaviour. Everything shown was measured; what was not is shown as "—". */
export function Network({ state, connected }: PageProps) {
  const net = state.network;
  const m = net.monitor;
  const mqtt = net.active === "mqtt";
  const latest = m.throughput.at(-1);
  return (
    <div className="page network">
      {!mqtt && <p className="banner bad" role="alert">Network monitoring needs the MQTT transport; local IPC is not a network.</p>}
      <Panel title="Link probes" className="wide"
        note="A probe is a ping between two identities through the broker, measured by the sender's own clock (application round trip). An unanswered probe has no time; it is counted, never estimated. One-way latency is not measured, because the clocks are not synchronised."
        actions={
          <div className="row">
            <Status tone={m.probing ? "good" : "idle"}>{m.probing ? `Probing every ${m.period_s} s` : "Probing off"}</Status>
            <button disabled={!connected || !mqtt} onClick={() => call("PUT", "/network/probing", { enabled: !m.probing, period_s: 1 })}>
              {m.probing ? "Stop probing" : "Start probing"}
            </button>
          </div>}>
        <table data-testid="link-stats">
          <thead><tr><th>Link</th><th>Probes</th><th>Answered</th><th>Unanswered</th><th>Last</th><th>Min</th><th>Avg</th><th>95th pct</th><th>Max</th><th>Jitter</th></tr></thead>
          <tbody>{m.links.map((l) => (
            <tr key={l.link} data-testid={`link-${l.link}`}>
              <th scope="row"><i className="swatch" style={{ background: COLORS[l.link] }} />{l.link}
                {l.not_applicable && <small className="suspended"> probes suspended: {l.not_applicable}</small>}</th>
              <td>{l.probes}</td><td>{l.answered}</td>
              <td>{l.unanswered_pct === null ? "—" : `${l.unanswered} (${num(l.unanswered_pct, 1)} %)`}</td>
              <td>{ms(l.last_ms)}</td><td>{ms(l.min_ms)}</td><td>{ms(l.avg_ms)}</td><td>{ms(l.p95_ms)}</td><td>{ms(l.max_ms)}</td><td>{ms(l.jitter_ms)}</td>
            </tr>))}</tbody>
        </table>
        <RttChart links={m.links} period={m.period_s} />
      </Panel>
      <Panel title="Throughput received by the ground station" note="Messages and bytes per second that the GS client received from each robot, sampled every second.">
        <table>
          <thead><tr><th>Robot</th><th>Messages/s</th><th>Bytes/s</th></tr></thead>
          <tbody>{(["R01", "R02"] as const).map((r) => (
            <tr key={r}><th scope="row">{r}</th>
              <td>{latest ? num(latest[r].messages_per_s, 1) : "—"}</td><td>{latest ? num(latest[r].bytes_per_s, 0) : "—"}</td></tr>))}</tbody>
        </table>
      </Panel>
      <Panel title="Link health" note="From each client's own counters.">
        <table>
          <thead><tr><th>Client</th><th>Connected</th><th>Reconnects</th><th>Refused while offline</th><th>Late commands</th><th>Faults</th></tr></thead>
          <tbody>{state.robots.map((r) => {
            const t = r.transport?.robot;
            const f = m.faults[r.id];
            return (
              <tr key={r.id}><th scope="row">{r.id}</th>
                <td>{t ? (r.expected_off && !t.connected ? <Status tone="idle">Off, docked (expected)</Status>
                  : <Status tone={t.connected ? "good" : "bad"}>{t.connected ? "Yes" : "No"}</Status>) : "—"}</td>
                <td>{t?.reconnects ?? "—"}</td><td>{t?.dropped ?? "—"}</td><td>{net.late_commands[r.id]}</td>
                <td>{f?.active ? <Status tone="warn">Injected</Status> : "None"}</td></tr>);
          })}</tbody>
        </table>
      </Panel>
    </div>
  );
}

/** Round-trip time per probe; an unanswered probe breaks the line instead of drawing a value. */
function RttChart({ links, period }: { links: LinkStats[]; period: number }) {
  const W = 900, H = 170, P = 34;
  const values = links.flatMap((l) => l.series.map(([, v]) => v)).filter((v): v is number => v !== null);
  const times = links.flatMap((l) => l.series.map(([t]) => Date.parse(t)));
  if (values.length === 0) return <p className="empty">No answered probes yet.</p>;
  const t0 = Math.min(...times), t1 = Math.max(...times, t0 + 1);
  const top = Math.max(...values) * 1.1;
  const x = (t: number) => P + ((t - t0) / (t1 - t0)) * (W - P - 8);
  const y = (v: number) => H - 20 - (v / top) * (H - 30);
  return (
    <figure className="rtt-chart">
      <svg viewBox={`0 0 ${W} ${H}`} role="img" aria-label="Round-trip time per probe">
        {[0, 0.5, 1].map((f) => (
          <g key={f}><line x1={P} x2={W - 8} y1={y(top * f)} y2={y(top * f)} className="grid" />
            <text x={P - 4} y={y(top * f) + 4} textAnchor="end">{Math.round(top * f)}</text></g>))}
        <text x={P} y={H - 4}>{localTime(new Date(t0).toISOString())}</text>
        <text x={W - 8} y={H - 4} textAnchor="end">{localTime(new Date(t1).toISOString())} · ms</text>
        {links.map((l) => {
          const parts: string[] = [];
          let open = false, last = 0;
          for (const [t, v] of l.series) {
            const at = Date.parse(t);
            if (v === null) { open = false; continue; }
            // A silence longer than three probe periods is a gap, not a straight line.
            if (open && at - last > 3000 * period) open = false;
            parts.push(`${open ? "L" : "M"}${x(at).toFixed(1)},${y(v).toFixed(1)}`);
            open = true; last = at;
          }
          return <path key={l.link} d={parts.join("")} stroke={COLORS[l.link]} />;
        })}
      </svg>
      <figcaption>{links.map((l) => <span key={l.link}><i className="swatch" style={{ background: COLORS[l.link] }} />{l.link}</span>)}</figcaption>
    </figure>
  );
}
