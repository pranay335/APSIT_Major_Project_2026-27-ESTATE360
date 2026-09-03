import { apiClient } from "./client";

// Mirrors API_Specification_V1.md §5.
export async function createCampaign(payload) {
  const { data } = await apiClient.post("/campaigns", payload);
  return data;
}

export async function listCampaigns({ type, parentId } = {}) {
  const { data } = await apiClient.get("/campaigns", { params: { type, parent_id: parentId } });
  return data;
}

export async function getCampaign(campaignId) {
  const { data } = await apiClient.get(`/campaigns/${campaignId}`);
  return data;
}

export async function getCampaignPerformance(campaignId) {
  const { data } = await apiClient.get(`/campaigns/${campaignId}/performance`);
  return data;
}
