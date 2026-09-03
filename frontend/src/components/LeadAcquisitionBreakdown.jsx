// Feature 6 — Lead Source / Channel breakdown as horizontal bars (no new
// charting library — matches the project's existing bar-style funnel/KPI
// visuals). Built from real Pre-Lead campaign attribution, not UTM alone.
export default function LeadAcquisitionBreakdown({ breakdown }) {
  if (!breakdown || breakdown.by_source.length === 0) {
    return <p className="text-sm text-neutral">No attributed leads yet.</p>;
  }

  return (
    <div className="space-y-2">
      {breakdown.by_source.map((row) => (
        <div key={row.source} className="flex items-center gap-3">
          <span className="w-28 text-xs text-neutral truncate" title={row.source}>
            {row.source}
          </span>
          <div className="flex-1 bg-gray-100 rounded h-4 overflow-hidden">
            <div className="bg-primary h-4 rounded" style={{ width: `${row.pct}%` }} />
          </div>
          <span className="w-24 text-right text-xs">
            {row.pct.toFixed(0)}% · {row.lead_count} leads
          </span>
        </div>
      ))}
    </div>
  );
}
