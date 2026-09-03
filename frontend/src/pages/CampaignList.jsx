import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { listCampaigns } from "../api/campaigns";

// Campaign & Lead Source Management — Vision_Document_V2.md §8.1,
// UIUX_Design_V1.md site map (/campaigns). Shows Parent campaigns with
// their Child campaigns nested, mirroring the hierarchy from
// Vision_Document_V2.md §5.1.
export default function CampaignList() {
  const [parents, setParents] = useState([]);
  const [children, setChildren] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    Promise.all([listCampaigns({ type: "parent" }), listCampaigns({ type: "child" })])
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
  }, []);

  return (
    <div className="max-w-4xl mx-auto p-6">
      <div className="flex items-center justify-between mb-4">
        <h1 className="text-xl font-semibold">Campaigns</h1>
        <Link to="/campaigns/new" className="text-primary text-sm font-medium">
          + New Campaign
        </Link>
      </div>

      {loading && <p className="text-neutral text-sm">Loading...</p>}
      {error && <p className="text-danger text-sm">{error}</p>}
      {!loading && !error && parents.length === 0 && (
        <p className="text-neutral text-sm">No campaigns yet. Create a Parent Campaign to get started.</p>
      )}

      <div className="space-y-4">
        {parents.map((parent) => (
          <div key={parent.id} className="border rounded p-4">
            <div className="flex items-center justify-between">
              <div>
                <p className="font-medium">{parent.name}</p>
                <p className="text-xs text-neutral">
                  {parent.source_type} · started {parent.start_date}
                </p>
              </div>
            </div>

            <ul className="mt-3 space-y-1">
              {children
                .filter((c) => c.parent_id === parent.id)
                .map((child) => (
                  <li key={child.id} className="flex items-center justify-between text-sm border-t pt-2">
                    <Link to={`/campaigns/${child.id}`} className="text-primary">
                      {child.name}
                    </Link>
                    <span className="text-neutral text-xs">
                      {child.budget != null ? `Budget ₹${child.budget.toLocaleString()}` : "No budget set"}
                    </span>
                  </li>
                ))}
              {children.filter((c) => c.parent_id === parent.id).length === 0 && (
                <li className="text-xs text-neutral pt-2 border-t">No child campaigns yet.</li>
              )}
            </ul>
          </div>
        ))}
      </div>
    </div>
  );
}
