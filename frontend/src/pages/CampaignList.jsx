import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { listCampaigns } from "../api/campaigns";
import ParentCampaignCard from "../components/ParentCampaignCard";

const STATUSES = [
  "draft", "pending_approval", "approved", "rejected",
  "scheduled", "active", "paused", "completed", "archived",
];

const STATUS_LABELS = { pending_approval: "Pending Approval" };

// Campaign & Lead Source Management — Vision_Document_V2.md §8.1,
// UIUX_Design_V1.md site map (/campaigns). Shows Parent campaigns with
// their Child campaigns nested, mirroring the hierarchy from
// Vision_Document_V2.md §5.1. Supports status/search filtering (spec §17).
export default function CampaignList() {
  const [parents, setParents] = useState([]);
  const [children, setChildren] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [statusFilter, setStatusFilter] = useState("");
  const [search, setSearch] = useState("");

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    Promise.all([
      listCampaigns({ type: "parent", status: statusFilter || undefined }),
      listCampaigns({ type: "child", status: statusFilter || undefined }),
    ])
      .then(([parentData, childData]) => {
        if (!cancelled) {
          setParents(parentData);
          setChildren(childData);
        }
      })
      .catch((err) => {
        if (!cancelled) setError(err.response?.data?.error?.message ?? "Failed to load campaigns");
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [statusFilter]);

  const searchLower = search.trim().toLowerCase();
  const matchesSearch = (c) => !searchLower || c.name.toLowerCase().includes(searchLower);

  const visibleParents = parents.filter(
    (p) => matchesSearch(p) || children.some((c) => c.parent_id === p.id && matchesSearch(c))
  );

  return (
    <div className="max-w-5xl mx-auto px-6 py-8">
      <div className="flex items-start justify-between mb-6">
        <div>
          <h1 className="text-2xl font-semibold text-gray-900">Campaigns</h1>
          <p className="text-sm text-neutral mt-1">Manage and track all your marketing campaigns</p>
        </div>
        <Link
          to="/campaigns/new"
          className="bg-primary text-white text-sm font-medium rounded-lg px-4 py-2.5 hover:bg-primary/90"
        >
          + New Campaign
        </Link>
      </div>

      <div className="flex gap-3 mb-6">
        <div className="relative flex-1">
          <span className="absolute left-3 top-1/2 -translate-y-1/2 text-neutral text-sm">🔍</span>
          <input
            className="w-full border rounded-lg pl-9 pr-3 py-2.5 text-sm focus:outline-none focus:ring-2 focus:ring-primary/30"
            placeholder="Search campaigns..."
            value={search}
            onChange={(e) => setSearch(e.target.value)}
          />
        </div>
        <select
          className="border rounded-lg px-3 py-2.5 text-sm min-w-[9rem]"
          value={statusFilter}
          onChange={(e) => setStatusFilter(e.target.value)}
        >
          <option value="">All statuses</option>
          {STATUSES.map((s) => (
            <option key={s} value={s}>
              {STATUS_LABELS[s] ?? s}
            </option>
          ))}
        </select>
        <button
          className="border rounded-lg px-3 py-2.5 text-neutral hover:bg-gray-50"
          title="More filters"
        >
          ▤
        </button>
      </div>

      {loading && <p className="text-neutral text-sm">Loading...</p>}
      {error && <p className="text-danger text-sm">{error}</p>}
      {!loading && !error && parents.length === 0 && (
        <p className="text-neutral text-sm">No campaigns yet. Create a Parent Campaign to get started.</p>
      )}
      {!loading && !error && parents.length > 0 && visibleParents.length === 0 && (
        <p className="text-neutral text-sm">No campaigns match your filters.</p>
      )}

      <div className="space-y-4">
        {visibleParents.map((parent) => (
          <ParentCampaignCard key={parent.id} parent={parent} children={children} matchesSearch={matchesSearch} />
        ))}
      </div>
    </div>
  );
}
