import { ArrowRight } from "lucide-react";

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
    <div className="grid md:grid-cols-2 gap-6">
      <div>
        <h3 className="eyebrow mb-3">First-touch distribution</h3>
        <DistributionList rows={attribution.first_touch_distribution} />
      </div>
      <div>
        <h3 className="eyebrow mb-3">Latest-touch distribution</h3>
        <DistributionList rows={attribution.latest_touch_distribution} />
      </div>

      <div className="md:col-span-2">
        <h3 className="eyebrow mb-3">
          Cross-channel journeys{" "}
          <span className="normal-case tracking-normal font-normal">
            ({attribution.multi_touch_lead_count} multi-touch lead{attribution.multi_touch_lead_count === 1 ? "" : "s"})
          </span>
        </h3>
        {attribution.journeys.length === 0 ? (
          <p className="text-sm text-neutral">No leads have interacted with more than one campaign yet.</p>
        ) : (
          <ul className="space-y-2">
            {attribution.journeys.map((j) => (
              <li key={`${j.from_campaign_id}-${j.to_campaign_id}`} className="flex items-center justify-between gap-3 text-sm rounded-xl border border-gray-100 bg-gray-50/50 px-3 py-2.5">
                <span className="flex items-center gap-2 min-w-0 text-gray-800">
                  <span className="truncate">{j.from_campaign_name}</span>
                  <ArrowRight size={13} className="text-primary shrink-0" />
                  <span className="truncate">{j.to_campaign_name}</span>
                </span>
                <span className="pill-neutral shrink-0">{j.lead_count} leads</span>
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
    <ul className="space-y-2.5">
      {rows.map((r) => (
        <li key={r.campaign_id}>
          <div className="flex items-center justify-between gap-3 text-sm">
            <span className="text-gray-700 truncate">{r.campaign_name}</span>
            <span className="text-neutral text-xs tabular-nums shrink-0">
              {r.pct.toFixed(0)}% ({r.lead_count})
            </span>
          </div>
          <div className="mt-1 h-1.5 rounded-full bg-gray-100 overflow-hidden">
            <div className="h-full rounded-full bg-primary/70" style={{ width: `${r.pct}%` }} />
          </div>
        </li>
      ))}
    </ul>
  );
}
