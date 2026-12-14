import { useEffect, useMemo, useRef, useState } from "react";
import { get } from "../api";
import { Panel, Status } from "../components/ui";
import { localTime } from "../format";
import { notify } from "../store";
import type { LoggedMessage } from "../types";

const KEEP = 1500;
const SHOW = 150;

export function Messages() {
  const [messages, setMessages] = useState<LoggedMessage[]>([]);
  const [paused, setPaused] = useState(false);
  const [open, setOpen] = useState<number | null>(null);
  const [robot, setRobot] = useState("");
  const [type, setType] = useState("");
  const [direction, setDirection] = useState("");
  const [search, setSearch] = useState("");
  const last = useRef(0);

  useEffect(() => {
    if (paused) return;
    let stopped = false;
    const poll = async () => {
      const fresh = await get<LoggedMessage[]>(`/messages?after=${last.current}&limit=500`);
      if (stopped) return;
      if (fresh?.length) {
        last.current = fresh[fresh.length - 1].id;
        setMessages((old) => [...old, ...fresh].slice(-KEEP));
      }
      timer = window.setTimeout(poll, fresh ? 500 : 3000);
    };
    let timer = window.setTimeout(poll, 0);
    return () => { stopped = true; clearTimeout(timer); };
  }, [paused]);

  const types = useMemo(() => [...new Set(messages.map((m) => m.type ?? "unreadable"))].sort(), [messages]);
  const found = useMemo(() => {
    const text = search.trim().toLowerCase();
    return messages.filter((m) =>
      (!robot || m.source === robot || m.destination === robot)
      && (!type || (m.type ?? "unreadable") === type)
      && (!direction || m.direction === direction)
      && (!text || JSON.stringify(m.message).toLowerCase().includes(text)));
  }, [messages, robot, type, direction, search]);

  return (
    <div className="page messages">
      <div className="filters">
        <label className="field"><span>Robot</span>
          <select value={robot} onChange={(e) => setRobot(e.target.value)}>
            <option value="">Both</option><option value="R01">Jaafar R01</option><option value="R02">Sfaroot R02</option>
          </select></label>
        <label className="field"><span>Type</span>
          <select value={type} onChange={(e) => setType(e.target.value)}>
            <option value="">All types</option>{types.map((t) => <option key={t}>{t}</option>)}
          </select></label>
        <label className="field"><span>Direction</span>
          <select value={direction} onChange={(e) => setDirection(e.target.value)}>
            <option value="">Both</option><option value="in">Received by Core</option><option value="out">Sent by Core</option>
          </select></label>
        <label className="field grow"><span>Search in JSON</span>
          <input type="search" value={search} placeholder="Command ID, state, value…" onChange={(e) => setSearch(e.target.value)} /></label>
        <button aria-pressed={paused} onClick={() => setPaused(!paused)}>{paused ? "Resume display" : "Pause display"}</button>
        <button onClick={() => { setMessages([]); setOpen(null); }}>Clear display</button>
      </div>
      <Panel title="Messages" note="Real messages between ATHAR Core and the robot processes, carried by local IPC on this computer. No MQTT or network is involved, so topic QoS, latency and loss do not exist yet.">
        <div className="scroll">
          <table>
            <thead><tr><th>Time</th><th>From → to</th><th>Type</th><th>Seq</th><th>Session</th><th>Contract</th><th>Transport</th><th>Size</th><th /></tr></thead>
            <tbody>
              {found.slice(-SHOW).reverse().flatMap((m) => {
                const expanded = open === m.id;
                const row = (
                  <tr key={m.id} className={expanded ? "expanded" : ""}>
                    <td>{localTime(m.ts)}</td>
                    <td><span className={`tag ${m.source}`}>{m.source}</span> → <span className={`tag ${m.destination}`}>{m.destination}</span></td>
                    <td><code>{m.type ?? "unreadable"}</code></td><td>{m.seq ?? "—"}</td>
                    <td><code title={m.session_id ?? ""}>{m.session_id?.slice(0, 8) ?? "—"}</code></td>
                    <td><Status tone={m.valid ? "good" : "bad"}>{m.valid ? "valid" : "rejected"}</Status></td>
                    <td>{m.transport}</td><td>{m.size_bytes} B</td>
                    <td><button aria-expanded={expanded} onClick={() => setOpen(expanded ? null : m.id)}>{expanded ? "Close" : "Open"}</button></td>
                  </tr>
                );
                if (!expanded) return [row];
                const json = JSON.stringify(m.message, null, 2);
                return [row, (
                  <tr key={`${m.id}-json`} className="json"><td colSpan={9}>
                    <p>Routing key <code>{m.routing_key}</code>{m.command_id && <> · Command <code>{m.command_id}</code></>}
                      <button onClick={() => navigator.clipboard.writeText(json).then(() => notify("Message copied."), () => notify("The browser blocked the clipboard."))}>Copy JSON</button></p>
                    {m.errors.map((e) => <p className="problem" key={e}>{e}</p>)}
                    <pre>{json}</pre>
                  </td></tr>
                )];
              })}
            </tbody>
          </table>
          {!found.length && <p className="empty">{messages.length ? "No message matches these filters." : "No messages yet."}</p>}
        </div>
        <p className="note">Showing {Math.min(found.length, SHOW)} of {found.length} matching, {messages.length} kept in this page.</p>
      </Panel>
    </div>
  );
}
