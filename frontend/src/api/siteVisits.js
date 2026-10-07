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

// The site head records how the visit went; the system then asks the lead for
// feedback and decides once both views are in.
export async function submitSiteHeadReview(visitId, { outcome, likedUnitId, notes }) {
  const { data } = await apiClient.post(`/site-visits/${visitId}/site-head-review`, {
    outcome, liked_unit_id: likedUnitId || null, notes: notes || "",
  });
  return data;
}

// Slot invitations the system has sent a lead (newest first).
export async function listVisitInvitations(leadId) {
  const { data } = await apiClient.get("/site-visits/invitations", { params: { lead_id: leadId } });
  return data;
}
