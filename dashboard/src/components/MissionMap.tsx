import { useEffect, useMemo, useRef, useState, type PointerEvent } from "react";
import { COLOR, degrees, NAME } from "../format";
import { ROBOT_IDS, type Point, type Robot, type RobotId, type Sample, type Simulation } from "../types";

interface View { x: number; y: number; scale: number } // centre in metres, pixels per metre

const GRID_STEPS = [0.5, 1, 2, 5, 10, 20, 50, 100];
const clamp = (v: number, lo: number, hi: number) => Math.min(hi, Math.max(lo, v));

function fit(points: Point[], width: number, height: number, margin: number): View {
  const xs = points.map((p) => p.x_m), ys = points.map((p) => p.y_m);
  const [x0, x1, y0, y1] = [Math.min(...xs), Math.max(...xs), Math.min(...ys), Math.max(...ys)];
  return {
    x: (x0 + x1) / 2, y: (y0 + y1) / 2,
    scale: clamp(Math.min(width / (x1 - x0 + margin), height / (y1 - y0 + margin)), 2, 200),
  };
}

export function MissionMap(props: {
  robots: Robot[]; samples: Record<RobotId, Sample[]>; area: Simulation["area"];
  selected?: RobotId; draft?: Point | null;
  onSelect?: (id: RobotId) => void; onPick?: (point: Point) => void;
}) {
  const box = useRef<HTMLDivElement>(null);
  const drag = useRef<{ x: number; y: number; view: View; moved: boolean } | null>(null);
  const [size, setSize] = useState({ w: 800, h: 480 });
  const [manual, setManual] = useState<View | null>(null);
  const [cursor, setCursor] = useState<Point | null>(null);
  const { width_m, height_m } = props.area;
  const corners = [{ x_m: -width_m / 2, y_m: -height_m / 2 }, { x_m: width_m / 2, y_m: height_m / 2 }];
  const home = fit(corners, size.w, size.h, 1.6);
  const view = manual ?? home;
  const latest = useRef(view);
  latest.current = view;

  useEffect(() => {
    const element = box.current!;
    const resize = new ResizeObserver(([entry]) =>
      setSize({ w: entry.contentRect.width, h: entry.contentRect.height }));
    resize.observe(element);
    return () => resize.disconnect();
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
    if (!at) return setManual({ ...v, scale });
    const p = toWorld(at.x, at.y, v); // keep the point under the cursor fixed
    setManual({ scale, x: p.x_m - ((p.x_m - v.x) * v.scale) / scale, y: p.y_m - ((p.y_m - v.y) * v.scale) / scale });
  };

  useEffect(() => {
    if (!props.onPick) return;
    const element = box.current!;
    const wheel = (e: WheelEvent) => {
      e.preventDefault();
      zoom(Math.exp(-e.deltaY * 0.0015), { x: e.clientX, y: e.clientY });
    };
    element.addEventListener("wheel", wheel, { passive: false });
    return () => element.removeEventListener("wheel", wheel);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [Boolean(props.onPick)]);

  const grid = useMemo(() => {
    const step = GRID_STEPS.find((s) => s * view.scale >= 36) ?? 100;
    const lines = (centre: number, extent: number) => {
      const half = extent / 2 / view.scale, result: number[] = [];
      for (let v = Math.ceil((centre - half) / step) * step; v <= centre + half; v += step) result.push(v);
      return result;
    };
    return { step, xs: lines(view.x, size.w), ys: lines(view.y, size.h) };
  }, [view.x, view.y, view.scale, size.w, size.h]);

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
    setManual({ ...d.view, x: d.view.x - dx / d.view.scale, y: d.view.y + dy / d.view.scale });
  };
  const up = (e: PointerEvent) => {
    const d = drag.current;
    drag.current = null;
    if (!d || d.moved || !props.onPick) return;
    const p = toWorld(e.clientX, e.clientY);
    props.onPick({ x_m: Math.round(p.x_m * 100) / 100, y_m: Math.round(p.y_m * 100) / 100 });
  };

  const [ax, ay] = toScreen({ x_m: -width_m / 2, y_m: height_m / 2 });
  const interactive = Boolean(props.onPick);
  const label = (v: number) => (grid.step < 1 ? v.toFixed(1) : v.toFixed(0)).replace("-0", "0");

  return (
    <div className={`map ${interactive ? "interactive" : ""}`} ref={box}>
      <svg width={size.w} height={size.h} role="img"
        aria-label="Simulated coordinate view of both robots, in metres"
        {...(interactive ? { onPointerDown: down, onPointerMove: move, onPointerUp: up, onPointerLeave: () => setCursor(null) } : {})}>
        <rect className="outside" width={size.w} height={size.h} />
        <rect className="area" data-testid="map-area" x={ax} y={ay} width={width_m * view.scale} height={height_m * view.scale} />
        {grid.xs.map((x) => {
          const [sx] = toScreen({ x_m: x, y_m: 0 });
          return <line key={x} className={Math.abs(x) < 1e-9 ? "axis" : "grid"} x1={sx} x2={sx} y1={0} y2={size.h} />;
        })}
        {grid.ys.map((y) => {
          const [, sy] = toScreen({ x_m: 0, y_m: y });
          return <line key={y} className={Math.abs(y) < 1e-9 ? "axis" : "grid"} x1={0} x2={size.w} y1={sy} y2={sy} />;
        })}
        {grid.xs.map((x) => <text key={x} x={toScreen({ x_m: x, y_m: 0 })[0] + 4} y={size.h - 6}>{label(x)}</text>)}
        {grid.ys.map((y) => <text key={y} x={5} y={toScreen({ x_m: 0, y_m: y })[1] - 4}>{label(y)}</text>)}

        {ROBOT_IDS.map((id) => (
          <polyline key={id} className="trail" stroke={COLOR[id]} strokeDasharray={id === "R02" ? "7 4" : undefined}
            points={props.samples[id].map((s) => toScreen(s).map((v) => v.toFixed(1)).join(",")).join(" ")} />
        ))}
        {props.robots.map((robot) => robot.target && robot.pose && (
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
        {props.robots.map((robot) => robot.pose && (
          <Marker key={robot.id} robot={robot} at={toScreen(robot.pose)} selected={props.selected === robot.id}
            onSelect={props.onSelect} />
        ))}
      </svg>
      {interactive && (
        <div className="map-tools">
          <button aria-label="Zoom in" onClick={() => zoom(1.35)}>+</button>
          <button aria-label="Zoom out" onClick={() => zoom(1 / 1.35)}>−</button>
          <button onClick={() => {
            const points: Point[] = props.robots.flatMap((r) => [r.pose, r.target].filter((p) => p !== null));
            if (points.length) setManual(fit(points, size.w, size.h, 3));
          }}>Fit robots</button>
          <button onClick={() => setManual(null)}>Reset view</button>
        </div>
      )}
      <p className="map-note">
        Simulated coordinates in metres, not a SLAM map. Markers are not to scale.
        {cursor && <b> {cursor.x_m.toFixed(2)}, {cursor.y_m.toFixed(2)} m</b>}
      </p>
    </div>
  );
}

const Target = ({ at: [x, y] }: { at: [number, number] }) => (
  <g className="target" transform={`translate(${x} ${y})`}>
    <circle r={9} /><path d="M-14 0H-5M14 0H5M0 -14V-5M0 14V5" />
  </g>
);

function Marker(props: {
  robot: Robot; at: [number, number]; selected: boolean; onSelect?: (id: RobotId) => void;
}) {
  const { robot, at: [x, y] } = props;
  const size = robot.id === "R01" ? 1.25 : 0.95;
  return (
    <g className={`marker ${robot.data === "fresh" ? "" : "dim"}`} transform={`translate(${x} ${y})`}
      data-testid={`marker-${robot.id}`} data-x={robot.pose!.x_m} data-y={robot.pose!.y_m}
      onPointerDown={props.onSelect && ((e) => { e.stopPropagation(); props.onSelect!(robot.id); })}>
      {props.selected && <circle className="selected" r={25} stroke={COLOR[robot.id]} />}
      <g transform={`rotate(${-degrees(robot.pose!.yaw_rad)}) scale(${size})`}>
        {robot.id === "R01"
          ? <path d="M-11 -9H6L15 0L6 9H-11Z" fill={COLOR.R01} />
          : <path d="M-10 -9L15 0L-10 9L-5 0Z" fill={COLOR.R02} />}
      </g>
      <text y={34} textAnchor="middle">{NAME[robot.id]}{robot.power === "off" ? " (off)" : ""}</text>
    </g>
  );
}
