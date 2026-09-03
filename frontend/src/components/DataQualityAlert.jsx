import { formatCurrency } from "../utils/format";

// Feature 5 — deterministic funnel-health section. States WHAT is
// inconsistent only; never explains WHY (no fabricated causes).
export default function DataQualityAlert({ health, performance }) {
  if (!health) return null;

  return (
    <div className="border rounded p-4 space-y-2">
      {health.is_healthy && health.issues.length === 0 && (
        <p className="text-sm text-success">✓ Funnel counts are internally consistent.</p>
      )}
      {health.issues.map((issue) => (
        <p key={issue.code} className="text-sm text-warning">
          ⚠ {issue.message}
        </p>
      ))}
      {health.budget_exceeded && (
        <div className="text-sm text-warning border-t pt-2 mt-2">
          <p>⚠ Budget exceeded</p>
          <p className="text-xs text-neutral">
            Actual Spend: {formatCurrency(performance?.actual_spend)} · Budget: {formatCurrency(performance?.budget)}
          </p>
        </div>
      )}
    </div>
  );
}
