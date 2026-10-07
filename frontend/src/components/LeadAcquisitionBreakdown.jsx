import { motion } from "framer-motion";

// Feature 6 — Lead Source / Channel breakdown as horizontal bars (no new
// charting library — matches the project's existing bar-style funnel/KPI
// visuals). Built from real Pre-Lead campaign attribution, not UTM alone.
export default function LeadAcquisitionBreakdown({ breakdown }) {
  if (!breakdown || breakdown.by_source.length === 0) {
    return <p className="text-sm text-neutral">No attributed leads yet.</p>;
  }

  return (
    <div className="space-y-3">
      {breakdown.by_source.map((row, i) => (
        <div key={row.source}>
          <div className="flex items-center justify-between gap-3 text-sm mb-1.5">
            <span className="text-gray-700 truncate" title={row.source}>
              {row.source}
            </span>
            <span className="text-xs text-neutral tabular-nums shrink-0">
              <span className="font-semibold text-gray-900">{row.pct.toFixed(0)}%</span> · {row.lead_count} leads
            </span>
          </div>
          <div className="bg-gray-100 rounded-full h-2 overflow-hidden">
            <motion.div
              className="h-full rounded-full bg-gradient-to-r from-primary to-info"
              initial={{ width: 0 }}
              animate={{ width: `${row.pct}%` }}
              transition={{ duration: 0.8, delay: i * 0.06, ease: [0.16, 1, 0.3, 1] }}
            />
          </div>
        </div>
      ))}
    </div>
  );
}
