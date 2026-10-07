import { motion } from "framer-motion";
import { ArrowDown } from "lucide-react";
import AnimatedNumber from "../AnimatedNumber";
import { EASE } from "../animations/motion";

const SHADES = ["from-primary to-accent", "from-accent to-info", "from-info to-violet-400", "from-violet-400 to-fuchsia-400"];

// Stage funnel with conversion between consecutive stages. Bar width is
// relative to the first stage; hovering a row explains the conversion.
export default function FunnelChart({ stages }) {
  const top = stages[0]?.count || 0;
  return (
    <ol className="space-y-1">
      {stages.map((stage, i) => {
        const pct = top > 0 ? (stage.count / top) * 100 : 0;
        const prev = stages[i - 1];
        // Prefer a conversion the backend supplied; otherwise derive it.
        const conv = stage.conversion !== undefined ? stage.conversion : prev && prev.count > 0 ? (stage.count / prev.count) * 100 : null;
        return (
          <li key={stage.label}>
            {i > 0 && (
              <div className="flex items-center gap-2 pl-2 h-6 text-[11px] text-neutral">
                <ArrowDown size={11} className="text-gray-400" />
                <span className="tabular-nums font-medium text-gray-600">{conv != null ? `${conv.toFixed(1)}%` : "—"}</span>
                <span>conversion</span>
              </div>
            )}
            <div className="group relative">
              <div className="flex items-center justify-between text-sm mb-1.5">
                <span className="text-gray-700 font-medium">{stage.label}</span>
                <span className="font-semibold text-gray-900 tabular-nums">
                  <AnimatedNumber value={stage.count} />
                </span>
              </div>
              <div className="h-2.5 rounded-full bg-gray-100 overflow-hidden">
                <motion.div
                  className={`h-full rounded-full bg-gradient-to-r ${SHADES[i % SHADES.length]}`}
                  initial={{ width: 0 }}
                  animate={{ width: `${Math.max(pct, stage.count > 0 ? 2 : 0)}%` }}
                  transition={{ duration: 0.9, delay: 0.15 + i * 0.1, ease: EASE }}
                />
              </div>
              {prev && (
                <div
                  role="tooltip"
                  className="pointer-events-none absolute right-0 -top-9 z-10 px-2.5 py-1.5 rounded-lg bg-navy text-white ring-1 ring-white/10 text-xs whitespace-nowrap shadow-lift opacity-0 translate-y-1 group-hover:opacity-100 group-hover:translate-y-0 transition-all duration-150"
                >
                  {prev.label} → {stage.label} · {conv != null ? `${conv.toFixed(1)}% conversion` : "no data"}
                </div>
              )}
            </div>
          </li>
        );
      })}
    </ol>
  );
}
