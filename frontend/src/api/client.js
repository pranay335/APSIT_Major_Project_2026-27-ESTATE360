import axios from "axios";

// Vite dev server proxies /api -> http://localhost:8000 (vite.config.js).
export const apiClient = axios.create({
  baseURL: "/api/v1",
});

// FastAPI's default error responses wrap every HTTPException(detail=...)
// as {"detail": {"error": {"code", "message"}}} — the extra "detail"
// layer isn't part of this project's own error contract (backend routes
// always raise HTTPException with an {"error": {...}} body). Unwrapping
// it here means every page's err.response?.data?.error?.message keeps
// working, instead of every page needing its own ?.detail? hop.
apiClient.interceptors.response.use(
  (response) => response,
  (error) => {
    const detail = error.response?.data?.detail;
    if (detail && typeof detail === "object") {
      error.response.data = detail;
    }
    return Promise.reject(error);
  }
);
