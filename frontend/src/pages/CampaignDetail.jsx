import { useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { getCampaign, getCampaignPerformance } from "../api/campaigns";

// Campaign Detail + Performance — SRS FR-CAM-006, UIUX_Design_V1.md
// Campaign & Lead Source Analytics view (simplified to a single campaign).
export default function CampaignDetail() {
  const { campaignId } = useParams();
  const [campaign, setCampaign] = useState(null);
  const [performance, setPerformance] = useState(null);
  const [error, setError] = useState(null);

  useEffect(() => {
    let cancelled = false;
    Promise.all([getCampaign(campaignId), getCampaignPerformance(campaignId)])
      .then(([campaignData, perfData]) => {
        if (!cancelled) {
          setCampaign(campaignData);
          setPerformance(perfData);
        }
      })
      .catch((err) => {
        if (!cancelled) setError(err.response?.data?.error?.message ?? "Failed to load campaign");
      });
    return () => {
      cancelled = true;
    };
  }, [campaignId]);

  if (error) return <p className="text-danger p-6">{error}</p>;
  if (!campaign || !performance) return <p className="text-neutral p-6">Loading...</p>;

  return (
    <div className="max-w-3xl mx-auto p-6">
      <Link to="/campaigns" className="text-sm text-primary">
        ← Back to Campaigns
      </Link>

      <h1 className="text-xl font-semibold mt-2 mb-1">{campaign.name}</h1>
      <p className="text-sm text-neutral mb-6">
        {campaign.source_type} · started {campaign.start_date}
        {campaign.end_date ? ` · ends ${campaign.end_date}` : ""}
      </p>

      <div className="grid grid-cols-2 gap-4">
        <Stat label="Leads Generated" value={performance.leads_generated} />
        <Stat
          label="Qualification Rate"
          value={performance.qualification_rate != null ? `${(performance.qualification_rate * 100).toFixed(0)}%` : "—"}
        />
        <Stat label="Site Visits" value={performance.site_visits} />
        <Stat label="Bookings" value={performance.bookings} />
        <Stat
          label="Cost per Lead"
          value={performance.cost_per_lead != null ? `₹${performance.cost_per_lead.toLocaleString()}` : "—"}
        />
        <Stat label="Budget" value={campaign.budget != null ? `₹${campaign.budget.toLocaleString()}` : "Not set"} />
      </div>
    </div>
  );
}

function Stat({ label, value }) {
  return (
    <div className="border rounded p-4">
      <p className="text-xs text-neutral">{label}</p>
      <p className="text-lg font-semibold">{value}</p>
    </div>
  );
}
