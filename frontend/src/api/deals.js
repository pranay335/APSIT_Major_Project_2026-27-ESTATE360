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

// Confirm the property and start the site visit: the lead is sent time options. `visit` in the result says what
// happened: offered | already_offered | already_booked | not_needed | "not_offered: <why>".
export async function confirmUnit(dealId, unitId = null) {
  const { data } = await apiClient.post(`/deals/${dealId}/confirm-unit`, { unit_id: unitId });
  return data;
}

// Choose (or change) the property the deal is about. The site visit, quotation and booking follow it.
// Returns { deal, quotation_stale } — stale means a quotation already sent was for another unit.
export async function selectUnit(dealId, unitId) {
  const { data } = await apiClient.put(`/deals/${dealId}/selected-unit`, { unit_id: unitId });
  return data;
}
