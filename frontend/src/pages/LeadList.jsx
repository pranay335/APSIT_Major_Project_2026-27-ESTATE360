import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { listLeads } from "../api/leads";
import StatusBadge from "../components/StatusBadge";

// Table-first Lead list — a lighter precursor to the full Kanban view
// (UIUX_Design_V1.md §4.1), which needs React Flow drag-and-drop and is a
// later sprint. This gives a real, working way to see created Leads now.
export default function LeadList() {
  const [leads, setLeads] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    listLeads()
      .then((data) => {
        if (!cancelled) setLeads(data);
      })
      .catch((err) => {
        if (!cancelled) setError(err.response?.data?.error?.message ?? "Failed to load leads");
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, []);

  return (
    <div className="max-w-4xl mx-auto p-6">
      <div className="flex items-center justify-between mb-4">
        <h1 className="text-xl font-semibold">Leads</h1>
        <Link to="/leads/new" className="text-primary text-sm font-medium">
          + New Lead
        </Link>
      </div>

      {loading && <p className="text-neutral text-sm">Loading...</p>}
      {error && <p className="text-danger text-sm">{error}</p>}

      {!loading && !error && leads.length === 0 && (
        <p className="text-neutral text-sm">No leads yet. Create one to get started.</p>
      )}

      {!loading && leads.length > 0 && (
        <table className="w-full text-sm border-collapse">
          <thead>
            <tr className="text-left border-b text-neutral">
              <th className="py-2 pr-4">Name</th>
              <th className="py-2 pr-4">Phone</th>
              <th className="py-2 pr-4">Stage</th>
              <th className="py-2 pr-4">Lead Score</th>
              <th className="py-2 pr-4">Pre-Leads</th>
            </tr>
          </thead>
          <tbody>
            {leads.map((lead) => (
              <tr key={lead.id} className="border-b hover:bg-gray-50">
                <td className="py-2 pr-4">
                  <Link to={`/leads/${lead.id}`} className="text-primary">
                    {lead.name}
                  </Link>
                </td>
                <td className="py-2 pr-4">{lead.phone}</td>
                <td className="py-2 pr-4">
                  <StatusBadge stage={lead.customer_state.stage} />
                </td>
                <td className="py-2 pr-4">{lead.lead_score}</td>
                <td className="py-2 pr-4">
                  <Link
                    to={`/leads/${lead.id}#contact-history`}
                    className="text-primary text-xs font-medium"
                    title="View tagged Pre-Leads for this lead"
                  >
                    {lead.pre_lead_count ?? 0} touchpoint{lead.pre_lead_count === 1 ? "" : "s"}
                  </Link>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </div>
  );
}
