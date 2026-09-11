import { useState } from "react";
import { useLocation, useNavigate } from "react-router-dom";
import { login } from "../auth";

// Admin login gate — hardcoded credentials (admin / 123456), no backend
// auth exists yet. Redirects back to wherever the user was headed.
export default function Login() {
  const navigate = useNavigate();
  const location = useLocation();
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState(null);

  function handleSubmit(e) {
    e.preventDefault();
    if (login(username, password)) {
      const redirectTo = location.state?.from || "/overview";
      navigate(redirectTo, { replace: true });
    } else {
      setError("Invalid username or password");
    }
  }

  return (
    <div className="min-h-screen bg-gray-50 flex items-center justify-center px-6">
      <div className="w-full max-w-sm">
        <div className="flex flex-col items-center mb-6">
          <span className="w-12 h-12 rounded-xl bg-primary text-white flex items-center justify-center text-lg font-semibold mb-3">
            E
          </span>
          <h1 className="text-xl font-semibold text-gray-900">Estate360</h1>
          <p className="text-sm text-neutral mt-1">Admin sign in</p>
        </div>

        <form onSubmit={handleSubmit} className="bg-white border border-gray-200 rounded-xl p-6 space-y-4">
          <label className="block text-sm">
            Username
            <input
              className="w-full border rounded-lg px-3 py-2.5 mt-1 focus:outline-none focus:ring-2 focus:ring-primary/30"
              value={username}
              onChange={(e) => setUsername(e.target.value)}
              autoFocus
              required
            />
          </label>
          <label className="block text-sm">
            Password
            <input
              type="password"
              className="w-full border rounded-lg px-3 py-2.5 mt-1 focus:outline-none focus:ring-2 focus:ring-primary/30"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              required
            />
          </label>

          {error && <p className="text-danger text-sm">{error}</p>}

          <button
            type="submit"
            className="w-full bg-primary text-white text-sm font-medium rounded-lg px-4 py-2.5 hover:bg-primary/90"
          >
            Sign In
          </button>
        </form>
      </div>
    </div>
  );
}
