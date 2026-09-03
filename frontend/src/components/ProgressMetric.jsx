import { formatNumber } from "../utils/format";

// Feature 1 — Target vs Actual. Never fabricates a target; "Not set" is a
// distinct state from "0". Progress bar caps at 100% but the actual number
// is never capped, so overshoot is still visible.
const STATUS_STYLES = {
  not_set: "text-neutral",
  on_track: "text-info",
  behind_target: "text-warning",
  target_achieved: "text-success",
};

const STATUS_LABELS = {
  not_set: "Not set",
  on_track: "On Track",
  behind_target: "Behind Target",
  target_achieved: "Target Achieved",
};

export default function ProgressMetric({ metric }) {
  if (!metric) return null;
  const { label, actual, target, progress_pct, status } = metric;

  return (
    <div className="border rounded p-3">
      <div className="flex items-center justify-between mb-1">
        <span className="text-xs text-neutral">{label}</span>
        <span className={`text-xs font-medium ${STATUS_STYLES[status] ?? "text-neutral"}`}>
          {STATUS_LABELS[status] ?? status}
        </span>
      </div>
      <p className="text-sm font-semibold mb-1">
        {formatNumber(actual)} <span className="text-neutral font-normal">/ {target == null ? "Not set" : formatNumber(target)}</span>
      </p>
      {target != null && (
        <div className="bg-gray-100 rounded h-2 overflow-hidden">
          <div
            className={`h-2 rounded ${status === "target_achieved" ? "bg-success" : status === "behind_target" ? "bg-warning" : "bg-primary"}`}
            style={{ width: `${progress_pct ?? 0}%` }}
          />
        </div>
      )}
    </div>
  );
}
