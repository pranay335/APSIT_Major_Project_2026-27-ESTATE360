import { apiClient } from "./client";

// Mirrors API_Specification_V1.md §4.
export async function createLead(payload) {
  const { data } = await apiClient.post("/leads", payload);
  return data;
}

export async function getLead(leadId) {
  const { data } = await apiClient.get(`/leads/${leadId}`);
  return data;
}

// `filter`: needs_me | stuck | no_email | call_failed | no_home. `sort: "attention"` puts leads that need a person first.
// Every lead comes back with an `attention` summary (open Inbox items, next step, whether a home is chosen...).
export async function listLeads({ stage, campaignId, filter, sort, limit = 200 } = {}) {
  const { data } = await apiClient.get("/leads", { params: { stage, campaign_id: campaignId, filter, sort, limit } });
  return data;
}

export async function getPreLeads(leadId) {
  const { data } = await apiClient.get(`/leads/${leadId}/pre-leads`);
  return data;
}

export async function updateConsent(leadId, { channel, granted, method } = {}) {
  const { data } = await apiClient.patch(`/leads/${leadId}/consent`, { channel, granted, method });
  return data;
}

export async function updatePreferences(leadId, payload) {
  const { data } = await apiClient.patch(`/leads/${leadId}/preferences`, payload);
  return data;
}

// Manual lifecycle move (e.g. Nurturing, Lost). A lead with an open deal moves
// through the deal on the backend so the two never disagree.
export async function changeLeadStage(leadId, stage, actor = "Manual") {
  const { data } = await apiClient.post(`/leads/${leadId}/stage`, { stage, actor });
  return data;
}

export async function getScoreBreakdown(leadId) {
  const { data } = await apiClient.get(`/leads/${leadId}/score-breakdown`);
  return data;
}

export async function getStageHistory(leadId) {
  const { data } = await apiClient.get(`/leads/${leadId}/stage-history`);
  return data;
}

// The AI agent rings this lead now. Same governance checks as any outbound call (DNC, hours, consent).
export async function callLeadAgain(leadId) {
  const { data } = await apiClient.post(`/voice/leads/${leadId}/call`);
  return data;
}

// How the automatic "call about the matched properties" is going (null when it never started).
export async function getPropertyCall(leadId) {
  const { data } = await apiClient.get(`/voice/leads/${leadId}/property-call`);
  return data;
}

// A data-erasure request: anonymises the lead's personal data and withdraws all consent. Deals, quotations
// and bookings are kept without anything that identifies the person.
export async function eraseLead(leadId) {
  const { data } = await apiClient.post(`/leads/${leadId}/erase`);
  return data;
}

export async function deleteLead(leadId) {
  const { data } = await apiClient.delete(`/leads/${leadId}`);
  return data;
}

// One lead's buying journey, computed on the server: shortlist emailed -> home chosen (and how) -> confirmation
// call -> quotation -> site visit, each with a status and a plain-language detail.
export async function getJourney(leadId) {
  const { data } = await apiClient.get(`/leads/${leadId}/journey`);
  return data;
}

// A person rings the lead now to confirm which emailed home they want (same guards as the automatic call).
export async function ringAboutShortlist(leadId) {
  const { data } = await apiClient.post(`/voice/leads/${leadId}/confirmation-call`);
  return data;
}

// Correct a lead's name / email / phone. A wrong email or phone silently blocks every message and call.
// Returns { lead, changed, shortlist_email } - fixing an email also sends a shortlist that never went out.
export async function updateContact(leadId, payload) {
  const { data } = await apiClient.patch(`/leads/${leadId}/contact`, payload);
  return data;
}

// What is wrong with this lead and what to press to fix it (empty when healthy). See the "Fix it" panel.
export async function getRecovery(leadId) {
  const { data } = await apiClient.get(`/leads/${leadId}/recovery`);
  return data;
}

// Run one fix from getRecovery(): the backend tells us the method, route and body (all existing, guarded actions).
export async function runRecoveryFix(fix) {
  const { data } = await apiClient.request({ method: fix.method, url: fix.route, data: fix.body });
  return data;
}

// A person presses Send / Resend on the shortlist or chosen-home email ("shortlist" | "selection").
export async function sendJourneyEmail(leadId, which) {
  const { data } = await apiClient.post(`/leads/${leadId}/journey/emails/${which}`);
  return data;
}
