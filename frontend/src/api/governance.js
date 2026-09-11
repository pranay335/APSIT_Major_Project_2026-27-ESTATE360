import { apiClient } from "./client";

// Mirrors API_Specification_V1.md §14.
export async function getAuditLog({ leadId, campaignId, decision } = {}) {
  const { data } = await apiClient.get("/governance/audit-log", {
    params: { lead_id: leadId, campaign_id: campaignId, decision },
  });
  return data;
}

export async function getGovernanceSummary() {
  const { data } = await apiClient.get("/governance/summary");
  return data;
}
