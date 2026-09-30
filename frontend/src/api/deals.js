import { apiClient } from "./client";

// Mirrors API_Specification_V1.md §7. No createDeal — a Deal is created
// automatically when a Lead reaches Qualified (see agent_runtime service).
export async function listDeals({ stage, minValue, leadId } = {}) {
  const { data } = await apiClient.get("/deals", { params: { stage, min_value: minValue, lead_id: leadId } });
  return data;
}

export async function getStalledDeals() {
  const { data } = await apiClient.get("/deals/stalled");
  return data;
}

export async function getDeal(dealId) {
  const { data } = await apiClient.get(`/deals/${dealId}`);
  return data;
}

export async function updateDealStage(dealId, { stage, actor } = {}) {
  const { data } = await apiClient.patch(`/deals/${dealId}/stage`, { stage, actor });
  return data;
}

export async function updateDealValue(dealId, dealValue) {
  const { data } = await apiClient.patch(`/deals/${dealId}/value`, { deal_value: dealValue });
  return data;
}
