import { Fragment, useEffect, useMemo, useState } from "react";
import { AnimatePresence, motion } from "framer-motion";
import { ChevronRight, CheckCircle2, XCircle, ScrollText, Search } from "lucide-react";
import { getAuditLog } from "../api/governance";
import { listCampaigns } from "../api/campaigns";
import DecisionBadge from "../components/DecisionBadge";
import PageHeader from "../components/ui/PageHeader";
import SegmentedControl from "../components/ui/SegmentedControl";
import { EmptyState, ErrorState, TableSkeleton } from "../components/ui/States";

// Governance Audit Log — UIUX_Design_V1.md §4.4. Table-first, not
// chart-first: a compliance officer needs to find a specific decision
// quickly (Use_Cases_V1.md UC-15), not a visual summary. Aggregate stats
// live on the Governance Center (/governance) instead of here.
const DECISIONS = [
  { value: "", label: "All" },
  { value: "Allowed", label: "Allowed" },
  { value: "Blocked", label: "Blocked" },
  { value: "Escalated", label: "Escalated" },
];

export default function GovernanceAuditLog() {
  const [entries, setEntries] = useState([]);
  const [decisionFilter, setDecisionFilter] = useState("");
  const [campaignFilter, setCampaignFilter] = useState("");
  const [search, setSearch] = useState("");
  const [campaigns, setCampaigns] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [expandedId, setExpandedId] = useState(null);
  const [reloadKey, setReloadKey] = useState(0);

  useEffect(() => {
    listCampaigns({}).then(setCampaigns).catch(() => {});
  }, []);

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    setError(null);
    getAuditLog({ decision: decisionFilter || undefined, campaignId: campaignFilter || undefined })
      .then((data) => {
        if (!cancelled) setEntries(data);
      })
      .catch(() => {
        if (!cancelled) setError("Unable to load the audit log.");
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [decisionFilter, campaignFilter, reloadKey]);

  const visible = useMemo(() => {
    const q = search.trim().toLowerCase();
    if (!q) return entries;
    return entries.filter(
      (e) =>
        e.action_type.toLowerCase().includes(q) ||
        e.proposed_by.toLowerCase().includes(q) ||
        e.rules_checked.some((r) => r.rule.toLowerCase().includes(q) || r.reason.toLowerCase().includes(q))
    );
  }, [entries, search]);

  return (
    <div className="page">
      <PageHeader
        breadcrumbs={[{ label: "Governance", to: "/governance" }, { label: "Audit log" }]}
        title="Audit Log"
        description="Every governance decision with its complete rule trace. Select a row to inspect why."
      />

      <div className="card p-3 mb-4 flex flex-col lg:flex-row gap-3 lg:items-center">
        <div className="relative flex-1 min-w-0">
          <Search size={15} className="absolute left-3 top-1/2 -translate-y-1/2 text-gray-400" />
          <input
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Search action, actor, rule or reason…"
            className="field pl-9"
            aria-label="Search audit log"
          />
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <SegmentedControl options={DECISIONS} value={decisionFilter} onChange={setDecisionFilter} ariaLabel="Filter by decision" size="sm" />
          <select className="field !w-auto !h-9 min-w-[180px]" value={campaignFilter} onChange={(e) => setCampaignFilter(e.target.value)} aria-label="Filter by campaign">
            <option value="">All campaigns</option>
            {campaigns.map((c) => (
              <option key={c.id} value={c.id}>
                {c.name}
              </option>
            ))}
          </select>
        </div>
      </div>

      {loading && <TableSkeleton rows={8} cols={6} />}
      {!loading && error && <ErrorState description={error} onRetry={() => setReloadKey((k) => k + 1)} />}
      {!loading && !error && visible.length === 0 && (
        <EmptyState
          icon={ScrollText}
          title={entries.length === 0 ? "No governance events logged yet" : "No entries match your search"}
          description={
            entries.length === 0
              ? "Entries appear once a lead, campaign, or deal action is evaluated by the Governance Engine."
              : "Try a different search term or clear the filters."
          }
        />
      )}

      {!loading && !error && visible.length > 0 && (
        <div className="card overflow-hidden">
          <div className="table-wrap">
            <table className="table-e">
              <thead>
                <tr>
                  <th className="w-8" aria-label="Expand" />
                  <th>Timestamp</th>
                  <th>Actor</th>
                  <th>Action</th>
                  <th>Rule</th>
                  <th>Decision</th>
                  <th>Reason</th>
                </tr>
              </thead>
              <tbody>
                {visible.map((entry) => {
                  const open = expandedId === entry.id;
                  const failed = entry.rules_checked.find((r) => !r.result);
                  return (
                    <Fragment key={entry.id}>
                      <tr
                        className={`cursor-pointer ${open ? "!bg-primary/[0.04]" : ""}`}
                        onClick={() => setExpandedId(open ? null : entry.id)}
                        onKeyDown={(e) => (e.key === "Enter" || e.key === " ") && (e.preventDefault(), setExpandedId(open ? null : entry.id))}
                        tabIndex={0}
                        aria-expanded={open}
                      >
                        <td className="!pr-0">
                          <ChevronRight size={15} className={`text-gray-400 transition-transform duration-200 ${open ? "rotate-90 text-primary" : ""}`} />
                        </td>
                        <td className="whitespace-nowrap text-gray-700 tabular-nums">{new Date(entry.timestamp).toLocaleString()}</td>
                        <td className="text-gray-900">{entry.proposed_by}</td>
                        <td className="font-mono text-xs text-gray-700 whitespace-nowrap">{entry.action_type}</td>
                        <td className="font-mono text-xs text-neutral whitespace-nowrap">{failed ? failed.rule : "—"}</td>
                        <td>
                          <DecisionBadge decision={entry.decision} />
                        </td>
                        <td className="text-xs text-neutral max-w-[280px] truncate">
                          {failed ? failed.reason : `All ${entry.rules_checked.length} rules passed`}
                        </td>
                      </tr>
                      <AnimatePresence initial={false}>
                        {open && (
                          <tr className="!bg-gray-50/70 hover:!bg-gray-50/70">
                            <td colSpan={7} className="!p-0">
                              <motion.div
                                initial={{ height: 0, opacity: 0 }}
                                animate={{ height: "auto", opacity: 1 }}
                                exit={{ height: 0, opacity: 0 }}
                                transition={{ duration: 0.2 }}
                                className="overflow-hidden"
                              >
                                <div className="px-6 py-4">
                                  <p className="eyebrow mb-3">Rule trace</p>
                                  <ul className="space-y-2">
                                    {entry.rules_checked.map((rule) => (
                                      <li key={rule.rule} className="flex items-start gap-2.5 text-sm">
                                        {rule.result ? (
                                          <CheckCircle2 size={16} className="text-success shrink-0 mt-0.5" />
                                        ) : (
                                          <XCircle size={16} className="text-danger shrink-0 mt-0.5" />
                                        )}
                                        <span className="font-mono text-xs text-gray-900 mt-0.5 w-44 shrink-0">{rule.rule}</span>
                                        <span className="text-gray-600">{rule.reason}</span>
                                      </li>
                                    ))}
                                  </ul>
                                  {entry.human_approval_required && (
                                    <p className="mt-3 text-xs text-warning">
                                      Human approval required{entry.approval_decision ? ` · ${entry.approval_decision}` : " · pending"}
                                      {entry.approver_id ? ` by ${entry.approver_id}` : ""}
                                    </p>
                                  )}
                                </div>
                              </motion.div>
                            </td>
                          </tr>
                        )}
                      </AnimatePresence>
                    </Fragment>
                  );
                })}
              </tbody>
            </table>
          </div>
          <p className="px-4 py-3 text-xs text-neutral border-t border-gray-100">
            Showing {visible.length} of the latest {entries.length} entries
          </p>
        </div>
      )}
    </div>
  );
}
