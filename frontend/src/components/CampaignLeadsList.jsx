import { Link } from "react-router-dom";
import StatusBadge from "./StatusBadge";

// Feature 2 — actual unique Leads attributed to this campaign. Never lists
// Pre-Leads as separate rows; touchpoint_count reflects how many Pre-Leads
// this single Lead has.
export default function CampaignLeadsList({ leads, campaignId, limit = 10 }) {
  if (!leads || leads.length === 0) {
    return <p className="text-sm text-neutral">No leads attributed to this campaign yet.</p>;
  }

  const visible = leads.slice(0, limit);

  return (
    <div>
      <ul className="space-y-2">
        {visible.map((lead) => (
          <li key={lead.lead_id} className="border-b pb-2 last:border-b-0 text-sm">
            <div className="flex items-center justify-between">
              <Link to={`/leads/${lead.lead_id}`} className="text-primary font-medium">
                {lead.name}
              </Link>
              <StatusBadge stage={lead.stage} />
            </div>
            <p className="text-xs text-neutral mt-1">
              Score: {lead.lead_score} · First Touch: {lead.original_campaign_name ?? "—"} · Latest Touch:{" "}
              {lead.latest_campaign_name ?? "—"}
              {lead.touchpoint_count > 1 ? ` · ${lead.touchpoint_count} touchpoints` : ""}
            </p>
          </li>
        ))}
      </ul>
      {leads.length > limit && (
        <p className="text-xs text-neutral mt-2">Showing {limit} of {leads.length} leads.</p>
      )}
      <Link
        to={`/leads?campaign=${campaignId}`}
        className="inline-block mt-2 text-primary text-sm font-medium"
      >
        View All Leads →
      </Link>
    </div>
  );
}
