import { motion } from "framer-motion";
import { AlertTriangle } from "lucide-react";
import { EASE } from "../animations/motion";

// Stage-to-stage drop-off. The worst step gets a calm amber flag rather than
// alarming red — this is a signal to investigate, not an error.
export default function DropoffList({ steps }) {
  const valid = steps.filter((s) => s.dropPct != null);
  const worst = valid.length ? valid.reduce((a, b) => (b.dropPct > a.dropPct ? b : a)) : null;
  return (
    <ul className="space-y-4">
      {steps.map((s, i) => {
        const isWorst = worst && s.key === worst.key && s.dropPct > 0;
        return (
          <li key={s.key}>
            <div className="flex items-center justify-between gap-3 text-sm mb-1.5">
              <span className="text-gray-700 truncate">{s.label}</span>
              <span className="flex items-center gap-2 shrink-0">
                {isWorst && (
                  <span className="pill-warning !py-0 h-5">
                    <AlertTriangle size={11} /> Highest drop-off
                  </span>
                )}
                <span className={`tabular-nums font-semibold ${isWorst ? "text-warning" : "text-gray-900"}`}>
                  {s.dropPct != null ? `${s.dropPct.toFixed(1)}%` : "—"}
                </span>
              </span>
            </div>
            <div className="h-2 rounded-full bg-gray-100 overflow-hidden">
              <motion.div
                className={`h-full rounded-full ${isWorst ? "bg-warning/80" : "bg-gray-400/70"}`}
                initial={{ width: 0 }}
                animate={{ width: `${s.dropPct ?? 0}%` }}
                transition={{ duration: 0.9, delay: 0.2 + i * 0.1, ease: EASE }}
              />
            </div>
            <p className="text-[11px] text-neutral mt-1 tabular-nums">
              {s.lost != null ? `${s.lost.toLocaleString()} did not progress` : "No data in this period"}
            </p>
          </li>
        );
      })}
    </ul>
  );
}
