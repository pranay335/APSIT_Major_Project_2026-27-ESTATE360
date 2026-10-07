import { apiClient } from "./client";

// Every message sent (or refused) to a lead.
export async function listOutbox(leadId) {
  const { data } = await apiClient.get("/outbox", { params: { lead_id: leadId } });
  return data;
}
