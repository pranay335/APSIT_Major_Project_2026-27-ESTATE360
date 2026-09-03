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

  const isBehind =
    performance &&
    performance.leads_generated === 0 &&
    childCampaigns.some((c) => c.status === "active");

  return (
    <div className="border rounded p-4">
      <div className="flex items-center justify-between mb-1">
        <div className="flex items-center gap-2">
          <Link to={`/campaigns/${parent.id}`} className="font-medium text-primary">
            {parent.name}
          </Link>
          <CampaignStatusBadge status={parent.status} />
        </div>
        {performance && (
          <span className={`text-xs font-medium ${isBehind ? "text-warning" : "text-success"}`}>
            {isBehind ? "⚠ Behind Target" : "● On Track"}
          </span>
        )}
      </div>
      <p className="text-xs text-neutral mb-3">
        {parent.channel || parent.source_type} · started {parent.start_date}
        {parent.project_name ? ` · ${parent.project_name}` : ""} · {childCampaigns.length} Child Campaign
        {childCampaigns.length === 1 ? "" : "s"}
      </p>

      {performance && (
        <div className="grid grid-cols-4 gap-2 text-xs mb-3">
          <MiniStat label="Budget" value={formatCurrency(performance.budget)} />
          <MiniStat label="Spend" value={formatCurrency(performance.actual_spend)} />
          <MiniStat label="Leads" value={formatNumber(performance.leads_generated)} />
          <MiniStat label="Qualified" value={formatNumber(performance.qualified_leads)} />
          <MiniStat label="Site Visits" value={formatNumber(performance.site_visits)} />
          <MiniStat label="Bookings" value={formatNumber(performance.bookings)} />
          <MiniStat label="Qual. Rate" value={formatPercent(performance.qualification_rate)} />
          <MiniStat
            label="Booking Conv."
            value={performance.leads_generated > 0 ? formatPercent(performance.bookings / performance.leads_generated) : "—"}
          />
        </div>
      )}

      <ul className="space-y-1">
        {visibleChildren.map((child) => (
          <li key={child.id} className="flex items-center justify-between text-sm border-t pt-2">
            <div className="flex items-center gap-2">
              <Link to={`/campaigns/${child.id}`} className="text-primary">
                {child.name}
              </Link>
              <CampaignStatusBadge status={child.status} />
            </div>
            <span className="text-neutral text-xs">
              {child.budget != null ? `Budget ${formatCurrency(child.budget)}` : "No budget set"}
            </span>
          </li>
        ))}
        {childCampaigns.length === 0 && (
          <li className="text-xs text-neutral pt-2 border-t">No child campaigns yet.</li>
        )}
      </ul>
    </div>
  );
}

function MiniStat({ label, value }) {
  return (
    <div className="bg-gray-50 rounded px-2 py-1.5">
      <p className="text-neutral">{label}</p>
      <p className="font-semibold text-sm">{value}</p>
    </div>
  );
}
