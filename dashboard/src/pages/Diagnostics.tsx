import { get, post } from "../api";
import type { PageProps } from "../App";
import { ConfirmButton, EventList, Panel, Status, Value, type Tone } from "../components/ui";
import { age, problems, RUN_STATE } from "../format";
import { notify } from "../store";

export function Diagnostics({ state, connected }: PageProps) {
  const found = problems(state, connected);
  const { diagnostics: d, simulation: sim } = state;
  const rows: [string, Tone, string, string][] = [
    ["ATHAR Core", connected ? "good" : "bad", connected ? "Running" : "Not reachable", `Version ${state.version}, up ${Math.round(state.uptime_s)} s`],
    ["Dashboard connection", connected ? "good" : "bad", connected ? "Connected" : "Disconnected", "WebSocket on this computer"],
    ["Simulation scheduler", d.scheduler === "running" ? "good" : "bad", d.scheduler, `${RUN_STATE[sim.state]}, step ${sim.tick}, ${sim.dt_s} s per step`],
    ...state.robots.map((r): [string, Tone, string, string] => [
      `${r.name} process`, r.process.status === "running" ? "good" : "bad", r.process.status,
      r.process.error ?? `PID ${r.process.pid}, robot powered ${r.power}, ${r.process.restarts} restarts`]),
    ...state.robots.map((r): [string, Tone, string, string] => [
      `${r.name} link (${d.transport === "mqtt" ? "MQTT" : "IPC"})`, r.transport?.robot?.connected ? "good" : r.expected_off ? "idle" : "bad",
      r.transport?.robot?.connected ? "Connected" : r.expected_off ? "Off: docked in Jaafar (expected)" : "Not connected",
      r.transport ? `${d.transport}: Core received ${r.transport.core.received}, sent ${r.transport.core.sent}; ${d.transport === "mqtt" ? `robot publishes refused while offline ${r.transport.robot?.dropped ?? 0}, reconnects ${r.transport.robot?.reconnects ?? 0}` : `dropped from full queues ${r.transport.core.dropped + (r.transport.robot?.dropped ?? 0)}`}` : "No link"]),
    ["MQTT broker", d.transport === "mqtt" ? (state.network.broker?.state === "running" ? "good" : "bad") : state.network.requested === "mqtt" ? "bad" : "idle",
      d.transport === "mqtt" ? state.network.broker?.state ?? "unknown" : state.network.requested === "mqtt" ? "Unavailable" : "Off",
      state.network.broker ? `${state.network.broker.host}:${state.network.broker.port}${state.network.broker.detail ? `, ${state.network.broker.detail}` : ""}` : "Local IPC selected in Settings"],
    ["Recording", state.recording ? "info" : "idle", state.recording ? "Active" : "Off", state.recording?.id ?? "Start it from Recordings"],
  ];

  return (
    <div className="page diagnostics">
      <p className={`banner ${found.length && connected ? "bad" : "good"}`} hidden={!connected}>
        {found.length ? `Needs attention: ${found.join("; ")}.` : "Every required component is running."}
      </p>
      <Panel title="Components">
        <table>
          <thead><tr><th>Component</th><th>Status</th><th>Detail</th></tr></thead>
          <tbody>{rows.map(([name, tone, status, detail]) => (
            <tr key={name}><th scope="row">{name}</th><td><Status tone={connected ? tone : "idle"}>{status}</Status></td><td>{detail}</td></tr>
          ))}</tbody>
        </table>
      </Panel>
      <div className="stack">
        <Panel title="Data checks">
          <dl className="values">
            <Value label="Rejected messages">{d.validation_failures}</Value>
            <Value label="Experiment">{state.experiment.id}</Value>
            {state.robots.map((r) => <Value key={`${r.id}h`} label={`${r.name} heartbeat`}>{age(r.heartbeat_age_s)}</Value>)}
            {state.robots.map((r) => <Value key={`${r.id}t`} label={`${r.name} telemetry`}>{age(r.telemetry_age_s)}</Value>)}
            {state.robots.map((r) => <Value key={`${r.id}s`} label={`${r.name} old-session drops`}>{r.stale_dropped}</Value>)}
          </dl>
        </Panel>
        <Panel title="Runtime controls" note="Restarting replaces one robot process. That robot returns to its initial conditions; the other is not touched.">
          <div className="row">
            {state.robots.map((r) => (
              <ConfirmButton key={r.id} disabled={!connected} label={`Restart ${r.name}`} confirm={`Confirm restart of ${r.name}`}
                onConfirm={() => post(`/robots/${r.id}/restart`)} />
            ))}
            <ConfirmButton className="danger" disabled={!connected} label="Shut down ATHAR" confirm="Confirm: stop everything"
              onConfirm={async () => {
                const health = await get<{ instance_id: string }>("/health");
                if (health && await post("/shutdown", { instance_id: health.instance_id })) {
                  notify("ATHAR is shutting down. You can close this tab; use the desktop shortcut to start again.");
                }
              }} />
          </div>
        </Panel>
        <Panel title="Application errors">
          {d.errors.length ? <EventList events={d.errors} /> : <p className="empty">No errors since start.</p>}
        </Panel>
      </div>
      <Panel title="Event log" className="wide"><EventList events={state.events} limit={30} /></Panel>
    </div>
  );
}
