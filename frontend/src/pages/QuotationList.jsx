import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { approveQuotation, dispatchQuotation, listQuotations } from "../api/quotations";
import { getLead } from "../api/leads";
import { formatCurrency } from "../utils/format";

// Quotation management — API_Specification_V1.md §9. Quotations are
// created from the Deal card on Lead Detail (the point in the workflow
// where a price is actually being negotiated); this page is the
// operational list for tracking approvals and dispatch across leads.
const STATUS_FILTERS = ["", "Draft", "Sent", "Accepted", "Expired"];

const STATUS_STYLES = {
  Draft: "bg-gray-100 text-gray-700",
  Sent: "bg-blue-100 text-blue-700",
  Accepted: "bg-success/10 text-success",
  Expired: "bg-danger/10 text-danger",
};

export default function QuotationList() {
  const [quotations, setQuotations] = useState([]);
  const [leadNames, setLeadNames] = useState({});
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [statusFilter, setStatusFilter] = useState("");
  const [actioningId, setActioningId] = useState(null);
  const [actionError, setActionError] = useState(null);

  function reload() {
    setLoading(true);
    listQuotations({ status: statusFilter || undefined })
      .then(async (data) => {
        setQuotations(data);
        setError(null);

        const uniqueLeadIds = [...new Set(data.map((q) => q.lead_id))];
        const pairs = await Promise.all(
          uniqueLeadIds.map((id) => getLead(id).then((l) => [id, l.name]).catch(() => [id, null]))
        );
        setLeadNames(Object.fromEntries(pairs));
      })
      .catch((err) => setError(err.response?.data?.error?.message ?? "Failed to load quotations"))
      .finally(() => setLoading(false));
  }

  useEffect(reload, [statusFilter]);

  async function handleApprove(quotationId) {
    setActioningId(quotationId);
    setActionError(null);
    try {
      const updated = await approveQuotation(quotationId, "Manager");
      setQuotations((qs) => qs.map((q) => (q.id === quotationId ? updated : q)));
    } catch (err) {
      setActionError(err.response?.data?.error?.message ?? "Failed to approve quotation");
    } finally {
      setActioningId(null);
    }
  }

  async function handleDispatch(quotationId) {
    setActioningId(quotationId);
    setActionError(null);
    try {
      const updated = await dispatchQuotation(quotationId);
      setQuotations((qs) => qs.map((q) => (q.id === quotationId ? updated : q)));
    } catch (err) {
      setActionError(err.response?.data?.error?.message ?? "Failed to dispatch quotation");
    } finally {
      setActioningId(null);
    }
  }

  return (
    <div className="max-w-6xl mx-auto px-6 py-8">
      <div className="flex items-start justify-between mb-6">
        <div className="flex items-start gap-3">
          <span className="w-11 h-11 rounded-xl bg-indigo-50 text-indigo-600 flex items-center justify-center text-lg shrink-0">
            📄
          </span>
          <div>
            <h1 className="text-2xl font-semibold text-gray-900">Quotations</h1>
            <p className="text-sm text-neutral mt-1">
              Created via a Deal's Negotiation stage — this is the operational list across every Lead.
            </p>
          </div>
        </div>
      </div>

      <div className="flex gap-3 mb-4">
        <select
          className="border rounded-lg px-3 py-2.5 text-sm min-w-[9rem]"
          value={statusFilter}
          onChange={(e) => setStatusFilter(e.target.value)}
        >
          {STATUS_FILTERS.map((s) => (
            <option key={s} value={s}>{s || "All Statuses"}</option>
          ))}
        </select>
      </div>

      {actionError && <p className="text-danger text-sm mb-3">{actionError}</p>}

      {loading && <p className="text-neutral text-sm">Loading...</p>}
      {error && <p className="text-danger text-sm">{error}</p>}
      {!loading && !error && quotations.length === 0 && (
        <p className="text-neutral text-sm">No quotations found.</p>
      )}

      {!loading && quotations.length > 0 && (
        <div className="border border-gray-200 rounded-xl overflow-hidden bg-white">
          <table className="w-full text-sm border-collapse">
            <thead>
              <tr className="text-left border-b border-gray-100 text-neutral bg-gray-50/50">
                <th className="py-3 px-4 font-medium">Lead</th>
                <th className="py-3 px-4 font-medium">Version</th>
                <th className="py-3 px-4 font-medium">Total</th>
                <th className="py-3 px-4 font-medium">Discount</th>
                <th className="py-3 px-4 font-medium">Status</th>
                <th className="py-3 px-4 font-medium">Approval</th>
                <th className="py-3 px-4 w-40" />
              </tr>
            </thead>
            <tbody>
              {quotations.map((q) => (
                <tr key={q.id} className="border-b border-gray-50 last:border-b-0 hover:bg-gray-50">
                  <td className="py-3 px-4">
                    <Link to={`/leads/${q.lead_id}#deal`} className="text-primary font-medium">
                      {leadNames[q.lead_id] ?? q.lead_id}
                    </Link>
                  </td>
                  <td className="py-3 px-4 text-gray-700">v{q.version}</td>
                  <td className="py-3 px-4 font-medium">{formatCurrency(q.total_amount)}</td>
                  <td className="py-3 px-4 text-neutral">{q.discount_pct > 0 ? `${q.discount_pct}%` : "—"}</td>
                  <td className="py-3 px-4">
                    <span className={`text-xs font-medium px-2 py-0.5 rounded-full ${STATUS_STYLES[q.status] ?? ""}`}>
                      {q.status}
                    </span>
                  </td>
                  <td className="py-3 px-4">
                    {q.human_approval_required ? (
                      q.approved ? (
                        <span className="text-xs text-success">Approved</span>
                      ) : (
                        <span className="text-xs text-warning">Pending (FR-GOV-007)</span>
                      )
                    ) : (
                      <span className="text-xs text-neutral">Not required</span>
                    )}
                  </td>
                  <td className="py-3 px-4">
                    <div className="flex gap-1.5">
                      {q.human_approval_required && !q.approved && (
                        <button
                          onClick={() => handleApprove(q.id)}
                          disabled={actioningId === q.id}
                          className="text-xs border border-gray-300 rounded px-2 py-1 text-gray-700 disabled:opacity-50"
                        >
                          Approve
                        </button>
                      )}
                      {q.status === "Draft" && (!q.human_approval_required || q.approved) && (
                        <button
                          onClick={() => handleDispatch(q.id)}
                          disabled={actioningId === q.id}
                          className="text-xs border border-gray-300 rounded px-2 py-1 text-gray-700 disabled:opacity-50"
                        >
                          Dispatch
                        </button>
                      )}
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}
