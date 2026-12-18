import { useEffect, useState, type ReactNode } from "react";
import type { Command, SimEvent } from "../types";
import { describeParams, localTime } from "../format";

export function Panel(props: {
  title: string; note?: ReactNode; actions?: ReactNode; className?: string; children: ReactNode;
}) {
  return (
    <section className={`panel ${props.className ?? ""}`} aria-label={props.title}>
      <header>
        <h2>{props.title}</h2>
        {props.actions && <div className="actions">{props.actions}</div>}
      </header>
      {props.note && <p className="note">{props.note}</p>}
      {props.children}
    </section>
  );
}

export type Tone = "good" | "warn" | "bad" | "idle" | "info";

/** Status is always a word; the dot only supports it. */
export const Status = ({ tone, children }: { tone: Tone; children: ReactNode }) => (
  <span className={`status ${tone}`}><i aria-hidden="true" />{children}</span>
);

export const Value = ({ label, children, unit }: { label: string; children: ReactNode; unit?: string }) => (
  <div className="value">
    <dt>{label}</dt>
    <dd>{children}{unit && <small> {unit}</small>}</dd>
  </div>
);

/** A second click within four seconds confirms. */
export function ConfirmButton(props: {
  label: string; confirm: string; className?: string; disabled?: boolean; onConfirm: () => void;
}) {
  const [armed, setArmed] = useState(false);
  useEffect(() => {
    if (!armed) return;
    const timer = setTimeout(() => setArmed(false), 4000);
    return () => clearTimeout(timer);
  }, [armed]);
  return (
    <button type="button" className={`${props.className ?? ""} ${armed ? "armed" : ""}`} disabled={props.disabled}
      onClick={() => { if (armed) props.onConfirm(); setArmed(!armed); }}>
      {armed ? props.confirm : props.label}
    </button>
  );
}

/** Number input that keeps partial text such as "-" and reports only finite numbers. */
export function NumberField(props: {
  label: string; value: number | null; onChange: (value: number | null) => void;
  unit?: string; step?: number; min?: number; max?: number; optional?: boolean; disabled?: boolean;
}) {
  const [text, setText] = useState(props.value === null ? "" : String(props.value));
  useEffect(() => {
    if (Number(text) !== props.value || text === "") setText(props.value === null ? "" : String(props.value));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [props.value]);
  return (
    <label className="field">
      <span>{props.label}{props.unit && <small> ({props.unit})</small>}</span>
      <input type="number" value={text} step={props.step ?? "any"} min={props.min} max={props.max}
        disabled={props.disabled}
        onChange={(e) => {
          setText(e.target.value);
          if (e.target.value === "") { if (props.optional) props.onChange(null); }
          else if (Number.isFinite(e.target.valueAsNumber)) props.onChange(e.target.valueAsNumber);
        }} />
    </label>
  );
}

const SEVERITY: Record<SimEvent["severity"], Tone> = { info: "idle", warning: "warn", critical: "bad" };

export function EventList({ events, limit = 12 }: { events: SimEvent[]; limit?: number }) {
  if (!events.length) return <p className="empty">No events yet.</p>;
  return (
    <ol className="events">
      {events.slice(-limit).reverse().map((e) => (
        <li key={e.id}>
          <time>{localTime(e.ts)}</time>
          <Status tone={SEVERITY[e.severity]}>{e.severity}</Status>
          <span className="origin">{e.origin}</span>
          <span><b>{e.code}</b> {e.detail}</span>
        </li>
      ))}
    </ol>
  );
}

const COMMAND_TONE: Record<Command["status"], Tone> = {
  submitted: "idle", accepted: "info", executing: "info", completed: "good",
  cancelled: "warn", rejected: "bad", failed: "bad",
};

export function CommandList({ commands, limit = 8 }: { commands: Command[]; limit?: number }) {
  if (!commands.length) return <p className="empty">No commands in this session.</p>;
  return (
    <ol className="commands">
      {commands.slice(-limit).reverse().map((c) => (
        <li key={c.id} title={c.history.map((h) => h.status).join(" → ")}>
          <span className={`tag ${c.robot_id}`}>{c.robot_id}</span>
          <span><b>{c.name}</b> {describeParams(c.params)}</span>
          <Status tone={COMMAND_TONE[c.status]}>{c.status}</Status>
          {c.detail && <small>{c.detail}</small>}
        </li>
      ))}
    </ol>
  );
}
