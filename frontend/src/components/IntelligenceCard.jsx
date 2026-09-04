// Feature 10 — Estate360 Intelligence. No LLM integration exists in this
// codebase; ai_available is always false, so this is never presented as
// AI-generated — only deterministic rule-based comparisons over real data.
export default function IntelligenceCard({ intelligence }) {
  if (!intelligence) return null;

  if (intelligence.insights.length === 0) {
    return (
      <div className="text-sm text-neutral">
        <p className="font-medium mb-1">Estate360 Intelligence — Coming Soon</p>
        <p className="text-xs">
          Not enough comparable data yet to generate insights for this campaign. Rule-based insights appear here as leads accumulate.
        </p>
      </div>
    );
  }

  return (
    <div className="space-y-2">
      <p className="text-xs text-neutral mb-1">Rule-based insights from real campaign data (not AI-generated).</p>
      <ul className="space-y-2">
        {intelligence.insights.map((insight) => (
          <li key={insight.code} className="text-sm border-l-2 border-primary pl-3">
            {insight.message}
          </li>
        ))}
      </ul>
    </div>
  );
}
