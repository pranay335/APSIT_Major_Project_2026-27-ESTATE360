import { Link } from "react-router-dom";
import { ArrowRight } from "lucide-react";
import StatusBadge from "./StatusBadge";
import Avatar from "./ui/Avatar";
import { scoresUnlocked } from "../config/leadStages";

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
      <ul className="divide-y divide-gray-100 -mx-1">
        {visible.map((lead) => (
          <li key={lead.lead_id} className="px-1 py-3">
            <div className="flex items-center justify-between gap-3">
              <Link to={`/leads/${lead.lead_id}`} className="flex items-center gap-2.5 font-medium text-gray-900 hover:text-primary transition-colors min-w-0">
                <Avatar name={lead.name} size={28} />
                <span className="truncate">{lead.name}</span>
              </Link>
              <StatusBadge stage={lead.stage} />
            </div>
            <p className="text-xs text-neutral mt-1.5 pl-[38px]">
              {scoresUnlocked(lead.stage) ? `Score ${lead.lead_score}` : "Not scored yet"} · First touch: {lead.original_campaign_name ?? "—"} · Latest touch: {lead.latest_campaign_name ?? "—"}
              {lead.touchpoint_count > 1 ? ` · ${lead.touchpoint_count} touchpoints` : ""}
            </p>
          </li>
        ))}
      </ul>
      {leads.length > limit && <p className="text-xs text-neutral mt-2">Showing {limit} of {leads.length} leads.</p>}
      <Link to={`/leads?campaign=${campaignId}`} className="btn-ghost btn-sm mt-3 -ml-3 !text-primary">
        View all leads <ArrowRight size={13} />
      </Link>
    </div>
  );
}
