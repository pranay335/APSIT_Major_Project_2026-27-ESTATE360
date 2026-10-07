import { apiClient } from "./client";

// Public lead-portal endpoints — the token in the link is the credential.
export async function getPortalForm(token) {
  const { data } = await apiClient.get(`/portal/${encodeURIComponent(token)}`);
  return data;
}

export async function submitPortalForm(token, answers) {
  const { data } = await apiClient.post(`/portal/${encodeURIComponent(token)}/submit`, { answers });
  return data;
}
