import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { listCampaigns } from "../api/campaigns";
import ParentCampaignCard from "../components/ParentCampaignCard";

const STATUSES = [
  "draft", "pending_approval", "approved", "rejected",
  "scheduled", "active", "paused", "completed", "archived",
];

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
    <div className="max-w-4xl mx-auto p-6">
      <div className="flex items-center justify-between mb-4">
        <h1 className="text-xl font-semibold">Campaigns</h1>
        <Link to="/campaigns/new" className="text-primary text-sm font-medium">
          + New Campaign
        </Link>
      </div>

      <div className="flex gap-3 mb-4">
        <input
          className="flex-1 border rounded px-3 py-2 text-sm"
          placeholder="Search campaigns..."
          value={search}
          onChange={(e) => setSearch(e.target.value)}
        />
        <select
          className="border rounded px-3 py-2 text-sm"
          value={statusFilter}
          onChange={(e) => setStatusFilter(e.target.value)}
        >
          <option value="">All statuses</option>
          {STATUSES.map((s) => (
            <option key={s} value={s}>
              {s}
            </option>
          ))}
        </select>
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
