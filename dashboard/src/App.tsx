import { useEffect, useState, type ReactNode } from "react";
import logo from "./athar.svg";
import { post } from "./api";
import { clock, problems, RUN_STATE } from "./format";
import { notify, useLive, useNotice, type Live } from "./store";
import type { State } from "./types";
import { Status, type Tone } from "./components/ui";
import { Broker } from "./pages/Broker";
import { Communication } from "./pages/Communication";
import { Diagnostics } from "./pages/Diagnostics";
import { Faults } from "./pages/Faults";
import { Network } from "./pages/Network";
import { Lab } from "./pages/Lab";
import { Messages } from "./pages/Messages";
import { Mission } from "./pages/Mission";
import { FUTURE, FutureModule } from "./pages/FutureModule";
import { Overview } from "./pages/Overview";
import { Recordings } from "./pages/Recordings";
import { Settings } from "./pages/Settings";
import { Telemetry } from "./pages/Telemetry";

export interface PageProps { state: State; samples: Live["samples"]; connected: boolean }

const PAGES: { id: string; title: string; render: (props: PageProps) => ReactNode }[] = [
  { id: "overview", title: "Overview", render: (p) => <Overview {...p} /> },
  { id: "mission", title: "Mission Control", render: (p) => <Mission {...p} /> },
  { id: "lab", title: "Simulation Lab", render: (p) => <Lab {...p} /> },
  { id: "telemetry", title: "Telemetry", render: (p) => <Telemetry {...p} /> },
  { id: "comm-lab", title: "Communication Lab", render: (p) => <Communication {...p} /> },
  { id: "broker", title: "MQTT Broker", render: (p) => <Broker {...p} /> },
  { id: "network", title: "Network Monitoring", render: (p) => <Network {...p} /> },
  { id: "faults", title: "Network Fault Testing", render: (p) => <Faults {...p} /> },
  { id: "messages", title: "Message Inspector", render: () => <Messages /> },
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
        <Notice />
        {future ? <FutureModule module={future} /> : state && active.render({ state, samples, connected })}
      </main>
    </div>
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
