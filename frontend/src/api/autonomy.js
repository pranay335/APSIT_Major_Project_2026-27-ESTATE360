import { apiClient } from "./client";

// The kill switch and scheduler status.
export async function getAutonomyStatus() {
  const { data } = await apiClient.get("/autonomy/status");
  return data;
}

export async function setAutonomy(enabled) {
  const { data } = await apiClient.post("/autonomy/toggle", { enabled });
  return data;
}

// Run one tick now (works even when the switch is off — it's an explicit action).
export async function runAutonomyTick() {
  const { data } = await apiClient.post("/autonomy/tick");
  return data;
}

export async function listAutonomyRuns(limit = 10) {
  const { data } = await apiClient.get("/autonomy/runs", { params: { limit } });
  return data;
}
