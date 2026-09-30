import { apiClient } from "./client";

// Mirrors API_Specification_V1.md §8.
export async function bookSiteVisit({ leadId, dealId, unitId, scheduledAt } = {}) {
  const { data } = await apiClient.post("/site-visits", {
    lead_id: leadId, deal_id: dealId, unit_id: unitId, scheduled_at: scheduledAt,
  });
  return data;
}

export async function listSiteVisits({ date, assignedAgentId, leadId } = {}) {
  const { data } = await apiClient.get("/site-visits", {
    params: { date, assigned_agent_id: assignedAgentId, lead_id: leadId },
  });
  return data;
}

export async function getSiteVisit(visitId) {
  const { data } = await apiClient.get(`/site-visits/${visitId}`);
  return data;
}

export async function markAttendance(visitId, attended) {
  const { data } = await apiClient.patch(`/site-visits/${visitId}/attendance`, { attended });
  return data;
}

export async function logFeedback(visitId, feedback) {
  const { data } = await apiClient.patch(`/site-visits/${visitId}/feedback`, { feedback });
  return data;
}

export async function rescheduleSiteVisit(visitId, scheduledAt) {
  const { data } = await apiClient.post(`/site-visits/${visitId}/reschedule`, { scheduled_at: scheduledAt });
  return data;
}
