import { formatNumber } from "../utils/format";

// Feature 4 — funnel with absolute counts + stage-to-stage conversion %.
// A zero denominator renders "—", never a misleading 0%.
export default function ConversionFunnel({ funnel }) {
  if (!funnel) return null;
  const max = Math.max(1, ...funnel.stages.map((s) => s.count));

  return (
    <div className="border rounded p-4 space-y-2">
      {funnel.stages.map((stage, i) => (
        <div key={stage.label}>
          {i > 0 && (
            <p className="text-xs text-neutral text-center py-0.5">
              ↓ {stage.conversion_from_previous != null ? `${stage.conversion_from_previous.toFixed(0)}%` : "—"}
            </p>
          )}
          <div className="flex items-center gap-3">
            <span className="w-24 text-xs text-neutral">{stage.label}</span>
            <div className="flex-1 bg-gray-100 rounded h-4 overflow-hidden">
              <div className="bg-primary h-4 rounded" style={{ width: `${(stage.count / max) * 100}%` }} />
            </div>
            <span className="w-10 text-right text-xs font-medium">{formatNumber(stage.count)}</span>
          </div>
        </div>
      ))}
    </div>
  );
}
