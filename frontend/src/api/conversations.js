import { apiClient } from "./client";

// Conversation Brain — text in, text out. A voice channel would call the same endpoints.
export async function startConversation(leadId, channel = "chat") {
  const { data } = await apiClient.post("/conversations", { lead_id: leadId, channel });
  return data;
}

export async function sendTurn(conversationId, text) {
  const { data } = await apiClient.post(`/conversations/${conversationId}/turns`, { text });
  return data;
}

export async function endConversation(conversationId) {
  const { data } = await apiClient.post(`/conversations/${conversationId}/end`);
  return data;
}

export async function listConversations(leadId) {
  const { data } = await apiClient.get(`/conversations/by-lead/${leadId}`);
  return data;
}
