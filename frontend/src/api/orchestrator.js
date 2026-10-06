import { apiClient } from "./client";

// The central agent: what should happen next for a lead, and (when safe) do it.
export async function getNextAction(leadId) {
  const { data } = await apiClient.get(`/orchestrator/leads/${leadId}/next-action`);
  return data;
}

export async function runNextAction(leadId) {
  const { data } = await apiClient.post(`/orchestrator/leads/${leadId}/run`);
  return data;
}
