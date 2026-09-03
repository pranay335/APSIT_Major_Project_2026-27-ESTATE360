import axios from "axios";

// Vite dev server proxies /api -> http://localhost:8000 (vite.config.js).
export const apiClient = axios.create({
  baseURL: "/api/v1",
});
