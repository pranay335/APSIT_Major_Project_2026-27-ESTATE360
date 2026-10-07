import { useState } from "react";
import { Link, useLocation, useNavigate } from "react-router-dom";
import { AnimatePresence, motion, useAnimationControls } from "framer-motion";
import { ArrowLeft, ArrowRight, Check, Eye, EyeOff, Lock, ShieldCheck, User } from "lucide-react";
import { login } from "../auth";
import Logo from "../components/brand/Logo";
import { EASE } from "../components/animations/motion";

// Admin login gate — hardcoded credentials (admin / 123456), no backend
// auth exists yet (see auth.js). Redirects back to wherever the user was
// headed. No "remember me"/"forgot password": nothing backs them.
export default function Login() {
  const navigate = useNavigate();
  const location = useLocation();
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [error, setError] = useState(null);
  const [status, setStatus] = useState("idle"); // idle | success
  const shake = useAnimationControls();

  function handleSubmit(e) {
    e.preventDefault();
    if (status === "success") return;
    if (login(username, password)) {
      setError(null);
      setStatus("success");
      const redirectTo = location.state?.from || "/overview";
      // Brief confirmation beat before the page transition.
      setTimeout(() => navigate(redirectTo, { replace: true }), 450);
    } else {
      setError("Invalid username or password");
      shake.start({ x: [0, -8, 8, -5, 5, 0], transition: { duration: 0.4 } });
    }
  }

  return (
    <div className="min-h-screen grid lg:grid-cols-2">
      <BrandPanel />

      <div className="relative flex flex-col px-5 sm:px-10 py-8">
        <div className="absolute inset-0 bg-grid [mask-image:radial-gradient(ellipse_at_center,black,transparent_70%)] lg:hidden" aria-hidden="true" />
        <div className="relative flex items-center justify-between">
          <Link to="/" className="lg:hidden" aria-label="Estate360 home">
            <Logo size={28} textClassName="text-[15px]" />
          </Link>
          <Link to="/" className="ml-auto btn-ghost btn-sm">
            <ArrowLeft size={14} /> Back to site
          </Link>
        </div>

        <div className="relative flex-1 flex items-center justify-center py-10">
          <motion.div
            initial={{ opacity: 0, y: 16 }}
            animate={{ opacity: 1, y: 0 }}
            transition={{ duration: 0.5, ease: EASE }}
            className="w-full max-w-[400px]"
          >
            <h1 className="text-[28px] font-semibold tracking-tight text-gray-900">Welcome back</h1>
            <p className="text-sm text-neutral mt-1.5">Sign in to your Estate360 workspace.</p>

            <motion.form animate={shake} onSubmit={handleSubmit} className="mt-8 space-y-4" noValidate>
              <FloatingField
                id="username"
                label="Username"
                icon={User}
                value={username}
                onChange={setUsername}
                autoFocus
                autoComplete="username"
                invalid={!!error}
              />
              <FloatingField
                id="password"
                label="Password"
                icon={Lock}
                type={showPassword ? "text" : "password"}
                value={password}
                onChange={setPassword}
                autoComplete="current-password"
                invalid={!!error}
                trailing={
                  <button
                    type="button"
                    onClick={() => setShowPassword((s) => !s)}
                    className="text-gray-400 hover:text-gray-700 p-1"
                    aria-label={showPassword ? "Hide password" : "Show password"}
                  >
                    {showPassword ? <EyeOff size={16} /> : <Eye size={16} />}
                  </button>
                }
              />

              <AnimatePresence>
                {error && (
                  <motion.p
                    role="alert"
                    initial={{ opacity: 0, height: 0 }}
                    animate={{ opacity: 1, height: "auto" }}
                    exit={{ opacity: 0, height: 0 }}
                    className="text-sm text-danger"
                  >
                    {error}
                  </motion.p>
                )}
              </AnimatePresence>

              <button
                type="submit"
                disabled={!username || !password}
                className={`btn-primary btn-shine btn-lg w-full group ${status === "success" ? "!bg-none !bg-success" : ""}`}
              >
                <AnimatePresence mode="wait" initial={false}>
                  {status === "success" ? (
                    <motion.span key="ok" initial={{ scale: 0.6, opacity: 0 }} animate={{ scale: 1, opacity: 1 }} className="flex items-center gap-2">
                      <Check size={17} strokeWidth={2.5} /> Signed in
                    </motion.span>
                  ) : (
                    <motion.span key="idle" initial={{ opacity: 0 }} animate={{ opacity: 1 }} className="flex items-center gap-2">
                      Sign In <ArrowRight size={16} className="transition-transform group-hover:translate-x-1" />
                    </motion.span>
                  )}
                </AnimatePresence>
              </button>
            </motion.form>

            <p className="mt-8 flex items-center gap-2 text-xs text-neutral">
              <ShieldCheck size={14} className="text-success shrink-0" />
              Every action in Estate360 is checked by the Governance Engine and audit-logged.
            </p>
          </motion.div>
        </div>
      </div>
    </div>
  );
}

function FloatingField({ id, label, icon: Icon, value, onChange, type = "text", trailing, invalid, ...rest }) {
  return (
    <div className="relative group">
      <Icon size={16} className="absolute left-3.5 top-1/2 -translate-y-1/2 text-gray-400 group-focus-within:text-primary transition-colors pointer-events-none" />
      <input
        id={id}
        type={type}
        value={value}
        onChange={(e) => onChange(e.target.value)}
        placeholder=" "
        required
        aria-invalid={invalid || undefined}
        className={`peer w-full h-14 pl-10 pr-10 pt-4 text-sm border shadow-xs ${invalid ? "!border-danger/60" : ""}`}
        {...rest}
      />
      <label
        htmlFor={id}
        className="absolute left-10 top-1/2 -translate-y-1/2 text-sm text-gray-400 pointer-events-none transition-all duration-150
          peer-focus:top-[15px] peer-focus:text-[11px] peer-focus:text-primary
          peer-[:not(:placeholder-shown)]:top-[15px] peer-[:not(:placeholder-shown)]:text-[11px]"
      >
        {label}
      </label>
      {trailing && <div className="absolute right-2.5 top-1/2 -translate-y-1/2">{trailing}</div>}
    </div>
  );
}

// Left half on desktop — brand statement over an abstract SVG of towers
// joined by a data network. Static SVG + CSS: no WebGL on this page.
function BrandPanel() {
  return (
    <aside className="hidden lg:flex relative overflow-hidden bg-[#0B1120] text-white flex-col justify-between p-12">
      <div className="absolute inset-0 bg-[linear-gradient(rgb(255_255_255/0.035)_1px,transparent_1px),linear-gradient(90deg,rgb(255_255_255/0.035)_1px,transparent_1px)] bg-[size:40px_40px] [mask-image:radial-gradient(ellipse_at_40%_60%,black,transparent_75%)]" aria-hidden="true" />
      <div className="absolute -top-40 -left-24 w-[520px] h-[520px] rounded-full bg-blue-600/25 blur-[120px]" aria-hidden="true" />
      <div className="absolute bottom-[-160px] right-[-80px] w-[460px] h-[460px] rounded-full bg-violet-600/25 blur-[120px]" aria-hidden="true" />

      <Link to="/" className="relative" aria-label="Estate360 home">
        <span className="inline-flex items-center gap-2.5">
          <Logo size={30} textClassName="!text-white text-base" />
        </span>
      </Link>

      <CityNetwork />

      <motion.div initial={{ opacity: 0, y: 14 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: 0.6, delay: 0.15, ease: EASE }} className="relative max-w-md">
        <h2 className="text-4xl xl:text-[44px] leading-[1.1] font-semibold tracking-[-0.03em]">
          Governed growth
          <br />
          <span className="bg-gradient-to-r from-blue-300 via-indigo-300 to-violet-300 bg-clip-text text-transparent">starts here.</span>
        </h2>
        <p className="mt-4 text-[15px] text-slate-400 leading-relaxed">
          Campaigns, leads, deals, site visits, quotations and bookings — one pipeline, with compliance enforced at
          every step.
        </p>
      </motion.div>
    </aside>
  );
}

function CityNetwork() {
  const towers = [
    { x: 70, h: 120 }, { x: 130, h: 190 }, { x: 190, h: 150 }, { x: 250, h: 240 },
    { x: 310, h: 170 }, { x: 370, h: 210 }, { x: 430, h: 130 },
  ];
  const base = 330;
  const nodes = towers.map((t) => ({ x: t.x + 20, y: base - t.h - 26 }));
  const path = nodes.map((n, i) => `${i ? "L" : "M"}${n.x},${n.y}`).join(" ");
  return (
    <svg viewBox="0 0 520 360" className="relative w-full max-w-lg mx-auto my-8" aria-hidden="true">
      <defs>
        <linearGradient id="tower" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0" stopColor="#6366F1" stopOpacity="0.35" />
          <stop offset="1" stopColor="#6366F1" stopOpacity="0.02" />
        </linearGradient>
        <linearGradient id="net" x1="0" x2="1">
          <stop offset="0" stopColor="#60A5FA" />
          <stop offset="1" stopColor="#A78BFA" />
        </linearGradient>
      </defs>
      {towers.map((t, i) => (
        <motion.g
          key={i}
          initial={{ opacity: 0, y: 20 }}
          animate={{ opacity: 1, y: 0 }}
          transition={{ duration: 0.7, delay: 0.1 + i * 0.07, ease: EASE }}
        >
          <rect x={t.x} y={base - t.h} width="40" height={t.h} rx="4" fill="url(#tower)" stroke="#818CF8" strokeOpacity="0.45" />
          {Array.from({ length: Math.floor(t.h / 26) }).map((_, r) => (
            <line key={r} x1={t.x + 8} x2={t.x + 32} y1={base - t.h + 16 + r * 24} y2={base - t.h + 16 + r * 24} stroke="#A5B4FC" strokeOpacity="0.18" />
          ))}
        </motion.g>
      ))}
      <line x1="30" x2="490" y1={base} y2={base} stroke="#334155" />
      <motion.path
        d={path}
        fill="none"
        stroke="url(#net)"
        strokeWidth="1.6"
        initial={{ pathLength: 0 }}
        animate={{ pathLength: 1 }}
        transition={{ duration: 1.6, delay: 0.6, ease: "easeInOut" }}
      />
      {nodes.map((n, i) => (
        <motion.g key={i} initial={{ opacity: 0, scale: 0 }} animate={{ opacity: 1, scale: 1 }} transition={{ delay: 0.7 + i * 0.18 }} style={{ transformOrigin: `${n.x}px ${n.y}px` }}>
          <circle cx={n.x} cy={n.y} r="9" fill="#6366F1" fillOpacity="0.18" />
          <circle cx={n.x} cy={n.y} r="3.5" fill="#93C5FD" />
          <line x1={n.x} x2={n.x} y1={n.y + 9} y2={n.y + 24} stroke="#93C5FD" strokeOpacity="0.3" strokeDasharray="2 3" />
        </motion.g>
      ))}
    </svg>
  );
}
