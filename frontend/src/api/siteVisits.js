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

// Finishing a visit by hand — the manual twins of the lead's feedback link and the Inbox decision.
export async function requestFeedback(visitId) {
  const { data } = await apiClient.post(`/site-visits/${visitId}/request-feedback`);
  return data;
}

export async function enterLeadFeedback(visitId, { rating, intent, likedUnitId, comments }) {
  const { data } = await apiClient.post(`/site-visits/${visitId}/lead-feedback`, {
    rating, intent, liked_unit_id: likedUnitId || null, comments: comments || null,
  });
  return data;
}

export async function decideNow(visitId) {
  const { data } = await apiClient.post(`/site-visits/${visitId}/decide-now`);
  return data;
}

// decision: "positive" (go ahead with a quotation) | "nurture" | "second_visit"
export async function decideVisit(visitId, decision) {
  const { data } = await apiClient.post(`/site-visits/${visitId}/decide`, { decision });
  return data;
}

// Send the lead a fresh set of time options now (replaces any open set).
export async function offerTimes(leadId) {
  const { data } = await apiClient.post("/site-visits/invitations", { lead_id: leadId });
  return data;
}

// Offer new times for an existing visit (a no-show, or a change of plan).
export async function offerNewTimes(visitId) {
  const { data } = await apiClient.post(`/site-visits/${visitId}/offer-new-times`);
  return data;
}

// Slot invitations the system has sent a lead (newest first).
export async function listVisitInvitations(leadId) {
  const { data } = await apiClient.get("/site-visits/invitations", { params: { lead_id: leadId } });
  return data;
}

// A person closes the visit by hand: outcome is "positive", "negative" or "revisit". Nothing is sent to the lead.
export async function concludeVisitForLead(leadId, outcome) {
  const { data } = await apiClient.post("/site-visits/conclude", { lead_id: leadId, outcome });
  return data;
}

export async function concludeVisit(visitId, outcome) {
  const { data } = await apiClient.post(`/site-visits/${visitId}/conclude`, { outcome });
  return data;
}
