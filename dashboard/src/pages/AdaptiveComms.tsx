import { call } from "../api";
import type { PageProps } from "../App";
import { Panel, Status, type Tone } from "../components/ui";
import type { CommsView, EdgeReport, LinkProfile, RobotId } from "../types";

const PROFILES: { id: LinkProfile; note: string }[] = [
  { id: "OFF", note: "unshaped, no camera media" },
  { id: "HIGH", note: "250 kB/s" },
  { id: "MEDIUM", note: "48 kB/s" },
  { id: "LOW", note: "6 kB/s" },
  { id: "AUTO", note: "varies over time" },
];
const CLASSES = [
  ["P0", "Commands and acknowledgements"], ["P1", "Events, semantic, sortie, sync"],
  ["P2", "Telemetry, maps, edge report"], ["P3", "Other"], ["P4", "Camera frames"],
] as const;
const MODE_TONE: Record<string, Tone> = { HIGH: "good", MEDIUM: "info", LOW: "warn" };
const kib = (b: number) => `${(b / 1024).toFixed(1)} KiB`;

/** ATH-603: a network simulation control, and what each robot's edge engine decided on its own. */
export function AdaptiveComms({ state }: PageProps) {
  const comms = state.comms;
  if (!comms) return null;
  const choose = (profile: LinkProfile) => call("PUT", "/link-profile", { profile });
  return (
    <div className="page comms">
      <Panel title="Simulated link capacity" note={comms.label}>
        <div className="row" role="radiogroup" aria-label="Link profile">
          {PROFILES.map((p) => (
            <button key={p.id} role="radio" aria-checked={comms.profile === p.id} className={comms.profile === p.id ? "on" : ""}
              data-testid={`profile-${p.id}`} onClick={() => choose(p.id)}>
              {p.id} <small>{p.note}</small>
            </button>
          ))}
        </div>
        {!state.environment && <p className="note">Camera media needs an inserted map (Map Library).</p>}
      </Panel>
      <div className="split even">
        {(["R01", "R02"] as RobotId[]).map((id) => (
          <RobotComms key={id} id={id} edge={comms.robots[id].edge} frames={comms.robots[id].frames}
            last={comms.robots[id].last_frame} />
        ))}
      </div>
    </div>
  );
}

function RobotComms({ id, edge, frames, last }: {
  id: RobotId; edge: EdgeReport | null; frames: CommsView["robots"]["R01"]["frames"];
  last: CommsView["robots"]["R01"]["last_frame"];
}) {
  const name = id === "R01" ? "Jaafar" : "Sfaroot";
  const media = edge?.frames_sent.bytes ?? 0, semantic = edge?.semantic_bytes ?? 0;
  return (
    <Panel title={`${name}: edge decisions`} note="Decided on the robot from its own sending queues; it is not told the profile.">
      {!edge || !edge.media ? <p className="empty">No media: choose a link profile.</p> : <>
        <div className="row" data-testid={`edge-${id}`}>
          <Status tone={MODE_TONE[edge.mode]}>{edge.mode}</Status>
          <span>{edge.settings.period_s ? `${edge.settings.size.join("×")} JPEG q${edge.settings.quality}, every ${edge.settings.period_s} s`
            : "no live frames; a small snapshot of a new person or hazard only"}</span>
          {edge.shaper && <small>link in force: {edge.shaper.in_force} ({kib(edge.shaper.rate_bytes_per_s)}/s)</small>}
        </div>
        {last && <figure className="frame">
          <img src={`/api/frames/${id}.jpg?f=${last.frame}`} alt={`Simulated camera image ${last.frame} from ${name}`}
            data-testid={`frame-${id}`} />
          <figcaption>Simulated image (rendered from the 2D world), frame {last.frame}, {last.width}×{last.height},
            {" "}{kib(last.bytes)}, {last.reason}, {last.age_on_arrival_s.toFixed(2)} s old on arrival</figcaption>
        </figure>}
        {edge.shaper && <table className="table" data-testid={`classes-${id}`}>
          <thead><tr><th>Class</th><th>Sent</th><th>Bytes</th><th>Queued</th><th>Max wait</th><th>Dropped (obsolete / full)</th><th>Superseded</th></tr></thead>
          <tbody>{CLASSES.map(([p, label]) => {
            const c = edge.shaper!.classes[p];
            return <tr key={p}><td><b>{p}</b> {label}</td><td>{c.sent}</td><td>{kib(c.sent_bytes)}</td><td>{c.queued}</td>
              <td>{c.max_wait_s.toFixed(2)} s</td><td>{c.dropped_obsolete} / {c.dropped_overflow}</td><td>{c.coalesced}</td></tr>;
          })}</tbody>
        </table>}
        <p>Measured: camera media {kib(media)} in {edge.frames_sent.count} frames; semantic messages {kib(semantic)}
          {frames ? `; frames received by ATHAR Core: ${frames.frames}` : ""}.</p>
        <ol className="decisions">{edge.decisions.slice().reverse().map((d, i) => (
          <li key={i}><small>{d.at_s.toFixed(0)} s</small> <b>{d.from} → {d.to}</b> {d.reason}</li>
        ))}</ol>
      </>}
    </Panel>
  );
}
