import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { getGovernanceSummary } from "../api/governance";

// Governance Dashboard — a compliance-officer landing page, distinct from
// the row-level Audit Log (GovernanceAuditLog.jsx). Real stats aggregated
// over the FULL audit log via GET /governance/summary, never mocked.
export default function GovernanceDashboard() {
  const [summary, setSummary] = useState(null);
  const [error, setError] = useState(null);

  useEffect(() => {
    let cancelled = false;
    getGovernanceSummary()
      .then((data) => {
        if (!cancelled) setSummary(data);
      })
      .catch((err) => {
        if (!cancelled) setError(err.response?.data?.error?.message ?? "Failed to load governance summary");
      });
    return () => {
      cancelled = true;
    };
  }, []);

  if (error) return <p className="text-danger p-6">{error}</p>;
  if (!summary) return <p className="text-neutral p-6">Loading...</p>;

  const allowedPct = summary.total_entries > 0 ? Math.round((summary.allowed_count / summary.total_entries) * 100) : null;

  return (
    <div className="max-w-5xl mx-auto px-6 py-8 space-y-6">
      <div className="flex items-start justify-between">
        <div>
          <h1 className="text-2xl font-semibold text-gray-900">Governance Dashboard</h1>
          <p className="text-sm text-neutral mt-1">
            Every proposed action evaluated by the hard-rule Governance Engine — DNC, calling hours, consent, DLT
            templates, discount and high-value-deal gates.
          </p>
        </div>
        <Link to="/governance/audit-log" className="text-sm text-primary font-medium whitespace-nowrap">
          View Full Audit Log →
        </Link>
      </div>

      {summary.total_entries === 0 ? (
        <div className="border border-gray-200 rounded-xl p-10 bg-white text-center">
          <p className="text-4xl mb-3">🛡</p>
          <p className="text-sm text-gray-700">No governance events logged yet.</p>
          <p className="text-xs text-neutral mt-1">
            Entries appear here once a lead, campaign, or deal action is evaluated by the Governance Engine.
          </p>
        </div>
      ) : (
        <>
          <div className="grid grid-cols-4 gap-4">
            <KPICard icon="🛡" label="Total Evaluations" value={summary.total_entries.toLocaleString()} />
            <KPICard
              icon="✓"
              label="Allowed"
              value={allowedPct != null ? `${summary.allowed_count.toLocaleString()} (${allowedPct}%)` : "—"}
              tone="success"
            />
            <KPICard icon="⛔" label="Blocked" value={summary.blocked_count.toLocaleString()} tone="danger" />
            <KPICard
              icon="⏳"
              label="Pending Human Approval"
              value={summary.pending_human_approval_count.toLocaleString()}
              tone="warning"
            />
          </div>

          <div className="border border-gray-200 rounded-xl p-5 bg-white">
            <h2 className="text-sm font-semibold text-gray-900 mb-1">Rule Failure Breakdown</h2>
            <p className="text-xs text-neutral mb-4">
              How many evaluations each hard rule has blocked or escalated, across all logged actions.
            </p>
            {summary.rule_failure_counts.length === 0 ? (
              <p className="text-sm text-neutral">No rule has failed in any logged evaluation.</p>
            ) : (
              <ul className="space-y-2">
                {summary.rule_failure_counts.map((rf) => {
                  const pct = Math.round((rf.failure_count / summary.total_entries) * 100);
                  return (
                    <li key={rf.rule} className="flex items-center gap-3">
                      <span className="text-sm text-gray-900 w-48 shrink-0">{rf.rule}</span>
                      <div className="flex-1 h-2 rounded-full bg-gray-100 overflow-hidden">
                        <div className="h-full bg-danger/60" style={{ width: `${Math.max(pct, 3)}%` }} />
                      </div>
                      <span className="text-xs text-neutral w-20 text-right shrink-0">
                        {rf.failure_count.toLocaleString()} failure{rf.failure_count === 1 ? "" : "s"}
                      </span>
                    </li>
                  );
                })}
              </ul>
            )}
          </div>
        </>
      )}
    </div>
  );
}

const TONE_STYLES = {
  default: "bg-blue-50 text-primary",
  success: "bg-success/10 text-success",
  danger: "bg-danger/10 text-danger",
  warning: "bg-warning/10 text-warning",
};

function KPICard({ icon, label, value, tone = "default" }) {
  return (
    <div className="border border-gray-200 rounded-xl p-4 bg-white flex items-center gap-3">
      <span className={`w-10 h-10 rounded-lg flex items-center justify-center text-lg shrink-0 ${TONE_STYLES[tone]}`}>
        {icon}
      </span>
      <div>
        <p className="text-xs text-neutral">{label}</p>
        <p className="text-xl font-semibold text-gray-900">{value}</p>
      </div>
    </div>
  );
}
