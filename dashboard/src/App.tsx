import { Component, useEffect, useState, type ReactNode } from "react";
import logo from "./athar.svg";
import { post } from "./api";
import { clock, problems, RUN_STATE } from "./format";
import { notify, useLive, useNotice, type Live } from "./store";
import type { State } from "./types";
import { Status, type Tone } from "./components/ui";
import { AdaptiveComms } from "./pages/AdaptiveComms";
import { Broker } from "./pages/Broker";
import { Communication } from "./pages/Communication";
import { Diagnostics } from "./pages/Diagnostics";
import { Faults } from "./pages/Faults";
import { Network } from "./pages/Network";
import { Lab } from "./pages/Lab";
import { Exploration } from "./pages/Exploration";
import { Maps } from "./pages/Maps";
import { Messages } from "./pages/Messages";
import { Mission } from "./pages/Mission";
import { FUTURE, FutureModule } from "./pages/FutureModule";
import { History } from "./pages/History";
import { Overview } from "./pages/Overview";
import { Recordings } from "./pages/Recordings";
import { ScoutOps } from "./pages/ScoutOps";
import { Settings } from "./pages/Settings";
import { Telemetry } from "./pages/Telemetry";
import { View3D } from "./pages/View3D";

export interface PageProps { state: State; samples: Live["samples"]; connected: boolean }

const PAGES: { id: string; title: string; render: (props: PageProps) => ReactNode }[] = [
  { id: "overview", title: "Overview", render: (p) => <Overview {...p} /> },
  { id: "mission", title: "Mission Control", render: (p) => <Mission {...p} /> },
  { id: "scout", title: "Scout Operations", render: (p) => <ScoutOps {...p} /> },
  { id: "maps", title: "Map Library", render: (p) => <Maps {...p} /> },
  { id: "exploration", title: "Exploration", render: (p) => <Exploration {...p} /> },
  { id: "view3d", title: "3D View", render: (p) => <View3D {...p} /> },
  { id: "lab", title: "Simulation Lab", render: (p) => <Lab {...p} /> },
  { id: "telemetry", title: "Telemetry", render: (p) => <Telemetry {...p} /> },
  { id: "comm-lab", title: "Communication Lab", render: (p) => <Communication {...p} /> },
  { id: "adaptive", title: "Adaptive Comms", render: (p) => <AdaptiveComms {...p} /> },
  { id: "broker", title: "MQTT Broker", render: (p) => <Broker {...p} /> },
  { id: "network", title: "Network Monitoring", render: (p) => <Network {...p} /> },
  { id: "faults", title: "Network Fault Testing", render: (p) => <Faults {...p} /> },
  { id: "messages", title: "Message Inspector", render: () => <Messages /> },
  { id: "history", title: "History", render: (p) => <History {...p} /> },
  { id: "recordings", title: "Recordings", render: (p) => <Recordings {...p} /> },
  { id: "diagnostics", title: "System Diagnostics", render: (p) => <Diagnostics {...p} /> },
  { id: "settings", title: "Modes and Settings", render: (p) => <Settings {...p} /> },
];

const RUN_TONE: Record<State["simulation"]["state"], Tone> = {
  ready: "idle", running: "good", paused: "warn", finished: "info",
};

const currentPage = () => location.hash.replace(/^#\/?/, "") || "overview";

export function App() {
  const { state, samples, connected } = useLive();
  const [page, setPage] = useState(currentPage);

  useEffect(() => {
    const change = () => setPage(currentPage());
    window.addEventListener("hashchange", change);
    return () => window.removeEventListener("hashchange", change);
  }, []);

  const future = FUTURE.find((m) => m.id === page);
  const active = PAGES.find((p) => p.id === page) ?? PAGES[0];
  const title = future?.title ?? active.title;

  return (
    <div className="shell">
      <nav aria-label="Modules">
        <a className="brand" href="#/overview">
          <img src={logo} alt="" />
          <span><b>ATHAR <span lang="ar">أثر</span></b><small>Search &amp; Rescue Command Center</small></span>
        </a>
        <ul>
          {PAGES.map((p) => (
            <li key={p.id}>
              <a href={`#/${p.id}`} aria-current={!future && p === active ? "page" : undefined}>{p.title}</a>
            </li>
          ))}
        </ul>
        <details open={Boolean(future)}>
          <summary>Planned modules</summary>
          <ul className="planned">
            {FUTURE.map((m) => (
              <li key={m.id}><a href={`#/${m.id}`} aria-current={m === future ? "page" : undefined}>{m.title}</a></li>
            ))}
          </ul>
        </details>
      </nav>

      <header className="topbar">
        <h1>{title}</h1>
        {state && (
          <>
            <span className="mode" title="Both robots are virtual. No physical device is connected.">Simulation mode</span>
            <Status tone={RUN_TONE[state.simulation.state]}>{RUN_STATE[state.simulation.state]}</Status>
            <span className="clock" data-testid="clock">{clock(state.simulation.time_s)}<small> at {state.simulation.speed}x</small></span>
            <span className="experiment" title={state.experiment.title}>{state.experiment.id}</span>
            {state.recording && <Status tone="bad">Recording</Status>}
            <Health state={state} connected={connected} />
            <button className="stop-all" disabled={!connected} onClick={() => post("/stop-all")}
              title="Software stop for both virtual robots. It is not a physical emergency stop.">
              STOP ALL
            </button>
          </>
        )}
      </header>

      <main>
        {!connected && (
          <p className="banner bad" role="alert">
            {state ? "Connection to ATHAR Core was lost. Everything below is the last known state. Reconnecting…"
              : "Waiting for ATHAR Core…"}
          </p>
        )}
        <StaleCode connected={connected} />
        <Notice />
        {future ? <FutureModule module={future} /> : state && (
          <PageBoundary key={active.id} page={active.title}>{active.render({ state, samples, connected })}</PageBoundary>
        )}
      </main>
    </div>
  );
}

/** One page failing to draw must not blank the whole command center (STOP ALL stays usable). */
export class PageBoundary extends Component<{ page: string; children: ReactNode }, { error: Error | null }> {
  state = { error: null as Error | null };
  static getDerivedStateFromError(error: Error) { return { error }; }
  render() {
    if (!this.state.error) return this.props.children;
    return (
      <div className="banner bad" role="alert" data-testid="page-error">
        <p><b>{this.props.page} could not be drawn.</b> The rest of ATHAR keeps running and STOP ALL still works.</p>
        <p>Most often the running ATHAR Core is older than this dashboard: run Stop-ATHAR.bat, then Start-ATHAR.bat.</p>
        <p className="muted">Error: {this.state.error.message}</p>
        <button onClick={() => this.setState({ error: null })}>Try again</button>
      </div>
    );
  }
}

/** Warn when the running Core was started from older code than is on disk now. */
function StaleCode({ connected }: { connected: boolean }) {
  const [stale, setStale] = useState(false);
  useEffect(() => {
    if (!connected) return;
    let live = true;
    const check = () => fetch("/api/health", { method: "GET" }).then((r) => r.json())
      .then((h) => { if (live) setStale(h.code ? Boolean(h.code.stale) : true); }).catch(() => undefined);
    check();
    const timer = setInterval(check, 30_000);
    return () => { live = false; clearInterval(timer); };
  }, [connected]);
  if (!stale) return null;
  return (
    <p className="banner warn" role="status" data-testid="stale-code">
      This ATHAR instance was started before the latest update, so some pages may not work. Run Stop-ATHAR.bat,
      then Start-ATHAR.bat, to load the new version.
    </p>
  );
}

function Health({ state, connected }: { state: State; connected: boolean }) {
  const found = problems(state, connected);
  return (
    <a className="health" href="#/diagnostics" title={found.join("\n")}>
      <Status tone={found.length ? "bad" : "good"}>
        {found.length === 0 ? "All components running" : found.length === 1 ? found[0] : `${found.length} problems`}
      </Status>
    </a>
  );
}

function Notice() {
  const notice = useNotice();
  useEffect(() => {
    if (!notice) return;
    const timer = setTimeout(() => notify(null), 7000);
    return () => clearTimeout(timer);
  }, [notice]);
  if (!notice) return null;
  return (
    <p className="banner warn toast" role="alert">
      {notice.text} <button onClick={() => notify(null)}>Dismiss</button>
    </p>
  );
}
