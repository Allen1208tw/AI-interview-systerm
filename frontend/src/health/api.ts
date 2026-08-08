import type { SystemHealth } from "./types";

export async function fetchSystemHealth(signal?: AbortSignal): Promise<SystemHealth> {
  const response = await fetch("/api/v1/health", { signal });
  const body = (await response.json()) as SystemHealth;
  if (!response.ok && response.status !== 503) {
    throw new Error("無法取得系統狀態");
  }
  return body;
}
