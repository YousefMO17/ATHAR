import { useEffect, useRef } from "react";
import uPlot from "uplot";
import { COLOR, NAME } from "../format";
import type { RobotId, Sample } from "../types";

const GAP_S = 2; // longer silence (robot off) is drawn as a gap, not as a line

/** Align both robots on simulated time. Returns [times, robot 1 values, robot 2 values...]. */
export function align(series: Sample[][], pick: (s: Sample) => number | null): uPlot.AlignedData {
  const tables = series.map((samples) => {
    const t: number[] = [], v: (number | null)[] = [];
    samples.forEach((s, i) => {
      if (i && s.t - samples[i - 1].t > GAP_S) { t.push(samples[i - 1].t + 0.001); v.push(null); }
      if (t[t.length - 1] === s.t) v[v.length - 1] = pick(s);
      else { t.push(s.t); v.push(pick(s)); }
    });
    return [t, v] as uPlot.AlignedData;
  });
  return tables.length > 1 ? uPlot.join(tables) : tables[0];
}

export function Chart(props: {
  title: string; unit: string; digits?: number; robots: RobotId[];
  samples: Record<RobotId, Sample[]>; pick: (s: Sample) => number | null; min?: number; max?: number;
}) {
  const box = useRef<HTMLDivElement>(null);
  const plot = useRef<uPlot | null>(null);
  const { robots, digits = 2, min, max } = props;
  const data = align(robots.map((id) => props.samples[id]), props.pick);
  const current = useRef(data);
  current.current = data;

  useEffect(() => {
    const element = box.current!;
    const axis: uPlot.Axis = {
      stroke: "#8fa1b8", font: "12px Bahnschrift, 'Segoe UI', sans-serif",
      grid: { stroke: "#1d2a3d", width: 1 }, ticks: { show: false },
    };
    const chart = new uPlot({
      width: element.clientWidth || 400, height: 168,
      cursor: { sync: { key: "telemetry" }, points: { size: 8 } },
      legend: { live: true },
      scales: {
        x: { time: false },
        y: { range: (_u, lo, hi) => {
          const pad = Math.max((hi - lo) * 0.12, 10 ** -digits * 5);
          return [Math.max(lo - pad, min ?? -Infinity), Math.min(hi + pad, max ?? Infinity)];
        } },
      },
      axes: [{ ...axis, size: 28, values: (_u, ticks) => ticks.map((t) => `${t} s`) }, { ...axis, size: 52 }],
      series: [
        { label: "Time", value: (_u, v) => (v === null || v === undefined ? "—" : `${v.toFixed(1)} s`) },
        ...robots.map((id): uPlot.Series => ({
          label: NAME[id], stroke: COLOR[id], width: 2, dash: id === "R02" ? [7, 4] : undefined,
          points: { show: false },
          value: (_u, v) => (v === null || v === undefined ? "—" : `${v.toFixed(digits)} ${props.unit}`),
        })),
      ],
    }, current.current, element);
    plot.current = chart;
    const resize = new ResizeObserver(() => chart.setSize({ width: element.clientWidth, height: 168 }));
    resize.observe(element);
    return () => { resize.disconnect(); chart.destroy(); plot.current = null; };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [robots.join()]);

  useEffect(() => { plot.current?.setData(data); });

  return (
    <figure className="chart">
      <figcaption>{props.title} <small>({props.unit})</small></figcaption>
      <div ref={box} />
    </figure>
  );
}
