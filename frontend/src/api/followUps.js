import { apiClient } from "./client";

// Follow-up / Nurture Agent. It drafts; a person sends and records the outcome.
export async function getFollowUpPlan(leadId) {
  const { data } = await apiClient.get(`/follow-ups/leads/${leadId}/plan`);
  return data;
}

export async function listFollowUps(leadId) {
  const { data } = await apiClient.get(`/follow-ups/leads/${leadId}`);
  return data;
}

// force = start before the cadence says it's due (consent and the cap still apply).
export async function draftFollowUp(leadId, force = false) {
  const { data } = await apiClient.post(`/follow-ups/leads/${leadId}/draft`, null, { params: { force } });
  return data;
}

export async function markFollowUpSent(id) {
  const { data } = await apiClient.post(`/follow-ups/${id}/send`);
  return data;
}

// The system sends the draft now (governance-checked, recorded in Messages sent) — the manual twin of autonomy.
export async function sendFollowUpNow(id) {
  const { data } = await apiClient.post(`/follow-ups/${id}/send-now`);
  return data;
}

export async function editFollowUp(id, { message, subject }) {
  const { data } = await apiClient.patch(`/follow-ups/${id}`, { message, subject: subject ?? null });
  return data;
}

export async function discardFollowUp(id) {
  const { data } = await apiClient.post(`/follow-ups/${id}/discard`);
  return data;
}

export async function recordFollowUpResponse(id, outcome) {
  const { data } = await apiClient.post(`/follow-ups/${id}/response`, { outcome });
  return data;
}
