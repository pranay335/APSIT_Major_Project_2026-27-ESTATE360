import { apiClient } from "./client";

// Mirrors API_Specification_V1.md §9.
export async function createQuotation(payload) {
  const { data } = await apiClient.post("/quotations", payload);
  return data;
}

export async function listQuotations({ dealId, status } = {}) {
  const { data } = await apiClient.get("/quotations", { params: { deal_id: dealId, status } });
  return data;
}

export async function getQuotation(quotationId) {
  const { data } = await apiClient.get(`/quotations/${quotationId}`);
  return data;
}

export async function approveQuotation(quotationId, approverId) {
  const { data } = await apiClient.post(`/quotations/${quotationId}/approve`, { approver_id: approverId });
  return data;
}

export async function dispatchQuotation(quotationId) {
  const { data } = await apiClient.post(`/quotations/${quotationId}/dispatch`);
  return data;
}

// The buyer approved the quotation we sent — moves the deal to Quotation Approved.
export async function acceptQuotation(quotationId, actor = "Manual") {
  const { data } = await apiClient.post(`/quotations/${quotationId}/accept`, { actor });
  return data;
}

// The PDF the agent drafted (opens in a new tab).
export const quotationPdfUrl = (quotationId) => `/api/v1/quotations/${quotationId}/pdf`;

// A person confirms the agent's draft: it is marked sent and forwarded to the lead.
export async function confirmQuotation(quotationId, actor = "Manual") {
  const { data } = await apiClient.post(`/quotations/${quotationId}/confirm`, { actor });
  return data;
}

export async function cancelQuotation(quotationId, actor = "Manual") {
  const { data } = await apiClient.post(`/quotations/${quotationId}/cancel`, { actor });
  return data;
}

// Prepare the quotation after a site visit and (by default) send it to the lead now — the manual twin of the
// Quotation Agent. `sendNow: false` leaves a draft for review instead.
export async function prepareQuotation({ leadId, unitId, discountPct = 0, sendNow = true }) {
  const { data } = await apiClient.post("/quotations/prepare", {
    lead_id: leadId, unit_id: unitId || null, discount_pct: discountPct, send_now: sendNow,
  });
  return data;
}
