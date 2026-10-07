import { apiClient } from "./client";

// The escalation inbox — what the autonomous system won't decide on its own.
export async function listInbox(status = "open") {
  const { data } = await apiClient.get("/inbox", { params: { status } });
  return data;
}

export async function getInboxCount() {
  const { data } = await apiClient.get("/inbox/count");
  return data.open;
}

export async function resolveInboxItem(id, decision) {
  const { data } = await apiClient.post(`/inbox/${id}/resolve`, { decision });
  return data;
}

export async function dismissInboxItem(id) {
  const { data } = await apiClient.post(`/inbox/${id}/dismiss`);
  return data;
}
