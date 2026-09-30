import { ArrowDown } from "lucide-react";
import { formatNumber } from "../utils/format";

// Overview-only compact funnel summary — full funnel with stage-to-stage
// bars belongs to Performance (ConversionFunnel). This is a condensed,
// non-graphical readout of the same stage counts/conversions.
export default function CompactFunnel({ funnel }) {
  if (!funnel) return null;

  return (
    <div className="space-y-1">
      {funnel.stages.map((stage, i) => (
        <div key={stage.label}>
          {i > 0 && (
            <p className="flex items-center gap-1.5 pl-1 h-5 text-[11px] text-neutral">
              <ArrowDown size={11} className="text-gray-400" />
              <span className="tabular-nums">{stage.conversion_from_previous != null ? `${stage.conversion_from_previous.toFixed(0)}%` : "—"}</span>
            </p>
          )}
          <div className="flex items-center justify-between text-sm rounded-lg px-2.5 py-1.5 bg-gray-50/70">
            <span className="text-gray-700">{stage.label}</span>
            <span className="font-semibold text-gray-900 tabular-nums">{formatNumber(stage.count)}</span>
          </div>
        </div>
      ))}
    </div>
  );
}
