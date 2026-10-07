import { apiClient } from "./client";

// Mirrors API_Specification_V1.md §5.
export async function createCampaign(payload) {
  const { data } = await apiClient.post("/campaigns", payload);
  return data;
}

export async function listCampaigns({ type, parentId, status, projectId, channel, source } = {}) {
  const { data } = await apiClient.get("/campaigns", {
    params: { type, parent_id: parentId, status, project_id: projectId, channel, source },
  });
  return data;
}

export async function getCampaign(campaignId) {
  const { data } = await apiClient.get(`/campaigns/${campaignId}`);
  return data;
}

export async function updateCampaign(campaignId, payload) {
  const { data } = await apiClient.patch(`/campaigns/${campaignId}`, payload);
  return data;
}

export async function setCampaignStatus(campaignId, status) {
  const { data } = await apiClient.post(`/campaigns/${campaignId}/status`, { status });
  return data;
}

export async function submitCampaignForApproval(campaignId, actor, comment) {
  const { data } = await apiClient.post(`/campaigns/${campaignId}/submit-for-approval`, { actor, comment });
  return data;
}

export async function approveCampaign(campaignId, actor, comment) {
  const { data } = await apiClient.post(`/campaigns/${campaignId}/approve`, { actor, comment });
  return data;
}

export async function rejectCampaign(campaignId, actor, comment) {
  const { data } = await apiClient.post(`/campaigns/${campaignId}/reject`, { actor, comment });
  return data;
}

export async function getCampaignPerformance(campaignId) {
  const { data } = await apiClient.get(`/campaigns/${campaignId}/performance`);
  return data;
}

export async function getCampaignTargetProgress(campaignId) {
  const { data } = await apiClient.get(`/campaigns/${campaignId}/target-progress`);
  return data;
}

export async function getCampaignHealth(campaignId) {
  const { data } = await apiClient.get(`/campaigns/${campaignId}/health`);
  return data;
}

export async function getCampaignFunnel(campaignId) {
  const { data } = await apiClient.get(`/campaigns/${campaignId}/funnel`);
  return data;
}

export async function getCampaignFunnelHealth(campaignId) {
  const { data } = await apiClient.get(`/campaigns/${campaignId}/funnel-health`);
  return data;
}

export async function getCampaignAcquisition(campaignId) {
  const { data } = await apiClient.get(`/campaigns/${campaignId}/acquisition`);
  return data;
}

export async function getCampaignLeads(campaignId) {
  const { data } = await apiClient.get(`/campaigns/${campaignId}/leads`);
  return data;
}

export async function getCampaignAttribution(campaignId) {
  const { data } = await apiClient.get(`/campaigns/${campaignId}/attribution`);
  return data;
}

export async function getCampaignTimeline(campaignId) {
  const { data } = await apiClient.get(`/campaigns/${campaignId}/timeline`);
  return data;
}

export async function getCampaignIntelligence(campaignId) {
  const { data } = await apiClient.get(`/campaigns/${campaignId}/intelligence`);
  return data;
}

export async function getCampaignChildren(campaignId) {
  const { data } = await apiClient.get(`/campaigns/${campaignId}/children`);
  return data;
}

export async function getCampaignChannels(campaignId) {
  const { data } = await apiClient.get(`/campaigns/${campaignId}/channels`);
  return data;
}

// Campaign Optimization Agent — deterministic performance analysis and
// budget-reallocation recommendations across every child campaign.
export async function getCampaignOptimization() {
  const { data } = await apiClient.get("/campaigns/optimization");
  return data;
}
