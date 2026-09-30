import { lazy, Suspense, useState } from "react";
import { useLocation, useNavigate } from "react-router-dom";
import { motion } from "framer-motion";
import { login } from "../auth";

// three.js is ~700kB — code-split so only /login ever pays for it; every
// other page (the actual daily-use dashboard/tables) stays fast.
const ThreeBackground = lazy(() => import("../components/ThreeBackground"));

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
    <div className="min-h-screen relative flex items-center justify-center px-6 overflow-hidden bg-gradient-to-b from-gray-50 to-blue-50/40">
      <Suspense fallback={null}>
        <ThreeBackground className="absolute inset-0 pointer-events-none" />
      </Suspense>

      <motion.div
        initial={{ opacity: 0, y: 16 }}
        animate={{ opacity: 1, y: 0 }}
        transition={{ duration: 0.5, ease: "easeOut" }}
        className="w-full max-w-sm relative"
      >
        <div className="flex flex-col items-center mb-6">
          <motion.span
            initial={{ scale: 0.8, opacity: 0 }}
            animate={{ scale: 1, opacity: 1 }}
            transition={{ duration: 0.4, delay: 0.1 }}
            className="w-12 h-12 rounded-xl bg-gradient-to-br from-primary to-info text-white flex items-center justify-center text-lg font-semibold mb-3 shadow-lg shadow-primary/20"
          >
            E
          </motion.span>
          <h1 className="text-xl font-semibold text-gray-900">Estate360</h1>
          <p className="text-sm text-neutral mt-1">Admin sign in</p>
        </div>

        <form
          onSubmit={handleSubmit}
          className="bg-white/80 backdrop-blur-sm border border-gray-200 rounded-xl p-6 space-y-4 shadow-xl shadow-gray-200/50"
        >
          <label className="block text-sm">
            Username
            <input
              className="w-full border rounded-lg px-3 py-2.5 mt-1 focus:outline-none focus:ring-2 focus:ring-primary/30 transition-shadow"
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
              className="w-full border rounded-lg px-3 py-2.5 mt-1 focus:outline-none focus:ring-2 focus:ring-primary/30 transition-shadow"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              required
            />
          </label>

          {error && (
            <motion.p initial={{ opacity: 0 }} animate={{ opacity: 1 }} className="text-danger text-sm">
              {error}
            </motion.p>
          )}

          <motion.button
            whileHover={{ scale: 1.01 }}
            whileTap={{ scale: 0.99 }}
            type="submit"
            className="w-full bg-primary text-white text-sm font-medium rounded-lg px-4 py-2.5 hover:bg-primary/90 shadow-md shadow-primary/20"
          >
            Sign In
          </motion.button>
        </form>
      </motion.div>
    </div>
  );
}
