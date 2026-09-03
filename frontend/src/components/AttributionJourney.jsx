// Feature 11 — first/latest-touch distributions and multi-touch journeys.
// Only shows journeys the backend actually derived from 2+ distinct
// touchpoints — never infers a journey from a single touchpoint.
export default function AttributionJourney({ attribution }) {
  if (!attribution) return null;
  const hasData = attribution.first_touch_distribution.length > 0;

  if (!hasData) {
    return <p className="text-sm text-neutral">No attribution data available yet.</p>;
  }

  return (
    <div className="grid grid-cols-2 gap-6">
      <div>
        <h3 className="text-xs font-semibold text-neutral mb-2">First-Touch Distribution</h3>
        <DistributionList rows={attribution.first_touch_distribution} />
      </div>
      <div>
        <h3 className="text-xs font-semibold text-neutral mb-2">Latest-Touch Distribution</h3>
        <DistributionList rows={attribution.latest_touch_distribution} />
      </div>

      <div className="col-span-2">
        <h3 className="text-xs font-semibold text-neutral mb-2">
          Cross-Channel Journeys{" "}
          <span className="font-normal">({attribution.multi_touch_lead_count} multi-touch lead{attribution.multi_touch_lead_count === 1 ? "" : "s"})</span>
        </h3>
        {attribution.journeys.length === 0 ? (
          <p className="text-sm text-neutral">No leads have interacted with more than one campaign yet.</p>
        ) : (
          <ul className="space-y-1">
            {attribution.journeys.map((j) => (
              <li key={`${j.from_campaign_id}-${j.to_campaign_id}`} className="text-sm flex items-center justify-between border-b pb-1 last:border-b-0">
                <span>
                  {j.from_campaign_name} → {j.to_campaign_name}
                </span>
                <span className="text-neutral text-xs">{j.lead_count} leads</span>
              </li>
            ))}
          </ul>
        )}
      </div>
    </div>
  );
}

function DistributionList({ rows }) {
  return (
    <ul className="space-y-1">
      {rows.map((r) => (
        <li key={r.campaign_id} className="flex items-center justify-between text-sm">
          <span>{r.campaign_name}</span>
          <span className="text-neutral text-xs">
            {r.pct.toFixed(0)}% ({r.lead_count})
          </span>
        </li>
      ))}
    </ul>
  );
}
