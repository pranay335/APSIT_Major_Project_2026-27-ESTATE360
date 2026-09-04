import { useEffect, useMemo, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { listLeads } from "../api/leads";
import { getCampaign } from "../api/campaigns";
import StatusBadge from "../components/StatusBadge";

const STAGES = [
  "New", "AttemptedContact", "Connected", "Qualified", "SiteVisitScheduled",
  "SiteVisitDone", "Negotiation", "Booked", "Registered", "Lost",
];

const AVATAR_COLORS = [
  "bg-blue-100 text-blue-700", "bg-emerald-100 text-emerald-700", "bg-rose-100 text-rose-700",
  "bg-amber-100 text-amber-700", "bg-purple-100 text-purple-700", "bg-cyan-100 text-cyan-700",
];

const PAGE_SIZE = 14;

// Table-first Lead list — a lighter precursor to the full Kanban view
// (UIUX_Design_V1.md §4.1), which needs React Flow drag-and-drop and is a
// later sprint. Supports ?campaign=<id> so Campaign Detail's "View All
// Leads" can link here pre-filtered (Feature 2), plus search, stage
// filter, and score sorting.
export default function LeadList() {
  const [searchParams] = useSearchParams();
  const campaignId = searchParams.get("campaign");
  const [leads, setLeads] = useState([]);
  const [campaignName, setCampaignName] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [search, setSearch] = useState("");
  const [stageFilter, setStageFilter] = useState("");
  const [scoreSort, setScoreSort] = useState(null); // "asc" | "desc" | null
  const [page, setPage] = useState(1);
  const [openMenuId, setOpenMenuId] = useState(null);

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    listLeads({ campaignId, stage: stageFilter || undefined })
      .then((data) => {
        if (!cancelled) setLeads(data);
      })
      .catch((err) => {
        if (!cancelled) setError(err.response?.data?.error?.message ?? "Failed to load leads");
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    if (campaignId) {
      getCampaign(campaignId).then((c) => {
        if (!cancelled) setCampaignName(c.name);
      }).catch(() => {});
    } else {
      setCampaignName(null);
    }
    return () => {
      cancelled = true;
    };
  }, [campaignId, stageFilter]);

  useEffect(() => {
    setPage(1);
  }, [search, stageFilter, campaignId]);

  const searchLower = search.trim().toLowerCase();
  const filtered = useMemo(() => {
    let rows = leads.filter(
      (l) => !searchLower || l.name.toLowerCase().includes(searchLower) || l.phone.includes(searchLower)
    );
    if (scoreSort) {
      rows = [...rows].sort((a, b) => (scoreSort === "asc" ? a.lead_score - b.lead_score : b.lead_score - a.lead_score));
    }
    return rows;
  }, [leads, searchLower, scoreSort]);

  const totalPages = Math.max(1, Math.ceil(filtered.length / PAGE_SIZE));
  const pageRows = filtered.slice((page - 1) * PAGE_SIZE, page * PAGE_SIZE);

  function toggleScoreSort() {
    setScoreSort((s) => (s === "desc" ? "asc" : "desc"));
  }

  function exportCsv() {
    const header = ["Name", "Phone", "Stage", "Lead Score", "Pre-Leads"];
    const rows = filtered.map((l) => [l.name, l.phone, l.customer_state.stage, l.lead_score, l.pre_lead_count ?? 0]);
    const csv = [header, ...rows].map((r) => r.join(",")).join("\n");
    const blob = new Blob([csv], { type: "text/csv" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = "leads.csv";
    a.click();
    URL.revokeObjectURL(url);
  }

  return (
    <div className="max-w-6xl mx-auto px-6 py-8">
      <div className="flex items-start justify-between mb-6">
        <div className="flex items-start gap-3">
          <span className="w-11 h-11 rounded-xl bg-blue-50 text-primary flex items-center justify-center text-lg shrink-0">
            👥
          </span>
          <div>
            <h1 className="text-2xl font-semibold text-gray-900">Leads</h1>
            <p className="text-sm text-neutral mt-1">View and manage all your leads in one place.</p>
            {campaignId && (
              <p className="text-xs text-neutral mt-1">
                Filtered by campaign: <span className="font-medium">{campaignName ?? campaignId}</span>{" "}
                <Link to="/leads" className="text-primary">
                  (clear)
                </Link>
              </p>
            )}
          </div>
        </div>
        <Link
          to="/leads/new"
          className="bg-primary text-white text-sm font-medium rounded-lg px-4 py-2.5 hover:bg-primary/90 whitespace-nowrap"
        >
          + New Lead
        </Link>
      </div>

      <div className="flex gap-3 mb-4">
        <div className="relative flex-1">
          <span className="absolute left-3 top-1/2 -translate-y-1/2 text-neutral text-sm">🔍</span>
          <input
            className="w-full border rounded-lg pl-9 pr-3 py-2.5 text-sm focus:outline-none focus:ring-2 focus:ring-primary/30"
            placeholder="Search leads by name or phone..."
            value={search}
            onChange={(e) => setSearch(e.target.value)}
          />
        </div>
        <select
          className="border rounded-lg px-3 py-2.5 text-sm min-w-[9rem]"
          value={stageFilter}
          onChange={(e) => setStageFilter(e.target.value)}
        >
          <option value="">All Stages</option>
          {STAGES.map((s) => (
            <option key={s} value={s}>
              {s}
            </option>
          ))}
        </select>
        <button className="border rounded-lg px-3 py-2.5 text-sm text-neutral hover:bg-gray-50 whitespace-nowrap">
          ☰ More Filters
        </button>
        <button
          onClick={exportCsv}
          disabled={filtered.length === 0}
          className="border rounded-lg px-3 py-2.5 text-sm text-neutral hover:bg-gray-50 disabled:opacity-50 whitespace-nowrap"
        >
          ⬇ Export
        </button>
      </div>

      {loading && <p className="text-neutral text-sm">Loading...</p>}
      {error && <p className="text-danger text-sm">{error}</p>}

      {!loading && !error && filtered.length === 0 && (
        <p className="text-neutral text-sm">No leads found{campaignId ? " for this campaign" : ""}.</p>
      )}

      {!loading && filtered.length > 0 && (
        <div className="border border-gray-200 rounded-xl overflow-hidden bg-white">
          <table className="w-full text-sm border-collapse">
            <thead>
              <tr className="text-left border-b border-gray-100 text-neutral bg-gray-50/50">
                <th className="py-3 px-4 font-medium">Name</th>
                <th className="py-3 px-4 font-medium">Phone</th>
                <th className="py-3 px-4 font-medium">Stage</th>
                <th className="py-3 px-4 font-medium cursor-pointer select-none" onClick={toggleScoreSort}>
                  Lead Score <span className="text-[10px]">{scoreSort === "asc" ? "↑" : "↕"}</span>
                </th>
                <th className="py-3 px-4 font-medium">Pre-Leads</th>
                <th className="py-3 px-4 w-10" />
              </tr>
            </thead>
            <tbody>
              {pageRows.map((lead, i) => (
                <tr key={lead.id} className="border-b border-gray-50 last:border-b-0 hover:bg-gray-50">
                  <td className="py-3 px-4">
                    <div className="flex items-center gap-2.5">
                      <span
                        className={`w-8 h-8 rounded-full flex items-center justify-center text-xs font-semibold shrink-0 ${AVATAR_COLORS[i % AVATAR_COLORS.length]}`}
                      >
                        {initials(lead.name)}
                      </span>
                      <Link to={`/leads/${lead.id}`} className="text-primary font-medium">
                        {lead.name}
                      </Link>
                    </div>
                  </td>
                  <td className="py-3 px-4 text-gray-700">
                    <span className="text-neutral mr-1">📞</span>
                    {lead.phone}
                  </td>
                  <td className="py-3 px-4">
                    <StatusBadge stage={lead.customer_state.stage} />
                  </td>
                  <td className="py-3 px-4 font-medium">{lead.lead_score}</td>
                  <td className="py-3 px-4">
                    <Link
                      to={`/leads/${lead.id}#contact-history`}
                      className="text-primary text-sm font-medium"
                      title="View tagged Pre-Leads for this lead"
                    >
                      {lead.pre_lead_count ?? 0} touchpoint{lead.pre_lead_count === 1 ? "" : "s"}
                    </Link>
                  </td>
                  <td className="py-3 px-4 relative">
                    <button
                      onClick={() => setOpenMenuId((id) => (id === lead.id ? null : lead.id))}
                      className="w-7 h-7 rounded-full hover:bg-gray-200 flex items-center justify-center text-neutral"
                    >
                      ⋮
                    </button>
                    {openMenuId === lead.id && (
                      <div className="absolute right-4 top-9 w-36 bg-white border rounded-lg shadow-lg py-1 z-10 text-left">
                        <Link
                          to={`/leads/${lead.id}`}
                          className="block px-3 py-2 text-sm hover:bg-gray-50"
                          onClick={() => setOpenMenuId(null)}
                        >
                          View Details
                        </Link>
                      </div>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>

          <div className="flex items-center justify-between px-4 py-3 border-t border-gray-100">
            <p className="text-xs text-neutral">
              Showing {(page - 1) * PAGE_SIZE + 1} to {Math.min(page * PAGE_SIZE, filtered.length)} of {filtered.length} leads
            </p>
            <div className="flex items-center gap-1">
              <button
                onClick={() => setPage((p) => Math.max(1, p - 1))}
                disabled={page === 1}
                className="w-8 h-8 rounded-lg border text-neutral hover:bg-gray-50 disabled:opacity-40"
              >
                ‹
              </button>
              {Array.from({ length: totalPages }, (_, i) => i + 1).map((p) => (
                <button
                  key={p}
                  onClick={() => setPage(p)}
                  className={`w-8 h-8 rounded-lg text-sm ${
                    p === page ? "bg-primary text-white" : "border text-neutral hover:bg-gray-50"
                  }`}
                >
                  {p}
                </button>
              ))}
              <button
                onClick={() => setPage((p) => Math.min(totalPages, p + 1))}
                disabled={page === totalPages}
                className="w-8 h-8 rounded-lg border text-neutral hover:bg-gray-50 disabled:opacity-40"
              >
                ›
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}

function initials(name) {
  return name
    .split(" ")
    .map((p) => p[0])
    .slice(0, 2)
    .join("")
    .toUpperCase();
}
