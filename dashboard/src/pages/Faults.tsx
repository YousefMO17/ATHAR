import { useState } from "react";
import { call } from "../api";
import type { PageProps } from "../App";
import { ConfirmButton, NumberField, Panel, Status, Value } from "../components/ui";
import { NAME } from "../format";
import type { Faults as FaultState, RobotId } from "../types";

type Draft = { delay_ms: number; jitter_ms: number; drop_out_pct: number; drop_in_pct: number };
const EMPTY: Draft = { delay_ms: 0, jitter_ms: 0, drop_out_pct: 0, drop_in_pct: 0 };

/** Controlled faults inside ATHAR's own robot clients. Never the operating system or another host. */
export function Faults({ state, connected }: PageProps) {
  const mqtt = state.network.active === "mqtt";
  return (
    <div className="page faults">
      <p className={`banner ${mqtt ? "info" : "bad"}`} role={mqtt ? undefined : "alert"}>
        {mqtt
          ? "Faults are injected by the robot's own MQTT client: it delays or discards ATHAR messages, or leaves the broker. Windows networking and every other program are not touched. Discarded messages are application messages, not measured IP packet loss. A new experiment clears all faults."
          : "Fault testing needs the MQTT transport."}
      </p>
      {(["R01", "R02"] as RobotId[]).map((id) => (
        <RobotFaults key={id} robot={id} faults={state.network.monitor.faults[id] ?? null}
          disabled={!connected || !mqtt} />
      ))}
      <Panel title="What to watch" className="wide">
        <ul className="plain">
          <li>Network Monitoring: round trips grow with delay, and dropped messages show as unanswered probes.</li>
          <li>Commands: a command lost on the way becomes <b>failed, no acknowledgement</b>, never completed.</li>
          <li>Cut link: the robot stops manual motion and pauses its mission. After Restore it stays paused until you resume it.</li>
          <li>The broker page shows the robot Offline and its reconnect count.</li>
        </ul>
      </Panel>
    </div>
  );
}

function RobotFaults({ robot, faults, disabled }: { robot: RobotId; faults: FaultState | null; disabled: boolean }) {
  const [draft, setDraft] = useState<Draft>(EMPTY);
  const apply = (values: object) => call("PUT", `/network/faults/${robot}`, values);
  const set = (key: keyof Draft) => (v: number | null) => setDraft({ ...draft, [key]: v ?? 0 });
  return (
    <Panel title={`${NAME[robot]} (${robot}) client`} actions={
      faults?.link_down ? <Status tone="bad">Link cut</Status>
        : faults?.active ? <Status tone="warn">Faults active</Status> : <Status tone="good">No faults</Status>}>
      <form className="fault-form" data-testid={`faults-${robot}`} onSubmit={(e) => { e.preventDefault(); void apply(draft); }}>
        <NumberField label="Added delay" unit="ms" min={0} max={5000} step={10} value={draft.delay_ms} onChange={set("delay_ms")} disabled={disabled} />
        <NumberField label="Random jitter up to" unit="ms" min={0} max={5000} step={10} value={draft.jitter_ms} onChange={set("jitter_ms")} disabled={disabled} />
        <NumberField label="Drop outgoing" unit="%" min={0} max={100} step={5} value={draft.drop_out_pct} onChange={set("drop_out_pct")} disabled={disabled} />
        <NumberField label="Drop incoming" unit="%" min={0} max={100} step={5} value={draft.drop_in_pct} onChange={set("drop_in_pct")} disabled={disabled} />
        <div className="row">
          <button className="primary" disabled={disabled}>Apply</button>
          <button type="button" disabled={disabled || !faults?.active} onClick={() => { setDraft(EMPTY); void apply({}); }}>Clear faults</button>
          {faults?.link_down
            ? <button type="button" disabled={disabled} onClick={() => void apply({ ...draft, link_down: false })}>Restore link</button>
            : <ConfirmButton className="danger" disabled={disabled} label="Cut link"
                confirm={`Confirm: ${robot} leaves the broker`} onConfirm={() => void apply({ ...draft, link_down: true })} />}
        </div>
      </form>
      <dl className="values">
        <Value label="Now">{faults ? (faults.link_down ? "link cut" : faults.active
          ? `delay ${faults.delay_ms} ms ± ${faults.jitter_ms}, drop out ${faults.drop_out_pct} %, in ${faults.drop_in_pct} %` : "none") : "—"}</Value>
        <Value label="Messages dropped by the injector">{faults ? `${faults.dropped_out} out, ${faults.dropped_in} in` : "—"}</Value>
        <Value label="Messages delayed">{faults?.delayed ?? "—"}</Value>
      </dl>
    </Panel>
  );
}
