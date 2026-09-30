import { motion } from "framer-motion";
import { EASE } from "../animations/motion";

const STATUS = {
  online: { label: "Online", dot: "bg-success", text: "text-success", ring: "rgb(var(--success))" },
  warning: { label: "Attention", dot: "bg-warning", text: "text-warning", ring: "rgb(var(--warning))" },
  offline: { label: "Offline", dot: "bg-danger", text: "text-danger", ring: "rgb(var(--danger))" },
};

// Pulsing status dot — green when online, amber when attention is needed,
// red (no pulse) when the engine can't be reached.
export function StatusDot({ status = "online", size = 8 }) {
  const s = STATUS[status];
  return (
    <span className="relative inline-flex shrink-0" style={{ width: size, height: size }}>
      {status !== "offline" && <span className={`absolute inset-0 rounded-full ${s.dot} animate-pulse-ring`} />}
      <span className={`relative w-full h-full rounded-full ${s.dot}`} />
    </span>
  );
}

export function statusMeta(status) {
  return STATUS[status];
}

// Circular gauge. `value` is 0..1 (or null → empty ring).
export function StatusRing({ value, status = "online", size = 128, stroke = 10, label, sublabel }) {
  const r = (size - stroke) / 2;
  const c = 2 * Math.PI * r;
  const s = STATUS[status];
  return (
    <div className="relative shrink-0" style={{ width: size, height: size }}>
      {status !== "offline" && (
        <span className="absolute inset-3 rounded-full animate-pulse-ring opacity-40" style={{ boxShadow: `0 0 0 2px ${s.ring}` }} aria-hidden="true" />
      )}
      <svg width={size} height={size} className="-rotate-90">
        <circle cx={size / 2} cy={size / 2} r={r} fill="none" stroke="rgb(var(--gray-100))" strokeWidth={stroke} />
        <motion.circle
          cx={size / 2}
          cy={size / 2}
          r={r}
          fill="none"
          stroke={s.ring}
          strokeWidth={stroke}
          strokeLinecap="round"
          strokeDasharray={c}
          initial={{ strokeDashoffset: c }}
          animate={{ strokeDashoffset: c * (1 - (value ?? 0)) }}
          transition={{ duration: 1.2, ease: EASE, delay: 0.2 }}
        />
      </svg>
      <div className="absolute inset-0 flex flex-col items-center justify-center text-center">
        <span className="text-2xl font-semibold text-gray-900 tabular-nums">{label}</span>
        {sublabel && <span className="text-[11px] text-neutral mt-0.5">{sublabel}</span>}
      </div>
    </div>
  );
}
