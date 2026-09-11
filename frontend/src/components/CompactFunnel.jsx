import { formatNumber } from "../utils/format";

// Overview-only compact funnel summary — full funnel with stage-to-stage
// bars belongs to Performance (ConversionFunnel). This is a condensed,
// non-graphical readout of the same stage counts/conversions.
export default function CompactFunnel({ funnel }) {
  if (!funnel) return null;

  return (
    <div className="space-y-1.5">
      {funnel.stages.map((stage, i) => (
        <div key={stage.label}>
          {i > 0 && (
            <p className="text-[11px] text-neutral text-center leading-tight">
              ↓ {stage.conversion_from_previous != null ? `${stage.conversion_from_previous.toFixed(0)}%` : "—"}
            </p>
          )}
          <div className="flex items-center justify-between text-sm">
            <span className="text-neutral">{stage.label}</span>
            <span className="font-medium">{formatNumber(stage.count)}</span>
          </div>
        </div>
      ))}
    </div>
  );
}
