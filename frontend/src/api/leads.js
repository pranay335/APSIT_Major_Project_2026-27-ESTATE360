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

export async function listLeads({ stage, campaignId } = {}) {
  const { data } = await apiClient.get("/leads", { params: { stage, campaign_id: campaignId } });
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
