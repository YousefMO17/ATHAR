import { useState } from "react";
import { post } from "../api";
import type { PageProps } from "../App";
import { MissionHistory, ScoutAssignment } from "../components/ScoutAssignment";
import { Panel, Status, type Tone } from "../components/ui";
import { linkStates, localTime, NAME, num } from "../format";
import { notify } from "../store";
import type { Identity, LabEntry, LabKind, LabStage, Network, RobotId, State } from "../types";

const IDENTITIES: Identity[] = ["GS", "R01", "R02"];
const LABEL = (id: Identity) => (id === "GS" ? "Ground station" : `${NAME[id as RobotId]} (${id})`);
const KINDS: { id: LabKind; label: string }[] = [
  { id: "ping", label: "Ping" }, { id: "status", label: "Status request" },
  { id: "position", label: "Position request" }, { id: "battery", label: "Battery request" },
  { id: "notify", label: "Notification (receiver confirms receipt)" },
];
const OUTCOME: Record<LabEntry["outcome"], [Tone, string]> = {
  pending: ["info", "Waiting"], answered: ["good", "Answered"], refused: ["warn", "Refused"],
  timeout: ["bad", "No answer"], not_sent: ["bad", "Not sent"],
};
const STAGE: Record<LabStage, string> = {
  created: "Request created", published: "Published by the sender's client", seen_on_broker: "Passed the broker",
  destination_answered: "Destination received it and answered", destination_refused: "Destination refused it",
  response_received: "Sender received the answer", completed: "Completed", refused: "Refused", timeout: "Timeout",
  not_sent: "Not sent", validation_error: "Validation error",
};
const STOPPED: Record<NonNullable<LabEntry["stopped_at"]>, string> = {
  sender: "the sender could not publish (not connected)",
  request: "the request was never seen on the broker",
  destination: "the request was out, but no answer from the destination was seen (offline, busy or lost)",
  response: "the destination answered, but the sender never confirmed the answer",
  result: "the sender had its answer, but its report to the ground station was lost",
};

/** Real requests between independent MQTT clients. Every number here was measured, never filled in. */
export function Communication({ state, samples, connected }: PageProps) {
  const net = state.network;
  const [source, setSource] = useState<Identity>("R01");
  const [to, setTo] = useState<Identity>("R02");
  const [kind, setKind] = useState<LabKind>("ping");
  const [text, setText] = useState("Rendezvous point confirmed");
  const [open, setOpen] = useState<string | null>(null);
  const ready = connected && net.active === "mqtt";
  const noBody = to === "GS" && (kind === "position" || kind === "battery");
  const shown = net.lab.find((e) => e.request_id === open) ?? net.lab[net.lab.length - 1] ?? null;

  const send = async () => {
    const entry = await post<LabEntry>("/network/lab", { source, to, kind, text: kind === "notify" ? text : "" });
    if (entry?.outcome === "not_sent") notify(`Not sent: ${entry.detail}`);
    if (entry) setOpen(entry.request_id);
  };

  return (
    <div className="page comm">
      {net.active !== "mqtt" && (
        <p className="banner bad" role="alert">
          The Communication Lab needs the MQTT transport. Robots are using local IPC now
          {net.broker?.detail ? `: ${net.broker.detail}` : ""}. Turn MQTT on in Modes and Settings.
        </p>
      )}
      <Panel title="Send a request" note="Each request leaves the sender's own MQTT client, passes through ATHAR's broker and is answered by the receiver's own client. Round-trip time is measured by the sender and includes each side's processing loop, so it is an application round trip, not pure network latency. A notification is answered with a receipt, so it has a round trip too.">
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

      <Flow entry={shown} />

      <LinkHealth state={state} />

      <Panel title="Requests" className="wide" note="Select a request to see every step ATHAR has evidence for, in protocol order. Times are when ATHAR Core observed each step, since the request was created; messages from two robots can reach Core in either order.">
        {net.lab.length === 0 ? <p className="empty">No requests yet.</p> : (
          <table className="lab-log">
            <thead><tr><th>Time</th><th>From</th><th>To</th><th>Request</th><th>Result</th><th>Round trip</th><th>Answer or reason</th></tr></thead>
            <tbody>{[...net.lab].reverse().flatMap((e) => [
              <tr key={e.request_id} data-testid="lab-entry" data-outcome={e.outcome} aria-selected={shown?.request_id === e.request_id}
                onClick={() => setOpen(e.request_id)} className="clickable">
                <td>{localTime(e.sent_at)}</td><td>{e.from}</td><td>{e.to}</td><td>{e.kind}</td>
                <td><Status tone={OUTCOME[e.outcome][0]}>{OUTCOME[e.outcome][1]}</Status></td>
                <td>{e.rtt_ms === null ? "—" : `${num(e.rtt_ms, 1)} ms`}</td>
                <td className="mono">{e.data ? JSON.stringify(e.data)
                  : e.stopped_at ? `${e.detail}; stopped: ${STOPPED[e.stopped_at] ?? e.stopped_at}`
                  : e.detail || (e.from !== "GS" && e.outcome === "answered" ? `answer kept by ${e.from}` : "")}</td>
              </tr>,
              shown?.request_id === e.request_id ? (
                <tr key={`${e.request_id}-trace`} className="trace-row"><td colSpan={7}><Trace entry={e} /></td></tr>
              ) : null,
            ])}</tbody>
          </table>
        )}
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

      <ScoutAssignment state={state} samples={samples} connected={ready} links={linkStates(state)} />
      <MissionHistory history={net.history ?? []} />
    </div>
  );
}

function Trace({ entry }: { entry: LabEntry }) {
  return (
    <ol className="trace" data-testid="lab-trace">
      {(entry.trace ?? []).map((step, i) => (
        <li key={i} className={`stage ${step.stage}`} data-stage={step.stage}>
          <b>{STAGE[step.stage]}</b> <span className="mono">+{num(step.ms, 1)} ms</span>
          {step.detail && <span className="note"> {step.detail}</span>}
        </li>
      ))}
      {entry.outcome === "pending" && <li className="stage pending">Waiting for evidence of the next step…</li>}
      <li className="note">Broker acknowledgements (PUBACK) of each client are not visible to ATHAR Core, so they are not shown.</li>
    </ol>
  );
}

// ---- live flow --------------------------------------------------------------------------------
const NODES: Record<Identity | "BROKER", [number, number, string]> = {
  GS: [300, 34, "Ground station"], BROKER: [300, 128, "Mosquitto broker"],
  R01: [90, 214, "Jaafar (R01)"], R02: [510, 214, "Sfaroot (R02)"],
};
type Leg = "out" | "in" | "back" | "home";

/** The selected request's path, drawn from its trace only. Nothing moves unless a message was seen. */
function Flow({ entry }: { entry: LabEntry | null }) {
  const seen = new Set((entry?.trace ?? []).map((s) => s.stage));
  const answered = seen.has("destination_answered") || seen.has("destination_refused");
  const legs: Record<Leg, boolean> = {
    out: seen.has("published") && (seen.has("seen_on_broker") || answered || entry?.from === "GS"),
    in: answered, back: answered, home: seen.has("response_received"),
  };
  const failed = entry?.outcome === "timeout" || entry?.outcome === "not_sent";
  const arrow = (from: Identity | "BROKER", to: Identity | "BROKER", ok: boolean, key: string, offset: number) => {
    const [x1, y1] = NODES[from], [x2, y2] = NODES[to];
    const dx = x2 - x1, dy = y2 - y1, len = Math.hypot(dx, dy), nx = -dy / len * offset, ny = dx / len * offset;
    const cut = 30 / len;
    return (
      <line key={key} className={`leg ${key.split("-")[0]} ${ok ? "seen" : failed ? "missing" : "waiting"}`} data-testid={`leg-${key}`} data-seen={ok}
        x1={x1 + dx * cut + nx} y1={y1 + dy * cut + ny} x2={x2 - dx * cut + nx} y2={y2 - dy * cut + ny} markerEnd="url(#arrow)" />
    );
  };
  return (
    <Panel title="Live communication flow"
      note="The selected request (or the latest one): solid arrows are steps ATHAR saw; dashed are not seen yet; red marks where a failed request stopped. Nothing here is animated or filled in.">
      {!entry ? <p className="empty">Send a request to see its path.</p> : (
        <svg className="flow" viewBox="0 0 600 250" role="img" aria-label={`Path of the ${entry.kind} request from ${entry.from} to ${entry.to}`}>
          <defs><marker id="arrow" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">
            <path d="M0 0L10 5L0 10Z" fill="context-stroke" /></marker></defs>
          {arrow(entry.from, "BROKER", legs.out, "request-out", -11)}
          {arrow("BROKER", entry.to, legs.in, "request-in", -11)}
          {arrow(entry.to, "BROKER", legs.back, "answer-out", -11)}
          {arrow("BROKER", entry.from, legs.home, "answer-in", -11)}
          {(Object.keys(NODES) as (Identity | "BROKER")[]).map((id) => {
            const [x, y, name] = NODES[id];
            const role = id === entry.from ? "sender" : id === entry.to ? "receiver" : id === "BROKER" ? "broker" : "idle";
            return (
              <g key={id} className={`node ${role} ${id}`} transform={`translate(${x} ${y})`}>
                <rect x={-72} y={-20} width={144} height={40} rx={6} />
                <text textAnchor="middle" dy="0.35em">{name}</text>
              </g>
            );
          })}
          <text className="flow-key" x={8} y={16}>thick arrows: request · thin arrows: answer</text>
          <text className="flow-caption" x={300} y={244} textAnchor="middle">
            {entry.kind} {entry.from} → {entry.to}: {OUTCOME[entry.outcome][1]}
            {entry.stopped_at ? `, stopped: ${(STOPPED[entry.stopped_at] ?? entry.stopped_at).split(",")[0]}` : ""}
          </text>
        </svg>
      )}
    </Panel>
  );
}

// ---- communication health -----------------------------------------------------------------
const PAIRS: [Identity, Identity][] = [["GS", "R01"], ["GS", "R02"], ["R01", "R02"], ["R02", "R01"]];

/** Per link, from measured requests: a connected client alone is not called healthy. */
export function linkHealth(net: Network, from: Identity, to: Identity, now = Date.now()) {
  const probes = net.monitor.links.find((l) => l.link === `${from}→${to}`);
  const lab = net.lab.filter((e) => e.from === from && e.to === to && e.outcome !== "pending");
  const recentProbes = (probes?.series ?? []).slice(-20);
  const outcomes = [...lab.slice(-20).map((e) => e.outcome === "answered"), ...recentProbes.map(([, v]) => v !== null)];
  const times = [...lab.map((e) => Date.parse(e.sent_at)), ...recentProbes.map(([t]) => Date.parse(t))].filter(Number.isFinite);
  const last = times.length ? Math.max(...times) : null;
  const rtts = [...lab.map((e) => e.rtt_ms), ...recentProbes.map(([, v]) => v)].filter((v): v is number => v !== null);
  const rate = outcomes.length ? outcomes.filter(Boolean).length / outcomes.length : null;
  const timeouts = lab.filter((e) => e.outcome === "timeout").length + recentProbes.filter(([, v]) => v === null).length;
  const quiet = last === null || now - last > 60_000;
  const verdict: [Tone, string] = rate === null || quiet ? ["idle", "Not tested recently"]
    : rate >= 0.95 ? ["good", "Healthy"] : rate >= 0.5 ? ["warn", "Degraded"] : ["bad", "Failing"];
  return { rate, timeouts, last, lastRtt: rtts.length ? rtts[rtts.length - 1] : null, samples: outcomes.length, verdict };
}

function LinkHealth({ state }: { state: State }) {
  const net = state.network;
  const client = (id: Identity) => net.clients.find((c) => c.identity === id)?.connected;
  const heartbeat = (id: Identity) => id === "GS" ? null : state.robots.find((r) => r.id === id)?.heartbeat_age_s ?? null;
  return (
    <Panel title="Communication health" className="wide"
      note="Per link, from the last 20 Lab requests and probes. A connected MQTT client is not enough: a link is Healthy only if recent requests over it were answered. Links not tested in the last minute say so.">
      <table data-testid="link-health">
        <thead><tr><th>Link</th><th>Health</th><th>Success</th><th>Timeouts</th><th>Last RTT</th><th>Last activity</th><th>Clients connected</th><th>Heartbeat age</th></tr></thead>
        <tbody>{PAIRS.map(([from, to]) => {
          const h = linkHealth(net, from, to);
          const hb = [heartbeat(from), heartbeat(to)].filter((v): v is number => v !== null);
          const both = [client(from), client(to)];
          return (
            <tr key={`${from}${to}`} data-link={`${from}→${to}`} data-health={h.verdict[1]}>
              <th scope="row">{from} → {to}</th>
              <td><Status tone={h.verdict[0]}>{h.verdict[1]}</Status></td>
              <td>{h.rate === null ? "—" : `${Math.round(h.rate * 100)} % of ${h.samples}`}</td>
              <td>{h.timeouts}</td>
              <td>{h.lastRtt === null ? "—" : `${num(h.lastRtt, 1)} ms`}</td>
              <td>{h.last === null ? "never" : localTime(new Date(h.last).toISOString())}</td>
              <td>{both.every((c) => c === true) ? "both" : both.some((c) => c === false) ? "no" : "unknown"}</td>
              <td>{hb.length ? `${num(Math.max(...hb), 1)} s` : "—"}</td>
            </tr>
          );
        })}</tbody>
      </table>
    </Panel>
  );
}
