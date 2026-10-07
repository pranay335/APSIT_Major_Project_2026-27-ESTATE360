import { apiClient } from "./client";

// Mirrors API_Specification_V1.md §9.
export async function createProject(payload) {
  const { data } = await apiClient.post("/property-projects", payload);
  return data;
}

export async function listProjects() {
  const { data } = await apiClient.get("/property-projects");
  return data;
}

export async function createUnit(payload) {
  const { data } = await apiClient.post("/property-units", payload);
  return data;
}

export async function listUnits({ projectId, configuration, availabilityStatus } = {}) {
  const { data } = await apiClient.get("/property-units", {
    params: { project_id: projectId, configuration, availability_status: availabilityStatus },
  });
  return data;
}

export async function updateUnitPrice(unitId, newPrice) {
  const { data } = await apiClient.patch(`/property-units/${unitId}`, { new_price: newPrice });
  return data;
}

export async function updateUnitAvailability(unitId, availabilityStatus) {
  const { data } = await apiClient.patch(`/property-units/${unitId}/availability`, {
    availability_status: availabilityStatus,
  });
  return data;
}
