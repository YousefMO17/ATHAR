import { age, degrees, MOVEMENT, num } from "../format";
import type { Robot } from "../types";
import { Status, Value, type Tone } from "./ui";

const DATA: Record<Robot["data"], [Tone, string]> = {
  fresh: ["good", "Live data"], stale: ["warn", "Stale data"],
  off: ["idle", "No data, robot is off"], unavailable: ["bad", "Data unavailable"],
};

export function RobotStatus({ robot }: { robot: Robot }) {
  const process = robot.process.status;
  return (
    <div className="badges">
      <span className={`source ${robot.source}`}>
        {robot.source === "simulated" ? "Virtual" : robot.source === "physical" ? "Physical" : "Synthetic"}
      </span>
      <Status tone={process === "running" ? "good" : "bad"}>Process {process}</Status>
      <Status tone={robot.power === "on" ? "good" : robot.power === "off" ? "idle" : "bad"}>
        {robot.power === "unknown" ? "Power unknown" : robot.expected_off ? "Docked, powered off" : `Powered ${robot.power}`}
      </Status>
      <Status tone={DATA[robot.data][0]}>{DATA[robot.data][1]}</Status>
    </div>
  );
}

export function Battery({ robot }: { robot: Robot }) {
  const soc = robot.battery?.soc_pct;
  const tone = soc === undefined ? "" : soc <= 5 ? "bad" : soc <= 20 ? "warn" : "";
  return (
    <div className={`battery ${tone}`}>
      <div className="meter" role="meter" aria-label={`${robot.name} battery`} aria-valuemin={0}
        aria-valuemax={100} aria-valuenow={soc === undefined ? undefined : Math.round(soc)}>
        <i style={{ width: `${soc ?? 0}%` }} />
      </div>
      <b>{soc === undefined ? "—" : `${soc.toFixed(1)} %`}</b>
      {tone && <span>{tone === "bad" ? "Critical" : "Low"}</span>}
    </div>
  );
}

export function RobotCard({ robot }: { robot: Robot }) {
  const overrides = Object.keys(robot.overrides).length;
  return (
    <section className={`panel robot-card ${robot.id}`} aria-label={robot.name} data-testid={`card-${robot.id}`}>
      <header>
        <h2>{robot.name} <small>{robot.id}</small></h2>
        <span className="role">{robot.role}</span>
      </header>
      <RobotStatus robot={robot} />
      {robot.process.error && <p className="problem">{robot.process.error}. Restart it from Diagnostics.</p>}
      {overrides > 0 && <p className="override">Sensor override active. Readings are not the simulated truth.</p>}
      <Battery robot={robot} />
      {robot.data !== "fresh" && robot.pose && <p className="note">Values below are the last known.</p>}
      <dl className={`values ${robot.data === "fresh" ? "" : "dim"}`}>
        <Value label="State">{robot.state ?? "—"}</Value>
        <Value label="Movement">{robot.movement ? MOVEMENT[robot.movement] : "—"}</Value>
        <Value label="Position X, Y" unit="m">{num(robot.pose?.x_m)}, {num(robot.pose?.y_m)}</Value>
        <Value label="Heading" unit="°">{robot.pose ? num(degrees(robot.pose.yaw_rad), 1) : "—"}</Value>
        <Value label="Speed" unit="m/s">{num(robot.linear_mps)}</Value>
        <Value label="Distance" unit="m">{num(robot.distance_m)}</Value>
        <Value label="Last telemetry">{age(robot.telemetry_age_s)}</Value>
        <Value label="Last heartbeat">{age(robot.heartbeat_age_s)}</Value>
      </dl>
    </section>
  );
}
