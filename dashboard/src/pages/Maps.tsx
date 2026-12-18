import { useEffect, useState } from "react";
import { get, post } from "../api";
import type { PageProps } from "../App";
import { MissionMap } from "../components/MissionMap";
import { Panel, Status } from "../components/ui";
import type { EnvironmentView, MapEntry } from "../types";

const KNOWLEDGE = {
  known: "LOCAL - KNOWN MAP: both robots receive the imported floor plan.",
  unknown: "LOCAL - UNKNOWN ENVIRONMENT: robots start with nothing and map what their range sensors see.",
} as const;

/** The Map Library (ATH-501, ATH-503): validated metric environments and Insert Map. */
export function Maps({ state, samples, connected }: PageProps) {
  const [maps, setMaps] = useState<MapEntry[] | null>(null);
  const [query, setQuery] = useState("");
  const [knowledge, setKnowledge] = useState<"known" | "unknown">("known");
  const [busy, setBusy] = useState(false);
  const current = state.environment;

  useEffect(() => {
    const t = setTimeout(() => get<{ maps: MapEntry[] }>(`/maps?q=${encodeURIComponent(query)}`).then((r) => r && setMaps(r.maps)), 200);
    return () => clearTimeout(t);
  }, [query]);

  const insert = async (id: string) => {
    setBusy(true);
    await post<EnvironmentView>(`/maps/${encodeURIComponent(id)}/insert`, { knowledge });
    setBusy(false);
  };
  const running = state.simulation.state === "running";

  return (
    <div className="page maps">
      <Panel title="Current environment" note={current
        ? `${current.width_m} × ${current.height_m} m, scale ${current.scale.basis}. Footprints are simulation assumptions: Jaafar ${current.footprints_m.R01} m, Sfaroot ${current.footprints_m.R02} m radius.`
        : "No map inserted: the open rectangle of earlier milestones."}>
        {current ? (
          <div className="row" data-testid="current-map">
            <b>{current.name}</b>
            <Status tone="info">{current.knowledge === "known" ? "Known map" : "Unknown environment"}</Status>
            <small>Source: {current.source.dataset} ({current.source.license})</small>
          </div>
        ) : <p className="empty">Open area.</p>}
        {current && (
          <MissionMap environment={current} robots={state.robots} samples={samples} area={state.simulation.area} sortie={state.sortie} />
        )}
      </Panel>
      <Panel title="Map Library" note="Every map is checked before use: geometry, Jaafar's start pose and reachable area for each footprint. Imported floor plans are not LiDAR or SLAM maps.">
        <div className="row">
          <input type="search" placeholder="Search maps" value={query} onChange={(e) => setQuery(e.target.value)} aria-label="Search maps" />
          <label>
            <select value={knowledge} onChange={(e) => setKnowledge(e.target.value as "known" | "unknown")} data-testid="knowledge">
              <option value="known">LOCAL - KNOWN MAP</option>
              <option value="unknown">LOCAL - UNKNOWN ENVIRONMENT</option>
            </select>
          </label>
          <small>{KNOWLEDGE[knowledge]}</small>
        </div>
        {running && <p className="note">Pause the simulation to insert a map. An active mission is never reset silently.</p>}
        {maps === null && <p className="empty">Loading…</p>}
        {maps?.length === 0 && <p className="empty">No map matches.</p>}
        <div className="map-library">
          {maps?.map((m) => (
            <article key={m.id} className="map-card" data-testid={`map-${m.id}`}>
              {m.preview_svg && <div className="preview" dangerouslySetInnerHTML={{ __html: m.preview_svg }} />}
              <div>
                <b>{m.name}</b>
                <small>{m.source?.dataset}{m.source?.source_id ? ` #${m.source.source_id}` : ""} · {m.source?.license} · rev {m.revision}</small>
                {m.width_m !== undefined && (
                  <small>{m.width_m} × {m.height_m} m · scale {m.scale.basis} · {m.rooms.length} rooms · {m.openings} openings</small>
                )}
                {m.stats && (
                  <small>Reachable: Jaafar {m.stats.reachable_jaafar_m2} m², Sfaroot {m.stats.reachable_sfaroot_m2} m²
                    {m.stats.sfaroot_only_m2 > 0 ? `, scout only ${m.stats.sfaroot_only_m2} m²` : ""}</small>
                )}
                <Status tone={m.ready ? "good" : "bad"}>{m.ready ? "Navigation-ready" : `Not ready: ${m.problems.join("; ")}`}</Status>
              </div>
              <button className="primary" disabled={!connected || !m.ready || running || busy || (current?.map_id === m.id && current.knowledge === knowledge)}
                onClick={() => insert(m.id)} data-testid={`insert-${m.id}`}>
                {current?.map_id === m.id && current.knowledge === knowledge ? "Inserted" : "Insert map"}
              </button>
            </article>
          ))}
        </div>
      </Panel>
    </div>
  );
}
