import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { getAuditLog } from "../api/governance";
import { listCampaigns } from "../api/campaigns";
import DecisionBadge from "../components/DecisionBadge";

// Governance Audit Log — UIUX_Design_V1.md §4.4. Table-first, not
// chart-first: a compliance officer needs to find a specific decision
// quickly (Use_Cases_V1.md UC-15), not a visual summary. Aggregate stats
// live on the Governance Dashboard (/governance) instead of here.
export default function GovernanceAuditLog() {
  const [entries, setEntries] = useState([]);
  const [decisionFilter, setDecisionFilter] = useState("");
  const [campaignFilter, setCampaignFilter] = useState("");
  const [campaigns, setCampaigns] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [expandedId, setExpandedId] = useState(null);

  useEffect(() => {
    listCampaigns({}).then(setCampaigns).catch(() => {});
  }, []);

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    getAuditLog({ decision: decisionFilter || undefined, campaignId: campaignFilter || undefined })
      .then((data) => {
        if (!cancelled) setEntries(data);
      })
      .catch((err) => {
        if (!cancelled) setError(err.response?.data?.error?.message ?? "Failed to load audit log");
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [decisionFilter, campaignFilter]);

  return (
    <div className="max-w-4xl mx-auto p-6">
      <div className="flex items-center justify-between mb-4">
        <h1 className="text-xl font-semibold">Governance Audit Log</h1>
        <Link to="/governance" className="text-sm text-primary font-medium">
          ← Governance Dashboard
        </Link>
      </div>

      <div className="mb-4 flex gap-2">
        <select
          className="border rounded px-2 py-1 text-sm"
          value={decisionFilter}
          onChange={(e) => setDecisionFilter(e.target.value)}
        >
          <option value="">All decisions</option>
          <option value="Allowed">Allowed</option>
          <option value="Blocked">Blocked</option>
          <option value="Escalated">Escalated</option>
        </select>
        <select
          className="border rounded px-2 py-1 text-sm"
          value={campaignFilter}
          onChange={(e) => setCampaignFilter(e.target.value)}
        >
          <option value="">All campaigns</option>
          {campaigns.map((c) => (
            <option key={c.id} value={c.id}>
              {c.name}
            </option>
          ))}
        </select>
      </div>

      {loading && <p className="text-neutral text-sm">Loading...</p>}
      {error && <p className="text-danger text-sm">{error}</p>}
      {!loading && !error && entries.length === 0 && (
        <p className="text-neutral text-sm">No governance events logged yet.</p>
      )}

      {!loading && entries.length > 0 && (
        <table className="w-full text-sm border-collapse">
          <thead>
            <tr className="text-left border-b text-neutral">
              <th className="py-2 pr-4">Timestamp</th>
              <th className="py-2 pr-4">Action</th>
              <th className="py-2 pr-4">Proposed By</th>
              <th className="py-2 pr-4">Decision</th>
            </tr>
          </thead>
          <tbody>
            {entries.map((entry) => (
              <>
                <tr
                  key={entry.id}
                  className="border-b hover:bg-gray-50 cursor-pointer"
                  onClick={() => setExpandedId(expandedId === entry.id ? null : entry.id)}
                >
                  <td className="py-2 pr-4">{new Date(entry.timestamp).toLocaleString()}</td>
                  <td className="py-2 pr-4">{entry.action_type}</td>
                  <td className="py-2 pr-4">{entry.proposed_by}</td>
                  <td className="py-2 pr-4">
                    <DecisionBadge decision={entry.decision} />
                  </td>
                </tr>
                {expandedId === entry.id && (
                  <tr key={`${entry.id}-detail`} className="bg-gray-50">
                    <td colSpan={4} className="p-3">
                      <p className="text-xs font-medium text-neutral mb-2">Rule trace</p>
                      <ul className="text-xs space-y-1">
                        {entry.rules_checked.map((rule) => (
                          <li key={rule.rule} className={rule.result ? "text-success" : "text-danger"}>
                            {rule.rule}: {rule.result ? "passed" : "failed"} — {rule.reason}
                          </li>
                        ))}
                      </ul>
                    </td>
                  </tr>
                )}
              </>
            ))}
          </tbody>
        </table>
      )}
    </div>
  );
}
