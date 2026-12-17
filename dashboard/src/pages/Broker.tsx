import { post } from "../api";
import type { PageProps } from "../App";
import { ConfirmButton, Panel, Status, Value, type Tone } from "../components/ui";
import { localTime } from "../format";

const STATE: Record<string, [Tone, string]> = {
  running: ["good", "Running"], stopped: ["warn", "Stopped"], not_installed: ["bad", "Not installed"],
  port_in_use: ["bad", "Port in use"], failed: ["bad", "Failed"],
};

const SYS: [string, string][] = [
  ["version", "Broker version"], ["clients/connected", "Clients connected"],
  ["messages/received", "Messages received"], ["messages/sent", "Messages sent"],
  ["load/messages/received/1min", "Received per minute (1 min avg)"],
  ["retained messages/count", "Retained messages"], ["subscriptions/count", "Subscriptions"],
  ["bytes/received", "Bytes received"], ["bytes/sent", "Bytes sent"],
];

/** ATHAR's own Mosquitto instance. Values come from the broker's $SYS topics or are marked unavailable. */
export function Broker({ state, connected }: PageProps) {
  const net = state.network;
  const broker = net.broker;
  const [tone, label] = STATE[broker?.state ?? "stopped"] ?? ["idle", "Unknown"];
  const mqtt = net.active === "mqtt";
  return (
    <div className="page broker">
      {!mqtt && <p className="banner bad" role="alert">MQTT is {net.requested === "mqtt" ? "unavailable" : "switched off"}; robots use local IPC. {broker?.detail}</p>}
      <Panel title="ATHAR broker" note="Started and stopped by ATHAR. Other brokers on this computer, such as the Mosquitto Windows service on port 1883, are never touched."
        actions={mqtt && (
          <div className="row">
            <button disabled={!connected || broker?.state === "running"} onClick={() => post("/network/broker/start")}>Start</button>
            <ConfirmButton disabled={!connected || broker?.state !== "running"} label="Stop broker"
              confirm="Confirm: robots lose the link" onConfirm={() => post("/network/broker/stop")} />
          </div>)}>
        <dl className="values">
          <Value label="State"><Status tone={tone}>{label}</Status></Value>
          <Value label="Address">{broker ? `${broker.host}:${broker.port}` : "—"}</Value>
          <Value label="Process">{broker?.pid ?? "—"}</Value>
          <Value label="Up for">{broker?.uptime_s === null || broker?.uptime_s === undefined ? "—" : `${Math.round(broker.uptime_s)} s`}</Value>
        </dl>
        <p className="note">Authentication: a password per client; anonymous clients are refused. Encryption: none, because
          the broker listens on loopback only. TLS is required before any LAN use.</p>
        {broker?.detail && <p className="note">{broker.detail}</p>}
      </Panel>

      <Panel title="Clients" note="Each identity has its own client, credentials and access list. Presence is a retained message; the broker publishes the offline one itself (last will) if a client disappears.">
        <table data-testid="broker-clients">
          <thead><tr><th>Identity</th><th>Client ID</th><th>Username</th><th>Connection</th><th>Presence</th></tr></thead>
          <tbody>{net.clients.map((c) => (
            <tr key={c.identity} data-testid={`client-${c.identity}`}>
              <th scope="row">{c.identity}</th><td className="mono">{c.client_id}</td><td className="mono">{c.username}</td>
              <td>{c.connected === null ? "—" : c.expected_off && !c.connected ? <Status tone="idle">Off, docked (expected)</Status>
                : <Status tone={c.connected ? "good" : "bad"}>{c.connected ? "Connected" : "Disconnected"}</Status>}</td>
              <td>{c.presence === undefined || c.presence === null ? "—"
                : <span title={c.presence_reason ?? ""}>{c.presence ? "Online" : "Offline"}{c.presence_at ? ` since ${localTime(c.presence_at)}` : ""}</span>}</td>
            </tr>))}</tbody>
        </table>
      </Panel>

      <Panel title="Broker statistics" note="Read from the broker's own $SYS topics every 2 s.">
        <dl className="values">
          {SYS.map(([key, name]) => <Value key={key} label={name}>{net.sys[key]?.replace("mosquitto version ", "") ?? "unavailable"}</Value>)}
          <Value label="GS client reconnects">{net.gs_client?.reconnects ?? "—"}</Value>
          <Value label="GS publishes refused while offline">{net.gs_client?.dropped ?? "—"}</Value>
        </dl>
      </Panel>

      <Panel title="Access rules" className="wide" note="Generated into the data folder with the password file; neither is in Git.">
        <table>
          <thead><tr><th>Identity</th><th>May publish</th><th>May read</th></tr></thead>
          <tbody>
            <tr><th scope="row">GS</th><td>Everything under athar/v1</td><td>Everything under athar/v1, broker $SYS</td></tr>
            <tr><th scope="row">R01</th><td>Its own topics; commands to R02; lab requests to R02 and GS</td><td>Its commands; R02's published topics; GS answers</td></tr>
            <tr><th scope="row">R02</th><td>Its own topics; lab requests to R01 and GS</td><td>Its commands; R01's published topics; GS answers</td></tr>
          </tbody>
        </table>
      </Panel>
    </div>
  );
}
