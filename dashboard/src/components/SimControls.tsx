import { call, post } from "../api";
import type { Simulation } from "../types";

const SPEEDS = [0.5, 1, 2, 5];

export function SimControls({ sim, disabled }: { sim: Simulation; disabled: boolean }) {
  const running = sim.state === "running";
  return (
    <div className="sim-controls" role="group" aria-label="Simulation controls">
      <button className="primary" disabled={disabled || sim.state === "finished"}
        onClick={() => post(`/simulation/${running ? "pause" : "run"}`)}>
        {running ? "Pause" : sim.state === "paused" ? "Resume" : "Run"}
      </button>
      <button disabled={disabled || running || sim.state === "finished"}
        title={`Advance one step of ${sim.dt_s} s`} onClick={() => post("/simulation-step", { ticks: 1 })}>
        Step
      </button>
      <button disabled={disabled} title="Restart this experiment from its initial conditions"
        onClick={() => post("/simulation/reset")}>
        Reset
      </button>
      <div className="segmented" role="group" aria-label="Simulation speed">
        {SPEEDS.map((speed) => (
          <button key={speed} aria-pressed={sim.speed === speed} disabled={disabled}
            onClick={() => call("PUT", "/simulation-speed", { speed })}>
            {speed}x
          </button>
        ))}
      </div>
    </div>
  );
}
