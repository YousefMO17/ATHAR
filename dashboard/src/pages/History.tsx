import { useEffect, useState } from "react";
import { get } from "../api";
import type { PageProps } from "../App";
import { Panel, Status, type Tone } from "../components/ui";

type Row = Record<string, unknown>;
interface History { missions: Row[]; sorties: Row[]; experiments: Row[]; explorations: Row[];
  counts: Record<string, number>; file: string }

const TONE: Record<string, Tone> = { COMPLETED: "good", INCOMPLETE: "warn", ABORTED: "bad", completed: "good", failed: "bad",
  cancelled: "warn", DOCKED_OFF: "good" };
const TABLES = [
  { id: "explorations", title: "Exploration History", columns: ["started_at", "map_name", "knowledge", "state", "coverage_pct_combined",
    "possible_persons", "confirmed_victims", "sortie_used", "reason"] },
  { id: "missions", title: "Missions", columns: ["created_at", "robot", "coordinator", "status", "reached", "remaining", "reason"] },
  { id: "sorties", title: "Scout sorties", columns: ["reported_at", "sortie_id", "state", "stage", "reason"] },
  { id: "experiments", title: "Experiments", columns: ["archived_at", "title", "sim_time_s", "interventions"] },
] as const;

const cell = (v: unknown) => v === null || v === undefined ? "-" : typeof v === "boolean" ? (v ? "yes" : "no")
  : typeof v === "string" && /^\d{4}-\d\d-\d\dT/.test(v) ? new Date(v).toLocaleString() : String(v);

/** ATH-402: the persistent history (history.sqlite). It survives restarts; export is JSON or CSV. */
export function History({ state }: PageProps) {
  const [data, setData] = useState<History | null>(null);
  const tick = Math.floor(state.simulation.time_s / 5);
  useEffect(() => { get<History>("/history").then((r) => r && setData(r)); }, [tick]);
  if (!data) return <div className="page"><p className="empty">Loading the history...</p></div>;
  return (
    <div className="page history">
      {TABLES.map((t) => (
        <Panel key={t.id} title={`${t.title} (${data.counts[t.id] ?? 0})`} actions={<>
          <a className="button" href={`/api/history/${t.id}.csv`} download data-testid={`export-${t.id}-csv`}>Export CSV</a>
          <a className="button" href={`/api/history/${t.id}.json`} download data-testid={`export-${t.id}-json`}>Export JSON</a>
        </>}>
          {data[t.id].length === 0 ? <p className="empty">Nothing yet.</p> : (
            <div className="scroll">
              <table className="table" data-testid={`history-${t.id}`}>
                <thead><tr>{t.columns.map((c) => <th key={c}>{c.replaceAll("_", " ")}</th>)}
                  {t.id === "explorations" && <th>Report</th>}</tr></thead>
                <tbody>{data[t.id].slice(0, 50).map((row, i) => (
                  <tr key={i}>{t.columns.map((c) => <td key={c}>{c === "state" || c === "status"
                    ? <Status tone={TONE[String(row[c])] ?? "info"}>{cell(row[c])}</Status> : cell(row[c])}</td>)}
                    {t.id === "explorations" && <td className="reports"><Reports id={String(row.exploration_id)} /></td>}</tr>
                ))}</tbody>
              </table>
            </div>
          )}
        </Panel>
      ))}
      <p className="note">Kept in {data.file}; nothing is deleted automatically.</p>
    </div>
  );
}

/** ATH-403: the run's report in English or Arabic; deterministic, built from the saved record. */
function Reports({ id }: { id: string }) {
  const link = (fmt: string, lang: string, label: string) =>
    <a href={`/api/reports/${id}.${fmt}?lang=${lang}`} target="_blank" rel="noreferrer"
      data-testid={`report-${fmt}-${lang}-${id.slice(0, 8)}`}>{label}</a>;
  return <>{link("pdf", "en", "PDF")} {link("pdf", "ar", "PDF عربي")} {link("html", "en", "HTML")}
    {" "}{link("html", "ar", "HTML عربي")} {link("json", "en", "JSON")} {link("csv", "en", "CSV")}</>;
}
