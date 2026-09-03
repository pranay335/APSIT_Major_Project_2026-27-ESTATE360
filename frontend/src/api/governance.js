import { apiClient } from "./client";

// Mirrors API_Specification_V1.md §14.
export async function getAuditLog({ leadId, decision } = {}) {
  const { data } = await apiClient.get("/governance/audit-log", {
    params: { lead_id: leadId, decision },
  });
  return data;
}
