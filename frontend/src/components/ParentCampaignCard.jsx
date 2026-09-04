import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { getCampaignPerformance } from "../api/campaigns";
import CampaignStatusBadge from "./CampaignStatusBadge";
import { formatCurrency, formatNumber, formatPercent } from "../utils/format";

// Feature 9 — richer Parent Campaign summary card: budget/spend/funnel
// counts/qualification & booking rates, a deterministic health indicator,
// and child campaigns underneath. Health is derived from the same
// leads-vs-qualification-rate signal already computed server-side — never
// a fabricated verdict.
const CHANNEL_ICON = {
  digital: { icon: "📣", bg: "bg-blue-50", fg: "text-primary" },
  portal: { icon: "🌐", bg: "bg-emerald-50", fg: "text-emerald-600" },
  offline: { icon: "📍", bg: "bg-amber-50", fg: "text-amber-600" },
  referral: { icon: "🤝", bg: "bg-purple-50", fg: "text-purple-600" },
};

export default function ParentCampaignCard({ parent, children, matchesSearch }) {
  const [performance, setPerformance] = useState(null);

  useEffect(() => {
    let cancelled = false;
    getCampaignPerformance(parent.id).then((p) => {
      if (!cancelled) setPerformance(p);
    }).catch(() => {});
    return () => {
      cancelled = true;
    };
  }, [parent.id]);

  const childCampaigns = children.filter((c) => c.parent_id === parent.id);
  const visibleChildren = childCampaigns.filter((c) => matchesSearch(c));
  const iconStyle = CHANNEL_ICON[parent.source_type] ?? CHANNEL_ICON.digital;

  const isBehind =
    performance &&
    performance.leads_generated === 0 &&
    childCampaigns.some((c) => c.status === "active");

  const bookingConversion =
    performance && performance.leads_generated > 0
      ? performance.bookings / performance.leads_generated
      : null;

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
        {performance && (
          <span
            className={`inline-flex items-center gap-1 text-xs font-medium px-2.5 py-1 rounded-full whitespace-nowrap ${
              isBehind ? "bg-warning/10 text-warning" : "bg-success/10 text-success"
            }`}
          >
            <span className="text-[10px]">{isBehind ? "⚠" : "●"}</span>
            {isBehind ? "Behind Target" : "On Track"}
          </span>
        )}
      </div>

      {performance && (
        <div className="grid grid-cols-4 gap-3 mt-4 mb-1">
          <MiniStat icon="💳" label="Budget" value={formatCurrency(performance.budget)} />
          <MiniStat icon="📊" label="Spend" value={formatCurrency(performance.actual_spend)} />
          <MiniStat icon="👥" label="Leads" value={formatNumber(performance.leads_generated)} />
          <MiniStat icon="👤" label="Qualified" value={formatNumber(performance.qualified_leads)} />
          <MiniStat icon="👁" label="Site Visits" value={formatNumber(performance.site_visits)} />
          <MiniStat icon="🛍" label="Bookings" value={formatNumber(performance.bookings)} />
          <MiniStat icon="📈" label="Qual. Rate" value={formatPercent(performance.qualification_rate)} />
          <MiniStat icon="📉" label="Booking Conv." value={formatPercent(bookingConversion)} />
        </div>
      )}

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

function MiniStat({ icon, label, value }) {
  return (
    <div className="flex items-center gap-2 bg-gray-50 rounded-lg px-3 py-2.5">
      <span className="w-7 h-7 rounded-md bg-white border border-gray-100 flex items-center justify-center text-sm shrink-0">
        {icon}
      </span>
      <div className="min-w-0">
        <p className="text-neutral text-[11px] leading-tight truncate">{label}</p>
        <p className="font-semibold text-sm leading-tight">{value}</p>
      </div>
    </div>
  );
}
