import { useSyncExternalStore } from "react";
import type { RobotId, Sample, State } from "./types";

const MAX_SAMPLES = 6000;

export interface Live {
  connected: boolean;
  state: State | null;
  samples: Record<RobotId, Sample[]>;
}

let live: Live = { connected: false, state: null, samples: { R01: [], R02: [] } };
const listeners = new Set<() => void>();

function set(next: Partial<Live>) {
  live = { ...live, ...next };
  listeners.forEach((notify) => notify());
}

/** Merge one Core update. The dashboard only displays what Core sends; it never computes motion. */
export function applyUpdate(update: State & { samples: Sample[] }) {
  const { samples: fresh, ...state } = update;
  const changed = live.state?.experiment.id !== state.experiment.id;
  let samples = changed ? { R01: [], R02: [] } : live.samples;
  if (fresh.length || changed) {
    const merge = (id: RobotId) => {
      const added = fresh.filter((s) => s.robot_id === id);
      return added.length ? [...samples[id], ...added].slice(-MAX_SAMPLES) : samples[id];
    };
    samples = { R01: merge("R01"), R02: merge("R02") };
  }
  set({ connected: true, state, samples });
}

export function setDisconnected() {
  if (live.connected) set({ connected: false });
}

export function connect() {
  const scheme = location.protocol === "https:" ? "wss" : "ws";
  const socket = new WebSocket(`${scheme}://${location.host}/api/live`);
  // Core sends the whole history to a new connection, so start from empty.
  socket.onopen = () => { live = { ...live, samples: { R01: [], R02: [] } }; };
  socket.onmessage = (event) => applyUpdate(JSON.parse(event.data));
  socket.onclose = () => {
    setDisconnected();
    setTimeout(connect, 1000);
  };
}

const subscribe = (notify: () => void) => {
  listeners.add(notify);
  return () => { listeners.delete(notify); };
};

export const useLive = () => useSyncExternalStore(subscribe, () => live);

// ---- short notices for failed requests ----
let notice: { id: number; text: string } | null = null;
const noticeListeners = new Set<() => void>();

export function notify(text: string | null) {
  notice = text ? { id: Date.now(), text } : null;
  noticeListeners.forEach((n) => n());
}

export const useNotice = () =>
  useSyncExternalStore((n) => { noticeListeners.add(n); return () => { noticeListeners.delete(n); }; }, () => notice);
