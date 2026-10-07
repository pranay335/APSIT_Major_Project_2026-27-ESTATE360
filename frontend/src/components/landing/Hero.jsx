import { lazy, Suspense, useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { motion } from "framer-motion";
import { ArrowRight, ShieldCheck, Sparkles, CheckCircle2 } from "lucide-react";
import { EASE } from "../animations/motion";
import { PIPELINE_STAGES } from "./data";

// three.js lives in its own chunk and is requested only after the hero
// text has painted — the headline never waits on WebGL.
const HeroScene = lazy(() => import("./HeroScene"));

const LINES = [
  { text: "Every lead, deal,", gradient: false },
  { text: "and decision —", gradient: false },
  { text: "governed end to end.", gradient: true },
];

export default function Hero() {
  return (
    <section id="overview" className="relative overflow-hidden pt-28 sm:pt-32 pb-16 lg:pb-8 lg:min-h-[88vh] flex items-center">
      <div className="absolute inset-0 bg-grid [mask-image:radial-gradient(ellipse_70%_60%_at_50%_30%,black,transparent)]" aria-hidden="true" />
      <div className="absolute -top-40 -left-32 w-[520px] h-[520px] rounded-full bg-primary/15 blur-[110px]" aria-hidden="true" />
      <div className="absolute -top-24 right-[-120px] w-[480px] h-[480px] rounded-full bg-info/15 blur-[110px]" aria-hidden="true" />

      <div className="relative w-full max-w-6xl mx-auto px-5 sm:px-6 grid lg:grid-cols-[1.2fr_1fr] gap-10 lg:gap-6 items-center">
        <div>
          <motion.span
            initial={{ opacity: 0, y: 10 }}
            animate={{ opacity: 1, y: 0 }}
            transition={{ duration: 0.5, ease: EASE }}
            className="inline-flex items-center gap-2 h-7 pl-1 pr-3 rounded-full glass text-xs font-medium text-gray-700 shadow-xs"
          >
            <span className="inline-flex items-center gap-1 h-5 px-2 rounded-full bg-primary/10 text-primary">
              <Sparkles size={11} /> AI-native
            </span>
            Governance-first real estate CRM
          </motion.span>

          <h1 className="mt-6 text-[40px] leading-[1.05] sm:text-6xl lg:text-[48px] xl:text-[56px] lg:whitespace-nowrap font-semibold tracking-[-0.035em] text-gray-900">
            {LINES.map((line, i) => (
              <span key={line.text} className="block overflow-hidden pb-1">
                <motion.span
                  className={`block ${line.gradient ? "gradient-text" : ""}`}
                  initial={{ opacity: 0, y: 25 }}
                  animate={{ opacity: 1, y: 0 }}
                  transition={{ duration: 0.7, delay: 0.1 + i * 0.12, ease: EASE }}
                >
                  {line.text}
                </motion.span>
              </span>
            ))}
          </h1>

          <motion.p
            initial={{ opacity: 0, y: 14 }}
            animate={{ opacity: 1, y: 0 }}
            transition={{ duration: 0.6, delay: 0.5, ease: EASE }}
            className="mt-6 text-base sm:text-lg leading-relaxed text-neutral max-w-xl"
          >
            Estate360 runs the full pipeline from campaign to booking — with a real compliance engine
            (DNC, TRAI calling hours, consent, discount approval) enforced at every step, not bolted on after.
          </motion.p>

          <motion.div
            initial={{ opacity: 0, y: 14 }}
            animate={{ opacity: 1, y: 0 }}
            transition={{ duration: 0.6, delay: 0.62, ease: EASE }}
            className="mt-8 flex flex-col sm:flex-row gap-3"
          >
            <Link to="/login" className="btn-primary btn-shine btn-lg group">
              Explore Estate360
              <ArrowRight size={16} className="transition-transform duration-200 group-hover:translate-x-1" />
            </Link>
            <a href="#platform" className="btn-secondary btn-lg group">
              View Platform
              <ArrowRight size={16} className="text-gray-400 transition-transform duration-200 group-hover:translate-x-1" />
            </a>
          </motion.div>

          <motion.ul
            initial={{ opacity: 0 }}
            animate={{ opacity: 1 }}
            transition={{ duration: 0.6, delay: 0.8 }}
            className="mt-8 flex flex-wrap gap-x-5 gap-y-2 text-[13px] text-neutral"
          >
            {["Deterministic hard rules", "Full audit trail", "Human approval gates"].map((t) => (
              <li key={t} className="flex items-center gap-1.5">
                <CheckCircle2 size={14} className="text-success" /> {t}
              </li>
            ))}
          </motion.ul>
        </div>

        <HeroVisual />
      </div>
    </section>
  );
}

function HeroVisual() {
  const [webgl, setWebgl] = useState(true);
  const [ready, setReady] = useState(false);
  const onUnsupported = useCallback(() => setWebgl(false), []);

  // Defer the 3D chunk until after first paint + idle, so it never competes
  // with the headline for main-thread time.
  useEffect(() => {
    const idle = window.requestIdleCallback ?? ((cb) => setTimeout(cb, 300));
    const cancel = window.cancelIdleCallback ?? clearTimeout;
    const id = idle(() => setReady(true));
    return () => cancel(id);
  }, []);

  return (
    <motion.div
      initial={{ opacity: 0, scale: 0.97 }}
      animate={{ opacity: 1, scale: 1 }}
      transition={{ duration: 0.9, delay: 0.25, ease: EASE }}
      className="relative h-[380px] sm:h-[460px] lg:h-[560px]"
    >
      <div className="absolute inset-6 rounded-[32px] bg-gradient-to-br from-primary/10 via-accent/5 to-info/10 blur-2xl" aria-hidden="true" />

      {ready && webgl ? (
        <Suspense fallback={<PipelineFallback />}>
          <HeroScene className="absolute inset-0" onUnsupported={onUnsupported} />
        </Suspense>
      ) : (
        <PipelineFallback />
      )}

      <motion.div
        initial={{ opacity: 0, y: 12 }}
        animate={{ opacity: 1, y: 0 }}
        transition={{ duration: 0.6, delay: 0.9, ease: EASE }}
        className="absolute left-0 sm:left-2 bottom-10 sm:bottom-16 glass rounded-2xl shadow-lift px-4 py-3 w-60"
      >
        <div className="flex items-center gap-2 text-xs font-medium text-gray-900">
          <span className="relative flex w-2 h-2">
            <span className="absolute inset-0 rounded-full bg-success animate-pulse-ring" />
            <span className="relative w-2 h-2 rounded-full bg-success" />
          </span>
          Governance check · passed
        </div>
        <p className="text-[11px] text-neutral mt-1.5 leading-snug">Calling hours 09:00–21:00 IST · consent on file · not on DNC</p>
      </motion.div>

      <motion.div
        initial={{ opacity: 0, y: -12 }}
        animate={{ opacity: 1, y: 0 }}
        transition={{ duration: 0.6, delay: 1.05, ease: EASE }}
        className="absolute right-0 sm:right-2 top-6 sm:top-10 glass rounded-2xl shadow-lift px-4 py-3 w-56"
      >
        <div className="flex items-center gap-2">
          <span className="w-7 h-7 rounded-lg bg-primary/10 text-primary flex items-center justify-center">
            <ShieldCheck size={15} />
          </span>
          <div>
            <p className="text-xs font-medium text-gray-900">Discount 7% requested</p>
            <p className="text-[11px] text-warning">Escalated for approval</p>
          </div>
        </div>
      </motion.div>
    </motion.div>
  );
}

// SVG pipeline — shown while the 3D chunk loads, and permanently when
// WebGL is unavailable. Carries the same meaning as the 3D scene.
function PipelineFallback() {
  const pts = PIPELINE_STAGES.map((s, i) => ({ ...s, x: 60 + i * 60, y: 200 + Math.sin((i / 6) * Math.PI) * -110 }));
  const d = pts.map((p, i) => `${i ? "L" : "M"}${p.x},${p.y}`).join(" ");
  return (
    <svg viewBox="0 0 480 320" className="absolute inset-0 w-full h-full" aria-hidden="true">
      <defs>
        <linearGradient id="hero-line" x1="0" x2="1">
          <stop offset="0" stopColor="#2563EB" />
          <stop offset="1" stopColor="#7C3AED" />
        </linearGradient>
      </defs>
      <path d={d} fill="none" stroke="url(#hero-line)" strokeWidth="2" strokeOpacity="0.6" />
      <path d={d} fill="none" stroke="url(#hero-line)" strokeWidth="2" strokeDasharray="4 16" className="animate-[dash-flow_1.6s_linear_infinite]" />
      {pts.map((p) => (
        <g key={p.label}>
          <circle cx={p.x} cy={p.y} r="12" fill="#6366F1" fillOpacity="0.12" />
          <circle cx={p.x} cy={p.y} r="5" fill="#2563EB" />
          <text x={p.x} y={p.y + 26} textAnchor="middle" className="fill-gray-500" fontSize="10">
            {p.label}
          </text>
        </g>
      ))}
    </svg>
  );
}
