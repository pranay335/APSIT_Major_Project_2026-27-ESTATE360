import { apiClient } from "./client";

// Central Agent Runtime — first slice (Agent_Architecture_V1.md §2). A
// mocked Qualification Agent whose Governance checkpoint is real.
export async function runQualificationAgent(leadId) {
  const { data } = await apiClient.post(`/agent-runtime/leads/${leadId}/run-qualification-agent`);
  return data;
}

// A person confirms the lead is qualified after speaking to them. No call is placed.
export async function qualifyLeadManually(leadId) {
  const { data } = await apiClient.post(`/agent-runtime/leads/${leadId}/qualify-manually`);
  return data;
}

export async function getCallRecords(leadId) {
  const { data } = await apiClient.get(`/agent-runtime/leads/${leadId}/call-records`);
  return data;
}

export async function getMatches(leadId) {
  const { data } = await apiClient.get(`/agent-runtime/leads/${leadId}/matches`);
  return data;
}
