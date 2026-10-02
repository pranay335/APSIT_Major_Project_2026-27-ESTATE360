import { useState } from "react";
import { Check, Pencil, Wallet, X } from "lucide-react";
import { updateCampaign } from "../../api/campaigns";
import { useToast } from "../ui/Toast";
import { InlineError } from "../ui/States";
import { formatCurrency } from "../../utils/format";

// Manual entry of a campaign's actual spend. The same rule is enforced by the
// backend (0 <= spend <= allocated budget), so this validation is for fast
// feedback — it is not the only line of defence.
export default function SpendEditor({ campaignId, budget, actualSpend, onSaved }) {
  const { notify } = useToast();
  const [editing, setEditing] = useState(false);
  const [value, setValue] = useState("");
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState(null);

  const hasBudget = budget != null;
  const spent = actualSpend ?? 0;
  const pct = hasBudget && budget > 0 ? Math.min(100, (spent / budget) * 100) : 0;

  function startEditing() {
    setValue(actualSpend != null ? String(actualSpend) : "");
    setError(null);
    setEditing(true);
  }

  function validate(raw) {
    if (raw.trim() === "") return "Enter an amount.";
    const n = Number(raw);
    if (!Number.isFinite(n)) return "Enter a valid number.";
    if (n < 0) return "Spend can't be negative.";
    if (n > budget) return `Spend can't be greater than the allocated budget (${formatCurrency(budget)}).`;
    return null;
  }

  async function handleSave(e) {
    e.preventDefault();
    const problem = validate(value);
    if (problem) {
      setError(problem);
      return;
    }
    setSaving(true);
    setError(null);
    try {
      await updateCampaign(campaignId, { actual_spend: Number(value) });
      notify("Actual spend updated");
      setEditing(false);
      await onSaved?.();
    } catch (err) {
      setError(err.response?.data?.error?.message ?? "Couldn't save the spend. Please try again.");
    } finally {
      setSaving(false);
    }
  }

  return (
    <section className="card p-5">
      <div className="flex items-start justify-between gap-3">
        <h2 className="flex items-center gap-2.5 text-[15px] font-semibold text-gray-900">
          <span className="w-8 h-8 rounded-lg bg-gray-100 text-gray-600 flex items-center justify-center shrink-0">
            <Wallet size={16} strokeWidth={1.9} />
          </span>
          Budget &amp; actual spend
        </h2>
        {!editing && (
          <button onClick={startEditing} disabled={!hasBudget} className="btn-secondary btn-sm" title={hasBudget ? undefined : "Allocate a budget first"}>
            <Pencil size={13} /> Edit spend
          </button>
        )}
      </div>

      {editing ? (
        <form onSubmit={handleSave} className="mt-4" noValidate>
          <label htmlFor="actual-spend" className="field-label">
            Actual spend (max {formatCurrency(budget)})
          </label>
          <div className="flex flex-col sm:flex-row gap-2">
            <div className="relative flex-1 sm:max-w-xs">
              <span className="absolute left-3 top-1/2 -translate-y-1/2 text-sm text-gray-400">₹</span>
              <input
                id="actual-spend"
                type="number"
                min="0"
                max={budget}
                step="any"
                autoFocus
                className="field pl-7 tabular-nums"
                value={value}
                onChange={(e) => {
                  setValue(e.target.value);
                  setError(null);
                }}
                aria-invalid={error ? true : undefined}
              />
            </div>
            <div className="flex gap-2">
              <button type="submit" disabled={saving} className="btn-primary">
                <Check size={14} /> {saving ? "Saving…" : "Save"}
              </button>
              <button type="button" onClick={() => setEditing(false)} disabled={saving} className="btn-secondary">
                <X size={14} /> Cancel
              </button>
            </div>
          </div>
          {error && (
            <div className="mt-3">
              <InlineError>{error}</InlineError>
            </div>
          )}
        </form>
      ) : (
        <div className="mt-4">
          <div className="flex flex-wrap items-end justify-between gap-x-6 gap-y-1">
            <p className="text-2xl font-semibold text-gray-900 tabular-nums">
              {actualSpend != null ? formatCurrency(actualSpend) : "Not recorded"}
              {hasBudget && <span className="text-sm font-normal text-neutral"> of {formatCurrency(budget)}</span>}
            </p>
            {hasBudget && actualSpend != null && (
              <p className="text-xs text-neutral tabular-nums">{formatCurrency(budget - actualSpend)} remaining</p>
            )}
          </div>
          {hasBudget && (
            <div className="mt-3 h-2 rounded-full bg-gray-100 overflow-hidden">
              <div className="h-full rounded-full bg-gradient-to-r from-primary to-info" style={{ width: `${pct}%` }} />
            </div>
          )}
          <p className="mt-3 text-xs text-neutral">
            {hasBudget
              ? "Cost per lead, cost per qualified lead and ROI are calculated from this figure."
              : "No budget is allocated to this campaign yet, so spend can't be recorded."}
          </p>
        </div>
      )}
    </section>
  );
}
