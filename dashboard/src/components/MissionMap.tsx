import { useEffect, useMemo, useRef, useState, type PointerEvent } from "react";
import { COLOR, degrees, NAME } from "../format";
import { useGeometry } from "../geometry";
import { isLive } from "../mission";
import {
  ROBOT_IDS, type EnvironmentView, type PlannedWaypoint, type Point, type ReportedWaypoint, type Robot, type RobotId, type Sample, type SemanticEntry, type Simulation, type SortieView,
} from "../types";

interface View { x: number; y: number; scale: number } // centre in metres, pixels per metre

/** Where map data comes from. Today only the simulator; a ROS 2 source would fill the same fields
 *  from /map and /tf (frame, origin, resolution) and add occupancy and sensor layers. */
export interface MapFrame {
  frame_id: string; source: "simulated" | "ros2"; origin: Point; resolution_m: number | null;
}
export const SIM_FRAME: MapFrame = { frame_id: "sim_world", source: "simulated", origin: { x_m: 0, y_m: 0 }, resolution_m: null };

export type LinkState = "ok" | "lost" | "off" | "unknown";

const LAYERS = {
  robots: "Robot positions", headings: "Robot headings", labels: "Robot labels", trails: "Travelled paths",
  routes: "Planned routes", waypoints: "Waypoints", targets: "Active targets", boundary: "Operating area",
  grid: "Coordinate grid", links: "Communication state",
  floorplan: "Floor plan (imported map)", rooms: "Room names", navpaths: "Robots' own planned paths",
  discovered: "Discovered map (robots' own sensing)",
  semantic: "Semantic observations",
} as const;
export type Layer = keyof typeof LAYERS;
/** Layers that need data ATHAR does not have yet. They stay switched off and say why. */
const FUTURE_LAYERS = [
  "Occupancy grid (SLAM)", "LiDAR scan", "Obstacles",
  "Radio coverage",
];
const ALL_ON = Object.fromEntries(Object.keys(LAYERS).map((k) => [k, true])) as Record<Layer, boolean>;
const STORED = "athar.map.layers";
function storedLayers(): Record<Layer, boolean> {
  try { return { ...ALL_ON, ...JSON.parse(localStorage.getItem(STORED) ?? "{}") }; } catch { return ALL_ON; }
}

const GRID_STEPS = [0.5, 1, 2, 5, 10, 20, 50, 100];
const SCALE_STEPS = [0.25, 0.5, 1, 2, 5, 10, 20, 50, 100];
const clamp = (v: number, lo: number, hi: number) => Math.min(hi, Math.max(lo, v));

function fit(points: Point[], width: number, height: number, margin: number): View {
  const xs = points.map((p) => p.x_m), ys = points.map((p) => p.y_m);
  const [x0, x1, y0, y1] = [Math.min(...xs), Math.max(...xs), Math.min(...ys), Math.max(...ys)];
  return {
    x: (x0 + x1) / 2, y: (y0 + y1) / 2,
    scale: clamp(Math.min(width / (x1 - x0 + margin), height / (y1 - y0 + margin)), 2, 200),
  };
}

/** The one map of the dashboard: Overview, Mission Control and the Communication Lab all use it.
 *  It only draws what robots report and what the operator plans; it never moves a robot. */
export function MissionMap(props: {
  robots: Robot[]; samples: Record<RobotId, Sample[]>; area: Simulation["area"];
  selected?: RobotId; draft?: Point | null;
  onSelect?: (id: RobotId) => void; onPick?: (point: Point) => void;
  /** Waypoints being planned: a new route ("draft") or new pending order for a live mission ("edit"). */
  plan?: { robot: RobotId; kind: "draft" | "edit"; points: PlannedWaypoint[] } | null;
  selectedWaypoint?: string | null; onSelectWaypoint?: (id: string) => void;
  links?: Partial<Record<RobotId, LinkState>>; frame?: MapFrame; compact?: boolean;
  /** Operational Rescue: draws a docked Sfaroot inside Jaafar and the hatch exit point. */
  sortie?: SortieView | null;
  /** The inserted map: drawn from its own metric geometry (ATH-501). */
  environment?: EnvironmentView | null;
  /** What the robots mapped themselves (ATH-502): an image of a discovered-map layer and its bounds. */
  discovered?: { url: string; bounds: [number, number, number, number] } | null;
  /** What the robots concluded they saw (ATH-602): never ground truth. */
  semantic?: SemanticEntry[] | null;
  /** UNKNOWN ENVIRONMENT hides the floor plan (ground truth) unless the engineer reveals it. */
  revealTruth?: boolean;
}) {
  const geometry = useGeometry(props.environment?.map_id);
  const box = useRef<HTMLDivElement>(null);
  const drag = useRef<{ x: number; y: number; view: View; moved: boolean } | null>(null);
  const [size, setSize] = useState({ w: 800, h: 480 });
  const [manual, setManual] = useState<View | null>(null);
  const [cursor, setCursor] = useState<Point | null>(null);
  const [follow, setFollow] = useState<RobotId | null>(null);
  const [layers, setLayers] = useState(storedLayers);
  const [menu, setMenu] = useState(false);
  const [full, setFull] = useState(false);
  const frame = props.frame ?? SIM_FRAME;
  const report = props.sortie?.report;
  const docked = report?.lock === "engaged" ? props.sortie?.docked_pose ?? null : null;
  const exit = report?.exit ?? null;
  const { width_m, height_m } = props.area;
  const corners = [{ x_m: -width_m / 2, y_m: -height_m / 2 }, { x_m: width_m / 2, y_m: height_m / 2 }];
  const home = fit(corners, size.w, size.h, 1.6);
  const followed = follow ? props.robots.find((r) => r.id === follow)?.pose : null;
  const base = manual ?? home;
  const view = followed ? { ...base, x: followed.x_m, y: followed.y_m } : base;
  const latest = useRef(view);
  latest.current = view;
  const on = (layer: Layer) => layers[layer];
  const toggle = (layer: Layer) => setLayers((all) => {
    const next = { ...all, [layer]: !all[layer] };
    localStorage.setItem(STORED, JSON.stringify(next));
    return next;
  });

  useEffect(() => {
    const element = box.current!;
    const resize = new ResizeObserver(([entry]) =>
      setSize({ w: entry.contentRect.width, h: entry.contentRect.height }));
    resize.observe(element);
    const screen = () => setFull(document.fullscreenElement === element);
    document.addEventListener("fullscreenchange", screen);
    return () => { resize.disconnect(); document.removeEventListener("fullscreenchange", screen); };
  }, []);

  const toScreen = (p: Point): [number, number] =>
    [size.w / 2 + (p.x_m - view.x) * view.scale, size.h / 2 - (p.y_m - view.y) * view.scale];

  const toWorld = (clientX: number, clientY: number, v = view): Point => {
    const rect = box.current!.getBoundingClientRect();
    return {
      x_m: v.x + (clientX - rect.left - rect.width / 2) / v.scale,
      y_m: v.y - (clientY - rect.top - rect.height / 2) / v.scale,
    };
  };

  const zoom = (factor: number, at?: { x: number; y: number }) => {
    const v = latest.current;
    const scale = clamp(v.scale * factor, 2, 200);
    if (!at || follow) return setManual({ ...v, scale });
    const p = toWorld(at.x, at.y, v); // keep the point under the cursor fixed
    setManual({ scale, x: p.x_m - ((p.x_m - v.x) * v.scale) / scale, y: p.y_m - ((p.y_m - v.y) * v.scale) / scale });
  };

  useEffect(() => {
    const element = box.current!;
    const wheel = (e: WheelEvent) => {
      if (props.compact && !e.ctrlKey) return; // small maps keep page scrolling; Ctrl + wheel zooms
      e.preventDefault();
      zoom(Math.exp(-e.deltaY * 0.0015), { x: e.clientX, y: e.clientY });
    };
    element.addEventListener("wheel", wheel, { passive: false });
    return () => element.removeEventListener("wheel", wheel);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [props.compact, follow]);

  const grid = useMemo(() => {
    const step = GRID_STEPS.find((s) => s * view.scale >= 36) ?? 100;
    const lines = (centre: number, extent: number) => {
      const half = extent / 2 / view.scale, result: number[] = [];
      for (let v = Math.ceil((centre - half) / step) * step; v <= centre + half; v += step) result.push(v);
      return result;
    };
    return { step, xs: lines(view.x, size.w), ys: lines(view.y, size.h) };
  }, [view.x, view.y, view.scale, size.w, size.h]);
  const bar = SCALE_STEPS.find((s) => s * view.scale >= 60) ?? 100;

  const down = (e: PointerEvent) => {
    if (e.button !== 0) return;
    (e.currentTarget as Element).setPointerCapture?.(e.pointerId);
    drag.current = { x: e.clientX, y: e.clientY, view, moved: false };
  };
  const move = (e: PointerEvent) => {
    setCursor(toWorld(e.clientX, e.clientY));
    const d = drag.current;
    if (!d) return;
    const dx = e.clientX - d.x, dy = e.clientY - d.y;
    if (!d.moved && Math.hypot(dx, dy) < 5) return;
    d.moved = true;
    setFollow(null); // dragging the map ends follow mode
    setManual({ ...d.view, x: d.view.x - dx / d.view.scale, y: d.view.y + dy / d.view.scale });
  };
  const up = (e: PointerEvent) => {
    const d = drag.current;
    drag.current = null;
    if (!d || d.moved || !props.onPick) return;
    const p = toWorld(e.clientX, e.clientY);
    props.onPick({ x_m: Math.round(p.x_m * 100) / 100, y_m: Math.round(p.y_m * 100) / 100 });
  };

  const fitTo = (points: Point[]) => { if (points.length) { setFollow(null); setManual(fit(points, size.w, size.h, 3)); } };
  const missionPoints = (): Point[] => {
    const robot = props.robots.find((r) => r.id === (props.plan?.robot ?? props.selected));
    return [...(props.plan?.points ?? []), ...(robot?.mission?.waypoints ?? []), ...(robot?.pose ? [robot.pose] : [])];
  };

  const [ax, ay] = toScreen({ x_m: -width_m / 2, y_m: height_m / 2 });
  const interactive = Boolean(props.onPick);
  // "-0.0" becomes "0"; "-0.5" stays negative (an earlier version dropped the sign).
  const label = (v: number) => (grid.step < 1 ? v.toFixed(1) : v.toFixed(0)).replace(/^-0(\.0)?$/, "0");
  const showLegend = !props.compact && (props.plan?.points.length || props.robots.some((r) => r.mission));

  return (
    <div className={`map ${interactive ? "interactive" : ""} ${full ? "full" : ""}`} ref={box} data-testid="map"
      data-follow={follow ?? ""} data-scale={view.scale.toFixed(3)}>
      <svg width={size.w} height={size.h} role="img"
        aria-label="Simulated coordinate view of both robots, in metres"
        onPointerDown={down} onPointerMove={move} onPointerUp={up} onPointerLeave={() => { setCursor(null); drag.current = null; }}>
        <rect className="outside" width={size.w} height={size.h} />
        <rect className={`area ${on("boundary") ? "" : "plain"}`} data-testid="map-area" x={ax} y={ay}
          width={width_m * view.scale} height={height_m * view.scale} />
        {on("grid") && <>
          {grid.xs.map((x) => {
            const [sx] = toScreen({ x_m: x, y_m: 0 });
            return <line key={x} className={Math.abs(x) < 1e-9 ? "axis" : "grid"} x1={sx} x2={sx} y1={0} y2={size.h} />;
          })}
          {grid.ys.map((y) => {
            const [, sy] = toScreen({ x_m: 0, y_m: y });
            return <line key={y} className={Math.abs(y) < 1e-9 ? "axis" : "grid"} x1={0} x2={size.w} y1={sy} y2={sy} />;
          })}
          {grid.xs.map((x) => <text key={x} className="tick" x={toScreen({ x_m: x, y_m: 0 })[0] + 4} y={size.h - 6}>{label(x)}</text>)}
          {grid.ys.map((y) => <text key={y} className="tick" x={5} y={toScreen({ x_m: 0, y_m: y })[1] - 4}>{label(y)}</text>)}
        </>}

        {props.discovered && on("discovered") && (() => {
          const [x0, y0, x1, y1] = props.discovered.bounds;
          const [sx, sy] = toScreen({ x_m: x0, y_m: y1 });
          return <image className="discovered" data-testid="discovered-map" href={props.discovered.url} x={sx} y={sy}
            width={(x1 - x0) * view.scale} height={(y1 - y0) * view.scale} preserveAspectRatio="none" />;
        })()}
        {geometry && on("floorplan") && (props.environment?.knowledge !== "unknown" || props.revealTruth) && (
          <g className="floorplan" data-testid="floorplan">
            {geometry.outline && (
              <polygon className="outline" points={geometry.outline.map(([x, y]) => toScreen({ x_m: x, y_m: y }).join(",")).join(" ")} />
            )}
            {geometry.rooms.map((r) => (
              <polygon key={r.id} className="room" points={r.polygon.map(([x, y]) => toScreen({ x_m: x, y_m: y }).join(",")).join(" ")} />
            ))}
            {geometry.obstacles.map((o) => (
              <polygon key={o.id} className={`obstacle ${o.kind}`} data-testid={`obstacle-${o.id}`}
                points={o.polygon.map(([x, y]) => toScreen({ x_m: x, y_m: y }).join(",")).join(" ")}>
                <title>{o.kind}; height {o.height.value ?? "unknown"}</title>
              </polygon>
            ))}
            {geometry.walls.map((w) => {
              if (w.polygon) {
                return <polygon key={w.id} className="wall-shape"
                  points={w.polygon.map(([x, y]) => toScreen({ x_m: x, y_m: y }).join(",")).join(" ")} />;
              }
              const [x1, y1] = toScreen({ x_m: w.a[0], y_m: w.a[1] });
              const [x2, y2] = toScreen({ x_m: w.b[0], y_m: w.b[1] });
              return <line key={w.id} className="wall" x1={x1} y1={y1} x2={x2} y2={y2}
                strokeWidth={Math.max(1.5, (w.thickness.value ?? 0.1) * view.scale)} />;
            })}
            {geometry.openings.map((o) => {
              const [x1, y1] = toScreen({ x_m: o.a[0], y_m: o.a[1] });
              const [x2, y2] = toScreen({ x_m: o.b[0], y_m: o.b[1] });
              return <line key={o.id} className={`opening ${o.kind}`} x1={x1} y1={y1} x2={x2} y2={y2}
                strokeWidth={Math.max(3, 0.32 * view.scale)}>
                <title>{o.kind}, {o.width.value ?? "?"} m ({o.width.basis})</title>
              </line>;
            })}
            {on("rooms") && geometry.rooms.map((r) => {
              const cx = r.polygon.reduce((s, p) => s + p[0], 0) / r.polygon.length;
              const cy = r.polygon.reduce((s, p) => s + p[1], 0) / r.polygon.length;
              const [sx, sy] = toScreen({ x_m: cx, y_m: cy });
              return <text key={r.id} className="room-name" x={sx} y={sy} textAnchor="middle">{r.name}</text>;
            })}
          </g>
        )}
        {on("navpaths") && props.robots.map((robot) => robot.nav && robot.pose && robot.nav.path.length > 0 && (
          <polyline key={`nav-${robot.id}`} className="navpath" stroke={COLOR[robot.id]} data-testid={`navpath-${robot.id}`}
            points={[[robot.pose.x_m, robot.pose.y_m], ...robot.nav.path]
              .map(([x, y]) => toScreen({ x_m: x, y_m: y }).map((v) => v.toFixed(1)).join(",")).join(" ")} />
        ))}

        {on("trails") && ROBOT_IDS.map((id) => (
          <polyline key={id} className="trail" stroke={COLOR[id]} data-testid={`trail-${id}`}
            points={props.samples[id].map((s) => toScreen(s).map((v) => v.toFixed(1)).join(",")).join(" ")} />
        ))}
        {props.robots.map((robot) => robot.mission && (
          <LiveMission key={`m-${robot.id}`} robot={robot} toScreen={toScreen} routes={on("routes")} points={on("waypoints")}
            replacing={props.plan?.kind === "edit" && props.plan.robot === robot.id}
            selected={props.selectedWaypoint} onSelect={props.onSelectWaypoint} />
        ))}
        {props.plan && props.plan.points.length > 0 && (
          <PlannedRoute plan={props.plan} robots={props.robots} toScreen={toScreen}
            selected={props.selectedWaypoint} onSelect={props.onSelectWaypoint} />
        )}
        {on("targets") && props.robots.map((robot) => robot.target && robot.pose && robot.movement !== "mission" && (
          <g key={robot.id} stroke={COLOR[robot.id]} data-testid={`target-${robot.id}`}>
            <line className="route" x1={toScreen(robot.pose)[0]} y1={toScreen(robot.pose)[1]}
              x2={toScreen(robot.target)[0]} y2={toScreen(robot.target)[1]} />
            <Target at={toScreen(robot.target)} />
          </g>
        ))}
        {props.draft && (
          <g className="draft" data-testid="draft-target">
            <Target at={toScreen(props.draft)} />
            <text x={toScreen(props.draft)[0] + 14} y={toScreen(props.draft)[1] - 10}>
              {props.draft.x_m}, {props.draft.y_m}
            </text>
          </g>
        )}
        {exit && (
          <g className="hatch-exit" transform={`translate(${toScreen(exit).join(" ")})`} data-testid="hatch-exit">
            <title>Rear hatch exit and docking approach point (simulated geometry)</title>
            <path d="M-5 -5L5 5M-5 5L5 -5" />
            {on("labels") && <text y={-9} textAnchor="middle">hatch</text>}
          </g>
        )}
        {props.semantic && on("semantic") && props.semantic.map((e) => {
          const [sx, sy] = toScreen({ x_m: e.x_m, y_m: e.y_m });
          const shape = e.class === "person" ? <circle r={7} /> : e.class === "hazard"
            ? <path d="M0 -8L7.5 6H-7.5Z" /> : <rect x={-6} y={-6} width={12} height={12} />;
          return <g key={e.id} className={`semantic ${e.class} ${e.status} ${e.review?.verdict ?? ""}`}
            transform={`translate(${sx} ${sy})`} data-testid={`semantic-${e.id}`}>
            {shape}<text x={10} y={4}>{e.label}{e.status === "candidate" ? "?" : ""}{e.source === "hardware" ? " (hardware)" : ""}</text>
          </g>;
        })}
        {on("robots") && props.robots.map((robot) => robot.pose && !(robot.id === "R02" && docked) && (
          <Marker key={robot.id} robot={robot} at={toScreen(robot.pose)} selected={props.selected === robot.id}
            heading={on("headings")} label={on("labels")} link={on("links") ? props.links?.[robot.id] : undefined}
            onSelect={props.onSelect} />
        ))}
        {on("robots") && docked && (
          <g className="docked" transform={`translate(${toScreen(docked).join(" ")})`} data-testid="marker-R02-docked"
            data-x={docked.x_m} data-y={docked.y_m}>
            <title>Sfaroot docked in Jaafar's bay; position derived from Jaafar's telemetry</title>
            <g transform={`rotate(${-degrees(docked.yaw_rad)}) scale(0.55)`}>
              <rect x={-11} y={-8} width={20} height={16} rx={4} />
              <path d="M9 -5L15 0L9 5Z" />
            </g>
            {on("labels") && <text y={-20} textAnchor="middle">Sfaroot docked</text>}
          </g>
        )}
        <g className="scale" transform={`translate(${on("grid") ? 40 : 14} ${size.h - (on("grid") ? 34 : 20)})`} data-testid="scale-bar"
          data-metres={bar}>
          <path d={`M0 -5V0H${bar * view.scale}V-5`} />
          <text x={bar * view.scale + 6} y={0}>{bar} m</text>
        </g>
        {!props.compact && (
          <g className="compass" transform={`translate(${size.w - 52} ${size.h - 58})`} aria-hidden>
            <path d="M0 0H22M18 -4L22 0L18 4M0 0V-22M-4 -18L0 -22L4 -18" />
            <text x={24} y={4}>+x</text><text x={-6} y={-26}>+y</text>
          </g>
        )}
      </svg>
      <div className="map-tools">
        {!props.compact && (
          <div className="map-follow" role="radiogroup" aria-label="Follow a robot">
            {[null, ...ROBOT_IDS].map((id) => (
              <button key={id ?? "free"} role="radio" aria-checked={follow === id}
                onClick={() => { setFollow(id); if (!manual) setManual(home); }}>
                {id ? `Follow ${NAME[id]}` : "Free"}
              </button>
            ))}
          </div>
        )}
        <button aria-label="Zoom in" onClick={() => zoom(1.35)}>+</button>
        <button aria-label="Zoom out" onClick={() => zoom(1 / 1.35)}>−</button>
        <button onClick={() => fitTo(props.robots.flatMap((r) => [r.pose, r.target, ...(r.mission?.waypoints ?? [])]
          .filter((p) => p !== null)).concat(props.plan?.points ?? []))}>Fit all</button>
        {!props.compact && <button onClick={() => fitTo(missionPoints())}>Fit mission</button>}
        <button onClick={() => { setFollow(null); setManual(null); }}>Reset view</button>
        <span className="layers-anchor">
          <button aria-pressed={menu} onClick={() => setMenu(!menu)}>Layers</button>
          {menu && (
            <div className="map-layers" role="group" aria-label="Map layers">
              {(Object.keys(LAYERS) as Layer[]).map((layer) => (
                <label key={layer}><input type="checkbox" checked={layers[layer]} onChange={() => toggle(layer)} /> {LAYERS[layer]}</label>
              ))}
              <p>Not available until real sensor data exists:</p>
              {FUTURE_LAYERS.map((name) => (
                <label key={name} className="future"><input type="checkbox" checked={false} disabled /> {name}</label>
              ))}
            </div>
          )}
        </span>
        <button aria-label={full ? "Leave fullscreen" : "Fullscreen map"}
          onClick={() => (full ? document.exitFullscreen() : box.current!.requestFullscreen?.())}>{full ? "Exit" : "⛶"}</button>
      </div>
      {showLegend && (
        <p className="map-legend" data-testid="map-legend">
          <span><i className="line planned" />Planned route</span>
          <span><i className="line draft" />Draft or edit</span>
          <span><i className="line travelled" />Travelled</span>
          <span><i className="dot active" />Active</span>
          <span><i className="dot pending" />Pending</span>
          <span><i className="dot reached" />Reached</span>
          <span><i className="dot skipped" />Skipped, cancelled</span>
        </p>
      )}
      <p className="map-note" data-testid="map-frame">
        <span className="badge">{frame.source === "simulated" ? "SIMULATED" : "ROS 2"}</span>
        {" "}frame {frame.frame_id}, metres, not a SLAM map. Markers are not to scale.
        {cursor && <b data-testid="cursor"> {cursor.x_m.toFixed(2)}, {cursor.y_m.toFixed(2)} m</b>}
      </p>
    </div>
  );
}

const Target = ({ at: [x, y] }: { at: [number, number] }) => (
  <g className="target" transform={`translate(${x} ${y})`}>
    <circle r={9} /><path d="M-14 0H-5M14 0H5M0 -14V-5M0 14V5" />
  </g>
);

const LINK_TEXT: Record<LinkState, string> = { ok: "connected", lost: "link lost", off: "powered off", unknown: "no data" };

function Marker(props: {
  robot: Robot; at: [number, number]; selected: boolean; heading: boolean; label: boolean; link?: LinkState;
  onSelect?: (id: RobotId) => void;
}) {
  const { robot, at: [x, y] } = props;
  const size = robot.id === "R01" ? 1.2 : 0.9; // Jaafar carries Sfaroot, so it is drawn larger
  const color = COLOR[robot.id];
  return (
    <g className={`marker ${robot.data === "fresh" ? "" : "dim"}`} transform={`translate(${x} ${y})`}
      data-testid={`marker-${robot.id}`} data-x={robot.pose!.x_m} data-y={robot.pose!.y_m}
      onPointerDown={props.onSelect && ((e) => { e.stopPropagation(); props.onSelect!(robot.id); })}>
      <title>{`${NAME[robot.id]} (${robot.id}), heading ${degrees(robot.pose!.yaw_rad).toFixed(0)}°`}</title>
      {props.selected && <circle className="selected" r={24} stroke={color} />}
      <g transform={`rotate(${-degrees(robot.pose!.yaw_rad)}) scale(${size})`}>
        <rect className="body" x={-11} y={-8} width={20} height={16} rx={4} fill={color} />
        <rect className="track" x={-12} y={-11} width={22} height={3} rx={1.5} />
        <rect className="track" x={-12} y={8} width={22} height={3} rx={1.5} />
        <path className="nose" d="M9 -5L15 0L9 5Z" fill={color} />
        {props.heading && <line className="heading" x1={15} y1={0} x2={30} y2={0} stroke={color} />}
      </g>
      {props.link && (
        <circle className={`link ${props.link}`} cx={13} cy={-13} r={4} data-testid={`link-${robot.id}`}>
          <title>{`MQTT: ${LINK_TEXT[props.link]}`}</title>
        </circle>
      )}
      {props.label && <text y={32} textAnchor="middle">{NAME[robot.id]}{robot.power === "off" ? " (off)" : ""}</text>}
    </g>
  );
}

type ToScreen = (p: Point) => [number, number];
const path = (points: [number, number][]) => points.map(([x, y]) => `${x.toFixed(1)},${y.toFixed(1)}`).join(" ");

/** Order numbers for waypoints that are still part of the route; cancelled ones show a cross. */
function numbering(points: ReportedWaypoint[]): Map<string, string> {
  const labels = new Map<string, string>();
  let n = 0;
  const order = [
    ...points.filter((w) => ["reached", "skipped", "failed"].includes(w.status))
      .sort((a, b) => (a.at_s ?? 0) - (b.at_s ?? 0)),
    ...points.filter((w) => w.status === "active"),
    ...points.filter((w) => w.status === "pending"),
  ];
  for (const w of order) labels.set(w.waypoint_id, String(++n));
  for (const w of points) if (!labels.has(w.waypoint_id)) labels.set(w.waypoint_id, "×");
  return labels;
}

function LiveMission(props: {
  robot: Robot; toScreen: ToScreen; replacing: boolean; routes: boolean; points: boolean;
  selected?: string | null; onSelect?: (id: string) => void;
}) {
  const { robot, toScreen } = props;
  const mission = robot.mission!;
  const labels = numbering(mission.waypoints);
  const ahead = mission.waypoints.filter((w) => w.status === "active" || (!props.replacing && w.status === "pending"));
  const line = isLive(mission) && robot.pose ? [toScreen(robot.pose), ...ahead.map(toScreen)] : [];
  return (
    <g className={`live-mission ${robot.id}`} data-testid={`mission-${robot.id}`} data-state={mission.state}>
      {props.routes && line.length > 1 && <polyline className="planned" stroke={COLOR[robot.id]} points={path(line)} />}
      {props.points && mission.waypoints.map((w) => (props.replacing && w.status === "pending") ? null : (
        <WaypointMark key={w.waypoint_id} id={w.waypoint_id} at={toScreen(w)} label={labels.get(w.waypoint_id)!}
          status={w.status} color={COLOR[robot.id]} selected={props.selected === w.waypoint_id} onSelect={props.onSelect} />
      ))}
    </g>
  );
}

function PlannedRoute(props: {
  plan: NonNullable<Parameters<typeof MissionMap>[0]["plan"]>; robots: Robot[]; toScreen: ToScreen;
  selected?: string | null; onSelect?: (id: string) => void;
}) {
  const { plan, toScreen } = props;
  const robot = props.robots.find((r) => r.id === plan.robot);
  const mission = robot?.mission;
  // An edit continues from the active waypoint; a draft starts where the robot is now.
  const active = plan.kind === "edit" ? mission?.waypoints.find((w) => w.status === "active") : null;
  const origin = active ?? robot?.pose;
  const offset = plan.kind === "edit" && mission ? mission.waypoints.filter((w) => !["pending", "cancelled"].includes(w.status)).length : 0;
  const line = [...(origin ? [toScreen(origin)] : []), ...plan.points.map(toScreen)];
  return (
    <g className={`plan ${plan.kind}`} data-testid={`plan-${plan.kind}`}>
      {line.length > 1 && <polyline className="draft-line" points={path(line)} />}
      {plan.points.map((w, i) => (
        <WaypointMark key={w.waypoint_id} id={w.waypoint_id} at={toScreen(w)} label={String(offset + i + 1)} status="draft"
          color="#ffd98a" selected={props.selected === w.waypoint_id} onSelect={props.onSelect} />
      ))}
    </g>
  );
}

function WaypointMark(props: {
  id: string; at: [number, number]; label: string; status: ReportedWaypoint["status"] | "draft"; color: string;
  selected: boolean; onSelect?: (id: string) => void;
}) {
  const [x, y] = props.at;
  return (
    <g className={`waypoint ${props.status}`} transform={`translate(${x} ${y})`} data-testid={`waypoint-${props.id}`}
      data-status={props.status} data-label={props.label}
      onPointerDown={props.onSelect && ((e) => { e.stopPropagation(); props.onSelect!(props.id); })}>
      <title>{`${props.id}: ${props.status}`}</title>
      {props.selected && <circle className="chosen" r={16} />}
      {props.status === "active" && <circle className="halo" r={14} stroke={props.color} />}
      <circle r={10} stroke={props.color} fill={props.status === "active" ? props.color : undefined} />
      <text textAnchor="middle" dy="0.35em">{props.status === "reached" ? "✓" : props.label}</text>
      {props.status === "reached" && <text className="num" x={12} y={-9}>{props.label}</text>}
    </g>
  );
}
