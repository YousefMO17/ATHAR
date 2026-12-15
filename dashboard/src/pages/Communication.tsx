import { useState } from "react";
import { post } from "../api";
import type { PageProps } from "../App";
import { Panel, Status, type Tone } from "../components/ui";
import { localTime, NAME, num } from "../format";
import { notify } from "../store";
import type { Identity, LabEntry, LabKind, RobotId } from "../types";

const IDENTITIES: Identity[] = ["GS", "R01", "R02"];
const LABEL = (id: Identity) => (id === "GS" ? "Ground station" : `${NAME[id as RobotId]} (${id})`);
const KINDS: { id: LabKind; label: string }[] = [
  { id: "ping", label: "Ping" }, { id: "status", label: "Status request" },
  { id: "position", label: "Position request" }, { id: "battery", label: "Battery request" },
  { id: "notify", label: "Notification" },
];
const OUTCOME: Record<LabEntry["outcome"], [Tone, string]> = {
  pending: ["info", "Waiting"], answered: ["good", "Answered"], refused: ["warn", "Refused"],
  timeout: ["bad", "No answer"], not_sent: ["bad", "Not sent"],
};

/** Real requests between independent MQTT clients. Every number here was measured, never filled in. */
export function Communication({ state, connected }: PageProps) {
  const net = state.network;
  const [source, setSource] = useState<Identity>("R01");
  const [to, setTo] = useState<Identity>("R02");
  const [kind, setKind] = useState<LabKind>("ping");
  const [text, setText] = useState("Rendezvous point confirmed");
  const ready = connected && net.active === "mqtt";
  const noBody = to === "GS" && (kind === "position" || kind === "battery");

  const send = async () => {
    const entry = await post<LabEntry>("/network/lab", { source, to, kind, text: kind === "notify" ? text : "" });
    if (entry?.outcome === "not_sent") notify(`Not sent: ${entry.detail}`);
  };

  return (
    <div className="page comm">
      {net.active !== "mqtt" && (
        <p className="banner bad" role="alert">
          The Communication Lab needs the MQTT transport. Robots are using local IPC now
          {net.broker?.detail ? `: ${net.broker.detail}` : ""}. Turn MQTT on in Modes and Settings.
        </p>
      )}
      <Panel title="Send a request" note="Each request leaves the sender's own MQTT client, passes through ATHAR's broker and is answered by the receiver's own client. Round-trip time is measured by the sender and includes each side's processing loop, so it is an application round trip, not pure network latency.">
        <form className="lab-form" onSubmit={(e) => { e.preventDefault(); void send(); }}>
          <label className="field"><span>From</span>
            <select value={source} onChange={(e) => setSource(e.target.value as Identity)} aria-label="Sender">
              {IDENTITIES.map((id) => <option key={id} value={id}>{LABEL(id)}</option>)}
            </select></label>
          <label className="field"><span>To</span>
            <select value={to} onChange={(e) => setTo(e.target.value as Identity)} aria-label="Receiver">
              {IDENTITIES.map((id) => <option key={id} value={id} disabled={id === source}>{LABEL(id)}</option>)}
            </select></label>
          <label className="field"><span>Request</span>
            <select value={kind} onChange={(e) => setKind(e.target.value as LabKind)} aria-label="Request type">
              {KINDS.map((k) => <option key={k.id} value={k.id}>{k.label}</option>)}
            </select></label>
          {kind === "notify" && (
            <label className="field wide"><span>Text</span>
              <input value={text} maxLength={200} onChange={(e) => setText(e.target.value)} /></label>
          )}
          <button className="primary" disabled={!ready || source === to || noBody}>Send</button>
          {noBody && <p className="note">The ground station has no position or battery.</p>}
          {source === to && <p className="note">Choose two different identities.</p>}
        </form>
      </Panel>

      <Panel title="Measured round trips" note="Only answered requests have a time. A request with no answer shows none.">
        {net.lab_summary.length === 0 ? <p className="empty">Nothing measured yet. Send a ping.</p> : (
          <table data-testid="rtt-summary">
            <thead><tr><th>Link</th><th>Sent</th><th>Answered</th><th>No answer</th><th>Last</th><th>Min</th><th>Avg</th><th>Max</th></tr></thead>
            <tbody>{net.lab_summary.map((row) => (
              <tr key={row.pair}><th scope="row">{row.pair}</th><td>{row.sent}</td><td>{row.answered}</td><td>{row.timeout}</td>
                {[row.last_ms, row.min_ms, row.avg_ms, row.max_ms].map((v, i) => <td key={i}>{v === null ? "—" : `${num(v, 1)} ms`}</td>)}
              </tr>))}</tbody>
          </table>
        )}
      </Panel>

      <Panel title="Requests" className="wide">
        {net.lab.length === 0 ? <p className="empty">No requests yet.</p> : (
          <table className="lab-log">
            <thead><tr><th>Time</th><th>From</th><th>To</th><th>Request</th><th>Result</th><th>Round trip</th><th>Answer</th></tr></thead>
            <tbody>{[...net.lab].reverse().map((e) => (
              <tr key={e.request_id} data-testid="lab-entry" data-outcome={e.outcome}>
                <td>{localTime(e.sent_at)}</td><td>{e.from}</td><td>{e.to}</td><td>{e.kind}</td>
                <td><Status tone={OUTCOME[e.outcome][0]}>{OUTCOME[e.outcome][1]}</Status></td>
                <td>{e.rtt_ms === null ? "—" : `${num(e.rtt_ms, 1)} ms`}</td>
                <td className="mono">{e.data ? JSON.stringify(e.data) : e.detail || (e.from !== "GS" && e.outcome === "answered" ? `answer kept by ${e.from}` : "")}</td>
              </tr>))}</tbody>
          </table>
        )}
      </Panel>

      <Assignment state={state} connected={ready} />
    </div>
  );
}

function Assignment({ state, connected }: { state: PageProps["state"]; connected: boolean }) {
  const scout = state.robots.find((r) => r.id === "R02")!;
  const assignment = state.network.assignment;
  const [points, setPoints] = useState("1, -3.5\n3, -3.5\n3, -1.5");
  const parsed = points.split("\n").map((line) => line.split(",").map((v) => Number(v.trim())))
    .filter((p) => p.length === 2 && p.every(Number.isFinite));
  return (
    <Panel title="Jaafar assigns Sfaroot" className="wide"
      note="Jaafar's own client sends Sfaroot a waypoint mission through the broker. Sfaroot checks it like any other command and may refuse, for example while it already has a mission. A broker acknowledgement is not proof of execution; only Sfaroot's ACK and mission reports are.">
      <div className="assign">
        <label className="field"><span>Waypoints, one "x, y" per line (metres)</span>
          <textarea rows={4} value={points} onChange={(e) => setPoints(e.target.value)} /></label>
        <button className="primary" disabled={!connected || parsed.length === 0}
          onClick={() => post("/network/assign", {
            waypoints: parsed.map(([x, y], i) => ({ waypoint_id: `A${i + 1}`, x_m: x, y_m: y })),
          })}>Assign {parsed.length} waypoints to Sfaroot</button>
        <dl className="values">
          <div className="value"><dt>Jaafar's assignment</dt><dd data-testid="assignment-state">{assignment ? assignment.state : "none open"}</dd></div>
          <div className="value"><dt>Sfaroot mission</dt><dd>{scout.mission ? `${scout.mission.state}, ${scout.mission.progress.reached} of ${scout.mission.progress.total} reached` : "none"}</dd></div>
          <div className="value"><dt>Jaafar hears</dt><dd>{state.network.peers.R01.join(", ") || "nobody"}</dd></div>
          <div className="value"><dt>Sfaroot hears</dt><dd>{state.network.peers.R02.join(", ") || "nobody"}</dd></div>
        </dl>
      </div>
    </Panel>
  );
}
