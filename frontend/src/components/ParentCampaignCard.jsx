import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { getCampaignHealth } from "../api/campaigns";
import CampaignStatusBadge from "./CampaignStatusBadge";
import CampaignHealthBadge from "./CampaignHealthBadge";
import { formatCurrency } from "../utils/format";

// Parent Campaign summary card — name/status, a data-driven health
// indicator, and its child campaigns underneath. Detailed KPIs live on the
// Parent Campaign Detail page, not duplicated here on the list.
const CHANNEL_ICON = {
  digital: { icon: "📣", bg: "bg-blue-50", fg: "text-primary" },
  portal: { icon: "🌐", bg: "bg-emerald-50", fg: "text-emerald-600" },
  offline: { icon: "📍", bg: "bg-amber-50", fg: "text-amber-600" },
  referral: { icon: "🤝", bg: "bg-purple-50", fg: "text-purple-600" },
};

export default function ParentCampaignCard({ parent, children, matchesSearch }) {
  const [health, setHealth] = useState(null);

  useEffect(() => {
    let cancelled = false;
    getCampaignHealth(parent.id).then((h) => {
      if (!cancelled) setHealth(h);
    }).catch(() => {});
    return () => {
      cancelled = true;
    };
  }, [parent.id]);

  const childCampaigns = children.filter((c) => c.parent_id === parent.id);
  const visibleChildren = childCampaigns.filter((c) => matchesSearch(c));
  const iconStyle = CHANNEL_ICON[parent.source_type] ?? CHANNEL_ICON.digital;

  return (
    <div className="border border-gray-200 rounded-xl p-5 bg-white">
      <div className="flex items-start justify-between mb-1">
        <div className="flex items-start gap-3">
          <span className={`w-10 h-10 rounded-lg flex items-center justify-center text-lg shrink-0 ${iconStyle.bg} ${iconStyle.fg}`}>
            {iconStyle.icon}
          </span>
          <div>
            <div className="flex items-center gap-2">
              <Link to={`/campaigns/${parent.id}`} className="font-semibold text-gray-900 hover:text-primary">
                {parent.name}
              </Link>
              <CampaignStatusBadge status={parent.status} />
            </div>
            <p className="text-xs text-neutral mt-0.5">
              {parent.source_type} · Started {parent.start_date}
              {parent.project_name ? ` · ${parent.project_name}` : ""} · {childCampaigns.length} Child Campaign
              {childCampaigns.length === 1 ? "" : "s"}
            </p>
          </div>
        </div>
        <CampaignHealthBadge health={health} />
      </div>

      <div className="mt-2">
        {visibleChildren.map((child) => (
          <Link
            key={child.id}
            to={`/campaigns/${child.id}`}
            className="flex items-center justify-between text-sm border-t border-gray-100 py-2.5 hover:bg-gray-50 -mx-5 px-5"
          >
            <div className="flex items-center gap-2">
              <span className="text-primary font-medium">{child.name}</span>
              <CampaignStatusBadge status={child.status} />
            </div>
            <div className="flex items-center gap-2 text-neutral text-xs">
              <span>{child.budget != null ? `Budget ${formatCurrency(child.budget)}` : "No budget set"}</span>
              <span className="text-gray-300">›</span>
            </div>
          </Link>
        ))}
        {childCampaigns.length === 0 && (
          <p className="text-xs text-neutral pt-2.5 border-t border-gray-100">No child campaigns yet.</p>
        )}
      </div>
    </div>
  );
}
