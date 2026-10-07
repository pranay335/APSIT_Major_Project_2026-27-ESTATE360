import { useEffect, useState } from "react";
import { useParams } from "react-router-dom";
import { getCampaign } from "../api/campaigns";
import ChildCampaignDetail from "./ChildCampaignDetail";
import ParentCampaignDetail from "./ParentCampaignDetail";
import { DetailPageSkeleton, ErrorState } from "../components/ui/States";

// Dispatches to the Parent or Child Campaign Detail page based on the
// campaign's actual hierarchy (campaign.type), not on naming conventions —
// both pages share the same route (/campaigns/:campaignId).
export default function CampaignDetail() {
  const { campaignId } = useParams();
  const [type, setType] = useState(null);
  const [error, setError] = useState(null);

  useEffect(() => {
    let cancelled = false;
    setType(null);
    getCampaign(campaignId)
      .then((c) => {
        if (!cancelled) setType(c.type);
      })
      .catch((err) => {
        if (!cancelled) setError(err.response?.data?.error?.message ?? "Failed to load campaign");
      });
    return () => {
      cancelled = true;
    };
  }, [campaignId]);

  if (error) {
    return (
      <div className="page">
        <ErrorState title="Unable to load this campaign" description="It may have been removed, or the API is unavailable." />
      </div>
    );
  }
  if (!type) return <DetailPageSkeleton />;

  return type === "parent" ? <ParentCampaignDetail /> : <ChildCampaignDetail />;
}
