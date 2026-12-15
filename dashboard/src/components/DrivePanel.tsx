import { useEffect, useRef, useState, type PointerEvent } from "react";
import { post, sendCommand } from "../api";
import { MOVEMENT, num } from "../format";
import type { Point, Robot } from "../types";
import { NumberField, Status } from "./ui";

const LEASE_S = 0.8;
const RENEW_EVERY_MS = 250;
const TAP_MS = 250;

type Direction = "forward" | "backward" | "left" | "right";

/**
 * Hold to drive. Every movement has a lease; if the browser stops renewing it for any reason, the
 * robot stops by itself. A short tap sends one lease and lets it run out.
 */
function useHoldToDrive(robot: Robot, simSpeed: number) {
  const held = useRef<{ timer: number; since: number } | null>(null);
  const lease = Math.min(5, LEASE_S * Math.max(1, simSpeed));

  const start = async (direction: Direction) => {
    if (held.current) return;
    const hold = { timer: 0, since: performance.now() };
    held.current = hold;
    const command = await sendCommand(robot.id, "MOVE", { direction, lease_s: lease });
    if (!command || command.status === "rejected" || held.current !== hold) return;
    hold.timer = window.setInterval(() => post("/commands", {
      robot_id: robot.id, name: "RENEW_LEASE", params: { move_command_id: command.id, lease_s: lease },
    }), RENEW_EVERY_MS);
  };

  const end = () => {
    const hold = held.current;
    if (!hold) return;
    held.current = null;
    clearInterval(hold.timer);
    if (performance.now() - hold.since > TAP_MS) sendCommand(robot.id, "STOP");
  };

  useEffect(() => {
    window.addEventListener("blur", end);
    return () => { window.removeEventListener("blur", end); end(); };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [robot.id]);

  return { start, end, tap: (direction: Direction) => sendCommand(robot.id, "MOVE", { direction, lease_s: lease }) };
}

export function DrivePanel(props: { robot: Robot; simSpeed: number; disabled: boolean }) {
  const { robot } = props;
  const drive = useHoldToDrive(robot, props.simSpeed);
  const off = props.disabled || robot.power !== "on";
  // The robot refuses manual motion during a running mission; the pads say so before it has to.
  const running = robot.mission?.state === "RUNNING";
  const [speed, setSpeed] = useState<number | null>(null); // null: show the robot's own value
  const reported = robot.target_speed_mps ?? 0.5;

  useEffect(() => setSpeed(null), [robot.id, reported]);

  const pad = (direction: Direction, label: string, arrow: string) => (
    <button className={`pad ${direction}`} disabled={off || running} aria-label={label} title={`${label}. Hold to keep moving.`}
      onPointerDown={(e: PointerEvent<HTMLButtonElement>) => {
        if (e.button !== 0) return;
        e.currentTarget.setPointerCapture?.(e.pointerId);
        drive.start(direction);
      }}
      onPointerUp={drive.end} onPointerCancel={drive.end}
      onClick={(e) => { if (e.detail === 0) drive.tap(direction); }}>
      {arrow}
    </button>
  );
  const commit = () => { if (speed !== null && speed !== reported) sendCommand(robot.id, "SET_SPEED", { speed_mps: speed }); };

  return (
    <div className="drive">
      <div className="pads">
        {pad("forward", "Forward", "▲")}
        {pad("left", "Rotate left", "⟲")}
        <button className="pad stop" disabled={off} onClick={() => sendCommand(robot.id, "STOP")}>STOP</button>
        {pad("right", "Rotate right", "⟳")}
        {pad("backward", "Backward", "▼")}
      </div>

      <label className="field speed">
        <span>Target speed <b>{num(speed ?? reported)} m/s</b></span>
        <input type="range" aria-label="Target speed" min={0.05} max={robot.max_speed_mps} step={0.05} disabled={off}
          value={speed ?? reported} onChange={(e) => setSpeed(e.target.valueAsNumber)}
          onPointerUp={commit} onKeyUp={commit} />
      </label>

      {running && (
        <p className="callout" data-testid="mission-lock">
          A waypoint mission is driving {robot.name}. Pause it to take manual control; STOP always works.{" "}
          <button type="button" disabled={off}
            onClick={() => sendCommand(robot.id, "MISSION_PAUSE", { plan_id: robot.mission!.plan_id })}>
            Pause mission
          </button>
        </p>
      )}

      <p className="progress" data-testid="progress">
        <Status tone={robot.movement && robot.movement !== "stationary" ? "info" : "idle"}>
          {robot.movement ? MOVEMENT[robot.movement] : "No data"}
        </Status>
        {robot.target && robot.movement !== "mission" && <span>({robot.target.x_m}, {robot.target.y_m}) m, <b>{num(robot.remaining_m)} m</b> left</span>}
      </p>

      <button className="power" disabled={props.disabled || robot.power === "unknown"}
        onClick={() => post(`/robots/${robot.id}/power`, { on: robot.power !== "on" })}>
        {robot.power === "on" ? `Switch ${robot.name} off` : `Switch ${robot.name} on`}
      </button>
    </div>
  );
}

/** Single Go To: one target, sent only when the operator presses the button. */
export function GoToForm(props: { robot: Robot; disabled: boolean; draft: Point | null; setDraft: (p: Point | null) => void }) {
  const { robot, draft, setDraft } = props;
  const off = props.disabled || robot.power !== "on";
  return (
    <form className="goto" onSubmit={(e) => {
      e.preventDefault();
      if (draft) sendCommand(robot.id, "GO_TO", draft).then((c) => { if (c && c.status !== "rejected") setDraft(null); });
    }}>
      <NumberField label="Target X" unit="m" step={0.1} value={draft?.x_m ?? null}
        onChange={(x) => x !== null && setDraft({ x_m: x, y_m: draft?.y_m ?? 0 })} />
      <NumberField label="Target Y" unit="m" step={0.1} value={draft?.y_m ?? null}
        onChange={(y) => y !== null && setDraft({ x_m: draft?.x_m ?? 0, y_m: y })} />
      <button className="primary" disabled={off || !draft}>Go to target</button>
      {draft && <button type="button" onClick={() => setDraft(null)}>Clear</button>}
    </form>

  );
}
