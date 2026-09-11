// Hardcoded admin login gate — no backend auth exists yet. Session is
// stored in localStorage only (front-door gate, not real security).
const ADMIN_USERNAME = "admin";
const ADMIN_PASSWORD = "123456";
const SESSION_KEY = "estate360_admin_session";

export function login(username, password) {
  if (username === ADMIN_USERNAME && password === ADMIN_PASSWORD) {
    localStorage.setItem(SESSION_KEY, "true");
    return true;
  }
  return false;
}

export function logout() {
  localStorage.removeItem(SESSION_KEY);
}

export function isAuthenticated() {
  return localStorage.getItem(SESSION_KEY) === "true";
}
