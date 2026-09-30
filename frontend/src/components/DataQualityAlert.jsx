import { AlertTriangle, CheckCircle2, Wallet } from "lucide-react";
import { formatCurrency } from "../utils/format";

// Feature 5 — deterministic funnel-health section. States WHAT is
// inconsistent only; never explains WHY (no fabricated causes).
export default function DataQualityAlert({ health, performance }) {
  if (!health) return null;

  return (
    <div className="space-y-2">
      {health.is_healthy && health.issues.length === 0 && (
        <p className="flex items-center gap-2 text-sm text-success rounded-xl bg-success/[0.06] border border-success/15 px-3 py-2.5">
          <CheckCircle2 size={15} className="shrink-0" /> Funnel counts are internally consistent.
        </p>
      )}
      {health.issues.map((issue) => (
        <p key={issue.code} className="flex items-start gap-2 text-sm text-warning rounded-xl bg-warning/[0.06] border border-warning/20 px-3 py-2.5">
          <AlertTriangle size={15} className="shrink-0 mt-0.5" /> {issue.message}
        </p>
      ))}
      {health.budget_exceeded && (
        <div className="flex items-start gap-2 text-sm text-warning rounded-xl bg-warning/[0.06] border border-warning/20 px-3 py-2.5">
          <Wallet size={15} className="shrink-0 mt-0.5" />
          <div>
            <p className="font-medium">Budget exceeded</p>
            <p className="text-xs text-neutral mt-0.5">
              Actual spend {formatCurrency(performance?.actual_spend)} · Budget {formatCurrency(performance?.budget)}
            </p>
          </div>
        </div>
      )}
    </div>
  );
}
