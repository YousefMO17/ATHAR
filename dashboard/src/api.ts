import { notify } from "./store";
import type { Command, RobotId } from "./types";

/** Call ATHAR Core. Failures are shown to the operator and returned as null. */
export async function call<T>(method: string, path: string, body?: unknown): Promise<T | null> {
  try {
    const response = await fetch(`/api${path}`, {
      method,
      headers: body === undefined ? undefined : { "Content-Type": "application/json" },
      body: body === undefined ? undefined : JSON.stringify(body),
    });
    const data = await response.json();
    if (response.ok) return data as T;
    notify(describe(data.detail));
  } catch {
    notify("ATHAR Core did not answer. Check that the application is running.");
  }
  return null;
}

function describe(detail: unknown): string {
  if (Array.isArray(detail)) {
    return detail.map((d) => `${(d.loc ?? []).slice(1).join(" › ")}: ${d.msg}`).join(". ");
  }
  return typeof detail === "string" ? detail : "The request was refused.";
}

export const get = <T,>(path: string) => call<T>("GET", path);
export const post = <T,>(path: string, body?: unknown) => call<T>("POST", path, body);

export async function sendCommand(robot_id: RobotId, name: string, params: object = {}) {
  const command = await post<Command>("/commands", { robot_id, name, params });
  if (command?.status === "rejected") notify(`${robot_id} ${name}: ${command.detail}`);
  return command;
}
