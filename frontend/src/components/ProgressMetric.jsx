import { motion } from "framer-motion";
import { formatNumber } from "../utils/format";

// Feature 1 — Target vs Actual. Never fabricates a target; "Not set" is a
// distinct state from "0". Progress bar caps at 100% but the actual number
// is never capped, so overshoot is still visible.
const STATUS = {
  not_set: ["pill-neutral", "Not set", "bg-gray-300"],
  on_track: ["pill-violet", "On Track", "bg-primary"],
  behind_target: ["pill-warning", "Behind Target", "bg-warning"],
  target_achieved: ["pill-success", "Target Achieved", "bg-success"],
};

export default function ProgressMetric({ metric }) {
  if (!metric) return null;
  const { label, actual, target, progress_pct, status } = metric;
  const [pill, statusLabel, bar] = STATUS[status] ?? ["pill-neutral", status, "bg-primary"];

  return (
    <div className="rounded-xl border border-gray-100 bg-gray-50/50 p-3.5">
      <div className="flex items-center justify-between gap-2 mb-2">
        <span className="text-xs text-neutral">{label}</span>
        <span className={`${pill} !text-[10px]`}>{statusLabel}</span>
      </div>
      <p className="text-lg font-semibold text-gray-900 tabular-nums">
        {formatNumber(actual)} <span className="text-sm text-neutral font-normal">/ {target == null ? "Not set" : formatNumber(target)}</span>
      </p>
      {target != null && (
        <div className="mt-2 bg-gray-100 rounded-full h-1.5 overflow-hidden">
          <motion.div className={`h-full rounded-full ${bar}`} initial={{ width: 0 }} animate={{ width: `${progress_pct ?? 0}%` }} transition={{ duration: 0.8, ease: [0.16, 1, 0.3, 1] }} />
        </div>
      )}
    </div>
  );
}
