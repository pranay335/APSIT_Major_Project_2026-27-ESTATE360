import axios from "axios";

// Vite dev server proxies /api -> http://localhost:8000 (vite.config.js).
export const apiClient = axios.create({
  baseURL: "/api/v1",
});

// The backend stores every datetime in UTC but serializes it without a
// timezone marker ("2026-10-02T12:51:46.013000"). JavaScript parses such a
// string as LOCAL time, so in India (UTC+5:30) everything looked ~5.5h old.
// Mark full datetime strings as UTC ("...Z") as they arrive, once, here —
// date-only values like "2026-01-01" don't match and are left untouched.
const NAIVE_DATETIME = /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(\.\d+)?$/;

function markDatetimesAsUtc(value) {
  if (typeof value === "string") return NAIVE_DATETIME.test(value) ? `${value}Z` : value;
  if (Array.isArray(value)) return value.map(markDatetimesAsUtc);
  if (value && typeof value === "object") {
    return Object.fromEntries(Object.entries(value).map(([k, v]) => [k, markDatetimesAsUtc(v)]));
  }
  return value;
}

// FastAPI's default error responses wrap every HTTPException(detail=...)
// as {"detail": {"error": {"code", "message"}}} — the extra "detail"
// layer isn't part of this project's own error contract (backend routes
// always raise HTTPException with an {"error": {...}} body). Unwrapping
// it here means every page's err.response?.data?.error?.message keeps
// working, instead of every page needing its own ?.detail? hop.
apiClient.interceptors.response.use(
  (response) => {
    response.data = markDatetimesAsUtc(response.data);
    return response;
  },
  (error) => {
    const detail = error.response?.data?.detail;
    if (Array.isArray(detail)) {
      // FastAPI's validation errors (422) are a list — fold them into the same {error:{message}} shape.
      const message = detail.map((d) => [d.loc?.slice(1).join("."), d.msg].filter(Boolean).join(": ")).join("; ");
      error.response.data = { error: { code: "validation_error", message: message || "The request was not valid." } };
    } else if (detail && typeof detail === "object") {
      error.response.data = detail;
    } else if (error.response && !error.response.data?.error) {
      // A 500 or a proxy error: say so instead of leaving every page to guess.
      error.response.data = {
        error: {
          code: "http_" + error.response.status,
          message: error.response.status >= 500 ? "The server hit an error. Please try again, and tell us if it keeps happening." : `The request was refused (HTTP ${error.response.status}).`,
        },
      };
    } else if (!error.response) {
      error.response = { data: { error: { code: "network", message: "Couldn't reach the server. Check that the backend is running." } } };
    }
    return Promise.reject(error);
  }
);
